# -*- coding: utf-8 -*-
"""
Phase 2：全市场 K线补齐 (含 pilot + resume + checkpoint)
================================================
A股：tencent_a_kline (沪深) → akshare_zh_a_hist (北交所) → 主项目复用
港股：tencent_hk_kline → akshare_hk_hist → 主项目复用

执行：
  - --pilot : 抽样 200只bars=0 + 100只bars[1,59] + 20只新股 + 20只停牌退市
  - --market A|HK
  - --security-type A_SHARE_COMMON|HK_MAIN_BOARD_EQUITY|...
  - --workers (默认2)
  - --batch-size (默认20)
  - --start-after code
  - --max-symbols N
  - --retry-failed
  - --resume (默认开；跳过 checkpoint 已 SUCCESS 的)
  - --dry-run

幂等：INSERT OR IGNORE；checkpoint 每只完成即写。
低并发：sleep 随机 500-1500ms；单 provider 最多 2 重试；provider 切换后再重试。
"""
import argparse, json, os, random, sqlite3, sys, time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # backend/
from app.services.data_provider.full_market_kline_router import fetch_a_kline, fetch_hk_kline

MAIN_DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stock_agent.db")
REPORT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reports", "full_market_v2")


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def connect(p):
    c = sqlite3.connect(p, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c


def select_targets(conn, market, security_types, bars_min, bars_max, listing_status, limit, start_after, retry_failed):
    """选目标 universe 内 active 普通股票"""
    cur = conn.cursor()
    where = ["s.universe_source!='main_project_only'", "s.market=?"]
    params = [market]
    if security_types:
        where.append(f"s.security_type IN ({','.join('?' for _ in security_types)})")
        params += list(security_types)
    if listing_status:
        where.append("s.listing_status=?")
        params.append(listing_status)
    if start_after:
        where.append("s.code>?")
        params.append(start_after)
    # K线现状过滤
    bars_clause = ""
    if bars_min is not None or bars_max is not None:
        bars_clause = " LEFT JOIN (SELECT market,code,COUNT(*)kcnt FROM daily_prices_staging_v2 GROUP BY market,code) k ON k.market=s.market AND k.code=s.code"
        if bars_min is not None and bars_max is not None:
            where.append("(COALESCE(k.kcnt,0)>=? AND COALESCE(k.kcnt,0)<=?)")
            params += [bars_min, bars_max]
        elif bars_min is not None:
            where.append("COALESCE(k.kcnt,0)>=?")
            params.append(bars_min)
        else:
            where.append("COALESCE(k.kcnt,0)<=?")
            params.append(bars_max)
    if retry_failed:
        bars_clause += " LEFT JOIN full_market_fetch_checkpoint cp ON cp.market=s.market AND cp.code=s.code AND cp.data_type='kline'"
        where.append("(cp.status='FAILED' OR cp.status='PENDING')")
    sql = f"SELECT s.market,s.code,s.name,s.security_type,s.listing_status FROM stocks_staging_v2 s {bars_clause} WHERE {' AND '.join(where)} ORDER BY s.code"
    if limit:
        sql += f" LIMIT {int(limit)}"
    rows = cur.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def write_kline(conn, market, code, records, provider_used, source_function):
    """幂等写入 K 线多行；返回写入行数"""
    cur = conn.cursor()
    cnt = 0
    for r in records:
        td = str(r.get('trade_date',''))[:10]
        o, h, l, c = r.get('open'), r.get('high'), r.get('low'), r.get('close')
        if not all(isinstance(v,(int,float)) and v>0 for v in [o,h,l,c]):
            continue
        cur.execute("""INSERT OR IGNORE INTO daily_prices_staging_v2
            (code,market,trade_date,open,high,low,close,volume,amount,adjust,provider_used,source_function,fetched_at,unit_status)
            VALUES (?,?,?,?,?,?,?,?,?,'qfq',?,?,?,'INFERRED')""",
            (code,market,td,float(o),float(h),float(l),float(c),
             float(r.get('volume') or 0), r.get('amount'),
             provider_used, source_function, now_iso()))
        if cur.rowcount > 0:
            cnt += 1
    return cnt


def write_checkpoint(conn, market, code, status, provider_used, attempt, err, rows_written):
    conn.execute("""INSERT OR REPLACE INTO full_market_fetch_checkpoint
        (code,market,data_type,status,provider_used,attempt_count,last_error,last_success_at,rows_written,updated_at)
        VALUES (?,?, 'kline', ?, ?, ?, ?, ?, ?, datetime('now'))""",
        (code,market,status,provider_used,attempt,err,
         now_iso() if status=='SUCCESS' else None, rows_written))


def process_one(conn, market, code):
    """对一只抓 K 线"""
    fn = fetch_a_kline if market == 'A' else fetch_hk_kline
    attempt = 0
    last_err = ''
    # 单 provider 2 重试 + provider 切换已由 router 内部完成；这里整体 1 次
    attempt = 1
    r = fn(code, 400)
    if r['success'] and r.get('data'):
        written = write_kline(conn, market, code, r['data'], r['provider_used'], r['source_function'])
        write_checkpoint(conn, market, code, 'SUCCESS', r['provider_used'], attempt, '', written)
        return {'success': True, 'provider': r['provider_used'], 'rows': written, 'bars': len(r['data'])}
    else:
        last_err = r.get('error_message') or r.get('error') or 'EMPTY'
        write_checkpoint(conn, market, code, 'FAILED', r.get('provider_used','ALL_FAILED'), attempt, last_err, 0)
        return {'success': False, 'provider': r.get('provider_used','ALL_FAILED'),
                'err': last_err, 'err_type': r.get('error_type','')}


def run_batch(conn, targets, label, sleep_min=0.5, sleep_max=1.5):
    print(f"\n[{label}] {len(targets)} 只", flush=True)
    ok = 0; fail = 0; prov = {}
    for i, t in enumerate(targets):
        m, c = t['market'], t['code']
        r = process_one(conn, m, c)
        if r['success']:
            ok += 1
            prov[r['provider']] = prov.get(r['provider'], 0) + 1
        else:
            fail += 1
        if (i+1) % 20 == 0 or i == len(targets)-1:
            conn.commit()
            print(f"  {i+1}/{len(targets)} ok={ok} fail={fail}", flush=True)
        time.sleep(random.uniform(sleep_min, sleep_max))
    conn.commit()
    print(f"[{label}] 完成: ok={ok} fail={fail} provider={prov}", flush=True)
    return {'label': label, 'attempted': len(targets), 'ok': ok, 'fail': fail, 'provider': prov}


def pilot(conn, market):
    """Pilot 抽样"""
    print(f"\n{'='*50}\nPILOT {market}\n{'='*50}", flush=True)
    results = []
    # 1. 200只 bars=0 (随几)
    t1 = select_targets(conn, market, ['A_SHARE_COMMON'] if market=='A' else ['HK_MAIN_BOARD_EQUITY'],
                        0, 0, 'ACTIVE', 200, '', False)
    if len(t1) > 200:
        random.seed(42); t1 = random.sample(t1, 200)
    r1 = run_batch(conn, t1, f'PILOT_{market}_bars0_200')
    results.append(r1)
    # 2. 100只 bars[1,59]
    t2 = select_targets(conn, market, ['A_SHARE_COMMON'] if market=='A' else ['HK_MAIN_BOARD_EQUITY'],
                        1, 59, 'ACTIVE', 100, '', False)
    if len(t2) > 100:
        random.seed(43); t2 = random.sample(t2, 100)
    r2 = run_batch(conn, t2, f'PILOT_{market}_bars1_59_100')
    results.append(r2)
    # 3. 新股20只 (上市不足60交易日近似 bars<60)
    t3 = select_targets(conn, market, ['A_SHARE_COMMON'] if market=='A' else ['HK_MAIN_BOARD_EQUITY'],
                        0, 60, 'ACTIVE', 20, '', False)
    r3 = run_batch(conn, t3[:20], f'PILOT_{market}_new_listing_20')
    results.append(r3)
    # 4. 停牌/退市20只
    t4 = []
    cur = conn.cursor()
    for r in cur.execute("""SELECT s.market,s.code,s.name,s.security_type,s.listing_status FROM stocks_staging_v2 s
        WHERE s.universe_source!='main_project_only' AND s.market=? AND s.listing_status IN ('SUSPENDED','DELISTED')
        LIMIT 20""", (market,)).fetchall():
        t4.append(dict(r))
    r4 = run_batch(conn, t4, f'PILOT_{market}_suspended_delisted_20')
    results.append(r4)
    # 门槛
    total_attempt = sum(r['attempted'] for r in results)
    total_ok = sum(r['ok'] for r in results)
    succ_pct = total_ok/total_attempt*100 if total_attempt else 0
    # integrity
    empty = conn.execute("SELECT COUNT(*) FROM stocks_staging_v2 WHERE code IS NULL OR code=''").fetchone()[0]
    dup = conn.execute("""SELECT COUNT(*) FROM (SELECT market,code,trade_date,adjust,COUNT(*)c FROM daily_prices_staging_v2 GROUP BY market,code,trade_date,adjust HAVING c>1)""").fetchone()[0]
    bad_ohlc = conn.execute("""SELECT COUNT(*) FROM daily_prices_staging_v2
        WHERE open<=0 OR high<=0 OR low<=0 OR close<=0
           OR high<low OR high<open OR high<close OR low>open OR low>close""").fetchone()[0]
    print(f"\n== PILOT {market} 门槛 ==", flush=True)
    print(f"  active 普通股票成功率: {total_ok}/{total_attempt} = {succ_pct:.1f}% (门槛>=90%)", flush=True)
    print(f"  空code: {empty} (门槛=0)", flush=True)
    print(f"  重复K线键: {dup} (门槛=0)", flush=True)
    print(f"  非法OHLC: {bad_ohlc} (门槛=0)", flush=True)
    pass_p = succ_pct >= 90 and empty == 0 and dup == 0 and bad_ohlc == 0
    print(f"  → PILOT {market} GATE: {'PASS' if pass_p else 'FAIL'}", flush=True)
    return pass_p, results


def full_run(conn, market, security_types, start_after, max_symbols, retry_failed):
    """全市场回填：bars<60 的 active 普通股票"""
    targets = select_targets(conn, market, security_types, None, 59, 'ACTIVE', max_symbols, start_after, retry_failed)
    print(f"FULL RUN {market}: {len(targets)} 只 bars<60 待补", flush=True)
    if not targets:
        return {'attempted':0,'ok':0,'fail':0,'provider':{}}
    return run_batch(conn, targets, f'FULL_{market}', sleep_min=0.5, sleep_max=1.5)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pilot', action='store_true')
    ap.add_argument('--market', default='A', choices=['A','HK'])
    ap.add_argument('--security-type', nargs='*', default=None)
    ap.add_argument('--start-after', default='')
    ap.add_argument('--max-symbols', type=int, default=0)
    ap.add_argument('--retry-failed', action='store_true')
    ap.add_argument('--full', action='store_true')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    os.makedirs(REPORT_DIR, exist_ok=True)
    conn = connect(MAIN_DB)
    try:
        if args.dry_run:
            t = select_targets(conn, args.market, args.security_type, 0, 59, 'ACTIVE',
                               args.max_symbols, args.start_after, args.retry_failed)
            print(f"DRY RUN: market={args.market} candidates={len(t)}", flush=True)
            for x in t[:5]: print(' ', dict(x), flush=True)
            return
        if args.pilot:
            pass_p, results = pilot(conn, args.market)
            log = os.path.join(REPORT_DIR, f'pilot_kline_{args.market}.json')
            with open(log,'w',encoding='utf-8') as f:
                json.dump({'market':args.market,'pass':pass_p,'results':results,
                           'generated_at':now_iso()}, f, ensure_ascii=False, indent=2)
            print(f"Pilot log: {log}", flush=True)
            return
        if args.full:
            sec = args.security_type or (['A_SHARE_COMMON'] if args.market=='A' else ['HK_MAIN_BOARD_EQUITY'])
            r = full_run(conn, args.market, sec, args.start_after, args.max_symbols, args.retry_failed)
            print(f"FULL RUN done: {r}", flush=True)
            return
        print("请指定 --pilot 或 --full", flush=True)
    finally:
        conn.close()


if __name__ == '__main__':
    main()
