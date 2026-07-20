"""Audit and quarantine irreparably invalid OHLC rows.

The command is deliberately dry-run by default.  It only removes rows that
cannot represent a valid OHLC candle; missing pre_close and missing valuation
fields are reported, not guessed or overwritten.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parents[2]
DB_PATH = BASE_DIR / "stock_agent.db"
BACKUP_DIR = BASE_DIR / "backups"
REPORT_DIR = BASE_DIR.parent / "reports"

INVALID_OHLC = """
    close IS NULL OR close <= 0 OR open IS NULL OR open <= 0
    OR high IS NULL OR high <= 0 OR low IS NULL OR low <= 0
    OR high < low OR high < open OR high < close
    OR low > open OR low > close
"""


def _backup_database(source: Path, destination: Path) -> None:
    source_db = sqlite3.connect(source)
    destination_db = sqlite3.connect(destination)
    try:
        source_db.backup(destination_db)
    finally:
        destination_db.close()
        source_db.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit and repair invalid market OHLC data")
    parser.add_argument("--apply", action="store_true", help="delete invalid OHLC rows")
    parser.add_argument("--backup", action="store_true", help="create a SQLite backup before --apply")
    args = parser.parse_args()

    if not DB_PATH.exists():
        raise SystemExit(f"DB not found: {DB_PATH}")
    if args.apply and not args.backup:
        raise SystemExit("--apply requires --backup")

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    report_path = REPORT_DIR / f"market_data_cleanup_{stamp}.json"
    backup_path = BACKUP_DIR / f"stock_agent_before_market_cleanup_{stamp}.db"

    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    try:
        invalid_rows = [
            dict(row)
            for row in db.execute(
                f"SELECT * FROM daily_prices WHERE {INVALID_OHLC} ORDER BY trade_date, stock_id, id"
            ).fetchall()
        ]
        invalid_ids = [row["id"] for row in invalid_rows]
        result = {
            "database": str(DB_PATH),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "mode": "apply" if args.apply else "dry_run",
            "invalid_ohlc_count": len(invalid_rows),
            "pre_close_missing_count": db.execute(
                "SELECT COUNT(*) FROM daily_prices WHERE pre_close IS NULL"
            ).fetchone()[0],
            "invalid_financial_roe_count": db.execute(
                "SELECT COUNT(*) FROM financial_metrics "
                "WHERE roe IS NOT NULL AND (roe < -100 OR roe > 100)"
            ).fetchone()[0],
            "invalid_ohlc_rows": invalid_rows,
            "deleted_count": 0,
            "backup": None,
        }

        if args.apply and invalid_ids:
            BACKUP_DIR.mkdir(parents=True, exist_ok=True)
            _backup_database(DB_PATH, backup_path)
            result["backup"] = str(backup_path)
            db.execute("BEGIN")
            db.executemany("DELETE FROM daily_prices WHERE id = ?", [(row_id,) for row_id in invalid_ids])
            result["deleted_count"] = db.total_changes
            db.commit()
            integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
            if integrity != "ok":
                raise RuntimeError(f"SQLite integrity_check failed: {integrity}")

        report_path.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        print(json.dumps({key: result[key] for key in (
            "mode", "invalid_ohlc_count", "pre_close_missing_count",
            "invalid_financial_roe_count", "deleted_count", "backup",
        )}, ensure_ascii=False, indent=2))
        print(f"report: {report_path}")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
