"""
全市场快照回填 - 使用腾讯/新浪HTTP直连，批量获取PE/PB/市值
"""
import sys, os, json, argparse, sqlite3, time, random, logging
from datetime import datetime
import requests

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
logger = logging.getLogger(__name__)

MAIN_DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stock_agent.db")

USER_AGENTS = [
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36',
]

def safe_f(v):
    if v is None or v == '' or v == '-': return None
    try: return float(v)
    except: return None

def safe_i(v):
    f = safe_f(v)
    return int(f) if f is not None else None

def a_symbol(code):
    c = str(code).strip()
    return f"sh{c}" if c.startswith(('6','5','9')) else f"sz{c}"

def http_session():
    s = requests.Session()
    s.trust_env = False
    return s

def fetch_tencent_a_spot(codes):
    """腾讯A股快照 - 含PE/PB/市值"""
    symbols = [a_symbol(c) for c in codes]
    url = f"http://qt.gtimg.cn/q={','.join(symbols)}"
    try:
        s = http_session()
        r = s.get(url, headers={'Referer': 'http://finance.qq.com', 'User-Agent': USER_AGENTS[1]}, timeout=10)
        r.encoding = 'gbk'
        results = []
        for line in r.text.strip().split('\n'):
            if '="""' in line or '=""' in line:
                continue
            try:
                data = line.split('"')[1]
                fields = data.split('~')
                if len(fields) < 45: continue
                code = fields[2]
                name = fields[1]
                vol_raw = safe_i(fields[6])
                volume = vol_raw * 100 if vol_raw else None
                circ_mv = safe_f(fields[44]) if len(fields) > 44 else None
                total_mv = safe_f(fields[45]) if len(fields) > 45 else None
                results.append({
                    "code": code, "name": name,
                    "price": safe_f(fields[3]),
                    "change_pct": safe_f(fields[32]),
                    "volume": volume,
                    "pe_ratio": safe_f(fields[39]) if len(fields) > 39 else None,
                    "pb_ratio": safe_f(fields[46]) if len(fields) > 46 else None,
                    "total_market_cap": total_mv * 1e8 if total_mv else None,
                    "float_market_cap": circ_mv * 1e8 if circ_mv else None,
                    "open": safe_f(fields[5]),
                    "high": safe_f(fields[33]) if len(fields) > 33 else None,
                    "low": safe_f(fields[34]) if len(fields) > 34 else None,
                    "pre_close": safe_f(fields[4]),
                    "source": "tencent_direct",
                })
            except (IndexError, ValueError):
                continue
        return {"success": True, "source": "tencent_direct", "data": results}
    except Exception as e:
        return {"success": False, "error": str(e), "source": "tencent_direct", "data": []}

def fetch_sina_hk_spot(codes):
    """新浪港股快照 - 无PE/PB"""
    symbols = [f"hk{c}" for c in codes]
    url = f"http://hq.sinajs.cn/list={','.join(symbols)}"
    try:
        s = http_session()
        r = s.get(url, headers={'Referer': 'http://finance.sina.com.cn', 'User-Agent': USER_AGENTS[0]}, timeout=15)
        try: r.encoding = 'gbk'
        except: r.encoding = 'utf-8'
        results = []
        for line in r.text.strip().split('\n'):
            if '=""' in line: continue
            try:
                data = line.split('"')[1]
                fields = data.split(',')
                if len(fields) < 12: continue
                code = line.split('_hk')[1].split('=')[0] if '_hk' in line else ""
                results.append({
                    "code": code, "name": fields[0],
                    "price": safe_f(fields[5]) or safe_f(fields[6]),
                    "change_pct": safe_f(fields[7]) if len(fields) > 7 else None,
                    "volume": safe_i(fields[11]) if len(fields) > 11 else None,
                    "open": safe_f(fields[1]),
                    "high": safe_f(fields[3]),
                    "low": safe_f(fields[4]),
                    "pre_close": safe_f(fields[2]),
                    "pe_ratio": None, "pb_ratio": None,
                    "total_market_cap": None, "float_market_cap": None,
                    "source": "sina_hk_direct",
                })
            except (IndexError, ValueError):
                continue
        return {"success": True, "source": "sina_hk_direct", "data": results}
    except Exception as e:
        return {"success": False, "error": str(e), "source": "sina_hk_direct", "data": []}

