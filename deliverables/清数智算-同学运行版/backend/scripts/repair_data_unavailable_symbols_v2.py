# -*- coding: utf-8 -*-
"""
Phase 1：397 只 DATA_UNAVAILABLE 专项修复
================================================
397 只真实结构（Phase 0 分类后）：
  - A股 INVALID_SYMBOL (94污染中乱码): 51 只  → INVALID_SYMBOL_ARCHIVE
  - 94污染中其他非普通股: 22 只       → DELISTED_ARCHIVE / NON_EQUITY_NOT_APPLICABLE
  - universe 内 A股北交所 920xxx: 324 只  → 新浪 bj 快照抓 price → L1_BROWSABLE
  - HK 6 只 universe_source=main_project_only (94污染港股历史): MAIN_PROJECT_POLLUTION

provider 顺序（北交所 920xxx）：
  1. 新浪 bj 快照（price/open/high/low/volume，无 PE/PB/市值）
  2. tencent bj kline（多数仅 1 根，仅作辅助）
  3. PE/PB/市值 标 NOT_SUPPORTED_BY_PROVIDER

输出：reports/full_market_v2/data_unavailable_repair.csv
幂等：可重复执行，UPDATE 已分类记录。
"""
import csv, os, random, sqlite3, sys, time, argparse, json
from datetime import datetime, timezone

sys.path.insert(0, r"F:\tools\2.3lainghua\qszs-ai-finance-lab\qszs-akshare-lab")
import requests

MAIN_DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stock_agent.db")
REPORT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reports", "full_market_v2")

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36'
SINA = "http://hq.sinajs.cn/list="


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def connect(p):
    c = sqlite3.connect(p)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c


def _session():
    s = requests.Session()
    s.trust_env = False
    return s


def _sf(v):
    if v is None or v == '' or v == '-':
        return None
    try:
        return float(v)
    except (ValueError, TypeError):
        return None


def _si(v):
    f = _sf(v)
    return int(f) if f is not None else None


def fetch_sina_bj_spot(codes):
    """新浪北交所快照。codes=['920000',...] 用 bj 前缀。
       字段(逗号): 0=name,1=open,2=pre_close,3=price,4=high,5=low,
                  8=volume(shares),9=amount(CNY),30=date,31=time
       无 PE/PB/市值。
    """
    if not codes:
        return {"success": False, "error": "empty codes", "data": []}
    symbols = [f"bj{c}" for c in codes]
    url = f"{SINA}{','.join(symbols)}"
    try:
        s = _session()
        r = s.get(url, headers={'Referer': 'http://finance.sina.com.cn', 'User-Agent': UA}, timeout=12)
        r.encoding = 'gbk'
        results = []
        for line in r.text.strip().split('\n'):
            if '=""' in line or not line.strip():
                continue
            try:
                data = line.split('"')[1]
                fields = data.split(',')
                if len(fields) < 12:
                    continue
                var = line.split('="')[0]
                code = var.replace('var hq_str_bj', '')
                rec = {
                    "code": code, "name": fields[0],
                    "price": _sf(fields[3]), "open_price": _sf(fields[1]),
                    "pre_close": _sf(fields[2]), "high": _sf(fields[4]), "low": _sf(fields[5]),
                    "volume": _si(fields[8]) if len(fields) > 8 else None,
                    "amount": _sf(fields[9]) if len(fields) > 9 else None,
                    "change_pct": None,
                    "provider_timestamp": f"{fields[30]} {fields[31]}" if len(fields) > 31 and fields[30] else None,
                }
                if rec["price"] and rec["pre_close"] and rec["pre_close"] > 0:
                    rec["change_pct"] = round((rec["price"] - rec["pre_close"]) / rec["pre_close"] * 100, 2)
                results.append(rec)
            except (IndexError, ValueError):
                continue
        return {"success": len(results) > 0, "source": "sina_bj_spot", "data": results, "elapsed_ms": 0}
    except Exception as e:
        return {"success": False, "error": str(e), "source": "sina_bj_spot", "data": []}


