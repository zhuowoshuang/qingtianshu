from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.db.session import SessionLocal
from app.models.candidate import CandidateBatch, HorizonScenario, RealizedOutcome
from app.models.report import Report
from app.services.return_protocol_v2 import upsert_v2_for_batch

ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-as-of", type=date.fromisoformat, default=date(2026, 7, 15))
    args = parser.parse_args()
    db = SessionLocal()
    report_fingerprint_before = [(row.id, row.updated_at, row.content_markdown, row.content_json) for row in db.query(Report).order_by(Report.id).all()]
    batches = db.query(CandidateBatch).filter(CandidateBatch.data_nature == "real_market").all()
    totals = {"created_scenarios": 0, "created_outcomes": 0}
    for batch in batches:
        result = upsert_v2_for_batch(db, batch, data_as_of=args.data_as_of)
        for key, value in result.items(): totals[key] += value
    report_fingerprint_after = [(row.id, row.updated_at, row.content_markdown, row.content_json) for row in db.query(Report).order_by(Report.id).all()]
    payload = {
        "data_as_of": args.data_as_of.isoformat(), "batch_count": len(batches), **totals,
        "legacy_scenarios": db.query(HorizonScenario).filter(HorizonScenario.return_protocol_version == "legacy_v1").count(),
        "v2_scenarios": db.query(HorizonScenario).filter(HorizonScenario.return_protocol_version == "v2").count(),
        "legacy_outcomes": db.query(RealizedOutcome).filter(RealizedOutcome.return_protocol_version == "legacy_v1").count(),
        "v2_outcomes": db.query(RealizedOutcome).filter(RealizedOutcome.return_protocol_version == "v2").count(),
        "v2_available": db.query(RealizedOutcome).filter(RealizedOutcome.return_protocol_version == "v2", RealizedOutcome.result_status == "available").count(),
        "report_snapshots_unchanged": report_fingerprint_before == report_fingerprint_after,
    }
    (ROOT / "reports" / "core-loop-02-wp01-return-v2-validation.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
