"""AI companion, memory, reflection and memory-report APIs."""
from __future__ import annotations

import json
import threading
import uuid
from contextlib import contextmanager
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import desc, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.auth import get_current_user
from app.db.session import get_db
from app.models.ai_memory import Conversation, ConversationMessage, MemoryEntry, MemoryReport, MemoryReviewTask, ReflectionSession, UserConfirmedPattern
from app.models.daily_price import DailyPrice
from app.models.research_item import ResearchItem
from app.models.stock import Stock
from app.models.tracking_record import TrackingRecord
from app.services.ai_companion import PROMPT_VERSION, ProviderUnavailable, build_stock_context, companion_prompt, context_as_prompt, generate_companion_reply, provider_status, stream_complete
from app.services.memory_review import latest_completed_trade_date, stock_fact_snapshot

router = APIRouter(prefix="/api", tags=["AI决策陪伴"])


_message_idempotency_locks: dict[tuple[int, int, str], tuple[threading.Lock, int]] = {}
_message_idempotency_locks_guard = threading.Lock()


class ConversationCreate(BaseModel):
    title: str = Field(default="新的研究对话", max_length=160)
    symbol: str | None = Field(default=None, max_length=20)
    stock_name: str | None = Field(default=None, max_length=100)
    review_task_id: int | None = None


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=8000)
    idempotency_key: str = Field(min_length=8, max_length=160)

    @field_validator("content")
    @classmethod
    def non_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("消息不能为空")
        return value


class MemoryDraftCreate(BaseModel):
    original_text: str = Field(min_length=1, max_length=12000)
    symbol: str | None = Field(default=None, max_length=20)
    stock_name: str | None = Field(default=None, max_length=100)
    research_item_id: int | None = None
    conversation_id: int | None = None
    occurred_on: date | None = None
    emotional_state: str | None = Field(default=None, max_length=80)
    self_reported_position: str | None = Field(default=None, max_length=120)
    expectation: str | None = Field(default=None, max_length=12000)
    main_concern: str | None = Field(default=None, max_length=12000)
    validation_question: str | None = Field(default=None, max_length=12000)
    next_review_date: date | None = None
    request_ai_draft: bool = False

    @field_validator("original_text")
    @classmethod
    def original_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("用户原文不能为空")
        return value


class MemoryPatch(BaseModel):
    original_text: str | None = Field(default=None, min_length=1, max_length=12000)
    ai_summary: str | None = Field(default=None, max_length=12000)
    ai_observation: str | None = Field(default=None, max_length=12000)
    occurred_on: date | None = None
    emotional_state: str | None = Field(default=None, max_length=80)
    self_reported_position: str | None = Field(default=None, max_length=120)
    expectation: str | None = Field(default=None, max_length=12000)
    main_concern: str | None = Field(default=None, max_length=12000)
    validation_question: str | None = Field(default=None, max_length=12000)
    next_review_date: date | None = None


class ReflectionDraftCreate(BaseModel):
    original_text: str = Field(min_length=1, max_length=20000)
    symbol: str | None = Field(default=None, max_length=20)
    stock_name: str | None = Field(default=None, max_length=100)
    research_item_id: int | None = None
    conversation_id: int | None = None
    decision_context: str | None = Field(default=None, max_length=12000)
    outcome_text: str | None = Field(default=None, max_length=12000)
    planned_review_date: date | None = None
    source_memory_id: int | None = None
    review_task_id: int | None = None
    judgment_change: str | None = Field(default=None, max_length=12000)
    feeling_change: str | None = Field(default=None, max_length=12000)
    user_conclusion: str | None = Field(default=None, max_length=12000)
    future_reminder: str | None = Field(default=None, max_length=12000)
    request_ai_draft: bool = False


class ReflectionPatch(BaseModel):
    original_text: str | None = Field(default=None, min_length=1, max_length=20000)
    decision_context: str | None = Field(default=None, max_length=12000)
    outcome_text: str | None = Field(default=None, max_length=12000)
    ai_summary: str | None = Field(default=None, max_length=12000)
    ai_observation: str | None = Field(default=None, max_length=12000)
    planned_review_date: date | None = None
    judgment_change: str | None = Field(default=None, max_length=12000)
    feeling_change: str | None = Field(default=None, max_length=12000)
    user_conclusion: str | None = Field(default=None, max_length=12000)
    future_reminder: str | None = Field(default=None, max_length=12000)


class PatternDraft(BaseModel):
    original_text: str = Field(min_length=1, max_length=12000)
    ai_summary: str | None = Field(default=None, max_length=12000)
    symbol: str | None = Field(default=None, max_length=20)
    pattern_type: str = Field(default="decision_habit", max_length=30)
    evidence_memory_ids: list[int] = Field(default_factory=list, max_length=50)


class PatternPatch(BaseModel):
    original_text: str | None = Field(default=None, min_length=1, max_length=12000)
    ai_summary: str | None = Field(default=None, max_length=12000)
    pattern_type: str | None = Field(default=None, max_length=30)