def fetch_batch(conn, market, codes, sleep_ms=500):
    """Fetch snapshots in batches of 50"""
    batch_size = 50
    total = 0
    for i in range(0, len(codes), batch_size):
        batch = codes[i:i+batch_size]
        if market == 'A':
            result = fetch_tencent_a_spot(batch)
        else:
            result = fetch_sina_hk_spot(batch)

        for item in result.get('data', []):
            code = item['code']
            missing = []
            if not item.get('pe_ratio'): missing.append('pe_ratio')
            if not item.get('pb_ratio'):
                missing.append('pb_ratio(NOT_SUPPORTED)' if market == 'HK' else 'pb_ratio')
            if not item.get('total_market_cap'): missing.append('total_market_cap')

            try:
                conn.execute("""INSERT OR REPLACE INTO valuation_snapshots_staging_v2
                    (code,market,trade_date,pe_ratio,pb_ratio,total_market_cap,float_market_cap,provider_used,fetched_at,unit_status,missing_fields,missing_reasons)
                    VALUES (?,?,?,?,?,?,?,?,datetime('now'),'INFERRED',?,?)""",
                    (code, market, datetime.now().strftime('%Y-%m-%d'),
                     item.get('pe_ratio'), item.get('pb_ratio'),
                     item.get('total_market_cap'), item.get('float_market_cap'),
                     item.get('source', 'unknown'), json.dumps(missing), '[]'))
                total += 1

                # Update checkpoint
                conn.execute("""INSERT OR REPLACE INTO full_market_fetch_checkpoint VALUES (?,?,?,'SUCCESS',?,1,NULL,datetime('now'),1,datetime('now'))""",
                             (code, market, 'snapshot', item.get('source', '')))
            except Exception as e:
                conn.execute("""INSERT OR REPLACE INTO full_market_fetch_checkpoint VALUES (?,?,?,'FAILED_RETRYABLE',?,1,?,NULL,0,datetime('now'))""",
                             (code, market, 'snapshot', item.get('source', 'unknown'), str(e)[:200]))

        conn.commit()
        logger.info(f"  Batch {i//batch_size+1}: fetched {len(result['data'])} from {result['source']} (total={total})")
        time.sleep(sleep_ms / 1000.0)
    return total

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--market", choices=['A','HK','ALL'], default='ALL')
    parser.add_argument("--max-symbols", type=int, default=100, help="Max symbols per market (pilot=100)")
    parser.add_argument("--sleep-ms", type=int, default=500)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    conn = sqlite3.connect(MAIN_DB)
    conn.row_factory = sqlite3.Row

    markets = ['A', 'HK'] if args.market == 'ALL' else [args.market]
    total_fetched = 0

    for market in markets:
        # Find stocks needing snapshots
        query = """SELECT s.code FROM stocks_staging_v2 s
            LEFT JOIN valuation_snapshots_staging_v2 v ON v.market=s.market AND v.code=s.code
            WHERE s.market=? AND s.listing_status='ACTIVE' AND v.code IS NULL"""
        if args.resume:
            query += " AND s.code NOT IN (SELECT code FROM full_market_fetch_checkpoint WHERE market=? AND data_type='snapshot' AND status='SUCCESS')"
        query += " ORDER BY s.code LIMIT ?"

        codes = [r['code'] for r in conn.execute(query, (market, market, args.max_symbols) if args.resume else (market, args.max_symbols)).fetchall()]

        if not codes:
            logger.info(f"Market {market}: No stocks need snapshots (all already covered)")
            continue

        logger.info(f"Market {market}: {len(codes)} stocks need snapshots")
        if args.dry_run:
            logger.info(f"DRY RUN: Would fetch {len(codes)} stocks for {market}")
            continue

        fetched = fetch_batch(conn, market, codes, args.sleep_ms)
        total_fetched += fetched
        logger.info(f"Market {market}: Fetched {fetched}/{len(codes)} snapshots")

    # Regenerate data quality for fetched stocks
    if not args.dry_run and total_fetched > 0:
        logger.info("Regenerating data quality...")
        conn.executescript("""
            UPDATE data_quality_staging_v2 SET
                snapshot_status = 'READY',
                valuation_status = CASE WHEN missing_fields='[]' OR missing_fields='[\"pb_ratio(NOT_SUPPORTED)\"]' THEN 'PARTIAL' ELSE 'READY' END,
                readiness_level = CASE
                    WHEN kline_status='READY' AND valuation_status='READY' THEN 'L2_ANALYZABLE'
                    WHEN kline_status='READY' THEN 'L2_ANALYZABLE_WITH_LIMITATION'
                    ELSE 'L1_BROWSABLE'
                END,
                checked_at = datetime('now')
            WHERE (market, code) IN (
                SELECT market, code FROM valuation_snapshots_staging_v2 WHERE fetched_at >= datetime('now','-1 hour')
            )
        """)
        conn.commit()

    # Summary
    total = conn.execute("SELECT COUNT(*) FROM valuation_snapshots_staging_v2").fetchone()[0]
    a_cnt = conn.execute("SELECT COUNT(*) FROM valuation_snapshots_staging_v2 WHERE market='A'").fetchone()[0]
    hk_cnt = conn.execute("SELECT COUNT(*) FROM valuation_snapshots_staging_v2 WHERE market='HK'").fetchone()[0]
    dq = conn.execute("SELECT readiness_level, COUNT(*) FROM data_quality_staging_v2 GROUP BY readiness_level").fetchall()
    logger.info(f"\n--- Snapshot Summary ---")
    logger.info(f"Total snapshots: {total} (A={a_cnt} HK={hk_cnt})")
    for r in dq: logger.info(f"  {r[0]}: {r[1]}")

    conn.close()
    return total_fetched

if __name__ == "__main__":
    main()
