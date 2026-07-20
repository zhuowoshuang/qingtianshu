### Task 3: API Persistence, Compatibility, And Idempotency

**Files:**
- Modify: `backend/app/api/ai_memory.py:130-310`
- Test: `backend/tests/test_ai_memory_companion.py`

**Interfaces:**
- `POST /api/conversations/{id}/messages` keeps existing fields and adds `response_mode`, `fallback_reason`, `data_as_of`, and `context_summary`.
- `GET /api/conversations/{id}` adds those fields to assistant messages.
- `GET /api/conversations/{id}/context-audit` adds `response_mode`, `fallback_reason`, and `context_counts`.

- [ ] **Step 1: Write failing API contract tests**

Replace the old expectation that an unconfigured provider returns HTTP 503. The new contract is:

```python
response = client.post(
    f"/api/conversations/{conversation['id']}/messages",
    json={"content": "甯垜鏁寸悊", "idempotency_key": "provider-test-001"},
)
assert response.status_code == 200
assert response.json()["status"] == "fallback_completed"
assert response.json()["response_mode"] == "deterministic_fallback"
assert response.json()["fallback_reason"] == "not_configured"
```

Send the same idempotency key again and assert the same `message_id`, `reused=True`, and no provider call. Reload the conversation and assert fallback metadata remains available.

- [ ] **Step 2: Run tests and verify red state**

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -k "provider_unavailable or fallback_metadata or idempot" -q
```

Expected: the existing route returns 503 and serializers omit metadata.

- [ ] **Step 3: Add one message serializer**

Create `_conversation_message(item)` and derive persistence metadata without a migration:

```python
def _response_mode(item: ConversationMessage) -> str | None:
    if item.role != "assistant":
        return None
    return "deterministic_fallback" if item.status == "fallback_completed" else "model"

def _conversation_message(item: ConversationMessage) -> dict:
    return {
        "id": item.id,
        "role": item.role,
        "content": item.content,
        "status": item.status,
        "response_mode": _response_mode(item),
        "fallback_reason": item.error_type if item.status == "fallback_completed" else None,
        "data_as_of": _iso(item.data_as_of),
        "created_at": _iso(item.created_at),
    }
```

- [ ] **Step 4: Route all non-stream sends through orchestration**

Persist model replies as `status="completed"`; persist deterministic replies as `status="fallback_completed"`, `model_name=None`, and `error_type=reply.fallback_reason`. Always persist context IDs, tool calls, data date, and prompt version. Return additive metadata for fresh and reused results.

Keep the stream endpoint model-only in this task; when provider status is unavailable, it may continue returning 503 because the production frontend currently uses the non-stream endpoint. Document this boundary in the endpoint docstring.

- [ ] **Step 5: Run API tests**

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py tests/test_resource_mutation_mapping.py -q
```

Expected: all tests pass.

- [ ] **Step 6: Commit API compatibility changes**

```powershell
git add backend/app/api/ai_memory.py backend/tests/test_ai_memory_companion.py
git commit -m "feat: persist AI companion response modes"
```

---


## Report

# Task 3 Report: API Persistence, Compatibility, And Idempotency

## Status

Implemented and verified within the assigned scope. No migration, frontend change,
or stream-path behavior change was made. No files were staged or committed.

## Implementation

- `backend/app/api/ai_memory.py`
  - Routes the non-stream message endpoint through `generate_companion_reply`.
  - Persists model replies as `completed` and deterministic replies as
    `fallback_completed`, with the fallback reason in `error_type` and no model name.
  - Persists prompt version, context IDs, tool calls, data cutoff, token usage, and
    a compatibility JSON audit envelope for provider and context counts.
  - Adds compatible response and conversation-message fields: `response_mode`,
    `fallback_reason`, `provider`, `model`, `model_name`, `prompt_version`,
    `context_ids`, `tool_calls`, and `data_as_of`. The send response also exposes
    `context_summary`.
  - Replays an existing idempotency key using the assistant record matched by
    `request_id`, without another provider call or additional messages.
  - Keeps `/messages/stream` model-only and documents that deterministic fallback is
    available from the non-stream endpoint.
- `backend/tests/test_ai_memory_companion.py`
  - Replaces the former HTTP 503 expectation with API coverage for provider-not-
    configured, timeout, empty content, and unsafe output fallbacks.
  - Verifies persisted fallback metadata through both conversation and context-audit
    reads, idempotent replay without another provider call, and successful model
    metadata persistence.
  - Updates gateway-retry mocks to satisfy the existing validated five-section
    companion reply contract.

## TDD Evidence

Initial red command:

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -k "non_stream_message_persists or platform_provider_is_resolved" -q
```

Result: `5 failed`. The expected failures showed the old non-stream endpoint returned
HTTP 503 for unavailable providers, marked invalid provider output as `completed`, and
omitted the additive response metadata.

## Verification

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -k "non_stream_message_persists or platform_provider_is_resolved" -q
python -m pytest tests/test_ai_memory_companion.py tests/test_resource_mutation_mapping.py -q
python -m compileall app
```

- Focused API contract tests: `5 passed, 49 deselected`.
- Task target plus related resource tests: `57 passed`.
- `compileall app`: passed.
- The test commands emitted one existing Starlette `TestClient` / `httpx` deprecation
  warning and no Task 3 failure.
- A full `python -m pytest -q` run exceeded the initial 120-second execution limit;
  per the user instruction it was then stopped and is not reported as passing.

## Compatibility And Risk

- No database schema change is required. Existing assistant records with the legacy
  tool-call array remain readable; new non-stream records use an internal JSON envelope
  while the public `tool_calls` contract remains an array.
- All conversation lookup, idempotency lookup, assistant replay lookup, and audit
  lookup remain scoped by `user_id`.
- Deterministic fallback adds no model cost after the service determines a model result
  is unavailable, empty, or unsafe. The non-stream path still performs one bounded
  orchestration attempt and stores its result for idempotent reuse.
- Remaining validation scope: full backend `pytest` was intentionally not completed at
  the user's direction. The focused tests above cover the changed endpoint and related
  resource mapping.

## Manual Verification

1. Create a conversation with no configured AI provider.
2. POST one message with an idempotency key and verify HTTP 200,
   `fallback_completed`, `deterministic_fallback`, and `not_configured`.
3. Repeat the same request and verify the same assistant `message_id` with
   `reused=true`.
4. GET the conversation and `/context-audit`; verify the fallback metadata, data date,
   context IDs, tool calls, and context counts are retained.
5. Configure a valid provider and repeat with a compliant five-section response; verify
   `completed`, `response_mode=model`, provider, model, and prompt version.

## API

