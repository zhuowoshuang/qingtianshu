from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Literal, Optional, TypeVar

from . import database_market_provider, ifind_structured_provider, public_provider, tushare_provider
from .lineage import (
    DataLineage,
    build_baostock_fallback_lineage,
    build_cache_lineage,
    build_ifind_lineage,
    build_lineage,
    build_local_mapping_lineage,
    build_tushare_error_lineage,
    build_tushare_live_lineage,
    build_unavailable_lineage,
)
from .proxy_circuit_breaker import snapshot as circuit_snapshot
from .types import FinancialIndicator, KlineBar, SectorRankItem, StockProfile, StockQuote, ValuationData
from ..cache import stock_cache

logger = logging.getLogger(__name__)

RequestMode = Literal["cache_only", "cache_first", "prefer_live", "force_live"]
T = TypeVar("T")

_CONCEPT_MAP: dict[str, dict] = {}
_concept_file = Path(__file__).parent / "concept_mapping.json"
if _concept_file.exists():
    try:
        _CONCEPT_MAP = json.loads(_concept_file.read_text(encoding="utf-8"))
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("Failed to load concept mapping: %s", exc)

_status_cache: dict = {}
_status_cache_ts = 0.0
_status_cache_signature: tuple | None = None
_STATUS_CACHE_TTL = 300


def _to_dict(obj) -> dict:
    if hasattr(obj, "__dataclass_fields__"):
        return {key: getattr(obj, key) for key in obj.__dataclass_fields__}
    return vars(obj) if hasattr(obj, "__dict__") else {}


def _cache_status(payload: dict, stale: bool) -> str:
    if payload.get("legacy") or payload.get("sourceStatus") == "legacy_stale_cache":
        return "legacy_stale_cache"
    if stale:
        return "stale_cache"
    return "tushare_cache"


def _read_cache(category: str, code: str, cls):
    cached, stale = stock_cache.get(category, code)
    if not cached:
        return None, None

    payload = dict(cached)
    for key in ("_cached_at", "_ttl", "_expire_at"):
        payload.pop(key, None)

    source_status = _cache_status(payload, stale)
    payload["sourceStatus"] = source_status
    missing_fields = payload.get("dataQuality", {}).get("missingFields", [])
    updated_at = payload.get("updatedAt", payload.get("report_period", ""))
    try:
        if cls is list:
            bars = [KlineBar(**item) for item in payload.get("bars", [])]
            for bar in bars:
                bar.source = source_status
            return bars, build_cache_lineage(
                payload.get("originProvider", payload.get("source", "tushare")),
                origin_status=source_status,
                is_stale=stale,
                is_legacy=source_status == "legacy_stale_cache",
            )

        obj = cls(**{key: payload[key] for key in cls.__dataclass_fields__ if key in payload})
        return obj, build_cache_lineage(
            payload.get("originProvider", payload.get("source", "tushare")),
            origin_status=source_status,
            is_stale=stale,
            is_legacy=source_status == "legacy_stale_cache",
            updatedAt=updated_at,
            missingFields=missing_fields,
        )
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("Cache parse failed for %s/%s: %s", category, code, exc)
        return None, None


def _should_try_live(mode: RequestMode, cached_exists: bool) -> bool:
    if mode == "cache_only":
        return False
    if mode == "force_live":
        return True
    if mode == "prefer_live":
        return True
    return not cached_exists


def _quote_missing_fields(quote: StockQuote) -> list[str]:
    missing: list[str] = []
    if not quote.name:
        missing.append("name")
    if not quote.latestPrice:
        missing.append("latestPrice")
    return missing


def _profile_missing_fields(profile: StockProfile) -> list[str]:
    return [] if profile.name else ["name"]


def _valuation_missing_fields(value: ValuationData) -> list[str]:
    return [] if (value.pe is not None or value.pb is not None) else ["pe", "pb"]


def _financial_missing_fields(value: FinancialIndicator) -> list[str]:
    return [] if (value.roe is not None or value.eps is not None) else ["roe", "eps"]


def _build_local_database_lineage(bar_count: int = 0, updated_at: str = "") -> DataLineage:
    """本地 daily_prices 数据库 lineage"""
    return build_lineage(
        provider="local_database",
        sourceMode="database",
        sourceStatus="local_database",
        liveFetchOk=True,
        updatedAt=updated_at,
        complete=bar_count > 0,
    )