def fetch_tencent_bj_kline(code, days=250):
    """tencent 北交所 K线（bj 前缀）。多数仅返回 1 根，仅作辅助。"""
    sym = f"bj{code}"
    url = f"http://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={sym},day,,,{days},qfq"
    try:
        s = _session()
        r = s.get(url, headers={'Referer': 'http://finance.qq.com', 'User-Agent': UA}, timeout=12)
        if r.status_code != 200:
            return {"success": False, "error": f"HTTP {r.status_code}", "data": []}
        d = r.json().get("data", {}).get(sym, {})
        k = d.get("qfqday", []) or d.get("day", [])
        records = []
        for item in k:
            if len(item) < 6:
                continue
            records.append({
                "trade_date": str(item[0]),
                "open": _sf(item[1]), "close": _sf(item[2]),
                "high": _sf(item[3]), "low": _sf(item[4]), "volume": _sf(item[5]),
            })
        return {"success": len(records) > 0, "data": records, "source": "tencent_bj_kline"}
    except Exception as e:
        return {"success": False, "error": str(e), "data": []}


def classify_397(conn):
    """将 397 只按 security_type/listing_status/universe_source 预分类"""
    cur = conn.cursor()
    rows = cur.execute("""SELECT s.market, s.code, s.name, s.exchange, s.security_type,
           s.listing_status, s.universe_source, s.valuation_applicable, s.kline_applicable
       FROM data_quality_staging_v2 dq JOIN stocks_staging_v2 s
       ON s.market=dq.market AND s.code=dq.code WHERE dq.readiness_level='DATA_UNAVAILABLE'""").fetchall()
    cls = []
    for r in rows:
        m, c, sec, lst, us = r['market'], r['code'], r['security_type'], r['listing_status'], r['universe_source']
        if sec == 'INVALID_SYMBOL':
            category = 'INVALID_SYMBOL_ARCHIVE'; action = 'KEEP_AS_INVALID'; provider = ''
        elif us == 'main_project_only' and sec in ('HK_MAIN_BOARD_EQUITY','A_SHARE_COMMON'):
            category = 'MAIN_PROJECT_POLLUTION'; action = 'KEEP_AS_POLLUTION_ARCHIVE'; provider = ''
        elif sec == 'DELISTED_EQUITY' or lst == 'DELISTED':
            category = 'DELISTED_ARCHIVE'; action = 'KEEP_DELISTED_HISTORY'; provider = ''
        elif sec in ('ETF','REIT','WARRANT','BOND','INDEX','FUND','CBBC'):
            category = 'NON_EQUITY_NOT_APPLICABLE'; action = 'MARK_NOT_APPLICABLE'; provider = ''
        elif m == 'A' and c.startswith('920') and us != 'main_project_only':
            category = 'BJ_NEW_LISTING_OR_INACTIVE'; action = 'SINA_BJ_SPOT'; provider = 'sina_bj_spot'
        elif sec in ('A_SHARE_COMMON','HK_MAIN_BOARD_EQUITY','B_SHARE') and lst == 'ACTIVE' and us != 'main_project_only':
            category = 'ACTIVE_FETCH_RETRY'; action = 'PROVIDER_RETRY'; provider = ''
        else:
            category = 'UNKNOWN_INACTIVE'; action = 'MARK_INACTIVE'; provider = ''
        cls.append({**dict(r), 'category': category, 'action': action, 'expected_provider': provider})
    return cls


