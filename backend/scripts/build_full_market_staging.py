"""
全市场Staging表构建 — 所有Phase: Universe对齐 + 已有数据复用 + Lab导入 + 初始质量
"""
import sys, os, json, argparse, sqlite3
from datetime import datetime, date

MAIN_DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stock_agent.db")
LAB_DB = r"F:\tools\2.3lainghua\qszs-ai-finance-lab\qszs-akshare-lab\data\qszs.db"

def connect(db_path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn

def create_staging_tables(conn):
    conn.executescript("""
    DROP TABLE IF EXISTS stocks_staging_v2;
    CREATE TABLE stocks_staging_v2 (
        code TEXT NOT NULL, market TEXT NOT NULL CHECK(market IN('A','HK')),
        name TEXT, exchange TEXT, listing_status TEXT DEFAULT 'ACTIVE',
        source TEXT, raw_code TEXT, first_seen_at TEXT, last_seen_at TEXT,
        PRIMARY KEY (market, code)
    );
    DROP TABLE IF EXISTS daily_prices_staging_v2;
    CREATE TABLE daily_prices_staging_v2 (
        code TEXT NOT NULL CHECK(code != ''), market TEXT NOT NULL CHECK(market IN('A','HK')),
        trade_date TEXT NOT NULL, open REAL NOT NULL, high REAL NOT NULL,
        low REAL NOT NULL, close REAL NOT NULL, volume REAL, amount REAL,
        adjust TEXT NOT NULL DEFAULT 'qfq', provider_used TEXT, source_function TEXT,
        fetched_at TEXT, unit_status TEXT DEFAULT 'INFERRED',
        PRIMARY KEY (market, code, trade_date, adjust)
    );
    DROP TABLE IF EXISTS valuation_snapshots_staging_v2;
    CREATE TABLE valuation_snapshots_staging_v2 (
        code TEXT NOT NULL, market TEXT NOT NULL CHECK(market IN('A','HK')),
        trade_date TEXT, pe_ratio REAL, pb_ratio REAL,
        total_market_cap REAL, float_market_cap REAL,
        provider_used TEXT, fetched_at TEXT, unit_status TEXT DEFAULT 'INFERRED',
        missing_fields TEXT, missing_reasons TEXT,
        PRIMARY KEY (market, code)
    );
    DROP TABLE IF EXISTS data_quality_staging_v2;
    CREATE TABLE data_quality_staging_v2 (
        code TEXT NOT NULL, market TEXT NOT NULL CHECK(market IN('A','HK')),
        readiness_level TEXT, snapshot_status TEXT, kline_status TEXT, valuation_status TEXT,
        price_source TEXT, price_date TEXT, kline_rows INTEGER DEFAULT 0,
        latest_trade_date TEXT, delay_trading_days INTEGER,
        provider_used TEXT, confidence_level TEXT,
        missing_fields TEXT, missing_reasons TEXT, checked_at TEXT,
        PRIMARY KEY (market, code)
    );
    DROP TABLE IF EXISTS full_market_migration_audit;
    CREATE TABLE full_market_migration_audit (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        phase TEXT, table_name TEXT, action TEXT, source_code TEXT, target_code TEXT,
        market TEXT, status TEXT, detail TEXT, recorded_at TEXT DEFAULT (datetime('now'))
    );
    DROP TABLE IF EXISTS full_market_fetch_checkpoint;
    CREATE TABLE full_market_fetch_checkpoint (
        code TEXT NOT NULL, market TEXT NOT NULL, data_type TEXT NOT NULL,
        status TEXT DEFAULT 'PENDING', provider_used TEXT, attempt_count INTEGER DEFAULT 0,
        last_error TEXT, last_success_at TEXT, rows_written INTEGER DEFAULT 0, updated_at TEXT,
        PRIMARY KEY (market, code, data_type)
    );
    """)
    conn.commit()

def phase_a(conn, lab_conn):
    """Universe alignment"""
    lab_rows = lab_conn.execute("SELECT market, code, name, exchange, status, source FROM market_universe").fetchall()
    lab_map = {(r['market'], r['code']): dict(r) for r in lab_rows}

    main_rows = conn.execute("SELECT symbol, name, market, exchange FROM stocks WHERE status='ACTIVE'").fetchall()
    main_map = {}
    for r in main_rows:
        mkt = {'A_SHARE': 'A', 'HK': 'HK'}.get(r['market'])
        if mkt:
            main_map[(mkt, r['symbol'])] = dict(r)

    all_keys = set(lab_map.keys()) | set(main_map.keys())
    stats = {"A": 0, "HK": 0}
    for (mkt, code) in sorted(all_keys):
        lab = lab_map.get((mkt, code))
        main = main_map.get((mkt, code))
        name = (lab.get('name') if lab else '') or (main.get('name') if main else '') or ''
        exchange = (lab.get('exchange') if lab else '') or (main.get('exchange') if main else '') or ''
        status_val = (lab.get('status') if lab else '') or 'ACTIVE'
        source = (lab.get('source') if lab else '') or 'main_project_only'
        raw_code = (lab.get('raw_code') if lab else '') or code
        conn.execute("""INSERT OR REPLACE INTO stocks_staging_v2 VALUES (?,?,?,?,?,?,?,datetime('now'),datetime('now'))""",
                     (code, mkt, name, exchange, status_val, source, raw_code))
        stats[mkt] += 1
    conn.commit()
    print(f"Phase A: A={stats['A']} HK={stats['HK']} Total={stats['A']+stats['HK']}")
    return stats

def phase_b(conn):
    """Reuse main project daily_prices"""
    rows = conn.execute("""
        SELECT s.symbol as code, s.market, dp.trade_date, dp.open, dp.high, dp.low, dp.close, dp.volume, dp.turnover as amount
        FROM daily_prices dp JOIN stocks s ON s.id=dp.stock_id
        WHERE s.status='ACTIVE' AND s.market IN('A_SHARE','HK')
    """).fetchall()
    batch = []
    rejected = 0
    for r in rows:
        code = str(r['code'] or '').strip()
        mkt = {'A_SHARE': 'A', 'HK': 'HK'}.get(str(r['market'] or ''))
        if not mkt or not code: rejected += 1; continue
        o, h, l, c = r['open'], r['high'], r['low'], r['close']
        if not all(isinstance(v, (int, float)) and v > 0 for v in [o, h, l, c]): rejected += 1; continue
        td = str(r['trade_date'])[:10]
        batch.append((code, mkt, td, float(o), float(h), float(l), float(c), float(r['volume'] or 0), r['amount']))
    conn.executemany("""INSERT OR IGNORE INTO daily_prices_staging_v2 VALUES (?,?,?,?,?,?,?,?,?,'qfq','main_project_reuse','main_legacy',datetime('now'),'INFERRED')""", batch)
    conn.commit()
    print(f"Phase B: Reused {len(batch)}/{len(rows)} kline rows (rejected={rejected})")
    return len(batch)

def phase_c(conn, lab_conn):
    """Import lab core pool data"""
    # Snapshots
    sc = 0
    for r in lab_conn.execute("SELECT * FROM snapshots").fetchall():
        try:
            conn.execute("""INSERT OR REPLACE INTO valuation_snapshots_staging_v2
                (code,market,trade_date,pe_ratio,pb_ratio,total_market_cap,float_market_cap,provider_used,fetched_at,unit_status,missing_fields,missing_reasons)
                VALUES (?,?,?,?,?,?,?,?,?,'INFERRED',?,?)""",
                (r['code'], r['market'], r['fetched_at'][:10] if r['fetched_at'] else '',
                 r['pe_ratio'], r['pb_ratio'], r['total_market_cap'], r['float_market_cap'],
                 r['provider_used'] or 'lab_core_pool', r['fetched_at'] or '',
                 r['missing_fields'] or '[]', '[]'))
            sc += 1
        except Exception as e:
            pass

    # Kline
    kc = 0
    for r in lab_conn.execute("SELECT * FROM kline_daily").fetchall():
        try:
            conn.execute("""INSERT OR IGNORE INTO daily_prices_staging_v2
                (code,market,trade_date,open,high,low,close,volume,amount,adjust,provider_used,source_function,fetched_at,unit_status)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,'lab_import',datetime('now'),'INFERRED')""",
                (r['code'], r['market'], r['trade_date'], r['open'], r['high'], r['low'], r['close'],
                 r['volume'] or 0, r['amount'], r['adjust'] or 'qfq', r['source'] or 'lab_kline'))
            if conn.changes > 0: kc += 1
        except Exception as e:
            pass

    conn.commit()
    print(f"Phase C: Lab import: snapshots={sc} kline={kc}")
    return sc, kc

def phase_d(conn):
    """Generate initial data_quality"""
    kline_counts = {f"{r['market']}|{r['code']}": r for r in
        conn.execute("SELECT market,code,COUNT(*)kcnt,MAX(trade_date)latest FROM daily_prices_staging_v2 GROUP BY market,code").fetchall()}
    snaps = {}
    for r in conn.execute("SELECT * FROM valuation_snapshots_staging_v2").fetchall():
        snaps[f"{r['market']}|{r['code']}"] = dict(r)
    stocks = conn.execute("SELECT * FROM stocks_staging_v2").fetchall()
    cnt = 0
    for s in stocks:
        mkt, code = s['market'], s['code']
        key = f"{mkt}|{code}"
        k = kline_counts.get(key)
        snap = snaps.get(key)
        kr = k['kcnt'] if k else 0
        ld = k['latest'] if k else None

        has_price = (snap is not None) or (kr > 0)
        has_val = snap and (snap.get('pe_ratio') or snap.get('total_market_cap'))
        missing = []
        if not snap or not snap.get('pe_ratio'): missing.append('pe_ratio')
        if not snap or not snap.get('pb_ratio'): missing.append('pb_ratio(NOT_SUPPORTED)' if mkt=='HK' else 'pb_ratio')
        if not snap or not snap.get('total_market_cap'): missing.append('total_market_cap')

        if not has_price: readiness = 'DATA_UNAVAILABLE'
        elif kr >= 60 and has_val: readiness = 'L2_ANALYZABLE' if (snap.get('pe_ratio') and snap.get('total_market_cap')) else 'L2_ANALYZABLE_WITH_LIMITATION'
        else: readiness = 'L1_BROWSABLE'

        conn.execute("""INSERT OR REPLACE INTO data_quality_staging_v2
            (code,market,readiness_level,snapshot_status,kline_status,valuation_status,
             price_source,price_date,kline_rows,latest_trade_date,delay_trading_days,
             provider_used,confidence_level,missing_fields,missing_reasons,checked_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,'staging_v2','MEDIUM',?,?,datetime('now'))""",
            (code, mkt, readiness,
             'READY' if snap else 'NOT_READY',
             'READY' if kr>=60 else ('PARTIAL' if kr>0 else 'NOT_READY'),
             'PARTIAL' if missing else 'READY',
             snap.get('provider_used','') if snap else '',
             str(snap.get('fetched_at',''))[:10] if snap else '',
             kr, ld, 0 if ld else None,
             json.dumps(missing), json.dumps([])))
        cnt += 1
    conn.commit()
    print(f"Phase D: Data quality for {cnt} stocks")
    return cnt

def print_summary(conn):
    """Print staging summary"""
    stocks = conn.execute("SELECT COUNT(*) FROM stocks_staging_v2").fetchone()[0]
    a_cnt = conn.execute("SELECT COUNT(*) FROM stocks_staging_v2 WHERE market='A'").fetchone()[0]
    hk_cnt = conn.execute("SELECT COUNT(*) FROM stocks_staging_v2 WHERE market='HK'").fetchone()[0]
    kline = conn.execute("SELECT COUNT(*) FROM daily_prices_staging_v2").fetchone()[0]
    snap = conn.execute("SELECT COUNT(*) FROM valuation_snapshots_staging_v2").fetchone()[0]
    dq = conn.execute("SELECT readiness_level, COUNT(*) FROM data_quality_staging_v2 GROUP BY readiness_level").fetchall()
    print(f"\n{'='*60}")
    print("STAGING SUMMARY")
    print(f"  Stocks: {stocks} (A={a_cnt} HK={hk_cnt})")
    print(f"  Kline rows: {kline}")
    print(f"  Snapshots: {snap}")
    print(f"  Data Quality:")
    for r in dq: print(f"    {r[0]}: {r[1]}")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    main_conn = connect(MAIN_DB)
    lab_conn = connect(LAB_DB)
    try:
        if args.dry_run:
            print(f"DRY RUN: Lab={lab_conn.execute('SELECT COUNT(*) FROM market_universe').fetchone()[0]} Main={main_conn.execute('SELECT COUNT(*) FROM stocks').fetchone()[0]}")
            return
        create_staging_tables(main_conn)
        phase_a(main_conn, lab_conn)
        phase_b(main_conn)
        phase_c(main_conn, lab_conn)
        phase_d(main_conn)
        print_summary(main_conn)
    finally:
        main_conn.close()
        lab_conn.close()

if __name__ == "__main__":
    main()