class MemoryReportCreate(BaseModel):
    title: str = Field(default="我的阶段性决策记忆报告", min_length=1, max_length=200)
    period_start: date | None = None
    period_end: date | None = None
    idempotency_key: str = Field(min_length=8, max_length=160)


def _iso(value):
    return value.isoformat() if value else None


def _json_object(value: str | None) -> dict:
    try:
        parsed = json.loads(value or "{}")
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _assistant_audit(item: ConversationMessage) -> dict:
    raw_tool_calls = _json_object(item.tool_calls_json)
    if raw_tool_calls:
        tool_calls = raw_tool_calls.get("items", [])
        context_counts = raw_tool_calls.get("context_counts", {})
        provider = raw_tool_calls.get("provider")
        provider_attempted = raw_tool_calls.get("provider_attempted")
    else:
        try:
            tool_calls = json.loads(item.tool_calls_json or "[]")
        except json.JSONDecodeError:
            tool_calls = []
        context_counts = {}
        provider = None
        provider_attempted = None
    if item.status == "fallback_completed":
        response_mode = "deterministic_fallback"
    elif item.status == "completed" and item.model_name and item.prompt_version:
        response_mode = "model"
    else:
        response_mode = None
    return {
        "response_mode": response_mode,
        "fallback_reason": item.error_type if item.status == "fallback_completed" else None,
        "provider": provider,
        "provider_attempted": provider_attempted if isinstance(provider_attempted, bool) else None,
        "model": item.model_name,
        "model_name": item.model_name,
        "prompt_version": item.prompt_version,
        "context_ids": _json_object(item.context_ids_json),
        "tool_calls": tool_calls if isinstance(tool_calls, list) else [],
        "context_counts": context_counts if isinstance(context_counts, dict) else {},
        "data_as_of": _iso(item.data_as_of),
    }


def _conversation_message(item: ConversationMessage) -> dict:
    result = {
        "id": item.id,
        "role": item.role,
        "content": item.content,
        "status": item.status,
        "created_at": _iso(item.created_at),
    }
    if item.role == "assistant":
        result.update(_assistant_audit(item))
    else:
        result.update({
            "response_mode": None,
            "fallback_reason": None,
            "provider": None,
            "provider_attempted": None,
            "model": None,
            "model_name": None,
            "prompt_version": None,
            "context_ids": {},
            "tool_calls": [],
            "data_as_of": None,
        })
    return result


def _message_response(item: ConversationMessage, reused: bool) -> dict:
    serialized = _conversation_message(item)
    return {
        "message_id": item.id,
        "status": item.status,
        "content": item.content,
        "reused": reused,
        **{key: serialized[key] for key in (
            "response_mode", "fallback_reason", "provider", "provider_attempted", "model", "model_name",
            "prompt_version", "context_ids", "tool_calls", "data_as_of",
        )},
        "context_summary": serialized.get("context_counts", {}),
    }


@contextmanager
def _message_idempotency_lock(user_id: int, conversation_id: int, idempotency_key: str):
    key = (user_id, conversation_id, idempotency_key)
    with _message_idempotency_locks_guard:
        lock, users = _message_idempotency_locks.get(key, (threading.Lock(), 0))
        _message_idempotency_locks[key] = (lock, users + 1)
    lock.acquire()
    try:
        yield
    finally:
        lock.release()
        with _message_idempotency_locks_guard:
            current = _message_idempotency_locks.get(key)
            if current and current[0] is lock:
                if current[1] == 1:
                    _message_idempotency_locks.pop(key, None)
                else:
                    _message_idempotency_locks[key] = (lock, current[1] - 1)


def _idempotency_result(db: Session, user_id: int, idempotency_key: str) -> ConversationMessage | None:
    existing = db.query(ConversationMessage).filter(
        ConversationMessage.user_id == user_id,
        ConversationMessage.idempotency_key == idempotency_key,
    ).first()
    if not existing:
        return None
    assistant = db.query(ConversationMessage).filter(
        ConversationMessage.user_id == user_id,
        ConversationMessage.request_id == existing.request_id,
        ConversationMessage.role == "assistant",
    ).first()
    if not assistant:
        raise HTTPException(409, "该消息仍在处理中，请稍后重试")
    return assistant


def _memory(item: MemoryEntry) -> dict:
    return {"id": item.id, "memory_level": item.memory_level, "status": item.status, "symbol": item.symbol,
            "stock_name": item.stock_name, "research_item_id": item.research_item_id, "conversation_id": item.conversation_id,
            "source_type": item.source_type, "original_text": item.original_text, "ai_summary": item.ai_summary,
            "ai_observation": item.ai_observation, "user_confirmed": item.user_confirmed, "occurred_on": _iso(item.occurred_on),
            "emotional_state": item.emotional_state, "self_reported_position": item.self_reported_position,
            "expectation": item.expectation, "main_concern": item.main_concern, "validation_question": item.validation_question,
            "next_review_date": _iso(item.next_review_date), "data_as_of": _iso(item.data_as_of),
            "confirmed_at": _iso(item.confirmed_at), "created_at": _iso(item.created_at), "updated_at": _iso(item.updated_at)}


