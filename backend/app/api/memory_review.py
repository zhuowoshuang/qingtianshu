"""Review-task, evidence-pattern and weekly-reflection APIs."""
from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from app.api.auth import get_current_user
from app.db.session import get_db
from app.models.ai_memory import MemoryEntry, MemoryReviewTask, ReflectionSession, UserConfirmedPattern, WeeklyReflection
from app.services.memory_review import market_data_state, stock_fact_snapshot, weekly_facts


router = APIRouter(prefix="/api", tags=["复盘与记忆"])
TASK_TYPES = {"scheduled_review", "user_requested", "stale_memory", "judgment_changed", "unfinished_reflection", "ai_suggested"}


def _iso(value):
    return value.isoformat() if value else None


def _json(value: str | None, fallback):
    if not value:
        return fallback
    try:
        return json.loads(value)
    except (json.JSONDecodeError, TypeError):
        return fallback


def _owned(db: Session, model, item_id: int, user_id: int, deleted_field: str | None = None):
    query = db.query(model).filter(model.id == item_id, model.user_id == user_id)
    if deleted_field:
        query = query.filter(getattr(model, deleted_field).is_(None))
    item = query.first()
    if not item:
        raise HTTPException(404, "记录不存在")
    return item


def _memory_item(item: MemoryEntry | None) -> dict | None:
    if not item:
        return None
    return {
        "id": item.id, "memory_level": item.memory_level, "status": item.status, "symbol": item.symbol,
        "stock_name": item.stock_name, "source_type": item.source_type, "original_text": item.original_text,
        "ai_summary": item.ai_summary, "ai_observation": item.ai_observation, "user_confirmed": item.user_confirmed,
        "emotional_state": item.emotional_state, "self_reported_position": item.self_reported_position,
        "expectation": item.expectation, "main_concern": item.main_concern,
        "validation_question": item.validation_question, "next_review_date": _iso(item.next_review_date),
        "occurred_on": _iso(item.occurred_on), "data_as_of": _iso(item.data_as_of),
        "created_at": _iso(item.created_at), "confirmed_at": _iso(item.confirmed_at),
    }


def _reflection_item(item: ReflectionSession) -> dict:
    return {
        "id": item.id, "status": item.status, "symbol": item.symbol, "stock_name": item.stock_name,
        "source_memory_id": item.source_memory_id, "review_task_id": item.review_task_id,
        "original_text": item.original_text, "decision_context": item.decision_context,
        "outcome_text": item.outcome_text, "ai_summary": item.ai_summary, "ai_observation": item.ai_observation,
        "market_snapshot": _json(item.market_snapshot_json, None), "data_as_of": _iso(item.data_as_of),
        "judgment_change": item.judgment_change, "feeling_change": item.feeling_change,
        "user_conclusion": item.user_conclusion, "future_reminder": item.future_reminder,
        "user_confirmed": item.user_confirmed, "planned_review_date": _iso(item.planned_review_date),
        "confirmed_at": _iso(item.confirmed_at), "created_at": _iso(item.created_at),
    }


def _task_item(db: Session, item: MemoryReviewTask, with_facts: bool = True) -> dict:
    memory = None
    if item.source_memory_id:
        memory = db.query(MemoryEntry).filter(MemoryEntry.id == item.source_memory_id, MemoryEntry.user_id == item.user_id, MemoryEntry.deleted_at.is_(None)).first()
    return {
        "id": item.id, "symbol": item.symbol, "stock_name": item.stock_name, "source_memory_id": item.source_memory_id,
        "source_reflection_id": item.source_reflection_id, "task_type": item.task_type, "due_at": _iso(item.due_at),
        "trigger_reason": item.trigger_reason, "ai_suggested": item.ai_suggested, "status": item.status,
        "started_at": _iso(item.started_at), "completed_at": _iso(item.completed_at), "created_at": _iso(item.created_at),
        "source_memory": _memory_item(memory), "current_facts": stock_fact_snapshot(db, item.symbol) if with_facts else None,
    }


class ReviewTaskCreate(BaseModel):
    symbol: str | None = Field(default=None, max_length=20)
    stock_name: str | None = Field(default=None, max_length=100)
    source_memory_id: int | None = None
    source_reflection_id: int | None = None
    task_type: str = Field(default="user_requested", max_length=30)
    due_at: datetime | None = None
    trigger_reason: str = Field(min_length=2, max_length=2000)
    ai_suggested: bool = False

    @model_validator(mode="after")
    def validate_task(self):
        if self.task_type not in TASK_TYPES:
            raise ValueError("不支持的复盘任务类型")
        if self.task_type == "ai_suggested" and not self.ai_suggested:
            raise ValueError("AI建议任务必须明确标记 ai_suggested")
        return self