def _build_merged_lineage(primary: str, bar_count: int = 0, updated_at: str = "") -> DataLineage:
    """合并多源数据 lineage"""
    return build_lineage(
        provider=primary,
        sourceMode="merged",
        sourceStatus="merged",
        usedCache=True,
        updatedAt=updated_at,
        complete=bar_count > 0,
    )


_KL_MINIMUM_USABLE = 60  # 最少可用 K 线数 (低于此数不视为完整)


def _merge_bars_by_date(existing: list[KlineBar], new_bars: list[KlineBar], limit: int) -> list[KlineBar]:
    """合并两组 K 线, 按日期去重, 优先保留 existing 记录, 升序后截取最后 limit 根"""
    merged: dict[str, KlineBar] = {}
    for b in new_bars:
        merged[b.date] = b  # new bars 先写入
    for b in existing:
        merged[b.date] = b  # existing 覆盖 (数据库优先)
    sorted_bars = sorted(merged.values(), key=lambda b: b.date)
    return sorted_bars[-limit:] if len(sorted_bars) > limit else sorted_bars


def get_quote(code: str, *, request_mode: RequestMode = "cache_first", allow_public_fallback: bool = False) -> tuple[Optional[StockQuote], DataLineage]:
    cached, cached_lineage = _read_cache("quote", code, StockQuote)
    if request_mode == "cache_only" and cached:
        return _enrich_quote_from_database(cached, code), cached_lineage
    if request_mode == "cache_first" and cached:
        return _enrich_quote_from_database(cached, code), cached_lineage

    if _should_try_live(request_mode, cached is not None):
        # 1. 尝试 Tushare
        quote = tushare_provider.get_quote(code)
        if quote and quote.latestPrice > 0:
            stock_cache.put("quote", code, _to_dict(quote))
            return _enrich_quote_from_database(quote, code), build_tushare_live_lineage(updatedAt=quote.updatedAt, missingFields=_quote_missing_fields(quote))

        # 2. Tushare 失败，尝试 iFinD
        if ifind_structured_provider.is_available():
            ifind_data = ifind_structured_provider.get_quote(code)
            if ifind_data and ifind_data.get("latestPrice"):
                quote = StockQuote(
                    code=code,
                    name=ifind_data.get("name", ""),
                    latestPrice=ifind_data["latestPrice"],
                    changePct=ifind_data.get("changePct") or 0,
                    pe=ifind_data.get("pe"),
                    pb=ifind_data.get("pb"),
                    source="ifind",
                    updatedAt=ifind_data.get("updatedAt", ""),
                    sourceStatus="ifind_live",
                )
                stock_cache.put("quote", code, _to_dict(quote))
                return _enrich_quote_from_database(quote, code), build_ifind_lineage()

        if request_mode == "force_live":
            # force_live 失败时尝试数据库 fallback
            db_quote = database_market_provider.get_database_quote(code)
            if db_quote:
                return db_quote, _build_local_database_lineage(bar_count=1, updated_at=db_quote.updatedAt)
            return None, build_tushare_error_lineage(f"quote {code} live fetch failed")

    if cached:
        return _enrich_quote_from_database(cached, code), cached_lineage

    if allow_public_fallback:
        quote = public_provider.get_quote(code)
        if quote:
            return _enrich_quote_from_database(quote, code), build_baostock_fallback_lineage()

    # 最后尝试纯数据库 Quote
    db_quote = database_market_provider.get_database_quote(code)
    if db_quote:
        return db_quote, _build_local_database_lineage(bar_count=1, updated_at=db_quote.updatedAt)

    return None, build_unavailable_lineage(f"quote {code} unavailable")


def _enrich_quote_from_database(quote: StockQuote, code: str) -> StockQuote:
    """用数据库 daily_prices 补全外部 Quote 缺失的 OHLCV 字段"""
    if not quote:
        return quote

    needs_enrich = (
        quote.open <= 0 or quote.high <= 0 or quote.low <= 0
        or quote.preClose <= 0 or quote.volume <= 0
    )
    if not needs_enrich:
        return quote  # 外部数据完整, 不覆盖

    db_quote = database_market_provider.get_database_quote(code)
    if not db_quote:
        return quote

    # 只在外部字段缺失时用数据库补全
    if quote.open <= 0:
        quote.open = db_quote.open
    if quote.high <= 0:
        quote.high = db_quote.high
    if quote.low <= 0:
        quote.low = db_quote.low
    if quote.close <= 0:
        quote.close = db_quote.close
    if quote.preClose <= 0:
        quote.preClose = db_quote.preClose
    if quote.volume <= 0:
        quote.volume = db_quote.volume
    if quote.amount <= 0 and db_quote.amount > 0:
        quote.amount = db_quote.amount
    if not quote.name:
        quote.name = db_quote.name

    return quote


