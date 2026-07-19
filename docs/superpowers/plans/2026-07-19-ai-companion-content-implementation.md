# AI User Companion Content Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a user-companionship-first AI conversation flow that always returns sourced, date-bounded research content, with a deterministic fallback when the configured model cannot safely answer.

**Architecture:** Extend the existing bounded `build_stock_context` contract with formal score and research-signal metadata, then route both model and deterministic responses through one orchestration result. Persist fallback mode in existing `ConversationMessage.status/error_type/model_name` fields, expose compatible response metadata, and render the mode, evidence boundary, and companion prompts in the existing assistant page.

**Tech Stack:** FastAPI, SQLAlchemy, SQLite, Pydantic, requests, pytest, Next.js 16, React 18, TypeScript, Vitest, Testing Library.

## Global Constraints

- User memory, conversations, reflections, patterns, and provider settings must remain filtered by `user_id`.
- Formal stock context may use only `score_source=real_calculated`; `quick_seed_demo` must never enter the prompt.
- No prediction, target price, position sizing, buy/sell instruction, return promise, or automatic trading language.
- Missing finance and valuation fields remain missing; do not replace them with zero or model guesses.
- Deterministic fallback must clearly state that no AI model generated the response.
- Existing API paths and fields remain compatible; new fields are additive.
- No database migration is required: use existing message `status`, `error_type`, and `model_name` columns.
- Do not modify unrelated dashboard, backtest, pool, report, or QMT modules.

---

## File Map

- Modify `backend/app/services/ai_companion.py`: bounded context, prompt v3, output safety, deterministic fallback, orchestration result.
- Modify `backend/app/api/ai_memory.py`: persist and serialize model/fallback metadata without breaking existing fields.
- Modify `backend/tests/test_ai_memory_companion.py`: context, fallback, safety, isolation, idempotency, and audit contracts.
- Modify `frontend/src/lib/api.ts`: additive conversation message and send-response types.
- Modify `frontend/src/app/assistant/page.tsx`: companion starters, response-mode labels, evidence summary, fallback UX.
- Modify `frontend/src/app/assistant/__tests__/AssistantPage.test.tsx`: complete-content and fallback rendering contracts.

---

### Task 1: Formal Stock And User Context Contract

**Files:**
- Modify: `backend/app/services/ai_companion.py:1-280`
- Test: `backend/tests/test_ai_memory_companion.py`

**Interfaces:**
- Consumes: `build_stock_context(db, user_id, symbol, conversation_id, review_task_id)`.
- Produces: the same function with additive `formal_score`, `research_signal`, `context_counts`, `price_as_of`, and `score_as_of` keys.

- [ ] **Step 1: Write failing context tests**

Add tests that seed one A-share stock, a 2026-07-17 `DailyPrice`, one `real_calculated` score, one newer `quick_seed_demo` score, and a research-only signal. Assert:

```python
context = ai_companion.build_stock_context(db, user_a, "600519")
assert context["data_as_of"] == "2026-07-17"
assert context["formal_score"] == {
    "score_date": "2026-07-17",
    "total_score": 23.0,
    "display_label": "风险观察",
    "calculation_mode": "partial_fundamental",
    "completeness_score": 0.1,
    "missing_fields": ["cash_flow", "debt_ratio", "pe"],
    "method_version": "score_v2_pti",
    "batch_id": "score-2026-07-17",
}
assert context["research_signal"]["signal_scope"] == "research_only"
assert context["context_counts"]["confirmed_memories"] == 0
assert "quick_seed_demo" not in json.dumps(context, ensure_ascii=False)
```

Also seed a confirmed memory owned by user B and assert it is absent from user A's context.

- [ ] **Step 2: Run tests and verify red state**

