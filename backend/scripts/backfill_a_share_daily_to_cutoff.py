"""Idempotently backfill A-share daily bars up to an explicit cutoff.

The command is deliberately A-share only, never writes rows after ``--cutoff``,
and keeps network fetching separate from the single SQLite writer.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime
import json
from pathlib import Path
import shutil
import sqlite3
import threading
import time

import requests


BACKEND_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = BACKEND_ROOT / "stock_agent.db"
THREAD_LOCAL = threading.local()


def _optional_float(value: object) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _parse_baostock_row(stock_id: int, raw: list[str], *, start: date, cutoff: date) -> tuple | None:
    if len(raw) < 7:
        return None
    try:
        trade_date = date.fromisoformat(str(raw[0])[:10])
        if trade_date < start or trade_date > cutoff:
            return None
        open_price, high, low, close = map(float, raw[1:5])
        volume = float(raw[6])
    except (TypeError, ValueError):
        return None
    if min(open_price, close, high, low) <= 0 or high < max(open_price, close) or low > min(open_price, close):
        return None
    amount = _optional_float(raw[7]) if len(raw) > 7 else None
    turnover_rate = _optional_float(raw[8]) if len(raw) > 8 else None
    return (
        stock_id,
        trade_date.isoformat(),
        open_price,
        high,
        low,
        close,
        volume,
        amount,
        turnover_rate,
    )


def _parse_sina_row(stock_id: int, raw: dict, *, start: date, cutoff: date) -> tuple | None:
    try:
        trade_date = date.fromisoformat(str(raw.get("day", ""))[:10])
        if trade_date < start or trade_date > cutoff:
            return None
        open_price = float(raw.get("open"))
        high = float(raw.get("high"))
        low = float(raw.get("low"))
        close = float(raw.get("close"))
        volume = float(raw.get("volume"))
    except (TypeError, ValueError):
        return None
    if min(open_price, close, high, low) <= 0 or high < max(open_price, close) or low > min(open_price, close):
        return None
    return stock_id, trade_date.isoformat(), open_price, high, low, close, volume, None, None


def _session() -> requests.Session:
    session = getattr(THREAD_LOCAL, "session", None)
    if session is None:
        session = requests.Session()
        session.trust_env = False
        session.headers.update({"User-Agent": "Mozilla/5.0", "Referer": "https://finance.qq.com/"})
        THREAD_LOCAL.session = session
    return session


def _tencent_symbol(symbol: str, exchange: str) -> str:
    return f"{'sh' if exchange.upper() == 'SH' else 'sz'}{symbol}"


def _fetch_one(stock: tuple[int, str, str], start: date, cutoff: date, retries: int) -> dict:
    stock_id, symbol, exchange = stock
    provider_symbol = _tencent_symbol(symbol, exchange)
    eastmoney_url = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
    eastmoney_params = {
        "fields1": "f1,f2,f3,f4,f5,f6",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f116",
        "ut": "7eea3edcaed734bea9cbfc24409ed989", "klt": "101", "fqt": "1",
        "secid": f"{'1' if exchange.upper() == 'SH' and not symbol.startswith('92') else '0'}.{symbol}",
        "beg": start.strftime("%Y%m%d"), "end": cutoff.strftime("%Y%m%d"),
    }
    tencent_url = (
        "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
        f"?param={provider_symbol},day,{start.isoformat()},{cutoff.isoformat()},500,qfq"
    )
    error = None
    for attempt in range(1, retries + 2):
        try:
            response = _session().get(eastmoney_url, params=eastmoney_params, timeout=(4, 15))
            response.raise_for_status()
            payload = response.json().get("data") or {}
            raw_rows = payload.get("klines") or []
            rows = []
            for raw in raw_rows:
                fields = raw.split(",") if isinstance(raw, str) else raw
                if len(fields) < 7:
                    continue
                trade_date = date.fromisoformat(str(fields[0])[:10])
                if trade_date < start or trade_date > cutoff:
                    continue
                open_price, close, high, low = map(float, (fields[1], fields[2], fields[3], fields[4]))
                volume, amount = float(fields[5]), float(fields[6])
                turnover_rate = float(fields[10]) if len(fields) > 10 and fields[10] not in {"", "-"} else None
                if min(open_price, close, high, low) <= 0 or high < max(open_price, close) or low > min(open_price, close):
                    continue
                rows.append((stock_id, trade_date.isoformat(), open_price, high, low, close, volume, amount, turnover_rate))
            if rows:
                return {"symbol": symbol, "rows": rows, "attempt": attempt, "error": None, "provider": "eastmoney_qfq"}

            # Tencent is a bounded fallback for symbols temporarily absent from Eastmoney.
            response = _session().get(tencent_url, timeout=(4, 15))
            response.raise_for_status()
            tencent_payload = response.json().get("data", {}).get(provider_symbol, {})
            tencent_rows = tencent_payload.get("qfqday") or tencent_payload.get("day") or []
            for raw in tencent_rows:
                if len(raw) < 6:
                    continue
                trade_date = date.fromisoformat(str(raw[0])[:10])
                if trade_date < start or trade_date > cutoff:
                    continue
                open_price, close, high, low = map(float, (raw[1], raw[2], raw[3], raw[4]))
                volume = float(raw[5])
                if min(open_price, close, high, low) <= 0 or high < max(open_price, close) or low > min(open_price, close):
                    continue
                rows.append((stock_id, trade_date.isoformat(), open_price, high, low, close, volume, None, None))
            return {"symbol": symbol, "rows": rows, "attempt": attempt, "error": None, "provider": "tencent_qfq" if rows else "empty"}
        except Exception as exc:  # network failures are recorded and retried with a finite bound
            error = f"{type(exc).__name__}: {exc}"[:300]
            if attempt <= retries:
                time.sleep(0.25 * attempt)
    return {"symbol": symbol, "rows": [], "attempt": retries + 1, "error": error, "provider": "failed"}


def _fetch_one_baostock(stock: tuple[int, str, str], start: date, cutoff: date, retries: int, bs) -> dict:
    stock_id, symbol, exchange = stock
    provider_symbol = f"{exchange.lower()}.{symbol}"
    error = None
    for attempt in range(1, retries + 2):
        try:
            result = bs.query_history_k_data_plus(
                provider_symbol,
                fields="date,open,high,low,close,preclose,volume,amount,turn",
                start_date=start.isoformat(),
                end_date=cutoff.isoformat(),
                frequency="d",
                adjustflag="2",
            )
            if result.error_code != "0":
                raise RuntimeError(f"BaoStock {result.error_code}: {result.error_msg}")
            rows = []
            while result.next():
                parsed = _parse_baostock_row(stock_id, result.get_row_data(), start=start, cutoff=cutoff)
                if parsed is not None:
                    rows.append(parsed)
            return {
                "symbol": symbol,
                "rows": rows,
                "attempt": attempt,
                "error": None,
                "provider": "baostock_qfq" if rows else "empty",
            }
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"[:300]
            if attempt <= retries:
                time.sleep(0.25 * attempt)
    return {"symbol": symbol, "rows": [], "attempt": retries + 1, "error": error, "provider": "failed"}


def _fetch_one_sina(stock: tuple[int, str, str], start: date, cutoff: date, retries: int) -> dict:
    stock_id, symbol, exchange = stock
    provider_symbol = f"{exchange.lower()}{symbol}"
    url = "https://quotes.sina.cn/cn/api/openapi.php/CN_MarketDataService.getKLineData"
    error = None
    for attempt in range(1, retries + 2):
        try:
            response = _session().get(
                url,
                params={"symbol": provider_symbol, "scale": 240, "ma": "no", "datalen": 20},
                timeout=(4, 15),
            )
            response.raise_for_status()
            payload = response.json()
            raw_rows = ((payload.get("result") or {}).get("data") or [])
            rows = []
            for raw in raw_rows:
                parsed = _parse_sina_row(stock_id, raw, start=start, cutoff=cutoff)
                if parsed is not None:
                    rows.append(parsed)
            return {
                "symbol": symbol,
                "rows": rows,
                "attempt": attempt,
                "error": None,
                "provider": "sina_daily" if rows else "empty",
            }
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"[:300]
            if attempt <= retries:
                time.sleep(0.25 * attempt)
    return {"symbol": symbol, "rows": [], "attempt": retries + 1, "error": error, "provider": "failed"}


def _fetch_results(
    stocks: list[tuple[int, str, str]],
    *,
    start: date,
    cutoff: date,
    retries: int,
    workers: int,
    provider: str,
):
    if provider == "baostock":
        import baostock as bs

        baostock_stocks = [stock for stock in stocks if stock[2].upper() in {"SH", "SZ"}]
        sina_stocks = [stock for stock in stocks if stock[2].upper() == "BJ"]
        if baostock_stocks:
            login = bs.login()
            if login.error_code != "0":
                raise RuntimeError(f"BaoStock login failed: {login.error_code} {login.error_msg}")
            try:
                for stock in baostock_stocks:
                    yield _fetch_one_baostock(stock, start, cutoff, retries, bs)
            finally:
                bs.logout()
        if sina_stocks:
            with ThreadPoolExecutor(max_workers=min(workers, 8)) as pool:
                futures = {pool.submit(_fetch_one_sina, stock, start, cutoff, retries): stock[1] for stock in sina_stocks}
                for future in as_completed(futures):
                    yield future.result()
        return

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(_fetch_one, stock, start, cutoff, retries): stock[1] for stock in stocks}
        for future in as_completed(futures):
            yield future.result()


def _backup(db_path: Path) -> Path:
    target_dir = db_path.parent / "backups"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{db_path.stem}_before_a_share_cutoff_{datetime.now():%Y%m%d_%H%M%S}.db"
    shutil.copy2(db_path, target)
    return target


def _select_stocks(
    db: sqlite3.Connection,
    *,
    start: date,
    cutoff: date,
    limit: int | None,
    missing_only: bool,
) -> list[tuple[int, str, str]]:
    sql = (
        "SELECT id, symbol, exchange FROM stocks "
        "WHERE market='A_SHARE' AND status='ACTIVE' AND length(symbol)=6 "
        "AND symbol NOT GLOB '*[^0-9]*' "
    )
    params: list[object] = []
    if missing_only:
        sql += (
            "AND (NOT EXISTS (SELECT 1 FROM daily_prices dp WHERE dp.stock_id=stocks.id AND dp.trade_date=?) "
            "OR NOT EXISTS (SELECT 1 FROM daily_prices dp WHERE dp.stock_id=stocks.id AND dp.trade_date=?)) "
        )
        params.extend((start.isoformat(), cutoff.isoformat()))
    sql += "ORDER BY symbol"
    if limit:
        sql += " LIMIT ?"
        params.append(limit)
    return [tuple(row) for row in db.execute(sql, tuple(params)).fetchall()]


def main() -> int:
    parser = argparse.ArgumentParser(description="Backfill real A-share daily bars to a fixed cutoff")
    parser.add_argument("--database", type=Path, default=DEFAULT_DB)
    parser.add_argument("--start", type=date.fromisoformat, default=date(2025, 10, 1))
    parser.add_argument("--cutoff", type=date.fromisoformat, required=True)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument("--provider", choices=("eastmoney", "baostock"), default="eastmoney")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--missing-only", action="store_true", help="Resume by fetching only stocks missing start or cutoff rows")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--backup", action="store_true")
    args = parser.parse_args()
    if args.start > args.cutoff:
        parser.error("--start must not be after --cutoff")
    if args.workers < 1 or args.workers > 24:
        parser.error("--workers must be between 1 and 24")
    db_path = args.database.resolve()
    if not db_path.exists():
        parser.error(f"database not found: {db_path}")

    db = sqlite3.connect(str(db_path), timeout=60)
    db.row_factory = sqlite3.Row
    stocks = _select_stocks(
        db,
        start=args.start,
        cutoff=args.cutoff,
        limit=args.limit,
        missing_only=args.missing_only,
    )
    audit = {
        "database": str(db_path), "market": "A_SHARE", "start": args.start.isoformat(),
        "cutoff": args.cutoff.isoformat(), "stocks": len(stocks), "write_enabled": args.apply,
        "requested_provider": args.provider,
        "missing_only": args.missing_only,
        "universe_rule": "market=A_SHARE,status=ACTIVE,six_digit_numeric_symbol",
    }
    if not args.apply:
        print(json.dumps(audit, ensure_ascii=False, indent=2))
        print("audit-only: pass --apply --backup to fetch and write")
        return 0
    if not args.backup:
        parser.error("--apply requires --backup")
    backup = _backup(db_path)

    existing = {
        (int(row[0]), str(row[1]))
        for row in db.execute(
            "SELECT dp.stock_id, dp.trade_date FROM daily_prices dp "
            "JOIN stocks s ON s.id=dp.stock_id WHERE s.market='A_SHARE' "
            "AND dp.trade_date BETWEEN ? AND ?",
            (args.start.isoformat(), args.cutoff.isoformat()),
        )
    }
    inserted = enriched = fetched_rows = completed = failed = empty = 0
    provider_counts: dict[str, int] = {}
    failures: list[dict] = []
    insert_sql = (
        "INSERT OR IGNORE INTO daily_prices "
        "(stock_id,trade_date,open,high,low,close,volume,turnover,turnover_rate,created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)"
    )
    enrich_sql = (
        "UPDATE daily_prices SET turnover=COALESCE(NULLIF(turnover,0),?), "
        "turnover_rate=COALESCE(NULLIF(turnover_rate,0),?) WHERE stock_id=? AND trade_date=?"
    )
    for result in _fetch_results(
        stocks,
        start=args.start,
        cutoff=args.cutoff,
        retries=args.retries,
        workers=args.workers,
        provider=args.provider,
    ):
        completed += 1
        provider_counts[result["provider"]] = provider_counts.get(result["provider"], 0) + 1
        if result["error"]:
            failed += 1
            failures.append({"symbol": result["symbol"], "error": result["error"]})
        elif not result["rows"]:
            empty += 1
        else:
            fetched_rows += len(result["rows"])
            new_rows = [row for row in result["rows"] if (row[0], row[1]) not in existing]
            if new_rows:
                db.executemany(insert_sql, new_rows)
                inserted += len(new_rows)
            existing_rows = [row for row in result["rows"] if (row[0], row[1]) in existing and (row[7] or row[8])]
            if existing_rows:
                db.executemany(enrich_sql, [(row[7], row[8], row[0], row[1]) for row in existing_rows])
                enriched += len(existing_rows)
        if completed % 200 == 0:
            db.commit()
            print(f"progress {completed}/{len(stocks)} inserted={inserted} failed={failed} empty={empty}", flush=True)
    db.commit()

    # Populate pre_close deterministically from the immediately preceding stored trading bar.
    db.execute(
        "UPDATE daily_prices AS current SET pre_close=("
        "SELECT previous.close FROM daily_prices AS previous "
        "WHERE previous.stock_id=current.stock_id AND previous.trade_date<current.trade_date "
        "ORDER BY previous.trade_date DESC LIMIT 1) "
        "WHERE current.stock_id IN (SELECT id FROM stocks WHERE market='A_SHARE') "
        "AND current.trade_date BETWEEN ? AND ? AND current.pre_close IS NULL",
        (args.start.isoformat(), args.cutoff.isoformat()),
    )
    db.commit()

    max_date = db.execute(
        "SELECT MAX(dp.trade_date) FROM daily_prices dp JOIN stocks s ON s.id=dp.stock_id "
        "WHERE s.market='A_SHARE'"
    ).fetchone()[0]
    cutoff_coverage = db.execute(
        "SELECT COUNT(DISTINCT dp.stock_id) FROM daily_prices dp JOIN stocks s ON s.id=dp.stock_id "
        "WHERE s.market='A_SHARE' AND dp.trade_date=?", (args.cutoff.isoformat(),)
    ).fetchone()[0]
    result = {
        **audit, "backup": str(backup), "completed": completed, "failed": failed, "empty": empty,
        "fetched_rows": fetched_rows, "inserted_rows": inserted, "enriched_rows": enriched,
        "providers": provider_counts, "max_trade_date": max_date,
        "cutoff_stock_coverage": cutoff_coverage, "failure_samples": failures[:50],
    }
    report = BACKEND_ROOT.parent / "reports" / f"a-share-cutoff-{args.cutoff:%Y%m%d}.json"
    report.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if failed == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