class ReviewTaskComplete(BaseModel):
    reflection_id: int


class PatternDraftCreate(BaseModel):
    original_text: str = Field(min_length=2, max_length=12000)
    ai_summary: str | None = Field(default=None, max_length=12000)
    symbol: str | None = Field(default=None, max_length=20)
    pattern_type: str = Field(default="decision_habit", max_length=30)
    evidence_memory_ids: list[int] = Field(default_factory=list, max_length=50)
    evidence_reflection_ids: list[int] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def has_evidence(self):
        if not self.evidence_memory_ids and not self.evidence_reflection_ids:
            raise ValueError("长期模式草稿必须关联至少一条用户证据")
        return self


class WeeklyGenerate(BaseModel):
    period_start: date
    period_end: date

    @model_validator(mode="after")
    def period_valid(self):
        if self.period_end < self.period_start or (self.period_end - self.period_start).days > 31:
            raise ValueError("周度回顾日期范围无效")
        return self


class WeeklyPatch(BaseModel):
    content: dict


@router.get("/memory-review/overview")
def overview(db: Session = Depends(get_db), user=Depends(get_current_user)):
    now = datetime.now()
    week_start = date.today() - timedelta(days=date.today().weekday())
    memory_query = db.query(MemoryEntry).filter(MemoryEntry.user_id == user.id, MemoryEntry.deleted_at.is_(None))
    total = memory_query.count()
    week_new = memory_query.filter(func.coalesce(MemoryEntry.occurred_on, func.date(MemoryEntry.created_at)) >= week_start).count()
    due_query = db.query(MemoryReviewTask).filter(MemoryReviewTask.user_id == user.id, MemoryReviewTask.archived_at.is_(None), MemoryReviewTask.status.in_(["pending", "in_progress"]))
    due_count = due_query.filter((MemoryReviewTask.due_at.is_(None)) | (MemoryReviewTask.due_at <= now)).count()
    due_rows = due_query.order_by(MemoryReviewTask.due_at.is_(None), MemoryReviewTask.due_at, desc(MemoryReviewTask.created_at)).limit(5).all()
    completed = db.query(func.count(ReflectionSession.id)).filter(ReflectionSession.user_id == user.id, ReflectionSession.status == "confirmed", ReflectionSession.deleted_at.is_(None)).scalar() or 0
    pending_patterns = db.query(UserConfirmedPattern).filter(UserConfirmedPattern.user_id == user.id, UserConfirmedPattern.status == "draft", UserConfirmedPattern.deleted_at.is_(None)).order_by(desc(UserConfirmedPattern.created_at)).limit(3).all()
    recent = memory_query.order_by(desc(MemoryEntry.created_at)).limit(5).all()
    facts, _, _ = weekly_facts(db, user.id, week_start, date.today())
    return {
        "counts": {"total_memories": total, "pending_reviews": due_count, "completed_reflections": completed, "pending_patterns": len(pending_patterns), "week_new": week_new},
        "due_tasks": [_task_item(db, x) for x in due_rows],
        "recent_memories": [_memory_item(x) for x in recent],
        "pending_patterns": [{"id": x.id, "original_text": x.original_text, "ai_summary": x.ai_summary, "evidence_count": len(_json(x.evidence_memory_ids_json, [])) + len(_json(x.evidence_reflection_ids_json, []))} for x in pending_patterns],
        "weekly_summary_preview": facts,
        **market_data_state(db),
    }


