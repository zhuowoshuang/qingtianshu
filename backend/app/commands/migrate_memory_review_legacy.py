"""Idempotently create review tasks only from explicit legacy review dates."""
from __future__ import annotations

import argparse
import json
from datetime import datetime, time

from app.db.session import SessionLocal
from app.models.ai_memory import MemoryEntry, MemoryReviewTask, ReflectionSession


def run(*, apply: bool) -> dict:
    db = SessionLocal()
    result = {"mode": "apply" if apply else "dry_run", "memory_candidates": 0, "reflection_candidates": 0, "created": 0, "reused": 0, "source_text_modified": 0}
    try:
        memories = db.query(MemoryEntry).filter(MemoryEntry.deleted_at.is_(None), MemoryEntry.next_review_date.is_not(None)).all()
        reflections = db.query(ReflectionSession).filter(ReflectionSession.deleted_at.is_(None), ReflectionSession.status == "draft", ReflectionSession.planned_review_date.is_not(None)).all()
        result["memory_candidates"] = len(memories); result["reflection_candidates"] = len(reflections)
        rows = []
        for item in memories:
            rows.append({"user_id": item.user_id, "symbol": item.symbol, "stock_name": item.stock_name, "source_memory_id": item.id, "source_reflection_id": None, "task_type": "scheduled_review", "due_at": datetime.combine(item.next_review_date, time.min), "trigger_reason": f"旧记忆中明确设置的回看日期 {item.next_review_date.isoformat()} 已迁移为复盘任务。"})
        for item in reflections:
            rows.append({"user_id": item.user_id, "symbol": item.symbol, "stock_name": item.stock_name, "source_memory_id": item.source_memory_id, "source_reflection_id": item.id, "task_type": "unfinished_reflection", "due_at": datetime.combine(item.planned_review_date, time.min), "trigger_reason": f"旧复盘草稿中明确设置的回看日期 {item.planned_review_date.isoformat()} 已迁移为复盘任务。"})
        for values in rows:
            existing = db.query(MemoryReviewTask.id).filter(MemoryReviewTask.user_id == values["user_id"], MemoryReviewTask.source_memory_id == values["source_memory_id"], MemoryReviewTask.source_reflection_id == values["source_reflection_id"], MemoryReviewTask.task_type == values["task_type"], MemoryReviewTask.archived_at.is_(None)).first()
            if existing: result["reused"] += 1; continue
            result["created"] += 1
            if apply: db.add(MemoryReviewTask(status="pending", ai_suggested=False, **values))
        if apply: db.commit()
        else: db.rollback()
        return result
    except Exception:
        db.rollback(); raise
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run(apply=args.apply), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
