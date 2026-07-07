# -*- coding: utf-8 -*-
"""
Phase 4：A股估值缺口修复
====================
当前 391 只 A股 Tencent 快照为空 → 逐只判断退市/停牌/新股/无效/非A股/临时空。
provider 顺序：
  1. tencent_direct 重试（含 PE/PB/市值）
  2. 主项目 valuation_snapshots 历史复用 (is_latest=0, valuation_source_type=HISTORICAL_FALLBACK)
  3. 主项目 daily_prices 最近有效 pe/pb（ historical fallback）
  4. 保持 NULL + missing_reason

不得把历史 PE/PB 标成当前快照。亏损公司：负PE 可保留；NULL 允许但 missing_reason 区分 LOSS_MAKING_NOT_REPORTED / FIELD_EMPTY。
输出：reports/full_market_v2/a_share_valuation_gaps_repair.csv
幂等。
"""
import csv, json, os, sqlite3, sys, time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # backend/
import importlib.util

LAB_ROOT = r"F:\tools\2.3lainghua\qszs-ai-finance-lab\qszs-akshare-lab"
MAIN_DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stock_agent.db")
REPORT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reports", "full_market_v2")


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def connect(p):
    c = sqlite3.connect(p, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c


def _load_lab_tencent_a_spot():
    fp = os.path.join(LAB_ROOT, "app", "providers", "direct_http.py")
    spec = importlib.util.spec_from_file_location("lab_direct_http", fp)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_DH = _load_lab_tencent_a_spot()
fetch_tencent_a_spot = _DH.fetch_tencent_a_spot


def select_gaps(conn):
    """A股普通股票 universe内 active 但 staging valuation 无 AVAILABLE price 的"""
    cur = conn.cursor()
    rows = cur.execute("""SELECT s.code, s.name, s.exchange, v.availability_status AS v_avail, v.price AS v_price
        FROM stocks_staging_v2 s
        LEFT JOIN valuation_snapshots_staging_v2 v ON v.market=s.market AND v.code=s.code
        WHERE s.market='A' AND s.universe_source!='main_project_only'
        AND s.listing_status='ACTIVE' AND s.security_type IN ('A_SHARE_COMMON','B_SHARE')
        AND (v.price IS NULL OR v.price=0 OR v.availability_status IS NULL
             OR v.availability_status IN ('TEMPORARY_FETCH_FAILED','NO_MARKET_DATA'))""").fetchall()
    return [dict(r) for r in rows]


def reuse_main_valuation(conn, code):
    """主项目 valuation_snapshots 历史复用"""
    cur = conn.cursor()
    row = cur.execute("""SELECT pe_ttm, pb_mrq, market_cap, close, trade_date, source, provider
        FROM valuation_snapshots WHERE symbol=? ORDER BY trade_date DESC LIMIT 1""", (code,)).fetchone()
    if row and (row['pe_ttm'] or row['pb_mrq'] or row['market_cap']):
        return dict(row)
    return None


def reuse_main_daily_pe_pb(conn, code):
    """主项目 daily_prices 最近有效 pe/pb/market_cap"""
    cur = conn.cursor()
    row = cur.execute("""SELECT dp.pe, dp.pb, dp.market_cap, dp.close, dp.trade_date
        FROM daily_prices dp JOIN stocks s ON s.id=dp.stock_id
        WHERE s.market='A_SHARE' AND s.symbol=? AND s.status='ACTIVE'
        AND (dp.pe IS NOT NULL OR dp.pb IS NOT NULL OR dp.market_cap IS NOT NULL)
        ORDER BY dp.trade_date DESC LIMIT 1""", (code,)).fetchone()
    if row:
        return dict(row)
    return None


def upsert(conn, code, snap, provider, availability, missing_reason, missing_fields, missing_reasons,
           source_type='REALTIME_SNAPSHOT', is_latest=1, delay=None):
    cur = conn.cursor()
    cur.execute("""INSERT OR REPLACE INTO valuation_snapshots_staging_v2
        (code, market, trade_date, pe_ratio, pb_ratio, total_market_cap, float_market_cap,
         price, change_pct, volume, amount, provider_used, fetched_at, unit_status,
         missing_fields, missing_reasons, availability_status, missing_reason, source_function, name, is_latest, valuation_source_type, delay_trading_days)
        VALUES (?, 'A', ?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (code, snap.get('trade_date','')[:10] if snap.get('trade_date') else now_iso()[:10],
         snap.get('pe_ratio'), snap.get('pb_ratio'), snap.get('total_market_cap'), snap.get('float_market_cap'),
         snap.get('price'),
         snap.get('amount'), provider, now_iso(), 'INFERRED',
         json.dumps(missing_fields, ensure_ascii=False), json.dumps(missing_reasons, ensure_ascii=False),
         availability, missing_reason, snap.get('source_function', provider), snap.get('name',''),
         is_latest, source_type, delay))


def repair_one(conn, item):
    code = item['code']
    # Level 1: tencent_direct 重试
    r = fetch_tencent_a_spot([code])
    if r.get('success') and r.get('data'):
        d = r['data'][0]
        if d.get('price') and d['price'] > 0:
            snap = {'code': code, 'name': d.get('name',''), 'price': d.get('price'),
                    'pe_ratio': d.get('pe_ratio'), 'pb_ratio': d.get('pb_ratio'),
                    'total_market_cap': d.get('total_market_cap'),
                    'amount': d.get('amount'), 'source_function': 'tencent_direct'}
            missing = []; reasons = []
            if snap['pe_ratio'] is None: missing.append('pe_ratio'); reasons.append('FIELD_EMPTY_OR_LOSS_MAKING')
            if snap['pb_ratio'] is None: missing.append('pb_ratio'); reasons.append('FIELD_EMPTY')
            if snap['total_market_cap'] is None: missing.append('total_market_cap'); reasons.append('FIELD_EMPTY')
            upsert(conn, code, snap, 'tencent_direct', 'AVAILABLE', '', missing, reasons)
            return {'code': code, 'status': 'REPAIRED', 'provider': 'tencent_direct'}
    # Level 2: 主项目 valuation_snapshots 历史复用
    hist = reuse_main_valuation(conn, code)
    if hist:
        snap = {'code': code, 'pe_ratio': hist.get('pe_ttm'), 'pb_ratio': hist.get('pb_mrk'),
                'market_cap': hist.get('market_cap'), 'close': hist.get('close'),
                'trade_date': hist.get('trade_date'), 'name': item.get('name','')}
        missing = []; reasons = []
        if snap['pe_ratio'] is None: missing.append('pe_ratio'); reasons.append('FIELD_EMPTY')
        if snap['pb_ratio'] is None: missing.append('pb_ratio'); reasons.append('FIELD_EMPTY')
        upsert(conn, code, snap, 'main_project_valuation_historical', 'AVAILABLE',
               'HISTORICAL_FALLBACK', missing, reasons,
               source_type='HISTORICAL_FALLBACK', is_latest=0)
        return {'code': code, 'status': 'HISTORICAL_FALLBACK', 'provider': 'main_project_valuation'}
    # Level 3: 主项目 daily_prices 最近 pe/pb
    dp = reuse_main_daily_pe_pb(conn, code)
    if dp and (dp.get('pe') or dp.get('pb') or dp.get('market_cap')):
        snap = {'code': code, 'pe_ratio': dp.get('pe'), 'pb_ratio': dp.get('pb'),
                'total_market_cap': dp.get('market_cap'), 'price': dp.get('close'),
                'trade_date': dp.get('trade_date'), 'name': item.get('name','')}
        missing = []; reasons = []
        if snap['pe_ratio'] is None: missing.append('pe_ratio'); reasons.append('FIELD_EMPTY')
        if snap['pb_ratio'] is None: missing.append('pb_ratio'); reasons.append('FIELD_EMPTY')
        upsert(conn, code, snap, 'main_project_daily_prices_historical', 'AVAILABLE',
               'HISTORICAL_FALLBACK', missing, reasons,
               source_type='HISTORICAL_FALLBACK', is_latest=0)
        return {'code': code, 'status': 'HISTORICAL_FALLBACK', 'provider': 'main_project_daily'}
    # Level 4: 保持 NULL
    upsert(conn, code, {'name': item.get('name',''), 'amount': None}, 'ALL_FAILED', 'TEMPORARY_FETCH_FAILED',
           'TENCENT_EMPTY_AND_NO_HISTORICAL',
           ['price','pe_ratio','pb_ratio','total_market_cap'],
           ['TEMPORARY_FETCH_FAILED','FIELD_EMPTY','FIELD_EMPTY','FIELD_EMPTY'],
           source_type='FAILED', is_latest=1)
    return {'code': code, 'status': 'FAILED', 'provider': 'ALL_FAILED'}


def coverage(conn):
    cur = conn.cursor()
    total = cur.execute("""SELECT COUNT(*) FROM stocks_staging_v2 s WHERE s.market='A'
        AND s.universe_source!='main_project_only' AND s.listing_status='ACTIVE'
        AND s.security_type IN ('A_SHARE_COMMON','B_SHARE')""").fetchone()[0]
    with_price = cur.execute("""SELECT COUNT(*) FROM valuation_snapshots_staging_v2 v JOIN stocks_staging_v2 s
        ON s.market=v.market AND s.code=v.code WHERE v.market='A' AND v.price IS NOT NULL AND v.price>0
        AND s.universe_source!='main_project_only' AND s.listing_status='ACTIVE'""").fetchone()[0]
    with_pe = cur.execute("""SELECT COUNT(*) FROM valuation_snapshots_staging_v2 v JOIN stocks_staging_v2 s
        ON s.market=v.market AND s.code=v.code WHERE v.market='A' AND v.pe_ratio IS NOT NULL
        AND s.universe_source!='main_project_only' AND s.listing_status='ACTIVE'""").fetchone()[0]
    with_pb = cur.execute("""SELECT COUNT(*) FROM valuation_snapshots_staging_v2 v JOIN stocks_staging_v2 s
        ON s.market=v.market AND s.code=v.code WHERE v.market='A' AND v.pb_ratio IS NOT NULL
        AND s.universe_source!='main_project_only' AND s.listing_status='ACTIVE'""").fetchone()[0]
    with_mv = cur.execute("""SELECT COUNT(*) FROM valuation_snapshots_staging_v2 v JOIN stocks_staging_v2 s
        ON s.market=v.market AND s.code=v.code WHERE v.market='A' AND v.total_market_cap IS NOT NULL AND v.total_market_cap>0
        AND s.universe_source!='main_project_only' AND s.listing_status='ACTIVE'""").fetchone()[0]
    print(f"\n== A股普通股票估值覆盖 (分母={total}) ==")
    print(f"  price: {with_price}/{total} = {with_price/total*100 if total else 0:.2f}% (门槛>=99%)")
    print(f"  PE:    {with_pe}/{total} = {with_pe/total*100 if total else 0:.2f}% (门槛>=95%)")
    print(f"  PB:    {with_pb}/{total} = {with_pb/total*100 if total else 0:.2f}% (门槛>=95%)")
    print(f"  市值:  {with_mv}/{total} = {with_mv/total*100 if total else 0:.2f}% (门槛>=95%)")
    return {'total': total, 'price': with_price, 'pe': with_pe, 'pb': with_pb, 'mv': with_mv}


def main():
    import argparse, random, time
    ap = argparse.ArgumentParser()
    ap.add_argument('--max-symbols', type=int, default=0)
    ap.add_argument('--start-after', default='')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    os.makedirs(REPORT_DIR, exist_ok=True)
    conn = connect(MAIN_DB)
    try:
        gaps = select_gaps(conn)
        if args.start_after:
            gaps = [g for g in gaps if g['code'] > args.start_after]
        if args.max_symbols:
            gaps = gaps[:args.max_symbols]
        print(f"Phase 4: A股估值缺口 {len(gaps)} 只", flush=True)
        if args.dry_run:
            for g in gaps[:5]: print(' ', g)
            return
        # 批量模式：100只调一次 tencent_a_spot（批量接口），一次写所有结果
        batch = 100
        results = []
        ok = 0; hist = 0; failed = 0
        for i in range(0, len(gaps), batch):
            sub = gaps[i:i+batch]
            codes = [g['code'] for g in sub]
            # Level 1: tencent_direct 批量
            r = fetch_tencent_a_spot(codes)
            got = {d['code']: d for d in (r.get('data') or [])} if r.get('success') else {}
            for g in sub:
                code = g['code']
                d = got.get(code)
                if d and d.get('price') and d['price'] > 0:
                    snap = {'code': code, 'name': d.get('name',''), 'price': d.get('price'),
                            'pe_ratio': d.get('pe_ratio'), 'pb_ratio': d.get('pb_ratio'),
                            'float_market_cap': d.get('float_market_cap'),
                            'total_market_cap': d.get('total_market_cap'),
                            'amount': d.get('amount'), 'source_function': 'tencent_direct'}
                    missing = []; reasons = []
                    if snap['pe_ratio'] is None: missing.append('pe_ratio'); reasons.append('FIELD_EMPTY_OR_LOSS_MAKING')
                    if snap['pb_ratio'] is None: missing.append('pb_ratio'); reasons.append('FIELD_EMPTY')
                    if snap['total_market_cap'] is None: missing.append('total_market_cap'); reasons.append('FIELD_EMPTY')
                    upsert(conn, code, snap, 'tencent_direct', 'AVAILABLE', '', missing, reasons)
                    results.append({'code': code, 'status': 'REPAIRED', 'provider': 'tencent_direct'})
                    ok += 1
                    continue
                # Level 2: 主项目 valuation_snapshots 历史复用
                hist_v = reuse_main_valuation(conn, code)
                if hist_v:
                    snap = {'code': code, 'pe_ratio': hist_v.get('pe_ttm'), 'pb_ratio': hist_v.get('pb_mrk'),
                            'total_market_cap': hist_v.get('market_cap'), 'price': hist_v.get('close'),
                            'trade_date': hist_v.get('trade_date'), 'name': g.get('name','')}
                    missing = []; reasons = []
                    if snap['pe_ratio'] is None: missing.append('pe_ratio'); reasons.append('FIELD_EMPTY')
                    if snap['pb_ratio'] is None: missing.append('pb_ratio'); reasons.append('FIELD_EMPTY')
                    upsert(conn, code, snap, 'main_project_valuation_historical', 'AVAILABLE',
                           'HISTORICAL_FALLBACK', missing, reasons,
                           source_type='HISTORICAL_FALLBACK', is_latest=0)
                    results.append({'code': code, 'status': 'HISTORICAL_FALLBACK', 'provider': 'main_project_valuation'})
                    hist += 1
                    continue
                # Level 3: 主项目 daily_prices 最近 pe/pb
                dp = reuse_main_daily_pe_pb(conn, code)
                if dp and (dp.get('pe') or dp.get('pb') or dp.get('market_cap')):
                    snap = {'code': code, 'pe_ratio': dp.get('pe'), 'pb_ratio': dp.get('pb'),
                            'total_market_cap': dp.get('market_cap'), 'price': dp.get('close'),
                            'trade_date': dp.get('trade_date'), 'name': g.get('name','')}
                    missing = []; reasons = []
                    if snap['pe_ratio'] is None: missing.append('pe_ratio'); reasons.append('FIELD_EMPTY')
                    if snap['pb_ratio'] is None: missing.append('pb_ratio'); reasons.append('FIELD_EMPTY')
                    upsert(conn, code, snap, 'main_project_daily_prices_historical', 'AVAILABLE',
                           'HISTORICAL_FALLBACK', missing, reasons,
                           source_type='HISTORICAL_FALLBACK', is_latest=0)
                    results.append({'code': code, 'status': 'HISTORICAL_FALLBACK', 'provider': 'main_project_daily'})
                    hist += 1
                    continue
                # Level 4: 保持 NULL
                upsert(conn, code, {'name': g.get('name',''), 'amount': None}, 'ALL_FAILED', 'TEMPORARY_FETCH_FAILED',
                       'TENCENT_EMPTY_AND_NO_HISTORICAL',
                       ['price','pe_ratio','pb_ratio','total_market_cap'],
                       ['TEMPORARY_FETCH_FAILED','FIELD_EMPTY','FIELD_EMPTY','FIELD_EMPTY'],
                       source_type='FAILED', is_latest=1)
                results.append({'code': code, 'status': 'FAILED', 'provider': 'ALL_FAILED'})
                failed += 1
            conn.commit()
            print(f"  {i+len(sub)}/{len(gaps)} repaired={ok} hist={hist} failed={failed}", flush=True)
            time.sleep(random.uniform(0.4, 0.9))
        conn.commit()
        csv_path = os.path.join(REPORT_DIR, 'a_share_valuation_gaps_repair.csv')
        with open(csv_path, 'w', newline='', encoding='utf-8-sig') as f:
            w = csv.DictWriter(f, fieldnames=['code','status','provider'])
            w.writeheader(); w.writerows(results)
        print(f"CSV: {csv_path}", flush=True)
        cov = coverage(conn)
    finally:
        conn.close()


if __name__ == '__main__':
    main()
