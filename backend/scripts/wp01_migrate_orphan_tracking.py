from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.db.session import SessionLocal
from app.models.research_item import ResearchItem, ResearchItemSourceEvent
from app.models.tracking_record import TrackingRecord

ROOT = Path(__file__).resolve().parents[2]


def serialize_tracking(row: TrackingRecord) -> dict:
    return {"id": row.id, "user_id": row.user_id, "symbol": row.symbol, "stock_name": row.stock_name,
            "research_item_id": row.research_item_id, "candidate_batch_id": row.candidate_batch_id,
            "candidate_item_id": row.candidate_item_id, "planned_entry_condition": row.planned_entry_condition,
            "tracking_type": row.tracking_type, "created_at": row.created_at.isoformat() if row.created_at else None}


def run() -> dict:
    db = SessionLocal()
    orphans = db.query(TrackingRecord).filter(TrackingRecord.research_item_id.is_(None)).order_by(TrackingRecord.id).all()
    before = [serialize_tracking(row) for row in orphans]
    linked = []
    for row in orphans:
        item = db.query(ResearchItem).filter(
            ResearchItem.user_id == row.user_id, ResearchItem.symbol == row.symbol,
            ResearchItem.is_active.is_(True),
        ).order_by(ResearchItem.id.desc()).first()
        reused = item is not None
        if item is None:
            item = ResearchItem(
                user_id=row.user_id, symbol=row.symbol, stock_name=row.stock_name,
                source_type="system_candidate" if row.candidate_item_id else "user_added",
                candidate_batch_id=row.candidate_batch_id, candidate_item_id=row.candidate_item_id,
                added_reason=row.planned_entry_condition or "从历史跟踪记录恢复研究对象",
                research_status="observe", is_active=True, added_at=row.created_at,
            )
            db.add(item); db.flush()
            db.add(ResearchItemSourceEvent(
                research_item_id=item.id, source_type="historical_candidate" if row.candidate_item_id else "user_added",
                candidate_batch_id=row.candidate_batch_id, candidate_item_id=row.candidate_item_id,
                source_description=f"wp01_orphan_tracking_migration:tracking_id={row.id}", created_at=row.created_at or datetime.now(),
            ))
        row.research_item_id = item.id
        linked.append({"tracking_id": row.id, "research_item_id": item.id, "reused": reused})
    db.commit()
    after = [serialize_tracking(row) for row in db.query(TrackingRecord).order_by(TrackingRecord.id).all()]
    remaining = db.query(TrackingRecord).filter(TrackingRecord.research_item_id.is_(None)).count()
    return {"before": before, "created_or_reused": linked, "after": after,
            "remaining_orphan_count": remaining,
            "idempotence": {"rerun_expected_new_links": 0, "rule": "active user_id+symbol research item is reused"},
            "rollback": "restore the timestamped database backup; do not delete shared research items in place"}


if __name__ == "__main__":
    payload = run()
    target = ROOT / "reports" / "core-loop-02-wp01-orphan-tracking-migration.json"
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
