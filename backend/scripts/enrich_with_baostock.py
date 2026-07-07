"""
BaoStock 数据补齐脚本
支持 dry-run、limit、指定股票、指定任务
"""
import argparse
import json
import sqlite3
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

DB_PATH = Path(__file__).resolve().parent.parent / "stock_agent.db"
PROVIDER = "baostock"
SOURCE = "baostock"


def get_db():
    return sqlite3.connect(str(DB_PATH))


def log_run(db, task, status, requested, success, failed, error="", params=""):
    db.execute(
        "INSERT INTO data_source_runs (provider, task_name, status, started_at, finished_at, "
        "requested_count, success_count, failed_count, error_message, params_json, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (PROVIDER, task, status, datetime.now().isoformat(), datetime.now().isoformat(),
         requested, success, failed, error, params, datetime.now().isoformat())
    )
    db.commit()


def get_all_symbols(db, limit=0):
    c = db.cursor()
    c.execute("SELECT symbol FROM stocks ORDER BY symbol")
    symbols = [r[0] for r in c.fetchall()]
    if limit > 0:
        symbols = symbols[:limit]
    return symbols


def get_core_symbols():
    return ["000776", "600030", "000021", "002415", "600519", "603173", "300866",
            "600036", "000568", "002142", "300059", "601318", "601899", "000001", "000651"]


# ── industry ──────────────────────────────────────

def task_industry(db, symbols, dry_run=False, limit=0):
    from app.services.data_providers.baostock_provider import BaoStockProvider

    print(f"=== industry: {len(symbols)} symbols, dry_run={dry_run} ===")
    provider = BaoStockProvider()
    if not provider.login():
        print("ERROR: BaoStock login failed")
        return

    snapshots = provider.fetch_stock_industry()
    provider.logout()

    if limit > 0:
        snapshots = [s for s in snapshots if s.symbol in set(symbols[:limit])]

    success = 0
    failed = 0
    today = date.today().isoformat()

    for snap in snapshots:
        if dry_run:
            print(f"  [DRY] {snap.symbol}: {snap.industry}")
            success += 1
            continue

        try:
            # 写入快照表
            db.execute(
                "INSERT OR REPLACE INTO stock_industry_snapshots (symbol, industry, industry_code, source, provider, as_of_date, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (snap.symbol, snap.industry, snap.industry_code, SOURCE, PROVIDER, today, datetime.now().isoformat())
            )
            # 更新 stocks 表（仅在 industry 为空时）
            db.execute(
                "UPDATE stocks SET industry = ? WHERE symbol = ? AND (industry IS NULL OR industry = '')",
                (snap.industry, snap.symbol)
            )
            success += 1
        except Exception as e:
            failed += 1
            logger.debug(f"industry {snap.symbol}: {e}")

    db.commit()
    log_run(db, "industry", "completed", len(snapshots), success, failed)
    print(f"  Done: {success} success, {failed} failed")


# ── kline ──────────────────────────────────────