Run:

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -k "formal_stock_context or context_excludes_demo or context_user_isolation" -q
```

Expected: failures because the new context keys do not exist.

- [ ] **Step 3: Implement bounded formal context**

Import `StockScore` and `TradeSignal`. Query the latest formal records no later than the latest price date:

```python
score = (
    db.query(StockScore)
    .filter(
        StockScore.stock_id == stock.id,
        StockScore.score_source == "real_calculated",
        StockScore.score_date <= price.trade_date,
    )
    .order_by(desc(StockScore.score_date), desc(StockScore.id))
    .first()
)
signal = (
    db.query(TradeSignal)
    .filter(
        TradeSignal.stock_id == stock.id,
        TradeSignal.signal_source == "real_calculated",
        TradeSignal.signal_date <= price.trade_date,
    )
    .order_by(desc(TradeSignal.signal_date), desc(TradeSignal.id))
    .first()
)
```

Parse `missing_fields` as a JSON list with an empty-list fallback. Store display labels through the existing research-language mapper, never raw BUY/SELL wording. Add only IDs to `context_ids` and only bounded summaries to the prompt context.

- [ ] **Step 4: Run focused tests**

Run the command from Step 2. Expected: all selected tests pass.

- [ ] **Step 5: Commit the context contract**

```powershell
git add backend/app/services/ai_companion.py backend/tests/test_ai_memory_companion.py
git commit -m "feat: add formal research context to AI companion"
```

---

### Task 2: Companion Prompt, Output Safety, And Deterministic Fallback

**Files:**
- Modify: `backend/app/services/ai_companion.py:20-440`
- Test: `backend/tests/test_ai_memory_companion.py`

**Interfaces:**
- Produces `CompanionReply(content, response_mode, fallback_reason, model_name, usage)`.
- Produces `generate_companion_reply(context, user_text, db, user_id) -> CompanionReply`.
- Produces `build_deterministic_companion(context, user_text, fallback_reason) -> str`.

- [ ] **Step 1: Write failing fallback and safety tests**

Add tests for no provider, timeout, empty provider content, and forbidden trading output. The no-provider expectation is:

```python
reply = ai_companion.generate_companion_reply(context, "我担心自己的判断没有新证据", db, user_a)
assert reply.response_mode == "deterministic_fallback"
assert reply.fallback_reason == "not_configured"
assert "当前为事实与复盘提纲，未调用 AI 模型" in reply.content
for heading in ("我听到的重点", "已确认事实", "你的判断与变化", "仍待验证", "下一步陪伴问题"):
    assert heading in reply.content
for prohibited in ("买入", "卖出", "加仓", "减仓", "目标价", "止损", "仓位"):
    assert prohibited not in reply.content
```

For a model response containing `建议买入并设置止损价`, assert the unsafe output is discarded and the deterministic fallback is returned with `fallback_reason="unsafe_output"`.

- [ ] **Step 2: Run tests and verify red state**

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -k "deterministic or unsafe_output or empty_content" -q
```

Expected: failures because orchestration and fallback functions do not exist.

- [ ] **Step 3: Implement the reply value object and five-section fallback**

Add:

```python
@dataclass(frozen=True)
class CompanionReply:
    content: str
    response_mode: str
    fallback_reason: str | None
    model_name: str | None
    usage: dict[str, Any]
```

The deterministic builder must use only `user_text`, `company`, `latest_daily`, `formal_score`, `memories`, and explicit missing fields. It must include the exact five headings and the non-model marker.

- [ ] **Step 4: Upgrade prompt and validate model output**

Set `PROMPT_VERSION = "companion_v3"`. Require all five headings in `SYSTEM_PROMPT`. Add a strict execution-language detector:

```python
PROHIBITED_EXECUTION_PATTERNS = (
    r"建议.{0,8}(买入|卖出|加仓|减仓)",
    r"(目标价|止损价|仓位).{0,12}\d",
    r"(保证|承诺).{0,8}(收益|回报)",
)
```

`generate_companion_reply` calls `complete`; provider/configuration errors, empty content, and unsafe content become deterministic fallback. It must not retry deterministic business errors.

- [ ] **Step 5: Run focused tests**

Run the command from Step 2. Expected: all selected tests pass.

- [ ] **Step 6: Commit orchestration**

```powershell
git add backend/app/services/ai_companion.py backend/tests/test_ai_memory_companion.py
git commit -m "feat: add deterministic AI companion fallback"
```

---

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
    json={"content": "帮我整理", "idempotency_key": "provider-test-001"},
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

### Task 4: Frontend Companion Content And Evidence UX

**Files:**
- Modify: `frontend/src/lib/api.ts:880-920`
- Modify: `frontend/src/app/assistant/page.tsx`
- Test: `frontend/src/app/assistant/__tests__/AssistantPage.test.tsx`

**Interfaces:**
- Extends `ConversationMessageItem` with `response_mode`, `fallback_reason`, and `data_as_of`.
- Extends context audit items with `response_mode`, `fallback_reason`, and `context_counts`.

- [ ] **Step 1: Write failing frontend tests**

Add tests that assert:

```tsx
expect(screen.getByRole("button", { name: "帮我整理我现在最担心的是什么" })).toBeVisible();
expect(screen.getByText("事实与复盘提纲")).toBeVisible();
expect(screen.getByText("未配置模型，已使用本地受控事实整理")).toBeVisible();
expect(screen.getByText("数据截至 2026-07-17")).toBeVisible();
```

