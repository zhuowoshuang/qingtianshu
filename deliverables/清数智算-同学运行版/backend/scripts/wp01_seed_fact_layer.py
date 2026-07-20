"""Persist the WP-01 A-share universe snapshot and provider trading calendar."""
from __future__ import annotations

import argparse
from datetime import date, datetime
import json
from pathlib import Path
import re
import sqlite3
import sys

import akshare as ak

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.db.session import SessionLocal
from app.models.data_contract import AShareUniverseSnapshot, TradingCalendarSession
from app.models.stock import Stock

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB = ROOT / "backend" / "stock_agent.db"
CUTOFF = date(2026, 7, 15)


def provider_symbol(symbol: str, exchange: str | None) -> str | None:
    if exchange == "SH": return f"sh{symbol}"
    if exchange == "SZ": return f"sz{symbol}"
    if exchange == "BJ": return f"bj{symbol}"
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", type=Path, default=DEFAULT_DB)
    parser.add_argument("--legacy-backup", type=Path, required=True)
    parser.add_argument("--cutoff", type=date.fromisoformat, default=CUTOFF)
    args = parser.parse_args()
    db_path = args.database.resolve()
    if not args.legacy_backup.exists():
        parser.error("legacy backup does not exist")
    official_frame = ak.stock_info_a_code_name()
    official = {str(row["code"]).zfill(6): str(row["name"]).strip() for _, row in official_frame.iterrows()}
    trade_frame = ak.tool_trade_date_hist_sina()
    sessions = sorted({value if isinstance(value, date) else date.fromisoformat(str(value)[:10]) for value in trade_frame["trade_date"]})

    # The configured SessionLocal is bound to DATABASE_URL. The command is
    # intentionally guarded so it cannot accidentally seed a different file.
    db = SessionLocal()
    bound = Path(str(db.get_bind().url.database)).resolve()
    if bound != db_path:
        raise RuntimeError(f"DATABASE_URL points to {bound}, expected {db_path}")
    stocks = {row.symbol: row for row in db.query(Stock).filter(Stock.market == "A_SHARE").all()}
    first_dates = dict(db.execute(__import__("sqlalchemy").text(
        "SELECT s.symbol, MIN(dp.trade_date) FROM stocks s LEFT JOIN daily_prices dp ON dp.stock_id=s.id "
        "WHERE s.market='A_SHARE' GROUP BY s.symbol"
    )).all())
    cutoff_coverage = {row[0] for row in db.execute(__import__("sqlalchemy").text(
        "SELECT s.symbol FROM stocks s JOIN daily_prices dp ON dp.stock_id=s.id "
        "WHERE s.market='A_SHARE' AND dp.trade_date=:cutoff"
    ), {"cutoff": args.cutoff.isoformat()}).all()}
    technical_coverage = {row[0] for row in db.execute(__import__("sqlalchemy").text(
        "SELECT s.symbol FROM stocks s JOIN technical_indicators ti ON ti.stock_id=s.id "
        "WHERE s.market='A_SHARE' AND ti.trade_date=:cutoff"
    ), {"cutoff": args.cutoff.isoformat()}).all()}

    db.query(AShareUniverseSnapshot).filter(AShareUniverseSnapshot.snapshot_date == args.cutoff).delete()
    eligible: set[str] = set()
    for symbol, name in official.items():
        stock = stocks.get(symbol)
        first_raw = first_dates.get(symbol)
        listing = date.fromisoformat(first_raw) if isinstance(first_raw, str) else first_raw
        is_eligible = bool(stock and stock.status == "ACTIVE" and listing and listing <= args.cutoff)
        if is_eligible: eligible.add(symbol)
        db.add(AShareUniverseSnapshot(
            snapshot_date=args.cutoff, symbol=symbol, stock_name=name, official_status="active",
            security_type="A_SHARE_COMMON_EQUITY", market="A_SHARE", exchange=stock.exchange if stock else None,
            listing_date=listing, cutoff_eligible=is_eligible,
            data_provider_symbol=provider_symbol(symbol, stock.exchange if stock else None),
            mapping_status="mapped" if stock and provider_symbol(symbol, stock.exchange) else "mapping_failed",
            source_name="akshare.stock_info_a_code_name",
            exclusion_reason=None if is_eligible else "no_verifiable_listing_by_cutoff",
        ))

    db.query(TradingCalendarSession).filter(TradingCalendarSession.market == "A_SHARE").delete()
    source_as_of = datetime.now()
    db.add_all([TradingCalendarSession(
        market="A_SHARE", session_date=value, is_open=True, session_status="provider_confirmed_open",
        source_name="akshare.tool_trade_date_hist_sina", source_as_of=source_as_of,
    ) for value in sessions])
    db.commit()

    legacy = sqlite3.connect(str(args.legacy_backup.resolve()))
    legacy_numeric = {row[0]: row[1] for row in legacy.execute(
        "SELECT symbol,name FROM stocks WHERE market='A_SHARE' AND status='ACTIVE'"
    ) if re.fullmatch(r"\d{6}", row[0] or "")}
    failed_report = json.loads((ROOT / "reports" / "a-share-cutoff-20260715.json").read_text(encoding="utf-8"))
    failed = {row["symbol"]: row.get("error") for row in failed_report.get("failure_samples", [])}
    discrepancy_symbols = (set(legacy_numeric) - set(official)) | (set(official) - eligible) | (eligible - cutoff_coverage) | set(failed)
    rows = []
    for symbol in sorted(discrepancy_symbols):
        stock = stocks.get(symbol)
        first_raw = first_dates.get(symbol)
        listing = date.fromisoformat(first_raw) if isinstance(first_raw, str) else first_raw
        in_official = symbol in official
        is_eligible = symbol in eligible
        covered = symbol in cutoff_coverage
        if not in_official:
            exclusion = "not_in_official_active_a_share_list"
            resolution = "excluded_from_formal_universe"
        elif not is_eligible:
            exclusion = "no_verifiable_listing_by_cutoff"
            resolution = "retain_in_official_active_universe_only"
        elif not covered:
            exclusion = None
            resolution = "retain_in_cutoff_universe_but_exclude_price_dependent_metrics_for_cutoff"
        else:
            exclusion = None
            resolution = "no_action_formally_covered"
        rows.append({
            "symbol": symbol, "stock_name": official.get(symbol) or legacy_numeric.get(symbol) or (stock.name if stock else None),
            "official_status": "active" if in_official else "not_active_or_not_a_share_equity",
            "security_type": "A_SHARE_COMMON_EQUITY" if in_official else "ineligible_or_misclassified",
            "listing_date": listing.isoformat() if listing else None, "cutoff_eligible": is_eligible,
            "data_provider_symbol": provider_symbol(symbol, stock.exchange if stock else None),
            "market_data_status": "covered_at_cutoff" if covered else ("provider_fetch_failed" if symbol in failed else "no_trading_bar_at_cutoff"),
            "exclusion_reason": exclusion, "resolution": resolution, "provider_failure": failed.get(symbol),
        })
    payload = {
        "database_absolute_path": str(db_path), "cutoff": args.cutoff.isoformat(),
        "sources": {"official_universe": "akshare.stock_info_a_code_name", "calendar": "akshare.tool_trade_date_hist_sina", "legacy_candidate_set": str(args.legacy_backup.resolve())},
        "counts": {
            "legacy_six_digit_candidate_set": len(legacy_numeric), "official_active_universe": len(official),
            "cutoff_eligible_universe": len(eligible), "market_data_covered_universe": len(eligible & cutoff_coverage),
            "metric_eligible_universe": len(eligible & technical_coverage), "legacy_cutoff_coverage_including_ineligible": len(cutoff_coverage),
            "provider_fetch_failures": len(failed), "provider_failures_in_cutoff_eligible_universe": len(set(failed) & eligible),
        },
        "coverage": {
            "numerator": len(eligible & cutoff_coverage), "denominator": len(eligible),
            "ratio": len(eligible & cutoff_coverage) / len(eligible) if eligible else None,
            "universe_name": "cutoff_eligible_universe", "data_as_of": args.cutoff.isoformat(),
            "missing_count": 0, "unavailable_count": len(eligible - cutoff_coverage), "exclusion_count": len(set(official) - eligible),
            "reason_breakdown": {"no_trading_bar_at_cutoff": len(eligible - cutoff_coverage), "no_verifiable_listing_by_cutoff": len(set(official) - eligible)},
        },
        "reconciliation": rows,
    }
    target = ROOT / "reports" / "core-loop-02-wp01-universe-reconciliation.json"
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload["counts"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