def task_kline(db, symbols, dry_run=False, limit=0, days=180, start=None, end=None):
    from app.services.data_providers.baostock_provider import BaoStockProvider

    if limit > 0:
        symbols = symbols[:limit]

    end_date = end or date.today().isoformat()
    start_date = start or (date.today() - timedelta(days=days)).isoformat()

    print(f"=== kline: {len(symbols)} symbols, {start_date} ~ {end_date}, dry_run={dry_run} ===")
    provider = BaoStockProvider()
    if not provider.login():
        print("ERROR: BaoStock login failed")
        return

    snapshots = provider.fetch_kline_with_valuation(symbols, start_date, end_date)
    provider.logout()

    success = 0
    failed = 0

    for snap in snapshots:
        if dry_run:
            success += 1
            continue

        try:
            # 写入 daily_prices（去重）
            existing = db.execute(
                "SELECT id FROM daily_prices WHERE stock_id = (SELECT id FROM stocks WHERE symbol = ?) AND trade_date = ?",
                (snap.symbol, snap.trade_date)
            ).fetchone()

            if not existing:
                stock_id = db.execute("SELECT id FROM stocks WHERE symbol = ?", (snap.symbol,)).fetchone()
                if stock_id:
                    db.execute(
                        "INSERT INTO daily_prices (stock_id, trade_date, open, high, low, close, volume, pe, pb, turnover_rate, created_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (stock_id[0], snap.trade_date, snap.open, snap.high, snap.low, snap.close,
                         snap.volume, snap.pe_ttm, snap.pb_mrq, snap.turnover_rate, datetime.now().isoformat())
                    )
            else:
                # 更新已有行的 turnover_rate（仅在当前为 NULL 或 0 时）
                if snap.turnover_rate is not None and snap.turnover_rate > 0:
                    db.execute(
                        "UPDATE daily_prices SET turnover_rate = ?, pe = COALESCE(pe, ?), pb = COALESCE(pb, ?) "
                        "WHERE id = ? AND (turnover_rate IS NULL OR turnover_rate <= 0)",
                        (snap.turnover_rate, snap.pe_ttm, snap.pb_mrq, existing[0])
                    )

            # 写入 valuation_snapshots
            if snap.pe_ttm or snap.pb_mrq or snap.ps_ttm or snap.turnover_rate:
                try:
                    db.execute(
                        "INSERT OR REPLACE INTO valuation_snapshots (symbol, trade_date, pe_ttm, pb_mrq, ps_ttm, close, turnover_rate, source, provider, confidence, created_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (snap.symbol, snap.trade_date, snap.pe_ttm, snap.pb_mrq, snap.ps_ttm, snap.close,
                         snap.turnover_rate, SOURCE, PROVIDER, 0.8, datetime.now().isoformat())
                    )
                except Exception:
                    # fallback: columns may not exist yet
                    db.execute(
                        "INSERT OR REPLACE INTO valuation_snapshots (symbol, trade_date, pe_ttm, pb_mrq, ps_ttm, close, source, provider, confidence, created_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (snap.symbol, snap.trade_date, snap.pe_ttm, snap.pb_mrq, snap.ps_ttm, snap.close,
                         SOURCE, PROVIDER, 0.8, datetime.now().isoformat())
                    )

            success += 1
        except Exception as e:
            failed += 1

    db.commit()
    log_run(db, "kline", "completed", len(snapshots), success, failed)
    print(f"  Done: {success} kline rows, {failed} failed")


# ── finance ──────────────────────────────────────

def task_finance(db, symbols, dry_run=False, limit=0, year=2026, quarter=1):
    from app.services.data_providers.baostock_provider import BaoStockProvider

    if limit > 0:
        symbols = symbols[:limit]

    print(f"=== finance: {len(symbols)} symbols, {year}Q{quarter}, dry_run={dry_run} ===")
    provider = BaoStockProvider()
    if not provider.login():
        print("ERROR: BaoStock login failed")
        return

    profits = provider.fetch_profit_data(symbols, year, quarter)
    growths = provider.fetch_growth_data(symbols, year, quarter)
    balances = provider.fetch_balance_data(symbols, year, quarter)
    provider.logout()

    # 合并数据
    profit_map = {p.symbol: p for p in profits}
    growth_map = {g.symbol: g for g in growths}
    balance_map = {b.symbol: b for b in balances}

    success = 0
    failed = 0
    period = f"{year}Q{quarter}"

    for symbol in symbols:
        p = profit_map.get(symbol)
        g = growth_map.get(symbol)
        b = balance_map.get(symbol)

        if not p and not g and not b:
            failed += 1
            continue

        if dry_run:
            success += 1
            continue

        try:
            stock_id = db.execute("SELECT id FROM stocks WHERE symbol = ?", (symbol,)).fetchone()
            if not stock_id:
                failed += 1
                continue

            db.execute(
                "INSERT OR REPLACE INTO financial_metrics "
                "(stock_id, report_period, roe, eps, gross_margin, net_margin, debt_ratio, revenue_yoy, net_profit_yoy, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    stock_id[0], period,
                    p.roe if p else None,
                    None,  # BaoStock eps is raw, not per-share; skip
                    p.gross_margin if p else None,
                    p.net_margin if p else None,
                    b.debt_to_asset if b else None,
                    None,  # revenue_yoy not available from BaoStock directly
                    g.net_profit_yoy if g else None,
                    datetime.now().isoformat()
                )
            )
            success += 1
        except Exception as e:
            failed += 1

    db.commit()
    log_run(db, "finance", "completed", len(symbols), success, failed)
    print(f"  Done: {success} finance records, {failed} failed")