def _upsert_snapshot(conn, market, code, snap, provider_used, availability, missing_reason,
                     missing_fields, missing_reasons, source_function):
    """幂等写入 valuation_snapshots_staging_v2。snap 字段含 price/change_pct/volume/amount 等。"""
    cur = conn.cursor()
    cur.execute("""INSERT OR REPLACE INTO valuation_snapshots_staging_v2
        (code, market, trade_date, pe_ratio, pb_ratio, total_market_cap, float_market_cap,
         price, change_pct, volume, amount, provider_used, fetched_at, unit_status,
         missing_fields, missing_reasons, availability_status, missing_reason, source_function, name, is_latest)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (code, market,
         snap.get('trade_date', '')[:10] if snap.get('trade_date') else snap.get('provider_timestamp','')[:10],
         snap.get('pe_ratio'), snap.get('pb_ratio'), snap.get('total_market_cap'), snap.get('float_market_cap'),
         snap.get('price'), snap.get('change_pct'), snap.get('volume'), snap.get('amount'),
         provider_used, now_iso(), 'INFERRED',
         json.dumps(missing_fields, ensure_ascii=False), json.dumps(missing_reasons, ensure_ascii=False),
         availability, missing_reason, source_function, snap.get('name',''), 1))


def _upsert_kline_rows(conn, market, code, rows, provider_used, source_function):
    """幂等写入 daily_prices_staging_v2 多行。rows: [{trade_date,open,high,low,close,volume}]"""
    cur = conn.cursor()
    cnt = 0
    for r in rows:
        td = str(r.get('trade_date',''))[:10]
        o = r.get('open'); h = r.get('high'); l = r.get('low'); c = r.get('close')
        if not all(isinstance(v,(int,float)) and v>0 for v in [o,h,l,c]):
            continue
        cur.execute("""INSERT OR IGNORE INTO daily_prices_staging_v2
            (code, market, trade_date, open, high, low, close, volume, amount, adjust,
             provider_used, source_function, fetched_at, unit_status)
            VALUES (?,?,?,?,?,?,?,?,?,'qfq',?,?,?,'INFERRED')""",
            (code, market, td, float(o), float(h), float(l), float(c),
             float(r.get('volume') or 0), r.get('amount'),
             provider_used, source_function, now_iso()))
        if cur.connection.total_changes and cur.rowcount:
            cnt += 1
    return cnt


def _mark_dq(conn, market, code, readiness, availability, missing_reason, provider_used):
    """幂等更新 data_quality_staging_v2"""
    conn.execute("""UPDATE data_quality_staging_v2 SET readiness_level=?, availability_status=?, missing_reason=?,
        provider_used=?, checked_at=datetime('now') WHERE market=? AND code=?""",
        (readiness, availability, missing_reason, provider_used, market, code))


def repair_bj(conn, items, dry_run=False):
    """北交所 920xxx：新浪 bj 快照抓 price → 写 valuation_snapshots_staging_v2"""
    cur = conn.cursor()
    codes = [it['code'] for it in items]
    print(f"  BJ 新浪快照: {len(codes)} 只")
    if dry_run:
        return {'attempted': len(codes), 'repaired': 0, 'failed': 0, 'sample': codes[:3]}
    batch = 80
    repaired = 0; failed = 0; provider_used = 'sina_bj_spot'
    missing_fields = ["pe_ratio","pb_ratio","total_market_cap","float_market_cap"]
    missing_reasons = ["NOT_SUPPORTED_BY_PROVIDER"]
    for i in range(0, len(codes), batch):
        sub = codes[i:i+batch]
        r = fetch_sina_bj_spot(sub)
        if not r['success']:
            failed += len(sub)
            for c in sub:
                cur.execute("""UPDATE valuation_snapshots_staging_v2 SET availability_status='TEMPORARY_FETCH_FAILED',
                    missing_reason=?, provider_used=?, fetched_at=?, source_function=? WHERE market='A' AND code=?""",
                    ('SINA_BJ_FETCH_FAILED', provider_used, now_iso(), 'sina_bj_spot', c))
                _mark_dq(conn, 'A', c, 'DATA_UNAVAILABLE', 'TEMPORARY_FETCH_FAILED', 'SINA_BJ_FETCH_FAILED', provider_used)
            time.sleep(0.5)
            continue
        got = {d['code']: d for d in r['data']}
        for idx, c in enumerate(sub):
            d = got.get(c)
            if d and d.get('price') and d['price'] > 0:
                _upsert_snapshot(conn, 'A', c, d, provider_used, 'AVAILABLE', '',
                                 missing_fields, missing_reasons, 'sina_bj_spot')
                # 辅助 tencent bj kline：仅前 80 只抽样验证（多数仅 1 根，避免 324 只串行超时）
                if repaired < 80:
                    tk = fetch_tencent_bj_kline(c, 250)
                    if tk['success'] and tk['data']:
                        _upsert_kline_rows(conn, 'A', c, tk['data'], 'tencent_bj_kline', 'tencent_bj_kline')
                _mark_dq(conn, 'A', c, 'L1_BROWSABLE', 'AVAILABLE', '', provider_used)
                repaired += 1
            else:
                failed += 1
                cur.execute("""UPDATE valuation_snapshots_staging_v2 SET availability_status='NO_MARKET_DATA',
                    missing_reason=?, provider_used=?, fetched_at=?, source_function=? WHERE market='A' AND code=?""",
                    ('SINA_BJ_NO_PRICE', provider_used, now_iso(), 'sina_bj_spot', c))
                _mark_dq(conn, 'A', c, 'DATA_UNAVAILABLE', 'NO_MARKET_DATA', 'SINA_BJ_NO_PRICE', provider_used)
        time.sleep(0.5)
    conn.commit()
    return {'attempted': len(codes), 'repaired': repaired, 'failed': failed}


def repair_archive(conn, items):
    """INVALID_SYMBOL / 94污染 / 退市 / 非普通股 → 标 archive"""
    cur = conn.cursor()
    for it in items:
        m, c, cat = it['market'], it['code'], it['category']
        if cat == 'INVALID_SYMBOL_ARCHIVE':
            avail, mr, ready = 'INVALID_SYMBOL', 'INVALID_SYMBOL_FORMAT', 'DATA_UNAVAILABLE'
        elif cat == 'MAIN_PROJECT_POLLUTION':
            avail, mr, ready = 'INACTIVE', 'NOT_IN_UNIVERSE_MAIN_PROJECT_POLLUTION', 'DATA_UNAVAILABLE'
        elif cat == 'DELISTED_ARCHIVE':
            avail, mr, ready = 'INACTIVE', 'DELISTED', 'DELISTED_ARCHIVE'
        elif cat == 'NON_EQUITY_NOT_APPLICABLE':
            avail, mr, ready = 'NOT_APPLICABLE', 'NON_EQUITY_NOT_APPLICABLE', 'DATA_UNAVAILABLE'
        else:
            avail, mr, ready = 'UNKNOWN', 'UNKNOWN_INACTIVE', 'DATA_UNAVAILABLE'
        cur.execute("""UPDATE valuation_snapshots_staging_v2 SET availability_status=?, missing_reason=?, fetched_at=?
            WHERE market=? AND code=?""", (avail, mr, now_iso(), m, c))
        _mark_dq(conn, m, c, ready, avail, mr, '')
    conn.commit()
    return len(items)


def write_csv(rows, csv_path):
    fields = ['market','code','name','security_type','listing_status','universe_source',
              'category','action','expected_provider','final_status','final_missing_reason','provider_used']
    with open(csv_path, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k,'') for k in fields})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--max-symbols', type=int, default=0)
    ap.add_argument('--start-after', default='')
    args = ap.parse_args()
    os.makedirs(REPORT_DIR, exist_ok=True)
    conn = connect(MAIN_DB)
    try:
        cls = classify_397(conn)
        print(f"Phase 1: 397 只分类")
        from collections import Counter
        cat = Counter(c['category'] for c in cls)
        for k, v in sorted(cat.items(), key=lambda x: -x[1]):
            print(f"  {k}: {v}")

        if args.dry_run:
            print("DRY RUN — 不写入")
            return

        # archive 类
        archive_cats = ['INVALID_SYMBOL_ARCHIVE','MAIN_PROJECT_POLLUTION','DELISTED_ARCHIVE','NON_EQUITY_NOT_APPLICABLE','UNKNOWN_INACTIVE']
        archive_items = [c for c in cls if c['category'] in archive_cats]
        n_arc = repair_archive(conn, archive_items)
        print(f"  Archive 标记: {n_arc}")

        # BJ 920xxx
        bj_items = [c for c in cls if c['category'] == 'BJ_NEW_LISTING_OR_INACTIVE']
        if args.start_after:
            started = False
            bj_items = [c for c in bj_items if c['code'] > args.start_after]
        if args.max_symbols and bj_items:
            bj_items = bj_items[:args.max_symbols]
        bj_res = repair_bj(conn, bj_items, dry_run=False) if bj_items else {'attempted':0,'repaired':0,'failed':0}
        print(f"  BJ 修复: {bj_res}")

        # 写 CSV（含最终状态）
        cur = conn.cursor()
        for c in cls:
            row = cur.execute("""SELECT v.availability_status, v.missing_reason, v.provider_used,
                   dq.readiness_level AS final_ready
                   FROM valuation_snapshots_staging_v2 v LEFT JOIN data_quality_staging_v2 dq
                   ON dq.market=v.market AND dq.code=v.code WHERE v.market=? AND v.code=?""",
                (c['market'], c['code'])).fetchone()
            if row:
                c['final_status'] = row['availability_status'] or row['final_ready']
                c['final_missing_reason'] = row['missing_reason'] or ''
                c['provider_used'] = row['provider_used'] or ''
            else:
                c['final_status'] = ''; c['final_missing_reason'] = ''; c['provider_used'] = ''
        csv_path = os.path.join(REPORT_DIR, 'data_unavailable_repair.csv')
        write_csv(cls, csv_path)
        print(f"CSV: {csv_path}")

        # 门槛
        total_active_common = conn.execute("""SELECT COUNT(*) FROM stocks_staging_v2 s
            WHERE s.universe_source!='main_project_only' AND s.listing_status='ACTIVE'
            AND s.security_type IN('A_SHARE_COMMON','HK_MAIN_BOARD_EQUITY','B_SHARE')""").fetchone()[0]
        da_active = conn.execute("""SELECT COUNT(*) FROM data_quality_staging_v2 dq JOIN stocks_staging_v2 s
            ON s.market=dq.market AND s.code=dq.code WHERE dq.readiness_level='DATA_UNAVAILABLE'
            AND s.universe_source!='main_project_only' AND s.listing_status='ACTIVE'
            AND s.security_type IN('A_SHARE_COMMON','HK_MAIN_BOARD_EQUITY','B_SHARE')""").fetchone()[0]
        pct = da_active / total_active_common * 100 if total_active_common else 0
        print(f"\n== Phase 1 门槛 ==")
        print(f"  active 普通股票 DATA_UNAVAILABLE: {da_active}/{total_active_common} = {pct:.3f}% (门槛 <=1%)")
        unk_mr = conn.execute("""SELECT COUNT(*) FROM data_quality_staging_v2 dq JOIN stocks_staging_v2 s
            ON s.market=dq.market AND s.code=dq.code WHERE dq.readiness_level='DATA_UNAVAILABLE'
            AND (dq.missing_reason IS NULL OR dq.missing_reason='' OR dq.missing_reason='UNKNOWN')""").fetchone()[0]
        print(f"  missing_reason UNKNOWN/空: {unk_mr} (门槛 =0)")
        pass1 = pct <= 1.0 and unk_mr == 0
        print(f"  → Phase 1 GATE: {'PASS' if pass1 else 'FAIL'}")
    finally:
        conn.close()


if __name__ == '__main__':
    main()