def get_kline(code: str, days: int = 120, *, request_mode: RequestMode = "cache_first", allow_public_fallback: bool = False) -> tuple[list[KlineBar], DataLineage]:
    """K 线数据获取 — 数据库优先, 外部 Provider 补充。

    优先级:
      1. 本地 daily_prices (≥ minimum_usable_bars 直接返回)
      2. 新版结构化缓存 (含 limit 和完整性元数据)
      3. Tushare / public provider (数据库不足时补充)
      4. Legacy 缓存 (最后兜底, 需校验)

    合并规则: 数据库记录优先, 外部只能追加更新日期
    """
    minimum_usable = min(days, _KL_MINIMUM_USABLE)

    # ── Step 1: 本地数据库 ──
    db_bars = database_market_provider.get_database_klines(code, limit=days)
    db_valid = [b for b in db_bars if b.open > 0 and b.close > 0 and b.high >= b.low]

    if len(db_valid) >= minimum_usable:
        # 数据库充足 → 直接返回, 不需外部
        return db_valid, _build_local_database_lineage(
            bar_count=len(db_valid),
            updated_at=db_valid[-1].date if db_valid else "",
        )

    # ── Step 2: 数据库不足 → 尝试缓存 (新版 key 含 limit) ──
    cached, cached_lineage = _read_cache("kline", code, list)
    cached_valid = [b for b in (cached or []) if b.open > 0 and b.close > 0]

    if cached_valid and len(cached_valid) >= minimum_usable and len(cached_valid) >= len(db_valid):
        if request_mode == "cache_only":
            return cached_valid, cached_lineage
        if request_mode == "cache_first":
            return cached_valid, cached_lineage

    # ── Step 3: 尝试外部 Provider ──
    if _should_try_live(request_mode, cached is not None):
        external_bars = tushare_provider.get_kline(code, days)
        if external_bars:
            external_valid = [b for b in external_bars if b.open > 0 and b.close > 0]
            if external_valid:
                merged = _merge_bars_by_date(existing=db_bars, new_bars=external_valid, limit=days)
                # 缓存新结果
                stock_cache.put("kline", code, {"bars": [_to_dict(item) for item in merged]})
                return merged, _build_merged_lineage(
                    primary="local_database" if len(db_valid) >= len(external_valid) else "tushare",
                    bar_count=len(merged),
                    updated_at=merged[-1].date if merged else "",
                )

        if request_mode == "force_live":
            if db_valid:
                return db_valid, _build_local_database_lineage(
                    bar_count=len(db_valid),
                    updated_at=db_valid[-1].date if db_valid else "",
                )
            return [], build_tushare_error_lineage(f"kline {code} live fetch failed")

    # ── Step 4: 外部失败 → 选更完整的结果 ──
    if cached_valid and len(cached_valid) >= len(db_valid):
        return cached_valid, cached_lineage
    if db_valid:
        return db_valid, _build_local_database_lineage(
            bar_count=len(db_valid),
            updated_at=db_valid[-1].date if db_valid else "",
        )

    if allow_public_fallback:
        public_bars = public_provider.get_kline(code, days)
        if public_bars:
            merged = _merge_bars_by_date(existing=db_bars, new_bars=public_bars, limit=days)
            return merged, build_baostock_fallback_lineage()

    # ── Step 5: 数据库有少量数据, 即使不足 minimum_usable 也返回 ──
    if db_valid:
        return db_valid, _build_local_database_lineage(
            bar_count=len(db_valid),
            updated_at=db_valid[-1].date if db_valid else "",
        )

    return [], build_unavailable_lineage(f"kline {code} unavailable")


