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
    "display_label": "椋庨櫓瑙傚療",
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



## Updated Implementer Report

# Task 1 Report: Formal Stock And User Context Contract

## Status

Implementation complete and verified locally. Commit not created because both allowed
source files were already untracked before this task and are absent from `HEAD` and all
visible branch history. Staging either file would commit pre-existing work outside this
task, contrary to the task constraint.

## RED Evidence

Command:

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -k "formal_stock_context or context_excludes_demo or context_user_isolation" -q
```

Result: `3 failed, 12 deselected`.

The failures were the expected missing additive contract keys:

- `price_as_of`
- `formal_score`
- `context_counts`

## GREEN Evidence

Focused command after implementation:

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -k "formal_stock_context or context_excludes_demo or context_user_isolation" -q
```

Result: `3 passed, 12 deselected`.

Final module verification:

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -q
python -m compileall app/services/ai_companion.py
```

Result: `15 passed, 1 warning`; compile succeeded. The remaining warning is the existing
Starlette `TestClient` deprecation warning for `httpx` and is unrelated to this task.

## Files Changed

- `backend/app/services/ai_companion.py`
  - Adds bounded `formal_score`, `research_signal`, `context_counts`, `price_as_of`, and
    `score_as_of` context fields.
  - Selects only `real_calculated` score and signal rows no later than the latest price.
  - Normalizes `missing_fields` with an empty-list fallback.
  - Maps raw rating and signal values to research-language labels before prompt inclusion.
  - Stores only formal score and signal IDs in `context_ids`.
- `backend/tests/test_ai_memory_companion.py`
  - Adds tests for latest formal score/signal selection, demo exclusion, and user isolation.

## Self Review

- Verified raw `BUY`/`SELL` values are not placed into the new prompt summaries.
- Verified `quick_seed_demo` is excluded by explicit source filters.
- Verified user B's confirmed memory does not appear in user A's context or count.
- A self-review run initially found an accidental removal of the existing
  `sanitize_research_text` import. It was restored before the final `15 passed` run.
- `git diff --check` completed without whitespace errors for the task changes.

## Commit

Not created. `git status --short` shows both allowed source files as `??`, `git ls-files`
does not know either path, and `git log --all -- <path>` has no baseline. A commit would
therefore contain complete pre-existing untracked files rather than only Task 1 changes.

## Concerns

- A maintainer must first establish a reviewed baseline commit for the existing
  `ai_companion.py` and `test_ai_memory_companion.py`, or explicitly authorize committing
  their complete current contents. After that, the Task 1 delta can be committed safely.
- This task intentionally does not change API routes, fallback behavior, or frontend
  presentation; those belong to later tasks in the approved implementation plan.

## Follow-up Review Evidence

The follow-up review added tests before implementation changes. All new tests passed
against the existing Task 1 implementation, so `backend/app/services/ai_companion.py`
was not changed in this follow-up.

New coverage verifies:

- A `quick_seed_demo` score dated on the latest price date cannot displace an older
  formal score, and a same-cutoff demo signal cannot displace a formal signal.
- User B's confirmed reflection, pattern, review task, and conversation message are all
  excluded when user A requests the same stock context.
- `context_as_prompt` contains research language and excludes raw `BUY` and `SELL`
  enums from the formal score and signal summaries.
- `missing_fields` values of `None`, invalid JSON text, and a non-list JSON value all
  become empty lists in both score and signal context.

Focused review command:

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -k "newer_demo or excludes_reflection or prompt_uses_research or missing_fields_falls" -q
```

Result: `6 passed, 15 deselected, 1 warning`.