Click a starter and assert it fills the textarea without automatically sending. Keep the existing failed-send input-preservation test.

- [ ] **Step 2: Run tests and verify red state**

```powershell
cd frontend
npm test -- --run src/app/assistant/__tests__/AssistantPage.test.tsx
```

Expected: companion starters and fallback metadata are absent.

- [ ] **Step 3: Add API types**

Extend types additively:

```ts
export type ConversationMessageItem = {
  id: number;
  role: "user" | "assistant";
  content: string;
  status: string;
  response_mode?: "model" | "deterministic_fallback" | null;
  fallback_reason?: string | null;
  data_as_of?: string | null;
  created_at: string | null;
};
```

Do not remove existing fields or change API paths.

- [ ] **Step 4: Implement companion-first empty and reply states**

Add four starter buttons from the design. For assistant messages show:

- `AI 陪伴` for `response_mode=model`.
- `事实与复盘提纲` for `deterministic_fallback`.
- A visible fallback reason mapped to safe Chinese copy.
- `数据截至 YYYY-MM-DD` when present.

Do not disable the textarea solely because `provider.available=false`; non-stream send must remain available because the backend can generate deterministic content. Change the placeholder to explain the fallback instead.

- [ ] **Step 5: Run frontend tests and static checks**

```powershell
cd frontend
npm test -- --run src/app/assistant/__tests__/AssistantPage.test.tsx
npm run typecheck
npm run lint
```

Expected: all commands exit 0.

- [ ] **Step 6: Commit frontend content flow**

```powershell
git add frontend/src/lib/api.ts frontend/src/app/assistant/page.tsx frontend/src/app/assistant/__tests__/AssistantPage.test.tsx
git commit -m "feat: complete user companion conversation UX"
```

---

### Task 5: Full Verification And Real Login Acceptance

**Files:**
- Modify only if verification exposes a scoped defect in files already listed.

**Interfaces:**
- Verifies the complete path: assistant page -> conversation API -> bounded context -> model/fallback -> persistence -> reload -> audit panel.

- [ ] **Step 1: Run backend verification**

```powershell
cd backend
python -m compileall app
python -m pytest tests/test_ai_memory_companion.py tests/test_api_smoke.py -k "conversation or ai or memory" -q
python -m pytest tests/test_resource_mutation_mapping.py tests/test_public_auth_security.py -q
```

Expected: exit 0 with no failed tests. Report any existing deprecation warnings.

- [ ] **Step 2: Run frontend verification**

```powershell
cd frontend
npm run lint
npm run typecheck
npm test
npm run build
```

Expected: all commands exit 0.

- [ ] **Step 3: Verify real configured-model conversation**

Using the real logged-in local site at `http://127.0.0.1:4101/assistant?symbol=600519`:

1. Send “我担心自己的判断更多来自价格波动，请帮我区分事实和假设”。
2. Confirm all five sections appear.
3. Confirm data date is 2026-07-17.
4. Confirm context audit includes company, price, formal score, user memory, and recent conversation calls actually used.
5. Confirm no target price, position, buy/sell instruction, or fabricated news appears.

- [ ] **Step 4: Verify deterministic fallback**

Temporarily use a test user with no personal/default provider or monkeypatch provider resolution in an isolated test database. Send the same question and verify:

- HTTP 200 and `fallback_completed`.
- Visible `事实与复盘提纲` label.
- Explicit non-model notice and safe fallback reason.
- Five sections, 2026-07-17 boundary, and no trading instructions.
- Reload preserves the mode and content.

Do not disable or delete the platform's production provider configuration for this check.

- [ ] **Step 5: Inspect browser runtime**

Check Console for errors, Network for duplicate sends, and verify rapid double-click does not create duplicate assistant messages. Verify 390px layout has no page-level horizontal overflow.

- [ ] **Step 6: Record final state**

Report:

- Model and fallback paths tested.
- Context sources and date boundary.
- Test/build command exit codes.
- Any warnings, skipped checks, provider cost, and remaining limitations.
- No claim of model quality beyond the tested prompts.

- [ ] **Step 7: Commit scoped verification fixes if any**

If Step 1-5 required no code changes, do not create an empty commit. Otherwise stage only the scoped files and commit:

```powershell
git add backend/app/services/ai_companion.py backend/app/api/ai_memory.py backend/tests/test_ai_memory_companion.py frontend/src/lib/api.ts frontend/src/app/assistant/page.tsx frontend/src/app/assistant/__tests__/AssistantPage.test.tsx
git commit -m "fix: close AI companion acceptance gaps"
```
