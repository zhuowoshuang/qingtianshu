"""Write the read-only all-market availability ledger and reconciliation evidence."""
from __future__ import annotations

import csv
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DATABASE_URL", f"sqlite:///{(ROOT / 'backend' / 'stock_agent.db').as_posix()}")

from app.db.session import SessionLocal  # noqa: E402
from app.services.data_availability import AVAILABILITY_STATUSES, build_availability_ledger  # noqa: E402


def main() -> int:
    reports = ROOT / "reports"
    reports.mkdir(exist_ok=True)
    with SessionLocal() as db:
        ledger = build_availability_ledger(db, include_items=True)
    (reports / "round3-universe-coverage.json").write_text(json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")
    items = ledger.get("items", [])
    with (reports / "round3-universe-coverage.csv").open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=sorted(items[0]) if items else ["symbol", "availability_status"])
        writer.writeheader()
        writer.writerows(items)
    counts = ledger["counts"]
    record = ledger["record_counts"]
    reconcile = sum(counts.values()) == ledger["universe_total"] and record["current_batch_unique_securities"] == ledger["current_batch_security_count"]
    (reports / "round3-record-count-reconciliation.md").write_text(
        "# Round 3 记录数核对\n\n"
        f"- ACTIVE universe: {ledger['universe_total']}\n"
        f"- current batch: {ledger['current_batch_as_of']}\n"
        f"- current batch records: {record['current_batch_score_records']}\n"
        f"- current batch unique securities: {record['current_batch_unique_securities']}\n"
        f"- status counts sum to universe: {'PASS' if sum(counts.values()) == ledger['universe_total'] else 'FAIL'}\n"
        f"- ledger reconciliation: {'PASS' if reconcile else 'FAIL'}\n",
        encoding="utf-8",
    )
    return 0 if reconcile and all(key in AVAILABILITY_STATUSES for key in counts) else 1


if __name__ == "__main__":
    raise SystemExit(main())
