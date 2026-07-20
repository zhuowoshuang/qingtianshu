# -*- coding: utf-8 -*-
"""
Phase 3：港股估值补强
====================
1. 先对 100 只港股普通股票做 probe（输出 raw field 映射表）
2. probe 通过后全市场港股普通股票估值回填
3. PB 规则：provider 直接返回才写入；当前 tencent_hk_spot [46]=english_name 非 PB → 全部 NOT_SUPPORTED_BY_PROVIDER
4. ETF/REIT/基金/权证/牛熊证：PE/PB 标 NOT_APPLICABLE，不计入普通股票 PE 覆盖率分母

输出：
  reports/full_market_v2/hk_valuation_probe_100.csv
  reports/full_market_v2/hk_valuation_coverage.csv
幂等：INSERT OR REPLACE。
"""
import argparse, csv, json, os, random, sqlite3, sys, time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # backend/
from app.services.data_provider.tencent_hk_quote_provider import fetch_hk_valuation_batch, probe_hk_fields

MAIN_DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stock_agent.db")
REPORT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reports", "full_market_v2")


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def connect(p):
    c = sqlite3.connect(p, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c


def upsert_valuation(conn, rec):
    """幂等写入 valuation_snapshots_staging_v2"""
    conn.execute("""INSERT OR REPLACE INTO valuation_snapshots_staging_v2
        (code, market, trade_date, pe_ratio, pb_ratio, total_market_cap, float_market_cap,
         price, change_pct, volume, amount, provider_used, fetched_at, unit_status,
         missing_fields, missing_reasons, availability_status, missing_reason, source_function, name, is_latest, valuation_source_type)
        VALUES (?, 'HK', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (rec['code'], now_iso()[:10], rec.get('pe_ratio'), rec.get('pb_ratio'),
         rec.get('total_market_cap'), rec.get('float_market_cap'),
         rec.get('price'), rec.get('change_pct'), rec.get('volume'), rec.get('amount'),
         rec.get('provider_used'), rec.get('fetched_at', now_iso()), rec.get('unit_status','INFERRED'),
         json.dumps(rec.get('missing_fields',[]), ensure_ascii=False),
         json.dumps(rec.get('missing_reasons',[]), ensure_ascii=False),
         rec.get('availability_status','AVAILABLE'), rec.get('missing_reason',''),
         rec.get('source_function','tencent_hk_spot'), rec.get('name',''),
         rec.get('is_latest',1), rec.get('valuation_source_type','REALTIME_SNAPSHOT')))


def mark_non_equity_not_applicable(conn, code):
    """ETF/REIT/基金/权证/牛熊证：PE/PB 标 NOT_APPLICABLE"""
    mf = ['pe_ratio','pb_ratio','total_market_cap','float_market_cap']
    mr = ['NOT_APPLICABLE','NOT_APPLICABLE','NOT_APPLICABLE','NOT_APPLICABLE']
    conn.execute("""INSERT OR REPLACE INTO valuation_snapshots_staging_v2
        (code, market, pe_ratio, pb_ratio, total_market_cap, float_market_cap,
         provider_used, fetched_at, unit_status, missing_fields, missing_reasons,
         availability_status, missing_reason, source_function, is_latest, valuation_source_type)
        VALUES (?, 'HK', NULL, NULL, NULL, NULL, 'not_applicable', ?, 'INFERRED', ?, ?, 'NOT_APPLICABLE', 'NON_EQUITY_NOT_APPLICABLE', 'rule_based', 1, 'NOT_APPLICABLE')""",
        (code, now_iso(), json.dumps(mf), json.dumps(mr)))


def select_targets(conn, limit, start_after, exclude_done):
    """港股普通股票 (HK_MAIN_BOARD_EQUITY, ACTIVE, universe 内)"""
    cur = conn.cursor()
    where = ["s.universe_source!='main_project_only'", "s.market='HK'", "s.listing_status='ACTIVE'", "s.security_type='HK_MAIN_BOARD_EQUITY'"]
    params = []
    if start_after:
        where.append("s.code>?"); params.append(start_after)
    if exclude_done:
        where.append("v.code IS NULL")
    sql = f"""SELECT s.code,s.name FROM stocks_staging_v2 s
        LEFT JOIN valuation_snapshots_staging_v2 v ON v.market=s.market AND v.code=s.code AND v.availability_status='AVAILABLE'
        WHERE {' AND '.join(where)} ORDER BY s.code"""
    if limit:
        sql += f" LIMIT {int(limit)}"
    return [dict(r) for r in cur.execute(sql, params).fetchall()]


def probe_phase(conn, n=100):
    os.makedirs(REPORT_DIR, exist_ok=True)
    targets = select_targets(conn, n, '', False)
    if not targets:
        print("probe: 无港股普通股票候选"); return False, {}
    random.seed(321)
    sample = random.sample(targets, min(n, len(targets)))
    codes = [t['code'] for t in sample]
    print(f"Phase 3 probe: {len(codes)} 只港股普通股票")
    probe = probe_hk_fields(codes)
    # 输出 raw field 映射表 CSV
    csv_path = os.path.join(REPORT_DIR, 'hk_valuation_probe_100.csv')
    fields = ['code','name','len','price','pe','total_mv_yi','circ_mv_yi','f46_english','currency']
    with open(csv_path, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for s in probe.get('raw_samples', []):
            w.writerow({k: s.get(k,'') for k in fields})
    # probe 门槛
    lengths = probe['raw_field_lengths']
    norm = probe
    print(f"  raw field lengths: min={lengths['min']} max={lengths['max']} distinct={lengths['distinct'][:10]}")
    print(f"  normalized: total={norm['normalized_count']} with_price={norm['normalized_with_price']} with_pe={norm['normalized_with_pe']} with_total_mv={norm['normalized_with_total_mv']}")
    pass_probe = (norm['normalized_with_price'] / norm['normalized_count'] * 100 >= 95 if norm['normalized_count'] else False)
    print(f"  → probe GATE: {'PASS' if pass_probe else 'FAIL'} (price覆盖率>=95%)")
    # 写 probe 结果文件
    log = os.path.join(REPORT_DIR, 'hk_valuation_probe_100.json')
    with open(log, 'w', encoding='utf-8') as f:
        json.dump({'pass': pass_probe, 'probe': {k: v for k, v in probe.items() if k != 'raw_samples'},
                   'sample_codes': codes, 'generated_at': now_iso()}, f, ensure_ascii=False, indent=2)
    print(f"  CSV: {csv_path}")
    print(f"  JSON: {log}")
    return pass_probe, probe


def backfill_phase(conn, start_after='', max_symbols=0):
    targets = select_targets(conn, max_symbols if max_symbols else 0, start_after, True)
    print(f"Phase 3 backfill: {len(targets)} 只港股普通股票待补")
    if not targets:
        return {'attempted': 0, 'ok': 0, 'fail': 0}
    batch = 60
    ok = 0; fail = 0
    for i in range(0, len(targets), batch):
        sub = targets[i:i+batch]
        codes = [t['code'] for t in sub]
        recs = fetch_hk_valuation_batch(codes)
        got = {r['code']: r for r in recs}
        for c in codes:
            r = got.get(c)
            if r and r.get('price') and r['price'] > 0:
                upsert_valuation(conn, r); ok += 1
            else:
                if r:
                    upsert_valuation(conn, r)
                fail += 1
        conn.commit()
        print(f"  {i+len(sub)}/{len(targets)} ok={ok} fail={fail}", flush=True)
        time.sleep(random.uniform(0.5, 1.2))
    return {'attempted': len(targets), 'ok': ok, 'fail': fail}


def mark_non_equities(conn):
    """港股非普通股票（ETF/REIT/基金/权证/牛熊证等）标 NOT_APPLICABLE"""
    cur = conn.cursor()
    rows = cur.execute("""SELECT s.code, s.security_type FROM stocks_staging_v2 s
        WHERE s.market='HK' AND s.universe_source!='main_project_only'
        AND s.security_type NOT IN ('HK_MAIN_BOARD_EQUITY','HK_GEM_EQUITY','DELISTED_EQUITY')""").fetchall()
    n = 0
    for r in rows:
        mark_non_equity_not_applicable(conn, r['code']); n += 1
    conn.commit()
    print(f"港股非普通股票标 NOT_APPLICABLE: {n} 只")
    return n


def coverage(conn):
    cur = conn.cursor()
    total = cur.execute("""SELECT COUNT(*) FROM stocks_staging_v2 s WHERE s.market='HK'
        AND s.universe_source!='main_project_only' AND s.listing_status='ACTIVE'
        AND s.security_type='HK_MAIN_BOARD_EQUITY'""").fetchone()[0]
    with_price = cur.execute("""SELECT COUNT(*) FROM valuation_snapshots_staging_v2 v JOIN stocks_staging_v2 s
        ON s.market=v.market AND s.code=v.code WHERE v.market='HK' AND v.price IS NOT NULL AND v.price>0
        AND s.universe_source!='main_project_only' AND s.listing_status='ACTIVE' AND s.security_type='HK_MAIN_BOARD_EQUITY'""").fetchone()[0]
    with_pe = cur.execute("""SELECT COUNT(*) FROM valuation_snapshots_staging_v2 v JOIN stocks_staging_v2 s
        ON s.market=v.market AND s.code=v.code WHERE v.market='HK' AND v.pe_ratio IS NOT NULL
        AND s.universe_source!='main_project_only' AND s.listing_status='ACTIVE' AND s.security_type='HK_MAIN_BOARD_EQUITY'""").fetchone()[0]
    with_mv = cur.execute("""SELECT COUNT(*) FROM valuation_snapshots_staging_v2 v JOIN stocks_staging_v2 s
        ON s.market=v.market AND s.code=v.code WHERE v.market='HK' AND v.total_market_cap IS NOT NULL AND v.total_market_cap>0
        AND s.universe_source!='main_project_only' AND s.listing_status='ACTIVE' AND s.security_type='HK_MAIN_BOARD_EQUITY'""").fetchone()[0]
    with_fmv = cur.execute("""SELECT COUNT(*) FROM valuation_snapshots_staging_v2 v JOIN stocks_staging_v2 s
        ON s.market=v.market AND s.code=v.code WHERE v.market='HK' AND v.float_market_cap IS NOT NULL AND v.float_market_cap>0
        AND s.universe_source!='main_project_only' AND s.listing_status='ACTIVE' AND s.security_type='HK_MAIN_BOARD_EQUITY'""").fetchone()[0]
    pb_fake = cur.execute("""SELECT COUNT(*) FROM valuation_snapshots_staging_v2 WHERE market='HK' AND pb_ratio IS NOT NULL""").fetchone()[0]
    print(f"\n== 港股普通股票估值覆盖 (分母={total}) ==")
    print(f"  price: {with_price}/{total} = {with_price/total*100 if total else 0:.2f}% (门槛>=98%)")
    print(f"  PE:    {with_pe}/{total} = {with_pe/total*100 if total else 0:.2f}% (门槛>=80%)")
    print(f"  总市值: {with_mv}/{total} = {with_mv/total*100 if total else 0:.2f}% (门槛>=80%)")
    print(f"  流通市值: {with_fmv}/{total} = {with_fmv/total*100 if total else 0:.2f}% (门槛>=70%)")
    print(f"  PB 伪造: {pb_fake} (门槛=0)")
    return {'total': total, 'price': with_price, 'pe': with_pe, 'total_mv': with_mv, 'float_mv': with_fmv, 'pb_fake': pb_fake}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--probe', action='store_true')
    ap.add_argument('--backfill', action='store_true')
    ap.add_argument('--mark-non-equity', action='store_true')
    ap.add_argument('--start-after', default='')
    ap.add_argument('--max-symbols', type=int, default=0)
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    os.makedirs(REPORT_DIR, exist_ok=True)
    conn = connect(MAIN_DB)
    try:
        if args.dry_run:
            t = select_targets(conn, 5, '', False)
            print(f"DRY RUN: HK 普通股票候选 {len(t)} 只样本")
            for x in t: print(' ', x)
            return
        if args.probe:
            probe_phase(conn, 100)
            return
        if args.mark_non_equity:
            mark_non_equities(conn)
            return
        if args.backfill:
            mark_non_equities(conn)
            r = backfill_phase(conn, args.start_after, args.max_symbols)
            print(f"backfill: {r}")
            cov = coverage(conn)
            return
        print("请指定 --probe / --backfill / --mark-non-equity")
    finally:
        conn.close()


if __name__ == '__main__':
    main()