def _reflection(item: ReflectionSession) -> dict:
    return {"id": item.id, "status": item.status, "symbol": item.symbol, "stock_name": item.stock_name,
            "research_item_id": item.research_item_id, "conversation_id": item.conversation_id, "review_type": item.review_type,
            "original_text": item.original_text, "decision_context": item.decision_context, "outcome_text": item.outcome_text,
            "ai_summary": item.ai_summary, "ai_observation": item.ai_observation, "user_confirmed": item.user_confirmed,
            "source_memory_id": item.source_memory_id, "review_task_id": item.review_task_id,
            "market_snapshot": json.loads(item.market_snapshot_json or "null"), "data_as_of": _iso(item.data_as_of),
            "judgment_change": item.judgment_change, "feeling_change": item.feeling_change,
            "user_conclusion": item.user_conclusion, "future_reminder": item.future_reminder,
            "planned_review_date": _iso(item.planned_review_date), "confirmed_at": _iso(item.confirmed_at), "created_at": _iso(item.created_at)}


def _pattern(item: UserConfirmedPattern) -> dict:
    return {"id": item.id, "status": item.status, "symbol": item.symbol, "pattern_type": item.pattern_type,
            "original_text": item.original_text, "ai_summary": item.ai_summary, "user_confirmed": item.user_confirmed,
            "evidence_memory_ids": json.loads(item.evidence_memory_ids_json or "[]"),
            "evidence_reflection_ids": json.loads(item.evidence_reflection_ids_json or "[]"),
            "use_in_future_context": item.use_in_future_context, "disabled_at": _iso(item.disabled_at),
            "confirmed_at": _iso(item.confirmed_at), "created_at": _iso(item.created_at)}


def _owned(db: Session, model, item_id: int, user_id: int):
    item = db.query(model).filter(model.id == item_id, model.user_id == user_id, model.deleted_at.is_(None)).first()
    if not item:
        raise HTTPException(404, "记录不存在")
    return item


def _validate_refs(db: Session, user_id: int, research_item_id: int | None, conversation_id: int | None) -> None:
    if research_item_id and not db.query(ResearchItem.id).filter(ResearchItem.id == research_item_id, ResearchItem.user_id == user_id).first():
        raise HTTPException(404, "研究对象不存在")
    if conversation_id and not db.query(Conversation.id).filter(Conversation.id == conversation_id, Conversation.user_id == user_id).first():
        raise HTTPException(404, "对话不存在")


@router.get("/ai/provider-status")
def ai_provider_status(db: Session = Depends(get_db), user=Depends(get_current_user)):
    return provider_status(db, user.id)


@router.get("/conversations")
def list_conversations(db: Session = Depends(get_db), user=Depends(get_current_user)):
    rows = db.query(Conversation).filter(Conversation.user_id == user.id, Conversation.status != "deleted").order_by(desc(Conversation.updated_at)).limit(100).all()
    return {"items": [{"id": x.id, "title": x.title, "symbol": x.symbol, "stock_name": x.stock_name, "review_task_id": x.review_task_id, "status": x.status, "last_message_at": _iso(x.last_message_at), "updated_at": _iso(x.updated_at)} for x in rows]}


@router.post("/conversations", status_code=201)
def create_conversation(payload: ConversationCreate, db: Session = Depends(get_db), user=Depends(get_current_user)):
    if payload.review_task_id and not db.query(MemoryReviewTask.id).filter(MemoryReviewTask.id == payload.review_task_id, MemoryReviewTask.user_id == user.id, MemoryReviewTask.archived_at.is_(None)).first():
        raise HTTPException(404, "复盘任务不存在")
    item = Conversation(user_id=user.id, **payload.model_dump())
    db.add(item); db.flush()
    return {"id": item.id, "title": item.title, "symbol": item.symbol, "stock_name": item.stock_name, "review_task_id": item.review_task_id, "status": item.status}


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    item = db.query(Conversation).filter(Conversation.id == conversation_id, Conversation.user_id == user.id, Conversation.status != "deleted").first()
    if not item: raise HTTPException(404, "对话不存在")
    messages = db.query(ConversationMessage).filter(ConversationMessage.conversation_id == item.id, ConversationMessage.user_id == user.id).order_by(ConversationMessage.created_at, ConversationMessage.id).all()
    return {"id": item.id, "title": item.title, "symbol": item.symbol, "stock_name": item.stock_name, "review_task_id": item.review_task_id, "status": item.status,
            "messages": [_conversation_message(x) for x in messages]}


