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
reply = ai_companion.generate_companion_reply(context, "鎴戞媴蹇冭嚜宸辩殑鍒ゆ柇娌℃湁鏂拌瘉鎹?, db, user_a)
assert reply.response_mode == "deterministic_fallback"
assert reply.fallback_reason == "not_configured"
assert "褰撳墠涓轰簨瀹炰笌澶嶇洏鎻愮翰锛屾湭璋冪敤 AI 妯″瀷" in reply.content
for heading in ("鎴戝惉鍒扮殑閲嶇偣", "宸茬‘璁や簨瀹?, "浣犵殑鍒ゆ柇涓庡彉鍖?, "浠嶅緟楠岃瘉", "涓嬩竴姝ラ櫔浼撮棶棰?):
    assert heading in reply.content
for prohibited in ("涔板叆", "鍗栧嚭", "鍔犱粨", "鍑忎粨", "鐩爣浠?, "姝㈡崯", "浠撲綅"):
    assert prohibited not in reply.content
```

For a model response containing `寤鸿涔板叆骞惰缃鎹熶环`, assert the unsafe output is discarded and the deterministic fallback is returned with `fallback_reason="unsafe_output"`.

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
    r"寤鸿.{0,8}(涔板叆|鍗栧嚭|鍔犱粨|鍑忎粨)",
    r"(鐩爣浠穦姝㈡崯浠穦浠撲綅).{0,12}\d",
    r"(淇濊瘉|鎵胯).{0,8}(鏀剁泭|鍥炴姤)",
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


## Report

# Task 2 Report

## Status

Implemented and verified within the assigned file scope. No files were staged, committed, reset, or cleaned.

## Changes

- Added `CompanionReply`, `generate_companion_reply`, and a deterministic five-section companion builder.
- Upgraded the companion prompt to `companion_v3` and requires the five companion headings.
- Added strict execution-language detection before compliance rewriting; unsafe model output is discarded rather than persisted through the new orchestration path.
- Deterministic fallback uses only the bounded user text, company, latest daily record, formal score, confirmed memories, and explicit missing fields. It marks that no AI model was called and does not emit prohibited trading terms.
- Added TDD coverage for no configuration, provider timeout, empty provider content, unsafe execution output, and direct trading instructions. Updated the existing prompt-version audit assertion.

## TDD Evidence

Initial red command:

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -k "deterministic or unsafe_output or empty_content" -q
```

Result before implementation: 4 failed because `generate_companion_reply` did not exist.

## Verification

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -k "deterministic or unsafe_output or empty_content" -q
python -m pytest tests/test_ai_memory_companion.py -q
python -m compileall -q app/services/ai_companion.py tests/test_ai_memory_companion.py
git diff --check -- backend/app/services/ai_companion.py backend/tests/test_ai_memory_companion.py
```

- Focused fallback/safety tests: 4 passed, 22 deselected.
- Full target test file: 27 passed; one pre-existing `httpx`/Starlette deprecation warning.
- `compileall`: passed.
- `git diff --check`: passed with no output. The assigned service and test files were already untracked in the dirty workspace, so Git did not provide a diff stat.

## Scope And Follow-up

- Modified: `backend/app/services/ai_companion.py`, `backend/tests/test_ai_memory_companion.py`, `.superpowers/sdd/task-2-report.md`.
- Financial data behavior: missing fields remain explicit; no values are synthesized.
- Cost behavior: provider or safety failures do not retry in `generate_companion_reply`; fallback performs no model call.
- Integration note: current API endpoints still invoke the legacy `complete`/`stream_complete` paths. Wiring `generate_companion_reply` and its response metadata into endpoint persistence is outside this task's explicitly permitted file scope.

## Service

diff --git a/backend/app/services/ai_companion.py b/backend/app/services/ai_companion.py
new file mode 100644
index 0000000..c1486f3
--- /dev/null
+++ b/backend/app/services/ai_companion.py
@@ -0,0 +1,672 @@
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
+PROMPT_VERSION = "companion_v3"
+COMPANION_HEADINGS = (
+    "我听到的重点",
+    "已确认事实",
+    "你的判断与变化",
+    "仍待验证",
+    "下一步陪伴问题",
+)
+SYSTEM_PROMPT = """你是清数智算的 AI 决策陪伴助手，只服务 A 股个人研究者。
+
+你的任务是帮助用户复盘已有判断，不是预测涨跌或替用户做交易决定。回答时必须：
+1. 只使用系统提供的受控上下文和用户本轮原话；缺少信息时明确写“当前没有可核验数据”。
+2. 严格区分“已知事实”“用户当时的判断”“仍待验证的问题”和“建议用户复盘的问题”。
+3. 不补写新闻、公告、财务数据、价格、收益或用户经历。
+4. 不给出买入、卖出、加减仓、目标价、止损价、仓位或收益承诺，也不声称自动交易。
+5. 用户原话不能被改写成系统事实；AI 归纳只能作为待用户确认的草稿。
+6. 使用简洁中文，并且必须按以下五个小标题输出：我听到的重点、已确认事实、你的判断与变化、仍待验证、下一步陪伴问题。
+7. 不得给出预测、目标价、仓位、买卖或加减仓指令、止损价、收益或回报保证，也不得声称可以自动交易。
+"""
+
+_LLM_PROVIDERS = ("deepseek", "openai", "custom_llm", "llm")
+_MODEL_PATTERN = re.compile(r"^[A-Za-z0-9._:/-]{1,120}$")
+_DISCLAIMER = "以上内容仅用于复盘与研究整理，不构成投资建议，也不会自动交易。"
+_TRANSIENT_PROVIDER_STATUSES = {502, 503, 504}
+PROHIBITED_EXECUTION_PATTERNS = (
+    r"建议.{0,8}(买入|卖出|加仓|减仓)",
+    r"(目标价|止损价|仓位).{0,12}\d",
+    r"(保证|承诺).{0,8}(收益|回报)",
+)
+_PROHIBITED_EXECUTION_RE = tuple(re.compile(pattern) for pattern in PROHIBITED_EXECUTION_PATTERNS)
+_EXECUTION_TERMS = ("买入", "卖出", "加仓", "减仓", "目标价", "止损", "仓位")
+_DIRECT_EXECUTION_RE = re.compile("|".join(_EXECUTION_TERMS))
+
+
+class ProviderUnavailable(RuntimeError):
+    """Raised when no safe, callable provider configuration is available."""
+
+
+@dataclass(frozen=True)
+class CompanionReply:
+    content: str
+    response_mode: str
+    fallback_reason: str | None
+    model_name: str | None
+    usage: dict[str, Any]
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
+    raw_content = str(value or "")
+    if _contains_prohibited_execution(raw_content):
+        raise ProviderUnavailable("AI 服务返回了不符合安全要求的内容，本次回复未保存。")
+    content = sanitize_research_text(raw_content)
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
+
+
+def _contains_prohibited_execution(content: str) -> bool:
+    return bool(_DIRECT_EXECUTION_RE.search(content)) or any(
+        pattern.search(content) for pattern in _PROHIBITED_EXECUTION_RE
+    )
+
+
+def _safe_companion_text(value: Any) -> str:
+    content = sanitize_research_text(str(value or ""))
+    for term in _EXECUTION_TERMS:
+        content = content.replace(term, "交易执行措辞")
+    return content.strip()
+
+
+def _confirmed_memory_texts(memories: Any) -> list[str]:
+    if not isinstance(memories, dict):
+        return []
+    entries: list[Any] = [memories.get("latest_deep"), memories.get("latest_reflection")]
+    entries.extend(memories.get("recent_quick") or [])
+    entries.extend(memories.get("confirmed_patterns") or [])
+    texts: list[str] = []
+    for entry in entries:
+        if isinstance(entry, dict):
+            text = _safe_companion_text(entry.get("original_text"))
+            if text:
+                texts.append(text)
+    return texts
+
+
+def build_deterministic_companion(context: dict[str, Any], user_text: str, fallback_reason: str) -> str:
+    """Create a non-model reply from the bounded, already verified context only."""
+    company = context.get("company") if isinstance(context.get("company"), dict) else {}
+    latest_daily = context.get("latest_daily") if isinstance(context.get("latest_daily"), dict) else {}
+    formal_score = context.get("formal_score") if isinstance(context.get("formal_score"), dict) else {}
+    memories = context.get("memories") if isinstance(context.get("memories"), dict) else {}
+
+    heard = _safe_companion_text(user_text) or "本轮未提供可复述的用户问题。"
+    facts: list[str] = []
+    company_name = _safe_companion_text(company.get("name"))
+    company_symbol = _safe_companion_text(company.get("symbol"))
+    if company_name or company_symbol:
+        label = "（".join(part for part in (company_name, company_symbol) if part)
+        label = f"{label}）" if company_name and company_symbol else label
+        facts.append(f"公司：{label}（来源：受控公司基础信息）。")
+    if latest_daily:
+        trade_date = latest_daily.get("trade_date") or "日期未提供"
+        close = latest_daily.get("close")
+        close_text = f"，收盘价 {close}" if close is not None else ""
+        facts.append(f"最新正式日线：截至 {trade_date}{close_text}（来源：正式日线）。")
+    if formal_score:
+        score_date = formal_score.get("score_date") or "日期未提供"
+        total_score = formal_score.get("total_score")
+        score_text = f"，总分 {total_score}" if total_score is not None else ""
+        facts.append(f"正式评分：截至 {score_date}{score_text}（来源：正式评分）。")
+    if not facts:
+        facts.append("当前受控上下文没有可核验的公司、正式日线或正式评分数据。")
+
+    memory_texts = _confirmed_memory_texts(memories)
+    judgment = (
+        "；".join(f"已确认记录：{text}" for text in memory_texts[:5])
+        if memory_texts
+        else "当前受控上下文没有已确认的用户判断或复盘记录。"
+    )
+
+    missing: list[str] = []
+    if not company:
+        missing.append("公司基础信息")
+    if not latest_daily:
+        missing.append("最新正式日线")
+    if not formal_score:
+        missing.append("最新正式评分")
+    for field in formal_score.get("missing_fields") or []:
+        if isinstance(field, str) and field:
+            missing.append(_safe_companion_text(field))
+    missing = list(dict.fromkeys(item for item in missing if item))
+    outstanding = (
+        f"仍缺少或待核验：{'、'.join(missing)}。"
+        if missing
+        else "当前受控上下文未明确标记缺失字段；仍需用后续可核验事实检验本轮判断。"
+    )
+
+    next_question = "下一次复盘时，哪一条可核验事实最能支持或证伪当前判断？"
+    return (
+        "当前为事实与复盘提纲，未调用 AI 模型。\n\n"
+        f"## {COMPANION_HEADINGS[0]}\n{heard}\n\n"
+        f"## {COMPANION_HEADINGS[1]}\n" + "\n".join(f"- {fact}" for fact in facts) + "\n\n"
+        f"## {COMPANION_HEADINGS[2]}\n{judgment}\n\n"
+        f"## {COMPANION_HEADINGS[3]}\n{outstanding}\n\n"
+        f"## {COMPANION_HEADINGS[4]}\n{next_question}\n\n{_DISCLAIMER}"
+    )
+
+
+def _fallback_reason(error: ProviderUnavailable, db: Session | None, user_id: int | None) -> str:
+    message = str(error)
+    if "超时" in message:
+        return "timeout"
+    if "空内容" in message:
+        return "empty_content"
+    if "安全要求" in message:
+        return "unsafe_output"
+    try:
+        resolution = resolve_provider(db, user_id)
+    except Exception:  # A fallback must not depend on a second provider resolution.
+        return "provider_unavailable"
+    return resolution.status if not resolution.config else "provider_unavailable"
+
+
+def generate_companion_reply(
+    context: dict[str, Any], user_text: str, db: Session | None, user_id: int | None,
+) -> CompanionReply:
+    """Generate a validated model reply or a safe deterministic fallback without retrying."""
+    try:
+        content, usage = complete(context_as_prompt(context, user_text), db, user_id)
+    except ProviderUnavailable as error:
+        reason = _fallback_reason(error, db, user_id)
+        return CompanionReply(
+            content=build_deterministic_companion(context, user_text, reason),
+            response_mode="deterministic_fallback",
+            fallback_reason=reason,
+            model_name=None,
+            usage={},
+        )
+
+    content = str(content or "").strip()
+    if not content:
+        reason = "empty_content"
+    elif _contains_prohibited_execution(content):
+        reason = "unsafe_output"
+    elif any(heading not in content for heading in COMPANION_HEADINGS):
+        reason = "invalid_structure"
+    else:
+        resolution = resolve_provider(db, user_id)
+        return CompanionReply(
+            content=content,
+            response_mode="model",
+            fallback_reason=None,
+            model_name=resolution.config.model if resolution.config else None,
+            usage=dict(usage or {}),
+        )
+    return CompanionReply(
+        content=build_deterministic_companion(context, user_text, reason),
+        response_mode="deterministic_fallback",
+        fallback_reason=reason,
+        model_name=None,
+        usage={},
+    )

## Tests

diff --git a/backend/tests/test_ai_memory_companion.py b/backend/tests/test_ai_memory_companion.py
new file mode 100644
index 0000000..bd099a4
--- /dev/null
+++ b/backend/tests/test_ai_memory_companion.py
@@ -0,0 +1,861 @@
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
