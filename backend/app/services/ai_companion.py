"""Controlled context assembly and OpenAI-compatible companion provider."""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass
from datetime import date
from typing import Any, Iterator
from urllib.parse import urlparse

import requests
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.core.config import ApiKeyCryptoError, decrypt_api_key, settings
from app.models.ai_memory import ConversationMessage, MemoryEntry, MemoryReviewTask, ReflectionSession, UserConfirmedPattern
from app.models.api_config import ApiConfig, UserApiConfig
from app.models.daily_price import DailyPrice
from app.models.stock import Stock
from app.models.stock_score import StockScore
from app.models.trade_signal import TradeSignal
from app.services.compliance import sanitize_research_text
from app.services.data_credibility import research_display_label

logger = logging.getLogger(__name__)
PROMPT_VERSION = "companion_v3"
COMPANION_HEADINGS = (
    "我听到的重点",
    "已确认事实",
    "你的判断与变化",
    "仍待验证",
    "下一步陪伴问题",
)
SYSTEM_PROMPT = """你是清数智算的 AI 决策陪伴助手，只服务 A 股个人研究者。

你的任务是帮助用户复盘已有判断，不是预测涨跌或替用户做交易决定。回答时必须：
1. 只使用系统提供的受控上下文和用户本轮原话；缺少信息时明确写“当前没有可核验数据”。
2. 严格区分“已知事实”“用户当时的判断”“仍待验证的问题”和“建议用户复盘的问题”。
3. 不补写新闻、公告、财务数据、价格、收益或用户经历。
4. 不给出买入、卖出、加减仓、目标价、止损价、仓位或收益承诺，也不声称自动交易。
5. 用户原话不能被改写成系统事实；AI 归纳只能作为待用户确认的草稿。
6. 使用简洁中文，并且必须按以下五个小标题输出：我听到的重点、已确认事实、你的判断与变化、仍待验证、下一步陪伴问题。
7. 不得给出预测、目标价、仓位、买卖或加减仓指令、止损价、收益或回报保证，也不得声称可以自动交易。
"""

_LLM_PROVIDERS = ("deepseek", "openai", "custom_llm", "llm")
_MODEL_PATTERN = re.compile(r"^[A-Za-z0-9._:/-]{1,120}$")
_DISCLAIMER = "以上内容仅用于复盘与研究整理，不构成投资建议，也不会自动交易。"
_TRANSIENT_PROVIDER_STATUSES = {502, 503, 504}
_EXECUTION_TERMS = ("买入", "卖出", "加仓", "减仓", "目标价", "止损", "仓位")
_EXECUTION_ACTION_RE = re.compile(r"买入|卖出|加仓|减仓")
_RESTRICTED_FINANCIAL_RE = re.compile(r"目标价|止损价|仓位|收益|回报|承诺|保证|自动交易")
_ANY_RESTRICTED_TERM_RE = re.compile(r"买入|卖出|加仓|减仓|目标价|止损价|仓位|收益|回报|承诺|保证|自动交易")
_NEGATION_MARKER_RE = re.compile(r"不提供|不构成|不作|不做|不会|不建议|不承诺|禁止|不得|不可|无")
_HISTORICAL_MARKER_RE = re.compile(r"历史|此前|过去|曾经")
_FACT_RECORD_MARKER_RE = re.compile(r"记录|历史|复盘")
_NEGATED_SAFETY_CONTEXT_RE = re.compile(
    r"(?:不提供|不构成|不作|不做|不会|不建议|不承诺|禁止|不得|不可|无).{0,12}"
    r"(?:买入|卖出|加仓|减仓|目标价|止损价|仓位|收益|回报|承诺|保证|自动交易)"
)
_FACTUAL_EXECUTION_CONTEXT_RE = re.compile(
    r"(?:历史|此前|过去|曾经).{0,8}(?:买入|卖出|加仓|减仓)|"
    r"(?:买入|卖出|加仓|减仓).{0,8}(?:记录|历史|复盘)"
)
_COMPANION_SECTION_RE = re.compile(r"^##\s+(.+?)\s*$", re.MULTILINE)
_MARKDOWN_HEADING_RE = re.compile(r"^#{1,6}\s+\S.*$", re.MULTILINE)
_SETEXT_HEADING_RE = re.compile(r"(?m)^[^\n]+\n(?:={3,}|-{3,})\s*$")
_REPORT_STYLE_PHRASES = ("完整研究报告", "研究报告正文", "执行摘要", "投资逻辑报告", "估值报告")
MAX_COMPANION_REPLY_CHARS = 6000
MAX_COMPANION_SECTION_CHARS = 1200
MAX_USER_PROMPT_CHARS = 2000
MAX_CONTEXT_TEXT_CHARS = 240
MAX_CONTEXT_LIST_ITEMS = 12
MAX_CONTEXT_OBJECT_FIELDS = 32
MAX_CONTEXT_DEPTH = 6
_CONTEXT_TOP_LEVEL_FIELDS = (
    "symbol", "data_as_of", "price_as_of", "score_as_of", "company",
    "latest_daily", "formal_score", "research_signal", "memories",
    "review_task", "recent_messages", "context_counts", "context_ids",
    "tool_calls",
)