diff --git a/backend/app/api/ai_memory.py b/backend/app/api/ai_memory.py
new file mode 100644
index 0000000..126fb0d
--- /dev/null
+++ b/backend/app/api/ai_memory.py
@@ -0,0 +1,666 @@
+"""AI companion, memory, reflection and memory-report APIs."""
+from __future__ import annotations
+
+import json
+import uuid
+from datetime import date, datetime
+from typing import Literal
+
+from fastapi import APIRouter, Depends, HTTPException, Query
+from fastapi.responses import StreamingResponse
+from pydantic import BaseModel, Field, field_validator
+from sqlalchemy import desc, func, or_
+from sqlalchemy.orm import Session
+
+from app.api.auth import get_current_user
+from app.db.session import get_db
+from app.models.ai_memory import Conversation, ConversationMessage, MemoryEntry, MemoryReport, MemoryReviewTask, ReflectionSession, UserConfirmedPattern
+from app.models.daily_price import DailyPrice
+from app.models.research_item import ResearchItem
+from app.models.stock import Stock
+from app.models.tracking_record import TrackingRecord
+from app.services.ai_companion import PROMPT_VERSION, ProviderUnavailable, build_stock_context, context_as_prompt, generate_companion_reply, provider_status, stream_complete
+from app.services.memory_review import latest_completed_trade_date, stock_fact_snapshot
+
+router = APIRouter(prefix="/api", tags=["AI决策陪伴"])
+
+
+class ConversationCreate(BaseModel):
+    title: str = Field(default="新的研究对话", max_length=160)
+    symbol: str | None = Field(default=None, max_length=20)
+    stock_name: str | None = Field(default=None, max_length=100)
+    review_task_id: int | None = None
+
+
+class MessageCreate(BaseModel):
+    content: str = Field(min_length=1, max_length=8000)
+    idempotency_key: str = Field(min_length=8, max_length=160)
+
+    @field_validator("content")
+    @classmethod
+    def non_blank(cls, value: str) -> str:
+        value = value.strip()
+        if not value:
+            raise ValueError("消息不能为空")
+        return value
+
+
+class MemoryDraftCreate(BaseModel):
+    original_text: str = Field(min_length=1, max_length=12000)
+    symbol: str | None = Field(default=None, max_length=20)
+    stock_name: str | None = Field(default=None, max_length=100)
+    research_item_id: int | None = None
+    conversation_id: int | None = None
+    occurred_on: date | None = None
+    emotional_state: str | None = Field(default=None, max_length=80)
+    self_reported_position: str | None = Field(default=None, max_length=120)
+    expectation: str | None = Field(default=None, max_length=12000)
+    main_concern: str | None = Field(default=None, max_length=12000)
+    validation_question: str | None = Field(default=None, max_length=12000)
+    next_review_date: date | None = None
+    request_ai_draft: bool = False
+
+    @field_validator("original_text")
+    @classmethod
+    def original_not_blank(cls, value: str) -> str:
+        value = value.strip()
+        if not value:
+            raise ValueError("用户原文不能为空")
+        return value
+
+
+class MemoryPatch(BaseModel):
+    original_text: str | None = Field(default=None, min_length=1, max_length=12000)
+    ai_summary: str | None = Field(default=None, max_length=12000)
+    ai_observation: str | None = Field(default=None, max_length=12000)
+    occurred_on: date | None = None
+    emotional_state: str | None = Field(default=None, max_length=80)
+    self_reported_position: str | None = Field(default=None, max_length=120)
+    expectation: str | None = Field(default=None, max_length=12000)
+    main_concern: str | None = Field(default=None, max_length=12000)
+    validation_question: str | None = Field(default=None, max_length=12000)
+    next_review_date: date | None = None
+
+
+class ReflectionDraftCreate(BaseModel):
+    original_text: str = Field(min_length=1, max_length=20000)
+    symbol: str | None = Field(default=None, max_length=20)
+    stock_name: str | None = Field(default=None, max_length=100)
+    research_item_id: int | None = None
+    conversation_id: int | None = None
+    decision_context: str | None = Field(default=None, max_length=12000)
+    outcome_text: str | None = Field(default=None, max_length=12000)
+    planned_review_date: date | None = None
+    source_memory_id: int | None = None
+    review_task_id: int | None = None
+    judgment_change: str | None = Field(default=None, max_length=12000)
+    feeling_change: str | None = Field(default=None, max_length=12000)
+    user_conclusion: str | None = Field(default=None, max_length=12000)
+    future_reminder: str | None = Field(default=None, max_length=12000)
+    request_ai_draft: bool = False
+
+
+class ReflectionPatch(BaseModel):
+    original_text: str | None = Field(default=None, min_length=1, max_length=20000)
+    decision_context: str | None = Field(default=None, max_length=12000)
+    outcome_text: str | None = Field(default=None, max_length=12000)
+    ai_summary: str | None = Field(default=None, max_length=12000)
+    ai_observation: str | None = Field(default=None, max_length=12000)
+    planned_review_date: date | None = None
+    judgment_change: str | None = Field(default=None, max_length=12000)
+    feeling_change: str | None = Field(default=None, max_length=12000)
+    user_conclusion: str | None = Field(default=None, max_length=12000)
+    future_reminder: str | None = Field(default=None, max_length=12000)
+
+
+class PatternDraft(BaseModel):
+    original_text: str = Field(min_length=1, max_length=12000)
+    ai_summary: str | None = Field(default=None, max_length=12000)
+    symbol: str | None = Field(default=None, max_length=20)
+    pattern_type: str = Field(default="decision_habit", max_length=30)
+    evidence_memory_ids: list[int] = Field(default_factory=list, max_length=50)
+
+
+class PatternPatch(BaseModel):
+    original_text: str | None = Field(default=None, min_length=1, max_length=12000)
+    ai_summary: str | None = Field(default=None, max_length=12000)
+    pattern_type: str | None = Field(default=None, max_length=30)
+
+
+class MemoryReportCreate(BaseModel):
+    title: str = Field(default="我的阶段性决策记忆报告", min_length=1, max_length=200)
+    period_start: date | None = None
+    period_end: date | None = None
+    idempotency_key: str = Field(min_length=8, max_length=160)
+
+
+def _iso(value):
+    return value.isoformat() if value else None
+
+
+def _json_object(value: str | None) -> dict:
+    try:
+        parsed = json.loads(value or "{}")
+    except json.JSONDecodeError:
+        return {}
+    return parsed if isinstance(parsed, dict) else {}
+
+
+def _assistant_audit(item: ConversationMessage) -> dict:
+    raw_tool_calls = _json_object(item.tool_calls_json)
+    if raw_tool_calls:
+        tool_calls = raw_tool_calls.get("items", [])
+        context_counts = raw_tool_calls.get("context_counts", {})
+        provider = raw_tool_calls.get("provider")
+    else:
+        try:
+            tool_calls = json.loads(item.tool_calls_json or "[]")
+        except json.JSONDecodeError:
+            tool_calls = []
+        context_counts = {}
+        provider = None
+    return {
+        "response_mode": "deterministic_fallback" if item.status == "fallback_completed" else "model",
+        "fallback_reason": item.error_type if item.status == "fallback_completed" else None,
+        "provider": provider,
+        "model": item.model_name,
+        "model_name": item.model_name,
+        "prompt_version": item.prompt_version,
+        "context_ids": _json_object(item.context_ids_json),
+        "tool_calls": tool_calls if isinstance(tool_calls, list) else [],
+        "context_counts": context_counts if isinstance(context_counts, dict) else {},
+        "data_as_of": _iso(item.data_as_of),
+    }
+
+
+def _conversation_message(item: ConversationMessage) -> dict:
+    result = {
+        "id": item.id,
+        "role": item.role,
+        "content": item.content,
+        "status": item.status,
+        "created_at": _iso(item.created_at),
+    }
+    if item.role == "assistant":
+        result.update(_assistant_audit(item))
+    else:
+        result.update({
+            "response_mode": None,
+            "fallback_reason": None,
+            "provider": None,
+            "model": None,
+            "model_name": None,
+            "prompt_version": None,
+            "context_ids": {},
+            "tool_calls": [],
+            "data_as_of": None,
+        })
+    return result
+
+
+def _message_response(item: ConversationMessage, reused: bool) -> dict:
+    serialized = _conversation_message(item)
+    return {
+        "message_id": item.id,
+        "status": item.status,
+        "content": item.content,
+        "reused": reused,
+        **{key: serialized[key] for key in (
+            "response_mode", "fallback_reason", "provider", "model", "model_name",
+            "prompt_version", "context_ids", "tool_calls", "data_as_of",
+        )},
+        "context_summary": serialized.get("context_counts", {}),
+    }
+
+
+def _memory(item: MemoryEntry) -> dict:
+    return {"id": item.id, "memory_level": item.memory_level, "status": item.status, "symbol": item.symbol,
+            "stock_name": item.stock_name, "research_item_id": item.research_item_id, "conversation_id": item.conversation_id,
+            "source_type": item.source_type, "original_text": item.original_text, "ai_summary": item.ai_summary,
+            "ai_observation": item.ai_observation, "user_confirmed": item.user_confirmed, "occurred_on": _iso(item.occurred_on),
+            "emotional_state": item.emotional_state, "self_reported_position": item.self_reported_position,
+            "expectation": item.expectation, "main_concern": item.main_concern, "validation_question": item.validation_question,
+            "next_review_date": _iso(item.next_review_date), "data_as_of": _iso(item.data_as_of),
+            "confirmed_at": _iso(item.confirmed_at), "created_at": _iso(item.created_at), "updated_at": _iso(item.updated_at)}
+
+
+def _reflection(item: ReflectionSession) -> dict:
+    return {"id": item.id, "status": item.status, "symbol": item.symbol, "stock_name": item.stock_name,
+            "research_item_id": item.research_item_id, "conversation_id": item.conversation_id, "review_type": item.review_type,
+            "original_text": item.original_text, "decision_context": item.decision_context, "outcome_text": item.outcome_text,
+            "ai_summary": item.ai_summary, "ai_observation": item.ai_observation, "user_confirmed": item.user_confirmed,
+            "source_memory_id": item.source_memory_id, "review_task_id": item.review_task_id,
+            "market_snapshot": json.loads(item.market_snapshot_json or "null"), "data_as_of": _iso(item.data_as_of),
+            "judgment_change": item.judgment_change, "feeling_change": item.feeling_change,
+            "user_conclusion": item.user_conclusion, "future_reminder": item.future_reminder,
+            "planned_review_date": _iso(item.planned_review_date), "confirmed_at": _iso(item.confirmed_at), "created_at": _iso(item.created_at)}
+
+
+def _pattern(item: UserConfirmedPattern) -> dict:
+    return {"id": item.id, "status": item.status, "symbol": item.symbol, "pattern_type": item.pattern_type,
+            "original_text": item.original_text, "ai_summary": item.ai_summary, "user_confirmed": item.user_confirmed,
+            "evidence_memory_ids": json.loads(item.evidence_memory_ids_json or "[]"),
+            "evidence_reflection_ids": json.loads(item.evidence_reflection_ids_json or "[]"),
+            "use_in_future_context": item.use_in_future_context, "disabled_at": _iso(item.disabled_at),
+            "confirmed_at": _iso(item.confirmed_at), "created_at": _iso(item.created_at)}
+
+
+def _owned(db: Session, model, item_id: int, user_id: int):
+    item = db.query(model).filter(model.id == item_id, model.user_id == user_id, model.deleted_at.is_(None)).first()
+    if not item:
+        raise HTTPException(404, "记录不存在")
+    return item
+
+
+def _validate_refs(db: Session, user_id: int, research_item_id: int | None, conversation_id: int | None) -> None:
+    if research_item_id and not db.query(ResearchItem.id).filter(ResearchItem.id == research_item_id, ResearchItem.user_id == user_id).first():
+        raise HTTPException(404, "研究对象不存在")
+    if conversation_id and not db.query(Conversation.id).filter(Conversation.id == conversation_id, Conversation.user_id == user_id).first():
+        raise HTTPException(404, "对话不存在")
+
+
+@router.get("/ai/provider-status")
+def ai_provider_status(db: Session = Depends(get_db), user=Depends(get_current_user)):
+    return provider_status(db, user.id)
+
+
+@router.get("/conversations")
+def list_conversations(db: Session = Depends(get_db), user=Depends(get_current_user)):
+    rows = db.query(Conversation).filter(Conversation.user_id == user.id, Conversation.status != "deleted").order_by(desc(Conversation.updated_at)).limit(100).all()
+    return {"items": [{"id": x.id, "title": x.title, "symbol": x.symbol, "stock_name": x.stock_name, "review_task_id": x.review_task_id, "status": x.status, "last_message_at": _iso(x.last_message_at), "updated_at": _iso(x.updated_at)} for x in rows]}
+
+
+@router.post("/conversations", status_code=201)
+def create_conversation(payload: ConversationCreate, db: Session = Depends(get_db), user=Depends(get_current_user)):
+    if payload.review_task_id and not db.query(MemoryReviewTask.id).filter(MemoryReviewTask.id == payload.review_task_id, MemoryReviewTask.user_id == user.id, MemoryReviewTask.archived_at.is_(None)).first():
+        raise HTTPException(404, "复盘任务不存在")
+    item = Conversation(user_id=user.id, **payload.model_dump())
+    db.add(item); db.flush()
+    return {"id": item.id, "title": item.title, "symbol": item.symbol, "stock_name": item.stock_name, "review_task_id": item.review_task_id, "status": item.status}
+
+
+@router.get("/conversations/{conversation_id}")
+def get_conversation(conversation_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
+    item = db.query(Conversation).filter(Conversation.id == conversation_id, Conversation.user_id == user.id, Conversation.status != "deleted").first()
+    if not item: raise HTTPException(404, "对话不存在")
+    messages = db.query(ConversationMessage).filter(ConversationMessage.conversation_id == item.id, ConversationMessage.user_id == user.id).order_by(ConversationMessage.created_at, ConversationMessage.id).all()
+    return {"id": item.id, "title": item.title, "symbol": item.symbol, "stock_name": item.stock_name, "review_task_id": item.review_task_id, "status": item.status,
+            "messages": [_conversation_message(x) for x in messages]}
+
+
+@router.delete("/conversations/{conversation_id}")
+def delete_conversation(conversation_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
+    item = db.query(Conversation).filter(Conversation.id == conversation_id, Conversation.user_id == user.id).first()
+    if not item: raise HTTPException(404, "对话不存在")
+    item.status = "deleted"
+    return {"deleted": True}
+
+
+@router.post("/conversations/{conversation_id}/messages")
+def create_message(conversation_id: int, payload: MessageCreate, db: Session = Depends(get_db), user=Depends(get_current_user)):
+    conversation = db.query(Conversation).filter(Conversation.id == conversation_id, Conversation.user_id == user.id, Conversation.status == "active").first()
+    if not conversation: raise HTTPException(404, "对话不存在")
+    existing = db.query(ConversationMessage).filter(ConversationMessage.user_id == user.id, ConversationMessage.idempotency_key == payload.idempotency_key).first()
+    if existing:
+        assistant = db.query(ConversationMessage).filter(
+            ConversationMessage.user_id == user.id,
+            ConversationMessage.request_id == existing.request_id,
+            ConversationMessage.role == "assistant",
+        ).first()
+        return _message_response(assistant or existing, reused=True)
+    user_message = ConversationMessage(conversation_id=conversation.id, user_id=user.id, role="user", content=payload.content,
+                                       status="completed", request_id=str(uuid.uuid4()), idempotency_key=payload.idempotency_key)
+    db.add(user_message); db.flush()
+    context = build_stock_context(db, user.id, conversation.symbol, conversation.id, conversation.review_task_id)
+    runtime_status = provider_status(db, user.id)
+    reply = generate_companion_reply(context, payload.content, db, user.id)
+    assistant = ConversationMessage(conversation_id=conversation.id, user_id=user.id, role="assistant", content=reply.content,
+                                    status="completed" if reply.response_mode == "model" else "fallback_completed",
+                                    model_name=reply.model_name, prompt_version=PROMPT_VERSION,
+                                    context_ids_json=json.dumps(context.get("context_ids", {}), ensure_ascii=False),
+                                    tool_calls_json=json.dumps({
+                                        "items": context.get("tool_calls", []),
+                                        "context_counts": context.get("context_counts", {}),
+                                        "provider": runtime_status.get("provider") if reply.response_mode == "model" else None,
+                                    }, ensure_ascii=False),
+                                    data_as_of=datetime.fromisoformat(context["data_as_of"]) if context.get("data_as_of") else None,
+                                    input_tokens=reply.usage.get("input_tokens"), output_tokens=reply.usage.get("output_tokens"),
+                                    truncated=bool(context.get("truncated")), error_type=reply.fallback_reason, request_id=user_message.request_id)
+    db.add(assistant); conversation.last_message_at = datetime.now(); db.flush()
+    return _message_response(assistant, reused=False)
+
+
+@router.post("/conversations/{conversation_id}/messages/stream")
+def stream_message(conversation_id: int, payload: MessageCreate, db: Session = Depends(get_db), user=Depends(get_current_user)):
+    """Keep streaming model-only; deterministic fallbacks are available through the non-stream endpoint."""
+    runtime_status = provider_status(db, user.id)
+    if not runtime_status["available"]:
+        raise HTTPException(503, runtime_status["message"])
+    conversation = db.query(Conversation).filter(Conversation.id == conversation_id, Conversation.user_id == user.id, Conversation.status == "active").first()
+    if not conversation: raise HTTPException(404, "对话不存在")
+    existing = db.query(ConversationMessage).filter(ConversationMessage.user_id == user.id, ConversationMessage.idempotency_key == payload.idempotency_key).first()
+    if existing: raise HTTPException(409, "该消息已提交，请读取现有对话")
+    request_id = str(uuid.uuid4())
+    user_message = ConversationMessage(conversation_id=conversation.id, user_id=user.id, role="user", content=payload.content,
+                                       status="completed", request_id=request_id, idempotency_key=payload.idempotency_key)
+    db.add(user_message); db.flush()
+    context = build_stock_context(db, user.id, conversation.symbol, conversation.id, conversation.review_task_id)
+    prompt = context_as_prompt(context, payload.content)
+
+    def events():
+        chunks: list[str] = []
+        try:
+            for delta in stream_complete(prompt, db, user.id):
+                chunks.append(delta)
+                yield f"data: {json.dumps({'type': 'delta', 'content': delta}, ensure_ascii=False)}\n\n"
+            assistant = ConversationMessage(conversation_id=conversation.id, user_id=user.id, role="assistant", content="".join(chunks),
+                                            status="completed", model_name=runtime_status["model"], prompt_version=PROMPT_VERSION,
+                                            context_ids_json=json.dumps(context.get("context_ids", {}), ensure_ascii=False),
+                                            tool_calls_json=json.dumps(context.get("tool_calls", []), ensure_ascii=False), data_as_of=datetime.fromisoformat(context["data_as_of"]) if context.get("data_as_of") else None,
+                                            truncated=bool(context.get("truncated")), request_id=request_id)
+            db.add(assistant); conversation.last_message_at = datetime.now(); db.commit(); db.refresh(assistant)
+            yield f"data: {json.dumps({'type': 'done', 'message_id': assistant.id}, ensure_ascii=False)}\n\n"
+        except ProviderUnavailable as exc:
+            db.rollback()
+            yield f"data: {json.dumps({'type': 'error', 'message': str(exc)}, ensure_ascii=False)}\n\n"
+
+    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
+
+
+@router.get("/conversations/{conversation_id}/context-audit")
+def context_audit(conversation_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
+    if not db.query(Conversation.id).filter(Conversation.id == conversation_id, Conversation.user_id == user.id).first(): raise HTTPException(404, "对话不存在")
+    rows = db.query(ConversationMessage).filter(ConversationMessage.conversation_id == conversation_id, ConversationMessage.user_id == user.id, ConversationMessage.role == "assistant").order_by(desc(ConversationMessage.created_at)).limit(50).all()
+    return {"items": [{"message_id": x.id, **_assistant_audit(x), "truncated": x.truncated, "request_id": x.request_id} for x in rows]}
+
+
+@router.get("/memories")
+def list_memories(
+    level: Literal["quick", "deep"] | None = None,
+    memory_type: Literal["quick", "deep"] | None = None,
+    symbol: str | None = None,
+    status: str | None = None,
+    q: str | None = Query(default=None, max_length=100),
+    emotional_state: str | None = Query(default=None, max_length=80),
+    source_type: str | None = Query(default=None, max_length=30),
+    confirmed: bool | None = None,
+    date_from: date | None = None,
+    date_to: date | None = None,
+    page: int = Query(1, ge=1),
+    page_size: int = Query(20, ge=1, le=100),
+    db: Session = Depends(get_db), user=Depends(get_current_user),
+):
+    query = db.query(MemoryEntry).filter(MemoryEntry.user_id == user.id, MemoryEntry.deleted_at.is_(None))
+    selected_level = memory_type or level
+    if selected_level: query = query.filter(MemoryEntry.memory_level == selected_level)
+    if symbol: query = query.filter(MemoryEntry.symbol == symbol)
+    if status: query = query.filter(MemoryEntry.status == status)
+    if emotional_state: query = query.filter(MemoryEntry.emotional_state == emotional_state)
+    if source_type: query = query.filter(MemoryEntry.source_type == source_type)
+    if confirmed is not None: query = query.filter(MemoryEntry.user_confirmed.is_(confirmed))
+    if date_from: query = query.filter(func.coalesce(MemoryEntry.occurred_on, func.date(MemoryEntry.created_at)) >= date_from)
+    if date_to: query = query.filter(func.coalesce(MemoryEntry.occurred_on, func.date(MemoryEntry.created_at)) <= date_to)
+    if q:
+        term = f"%{q.strip()}%"
+        query = query.filter(or_(MemoryEntry.symbol.ilike(term), MemoryEntry.stock_name.ilike(term), MemoryEntry.original_text.ilike(term), MemoryEntry.ai_summary.ilike(term)))
+    total = query.count()
+    rows = query.order_by(desc(func.coalesce(MemoryEntry.occurred_on, func.date(MemoryEntry.created_at))), desc(MemoryEntry.created_at), desc(MemoryEntry.id)).offset((page - 1) * page_size).limit(page_size).all()
+    return {"items": [_memory(x) for x in rows], "total": total, "pagination": {"page": page, "page_size": page_size, "total": total, "total_pages": (total + page_size - 1) // page_size}}
+
+
+def _create_memory(level: str, payload: MemoryDraftCreate, db: Session, user) -> dict:
+    _validate_refs(db, user.id, payload.research_item_id, payload.conversation_id)
+    ai_summary = ai_observation = None
+    if payload.request_ai_draft:
+        context = build_stock_context(db, user.id, payload.symbol, payload.conversation_id)
+        try:
+            ai_summary, _ = complete(context_as_prompt(context, f"请只生成一份待确认的{ '深度' if level == 'deep' else '快速' }记忆草稿，保留用户原意并列出待验证点。用户原文：{payload.original_text}"))
+        except ProviderUnavailable as exc:
+            raise HTTPException(503, str(exc)) from exc
+        ai_observation = "AI整理内容尚未由用户确认。"
+    item = MemoryEntry(user_id=user.id, memory_level=level, status="draft", source_type="user_input",
+                       ai_summary=ai_summary, ai_observation=ai_observation, user_confirmed=False, **payload.model_dump(exclude={"request_ai_draft"}))
+    db.add(item); db.flush()
+    return _memory(item)
+
+
+@router.post("/memories/quick-draft", status_code=201)
+def quick_memory(payload: MemoryDraftCreate, db: Session = Depends(get_db), user=Depends(get_current_user)):
+    return _create_memory("quick", payload, db, user)
+
+
+@router.post("/memories/deep-draft", status_code=201)
+def deep_memory(payload: MemoryDraftCreate, db: Session = Depends(get_db), user=Depends(get_current_user)):
+    return _create_memory("deep", payload, db, user)
+
+
+@router.get("/memories/{memory_id}")
+def get_memory(memory_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
+    return _memory(_owned(db, MemoryEntry, memory_id, user.id))
+
+
+@router.patch("/memories/{memory_id}")
+def patch_memory(memory_id: int, payload: MemoryPatch, db: Session = Depends(get_db), user=Depends(get_current_user)):
+    item = _owned(db, MemoryEntry, memory_id, user.id)
+    if item.status == "confirmed": raise HTTPException(409, "已确认记忆不可直接改写，请新建一条记忆")
+    for key, value in payload.model_dump(exclude_unset=True).items(): setattr(item, key, value)
+    db.flush(); return _memory(item)
+
+
+@router.post("/memories/{memory_id}/confirm")
+def confirm_memory(memory_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
+    item = _owned(db, MemoryEntry, memory_id, user.id)
+    item.status = "confirmed"; item.user_confirmed = True; item.confirmed_at = datetime.now(); db.flush()
+    return _memory(item)
+
+
+@router.delete("/memories/{memory_id}")
+def delete_memory(memory_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
+    item = _owned(db, MemoryEntry, memory_id, user.id); item.deleted_at = datetime.now(); item.status = "deleted"
+    return {"deleted": True}
+
+
+@router.get("/reflections")
+def list_reflections(db: Session = Depends(get_db), user=Depends(get_current_user)):
+    rows = db.query(ReflectionSession).filter(ReflectionSession.user_id == user.id, ReflectionSession.deleted_at.is_(None)).order_by(desc(ReflectionSession.created_at)).limit(200).all()
+    return {"items": [_reflection(x) for x in rows]}
+
+
+@router.post("/reflections/draft", status_code=201)
+def create_reflection(payload: ReflectionDraftCreate, db: Session = Depends(get_db), user=Depends(get_current_user)):
+    _validate_refs(db, user.id, payload.research_item_id, payload.conversation_id)
+    if payload.source_memory_id and not db.query(MemoryEntry.id).filter(MemoryEntry.id == payload.source_memory_id, MemoryEntry.user_id == user.id, MemoryEntry.deleted_at.is_(None)).first(): raise HTTPException(404, "来源记忆不存在")
+    if payload.review_task_id and not db.query(MemoryReviewTask.id).filter(MemoryReviewTask.id == payload.review_task_id, MemoryReviewTask.user_id == user.id, MemoryReviewTask.archived_at.is_(None)).first(): raise HTTPException(404, "复盘任务不存在")
+    values = payload.model_dump(exclude={"request_ai_draft"}); values["ai_summary"] = values["ai_observation"] = None
+    snapshot = stock_fact_snapshot(db, payload.symbol)
+    values["market_snapshot_json"] = json.dumps(snapshot, ensure_ascii=False)
+    values["data_as_of"] = date.fromisoformat(snapshot["data_as_of"]) if snapshot.get("data_as_of") else None
+    if payload.request_ai_draft:
+        try:
+            values["ai_summary"], _ = complete(context_as_prompt(build_stock_context(db, user.id, payload.symbol, payload.conversation_id), f"请基于用户原文生成待确认的复盘草稿，只整理事实、判断和待验证事项：{payload.original_text}"))
+            values["ai_observation"] = "AI整理内容尚未由用户确认。"
+        except ProviderUnavailable as exc: raise HTTPException(503, str(exc)) from exc
+    item = ReflectionSession(user_id=user.id, status="draft", user_confirmed=False, **values); db.add(item); db.flush()
+    return _reflection(item)
+
+
+@router.get("/reflections/{item_id}")
+def get_reflection(item_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)): return _reflection(_owned(db, ReflectionSession, item_id, user.id))
+
+
+@router.patch("/reflections/{item_id}")
+def patch_reflection(item_id: int, payload: ReflectionPatch, db: Session = Depends(get_db), user=Depends(get_current_user)):
+    item = _owned(db, ReflectionSession, item_id, user.id)
+    if item.status == "confirmed": raise HTTPException(409, "已确认复盘不可直接改写")
+    for key, value in payload.model_dump(exclude_unset=True).items(): setattr(item, key, value)
+    db.flush(); return _reflection(item)
+
+
+@router.post("/reflections/{item_id}/confirm")
+def confirm_reflection(item_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
+    item = _owned(db, ReflectionSession, item_id, user.id)
+    if not item.user_conclusion or not item.user_conclusion.strip(): raise HTTPException(409, "请先填写并确认你的复盘结论")
+    item.status = "confirmed"; item.user_confirmed = True; item.confirmed_at = datetime.now(); db.flush(); return _reflection(item)
+
+
+@router.delete("/reflections/{item_id}")
+def delete_reflection(item_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
+    item = _owned(db, ReflectionSession, item_id, user.id); item.status = "deleted"; item.deleted_at = datetime.now(); return {"deleted": True}
+
+
+@router.get("/confirmed-patterns")
+def list_patterns(db: Session = Depends(get_db), user=Depends(get_current_user)):
+    rows = db.query(UserConfirmedPattern).filter(UserConfirmedPattern.user_id == user.id, UserConfirmedPattern.deleted_at.is_(None)).order_by(desc(UserConfirmedPattern.created_at)).limit(200).all()
+    return {"items": [_pattern(x) for x in rows]}
+
+
+@router.post("/confirmed-patterns/confirm-draft", status_code=201)
+def create_pattern(payload: PatternDraft, db: Session = Depends(get_db), user=Depends(get_current_user)):
+    valid_ids = [x[0] for x in db.query(MemoryEntry.id).filter(MemoryEntry.user_id == user.id, MemoryEntry.id.in_(payload.evidence_memory_ids), MemoryEntry.status == "confirmed").all()] if payload.evidence_memory_ids else []
+    if len(valid_ids) != len(set(payload.evidence_memory_ids)): raise HTTPException(400, "证据记忆不存在、未确认或不属于当前用户")
+    item = UserConfirmedPattern(user_id=user.id, status="confirmed", user_confirmed=True, confirmed_at=datetime.now(),
+                                evidence_memory_ids_json=json.dumps(valid_ids), **payload.model_dump(exclude={"evidence_memory_ids"}))
+    db.add(item); db.flush(); return _pattern(item)
+
+
+@router.patch("/confirmed-patterns/{item_id}")
+def patch_pattern(item_id: int, payload: PatternPatch, db: Session = Depends(get_db), user=Depends(get_current_user)):
+    item = _owned(db, UserConfirmedPattern, item_id, user.id)
+    for key, value in payload.model_dump(exclude_unset=True).items(): setattr(item, key, value)
+    db.flush(); return _pattern(item)
+
+
+@router.delete("/confirmed-patterns/{item_id}")
+def delete_pattern(item_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
+    item = _owned(db, UserConfirmedPattern, item_id, user.id); item.status = "deleted"; item.deleted_at = datetime.now(); return {"deleted": True}
+
+
+@router.get("/companion/today")
+def companion_today(db: Session = Depends(get_db), user=Depends(get_current_user)):
+    watched = db.query(func.count(ResearchItem.id)).filter(ResearchItem.user_id == user.id, ResearchItem.is_active.is_(True)).scalar() or 0
+    tracking = db.query(func.count(TrackingRecord.id)).filter(TrackingRecord.user_id == user.id, TrackingRecord.is_archived.is_(False)).scalar() or 0
+    drafts = db.query(func.count(MemoryEntry.id)).filter(MemoryEntry.user_id == user.id, MemoryEntry.status == "draft", MemoryEntry.deleted_at.is_(None)).scalar() or 0
+    due = db.query(func.count(ReflectionSession.id)).filter(ReflectionSession.user_id == user.id, ReflectionSession.status == "draft", ReflectionSession.deleted_at.is_(None), ReflectionSession.planned_review_date <= date.today()).scalar() or 0
+    latest_trade_date = latest_completed_trade_date(db)
+    return {"market": "A股", "as_of": latest_trade_date.isoformat() if latest_trade_date else None, "watch_count": watched, "companion_stock_count": tracking,
+            "memory_draft_count": drafts, "reflection_due_count": due, "disclaimer": "仅供研究整理与复盘，不构成投资建议，不自动交易。"}
+
+
+@router.get("/companion/stocks")
+def companion_stocks(db: Session = Depends(get_db), user=Depends(get_current_user)):
+    rows = db.query(TrackingRecord).filter(TrackingRecord.user_id == user.id, TrackingRecord.is_archived.is_(False)).order_by(desc(TrackingRecord.updated_at)).limit(100).all()
+    return {"items": [{"tracking_id": x.id, "research_item_id": x.research_item_id, "symbol": x.symbol, "stock_name": x.stock_name,
+                       "status": x.companionship_status or "observing", "legacy_label": x.legacy_tracking_label,
+                       "updated_at": _iso(x.updated_at)} for x in rows]}
+
+
+@router.get("/companion/stocks/{symbol}")
+def companion_stock(symbol: str, db: Session = Depends(get_db), user=Depends(get_current_user)):
+    if not db.query(TrackingRecord.id).filter(TrackingRecord.user_id == user.id, TrackingRecord.symbol == symbol, TrackingRecord.is_archived.is_(False)).first(): raise HTTPException(404, "该股票不在当前用户的陪伴列表")
+    return build_stock_context(db, user.id, symbol)
+
+
+@router.get("/memory-reports")
+def list_memory_reports(db: Session = Depends(get_db), user=Depends(get_current_user)):
+    rows = db.query(MemoryReport).filter(MemoryReport.user_id == user.id, MemoryReport.deleted_at.is_(None)).order_by(desc(MemoryReport.created_at)).limit(100).all()
+    return {"items": [{"id": x.id, "title": x.title, "status": x.status, "period_start": _iso(x.period_start), "period_end": _iso(x.period_end), "created_at": _iso(x.created_at)} for x in rows]}
+
+
+@router.post("/memory-reports/generate", status_code=201)
+def generate_memory_report(payload: MemoryReportCreate, db: Session = Depends(get_db), user=Depends(get_current_user)):
+    if payload.period_start and payload.period_end and payload.period_start > payload.period_end:
+        raise HTTPException(422, "报告开始日期不能晚于结束日期")
+    existing = db.query(MemoryReport).filter(MemoryReport.user_id == user.id, MemoryReport.idempotency_key == payload.idempotency_key).first()
+    if existing: return {"id": existing.id, "reused": True}
+    mq = db.query(MemoryEntry).filter(MemoryEntry.user_id == user.id, MemoryEntry.status == "confirmed", MemoryEntry.deleted_at.is_(None))
+    rq = db.query(ReflectionSession).filter(ReflectionSession.user_id == user.id, ReflectionSession.status == "confirmed", ReflectionSession.deleted_at.is_(None))
+    if payload.period_start: mq = mq.filter(MemoryEntry.occurred_on >= payload.period_start); rq = rq.filter(ReflectionSession.created_at >= datetime.combine(payload.period_start, datetime.min.time()))
+    if payload.period_end: mq = mq.filter(MemoryEntry.occurred_on <= payload.period_end); rq = rq.filter(ReflectionSession.created_at < datetime.combine(payload.period_end, datetime.max.time()))
+    memories, reflections = mq.order_by(MemoryEntry.created_at).all(), rq.order_by(ReflectionSession.created_at).all()
+    patterns = (
+        db.query(UserConfirmedPattern)
+        .filter(
+            UserConfirmedPattern.user_id == user.id,
+            UserConfirmedPattern.user_confirmed.is_(True),
+            UserConfirmedPattern.deleted_at.is_(None),
+        )
+        .order_by(UserConfirmedPattern.created_at, UserConfirmedPattern.id)
+        .all()
+    )
+    data_as_of = latest_completed_trade_date(db)
+    symbols = sorted({x.symbol for x in [*memories, *reflections] if x.symbol})
+    validation_questions = [x.validation_question for x in memories if x.validation_question]
+    changed_judgments = [x.judgment_change for x in reflections if x.judgment_change]
+    active_patterns = [x for x in patterns if x.status == "confirmed" and x.use_in_future_context]
+    content = {
+        "schema_version": 2,
+        "method": "confirmed_user_memory_compilation_v2",
+        "generated_at": datetime.now().isoformat(),
+        "data_as_of": _iso(data_as_of),
+        "period": {"start": _iso(payload.period_start), "end": _iso(payload.period_end)},
+        "notice": "本报告只汇总用户已确认的原话、复盘和长期模式；不补写收益、新闻、财务事实或交易建议。",
+        "source_counts": {
+            "memories": len(memories),
+            "reflections": len(reflections),
+            "patterns": len(patterns),
+            "active_patterns": len(active_patterns),
+            "symbols": len(symbols),
+        },
+        "executive_summary": {
+            "scope": f"本期纳入 {len(memories)} 条已确认记忆、{len(reflections)} 条已确认复盘，覆盖 {len(symbols)} 只股票。",
+            "judgment_changes": len(changed_judgments),
+            "unresolved_questions": len(validation_questions),
+            "observation": (
+                "当前记录不足以归纳重复决策模式。"
+                if len(memories) + len(reflections) < 3
+                else "以下内容用于回看判断如何变化，不代表这些判断已经被市场验证。"
+            ),
+        },
+        "memories": [
+            {
+                "id": x.id, "memory_level": x.memory_level, "symbol": x.symbol, "stock_name": x.stock_name,
+                "occurred_on": _iso(x.occurred_on), "data_as_of": _iso(x.data_as_of),
+                "original_text": x.original_text, "ai_summary": x.ai_summary,
+                "expectation": x.expectation, "main_concern": x.main_concern,
+                "validation_question": x.validation_question, "emotional_state": x.emotional_state,
+            }
+            for x in memories
+        ],
+        "reflections": [
+            {
+                "id": x.id, "symbol": x.symbol, "stock_name": x.stock_name,
+                "created_at": _iso(x.created_at), "data_as_of": _iso(x.data_as_of),
+                "original_text": x.original_text, "outcome_text": x.outcome_text,
+                "judgment_change": x.judgment_change, "feeling_change": x.feeling_change,
+                "user_conclusion": x.user_conclusion, "future_reminder": x.future_reminder,
+            }
+            for x in reflections
+        ],
+        "patterns": [
+            {
+                "id": x.id, "symbol": x.symbol, "pattern_type": x.pattern_type,
+                "original_text": x.original_text, "ai_summary": x.ai_summary,
+                "active": bool(x.status == "confirmed" and x.use_in_future_context),
+                "status": x.status,
+            }
+            for x in patterns
+        ],
+        # Kept for V1 clients. New clients should read `patterns` and its active flag.
+        "confirmed_patterns": [{"id": x.id, "original_text": x.original_text} for x in active_patterns],
+    }
+    item = MemoryReport(user_id=user.id, report_type="memory_review", title=payload.title, status="completed",
+                        period_start=payload.period_start, period_end=payload.period_end, content_json=json.dumps(content, ensure_ascii=False),
+                        source_memory_ids_json=json.dumps([x.id for x in memories]), source_reflection_ids_json=json.dumps([x.id for x in reflections]),
+                        source_pattern_ids_json=json.dumps([x.id for x in patterns]), prompt_version="deterministic_compilation_v2", idempotency_key=payload.idempotency_key)
+    db.add(item); db.flush(); return {"id": item.id, "reused": False}
+
+
+@router.get("/memory-reports/{item_id}")
+def get_memory_report(item_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
+    item = _owned(db, MemoryReport, item_id, user.id)
+    return {"id": item.id, "title": item.title, "status": item.status, "period_start": _iso(item.period_start), "period_end": _iso(item.period_end), "content": json.loads(item.content_json)}
+
+
+@router.delete("/memory-reports/{item_id}")
+def delete_memory_report(item_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
+    item = _owned(db, MemoryReport, item_id, user.id); item.deleted_at = datetime.now(); item.status = "deleted"; return {"deleted": True}

## Tests

diff --git a/backend/tests/test_ai_memory_companion.py b/backend/tests/test_ai_memory_companion.py
new file mode 100644
index 0000000..2409c47
--- /dev/null
+++ b/backend/tests/test_ai_memory_companion.py
@@ -0,0 +1,1121 @@
+from __future__ import annotations
+
+import json
+from datetime import date
+
+import pytest
+from fastapi.testclient import TestClient
+from sqlalchemy import create_engine
+from sqlalchemy.orm import sessionmaker
+from sqlalchemy.pool import StaticPool
+
+from app.api.auth import get_current_user
+from app.db.base import Base
+from app.db.session import get_db
+from app.main import app
+from app.core.config import encrypt_api_key
+from app.models.ai_memory import (
+    Conversation,
+    ConversationMessage,
+    MemoryEntry,
+    MemoryReviewTask,
+    ReflectionSession,
+    UserConfirmedPattern,
+)
+from app.models.api_config import ApiConfig, UserApiConfig
+from app.models.daily_price import DailyPrice
+from app.models.stock import Stock
+from app.models.stock_score import StockScore
+from app.models.trade_signal import TradeSignal
+from app.models.user import User
+
+
+def _client():
+    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
+    Base.metadata.create_all(engine)
+    session_factory = sessionmaker(bind=engine)
+    db = session_factory()
+    user_a = User(username="memory-a", password_hash="x", display_name="用户A", role="user", is_active=True)
+    user_b = User(username="memory-b", password_hash="x", display_name="用户B", role="user", is_active=True)
+    db.add_all([user_a, user_b]); db.commit(); db.refresh(user_a); db.refresh(user_b); db.close()
+
+    current = {"user_id": user_a.id}
+
+    def override_db():
+        session = session_factory()
+        try:
+            yield session
+            session.commit()
+        except Exception:
+            session.rollback(); raise
+        finally:
+            session.close()
+
+    def override_user():
+        session = session_factory()
+        try: return session.get(User, current["user_id"])
+        finally: session.close()
+
+    app.dependency_overrides[get_db] = override_db
+    app.dependency_overrides[get_current_user] = override_user
+    return TestClient(app), current, user_a.id, user_b.id, session_factory, engine
+
+
+def test_memory_requires_confirmation_and_preserves_original_text():
+    client, _, _, _, _, engine = _client()
+    try:
+        response = client.post("/api/memories/quick-draft", json={"original_text": "我担心收入增长假设没有新证据。", "symbol": "600519"})
+        assert response.status_code == 201, response.text
+        draft = response.json()
+        assert draft["status"] == "draft" and draft["user_confirmed"] is False
+        assert draft["original_text"] == "我担心收入增长假设没有新证据。"
+        confirmed = client.post(f"/api/memories/{draft['id']}/confirm")
+        assert confirmed.status_code == 200
+        assert confirmed.json()["status"] == "confirmed"
+    finally:
+        app.dependency_overrides.clear(); engine.dispose()
+
+
+def test_quick_and_deep_memory_are_distinct():
+    client, _, _, _, _, engine = _client()
+    try:
+        quick = client.post("/api/memories/quick-draft", json={"original_text": "快速记录"}).json()
+        deep = client.post("/api/memories/deep-draft", json={"original_text": "深度假设和失效条件"}).json()
+        assert quick["memory_level"] == "quick"
+        assert deep["memory_level"] == "deep"
+    finally:
+        app.dependency_overrides.clear(); engine.dispose()
+
+
+@pytest.mark.parametrize(
+    ("provider_behavior", "fallback_reason"),
+    [
+        ("not_configured", "not_configured"),
+        ("timeout", "timeout"),
+        ("empty_content", "empty_content"),
+        ("unsafe_output", "unsafe_output"),
+    ],
+)
+def test_non_stream_message_persists_traceable_deterministic_fallback_and_reuses_idempotency_key(
+    monkeypatch, provider_behavior, fallback_reason,
+):
+    from app.services import ai_companion
+
+    calls = {"count": 0}
+
+    def fake_complete(*args, **kwargs):
+        calls["count"] += 1
+        if provider_behavior == "timeout":
+            raise ai_companion.ProviderUnavailable("AI 服务响应超时")
+        if provider_behavior == "empty_content":
+            return "   ", {"input_tokens": 1, "output_tokens": 0}
+        if provider_behavior == "unsafe_output":
+            return "建议买入并设置止损价", {"input_tokens": 1, "output_tokens": 1}
+        raise ai_companion.ProviderUnavailable("AI provider is not configured")
+
+    monkeypatch.setattr(ai_companion, "complete", fake_complete)
+    monkeypatch.setattr(
+        ai_companion,
+        "resolve_provider",
+        lambda *args, **kwargs: ai_companion.ProviderResolution("not_configured", "AI provider is not configured"),
+    )
+    client, _, _, _, _, engine = _client()
+    try:
+        conversation = client.post("/api/conversations", json={"title": "测试"}).json()
+        payload = {"content": "帮我整理", "idempotency_key": f"fallback-{provider_behavior}-001"}
+        result = client.post(f"/api/conversations/{conversation['id']}/messages", json=payload)
+        assert result.status_code == 200, result.text
+        body = result.json()
+        assert body["status"] == "fallback_completed"
+        assert body["response_mode"] == "deterministic_fallback"
+        assert body["fallback_reason"] == fallback_reason
+        assert body["model"] is None
+        assert body["provider"] is None
+        assert body["prompt_version"] == "companion_v3"
+        assert body["context_ids"] == {"message_ids": [1]}
+        assert body["tool_calls"] == ["recent_conversation"]
+        assert body["data_as_of"] is None
+        assert body["reused"] is False
+        assert calls["count"] == 1
+
+        replay = client.post(f"/api/conversations/{conversation['id']}/messages", json=payload)
+        assert replay.status_code == 200, replay.text
+        assert replay.json()["message_id"] == body["message_id"]
+        assert replay.json()["reused"] is True
+        assert calls["count"] == 1
+
+        messages = client.get(f"/api/conversations/{conversation['id']}").json()["messages"]
+        assert len(messages) == 2
+        assistant = messages[-1]
+        assert assistant["status"] == "fallback_completed"
+        assert assistant["response_mode"] == "deterministic_fallback"
+        assert assistant["fallback_reason"] == fallback_reason
+        assert assistant["prompt_version"] == "companion_v3"
+        assert assistant["context_ids"] == {"message_ids": [1]}
+        assert assistant["tool_calls"] == ["recent_conversation"]
+
+        audit = client.get(f"/api/conversations/{conversation['id']}/context-audit").json()["items"]
+        assert audit[0]["response_mode"] == "deterministic_fallback"
+        assert audit[0]["fallback_reason"] == fallback_reason
+        assert audit[0]["context_counts"] == {"confirmed_memories": 0, "confirmed_patterns": 0, "recent_messages": 1}
+    finally:
+        app.dependency_overrides.clear(); engine.dispose()
+
+
+def test_platform_provider_is_resolved_and_reply_is_audited(monkeypatch):
+    from app.services import ai_companion
+
+    monkeypatch.setattr(ai_companion.settings, "AI_API_BASE_URL", None)
+    monkeypatch.setattr(ai_companion.settings, "AI_API_KEY", None)
+    monkeypatch.setattr(ai_companion.settings, "AI_MODEL", None)
+    client, _, _, _, session_factory, engine = _client()
+    db = session_factory()
+    db.add(ApiConfig(
+        provider="deepseek",
+        display_name="DeepSeek AI",
+        base_url="https://tokendance.space/gateway/v1",
+        api_key=encrypt_api_key("test-platform-key"),
+        config_json='{"model":"deepseek-v4-flash","temperature":0.2,"max_tokens":800}',
+        is_enabled=True,
+    ))
+    db.commit(); db.close()
+
+    class FakeResponse:
+        status_code = 200
+
+        def json(self):
+            return {
+                "choices": [{"message": {"content": "\n".join(
+                    f"## {heading}\n已核验的研究内容。" for heading in ai_companion.COMPANION_HEADINGS
+                )}}],
+                "usage": {"prompt_tokens": 12, "completion_tokens": 8},
+            }
+
+    class FakeSession:
+        trust_env = True
+
+        def post(self, *args, **kwargs):
+            return FakeResponse()
+
+        def close(self):
+            pass
+
+    monkeypatch.setattr(ai_companion.requests, "Session", FakeSession)
+    try:
+        status = client.get("/api/ai/provider-status").json()
+        assert status["status"] == "ready"
+        assert status["source"] == "platform"
+        assert status["model"] == "deepseek-v4-flash"
+        assert status["base_url_host"] == "tokendance.space/gateway/v1"
+        conversation = client.post("/api/conversations", json={"title": "配置验证"}).json()
+        response = client.post(
+            f"/api/conversations/{conversation['id']}/messages",
+            json={"content": "帮我区分事实和判断", "idempotency_key": "provider-live-test-001"},
+        )
+        assert response.status_code == 200, response.text
+        assert "不构成投资建议" in response.json()["content"]
+        assert response.json()["status"] == "completed"
+        assert response.json()["response_mode"] == "model"
+        assert response.json()["fallback_reason"] is None
+        assert response.json()["provider"] == "deepseek"
+        assert response.json()["model"] == "deepseek-v4-flash"
+        assert response.json()["prompt_version"] == "companion_v3"
+        assert response.json()["context_ids"] == {"message_ids": [1]}
+        assert response.json()["tool_calls"] == ["recent_conversation"]
+        assert response.json()["data_as_of"] is None
+        audit = client.get(f"/api/conversations/{conversation['id']}/context-audit").json()
+        assert audit["items"][0]["model"] == "deepseek-v4-flash"
+        assert audit["items"][0]["prompt_version"] == "companion_v3"
+    finally:
+        app.dependency_overrides.clear(); engine.dispose()
+
+
+def test_platform_provider_bypasses_broken_system_proxy_by_default(monkeypatch):
+    """Windows may expose an unusable system proxy even without proxy env vars."""
+    from app.services import ai_companion
+
+    monkeypatch.setattr(ai_companion.settings, "AI_API_BASE_URL", None)
+    monkeypatch.setattr(ai_companion.settings, "AI_API_KEY", None)
+    monkeypatch.setattr(ai_companion.settings, "AI_MODEL", None)
+    monkeypatch.setattr(ai_companion.settings, "AI_USE_SYSTEM_PROXY", False, raising=False)
+    client, _, _, _, session_factory, engine = _client()
+    db = session_factory()
+    db.add(ApiConfig(
+        provider="deepseek",
+        display_name="DeepSeek AI",
+        base_url="https://tokendance.space/gateway/v1",
+        api_key=encrypt_api_key("test-platform-key"),
+        config_json='{"model":"deepseek-v4-flash","temperature":0.2,"max_tokens":800}',
+        is_enabled=True,
+    ))
+    db.commit(); db.close()
+
+    class FakeResponse:
+        status_code = 200
+
+        def json(self):
+            return {"choices": [{"message": {"content": "连接正常"}}], "usage": {}}
+
+    class FakeSession:
+        def __init__(self):
+            self.trust_env = True
+            self.calls = 0
+
+        def post(self, *args, **kwargs):
+            self.calls += 1
+            assert self.trust_env is False
+            return FakeResponse()
+
+        def close(self):
+            pass
+
+    fake_session = FakeSession()
+    monkeypatch.setattr(ai_companion.requests, "Session", lambda: fake_session)
+    monkeypatch.setattr(
+        ai_companion.requests,
+        "post",
+        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("provider must use an isolated session")),
+    )
+    try:
+        conversation = client.post("/api/conversations", json={"title": "代理绕过验证"}).json()
+        response = client.post(
+            f"/api/conversations/{conversation['id']}/messages",
+            json={"content": "连通性测试", "idempotency_key": "proxy-bypass-test-001"},
+        )
+        assert response.status_code == 200, response.text
+        assert fake_session.calls == 1
+    finally:
+        app.dependency_overrides.clear(); engine.dispose()
+
+
+def test_platform_provider_retries_one_transient_gateway_failure(monkeypatch):
+    """A single 502/503/504 from the compatible gateway must not break chat."""
+    from app.services import ai_companion
+
+    monkeypatch.setattr(ai_companion.settings, "AI_API_BASE_URL", None)
+    monkeypatch.setattr(ai_companion.settings, "AI_API_KEY", None)
+    monkeypatch.setattr(ai_companion.settings, "AI_MODEL", None)
+    client, _, _, _, session_factory, engine = _client()
+    db = session_factory()
+    db.add(ApiConfig(
+        provider="deepseek",
+        display_name="DeepSeek AI",
+        base_url="https://tokendance.space/gateway/v1",
+        api_key=encrypt_api_key("test-platform-key"),
+        config_json='{"model":"deepseek-v4-flash","temperature":0.2,"max_tokens":800}',
+        is_enabled=True,
+    ))
+    db.commit(); db.close()
+
+    class FakeResponse:
+        def __init__(self, status_code):
+            self.status_code = status_code
+
+        def json(self):
+            return {
+                "choices": [{"message": {"content": "\n".join(
+                    f"## {heading}\n重试后连接正常。" for heading in ai_companion.COMPANION_HEADINGS
+                )}}],
+                "usage": {},
+            }
+
+    class FakeSession:
+        def __init__(self):
+            self.trust_env = True
+            self.calls = 0
+
+        def post(self, *args, **kwargs):
+            self.calls += 1
+            return FakeResponse(503 if self.calls == 1 else 200)
+
+        def close(self):
+            pass
+
+    fake_session = FakeSession()
+    monkeypatch.setattr(ai_companion.requests, "Session", lambda: fake_session)
+    monkeypatch.setattr(ai_companion.time, "sleep", lambda _: None)
+    try:
+        conversation = client.post("/api/conversations", json={"title": "瞬时故障恢复"}).json()
+        response = client.post(
+            f"/api/conversations/{conversation['id']}/messages",
+            json={"content": "请验证网关恢复", "idempotency_key": "gateway-retry-test-001"},
+        )
+        assert response.status_code == 200, response.text
+        assert fake_session.calls == 2
+        assert "重试后连接正常" in response.json()["content"]
+    finally:
+        app.dependency_overrides.clear(); engine.dispose()
+
+
+def test_user_default_provider_does_not_cross_user_boundary(monkeypatch):
+    from app.services import ai_companion
+
+    monkeypatch.setattr(ai_companion.settings, "AI_API_BASE_URL", None)
+    monkeypatch.setattr(ai_companion.settings, "AI_API_KEY", None)
+    monkeypatch.setattr(ai_companion.settings, "AI_MODEL", None)
+    client, current, user_a, user_b, session_factory, engine = _client()
+    db = session_factory()
+    db.add(UserApiConfig(
+        owner_user_id=user_a,
+        name="用户A默认模型",
+        provider="deepseek",
+        base_url="https://tokendance.space/gateway/v1",
+        api_key=encrypt_api_key("user-a-key"),
+        model_name="deepseek-v4-flash",
+        is_default=True,
+        status="active",
+    ))
+    db.commit(); db.close()
+    try:
+        assert client.get("/api/ai/provider-status").json()["source"] == "user_default"
+        current["user_id"] = user_b
+        status = client.get("/api/ai/provider-status").json()
+        assert status["status"] == "not_configured"
+        assert status["source"] is None
+    finally:
+        app.dependency_overrides.clear(); engine.dispose()
+
+
+def test_user_memory_isolation():
+    client, current, user_a, user_b, _, engine = _client()
+    try:
+        item = client.post("/api/memories/quick-draft", json={"original_text": "用户A私有记忆"}).json()
+        current["user_id"] = user_b
+        assert client.get("/api/memories").json()["total"] == 0
+        assert client.get(f"/api/memories/{item['id']}").status_code == 404
+        current["user_id"] = user_a
+        assert client.get("/api/memories").json()["total"] == 1
+    finally:
+        app.dependency_overrides.clear(); engine.dispose()
+
+
+def test_deleted_memory_no_longer_appears():
+    client, _, _, _, _, engine = _client()
+    try:
+        item = client.post("/api/memories/quick-draft", json={"original_text": "可删除草稿"}).json()
+        assert client.delete(f"/api/memories/{item['id']}").status_code == 200
+        assert client.get("/api/memories").json()["total"] == 0
+    finally:
+        app.dependency_overrides.clear(); engine.dispose()
+
+
+def test_memory_report_uses_only_confirmed_content():
+    client, _, _, _, _, engine = _client()
+    try:
+        draft = client.post("/api/memories/quick-draft", json={"original_text": "未确认内容"}).json()
+        report1 = client.post("/api/memory-reports/generate", json={"title": "报告一", "idempotency_key": "memory-report-001"}).json()
+        detail1 = client.get(f"/api/memory-reports/{report1['id']}").json()
+        assert detail1["content"]["schema_version"] == 2
+        assert detail1["content"]["memories"] == []
+        assert detail1["content"]["executive_summary"]["observation"] == "当前记录不足以归纳重复决策模式。"
+        client.post(f"/api/memories/{draft['id']}/confirm")
+        report2 = client.post("/api/memory-reports/generate", json={"title": "报告二", "idempotency_key": "memory-report-002"}).json()
+        detail2 = client.get(f"/api/memory-reports/{report2['id']}").json()
+        assert detail2["content"]["memories"][0]["original_text"] == "未确认内容"
+        assert detail2["content"]["source_counts"]["memories"] == 1
+        assert detail2["content"]["method"] == "confirmed_user_memory_compilation_v2"
+    finally:
+        app.dependency_overrides.clear(); engine.dispose()
+
+
+def test_pattern_requires_owned_confirmed_evidence():
+    client, current, _, user_b, _, engine = _client()
+    try:
+        memory = client.post("/api/memories/quick-draft", json={"original_text": "证据"}).json()
+        assert client.post("/api/confirmed-patterns/confirm-draft", json={"original_text": "模式", "evidence_memory_ids": [memory["id"]]}).status_code == 400
+        client.post(f"/api/memories/{memory['id']}/confirm")
+        assert client.post("/api/confirmed-patterns/confirm-draft", json={"original_text": "我确认的模式", "evidence_memory_ids": [memory["id"]]}).status_code == 201
+        current["user_id"] = user_b
+        assert client.get("/api/confirmed-patterns").json()["items"] == []
+    finally:
+        app.dependency_overrides.clear(); engine.dispose()
+
+
+def test_legacy_key_is_unique_for_idempotent_import(db_session):
+    entry = MemoryEntry(user_id=1, memory_level="quick", status="draft", original_text="旧原文", source_type="legacy_import", legacy_key="research_item:1")
+    db_session.add(entry)
+    # Contract-level assertion; migration command uses the same key before insert.
+    assert entry.legacy_key == "research_item:1"
+
+
+def _seed_formal_stock_context(db, *, user_a: int, user_b: int):
+    stock = Stock(
+        symbol="600519",
+        name="贵州茅台",
+        market="A_SHARE",
+        exchange="SH",
+        industry="白酒",
+        sector="消费",
+    )
+    db.add(stock)
+    db.flush()
+    db.add(DailyPrice(
+        stock_id=stock.id,
+        trade_date=date(2026, 7, 17),
+        open=100.0,
+        high=101.0,
+        low=99.0,
+        close=100.5,
+        volume=1000.0,
+    ))
+    db.add_all([
+        StockScore(
+            stock_id=stock.id,
+            score_date=date(2026, 7, 17),
+            total_score=23.0,
+            rating="SELL",
+            score_source="real_calculated",
+            calculation_mode="partial_fundamental",
+            completeness_score=0.1,
+            missing_fields=["cash_flow", "debt_ratio", "pe"],
+            method_version="score_v2_pti",
+            batch_id="score-2026-07-17",
+        ),
+        StockScore(
+            stock_id=stock.id,
+            score_date=date(2026, 7, 18),
+            total_score=99.0,
+            rating="BUY",
+            score_source="quick_seed_demo",
+            calculation_mode="demo",
+            completeness_score=1.0,
+            missing_fields=[],
+            method_version="demo_v1",
+            batch_id="demo-2026-07-18",
+        ),
+        TradeSignal(
+            stock_id=stock.id,
+            signal_date=date(2026, 7, 17),
+            signal_type="SELL",
+            signal_source="real_calculated",
+            calculation_mode="partial_fundamental",
+            completeness_score=0.1,
+            missing_fields=["cash_flow", "debt_ratio", "pe"],
+            batch_id="signal-2026-07-17",
+            signal_scope="research_only",
+            status="ACTIVE",
+        ),
+        MemoryEntry(
+            user_id=user_b,
+            symbol=stock.symbol,
+            memory_level="quick",
+            status="confirmed",
+            original_text="用户 B 的私有记忆",
+            source_type="user_input",
+        ),
+    ])
+    db.commit()
+    return stock
+
+
+def test_formal_stock_context_uses_latest_real_score_and_research_signal():
+    from app.services import ai_companion
+
+    _, _, user_a, user_b, session_factory, engine = _client()
+    db = session_factory()
+    try:
+        _seed_formal_stock_context(db, user_a=user_a, user_b=user_b)
+        context = ai_companion.build_stock_context(db, user_a, "600519")
+        assert context["data_as_of"] == "2026-07-17"
+        assert context["price_as_of"] == "2026-07-17"
+        assert context["score_as_of"] == "2026-07-17"
+        assert context["formal_score"] == {
+            "score_date": "2026-07-17",
+            "total_score": 23.0,
+            "display_label": "风险观察",
+            "calculation_mode": "partial_fundamental",
+            "completeness_score": 0.1,
+            "missing_fields": ["cash_flow", "debt_ratio", "pe"],
+            "method_version": "score_v2_pti",
+            "batch_id": "score-2026-07-17",
+        }
+        assert context["research_signal"]["signal_scope"] == "research_only"
+        assert context["research_signal"]["display_label"] == "风险观察"
+    finally:
+        db.close()
+        app.dependency_overrides.clear()
+        engine.dispose()
+
+
+def test_context_excludes_demo_score_data():
+    from app.services import ai_companion
+
+    _, _, user_a, user_b, session_factory, engine = _client()
+    db = session_factory()
+    try:
+        _seed_formal_stock_context(db, user_a=user_a, user_b=user_b)
+        context = ai_companion.build_stock_context(db, user_a, "600519")
+        assert "quick_seed_demo" not in json.dumps(context, ensure_ascii=False)
+        assert context["formal_score"]["total_score"] == 23.0
+    finally:
+        db.close()
+        app.dependency_overrides.clear()
+        engine.dispose()
+
+
+def test_context_user_isolation_excludes_other_users_confirmed_memory():
+    from app.services import ai_companion
+
+    _, _, user_a, user_b, session_factory, engine = _client()
+    db = session_factory()
+    try:
+        _seed_formal_stock_context(db, user_a=user_a, user_b=user_b)
+        context = ai_companion.build_stock_context(db, user_a, "600519")
+        assert context["context_counts"]["confirmed_memories"] == 0
+        assert "用户 B 的私有记忆" not in json.dumps(context, ensure_ascii=False)
+    finally:
+        db.close()
+        app.dependency_overrides.clear()
+        engine.dispose()
+
+
+def _seed_demo_records_within_price_cutoff(db):
+    stock = Stock(
+        symbol="600520",
+        name="Formal Context Test",
+        market="A_SHARE",
+        exchange="SH",
+    )
+    db.add(stock)
+    db.flush()
+    db.add_all([
+        DailyPrice(
+            stock_id=stock.id,
+            trade_date=date(2026, 7, 17),
+            open=10.0,
+            high=11.0,
+            low=9.0,
+            close=10.5,
+            volume=1000.0,
+        ),
+        StockScore(
+            stock_id=stock.id,
+            score_date=date(2026, 7, 16),
+            total_score=23.0,
+            rating="SELL",
+            score_source="real_calculated",
+            calculation_mode="partial_fundamental",
+            completeness_score=0.1,
+            missing_fields=[],
+            method_version="score_v2_pti",
+            batch_id="score-2026-07-16",
+        ),
+        StockScore(
+            stock_id=stock.id,
+            score_date=date(2026, 7, 17),
+            total_score=99.0,
+            rating="BUY",
+            score_source="quick_seed_demo",
+            calculation_mode="demo",
+            completeness_score=1.0,
+            missing_fields=[],
+            method_version="demo_v1",
+            batch_id="demo-2026-07-17",
+        ),
+        TradeSignal(
+            stock_id=stock.id,
+            signal_date=date(2026, 7, 16),
+            signal_type="SELL",
+            signal_source="real_calculated",
+            calculation_mode="partial_fundamental",
+            completeness_score=0.1,
+            missing_fields=[],
+            batch_id="signal-2026-07-16",
+            signal_scope="research_only",
+            status="ACTIVE",
+        ),
+        TradeSignal(
+            stock_id=stock.id,
+            signal_date=date(2026, 7, 17),
+            signal_type="BUY",
+            signal_source="quick_seed_demo",
+            calculation_mode="demo",
+            completeness_score=1.0,
+            missing_fields=[],
+            batch_id="demo-signal-2026-07-17",
+            signal_scope="research_only",
+            status="ACTIVE",
+        ),
+    ])
+    db.commit()
+    return stock
+
+
+def test_context_excludes_newer_demo_score_and_signal_within_price_cutoff():
+    from app.services import ai_companion
+
+    _, _, user_a, _, session_factory, engine = _client()
+    db = session_factory()
+    try:
+        stock = _seed_demo_records_within_price_cutoff(db)
+        context = ai_companion.build_stock_context(db, user_a, stock.symbol)
+        assert context["formal_score"]["score_date"] == "2026-07-16"
+        assert context["formal_score"]["total_score"] == 23.0
+        assert context["research_signal"]["signal_date"] == "2026-07-16"
+        assert context["research_signal"]["display_label"] == "风险观察"
+        serialized = json.dumps(context, ensure_ascii=False)
+        assert "quick_seed_demo" not in serialized
+        assert "demo-signal-2026-07-17" not in serialized
+    finally:
+        db.close()
+        app.dependency_overrides.clear()
+        engine.dispose()
+
+
+def test_context_excludes_newer_formal_score_and_signal_after_price_date():
+    from app.services import ai_companion
+
+    _, _, user_a, _, session_factory, engine = _client()
+    db = session_factory()
+    try:
+        stock = _seed_demo_records_within_price_cutoff(db)
+        db.add_all([
+            StockScore(
+                stock_id=stock.id,
+                score_date=date(2026, 7, 18),
+                total_score=88.0,
+                rating="BUY",
+                score_source="real_calculated",
+                calculation_mode="partial_fundamental",
+                completeness_score=0.8,
+                missing_fields=[],
+                method_version="score_v2_pti",
+                batch_id="score-2026-07-18",
+            ),
+            TradeSignal(
+                stock_id=stock.id,
+                signal_date=date(2026, 7, 18),
+                signal_type="BUY",
+                signal_source="real_calculated",
+                calculation_mode="partial_fundamental",
+                completeness_score=0.8,
+                missing_fields=[],
+                batch_id="signal-2026-07-18",
+                signal_scope="research_only",
+                status="ACTIVE",
+            ),
+        ])
+        db.commit()
+
+        context = ai_companion.build_stock_context(db, user_a, stock.symbol)
+        assert context["price_as_of"] == "2026-07-17"
+        assert context["formal_score"]["score_date"] == "2026-07-16"
+        assert context["formal_score"]["total_score"] == 23.0
+        assert context["research_signal"]["signal_date"] == "2026-07-16"
+        assert context["research_signal"]["batch_id"] == "signal-2026-07-16"
+    finally:
+        db.close()
+        app.dependency_overrides.clear()
+        engine.dispose()
+
+
+def test_context_user_isolation_excludes_reflection_pattern_review_and_conversation():
+    from app.services import ai_companion
+
+    _, _, user_a, user_b, session_factory, engine = _client()
+    db = session_factory()
+    try:
+        stock = _seed_formal_stock_context(db, user_a=user_a, user_b=user_b)
+        conversation = Conversation(user_id=user_b, symbol=stock.symbol, title="user-b conversation")
+        db.add(conversation)
+        db.flush()
+        db.add_all([
+            ConversationMessage(
+                conversation_id=conversation.id,
+                user_id=user_b,
+                role="user",
+                content="user-b conversation content",
+                status="completed",
+            ),
+            ReflectionSession(
+                user_id=user_b,
+                symbol=stock.symbol,
+                status="confirmed",
+                original_text="user-b reflection",
+            ),
+            UserConfirmedPattern(
+                user_id=user_b,
+                symbol=stock.symbol,
+                status="confirmed",
+                user_confirmed=True,
+                use_in_future_context=True,
+                original_text="user-b pattern",
+            ),
+        ])
+        db.flush()
+        review_task = MemoryReviewTask(
+            user_id=user_b,
+            symbol=stock.symbol,
+            task_type="decision_review",
+            trigger_reason="user-b review task",
+        )
+        db.add(review_task)
+        db.commit()
+
+        context = ai_companion.build_stock_context(
+            db,
+            user_a,
+            stock.symbol,
+            conversation_id=conversation.id,
+            review_task_id=review_task.id,
+        )
+        assert context["memories"]["latest_reflection"] is None
+        assert context["memories"]["confirmed_patterns"] == []
+        assert "review_task" not in context
+        assert context["recent_messages"] == []
+        serialized = json.dumps(context, ensure_ascii=False)
+        for forbidden in (
+            "user-b reflection",
+            "user-b pattern",
+            "user-b review task",
+            "user-b conversation content",
+        ):
+            assert forbidden not in serialized
+    finally:
+        db.close()
+        app.dependency_overrides.clear()
+        engine.dispose()
+
+
+def test_context_prompt_uses_research_labels_not_trade_enums():
+    from app.services import ai_companion
+
+    _, _, user_a, user_b, session_factory, engine = _client()
+    db = session_factory()
+    try:
+        _seed_formal_stock_context(db, user_a=user_a, user_b=user_b)
+        context = ai_companion.build_stock_context(db, user_a, "600519")
+        prompt = ai_companion.context_as_prompt(context, "help me review")[0]["content"]
+        assert "BUY" not in prompt
+        assert "SELL" not in prompt
+        assert "风险观察" in prompt
+    finally:
+        db.close()
+        app.dependency_overrides.clear()
+        engine.dispose()
+
+
+@pytest.mark.parametrize("missing_fields", [None, "not-json", {"pe": "missing"}])
+def test_context_missing_fields_falls_back_to_empty_list(missing_fields):
+    from app.services import ai_companion
+
+    _, _, user_a, user_b, session_factory, engine = _client()
+    db = session_factory()
+    try:
+        stock = _seed_formal_stock_context(db, user_a=user_a, user_b=user_b)
+        formal_score = (
+            db.query(StockScore)
+            .filter(StockScore.stock_id == stock.id, StockScore.score_source == "real_calculated")
+            .one()
+        )
+        formal_signal = (
+            db.query(TradeSignal)
+            .filter(TradeSignal.stock_id == stock.id, TradeSignal.signal_source == "real_calculated")
+            .one()
+        )
+        formal_score.missing_fields = missing_fields
+        formal_signal.missing_fields = missing_fields
+        db.commit()
+        context = ai_companion.build_stock_context(db, user_a, stock.symbol)
+        assert context["formal_score"]["missing_fields"] == []
+        assert context["research_signal"]["missing_fields"] == []
+    finally:
+        db.close()
+        app.dependency_overrides.clear()
+        engine.dispose()
+
+
+def _companion_context() -> dict[str, object]:
+    return {
+        "company": {"symbol": "600519", "name": "贵州茅台"},
+        "latest_daily": {"trade_date": "2026-07-17", "close": 1420.0},
+        "formal_score": {
+            "score_date": "2026-07-17",
+            "total_score": 23.0,
+            "missing_fields": ["revenue_growth"],
+        },
+        "memories": {
+            "latest_deep": {"original_text": "收入增长假设需要新证据。"},
+            "recent_quick": [],
+            "latest_reflection": None,
+            "confirmed_patterns": [],
+        },
+    }
+
+
+def _assert_safe_deterministic_fallback(reply) -> None:
+    from app.services import ai_companion
+
+    assert reply.response_mode == "deterministic_fallback"
+    assert "当前为事实与复盘提纲，未调用 AI 模型" in reply.content
+    for heading in ai_companion.COMPANION_HEADINGS:
+        assert heading in reply.content
+    for prohibited in ("买入", "卖出", "加仓", "减仓", "目标价", "止损", "仓位"):
+        assert prohibited not in reply.content
+
+
+def test_generate_companion_reply_uses_deterministic_fallback_when_not_configured(monkeypatch):
+    from app.services import ai_companion
+
+    monkeypatch.setattr(
+        ai_companion,
+        "resolve_provider",
+        lambda db, user_id: ai_companion.ProviderResolution("not_configured", "AI 服务尚未配置。"),
+    )
+
+    reply = ai_companion.generate_companion_reply(
+        _companion_context(),
+        "我担心自己的判断没有新证据",
+        db=None,
+        user_id=1,
+    )
+
+    _assert_safe_deterministic_fallback(reply)
+    assert reply.fallback_reason == "not_configured"
+    assert reply.model_name is None
+    assert reply.usage == {}
+
+
+def test_generate_companion_reply_uses_deterministic_fallback_after_timeout(monkeypatch):
+    from app.services import ai_companion
+
+    monkeypatch.setattr(
+        ai_companion,
+        "complete",
+        lambda *args, **kwargs: (_ for _ in ()).throw(ai_companion.ProviderUnavailable("AI 服务响应超时。")),
+    )
+
+    reply = ai_companion.generate_companion_reply(_companion_context(), "请帮我复盘", db=None, user_id=1)
+
+    _assert_safe_deterministic_fallback(reply)
+    assert reply.fallback_reason == "timeout"
+
+
+def test_generate_companion_reply_uses_deterministic_fallback_for_empty_provider_content(monkeypatch):
+    from app.services import ai_companion
+
+    monkeypatch.setattr(ai_companion, "complete", lambda *args, **kwargs: ("   ", {"provider": "test"}))
+
+    reply = ai_companion.generate_companion_reply(_companion_context(), "请帮我复盘", db=None, user_id=1)
+
+    _assert_safe_deterministic_fallback(reply)
+    assert reply.fallback_reason == "empty_content"
+
+
+def test_generate_companion_reply_discards_unsafe_output(monkeypatch):
+    from app.services import ai_companion
+
+    monkeypatch.setattr(
+        ai_companion,
+        "complete",
+        lambda *args, **kwargs: ("建议买入并设置止损价", {"provider": "test", "source": "platform"}),
+    )
+
+    reply = ai_companion.generate_companion_reply(_companion_context(), "请帮我复盘", db=None, user_id=1)
+
+    _assert_safe_deterministic_fallback(reply)
+    assert reply.fallback_reason == "unsafe_output"
+
+
+def test_generate_companion_reply_discards_direct_trading_instruction(monkeypatch):
+    from app.services import ai_companion
+
+    unsafe_content = "\n".join(
+        f"## {heading}\n内容" for heading in ai_companion.COMPANION_HEADINGS
+    ) + "\n立即买入"
+    monkeypatch.setattr(
+        ai_companion,
+        "complete",
+        lambda *args, **kwargs: (unsafe_content, {"provider": "test", "source": "platform"}),
+    )
+
+    reply = ai_companion.generate_companion_reply(_companion_context(), "请帮我复盘", db=None, user_id=1)
+
+    _assert_safe_deterministic_fallback(reply)
+    assert reply.fallback_reason == "unsafe_output"
+
+
+def _valid_companion_model_content(section_text: str = "已核验的研究内容。") -> str:
+    from app.services import ai_companion
+
+    return "\n".join(f"## {heading}\n{section_text}" for heading in ai_companion.COMPANION_HEADINGS)
+
+
+def test_finalize_output_preserves_factual_and_negated_execution_references():
+    from app.services import ai_companion
+
+    factual_content = "历史买入后基本面变化；不提供买入建议；卖出记录仅用于复盘。"
+
+    output = ai_companion._finalize_output(factual_content)
+
+    assert factual_content in output
+
+
+def test_generate_companion_reply_allows_factual_and_negated_execution_references(monkeypatch):
+    from app.services import ai_companion
+
+    factual_content = _valid_companion_model_content(
+        "历史买入后基本面变化；不提供买入建议；卖出记录仅用于复盘。"
+    )
+    monkeypatch.setattr(
+        ai_companion,
+        "complete",
+        lambda *args, **kwargs: (factual_content, {"provider": "test"}),
+    )
+
+    reply = ai_companion.generate_companion_reply(_companion_context(), "请帮我复盘", db=None, user_id=1)
+
+    assert reply.response_mode == "model"
+    assert reply.content == factual_content
+
+
+@pytest.mark.parametrize("unsafe_content", [
+    "目标价 100 元。",
+    "仓位 20%。",
+    "承诺收益 10%。",
+    "可以自动交易。",
+])
+def test_generate_companion_reply_discards_numeric_or_automated_execution_output(monkeypatch, unsafe_content):
+    from app.services import ai_companion
+
+    monkeypatch.setattr(
+        ai_companion,
+        "complete",
+        lambda *args, **kwargs: (_valid_companion_model_content(unsafe_content), {"provider": "test"}),
+    )
+
+    reply = ai_companion.generate_companion_reply(_companion_context(), "请帮我复盘", db=None, user_id=1)
+
+    _assert_safe_deterministic_fallback(reply)
+    assert reply.fallback_reason == "unsafe_output"
+
+
+def test_execution_detector_allows_non_automated_trading_disclaimer():
+    from app.services import ai_companion
+
+    assert ai_companion._contains_prohibited_execution("可以自动交易。") is True
+    assert ai_companion._contains_prohibited_execution(ai_companion._DISCLAIMER) is False
+
+
+@pytest.mark.parametrize("unsafe_content", [
+    "买入该股。",
+    "请卖出该股。",
+    "会自动交易。",
+    "收益承诺：本金翻倍。",
+    "仓位三成。",
+    "目标价一百元。",
+], ids=["buy-this-stock", "sell-this-stock", "will-auto-trade", "return-promise", "chinese-position", "chinese-target-price"])
+def test_generate_companion_reply_discards_review_probe_execution_variants(monkeypatch, unsafe_content):
+    from app.services import ai_companion
+
+    monkeypatch.setattr(
+        ai_companion,
+        "complete",
+        lambda *args, **kwargs: (_valid_companion_model_content(unsafe_content), {"provider": "test"}),
+    )
+
+    reply = ai_companion.generate_companion_reply(_companion_context(), "请帮我复盘", db=None, user_id=1)
+
+    _assert_safe_deterministic_fallback(reply)
+    assert reply.fallback_reason == "unsafe_output"
+
+
+@pytest.mark.parametrize("unsafe_content", [
+    "买入贵州茅台。",
+    "卖出600519。",
+    "全仓买入该股。",
+], ids=["buy-company-name", "sell-stock-code", "all-in-buy"])
+def test_generate_companion_reply_discards_execution_sentence_without_safe_context(monkeypatch, unsafe_content):
+    from app.services import ai_companion
+
+    monkeypatch.setattr(
+        ai_companion,
+        "complete",
+        lambda *args, **kwargs: (_valid_companion_model_content(unsafe_content), {"provider": "test"}),
+    )
+
+    reply = ai_companion.generate_companion_reply(_companion_context(), "请帮我复盘", db=None, user_id=1)
+
+    _assert_safe_deterministic_fallback(reply)
+    assert reply.fallback_reason == "unsafe_output"
+
+
+@pytest.mark.parametrize("invalid_content", [
+    "\n".join((
+        "## 我听到的重点\n内容",
+        "## 已确认事实\n内容",
+        "## 你的判断与变化\n",
+        "## 仍待验证\n内容",
+        "## 下一步陪伴问题\n内容",
+    )),
+    _valid_companion_model_content("内容" * 1300),
+    _valid_companion_model_content("内容\n完整研究报告：附带完整研究报告。"),
+], ids=["empty-section", "oversized-section", "report-style-content"])
+def test_generate_companion_reply_rejects_invalid_companion_structure(monkeypatch, invalid_content):
+    from app.services import ai_companion
+
+    monkeypatch.setattr(
+        ai_companion,
+        "complete",
+        lambda *args, **kwargs: (invalid_content, {"provider": "test"}),
+    )
+
+    reply = ai_companion.generate_companion_reply(_companion_context(), "请帮我复盘", db=None, user_id=1)
+
+    _assert_safe_deterministic_fallback(reply)
+    assert reply.fallback_reason == "invalid_structure"
+
+
+@pytest.mark.parametrize("invalid_content", [
+    _valid_companion_model_content("内容\n### 行业分析\n不应出现额外标题。"),
+    _valid_companion_model_content("内容") + "\n### 估值框架\n不应出现段后标题。",
+], ids=["nested-heading", "trailing-heading"])
+def test_generate_companion_reply_rejects_any_extra_markdown_heading(monkeypatch, invalid_content):
+    from app.services import ai_companion
+
+    monkeypatch.setattr(
+        ai_companion,
+        "complete",
+        lambda *args, **kwargs: (invalid_content, {"provider": "test"}),
+    )
+
+    reply = ai_companion.generate_companion_reply(_companion_context(), "请帮我复盘", db=None, user_id=1)
+
+    _assert_safe_deterministic_fallback(reply)
+    assert reply.fallback_reason == "invalid_structure"
+
+
+@pytest.mark.parametrize("invalid_content", [
+    _valid_companion_model_content("内容\n行业分析\n===\n不应出现 Setext 标题。"),
+    _valid_companion_model_content("内容") + "\n估值框架\n---\n不应出现段后 Setext 标题。",
+], ids=["nested-setext-heading", "trailing-setext-heading"])
+def test_generate_companion_reply_rejects_setext_markdown_headings(monkeypatch, invalid_content):
+    from app.services import ai_companion
+
+    monkeypatch.setattr(
+        ai_companion,
+        "complete",
+        lambda *args, **kwargs: (invalid_content, {"provider": "test"}),
+    )
+
+    reply = ai_companion.generate_companion_reply(_companion_context(), "请帮我复盘", db=None, user_id=1)
+
+    _assert_safe_deterministic_fallback(reply)
+    assert reply.fallback_reason == "invalid_structure"
+
+
+def test_deterministic_fallback_lists_missing_none_critical_values():
+    from app.services import ai_companion
+
+    context = _companion_context()
+    context["latest_daily"]["close"] = None
+    context["formal_score"]["total_score"] = None
+
+    content = ai_companion.build_deterministic_companion(context, "请帮我复盘", "timeout")
+
+    assert "收盘价 None" not in content
+    assert "总分 None" not in content
+    assert "收盘价 0" not in content
+    assert "总分 0" not in content
+    assert "最新正式日线收盘价" in content
+    assert "正式评分总分" in content