def get_stock_profile(code: str, *, request_mode: RequestMode = "cache_first", allow_public_fallback: bool = False) -> tuple[Optional[StockProfile], DataLineage]:
    cached, cached_lineage = _read_cache("profile", code, StockProfile)
    if request_mode == "cache_only" and cached:
        return cached, cached_lineage
    if request_mode == "cache_first" and cached:
        return cached, cached_lineage

    if _should_try_live(request_mode, cached is not None):
        profile = tushare_provider.get_stock_basic(code)
        if profile and profile.name:
            stock_cache.put("profile", code, _to_dict(profile))
            return profile, build_tushare_live_lineage(updatedAt=profile.list_date, missingFields=_profile_missing_fields(profile))
        if request_mode == "force_live":
            return None, build_tushare_error_lineage(f"profile {code} live fetch failed")

    if cached:
        return cached, cached_lineage

    if allow_public_fallback:
        name = public_provider.get_stock_name(code) if hasattr(public_provider, "get_stock_name") else ""
        if name:
            profile = StockProfile(code=code, name=name, source="baostock", sourceStatus="public_live")
            return profile, build_baostock_fallback_lineage()

    return None, build_unavailable_lineage(f"profile {code} unavailable")


def get_valuation(code: str, *, request_mode: RequestMode = "cache_first") -> tuple[Optional[ValuationData], DataLineage]:
    cached, cached_lineage = _read_cache("valuation", code, ValuationData)
    if request_mode == "cache_only" and cached:
        return cached, cached_lineage
    if request_mode == "cache_first" and cached:
        return cached, cached_lineage

    if _should_try_live(request_mode, cached is not None):
        # 1. 尝试 Tushare
        value = tushare_provider.get_daily_basic(code)
        if value and (value.pe is not None or value.pb is not None):
            stock_cache.put("valuation", code, _to_dict(value))
            return value, build_tushare_live_lineage(missingFields=_valuation_missing_fields(value))

        # 2. Tushare 失败，尝试 iFinD
        if ifind_structured_provider.is_available():
            ifind_quote = ifind_structured_provider.get_quote(code)
            if ifind_quote and (ifind_quote.get("pe") is not None or ifind_quote.get("pb") is not None):
                value = ValuationData(
                    code=code,
                    pe=ifind_quote.get("pe"),
                    pb=ifind_quote.get("pb"),
                    source="ifind",
                    sourceStatus="ifind_live",
                )
                stock_cache.put("valuation", code, _to_dict(value))
                return value, build_ifind_lineage()

        if request_mode == "force_live":
            return None, build_tushare_error_lineage(f"valuation {code} live fetch failed")

    if cached:
        return cached, cached_lineage
    return None, build_unavailable_lineage(f"valuation {code} unavailable")


def get_financial_indicator(code: str, *, request_mode: RequestMode = "cache_first") -> tuple[Optional[FinancialIndicator], DataLineage]:
    cached, cached_lineage = _read_cache("financial", code, FinancialIndicator)
    if request_mode == "cache_only" and cached:
        return cached, cached_lineage
    if request_mode == "cache_first" and cached:
        return cached, cached_lineage

    if _should_try_live(request_mode, cached is not None):
        # 1. 尝试 Tushare
        value = tushare_provider.get_financial_indicator(code)
        if value and (value.roe is not None or value.eps is not None):
            stock_cache.put("financial", code, _to_dict(value))
            return value, build_tushare_live_lineage(updatedAt=value.report_period, missingFields=_financial_missing_fields(value))

        # 2. Tushare 失败，尝试 iFinD
        if ifind_structured_provider.is_available():
            ifind_fin = ifind_structured_provider.get_financial_data(code)
            if ifind_fin and (ifind_fin.get("roe") is not None or ifind_fin.get("eps") is not None):
                value = FinancialIndicator(
                    code=code,
                    report_period=ifind_fin.get("report_period", ""),
                    roe=ifind_fin.get("roe"),
                    eps=ifind_fin.get("eps"),
                    grossprofit_margin=ifind_fin.get("grossprofit_margin"),
                    netprofit_margin=ifind_fin.get("netprofit_margin"),
                    source="ifind",
                    sourceStatus="ifind_live",
                )
                stock_cache.put("financial", code, _to_dict(value))
                return value, build_ifind_lineage()

        if request_mode == "force_live":
            return None, build_tushare_error_lineage(f"financial {code} live fetch failed")

    if cached:
        return cached, cached_lineage
    return None, build_unavailable_lineage(f"financial {code} unavailable")


def get_concepts(code: str) -> tuple[list[str], DataLineage]:
    cached, _ = stock_cache.get("concepts", code)
    if cached and cached.get("concepts") is not None:
        return cached["concepts"], build_local_mapping_lineage()

    entry = _CONCEPT_MAP.get(code, {})
    concepts = entry.get("concepts", [])
    if concepts:
        stock_cache.put("concepts", code, {"concepts": concepts, "source": "local_mapping"})
        return concepts, build_local_mapping_lineage()
    return [], build_unavailable_lineage("no concepts")