Final command:

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -q
```

Result: `21 passed, 1 warning`. The warning remains the existing Starlette `TestClient`
deprecation warning for `httpx`.


## Full Service File

diff --git a/backend/app/services/ai_companion.py b/backend/app/services/ai_companion.py
new file mode 100644
index 0000000..afd1725
--- /dev/null
+++ b/backend/app/services/ai_companion.py
@@ -0,0 +1,497 @@
+"""Controlled context assembly and OpenAI-compatible companion provider."""
+from __future__ import annotations
+
+import json
+import logging
+import re
+import time
+from dataclasses import dataclass
+from datetime import date
+from typing import Any, Iterator
+from urllib.parse import urlparse
+
+import requests
+from sqlalchemy import desc
+from sqlalchemy.orm import Session
+
+from app.core.config import ApiKeyCryptoError, decrypt_api_key, settings
+from app.models.ai_memory import ConversationMessage, MemoryEntry, MemoryReviewTask, ReflectionSession, UserConfirmedPattern
+from app.models.api_config import ApiConfig, UserApiConfig
+from app.models.daily_price import DailyPrice
+from app.models.stock import Stock
+from app.models.stock_score import StockScore
+from app.models.trade_signal import TradeSignal
+from app.services.compliance import sanitize_research_text
+from app.services.data_credibility import research_display_label
+
+logger = logging.getLogger(__name__)
+PROMPT_VERSION = "companion_v2"
+SYSTEM_PROMPT = """你是清数智算的 AI 决策陪伴助手，只服务 A 股个人研究者。
+
+你的任务是帮助用户复盘已有判断，不是预测涨跌或替用户做交易决定。回答时必须：
+1. 只使用系统提供的受控上下文和用户本轮原话；缺少信息时明确写“当前没有可核验数据”。
+2. 严格区分“已知事实”“用户当时的判断”“仍待验证的问题”和“建议用户复盘的问题”。
+3. 不补写新闻、公告、财务数据、价格、收益或用户经历。
+4. 不给出买入、卖出、加减仓、目标价、止损价、仓位或收益承诺，也不声称自动交易。
+5. 用户原话不能被改写成系统事实；AI 归纳只能作为待用户确认的草稿。
+6. 使用简洁中文，优先按以下小标题输出：已知事实、判断变化、待验证事项、复盘问题。
+"""
+
+_LLM_PROVIDERS = ("deepseek", "openai", "custom_llm", "llm")
+_MODEL_PATTERN = re.compile(r"^[A-Za-z0-9._:/-]{1,120}$")
+_DISCLAIMER = "以上内容仅用于复盘与研究整理，不构成投资建议，也不会自动交易。"
+_TRANSIENT_PROVIDER_STATUSES = {502, 503, 504}
+
+
+class ProviderUnavailable(RuntimeError):
+    """Raised when no safe, callable provider configuration is available."""
+
+
+@dataclass(frozen=True)
+class ResolvedProvider:
+    provider: str
+    source: str
+    source_label: str
+    base_url: str
+    api_key: str
+    model: str
+    temperature: float
+    max_tokens: int
+
+
+@dataclass(frozen=True)
+class ProviderResolution:
+    status: str
+    message: str | None
+    config: ResolvedProvider | None = None
+
+
+def _safe_json(value: str | None) -> Any:
+    if not value:
+        return None
+    try:
+        return json.loads(value)
+    except json.JSONDecodeError:
+        return None
+
+
+def _valid_base_url(value: str | None) -> bool:
+    if not value:
+        return False
+    parsed = urlparse(value)
+    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
+        return False
+    if settings.APP_ENV == "production" and parsed.scheme != "https":
+        return False
+    return True
+
+
+def _coerce_provider(
+    *, provider: str, source: str, source_label: str, base_url: str | None,
+    encrypted_key: str | None = None, plain_key: str | None = None,
+    model: str | None, extra: dict[str, Any] | None = None,
+) -> ProviderResolution:
+    if not _valid_base_url(base_url) or not model or not _MODEL_PATTERN.fullmatch(model):
+        return ProviderResolution(
+            "config_incomplete",
+            f"{source_label}不完整：请检查 Base URL 和模型名称。",
+        )
+    if not plain_key and not encrypted_key:
+        return ProviderResolution("config_incomplete", f"{source_label}缺少 API Key。")
+    if encrypted_key:
+        try:
+            plain_key = decrypt_api_key(encrypted_key)
+        except ApiKeyCryptoError:
+            return ProviderResolution(
+                "key_unreadable",
+                f"{source_label}中的 API Key 无法解密，请重新保存该 Key。",
+            )
+    params = extra or {}
+    try:
+        temperature = min(max(float(params.get("temperature", 0.2)), 0.0), 1.0)
+    except (TypeError, ValueError):
+        temperature = 0.2
+    try:
+        max_tokens = min(max(int(params.get("max_tokens", settings.AI_MAX_OUTPUT_TOKENS)), 128), 4000)
+    except (TypeError, ValueError):
+        max_tokens = settings.AI_MAX_OUTPUT_TOKENS
+    return ProviderResolution(
+        "ready",
+        None,
+        ResolvedProvider(
+            provider=provider,
+            source=source,
+            source_label=source_label,
+            base_url=str(base_url).rstrip("/"),
+            api_key=str(plain_key),
+            model=str(model),
+            temperature=temperature,
+            max_tokens=max_tokens,
+        ),
+    )
+
+
+def resolve_provider(db: Session | None = None, user_id: int | None = None) -> ProviderResolution:
+    """Resolve one provider without crossing user ownership boundaries.
+
+    Precedence is explicit environment configuration, then the current user's
+    default configuration, then the platform configuration. A broken explicit
+    layer is reported instead of silently charging a different provider.
+    """
+    env_values = (settings.AI_API_BASE_URL, settings.AI_API_KEY, settings.AI_MODEL)
+    if any(env_values):
+        if not all(env_values):
+            return ProviderResolution("config_incomplete", "环境变量 AI 配置不完整，请同时配置 URL、Key 和模型。")
+        return _coerce_provider(
+            provider="environment", source="environment", source_label="环境变量 AI 配置",
+            base_url=settings.AI_API_BASE_URL, plain_key=settings.AI_API_KEY,
+            model=settings.AI_MODEL, extra={"max_tokens": settings.AI_MAX_OUTPUT_TOKENS, "temperature": 0.2},
+        )
+
+    if db is not None and user_id is not None:
+        user_config = (
+            db.query(UserApiConfig)
+            .filter(
+                UserApiConfig.owner_user_id == user_id,
+                UserApiConfig.is_default.is_(True),
+                UserApiConfig.status == "active",
+            )
+            .order_by(desc(UserApiConfig.updated_at), desc(UserApiConfig.id))
+            .first()
+        )
+        if user_config:
+            return _coerce_provider(
+                provider=user_config.provider,
+                source="user_default",
+                source_label="个人默认 AI 配置",
+                base_url=user_config.base_url,
+                encrypted_key=user_config.api_key,
+                model=user_config.model_name,
+            )
+
+    if db is not None:
+        platform_config = None
+        for provider_name in _LLM_PROVIDERS:
+            platform_config = (
+                db.query(ApiConfig)
+                .filter(ApiConfig.provider == provider_name, ApiConfig.is_enabled.is_(True))
+                .first()
+            )
+            if platform_config:
+                break
+        if platform_config:
+            extra = _safe_json(platform_config.config_json)
+            extra = extra if isinstance(extra, dict) else {}
+            return _coerce_provider(
+                provider=platform_config.provider,
+                source="platform",
+                source_label="平台 AI 配置",
+                base_url=platform_config.base_url,
+                encrypted_key=platform_config.api_key,
+                model=extra.get("model"),
+                extra=extra,
+            )
+
+    return ProviderResolution("not_configured", "AI 服务尚未配置，请先在设置中心保存可用的默认模型配置。")
+
+
+def provider_status(db: Session | None = None, user_id: int | None = None) -> dict[str, Any]:
+    resolution = resolve_provider(db, user_id)
+    config = resolution.config
+    host = None
+    if config:
+        parsed = urlparse(config.base_url)
+        host = parsed.netloc + (parsed.path.rstrip("/") or "")
+    return {
+        "available": resolution.status == "ready",
+        "status": resolution.status,
+        "model": config.model if config else None,
+        "provider": config.provider if config else None,
+        "source": config.source if config else None,
+        "source_label": config.source_label if config else None,
+        "base_url_host": host,
+        "stream_enabled": bool(settings.AI_STREAM_ENABLED),
+        "message": resolution.message,
+    }
+
+
+def _missing_fields_list(value: Any) -> list[str]:
+    """Normalize legacy JSON strings and ORM JSON values without inventing fields."""
+    if isinstance(value, str):
+        value = _safe_json(value)
+    if not isinstance(value, list):
+        return []
+    return [field for field in value if isinstance(field, str)]
+
+
+def build_stock_context(db: Session, user_id: int, symbol: str | None, conversation_id: int | None = None, review_task_id: int | None = None) -> dict[str, Any]:
+    """Assemble only bounded, user-scoped, auditable context."""
+    context: dict[str, Any] = {
+        "symbol": symbol,
+        "data_as_of": None,
+        "price_as_of": None,
+        "score_as_of": None,
+        "formal_score": None,
+        "research_signal": None,
+        "context_counts": {
+            "confirmed_memories": 0,
+            "confirmed_patterns": 0,
+            "recent_messages": 0,
+        },
+        "context_ids": {},
+        "tool_calls": [],
+    }
+    if symbol:
+        stock = db.query(Stock).filter(Stock.symbol == symbol, Stock.market == "A_SHARE").first()
+        if stock:
+            context["company"] = {"symbol": stock.symbol, "name": stock.name, "industry": stock.industry, "sector": stock.sector, "exchange": stock.exchange}
+            context["context_ids"]["stock_id"] = stock.id
+            context["tool_calls"].append("company_profile")
+            price = db.query(DailyPrice).filter(DailyPrice.stock_id == stock.id, DailyPrice.trade_date < date.today()).order_by(desc(DailyPrice.trade_date), desc(DailyPrice.id)).first()
+            if price:
+                context["latest_daily"] = {"trade_date": price.trade_date.isoformat(), "open": price.open, "high": price.high, "low": price.low, "close": price.close, "volume": price.volume, "turnover": price.turnover}
+                context["data_as_of"] = price.trade_date.isoformat()
+                context["price_as_of"] = price.trade_date.isoformat()
+                context["context_ids"]["daily_price_id"] = price.id
+                context["tool_calls"].append("latest_stock_daily")
+                score = (
+                    db.query(StockScore)
+                    .filter(
+                        StockScore.stock_id == stock.id,
+                        StockScore.score_source == "real_calculated",
+                        StockScore.score_date <= price.trade_date,
+                    )
+                    .order_by(desc(StockScore.score_date), desc(StockScore.id))
+                    .first()
+                )
+                if score:
+                    context["formal_score"] = {
+                        "score_date": score.score_date.isoformat(),
+                        "total_score": score.total_score,
+                        "display_label": research_display_label(score.rating),
+                        "calculation_mode": score.calculation_mode,
+                        "completeness_score": score.completeness_score,
+                        "missing_fields": _missing_fields_list(score.missing_fields),
+                        "method_version": score.method_version,
+                        "batch_id": score.batch_id,
+                    }
+                    context["score_as_of"] = score.score_date.isoformat()
+                    context["context_ids"]["formal_score_id"] = score.id
+                    context["tool_calls"].append("formal_stock_score")
+                signal = (
+                    db.query(TradeSignal)
+                    .filter(
+                        TradeSignal.stock_id == stock.id,
+                        TradeSignal.signal_source == "real_calculated",
+                        TradeSignal.signal_date <= price.trade_date,
+                    )
+                    .order_by(desc(TradeSignal.signal_date), desc(TradeSignal.id))
+                    .first()
+                )
+                if signal:
+                    context["research_signal"] = {
+                        "signal_date": signal.signal_date.isoformat(),
+                        "display_label": research_display_label(signal.signal_type),
+                        "signal_scope": "research_only",
+                        "calculation_mode": signal.calculation_mode,
+                        "completeness_score": signal.completeness_score,
+                        "missing_fields": _missing_fields_list(signal.missing_fields),
+                        "batch_id": signal.batch_id,
+                    }
+                    context["context_ids"]["research_signal_id"] = signal.id
+                    context["tool_calls"].append("formal_research_signal")
+        deep = db.query(MemoryEntry).filter(MemoryEntry.user_id == user_id, MemoryEntry.symbol == symbol, MemoryEntry.memory_level == "deep", MemoryEntry.status == "confirmed", MemoryEntry.deleted_at.is_(None)).order_by(desc(MemoryEntry.created_at)).first()
+        quick = db.query(MemoryEntry).filter(MemoryEntry.user_id == user_id, MemoryEntry.symbol == symbol, MemoryEntry.memory_level == "quick", MemoryEntry.status == "confirmed", MemoryEntry.deleted_at.is_(None)).order_by(desc(MemoryEntry.created_at)).limit(5).all()
+        reflection = db.query(ReflectionSession).filter(ReflectionSession.user_id == user_id, ReflectionSession.symbol == symbol, ReflectionSession.status == "confirmed", ReflectionSession.deleted_at.is_(None)).order_by(desc(ReflectionSession.created_at)).first()
+        patterns = db.query(UserConfirmedPattern).filter(UserConfirmedPattern.user_id == user_id, UserConfirmedPattern.status == "confirmed", UserConfirmedPattern.user_confirmed.is_(True), UserConfirmedPattern.use_in_future_context.is_(True), UserConfirmedPattern.deleted_at.is_(None)).filter((UserConfirmedPattern.symbol == symbol) | (UserConfirmedPattern.symbol.is_(None))).order_by(desc(UserConfirmedPattern.created_at)).limit(5).all()
+        context["memories"] = {
+            "latest_deep": ({"id": deep.id, "original_text": deep.original_text, "ai_summary": deep.ai_summary} if deep else None),
+            "recent_quick": [{"id": x.id, "original_text": x.original_text, "ai_summary": x.ai_summary} for x in quick],
+            "latest_reflection": ({"id": reflection.id, "original_text": reflection.original_text, "ai_summary": reflection.ai_summary} if reflection else None),
+            "confirmed_patterns": [{"id": x.id, "original_text": x.original_text, "ai_summary": x.ai_summary} for x in patterns],
+        }
+        context["context_counts"]["confirmed_memories"] = len(quick) + int(deep is not None)
+        context["context_counts"]["confirmed_patterns"] = len(patterns)
+        context["context_ids"].update({"memory_ids": [x.id for x in quick] + ([deep.id] if deep else []), "reflection_id": reflection.id if reflection else None, "pattern_ids": [x.id for x in patterns]})
+        context["tool_calls"].extend(["user_stock_memories", "latest_reflection", "confirmed_patterns"])
+    if review_task_id:
+        task = db.query(MemoryReviewTask).filter(MemoryReviewTask.id == review_task_id, MemoryReviewTask.user_id == user_id, MemoryReviewTask.archived_at.is_(None)).first()
+        if task:
+            source = None
+            if task.source_memory_id:
+                source = db.query(MemoryEntry).filter(MemoryEntry.id == task.source_memory_id, MemoryEntry.user_id == user_id, MemoryEntry.deleted_at.is_(None)).first()
+            context["review_task"] = {
+                "id": task.id, "task_type": task.task_type, "trigger_reason": task.trigger_reason,
+                "due_at": task.due_at.isoformat() if task.due_at else None,
+                "source_memory": ({"id": source.id, "original_text": source.original_text, "expectation": source.expectation, "main_concern": source.main_concern, "validation_question": source.validation_question} if source else None),
+            }
+            context["context_ids"]["review_task_id"] = task.id
+            context["tool_calls"].append("memory_review_task")
+    if conversation_id:
+        recent = db.query(ConversationMessage).filter(ConversationMessage.user_id == user_id, ConversationMessage.conversation_id == conversation_id, ConversationMessage.status == "completed").order_by(desc(ConversationMessage.created_at)).limit(8).all()
+        context["recent_messages"] = [{"id": x.id, "role": x.role, "content": x.content} for x in reversed(recent)]
+        context["context_counts"]["recent_messages"] = len(recent)
+        context["context_ids"]["message_ids"] = [x.id for x in recent]
+        context["tool_calls"].append("recent_conversation")
+    return context
+
+
+def _completion_url(base_url: str) -> str:
+    base = base_url.rstrip("/")
+    return base if base.endswith("/chat/completions") else f"{base}/chat/completions"
+
+
+def _provider_session() -> requests.Session:
+    """Build an isolated provider client with an explicit proxy policy."""
+    session = requests.Session()
+    session.trust_env = bool(settings.AI_USE_SYSTEM_PROXY)
+    return session
+
+
+def _provider_error(response: requests.Response) -> str:
+    if response.status_code in {401, 403}:
+        return "AI 服务鉴权失败，请在设置中心更新 API Key。"
+    if response.status_code == 429:
+        return "AI 服务请求过于频繁，请稍后重试。"
+    if response.status_code >= 500:
+        return "AI 服务提供方暂时不可用，请稍后重试。"
+    return f"AI 服务请求失败（HTTP {response.status_code}）。"
+
+
+def _post_completion_with_transient_retry(
+    session: requests.Session,
+    config: ResolvedProvider,
+    payload: dict[str, Any],
+) -> requests.Response:
+    """Retry one gateway-level transient failure without retrying auth or quota errors."""
+    for attempt in range(1, 3):
+        response = session.post(
+            _completion_url(config.base_url),
+            headers={"Authorization": f"Bearer {config.api_key}", "Content-Type": "application/json"},
+            json=payload,
+            timeout=settings.AI_TIMEOUT_SECONDS,
+        )
+        if response.status_code not in _TRANSIENT_PROVIDER_STATUSES or attempt == 2:
+            return response
+        logger.warning(
+            "AI provider transient gateway failure provider=%s source=%s status=%s attempt=%s",
+            config.provider,
+            config.source,
+            response.status_code,
+            attempt,
+        )
+        time.sleep(0.25)
+    raise AssertionError("unreachable")
+
+
+def _finalize_output(value: Any) -> str:
+    content = sanitize_research_text(str(value or ""))
+    if not content:
+        raise ProviderUnavailable("AI 服务返回了空内容，本次回复未保存。")
+    # Avoid double-disclaimer: the model may already include a disclaimer line
+    # that uses slightly different wording (e.g. "不构成研究结论"). We only
+    # append the system disclaimer when no compliance phrase is present.
+    if not any(
+        phrase in content
+        for phrase in ("不构成投资建议", "不构成研究结论", "不构成任何投资", "不构成交易建议")
+    ):
+        content = f"{content}\n\n{_DISCLAIMER}"
+    return content
+
+
+def complete(messages: list[dict[str, str]], db: Session | None = None, user_id: int | None = None) -> tuple[str, dict[str, Any]]:
+    resolution = resolve_provider(db, user_id)
+    config = resolution.config
+    if not config:
+        raise ProviderUnavailable(resolution.message or "AI 服务不可用。")
+    payload = {
+        "model": config.model,
+        "messages": [{"role": "system", "content": SYSTEM_PROMPT}, *messages],
+        "temperature": min(config.temperature, 0.3),
+        "max_tokens": min(config.max_tokens, settings.AI_MAX_OUTPUT_TOKENS),
+        "stream": False,
+    }
+    started = time.monotonic()
+    session = _provider_session()
+    try:
+        response = _post_completion_with_transient_retry(session, config, payload)
+        if response.status_code >= 400:
+            raise ProviderUnavailable(_provider_error(response))
+        body = response.json()
+        message = body["choices"][0]["message"]
+        content = _finalize_output(message.get("content") or message.get("reasoning_content") or "")
+        usage = body.get("usage") or {}
+        return content, {
+            "input_tokens": usage.get("prompt_tokens"),
+            "output_tokens": usage.get("completion_tokens"),
+            "provider": config.provider,
+            "source": config.source,
+            "latency_ms": int((time.monotonic() - started) * 1000),
+        }
+    except ProviderUnavailable:
+        raise
+    except requests.Timeout as exc:
+        logger.warning("AI provider timed out provider=%s source=%s", config.provider, config.source)
+        raise ProviderUnavailable("AI 服务响应超时，本次回复未保存，请重试。") from exc
+    except (requests.RequestException, KeyError, ValueError, TypeError) as exc:
+        logger.warning("AI provider call failed provider=%s source=%s type=%s", config.provider, config.source, type(exc).__name__)
+        raise ProviderUnavailable("AI 服务返回异常，本次回复未保存，请稍后重试。") from exc
+    finally:
+        session.close()
+
+
+def stream_complete(messages: list[dict[str, str]], db: Session | None = None, user_id: int | None = None) -> Iterator[str]:
+    """Yield text deltas from an OpenAI-compatible SSE response."""
+    resolution = resolve_provider(db, user_id)
+    config = resolution.config
+    if not config:
+        raise ProviderUnavailable(resolution.message or "AI 服务不可用。")
+    payload = {
+        "model": config.model,
+        "messages": [{"role": "system", "content": SYSTEM_PROMPT}, *messages],
+        "temperature": min(config.temperature, 0.3),
+        "max_tokens": min(config.max_tokens, settings.AI_MAX_OUTPUT_TOKENS),
+        "stream": True,
+    }
+    session = _provider_session()
+    try:
+        with session.post(
+            _completion_url(config.base_url),
+            headers={"Authorization": f"Bearer {config.api_key}", "Content-Type": "application/json"},
+            json=payload,
+            timeout=settings.AI_TIMEOUT_SECONDS,
+            stream=True,
+        ) as response:
+            if response.status_code >= 400:
+                raise ProviderUnavailable(_provider_error(response))
+            for raw in response.iter_lines(decode_unicode=True):
+                if not raw or not raw.startswith("data:"):
+                    continue
+                data = raw[5:].strip()
+                if data == "[DONE]":
+                    break
+                try:
+                    delta_msg = json.loads(data)["choices"][0]["delta"]
+                    delta = delta_msg.get("content") or delta_msg.get("reasoning_content")
+                except (json.JSONDecodeError, KeyError, TypeError):
+                    delta = None
+                if delta:
+                    yield str(delta)
+    except ProviderUnavailable:
+        raise
+    except requests.Timeout as exc:
+        raise ProviderUnavailable("AI 流式服务响应超时，请重试。") from exc
+    except requests.RequestException as exc:
+        logger.warning("AI provider stream failed provider=%s source=%s type=%s", config.provider, config.source, type(exc).__name__)
+        raise ProviderUnavailable("AI 流式服务暂时不可用，请稍后重试。") from exc
+    finally:
+        session.close()
+
+
+def context_as_prompt(context: dict[str, Any], user_text: str) -> list[dict[str, str]]:
+    serialized = json.dumps(context, ensure_ascii=False, separators=(",", ":"))
+    max_chars = max(2000, settings.AI_MAX_CONTEXT_TOKENS * 3)
+    if len(serialized) > max_chars:
+        serialized = serialized[:max_chars]
+        context["truncated"] = True
+    return [{"role": "user", "content": f"受控上下文：\n{serialized}\n\n用户问题：\n{user_text}"}]


## Updated Full Test File

diff --git a/backend/tests/test_ai_memory_companion.py b/backend/tests/test_ai_memory_companion.py
new file mode 100644
index 0000000..a2751e8
--- /dev/null
+++ b/backend/tests/test_ai_memory_companion.py
@@ -0,0 +1,704 @@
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
+def test_provider_unavailable_is_explicit_and_does_not_fake_reply(monkeypatch):
+    from app.services import ai_companion
+    monkeypatch.setattr(ai_companion.settings, "AI_API_BASE_URL", None)
+    monkeypatch.setattr(ai_companion.settings, "AI_API_KEY", None)
+    monkeypatch.setattr(ai_companion.settings, "AI_MODEL", None)
+    client, _, _, _, _, engine = _client()
+    try:
+        status = client.get("/api/ai/provider-status").json()
+        assert status["status"] == "not_configured"
+        conversation = client.post("/api/conversations", json={"title": "测试"}).json()
+        result = client.post(f"/api/conversations/{conversation['id']}/messages", json={"content": "帮我整理", "idempotency_key": "provider-test-001"})
+        assert result.status_code == 503
+        assert "尚未配置" in result.json()["detail"]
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
+                "choices": [{"message": {"content": "## 已知事实\n当前只有用户提供的复盘问题。"}}],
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
+        audit = client.get(f"/api/conversations/{conversation['id']}/context-audit").json()
+        assert audit["items"][0]["model"] == "deepseek-v4-flash"
+        assert audit["items"][0]["prompt_version"] == "companion_v2"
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
+            return {"choices": [{"message": {"content": "重试后连接正常"}}], "usage": {}}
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