@router.delete("/conversations/{conversation_id}")
def delete_conversation(conversation_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    item = db.query(Conversation).filter(Conversation.id == conversation_id, Conversation.user_id == user.id).first()
    if not item: raise HTTPException(404, "对话不存在")
    item.status = "deleted"
    return {"deleted": True}


@router.post("/conversations/{conversation_id}/messages")
def create_message(conversation_id: int, payload: MessageCreate, db: Session = Depends(get_db), user=Depends(get_current_user)):
    conversation = db.query(Conversation).filter(Conversation.id == conversation_id, Conversation.user_id == user.id, Conversation.status == "active").first()
    if not conversation: raise HTTPException(404, "对话不存在")
    with _message_idempotency_lock(user.id, conversation.id, payload.idempotency_key):
        existing = _idempotency_result(db, user.id, payload.idempotency_key)
        if existing:
            return _message_response(existing, reused=True)
        try:
            user_message = ConversationMessage(conversation_id=conversation.id, user_id=user.id, role="user", content=payload.content,
                                               status="completed", request_id=str(uuid.uuid4()), idempotency_key=payload.idempotency_key)
            db.add(user_message); db.flush()
            context = build_stock_context(db, user.id, conversation.symbol, conversation.id, conversation.review_task_id)
            reply = generate_companion_reply(context, payload.content, db, user.id)
            used_context_ids = reply.context_ids if reply.context_ids is not None else context.get("context_ids", {})
            used_context_counts = reply.context_counts if reply.context_counts is not None else context.get("context_counts", {})
            used_tool_calls = reply.tool_calls if reply.tool_calls is not None else context.get("tool_calls", [])
            used_data_as_of = reply.data_as_of if reply.data_as_of is not None else context.get("data_as_of")
            used_truncated = reply.context_truncated if reply.context_truncated is not None else bool(context.get("truncated"))
            assistant = ConversationMessage(conversation_id=conversation.id, user_id=user.id, role="assistant", content=reply.content,
                                            status="completed" if reply.response_mode == "model" else "fallback_completed",
                                            model_name=reply.model_name, prompt_version=PROMPT_VERSION,
                                            context_ids_json=json.dumps(used_context_ids, ensure_ascii=False),
                                            tool_calls_json=json.dumps({
                                                "items": used_tool_calls,
                                                "context_counts": used_context_counts,
                                                "provider": reply.provider,
                                                "provider_attempted": reply.provider_attempted,
                                            }, ensure_ascii=False),
                                            data_as_of=datetime.fromisoformat(used_data_as_of) if used_data_as_of else None,
                                            input_tokens=reply.usage.get("input_tokens"), output_tokens=reply.usage.get("output_tokens"),
                                            truncated=used_truncated, error_type=reply.fallback_reason, request_id=user_message.request_id)
            db.add(assistant); conversation.last_message_at = datetime.now(); db.commit(); db.refresh(assistant)
        except IntegrityError:
            db.rollback()
            existing = _idempotency_result(db, user.id, payload.idempotency_key)
            if existing:
                return _message_response(existing, reused=True)
            raise HTTPException(409, "消息幂等请求冲突，请稍后重试")
        return _message_response(assistant, reused=False)


@router.post("/conversations/{conversation_id}/messages/stream")
def stream_message(conversation_id: int, payload: MessageCreate, db: Session = Depends(get_db), user=Depends(get_current_user)):
    """Keep streaming model-only; deterministic fallbacks are available through the non-stream endpoint."""
    runtime_status = provider_status(db, user.id)
    if not runtime_status["available"]:
        raise HTTPException(503, runtime_status["message"])
    conversation = db.query(Conversation).filter(Conversation.id == conversation_id, Conversation.user_id == user.id, Conversation.status == "active").first()
    if not conversation: raise HTTPException(404, "对话不存在")
    existing = db.query(ConversationMessage).filter(ConversationMessage.user_id == user.id, ConversationMessage.idempotency_key == payload.idempotency_key).first()
    if existing: raise HTTPException(409, "该消息已提交，请读取现有对话")
    request_id = str(uuid.uuid4())
    user_message = ConversationMessage(conversation_id=conversation.id, user_id=user.id, role="user", content=payload.content,
                                       status="completed", request_id=request_id, idempotency_key=payload.idempotency_key)
    db.add(user_message); db.flush()
    context = build_stock_context(db, user.id, conversation.symbol, conversation.id, conversation.review_task_id)
    prompt, context = companion_prompt(context, payload.content)

    def events():
        chunks: list[str] = []
        try:
            for delta in stream_complete(prompt, db, user.id):
                chunks.append(delta)
                yield f"data: {json.dumps({'type': 'delta', 'content': delta}, ensure_ascii=False)}\n\n"
            assistant = ConversationMessage(conversation_id=conversation.id, user_id=user.id, role="assistant", content="".join(chunks),
                                            status="completed", model_name=runtime_status["model"], prompt_version=PROMPT_VERSION,
                                            context_ids_json=json.dumps(context.get("context_ids", {}), ensure_ascii=False),
                                            tool_calls_json=json.dumps(context.get("tool_calls", []), ensure_ascii=False), data_as_of=datetime.fromisoformat(context["data_as_of"]) if context.get("data_as_of") else None,
                                            truncated=bool(context.get("truncated")), request_id=request_id)
            db.add(assistant); conversation.last_message_at = datetime.now(); db.commit(); db.refresh(assistant)
            yield f"data: {json.dumps({'type': 'done', 'message_id': assistant.id}, ensure_ascii=False)}\n\n"
        except ProviderUnavailable as exc:
            db.rollback()
            yield f"data: {json.dumps({'type': 'error', 'message': str(exc)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/conversations/{conversation_id}/context-audit")