def get_sectors() -> tuple[list[SectorRankItem], DataLineage]:
    sectors = public_provider.get_sectors()
    if sectors:
        return sectors, build_baostock_fallback_lineage()
    return [], build_unavailable_lineage("sector data unavailable")


def _cache_inventory() -> dict:
    base = Path(stock_cache.get_path())
    files = list(base.glob("*.json"))
    stale_count = 0
    legacy_count = 0
    fresh_count = 0
    for file in files:
        try:
            payload = json.loads(file.read_text(encoding="utf-8"))
        except Exception:
            continue
        status = payload.get("sourceStatus", "")
        if payload.get("legacy") or status == "legacy_stale_cache":
            legacy_count += 1
            continue
        ttl = payload.get("_ttl", 0)
        cached_at = payload.get("_cached_at", 0)
        if ttl and cached_at and time.time() - cached_at > ttl:
            stale_count += 1
        else:
            fresh_count += 1
    return {
        "cacheItemCount": len(files),
        "freshCacheCount": fresh_count,
        "staleCacheCount": stale_count,
        "legacyCacheCount": legacy_count,
    }


def get_circuit_breaker_status() -> dict:
    return circuit_snapshot()


def get_data_source_status(force_check: bool = False) -> dict:
    global _status_cache, _status_cache_ts, _status_cache_signature
    now = time.time()
    live_signature = None
    if not force_check:
        circuit_preview = circuit_snapshot()
        inventory_preview = _cache_inventory()
        live_signature = (
            circuit_preview.get("status"),
            circuit_preview.get("lastCheckAt"),
            circuit_preview.get("lastError"),
            inventory_preview.get("cacheItemCount"),
            inventory_preview.get("legacyCacheCount"),
            inventory_preview.get("staleCacheCount"),
            inventory_preview.get("freshCacheCount"),
        )
    if (
        not force_check
        and _status_cache
        and (now - _status_cache_ts) < _STATUS_CACHE_TTL
        and _status_cache_signature == live_signature
    ):
        return _status_cache

    circuit = circuit_snapshot()
    inventory = _cache_inventory()
    has_token = tushare_provider.is_available()
    tushare_ok = has_token and circuit["status"] != "open"
    tushare_error = ""
    if force_check and has_token and circuit["status"] in {"closed", "half_open"}:
        tushare_ok, tushare_error = tushare_provider.test_connection(force_live=True)
        circuit = circuit_snapshot()

    from . import ifind_skill_client

    ifind_configured = ifind_skill_client.is_available()
    ifind_tools_list_available = False
    ifind_tools_call_available = False
    ifind_last_error = ""
    if ifind_configured:
        ifind_tools_list_available, ifind_last_error = ifind_skill_client.test_connection()
        if ifind_tools_list_available:
            # 测试 tools/call（不依赖 force_check，因为 iFinD 不像 Tushare 有严格限流）
            ifind_tools_call_available, call_error = ifind_skill_client.test_tools_call()
            if not ifind_tools_call_available and call_error:
                ifind_last_error = call_error

    if ifind_tools_call_available:
        ifind_mode = "full_access"
    elif ifind_tools_list_available:
        ifind_mode = "partial_available"
    elif ifind_configured:
        ifind_mode = "configured_but_unavailable"
    else:
        ifind_mode = "unavailable"

    # 分层数据模式
    if tushare_ok:
        live_mode = "live"
        read_mode = "live"
        scoring_mode = "live"
        display_available = True
        recommended = "Tushare 代理已联通，当前可按需刷新实时缓存。"
    elif circuit["status"] == "open":
        failure_type = circuit.get("lastFailureType", "unknown")
        if failure_type == "auth_error":
            live_mode = "auth_error"
            recommended = "代理认证异常，当前仅展示缓存数据。"
        elif failure_type == "rate_limited":
            live_mode = "rate_limited"
            recommended = "代理限流中，当前仅允许读取缓存。"
        else:
            live_mode = "unavailable"
            recommended = "代理不可用，当前仅展示缓存数据。"

        if inventory["freshCacheCount"] > 0:
            read_mode = "cache"
            scoring_mode = "cache"
        elif inventory["staleCacheCount"] > 0:
            read_mode = "stale_cache"
            scoring_mode = "stale"
        elif inventory["legacyCacheCount"] > 0:
            read_mode = "legacy_cache"
            scoring_mode = "legacy"
        else:
            read_mode = "unavailable"
            scoring_mode = "unavailable"
        display_available = read_mode != "unavailable"
    elif inventory["freshCacheCount"] > 0:
        live_mode = "unknown"
        read_mode = "cache"
        scoring_mode = "cache"
        display_available = True
        recommended = "当前默认使用本地缓存链路；如需实时刷新，请显式触发。"
    elif inventory["legacyCacheCount"] > 0:
        live_mode = "unknown"
        read_mode = "legacy_cache"
        scoring_mode = "legacy"
        display_available = True
        recommended = "当前仅有遗留缓存数据，置信度较低。"
    else:
        live_mode = "unavailable"
        read_mode = "unavailable"
        scoring_mode = "unavailable"
        display_available = False
        recommended = "未发现可用缓存，且实时代理暂不可用。"

    result = {
        "tushareConfigured": has_token,
        "tushareAvailable": tushare_ok,
        "tushareMode": "proxy" if tushare_provider.get_proxy_configured() else "official",
        "proxyHost": tushare_provider.get_proxy_host(),
        "proxyCircuit": circuit,
        "proxyHealth": {
            "status": live_mode if live_mode != "live" else "healthy",
            "lastCheckAt": circuit.get("lastCheckAt", ""),
            "successCount": circuit.get("successCount", 0),
            "failureCount": circuit.get("failureCount", 0),
            "failureRate": circuit.get("failureRate", 0.0),
            "maxDurationMs": circuit.get("maxDurationMs", 0),
            "emptyRowsCount": circuit.get("emptyRowsCount", 0),
            "timeoutRisk": circuit.get("timeoutRisk", False),
        },
        "liveDataMode": live_mode,
        "readDataMode": read_mode,
        "scoringMode": scoring_mode,
        "displayDataAvailable": display_available,
        "tushareProxyConfigured": tushare_provider.get_proxy_configured(),
        "tushareLastError": tushare_error or circuit.get("lastError", "") or "",
        "ifindConfigured": ifind_configured,
        "ifindToolsListAvailable": ifind_tools_list_available,
        "ifindToolsCallAvailable": ifind_tools_call_available,
        "ifindGenerationAvailable": ifind_tools_call_available,
        "ifindMode": ifind_mode,
        "ifindLastError": ifind_last_error,
        "baostockAvailable": public_provider.is_available(),
        "akshareAvailable": public_provider.is_available(),
        "akshareNote": "公开数据源仅作为显式降级补充，不默认参与主链路评分。",
        "cacheEnabled": True,
        "cachePath": stock_cache.get_path(),
        "cacheItemCount": inventory["cacheItemCount"],
        "freshCacheCount": inventory["freshCacheCount"],
        "staleCacheCount": inventory["staleCacheCount"],
        "legacyCacheCount": inventory["legacyCacheCount"],
        "dataMode": read_mode,
        "recommendedDisplayStatus": recommended,
        "publicFallbackEnabled": False,
        # 兼容旧前端
        "tushare_configured": has_token,
        "tushare_available": tushare_ok,
        "tushare_proxy_configured": tushare_provider.get_proxy_configured(),
        "tushare_last_error": tushare_error or circuit.get("lastError", "") or "",
        "ifind_configured": ifind_configured,
        "ifind_available": ifind_tools_list_available,
        "ifind_tools_list_available": ifind_tools_list_available,
        "ifind_tools_call_available": ifind_tools_call_available,
        "ifind_generation_available": ifind_tools_call_available,
        "ifind_mode": ifind_mode,
        "ifind_last_error": ifind_last_error,
        "baostock_available": public_provider.is_available(),
        "cache_enabled": True,
        "cache_item_count": inventory["cacheItemCount"],
        "mode": "tushare_primary" if has_token else "cache_only",
        "disclaimer": "数据来源包括 Tushare、iFinD 解释服务与显式公共降级源，仅供研究辅助，不构成投资建议。",
    }
    _status_cache = result
    _status_cache_ts = time.time()
    _status_cache_signature = (
        circuit.get("status"),
        circuit.get("lastCheckAt"),
        circuit.get("lastError"),
        inventory.get("cacheItemCount"),
        inventory.get("legacyCacheCount"),
        inventory.get("staleCacheCount"),
        inventory.get("freshCacheCount"),
    )
    return result
