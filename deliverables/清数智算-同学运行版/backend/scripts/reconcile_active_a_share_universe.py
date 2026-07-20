"""Reconcile the formal stock master to the active A-share universe."""
from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import sqlite3
import sys

import akshare as ak

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.data_providers.eastmoney_provider import EastMoneyProvider


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB = ROOT / "backend" / "stock_agent.db"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", type=Path, default=DEFAULT_DB)
    parser.add_argument("--cutoff", default="2026-07-15")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--known-backup", type=Path)
    args = parser.parse_args()
    if args.apply and (not args.known_backup or not args.known_backup.exists()):
        parser.error("--apply requires an existing --known-backup")

    official = ak.stock_info_a_code_name()
    official_rows = {
        str(row["code"]).zfill(6): str(row["name"]).strip()
        for _, row in official.iterrows()
        if str(row["code"]).strip()
    }
    market_frame = EastMoneyProvider().fetch_stock_list("A_SHARE")
    industries = {
        str(row["symbol"]).zfill(6): str(row.get("industry") or "").strip()
        for _, row in market_frame.iterrows()
    }
    db_path = args.database.resolve()
    db = sqlite3.connect(str(db_path), timeout=60)
    current = {str(row[0]): row for row in db.execute(
        "SELECT symbol,name,status,industry,exchange FROM stocks WHERE market='A_SHARE'"
    )}
    official_codes = set(official_rows)
    active_before = {code for code, row in current.items() if row[2] == "ACTIVE"}
    result = {
        "database": str(db_path), "cutoff": args.cutoff, "official_source": "akshare.stock_info_a_code_name",
        "official_active_count": len(official_codes), "active_before": len(active_before),
        "to_add": len(official_codes - set(current)), "to_reactivate": len({c for c in official_codes & set(current) if current[c][2] != 'ACTIVE'}),
        "to_deactivate": len(active_before - official_codes), "write_enabled": args.apply,
    }
    if not args.apply:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    now = datetime.now().isoformat()
    for code, name in official_rows.items():
        exchange = "BJ" if code.startswith(("4", "8", "92")) else ("SH" if code.startswith(("5", "6", "9")) else "SZ")
        industry = industries.get(code) or None
        existing = db.execute("SELECT id FROM stocks WHERE symbol=?", (code,)).fetchone()
        if existing:
            db.execute(
                "UPDATE stocks SET name=?,market='A_SHARE',exchange=?,currency='CNY',status='ACTIVE',"
                "industry=COALESCE(NULLIF(?,''),industry),updated_at=? WHERE id=?",
                (name, exchange, industry, now, existing[0]),
            )
        else:
            db.execute(
                "INSERT INTO stocks(symbol,name,market,exchange,industry,currency,status,created_at,updated_at) "
                "VALUES (?,?,?,?,?,'CNY','ACTIVE',?,?)",
                (code, name, "A_SHARE", exchange, industry, now, now),
            )
    if active_before - official_codes:
        placeholders = ",".join("?" for _ in active_before - official_codes)
        db.execute(
            f"UPDATE stocks SET status='INACTIVE',updated_at=? WHERE market='A_SHARE' AND symbol IN ({placeholders})",
            (now, *sorted(active_before - official_codes)),
        )
    # A current-day security master can contain listings that did not yet exist at
    # the requested historical cutoff. Keep them, but do not expose them as active
    # in the cutoff snapshot until a price at or before that date exists.
    db.execute(
        "UPDATE stocks SET status='PENDING',updated_at=? WHERE market='A_SHARE' AND status='ACTIVE' "
        "AND NOT EXISTS (SELECT 1 FROM daily_prices dp WHERE dp.stock_id=stocks.id AND dp.trade_date<=?)",
        (now, args.cutoff),
    )
    db.commit()
    result.update({
        "active_after": db.execute("SELECT COUNT(*) FROM stocks WHERE market='A_SHARE' AND status='ACTIVE'").fetchone()[0],
        "pending_after_cutoff": db.execute("SELECT COUNT(*) FROM stocks WHERE market='A_SHARE' AND status='PENDING'").fetchone()[0],
        "industry_covered_after": db.execute(
            "SELECT COUNT(*) FROM stocks WHERE market='A_SHARE' AND status='ACTIVE' AND industry IS NOT NULL AND trim(industry)<>''"
        ).fetchone()[0],
        "known_backup": str(args.known_backup.resolve()),
    })
    report = ROOT / "reports" / "a-share-universe-reconciliation-20260715.json"
    report.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