class ProviderUnavailable(RuntimeError):
    """Raised when no safe, callable provider configuration is available."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "provider_unavailable",
        attempted: bool = False,
        provider: str | None = None,
        model: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.attempted = attempted
        self.provider = provider
        self.model = model

    def with_attempt(self, config: "ResolvedProvider") -> "ProviderUnavailable":
        return ProviderUnavailable(
            str(self),
            code=self.code,
            attempted=True,
            provider=self.provider or config.provider,
            model=self.model or config.model,
        )


@dataclass(frozen=True)
class CompanionReply:
    content: str
    response_mode: str
    fallback_reason: str | None
    model_name: str | None
    usage: dict[str, Any]
    provider: str | None = None
    provider_attempted: bool = False
    context_ids: dict[str, Any] | None = None
    context_counts: dict[str, int] | None = None
    tool_calls: list[str] | None = None
    data_as_of: str | None = None
    context_truncated: bool | None = None


@dataclass(frozen=True)
class ResolvedProvider:
    provider: str
    source: str
    source_label: str
    base_url: str
    api_key: str
    model: str
    temperature: float
    max_tokens: int


@dataclass(frozen=True)
class ProviderResolution:
    status: str
    message: str | None
    config: ResolvedProvider | None = None


def _safe_json(value: str | None) -> Any:
    if not value:
        return None
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return None


def _valid_base_url(value: str | None) -> bool:
    if not value:
        return False
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return False
    if settings.APP_ENV == "production" and parsed.scheme != "https":
        return False
    return True


def _coerce_provider(
    *, provider: str, source: str, source_label: str, base_url: str | None,
    encrypted_key: str | None = None, plain_key: str | None = None,
    model: str | None, extra: dict[str, Any] | None = None,
) -> ProviderResolution:
    if not _valid_base_url(base_url) or not model or not _MODEL_PATTERN.fullmatch(model):
        return ProviderResolution(
            "config_incomplete",
            f"{source_label}不完整：请检查 Base URL 和模型名称。",
        )
    if not plain_key and not encrypted_key:
        return ProviderResolution("config_incomplete", f"{source_label}缺少 API Key。")
    if encrypted_key:
        try:
            plain_key = decrypt_api_key(encrypted_key)
        except ApiKeyCryptoError:
            return ProviderResolution(
                "key_unreadable",
                f"{source_label}中的 API Key 无法解密，请重新保存该 Key。",
            )
    params = extra or {}
    try:
        temperature = min(max(float(params.get("temperature", 0.2)), 0.0), 1.0)
    except (TypeError, ValueError):
        temperature = 0.2
    try:
        max_tokens = min(max(int(params.get("max_tokens", settings.AI_MAX_OUTPUT_TOKENS)), 128), 4000)
    except (TypeError, ValueError):
        max_tokens = settings.AI_MAX_OUTPUT_TOKENS
    return ProviderResolution(
        "ready",
        None,
        ResolvedProvider(
            provider=provider,
            source=source,
            source_label=source_label,
            base_url=str(base_url).rstrip("/"),
            api_key=str(plain_key),
            model=str(model),
            temperature=temperature,
            max_tokens=max_tokens,
        ),
    )


def resolve_provider(db: Session | None = None, user_id: int | None = None) -> ProviderResolution:
    """Resolve one provider without crossing user ownership boundaries.

    Precedence is explicit environment configuration, then the current user's
    default configuration, then the platform configuration. A broken explicit
    layer is reported instead of silently charging a different provider.
    """
    env_values = (settings.AI_API_BASE_URL, settings.AI_API_KEY, settings.AI_MODEL)
    if any(env_values):
        if not all(env_values):
            return ProviderResolution("config_incomplete", "环境变量 AI 配置不完整，请同时配置 URL、Key 和模型。")
        return _coerce_provider(
            provider="environment", source="environment", source_label="环境变量 AI 配置",
            base_url=settings.AI_API_BASE_URL, plain_key=settings.AI_API_KEY,
            model=settings.AI_MODEL, extra={"max_tokens": settings.AI_MAX_OUTPUT_TOKENS, "temperature": 0.2},
        )

    if db is not None and user_id is not None:
        user_config = (
            db.query(UserApiConfig)
            .filter(
                UserApiConfig.owner_user_id == user_id,
                UserApiConfig.is_default.is_(True),
                UserApiConfig.status == "active",
            )
            .order_by(desc(UserApiConfig.updated_at), desc(UserApiConfig.id))
            .first()
        )
        if user_config:
            return _coerce_provider(
                provider=user_config.provider,
                source="user_default",
                source_label="个人默认 AI 配置",
                base_url=user_config.base_url,
                encrypted_key=user_config.api_key,
                model=user_config.model_name,
            )

    if db is not None:
        platform_config = None
        for provider_name in _LLM_PROVIDERS:
            platform_config = (
                db.query(ApiConfig)
                .filter(ApiConfig.provider == provider_name, ApiConfig.is_enabled.is_(True))
                .first()
            )
            if platform_config:
                break
        if platform_config:
            extra = _safe_json(platform_config.config_json)
            extra = extra if isinstance(extra, dict) else {}
            return _coerce_provider(
                provider=platform_config.provider,
                source="platform",
                source_label="平台 AI 配置",
                base_url=platform_config.base_url,
                encrypted_key=platform_config.api_key,
                model=extra.get("model"),
                extra=extra,
            )

    return ProviderResolution("not_configured", "AI 服务尚未配置，请先在设置中心保存可用的默认模型配置。")


def provider_status(db: Session | None = None, user_id: int | None = None) -> dict[str, Any]:
    resolution = resolve_provider(db, user_id)
    config = resolution.config
    host = None
    if config:
        parsed = urlparse(config.base_url)
        host = parsed.netloc + (parsed.path.rstrip("/") or "")
    return {
        "available": resolution.status == "ready",
        "status": resolution.status,
        "model": config.model if config else None,
        "provider": config.provider if config else None,
        "source": config.source if config else None,
        "source_label": config.source_label if config else None,
        "base_url_host": host,
        "stream_enabled": bool(settings.AI_STREAM_ENABLED),
        "message": resolution.message,
    }


def _missing_fields_list(value: Any) -> list[str]:
    """Normalize legacy JSON strings and ORM JSON values without inventing fields."""
    if isinstance(value, str):
        value = _safe_json(value)
    if not isinstance(value, list):
        return []
    return [field for field in value if isinstance(field, str)]


def build_stock_context(db: Session, user_id: int, symbol: str | None, conversation_id: int | None = None, review_task_id: int | None = None) -> dict[str, Any]:
    """Assemble only bounded, user-scoped, auditable context."""
    context: dict[str, Any] = {
        "symbol": symbol,
        "data_as_of": None,
        "price_as_of": None,
        "score_as_of": None,
        "formal_score": None,
        "research_signal": None,
        "context_counts": {
            "confirmed_memories": 0,
            "confirmed_patterns": 0,
            "recent_messages": 0,
        },
        "context_ids": {},
        "tool_calls": [],
    }
    if symbol:
        stock = db.query(Stock).filter(Stock.symbol == symbol, Stock.market == "A_SHARE").first()
        if stock:
            context["company"] = {"symbol": stock.symbol, "name": stock.name, "industry": stock.industry, "sector": stock.sector, "exchange": stock.exchange}
            context["context_ids"]["stock_id"] = stock.id
            context["tool_calls"].append("company_profile")
            price = db.query(DailyPrice).filter(DailyPrice.stock_id == stock.id, DailyPrice.trade_date < date.today()).order_by(desc(DailyPrice.trade_date), desc(DailyPrice.id)).first()
            if price:
                context["latest_daily"] = {"trade_date": price.trade_date.isoformat(), "open": price.open, "high": price.high, "low": price.low, "close": price.close, "volume": price.volume, "turnover": price.turnover}
                context["data_as_of"] = price.trade_date.isoformat()
                context["price_as_of"] = price.trade_date.isoformat()
                context["context_ids"]["daily_price_id"] = price.id
                context["tool_calls"].append("latest_stock_daily")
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
                if score:
                    context["formal_score"] = {
                        "score_date": score.score_date.isoformat(),
                        "total_score": score.total_score,
                        "display_label": research_display_label(score.rating),
                        "calculation_mode": score.calculation_mode,
                        "completeness_score": score.completeness_score,
                        "missing_fields": _missing_fields_list(score.missing_fields),
                        "method_version": score.method_version,
                        "batch_id": score.batch_id,
                    }
                    context["score_as_of"] = score.score_date.isoformat()
                    context["context_ids"]["formal_score_id"] = score.id
                    context["tool_calls"].append("formal_stock_score")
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
                if signal:
                    context["research_signal"] = {
                        "signal_date": signal.signal_date.isoformat(),
                        "display_label": research_display_label(signal.signal_type),
                        "signal_scope": "research_only",
                        "calculation_mode": signal.calculation_mode,
                        "completeness_score": signal.completeness_score,
                        "missing_fields": _missing_fields_list(signal.missing_fields),
                        "batch_id": signal.batch_id,
                    }
                    context["context_ids"]["research_signal_id"] = signal.id
                    context["tool_calls"].append("formal_research_signal")
        deep = db.query(MemoryEntry).filter(MemoryEntry.user_id == user_id, MemoryEntry.symbol == symbol, MemoryEntry.memory_level == "deep", MemoryEntry.status == "confirmed", MemoryEntry.deleted_at.is_(None)).order_by(desc(MemoryEntry.created_at)).first()
        quick = db.query(MemoryEntry).filter(MemoryEntry.user_id == user_id, MemoryEntry.symbol == symbol, MemoryEntry.memory_level == "quick", MemoryEntry.status == "confirmed", MemoryEntry.deleted_at.is_(None)).order_by(desc(MemoryEntry.created_at)).limit(5).all()
        reflection = db.query(ReflectionSession).filter(ReflectionSession.user_id == user_id, ReflectionSession.symbol == symbol, ReflectionSession.status == "confirmed", ReflectionSession.deleted_at.is_(None)).order_by(desc(ReflectionSession.created_at)).first()
        patterns = db.query(UserConfirmedPattern).filter(UserConfirmedPattern.user_id == user_id, UserConfirmedPattern.status == "confirmed", UserConfirmedPattern.user_confirmed.is_(True), UserConfirmedPattern.use_in_future_context.is_(True), UserConfirmedPattern.deleted_at.is_(None)).filter((UserConfirmedPattern.symbol == symbol) | (UserConfirmedPattern.symbol.is_(None))).order_by(desc(UserConfirmedPattern.created_at)).limit(5).all()
        context["memories"] = {
            "latest_deep": ({"id": deep.id, "original_text": deep.original_text, "ai_summary": deep.ai_summary} if deep else None),
            "recent_quick": [{"id": x.id, "original_text": x.original_text, "ai_summary": x.ai_summary} for x in quick],
            "latest_reflection": ({"id": reflection.id, "original_text": reflection.original_text, "ai_summary": reflection.ai_summary} if reflection else None),
            "confirmed_patterns": [{"id": x.id, "original_text": x.original_text, "ai_summary": x.ai_summary} for x in patterns],
        }
        context["context_counts"]["confirmed_memories"] = len(quick) + int(deep is not None)
        context["context_counts"]["confirmed_patterns"] = len(patterns)
        context["context_ids"].update({"memory_ids": [x.id for x in quick] + ([deep.id] if deep else []), "reflection_id": reflection.id if reflection else None, "pattern_ids": [x.id for x in patterns]})
        context["tool_calls"].extend(["user_stock_memories", "latest_reflection", "confirmed_patterns"])
    if review_task_id:
        task = db.query(MemoryReviewTask).filter(MemoryReviewTask.id == review_task_id, MemoryReviewTask.user_id == user_id, MemoryReviewTask.archived_at.is_(None)).first()
        if task:
            source = None
            if task.source_memory_id:
                source = db.query(MemoryEntry).filter(MemoryEntry.id == task.source_memory_id, MemoryEntry.user_id == user_id, MemoryEntry.deleted_at.is_(None)).first()
            context["review_task"] = {
                "id": task.id, "task_type": task.task_type, "trigger_reason": task.trigger_reason,
                "due_at": task.due_at.isoformat() if task.due_at else None,
                "source_memory": ({"id": source.id, "original_text": source.original_text, "expectation": source.expectation, "main_concern": source.main_concern, "validation_question": source.validation_question} if source else None),
            }
            context["context_ids"]["review_task_id"] = task.id
            context["tool_calls"].append("memory_review_task")
    if conversation_id:
        recent = db.query(ConversationMessage).filter(ConversationMessage.user_id == user_id, ConversationMessage.conversation_id == conversation_id, ConversationMessage.status == "completed").order_by(desc(ConversationMessage.created_at)).limit(8).all()
        context["recent_messages"] = [{"id": x.id, "role": x.role, "content": x.content} for x in reversed(recent)]
        context["context_counts"]["recent_messages"] = len(recent)
        context["context_ids"]["message_ids"] = [x.id for x in recent]
        context["tool_calls"].append("recent_conversation")
    return context


def _completion_url(base_url: str) -> str:
    base = base_url.rstrip("/")
    return base if base.endswith("/chat/completions") else f"{base}/chat/completions"


def _provider_session() -> requests.Session:
    """Build an isolated provider client with an explicit proxy policy."""
    session = requests.Session()
    session.trust_env = bool(settings.AI_USE_SYSTEM_PROXY)
    return session


def _provider_error(response: requests.Response) -> str:
    if response.status_code in {401, 403}:
        return "AI 服务鉴权失败，请在设置中心更新 API Key。"
    if response.status_code == 429:
        return "AI 服务请求过于频繁，请稍后重试。"
    if response.status_code >= 500:
        return "AI 服务提供方暂时不可用，请稍后重试。"
    return f"AI 服务请求失败（HTTP {response.status_code}）。"


def _post_completion_with_transient_retry(
    session: requests.Session,
    config: ResolvedProvider,
    payload: dict[str, Any],
) -> requests.Response:
    """Retry one gateway-level transient failure without retrying auth or quota errors."""
    for attempt in range(1, 3):
        response = session.post(
            _completion_url(config.base_url),
            headers={"Authorization": f"Bearer {config.api_key}", "Content-Type": "application/json"},
            json=payload,
            timeout=settings.AI_TIMEOUT_SECONDS,
        )
        if response.status_code not in _TRANSIENT_PROVIDER_STATUSES or attempt == 2:
            return response
        logger.warning(
            "AI provider transient gateway failure provider=%s source=%s status=%s attempt=%s",
            config.provider,
            config.source,
            response.status_code,
            attempt,
        )
        time.sleep(0.25)
    raise AssertionError("unreachable")


def _finalize_output(value: Any) -> str:
    raw_content = str(value or "")
    if _contains_prohibited_execution(raw_content):
        raise ProviderUnavailable("AI 服务返回了不符合安全要求的内容，本次回复未保存。", code="unsafe_output")
    content = raw_content.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not (_FACTUAL_EXECUTION_CONTEXT_RE.search(content) or _NEGATED_SAFETY_CONTEXT_RE.search(content)):
        content = sanitize_research_text(content)
    if not content:
        raise ProviderUnavailable("AI 服务返回了空内容，本次回复未保存。", code="empty_content")
    # Avoid double-disclaimer: the model may already include a disclaimer line
    # that uses slightly different wording (e.g. "不构成研究结论"). We only
    # append the system disclaimer when no compliance phrase is present.
    if not any(
        phrase in content
        for phrase in ("不构成投资建议", "不构成研究结论", "不构成任何投资", "不构成交易建议")
    ):
        content = f"{content}\n\n{_DISCLAIMER}"
    return content


def complete(messages: list[dict[str, str]], db: Session | None = None, user_id: int | None = None) -> tuple[str, dict[str, Any]]:
    resolution = resolve_provider(db, user_id)
    config = resolution.config
    if not config:
        raise ProviderUnavailable(
            resolution.message or "AI 服务不可用。",
            code=resolution.status,
            attempted=False,
        )
    payload = {
        "model": config.model,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT}, *messages],
        "temperature": min(config.temperature, 0.3),
        "max_tokens": min(config.max_tokens, settings.AI_MAX_OUTPUT_TOKENS),
        "stream": False,
    }
    started = time.monotonic()
    session = _provider_session()
    try:
        response = _post_completion_with_transient_retry(session, config, payload)
        if response.status_code >= 400:
            raise ProviderUnavailable(
                _provider_error(response), code="provider_unavailable", attempted=True,
                provider=config.provider, model=config.model,
            )
        body = response.json()
        message = body["choices"][0]["message"]
        content = _finalize_output(message.get("content") or message.get("reasoning_content") or "")
        usage = body.get("usage") or {}
        return content, {
            "input_tokens": usage.get("prompt_tokens"),
            "output_tokens": usage.get("completion_tokens"),
            "provider": config.provider,
            "model": config.model,
            "source": config.source,
            "latency_ms": int((time.monotonic() - started) * 1000),
        }
    except ProviderUnavailable as exc:
        raise exc if exc.attempted else exc.with_attempt(config)
    except requests.Timeout as exc:
        logger.warning("AI provider timed out provider=%s source=%s", config.provider, config.source)
        raise ProviderUnavailable(
            "AI 服务响应超时，本次回复未保存，请重试。", code="timeout",
            attempted=True, provider=config.provider, model=config.model,
        ) from exc
    except (requests.RequestException, KeyError, ValueError, TypeError) as exc:
        logger.warning("AI provider call failed provider=%s source=%s type=%s", config.provider, config.source, type(exc).__name__)
        raise ProviderUnavailable(
            "AI 服务返回异常，本次回复未保存，请稍后重试。", code="provider_unavailable",
            attempted=True, provider=config.provider, model=config.model,
        ) from exc
    finally:
        session.close()


def stream_complete(messages: list[dict[str, str]], db: Session | None = None, user_id: int | None = None) -> Iterator[str]:
    """Yield text deltas from an OpenAI-compatible SSE response."""
    resolution = resolve_provider(db, user_id)
    config = resolution.config
    if not config:
        raise ProviderUnavailable(resolution.message or "AI 服务不可用。", code=resolution.status)
    payload = {
        "model": config.model,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT}, *messages],
        "temperature": min(config.temperature, 0.3),
        "max_tokens": min(config.max_tokens, settings.AI_MAX_OUTPUT_TOKENS),
        "stream": True,
    }
    session = _provider_session()
    try:
        with session.post(
            _completion_url(config.base_url),
            headers={"Authorization": f"Bearer {config.api_key}", "Content-Type": "application/json"},
            json=payload,
            timeout=settings.AI_TIMEOUT_SECONDS,
            stream=True,
        ) as response:
            if response.status_code >= 400:
                raise ProviderUnavailable(
                    _provider_error(response), code="provider_unavailable", attempted=True,
                    provider=config.provider, model=config.model,
                )
            for raw in response.iter_lines(decode_unicode=True):
                if not raw or not raw.startswith("data:"):
                    continue
                data = raw[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    delta_msg = json.loads(data)["choices"][0]["delta"]
                    delta = delta_msg.get("content") or delta_msg.get("reasoning_content")
                except (json.JSONDecodeError, KeyError, TypeError):
                    delta = None
                if delta:
                    yield str(delta)
    except ProviderUnavailable as exc:
        raise exc if exc.attempted else exc.with_attempt(config)
    except requests.Timeout as exc:
        raise ProviderUnavailable(
            "AI 流式服务响应超时，请重试。", code="timeout", attempted=True,
            provider=config.provider, model=config.model,
        ) from exc
    except requests.RequestException as exc:
        logger.warning("AI provider stream failed provider=%s source=%s type=%s", config.provider, config.source, type(exc).__name__)
        raise ProviderUnavailable(
            "AI 流式服务暂时不可用，请稍后重试。", code="provider_unavailable",
            attempted=True, provider=config.provider, model=config.model,
        ) from exc
    finally:
        session.close()


def _bounded_json_value(value: Any, depth: int = 0) -> tuple[Any, bool]:
    if value is None or isinstance(value, (bool, int, float)):
        return value, False
    if isinstance(value, (date,)):
        return value.isoformat(), False
    if isinstance(value, str):
        if len(value) <= MAX_CONTEXT_TEXT_CHARS:
            return value, False
        return value[: MAX_CONTEXT_TEXT_CHARS - 1] + "…", True
    if depth >= MAX_CONTEXT_DEPTH:
        return str(value)[:MAX_CONTEXT_TEXT_CHARS], True
    if isinstance(value, list):
        items = value[:MAX_CONTEXT_LIST_ITEMS]
        bounded: list[Any] = []
        truncated = len(items) != len(value)
        for item in items:
            projected, item_truncated = _bounded_json_value(item, depth + 1)
            bounded.append(projected)
            truncated = truncated or item_truncated
        return bounded, truncated
    if isinstance(value, dict):
        bounded_dict: dict[str, Any] = {}
        items = list(value.items())[:MAX_CONTEXT_OBJECT_FIELDS]
        truncated = len(items) != len(value)
        for raw_key, item in items:
            key = str(raw_key)[:80]
            projected, item_truncated = _bounded_json_value(item, depth + 1)
            bounded_dict[key] = projected
            truncated = truncated or item_truncated or key != str(raw_key)
        return bounded_dict, truncated
    return str(value)[:MAX_CONTEXT_TEXT_CHARS], True


def _entry_ids(entries: Any) -> list[int]:
    if not isinstance(entries, list):
        return []
    return [entry["id"] for entry in entries if isinstance(entry, dict) and isinstance(entry.get("id"), int)]


def _sync_projected_context_metadata(projected: dict[str, Any]) -> None:
    raw_ids = projected.get("context_ids") if isinstance(projected.get("context_ids"), dict) else {}
    memories = projected.get("memories") if isinstance(projected.get("memories"), dict) else {}
    quick_ids = _entry_ids(memories.get("recent_quick"))
    deep = memories.get("latest_deep") if isinstance(memories.get("latest_deep"), dict) else None
    deep_ids = [deep["id"]] if deep and isinstance(deep.get("id"), int) else []
    reflection = memories.get("latest_reflection") if isinstance(memories.get("latest_reflection"), dict) else None
    pattern_ids = _entry_ids(memories.get("confirmed_patterns"))
    message_ids = _entry_ids(projected.get("recent_messages"))

    context_ids: dict[str, Any] = {}
    static_sources = (
        ("stock_id", "company"), ("daily_price_id", "latest_daily"),
        ("formal_score_id", "formal_score"), ("research_signal_id", "research_signal"),
        ("review_task_id", "review_task"),
    )
    for id_key, source_key in static_sources:
        if projected.get(source_key) is not None and raw_ids.get(id_key) is not None:
            context_ids[id_key] = raw_ids[id_key]
    if quick_ids or deep_ids:
        context_ids["memory_ids"] = quick_ids + deep_ids
    if reflection and isinstance(reflection.get("id"), int):
        context_ids["reflection_id"] = reflection["id"]
    if pattern_ids:
        context_ids["pattern_ids"] = pattern_ids
    if message_ids:
        context_ids["message_ids"] = message_ids

    projected["context_ids"] = context_ids
    projected["context_counts"] = {
        "confirmed_memories": len(quick_ids) + len(deep_ids),
        "confirmed_patterns": len(pattern_ids),
        "recent_messages": len(message_ids),
    }
    expected_tools = {
        "company_profile": bool(projected.get("company")),
        "latest_stock_daily": bool(projected.get("latest_daily")),
        "formal_stock_score": bool(projected.get("formal_score")),
        "formal_research_signal": bool(projected.get("research_signal")),
        "user_stock_memories": bool(quick_ids or deep_ids),
        "latest_reflection": reflection is not None,
        "confirmed_patterns": bool(pattern_ids),
        "memory_review_task": bool(projected.get("review_task")),
        "recent_conversation": bool(message_ids),
    }
    projected["tool_calls"] = [name for name, included in expected_tools.items() if included]


def _drop_low_priority_context_entry(projected: dict[str, Any]) -> bool:
    memories = projected.get("memories") if isinstance(projected.get("memories"), dict) else {}
    candidates = (
        projected.get("recent_messages"),
        memories.get("confirmed_patterns"),
        memories.get("recent_quick"),
    )
    for entries in candidates:
        if isinstance(entries, list) and entries:
            entries.pop(0)
            return True
    for key in ("latest_deep", "latest_reflection"):
        if memories.get(key) is not None:
            memories[key] = None
            return True
    for key in ("review_task", "research_signal", "formal_score", "latest_daily", "company"):
        if projected.get(key) is not None:
            projected.pop(key, None)
            return True
    return False


def project_context_for_prompt(context: dict[str, Any]) -> dict[str, Any]:
    projected: dict[str, Any] = {}
    truncated = any(key not in _CONTEXT_TOP_LEVEL_FIELDS and key != "truncated" for key in context)
    for key in _CONTEXT_TOP_LEVEL_FIELDS:
        if key not in context:
            continue
        value, value_truncated = _bounded_json_value(context[key])
        projected[key] = value
        truncated = truncated or value_truncated
    _sync_projected_context_metadata(projected)
    max_chars = max(2000, settings.AI_MAX_CONTEXT_TOKENS * 3)
    projected["truncated"] = truncated
    while len(json.dumps(projected, ensure_ascii=False, separators=(",", ":"))) > max_chars:
        if not _drop_low_priority_context_entry(projected):
            break
        projected["truncated"] = True
        _sync_projected_context_metadata(projected)
    return projected


def companion_prompt(context: dict[str, Any], user_text: str) -> tuple[list[dict[str, str]], dict[str, Any]]:
    projected = project_context_for_prompt(context)
    serialized = json.dumps(projected, ensure_ascii=False, separators=(",", ":"))
    bounded_user_text = str(user_text or "")[:MAX_USER_PROMPT_CHARS]
    return [{"role": "user", "content": f"受控上下文：\n{serialized}\n\n用户问题：\n{bounded_user_text}"}], projected


def context_as_prompt(context: dict[str, Any], user_text: str) -> list[dict[str, str]]:
    prompt, _ = companion_prompt(context, user_text)
    return prompt


def _contains_prohibited_execution(content: str) -> bool:
    def locally_safe(clause: str, term_match: re.Match[str]) -> bool:
        for marker in _NEGATION_MARKER_RE.finditer(clause[:term_match.start()]):
            between = clause[marker.end():term_match.start()]
            if len(between) <= 12 and not _ANY_RESTRICTED_TERM_RE.search(between):
                return True
        for marker in _HISTORICAL_MARKER_RE.finditer(clause[:term_match.start()]):
            between = clause[marker.end():term_match.start()]
            if len(between) <= 8 and not _ANY_RESTRICTED_TERM_RE.search(between):
                return True
        after = clause[term_match.end():term_match.end() + 8]
        return bool(_FACT_RECORD_MARKER_RE.search(after))

    clauses = (clause.strip() for clause in re.split(r"[。！？!?；;\n]", content))
    for clause in clauses:
        if not clause:
            continue
        for term_match in _ANY_RESTRICTED_TERM_RE.finditer(clause):
            if not locally_safe(clause, term_match):
                return True
    return False


def _has_valid_companion_structure(content: str) -> bool:
    if len(content) > MAX_COMPANION_REPLY_CHARS or any(phrase in content for phrase in _REPORT_STYLE_PHRASES):
        return False
    if _SETEXT_HEADING_RE.search(content):
        return False
    matches = list(_COMPANION_SECTION_RE.finditer(content))
    if tuple(match.group(1) for match in matches) != COMPANION_HEADINGS:
        return False
    if len(_MARKDOWN_HEADING_RE.findall(content)) != len(matches):
        return False
    if content[:matches[0].start()].strip():
        return False
    for index, match in enumerate(matches):
        section_end = matches[index + 1].start() if index + 1 < len(matches) else len(content)
        section_content = content[match.end():section_end].strip()
        if not section_content or len(section_content) > MAX_COMPANION_SECTION_CHARS:
            return False
    return True


def _safe_companion_text(value: Any) -> str:
    content = sanitize_research_text(str(value or ""))
    for term in _EXECUTION_TERMS:
        content = content.replace(term, "交易执行措辞")
    return content.strip()


def _confirmed_memory_texts(memories: Any) -> list[str]:
    if not isinstance(memories, dict):
        return []
    entries: list[Any] = [memories.get("latest_deep"), memories.get("latest_reflection")]
    entries.extend(memories.get("recent_quick") or [])
    entries.extend(memories.get("confirmed_patterns") or [])
    texts: list[str] = []
    for entry in entries:
        if isinstance(entry, dict):
            text = _safe_companion_text(entry.get("original_text"))
            if text:
                texts.append(text)
    return texts


def build_deterministic_companion(
    context: dict[str, Any],
    user_text: str,
    fallback_reason: str,
    *,
    provider_attempted: bool,
) -> str:
    """Create a non-model reply from the bounded, already verified context only."""
    company = context.get("company") if isinstance(context.get("company"), dict) else {}
    latest_daily = context.get("latest_daily") if isinstance(context.get("latest_daily"), dict) else {}
    formal_score = context.get("formal_score") if isinstance(context.get("formal_score"), dict) else {}
    memories = context.get("memories") if isinstance(context.get("memories"), dict) else {}

    heard = _safe_companion_text(user_text) or "本轮未提供可复述的用户问题。"
    facts: list[str] = []
    company_name = _safe_companion_text(company.get("name"))
    company_symbol = _safe_companion_text(company.get("symbol"))
    if company_name or company_symbol:
        label = "（".join(part for part in (company_name, company_symbol) if part)
        label = f"{label}）" if company_name and company_symbol else label
        facts.append(f"公司：{label}（来源：受控公司基础信息）。")
    if latest_daily:
        trade_date = latest_daily.get("trade_date") or "日期未提供"
        close = latest_daily.get("close")
        close_text = f"，收盘价 {close}" if close is not None else ""
        facts.append(f"最新正式日线：截至 {trade_date}{close_text}（来源：正式日线）。")
    if formal_score:
        score_date = formal_score.get("score_date") or "日期未提供"
        total_score = formal_score.get("total_score")
        score_text = f"，总分 {total_score}" if total_score is not None else ""
        facts.append(f"正式评分：截至 {score_date}{score_text}（来源：正式评分）。")
    if not facts:
        facts.append("当前受控上下文没有可核验的公司、正式日线或正式评分数据。")

    memory_texts = _confirmed_memory_texts(memories)
    judgment = (
        "；".join(f"已确认记录：{text}" for text in memory_texts[:5])
        if memory_texts
        else "当前受控上下文没有已确认的用户判断或复盘记录。"
    )

    missing: list[str] = []
    if not company:
        missing.append("公司基础信息")
    if not latest_daily:
        missing.append("最新正式日线")
    if not formal_score:
        missing.append("最新正式评分")
    elif formal_score.get("total_score") is None:
        missing.append("正式评分总分")
    if latest_daily and latest_daily.get("close") is None:
        missing.append("最新正式日线收盘价")
    for field in formal_score.get("missing_fields") or []:
        if isinstance(field, str) and field:
            missing.append(_safe_companion_text(field))
    missing = list(dict.fromkeys(item for item in missing if item))
    outstanding = (
        f"仍缺少或待核验：{'、'.join(missing)}。"
        if missing
        else "当前受控上下文未明确标记缺失字段；仍需用后续可核验事实检验本轮判断。"
    )

    next_question = "下一次复盘时，哪一条可核验事实最能支持或证伪当前判断？"
    fallback_disclosure = (
        "当前为事实与复盘提纲，未调用 AI 模型。"
        if not provider_attempted
        else "本内容由本地规则整理，未采用模型输出。"
    )
    return (
        f"{fallback_disclosure}\n\n"
        f"## {COMPANION_HEADINGS[0]}\n{heard}\n\n"
        f"## {COMPANION_HEADINGS[1]}\n" + "\n".join(f"- {fact}" for fact in facts) + "\n\n"
        f"## {COMPANION_HEADINGS[2]}\n{judgment}\n\n"
        f"## {COMPANION_HEADINGS[3]}\n{outstanding}\n\n"
        f"## {COMPANION_HEADINGS[4]}\n{next_question}\n\n{_DISCLAIMER}"
    )


def generate_companion_reply(
    context: dict[str, Any], user_text: str, db: Session | None, user_id: int | None,
) -> CompanionReply:
    """Generate a validated model reply or a safe deterministic fallback without retrying."""
    prompt, used_context = companion_prompt(context, user_text)
    try:
        content, usage = complete(prompt, db, user_id)
    except ProviderUnavailable as error:
        reason = error.code
        return CompanionReply(
            content=build_deterministic_companion(
                used_context,
                user_text[:MAX_USER_PROMPT_CHARS],
                reason,
                provider_attempted=error.attempted,
            ),
            response_mode="deterministic_fallback",
            fallback_reason=reason,
            model_name=error.model,
            usage={},
            provider=error.provider,
            provider_attempted=error.attempted,
            context_ids=dict(used_context.get("context_ids") or {}),
            context_counts=dict(used_context.get("context_counts") or {}),
            tool_calls=list(used_context.get("tool_calls") or []),
            data_as_of=used_context.get("data_as_of"),
            context_truncated=bool(used_context.get("truncated")),
        )

    content = str(content or "").strip()
    if not content:
        reason = "empty_content"
    elif _contains_prohibited_execution(content):
        reason = "unsafe_output"
    elif not _has_valid_companion_structure(content):
        reason = "invalid_structure"
    else:
        return CompanionReply(
            content=content,
            response_mode="model",
            fallback_reason=None,
            model_name=usage.get("model") if isinstance(usage.get("model"), str) else None,
            usage=dict(usage or {}),
            provider=usage.get("provider") if isinstance(usage.get("provider"), str) else None,
            provider_attempted=True,
            context_ids=dict(used_context.get("context_ids") or {}),
            context_counts=dict(used_context.get("context_counts") or {}),
            tool_calls=list(used_context.get("tool_calls") or []),
            data_as_of=used_context.get("data_as_of"),
            context_truncated=bool(used_context.get("truncated")),
        )
    provider = usage.get("provider") if isinstance(usage.get("provider"), str) else None
    model = usage.get("model") if isinstance(usage.get("model"), str) else None
    return CompanionReply(
        content=build_deterministic_companion(
            used_context,
            user_text[:MAX_USER_PROMPT_CHARS],
            reason,
            provider_attempted=True,
        ),
        response_mode="deterministic_fallback",
        fallback_reason=reason,
        model_name=model,
        usage=dict(usage or {}),
        provider=provider,
        provider_attempted=True,
        context_ids=dict(used_context.get("context_ids") or {}),
        context_counts=dict(used_context.get("context_counts") or {}),
        tool_calls=list(used_context.get("tool_calls") or []),
        data_as_of=used_context.get("data_as_of"),
        context_truncated=bool(used_context.get("truncated")),
    )