def context_audit(conversation_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    if not db.query(Conversation.id).filter(Conversation.id == conversation_id, Conversation.user_id == user.id).first(): raise HTTPException(404, "对话不存在")
    rows = db.query(ConversationMessage).filter(ConversationMessage.conversation_id == conversation_id, ConversationMessage.user_id == user.id, ConversationMessage.role == "assistant").order_by(desc(ConversationMessage.created_at)).limit(50).all()
    return {"items": [{"message_id": x.id, **_assistant_audit(x), "truncated": x.truncated, "request_id": x.request_id} for x in rows]}


@router.get("/memories")
def list_memories(
    level: Literal["quick", "deep"] | None = None,
    memory_type: Literal["quick", "deep"] | None = None,
    symbol: str | None = None,
    status: str | None = None,
    q: str | None = Query(default=None, max_length=100),
    emotional_state: str | None = Query(default=None, max_length=80),
    source_type: str | None = Query(default=None, max_length=30),
    confirmed: bool | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db), user=Depends(get_current_user),
):
    query = db.query(MemoryEntry).filter(MemoryEntry.user_id == user.id, MemoryEntry.deleted_at.is_(None))
    selected_level = memory_type or level
    if selected_level: query = query.filter(MemoryEntry.memory_level == selected_level)
    if symbol: query = query.filter(MemoryEntry.symbol == symbol)
    if status: query = query.filter(MemoryEntry.status == status)
    if emotional_state: query = query.filter(MemoryEntry.emotional_state == emotional_state)
    if source_type: query = query.filter(MemoryEntry.source_type == source_type)
    if confirmed is not None: query = query.filter(MemoryEntry.user_confirmed.is_(confirmed))
    if date_from: query = query.filter(func.coalesce(MemoryEntry.occurred_on, func.date(MemoryEntry.created_at)) >= date_from)
    if date_to: query = query.filter(func.coalesce(MemoryEntry.occurred_on, func.date(MemoryEntry.created_at)) <= date_to)
    if q:
        term = f"%{q.strip()}%"
        query = query.filter(or_(MemoryEntry.symbol.ilike(term), MemoryEntry.stock_name.ilike(term), MemoryEntry.original_text.ilike(term), MemoryEntry.ai_summary.ilike(term)))
    total = query.count()
    rows = query.order_by(desc(func.coalesce(MemoryEntry.occurred_on, func.date(MemoryEntry.created_at))), desc(MemoryEntry.created_at), desc(MemoryEntry.id)).offset((page - 1) * page_size).limit(page_size).all()
    return {"items": [_memory(x) for x in rows], "total": total, "pagination": {"page": page, "page_size": page_size, "total": total, "total_pages": (total + page_size - 1) // page_size}}


def _create_memory(level: str, payload: MemoryDraftCreate, db: Session, user) -> dict:
    _validate_refs(db, user.id, payload.research_item_id, payload.conversation_id)
    ai_summary = ai_observation = None
    if payload.request_ai_draft:
        context = build_stock_context(db, user.id, payload.symbol, payload.conversation_id)
        try:
            ai_summary, _ = complete(context_as_prompt(context, f"请只生成一份待确认的{ '深度' if level == 'deep' else '快速' }记忆草稿，保留用户原意并列出待验证点。用户原文：{payload.original_text}"))
        except ProviderUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        ai_observation = "AI整理内容尚未由用户确认。"
    item = MemoryEntry(user_id=user.id, memory_level=level, status="draft", source_type="user_input",
                       ai_summary=ai_summary, ai_observation=ai_observation, user_confirmed=False, **payload.model_dump(exclude={"request_ai_draft"}))
    db.add(item); db.flush()
    return _memory(item)


@router.post("/memories/quick-draft", status_code=201)
def quick_memory(payload: MemoryDraftCreate, db: Session = Depends(get_db), user=Depends(get_current_user)):
    return _create_memory("quick", payload, db, user)


@router.post("/memories/deep-draft", status_code=201)
def deep_memory(payload: MemoryDraftCreate, db: Session = Depends(get_db), user=Depends(get_current_user)):
    return _create_memory("deep", payload, db, user)


@router.get("/memories/{memory_id}")
def get_memory(memory_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    return _memory(_owned(db, MemoryEntry, memory_id, user.id))


@router.patch("/memories/{memory_id}")
def patch_memory(memory_id: int, payload: MemoryPatch, db: Session = Depends(get_db), user=Depends(get_current_user)):
    item = _owned(db, MemoryEntry, memory_id, user.id)
    if item.status == "confirmed": raise HTTPException(409, "已确认记忆不可直接改写，请新建一条记忆")
    for key, value in payload.model_dump(exclude_unset=True).items(): setattr(item, key, value)
    db.flush(); return _memory(item)


@router.post("/memories/{memory_id}/confirm")
def confirm_memory(memory_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    item = _owned(db, MemoryEntry, memory_id, user.id)
    item.status = "confirmed"; item.user_confirmed = True; item.confirmed_at = datetime.now(); db.flush()
    return _memory(item)


@router.delete("/memories/{memory_id}")
def delete_memory(memory_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    item = _owned(db, MemoryEntry, memory_id, user.id); item.deleted_at = datetime.now(); item.status = "deleted"
    return {"deleted": True}


@router.get("/reflections")
def list_reflections(db: Session = Depends(get_db), user=Depends(get_current_user)):
    rows = db.query(ReflectionSession).filter(ReflectionSession.user_id == user.id, ReflectionSession.deleted_at.is_(None)).order_by(desc(ReflectionSession.created_at)).limit(200).all()
    return {"items": [_reflection(x) for x in rows]}


@router.post("/reflections/draft", status_code=201)
def create_reflection(payload: ReflectionDraftCreate, db: Session = Depends(get_db), user=Depends(get_current_user)):
    _validate_refs(db, user.id, payload.research_item_id, payload.conversation_id)
    if payload.source_memory_id and not db.query(MemoryEntry.id).filter(MemoryEntry.id == payload.source_memory_id, MemoryEntry.user_id == user.id, MemoryEntry.deleted_at.is_(None)).first(): raise HTTPException(404, "来源记忆不存在")
    if payload.review_task_id and not db.query(MemoryReviewTask.id).filter(MemoryReviewTask.id == payload.review_task_id, MemoryReviewTask.user_id == user.id, MemoryReviewTask.archived_at.is_(None)).first(): raise HTTPException(404, "复盘任务不存在")
    values = payload.model_dump(exclude={"request_ai_draft"}); values["ai_summary"] = values["ai_observation"] = None
    snapshot = stock_fact_snapshot(db, payload.symbol)
    values["market_snapshot_json"] = json.dumps(snapshot, ensure_ascii=False)
    values["data_as_of"] = date.fromisoformat(snapshot["data_as_of"]) if snapshot.get("data_as_of") else None
    if payload.request_ai_draft:
        try:
            values["ai_summary"], _ = complete(context_as_prompt(build_stock_context(db, user.id, payload.symbol, payload.conversation_id), f"请基于用户原文生成待确认的复盘草稿，只整理事实、判断和待验证事项：{payload.original_text}"))
            values["ai_observation"] = "AI整理内容尚未由用户确认。"
        except ProviderUnavailable as exc: raise HTTPException(503, str(exc)) from exc
    item = ReflectionSession(user_id=user.id, status="draft", user_confirmed=False, **values); db.add(item); db.flush()
    return _reflection(item)


@router.get("/reflections/{item_id}")
def get_reflection(item_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)): return _reflection(_owned(db, ReflectionSession, item_id, user.id))


@router.patch("/reflections/{item_id}")
def patch_reflection(item_id: int, payload: ReflectionPatch, db: Session = Depends(get_db), user=Depends(get_current_user)):
    item = _owned(db, ReflectionSession, item_id, user.id)
    if item.status == "confirmed": raise HTTPException(409, "已确认复盘不可直接改写")
    for key, value in payload.model_dump(exclude_unset=True).items(): setattr(item, key, value)
    db.flush(); return _reflection(item)


@router.post("/reflections/{item_id}/confirm")
def confirm_reflection(item_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    item = _owned(db, ReflectionSession, item_id, user.id)
    if not item.user_conclusion or not item.user_conclusion.strip(): raise HTTPException(409, "请先填写并确认你的复盘结论")
    item.status = "confirmed"; item.user_confirmed = True; item.confirmed_at = datetime.now(); db.flush(); return _reflection(item)


@router.delete("/reflections/{item_id}")
def delete_reflection(item_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    item = _owned(db, ReflectionSession, item_id, user.id); item.status = "deleted"; item.deleted_at = datetime.now(); return {"deleted": True}


@router.get("/confirmed-patterns")
def list_patterns(db: Session = Depends(get_db), user=Depends(get_current_user)):
    rows = db.query(UserConfirmedPattern).filter(UserConfirmedPattern.user_id == user.id, UserConfirmedPattern.deleted_at.is_(None)).order_by(desc(UserConfirmedPattern.created_at)).limit(200).all()
    return {"items": [_pattern(x) for x in rows]}


@router.post("/confirmed-patterns/confirm-draft", status_code=201)
def create_pattern(payload: PatternDraft, db: Session = Depends(get_db), user=Depends(get_current_user)):
    valid_ids = [x[0] for x in db.query(MemoryEntry.id).filter(MemoryEntry.user_id == user.id, MemoryEntry.id.in_(payload.evidence_memory_ids), MemoryEntry.status == "confirmed").all()] if payload.evidence_memory_ids else []
    if len(valid_ids) != len(set(payload.evidence_memory_ids)): raise HTTPException(400, "证据记忆不存在、未确认或不属于当前用户")
    item = UserConfirmedPattern(user_id=user.id, status="confirmed", user_confirmed=True, confirmed_at=datetime.now(),
                                evidence_memory_ids_json=json.dumps(valid_ids), **payload.model_dump(exclude={"evidence_memory_ids"}))
    db.add(item); db.flush(); return _pattern(item)


@router.patch("/confirmed-patterns/{item_id}")
def patch_pattern(item_id: int, payload: PatternPatch, db: Session = Depends(get_db), user=Depends(get_current_user)):
    item = _owned(db, UserConfirmedPattern, item_id, user.id)
    for key, value in payload.model_dump(exclude_unset=True).items(): setattr(item, key, value)
    db.flush(); return _pattern(item)


@router.delete("/confirmed-patterns/{item_id}")
def delete_pattern(item_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    item = _owned(db, UserConfirmedPattern, item_id, user.id); item.status = "deleted"; item.deleted_at = datetime.now(); return {"deleted": True}


@router.get("/companion/today")
def companion_today(db: Session = Depends(get_db), user=Depends(get_current_user)):
    watched = db.query(func.count(ResearchItem.id)).filter(ResearchItem.user_id == user.id, ResearchItem.is_active.is_(True)).scalar() or 0
    tracking = db.query(func.count(TrackingRecord.id)).filter(TrackingRecord.user_id == user.id, TrackingRecord.is_archived.is_(False)).scalar() or 0
    drafts = db.query(func.count(MemoryEntry.id)).filter(MemoryEntry.user_id == user.id, MemoryEntry.status == "draft", MemoryEntry.deleted_at.is_(None)).scalar() or 0
    due = db.query(func.count(ReflectionSession.id)).filter(ReflectionSession.user_id == user.id, ReflectionSession.status == "draft", ReflectionSession.deleted_at.is_(None), ReflectionSession.planned_review_date <= date.today()).scalar() or 0
    latest_trade_date = latest_completed_trade_date(db)
    return {"market": "A股", "as_of": latest_trade_date.isoformat() if latest_trade_date else None, "watch_count": watched, "companion_stock_count": tracking,
            "memory_draft_count": drafts, "reflection_due_count": due, "disclaimer": "仅供研究整理与复盘，不构成投资建议，不自动交易。"}


@router.get("/companion/stocks")
def companion_stocks(db: Session = Depends(get_db), user=Depends(get_current_user)):
    rows = db.query(TrackingRecord).filter(TrackingRecord.user_id == user.id, TrackingRecord.is_archived.is_(False)).order_by(desc(TrackingRecord.updated_at)).limit(100).all()
    return {"items": [{"tracking_id": x.id, "research_item_id": x.research_item_id, "symbol": x.symbol, "stock_name": x.stock_name,
                       "status": x.companionship_status or "observing", "legacy_label": x.legacy_tracking_label,
                       "updated_at": _iso(x.updated_at)} for x in rows]}


@router.get("/companion/stocks/{symbol}")
def companion_stock(symbol: str, db: Session = Depends(get_db), user=Depends(get_current_user)):
    if not db.query(TrackingRecord.id).filter(TrackingRecord.user_id == user.id, TrackingRecord.symbol == symbol, TrackingRecord.is_archived.is_(False)).first(): raise HTTPException(404, "该股票不在当前用户的陪伴列表")
    return build_stock_context(db, user.id, symbol)


@router.get("/memory-reports")
def list_memory_reports(db: Session = Depends(get_db), user=Depends(get_current_user)):
    rows = db.query(MemoryReport).filter(MemoryReport.user_id == user.id, MemoryReport.deleted_at.is_(None)).order_by(desc(MemoryReport.created_at)).limit(100).all()
    return {"items": [{"id": x.id, "title": x.title, "status": x.status, "period_start": _iso(x.period_start), "period_end": _iso(x.period_end), "created_at": _iso(x.created_at)} for x in rows]}


@router.post("/memory-reports/generate", status_code=201)
def generate_memory_report(payload: MemoryReportCreate, db: Session = Depends(get_db), user=Depends(get_current_user)):
    if payload.period_start and payload.period_end and payload.period_start > payload.period_end:
        raise HTTPException(422, "报告开始日期不能晚于结束日期")
    existing = db.query(MemoryReport).filter(MemoryReport.user_id == user.id, MemoryReport.idempotency_key == payload.idempotency_key).first()
    if existing: return {"id": existing.id, "reused": True}
    mq = db.query(MemoryEntry).filter(MemoryEntry.user_id == user.id, MemoryEntry.status == "confirmed", MemoryEntry.deleted_at.is_(None))
    rq = db.query(ReflectionSession).filter(ReflectionSession.user_id == user.id, ReflectionSession.status == "confirmed", ReflectionSession.deleted_at.is_(None))
    if payload.period_start: mq = mq.filter(MemoryEntry.occurred_on >= payload.period_start); rq = rq.filter(ReflectionSession.created_at >= datetime.combine(payload.period_start, datetime.min.time()))
    if payload.period_end: mq = mq.filter(MemoryEntry.occurred_on <= payload.period_end); rq = rq.filter(ReflectionSession.created_at < datetime.combine(payload.period_end, datetime.max.time()))
    memories, reflections = mq.order_by(MemoryEntry.created_at).all(), rq.order_by(ReflectionSession.created_at).all()
    patterns = (
        db.query(UserConfirmedPattern)
        .filter(
            UserConfirmedPattern.user_id == user.id,
            UserConfirmedPattern.user_confirmed.is_(True),
            UserConfirmedPattern.deleted_at.is_(None),
        )
        .order_by(UserConfirmedPattern.created_at, UserConfirmedPattern.id)
        .all()
    )
    data_as_of = latest_completed_trade_date(db)
    symbols = sorted({x.symbol for x in [*memories, *reflections] if x.symbol})
    validation_questions = [x.validation_question for x in memories if x.validation_question]
    changed_judgments = [x.judgment_change for x in reflections if x.judgment_change]
    active_patterns = [x for x in patterns if x.status == "confirmed" and x.use_in_future_context]
    content = {
        "schema_version": 2,
        "method": "confirmed_user_memory_compilation_v2",
        "generated_at": datetime.now().isoformat(),
        "data_as_of": _iso(data_as_of),
        "period": {"start": _iso(payload.period_start), "end": _iso(payload.period_end)},
        "notice": "本报告只汇总用户已确认的原话、复盘和长期模式；不补写收益、新闻、财务事实或交易建议。",
        "source_counts": {
            "memories": len(memories),
            "reflections": len(reflections),
            "patterns": len(patterns),
            "active_patterns": len(active_patterns),
            "symbols": len(symbols),
        },
        "executive_summary": {
            "scope": f"本期纳入 {len(memories)} 条已确认记忆、{len(reflections)} 条已确认复盘，覆盖 {len(symbols)} 只股票。",
            "judgment_changes": len(changed_judgments),
            "unresolved_questions": len(validation_questions),
            "observation": (
                "当前记录不足以归纳重复决策模式。"
                if len(memories) + len(reflections) < 3
                else "以下内容用于回看判断如何变化，不代表这些判断已经被市场验证。"
            ),
        },
        "memories": [
            {
                "id": x.id, "memory_level": x.memory_level, "symbol": x.symbol, "stock_name": x.stock_name,
                "occurred_on": _iso(x.occurred_on), "data_as_of": _iso(x.data_as_of),
                "original_text": x.original_text, "ai_summary": x.ai_summary,
                "expectation": x.expectation, "main_concern": x.main_concern,
                "validation_question": x.validation_question, "emotional_state": x.emotional_state,
            }
            for x in memories
        ],
        "reflections": [
            {
                "id": x.id, "symbol": x.symbol, "stock_name": x.stock_name,
                "created_at": _iso(x.created_at), "data_as_of": _iso(x.data_as_of),
                "original_text": x.original_text, "outcome_text": x.outcome_text,
                "judgment_change": x.judgment_change, "feeling_change": x.feeling_change,
                "user_conclusion": x.user_conclusion, "future_reminder": x.future_reminder,
            }
            for x in reflections
        ],
        "patterns": [
            {
                "id": x.id, "symbol": x.symbol, "pattern_type": x.pattern_type,
                "original_text": x.original_text, "ai_summary": x.ai_summary,
                "active": bool(x.status == "confirmed" and x.use_in_future_context),
                "status": x.status,
            }
            for x in patterns
        ],
        # Kept for V1 clients. New clients should read `patterns` and its active flag.
        "confirmed_patterns": [{"id": x.id, "original_text": x.original_text} for x in active_patterns],
    }
    item = MemoryReport(user_id=user.id, report_type="memory_review", title=payload.title, status="completed",
                        period_start=payload.period_start, period_end=payload.period_end, content_json=json.dumps(content, ensure_ascii=False),
                        source_memory_ids_json=json.dumps([x.id for x in memories]), source_reflection_ids_json=json.dumps([x.id for x in reflections]),
                        source_pattern_ids_json=json.dumps([x.id for x in patterns]), prompt_version="deterministic_compilation_v2", idempotency_key=payload.idempotency_key)
    db.add(item); db.flush(); return {"id": item.id, "reused": False}


@router.get("/memory-reports/{item_id}")
def get_memory_report(item_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    item = _owned(db, MemoryReport, item_id, user.id)
    return {"id": item.id, "title": item.title, "status": item.status, "period_start": _iso(item.period_start), "period_end": _iso(item.period_end), "content": json.loads(item.content_json)}


@router.delete("/memory-reports/{item_id}")
def delete_memory_report(item_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    item = _owned(db, MemoryReport, item_id, user.id); item.deleted_at = datetime.now(); item.status = "deleted"; return {"deleted": True}
