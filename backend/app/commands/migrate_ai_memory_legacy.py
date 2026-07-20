"""Idempotently label and import legacy research data into the memory domain."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from app.db.session import SessionLocal
from app.models.ai_memory import MemoryEntry
from app.models.report import Report
from app.models.research_item import ResearchItem
from app.models.tracking_record import TrackingRecord


def run() -> dict:
    db = SessionLocal()
    result = {"started_at": datetime.now().isoformat(), "memories_created": 0, "memories_skipped": 0,
              "tracking_labeled": 0, "reports_labeled": 0, "errors": []}
    try:
        for item in db.query(ResearchItem).order_by(ResearchItem.id).all():
            original = (item.added_reason or item.user_note or "").strip()
            if not original:
                result["memories_skipped"] += 1
                continue
            legacy_key = f"research_item:{item.id}"
            if db.query(MemoryEntry.id).filter(MemoryEntry.legacy_key == legacy_key).first():
                result["memories_skipped"] += 1
                continue
            db.add(MemoryEntry(
                user_id=item.user_id, memory_level="quick", status="draft",
                symbol=item.symbol, stock_name=item.stock_name, research_item_id=item.id,
                source_type="legacy_import", original_text=original, user_confirmed=False,
                occurred_on=item.signal_date or (item.added_at.date() if item.added_at else None),
                legacy_key=legacy_key,
            ))
            result["memories_created"] += 1
        for record in db.query(TrackingRecord).all():
            changed = False
            if not record.companionship_status:
                record.companionship_status = "completed" if record.lifecycle_status in {"completed", "archived"} else "observing"
                changed = True
            label = "旧版模拟跟踪记录" if record.tracking_type == "simulated_position" else "旧版观察记录"
            if not record.legacy_tracking_label:
                record.legacy_tracking_label = label
                changed = True
            result["tracking_labeled"] += int(changed)
        for report in db.query(Report).filter(Report.legacy_report.is_(False)).all():
            report.legacy_report = True
            result["reports_labeled"] += 1
        db.commit()
    except Exception as exc:
        db.rollback()
        result["errors"].append({"type": type(exc).__name__, "message": str(exc)})
        raise
    finally:
        db.close()
    result["finished_at"] = datetime.now().isoformat()
    return result


if __name__ == "__main__":
    output = run()
    report_path = Path(__file__).resolve().parents[3] / "reports" / "ai-memory-01-existing-data-migration.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(output, ensure_ascii=False))
