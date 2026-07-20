"""Safely regenerate versioned formal scores and research signals."""
from __future__ import annotations

import argparse
from datetime import date, datetime
import json
from pathlib import Path
import shutil

from sqlalchemy import func

from app.db.migration_guard import assert_schema_current
from app.db.session import SessionLocal, engine
from app.models.daily_price import DailyPrice
from app.models.stock import Stock
from app.models.stock_score import StockScore
from app.services.real_pipeline import backfill_missing_prices, bootstrap_full_scores_and_signals
from app.services.scoring import SCORE_METHOD_VERSION


def _backup_sqlite() -> str:
    database = engine.url.database
    if engine.url.get_backend_name() != "sqlite" or not database:
        raise RuntimeError("--backup only supports SQLite; use the platform backup and pass --no-backup")
    source = Path(database).resolve()
    if not source.exists():
        raise RuntimeError(f"database not found: {source}")
    backup_dir = source.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    target = backup_dir / f"stock_agent_before_score_v2_{datetime.now():%Y%m%d_%H%M%S}.db"
    shutil.copy2(source, target)
    return str(target)


def _audit(db, markets: tuple[str, ...], limit: int | None) -> dict:
    active_query = db.query(Stock.id).filter(Stock.status == "ACTIVE", Stock.market.in_(markets))
    if limit is not None:
        active_query = active_query.order_by(Stock.id.asc()).limit(max(0, limit))
    stock_ids = [row[0] for row in active_query.all()]
    priced = 0
    if stock_ids:
        priced = (
            db.query(func.count(func.distinct(DailyPrice.stock_id)))
            .filter(DailyPrice.stock_id.in_(stock_ids))
            .scalar()
            or 0
        )
    current_method = (
        db.query(StockScore)
        .filter(StockScore.stock_id.in_(stock_ids), StockScore.method_version == SCORE_METHOD_VERSION)
        .count()
        if stock_ids
        else 0
    )
    return {
        "markets": list(markets),
        "bounded_active_stocks": len(stock_ids),
        "priced_stocks": int(priced),
        "current_method_rows_before": current_method,
        "method_version": SCORE_METHOD_VERSION,
        "write_enabled": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Regenerate formal scores/signals with explicit write approval")
    parser.add_argument("--markets", default="A_SHARE", help="Comma-separated markets; default A_SHARE")
    parser.add_argument("--limit", type=int, default=None, help="Bound active stocks for a staged rollout")
    parser.add_argument("--backfill-limit", type=int, default=0, help="Explicitly fetch prices for up to N stocks")
    parser.add_argument("--backfill-days", type=int, default=180)
    parser.add_argument("--as-of", type=date.fromisoformat, help="Point-in-time cutoff; defaults to latest price date")
    parser.add_argument("--apply", action="store_true", help="Write scores/signals; default is audit only")
    parser.add_argument("--backup", action="store_true", help="Back up SQLite before writing")
    parser.add_argument("--no-backup", action="store_true", help="Confirm an external database backup already exists")
    args = parser.parse_args()

    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be greater than zero")
    if args.apply and not args.backup and not args.no_backup:
        parser.error("--apply requires --backup or --no-backup")

    assert_schema_current(engine)
    markets = tuple(value.strip().upper() for value in args.markets.split(",") if value.strip())
    if not markets or any(value not in {"A_SHARE", "HK"} for value in markets):
        parser.error("--markets only accepts A_SHARE and HK")

    db = SessionLocal()
    try:
        audit = _audit(db, markets, args.limit)
        print("=== score regeneration audit ===")
        print(json.dumps(audit, ensure_ascii=False, indent=2, default=str))
        if not args.apply:
            print("audit-only: no database writes; use --apply with a backup option")
            return 0

        if args.backup:
            print(f"backup: {_backup_sqlite()}")
        if args.backfill_limit:
            backfill = backfill_missing_prices(
                db,
                markets=markets,
                limit=args.backfill_limit,
                max_days=args.backfill_days,
            )
            print(json.dumps({"price_backfill": backfill}, ensure_ascii=False, indent=2, default=str))

        result = bootstrap_full_scores_and_signals(db, markets=markets, limit=args.limit, as_of_date=args.as_of)
        result["method_version"] = SCORE_METHOD_VERSION
        print("=== score regeneration result ===")
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