@router.get("/memory-review/tasks")
def list_tasks(
    status: str | None = None,
    task_type: str | None = None,
    sort: Literal["due", "created", "stock"] = "due",
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db), user=Depends(get_current_user),
):
    query = db.query(MemoryReviewTask).filter(MemoryReviewTask.user_id == user.id, MemoryReviewTask.archived_at.is_(None))
    if status: query = query.filter(MemoryReviewTask.status == status)
    if task_type: query = query.filter(MemoryReviewTask.task_type == task_type)
    total = query.count()
    ordering = {"created": desc(MemoryReviewTask.created_at), "stock": MemoryReviewTask.stock_name, "due": MemoryReviewTask.due_at.is_(None)}[sort]
    rows = query.order_by(ordering, MemoryReviewTask.due_at, desc(MemoryReviewTask.created_at)).offset((page - 1) * page_size).limit(page_size).all()
    return {"items": [_task_item(db, x) for x in rows], "pagination": {"page": page, "page_size": page_size, "total": total, "total_pages": (total + page_size - 1) // page_size}, **market_data_state(db)}


@router.post("/memory-review/tasks", status_code=201)
def create_task(payload: ReviewTaskCreate, db: Session = Depends(get_db), user=Depends(get_current_user)):
    memory = None
    if payload.source_memory_id:
        memory = _owned(db, MemoryEntry, payload.source_memory_id, user.id, "deleted_at")
    if payload.source_reflection_id:
        _owned(db, ReflectionSession, payload.source_reflection_id, user.id, "deleted_at")
    existing = db.query(MemoryReviewTask).filter(
        MemoryReviewTask.user_id == user.id,
        MemoryReviewTask.source_memory_id == payload.source_memory_id,
        MemoryReviewTask.source_reflection_id == payload.source_reflection_id,
        MemoryReviewTask.task_type == payload.task_type,
        MemoryReviewTask.status.in_(["pending", "in_progress"]),
        MemoryReviewTask.archived_at.is_(None),
    ).first()
    if existing:
        result = _task_item(db, existing); result["reused"] = True; return result
    values = payload.model_dump()
    if memory:
        values["symbol"] = values["symbol"] or memory.symbol
        values["stock_name"] = values["stock_name"] or memory.stock_name
    item = MemoryReviewTask(user_id=user.id, status="pending", **values)
    db.add(item); db.flush()
    result = _task_item(db, item); result["reused"] = False; return result


@router.get("/memory-review/tasks/{item_id}")
def get_task(item_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    return _task_item(db, _owned(db, MemoryReviewTask, item_id, user.id, "archived_at"))


@router.post("/memory-review/tasks/{item_id}/start")
def start_task(item_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    item = _owned(db, MemoryReviewTask, item_id, user.id, "archived_at")
    if item.status not in {"pending", "in_progress"}: raise HTTPException(409, "只有待复盘任务可以开始")
    item.status = "in_progress"; item.started_at = item.started_at or datetime.now(); db.flush()
    return _task_item(db, item)


@router.post("/memory-review/tasks/{item_id}/dismiss")
def dismiss_task(item_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    item = _owned(db, MemoryReviewTask, item_id, user.id, "archived_at")
    if item.status == "completed": raise HTTPException(409, "已完成任务不能忽略")
    item.status = "dismissed"; db.flush(); return _task_item(db, item, False)


@router.post("/memory-review/tasks/{item_id}/complete")
def complete_task(item_id: int, payload: ReviewTaskComplete, db: Session = Depends(get_db), user=Depends(get_current_user)):
    item = _owned(db, MemoryReviewTask, item_id, user.id, "archived_at")
    reflection = _owned(db, ReflectionSession, payload.reflection_id, user.id, "deleted_at")
    if reflection.status != "confirmed" or not reflection.user_confirmed:
        raise HTTPException(409, "复盘必须经用户确认后才能完成任务")
    if reflection.review_task_id not in (None, item.id):
        raise HTTPException(409, "该复盘已关联其他任务")
    reflection.review_task_id = item.id
    item.source_reflection_id = reflection.id; item.status = "completed"; item.completed_at = datetime.now(); db.flush()
    return _task_item(db, item, False)


@router.post("/confirmed-patterns/drafts", status_code=201)
def create_pattern_draft(payload: PatternDraftCreate, db: Session = Depends(get_db), user=Depends(get_current_user)):
    memory_ids = [x[0] for x in db.query(MemoryEntry.id).filter(MemoryEntry.user_id == user.id, MemoryEntry.id.in_(payload.evidence_memory_ids), MemoryEntry.status == "confirmed", MemoryEntry.deleted_at.is_(None)).all()] if payload.evidence_memory_ids else []
    reflection_ids = [x[0] for x in db.query(ReflectionSession.id).filter(ReflectionSession.user_id == user.id, ReflectionSession.id.in_(payload.evidence_reflection_ids), ReflectionSession.status == "confirmed", ReflectionSession.deleted_at.is_(None)).all()] if payload.evidence_reflection_ids else []
    if len(memory_ids) != len(set(payload.evidence_memory_ids)) or len(reflection_ids) != len(set(payload.evidence_reflection_ids)):
        raise HTTPException(400, "证据不存在、未确认或不属于当前用户")
    item = UserConfirmedPattern(user_id=user.id, status="draft", user_confirmed=False, original_text=payload.original_text, ai_summary=payload.ai_summary, symbol=payload.symbol, pattern_type=payload.pattern_type, evidence_memory_ids_json=json.dumps(memory_ids), evidence_reflection_ids_json=json.dumps(reflection_ids), use_in_future_context=False)
    db.add(item); db.flush(); return {"id": item.id, "status": item.status, "user_confirmed": False}


@router.post("/confirmed-patterns/{item_id}/confirm")
def confirm_pattern(item_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    item = _owned(db, UserConfirmedPattern, item_id, user.id, "deleted_at")
    if not _json(item.evidence_memory_ids_json, []) and not _json(item.evidence_reflection_ids_json, []): raise HTTPException(409, "无证据模式不能确认")
    item.status = "confirmed"; item.user_confirmed = True; item.confirmed_at = datetime.now(); item.disabled_at = None; item.use_in_future_context = True; db.flush()
    return {"id": item.id, "status": item.status, "user_confirmed": True, "use_in_future_context": True}


@router.post("/confirmed-patterns/{item_id}/enable")
def enable_pattern(item_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    item = _owned(db, UserConfirmedPattern, item_id, user.id, "deleted_at")
    if not item.user_confirmed: raise HTTPException(409, "未确认模式不能启用")
    item.status = "confirmed"; item.disabled_at = None; item.use_in_future_context = True; db.flush(); return {"id": item.id, "status": item.status, "use_in_future_context": True}


@router.post("/confirmed-patterns/{item_id}/disable")
def disable_pattern(item_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    item = _owned(db, UserConfirmedPattern, item_id, user.id, "deleted_at")
    item.status = "disabled"; item.disabled_at = datetime.now(); item.use_in_future_context = False; db.flush(); return {"id": item.id, "status": item.status, "use_in_future_context": False}


def _weekly_item(item: WeeklyReflection) -> dict:
    return {"id": item.id, "period_start": _iso(item.period_start), "period_end": _iso(item.period_end), "data_as_of": _iso(item.data_as_of), "status": item.status, "user_confirmed": item.user_confirmed, "content": _json(item.confirmed_json if item.user_confirmed else item.draft_json, {}), "source_memory_ids": _json(item.source_memory_ids_json, []), "source_reflection_ids": _json(item.source_reflection_ids_json, []), "generated_at": _iso(item.generated_at), "confirmed_at": _iso(item.confirmed_at)}


@router.get("/weekly-reflections")
def list_weekly_reflections(db: Session = Depends(get_db), user=Depends(get_current_user)):
    rows = db.query(WeeklyReflection).filter(WeeklyReflection.user_id == user.id, WeeklyReflection.archived_at.is_(None)).order_by(desc(WeeklyReflection.period_end), desc(WeeklyReflection.id)).limit(52).all()
    return {"items": [_weekly_item(x) for x in rows], **market_data_state(db)}


@router.post("/weekly-reflections/generate", status_code=201)
def generate_weekly(payload: WeeklyGenerate, db: Session = Depends(get_db), user=Depends(get_current_user)):
    existing = db.query(WeeklyReflection).filter(WeeklyReflection.user_id == user.id, WeeklyReflection.period_start == payload.period_start, WeeklyReflection.period_end == payload.period_end, WeeklyReflection.status == "draft", WeeklyReflection.archived_at.is_(None)).first()
    if existing: result = _weekly_item(existing); result["reused"] = True; return result
    facts, memory_ids, reflection_ids = weekly_facts(db, user.id, payload.period_start, payload.period_end)
    state = market_data_state(db)
    item = WeeklyReflection(user_id=user.id, period_start=payload.period_start, period_end=payload.period_end, data_as_of=date.fromisoformat(state["data_as_of"]) if state["data_as_of"] else None, draft_json=json.dumps(facts, ensure_ascii=False), source_memory_ids_json=json.dumps(memory_ids), source_reflection_ids_json=json.dumps(reflection_ids), status="draft", user_confirmed=False)
    db.add(item); db.flush(); result = _weekly_item(item); result["reused"] = False; return result


@router.get("/weekly-reflections/{item_id}")
def get_weekly(item_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    return _weekly_item(_owned(db, WeeklyReflection, item_id, user.id, "archived_at"))


@router.patch("/weekly-reflections/{item_id}")
def patch_weekly(item_id: int, payload: WeeklyPatch, db: Session = Depends(get_db), user=Depends(get_current_user)):
    item = _owned(db, WeeklyReflection, item_id, user.id, "archived_at")
    if item.user_confirmed: raise HTTPException(409, "已确认周度回顾快照不可改写")
    item.draft_json = json.dumps(payload.content, ensure_ascii=False); db.flush(); return _weekly_item(item)


@router.post("/weekly-reflections/{item_id}/confirm")
def confirm_weekly(item_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    item = _owned(db, WeeklyReflection, item_id, user.id, "archived_at")
    item.confirmed_json = item.draft_json; item.status = "confirmed"; item.user_confirmed = True; item.confirmed_at = datetime.now(); db.flush(); return _weekly_item(item)


@router.delete("/weekly-reflections/{item_id}")
def delete_weekly(item_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    item = _owned(db, WeeklyReflection, item_id, user.id, "archived_at"); item.archived_at = datetime.now(); item.status = "archived"; return {"deleted": True}