# ── market-index ──────────────────────────────────────

def task_market_index(db, symbols=None, dry_run=False, days=30):
    from app.services.data_providers.baostock_provider import BaoStockProvider

    end_date = date.today().isoformat()
    start_date = (date.today() - timedelta(days=days)).isoformat()

    print(f"=== market-index: {start_date} ~ {end_date}, dry_run={dry_run} ===")
    provider = BaoStockProvider()
    if not provider.login():
        print("ERROR: BaoStock login failed")
        return

    snapshots = provider.fetch_market_indexes(start_date, end_date)
    provider.logout()

    success = 0
    failed = 0

    for snap in snapshots:
        if dry_run:
            print(f"  [DRY] {snap.index_name} {snap.trade_date}: {snap.close}")
            success += 1
            continue

        try:
            db.execute(
                "INSERT OR REPLACE INTO market_index_snapshots "
                "(index_code, index_name, trade_date, close, open, high, low, volume, amount, change_pct, source, provider, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (snap.index_code, snap.index_name, snap.trade_date, snap.close, snap.open, snap.high, snap.low,
                 snap.volume, snap.amount, snap.change_pct, SOURCE, PROVIDER, datetime.now().isoformat())
            )
            success += 1
        except Exception as e:
            failed += 1

    db.commit()
    log_run(db, "market-index", "completed", len(snapshots), success, failed)
    print(f"  Done: {success} index rows, {failed} failed")


# ── core-demo ──────────────────────────────────────

def task_core_demo(db, symbols=None, dry_run=False, days=180):
    """快速补齐核心股票数据"""
    core = symbols if symbols else get_core_symbols()
    print(f"=== core-demo: {len(core)} symbols ===")

    task_industry(db, core, dry_run=dry_run)
    task_kline(db, core, dry_run=dry_run, days=days)
    task_finance(db, core, dry_run=dry_run, year=2026, quarter=1)
    task_finance(db, core, dry_run=dry_run, year=2025, quarter=4)


# ── main ──────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="BaoStock data enrichment")
    parser.add_argument("--task", required=True, choices=["industry", "kline", "finance", "market-index", "core-demo"])
    parser.add_argument("--symbols", help="Comma-separated symbols")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--days", type=int, default=180)
    parser.add_argument("--start", help="Start date (YYYY-MM-DD)")
    parser.add_argument("--end", help="End date (YYYY-MM-DD)")
    parser.add_argument("--year", type=int, default=2026)
    parser.add_argument("--quarter", type=int, default=1)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    db = get_db()

    if args.symbols:
        symbols = [s.strip() for s in args.symbols.split(",")]
    else:
        symbols = get_all_symbols(db, args.limit)

    if args.task == "industry":
        task_industry(db, symbols, dry_run=args.dry_run, limit=args.limit)
    elif args.task == "kline":
        task_kline(db, symbols, dry_run=args.dry_run, limit=args.limit, days=args.days, start=args.start, end=args.end)
    elif args.task == "finance":
        task_finance(db, symbols, dry_run=args.dry_run, limit=args.limit, year=args.year, quarter=args.quarter)
    elif args.task == "market-index":
        task_market_index(db, symbols, dry_run=args.dry_run, days=args.days)
    elif args.task == "core-demo":
        symbols = [s.strip() for s in args.symbols.split(",")] if args.symbols else get_core_symbols()
        task_core_demo(db, symbols, dry_run=args.dry_run, days=args.days)

    db.close()
    print("\nDone.")


if __name__ == "__main__":
    main()
