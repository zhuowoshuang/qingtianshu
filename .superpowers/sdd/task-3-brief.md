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

