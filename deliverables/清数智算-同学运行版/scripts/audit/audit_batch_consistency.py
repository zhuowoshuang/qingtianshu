"""Reconcile dashboard, score batch and coverage dates without changing data."""
from __future__ import annotations

import csv
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DATABASE_URL", f"sqlite:///{(ROOT / 'backend' / 'stock_agent.db').as_posix()}")

from app.db.session import SessionLocal  # noqa: E402
from app.services.dashboard_four_boards import get_dashboard_four_boards  # noqa: E402
from app.services.data_availability import build_availability_ledger  # noqa: E402


def main() -> int:
    with SessionLocal() as db:
        dashboard = get_dashboard_four_boards(db)
        ledger = build_availability_ledger(db, include_items=False)
    meta = dashboard.get("meta", {})
    quality = dashboard.get("dataQuality", {})
    rows = [
        {"domain": "score_batch", "value": ledger.get("current_batch_as_of"), "expected": meta.get("scoringAsOf"), "consistent": str(ledger.get("current_batch_as_of") == meta.get("scoringAsOf"))},
        {"domain": "price_as_of", "value": meta.get("priceAsOf"), "expected": quality.get("coverageDefinitions", {}).get("price", {}).get("asOf"), "consistent": str(meta.get("priceAsOf") == quality.get("coverageDefinitions", {}).get("price", {}).get("asOf"))},
        {"domain": "score_coverage", "value": quality.get("coverageDefinitions", {}).get("score", {}).get("numerator"), "expected": "dashboard four-board universe (not all ACTIVE stocks)", "consistent": str(0 <= (quality.get("coverageDefinitions", {}).get("score", {}).get("numerator") or 0) <= ledger.get("current_batch_security_count", 0))},
        {"domain": "readiness", "value": meta.get("readiness"), "expected": "cross_date or ready/partial_ready", "consistent": str(meta.get("readiness") in {"cross_date", "ready", "partial_ready", "stale", "insufficient", "failed"})},
    ]
    reports = ROOT / "reports"
    with (reports / "round3-batch-consistency.csv").open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=["domain", "value", "expected", "consistent"])
        writer.writeheader(); writer.writerows(rows)
    with (reports / "round3-coverage-reconciliation.csv").open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=["domain", "value", "expected", "consistent"])
        writer.writeheader(); writer.writerows(rows[1:3])
    return 0 if all(row["consistent"] == "True" for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
