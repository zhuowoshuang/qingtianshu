from __future__ import annotations

import logging
import time
from dataclasses import asdict
from typing import Optional

from app.services.data_provider import database_market_provider, ifind_skill_client, provider_router
from app.services.data_provider.lineage import (
    DataLineage,
    build_lineage,
    build_cache_lineage,
    build_local_template_lineage,
    build_tushare_live_lineage,
    build_unavailable_lineage,
    compute_aggregate,
)
from app.services.data_provider.types import SectorRankItem, SkillExplanation, StockQuote, WatchStockItem, WeeklyTopGainerItem
from app.services.data_provider.simplified_score import calculate_score, generate_entry_logic, generate_risk_tags, get_rating

logger = logging.getLogger(__name__)

WATCHLIST_CODES = ["600519", "600036", "600030", "000568", "002142"]
GAINERS_CANDIDATES = WATCHLIST_CODES + ["300750", "002594", "601318", "000333", "000651", "601899", "000001", "601012", "300059", "002475"]


def _date_key(value: str | None) -> str:
    return "".join(character for character in str(value or "") if character.isdigit())[:8]


def _prefer_fresher_database_quote(code: str, quote: StockQuote | None, lineage: DataLineage) -> tuple[StockQuote | None, DataLineage]:
    """Prevent an older cached quote from conflicting with newer persisted bars."""
    database_quote = database_market_provider.get_database_quote(code)
    if database_quote is None:
        return quote, lineage
    if quote is not None and _date_key(quote.updatedAt) >= _date_key(database_quote.updatedAt):
        return quote, lineage
    return database_quote, build_lineage(
        provider="local_database", sourceMode="database", sourceStatus="local_database",
        liveFetchOk=True, updatedAt=database_quote.updatedAt, complete=True,
    )


def _lineage_dict(lineage: Optional[DataLineage]) -> dict:
    if not lineage:
        return {"provider": "none", "sourceStatus": "unavailable"}
    return {
        "provider": lineage.provider,
        "sourceMode": lineage.sourceMode,
        "sourceStatus": lineage.sourceStatus,
        "usedCache": lineage.usedCache,
        "usedFallback": lineage.usedFallback,
        "liveFetchOk": lineage.liveFetchOk,
        "fallbackProvider": lineage.fallbackProvider,
        "updatedAt": lineage.updatedAt,
        "dataQuality": lineage.dataQuality,
        "error": lineage.error,
    }


def _calc_week_change_pct(bars) -> Optional[float]:
    """近一周涨幅：近 5 个交易日 close 涨跌幅（%）。
    输入 bars 为已按日期升序的 KlineBar 列表；不足 6 根或前值 <= 0 返回 None。
    """
    if not bars or len(bars) < 6:
        return None
    latest_close = bars[-1].close
    previous_close = bars[-6].close
    if not latest_close or not previous_close or previous_close <= 0:
        return None
    return round((latest_close / previous_close - 1) * 100, 2)


def _score_diagnostics(lineages: list[DataLineage], *, pe, pb, roe, eps, change_pct):
    statuses = {lineage.sourceStatus for lineage in lineages if lineage}
    has_public = "public_live" in statuses
    has_legacy = "legacy_stale_cache" in statuses
    has_stale = "stale_cache" in statuses
    has_live = "tushare_proxy_live" in statuses
    has_cache = "tushare_cache" in statuses
    has_missing = pe is None and pb is None and roe is None and eps is None

    score = None
    rating = ""
    score_source = ""
    score_status = "unavailable"
    score_confidence = "none"
    score_warnings: list[str] = []
    score_lineage = build_unavailable_lineage("score not computed")

    if has_public and len(statuses) > 1:
        score_status = "unavailable_due_to_mixed_source"
        score_warnings.append("评分输入混入显式公共降级源，当前不输出正式评分。")
    elif has_missing:
        score_status = "insufficient_data"
        score_warnings.append("估值或财务字段不足，无法形成评分。")
    else:
        score = calculate_score(pe, pb, roe, eps, change_pct)
        rating = get_rating(score)
        score_source = "simplified_tushare_model"
        if has_legacy:
            score_status = "legacy_stale_computed"
            score_confidence = "low"
            score_warnings.append("评分基于遗留缓存，置信度低，仅供研究排查。")
            score_lineage = build_cache_lineage("tushare", "legacy_stale_cache", is_stale=True, is_legacy=True)
        elif has_stale:
            score_status = "stale_computed"
            score_confidence = "medium"
            score_warnings.append("评分基于过期缓存，建议按需刷新后再解读。")
            score_lineage = build_cache_lineage("tushare", "stale_cache", is_stale=True)
        elif has_cache and not has_live:
            score_status = "computed_from_cache"
            score_confidence = "medium"
            score_lineage = build_cache_lineage("tushare", "tushare_cache", is_stale=False)
        elif has_live:
            score_status = "computed"
            score_confidence = "high"
            score_lineage = build_tushare_live_lineage()
        else:
            score_status = "computed"
            score_confidence = "low"

    return {
        "score": score,
        "rating": rating,
        "scoreSource": score_source,
        "scoreStatus": score_status,
        "scoreConfidence": score_confidence,
        "scoreWarnings": score_warnings,
        "scoreLineage": score_lineage,
    }


def get_stock_quote(code: str, *, request_mode: str = "cache_first", allow_public_fallback: bool = False):
    return provider_router.get_quote(code, request_mode=request_mode, allow_public_fallback=allow_public_fallback)


def get_watchlist(*, request_mode: str = "cache_first", allow_public_fallback: bool = False) -> list[WatchStockItem]:
    items: list[WatchStockItem] = []
    for code in WATCHLIST_CODES:
        quote, quote_lineage = provider_router.get_quote(code, request_mode=request_mode, allow_public_fallback=allow_public_fallback)
        if not quote:
            continue
        profile, _ = provider_router.get_stock_profile(code, request_mode=request_mode, allow_public_fallback=allow_public_fallback)
        concepts, _ = provider_router.get_concepts(code)
        items.append(
            WatchStockItem(
                code=quote.code,
                name=(quote.name or (profile.name if profile else "") or code),
                latestPrice=quote.latestPrice,
                changePct=quote.changePct,
                sector=quote.sector or (profile.industry if profile else ""),
                concepts=concepts,
                source=quote.source,
                updatedAt=quote.updatedAt,
                sourceStatus=quote_lineage.sourceStatus,
            )
        )
    return items


def get_weekly_top_gainers(limit: int = 3, *, request_mode: str = "cache_first", allow_public_fallback: bool = False) -> list[WeeklyTopGainerItem]:
    gains: list[dict] = []
    for code in GAINERS_CANDIDATES:
        bars, _ = provider_router.get_kline(code, 7, request_mode=request_mode, allow_public_fallback=allow_public_fallback)
        if not bars or len(bars) < 2:
            continue
        first_price = bars[0].close
        last_price = bars[-1].close
        if not first_price:
            continue
        gain = round((last_price - first_price) / first_price * 100, 2)
        quote, _ = provider_router.get_quote(code, request_mode=request_mode, allow_public_fallback=allow_public_fallback)
        profile, _ = provider_router.get_stock_profile(code, request_mode=request_mode, allow_public_fallback=allow_public_fallback)
        concepts, _ = provider_router.get_concepts(code)
        gains.append(
            {
                "code": code,
                "name": (quote.name if quote else "") or (profile.name if profile else "") or code,
                "changePct": gain,
                "sector": (quote.sector if quote else "") or (profile.industry if profile else ""),
                "concepts": concepts,
                "source": bars[-1].source,
            }
        )
    gains.sort(key=lambda item: item["changePct"], reverse=True)
    return [
        WeeklyTopGainerItem(
            rank=index + 1,
            code=item["code"],
            name=item["name"],
            changePct=item["changePct"],
            sector=item["sector"],
            concepts=item["concepts"],
            source=item["source"],
        )
        for index, item in enumerate(gains[:limit])
    ]


def get_stock_detail(code: str, *, request_mode: str = "cache_first", allow_public_fallback: bool = False) -> Optional[dict]:
    started_at = time.time()
    quote, quote_lineage = provider_router.get_quote(code, request_mode=request_mode, allow_public_fallback=allow_public_fallback)
    quote, quote_lineage = _prefer_fresher_database_quote(code, quote, quote_lineage)
    profile, profile_lineage = provider_router.get_stock_profile(code, request_mode=request_mode, allow_public_fallback=allow_public_fallback)
    bars, kline_lineage = provider_router.get_kline(code, 250, request_mode=request_mode, allow_public_fallback=allow_public_fallback)
    valuation, valuation_lineage = provider_router.get_valuation(code, request_mode=request_mode)
    financial, financial_lineage = provider_router.get_financial_indicator(code, request_mode=request_mode)
    concepts, concept_lineage = provider_router.get_concepts(code)

    display_name = (profile.name if profile else "") or (quote.name if quote else "") or code
    sector = (profile.industry if profile else "") or (quote.sector if quote else "")
    if quote and not quote.name:
        quote.name = display_name
    if quote and not quote.sector:
        quote.sector = sector

    stock_data = {
        "latestPrice": quote.latestPrice if quote else 0,
        "changePct": quote.changePct if quote else 0,
        "sector": sector,
        "pe": valuation.pe if valuation else None,
        "pb": valuation.pb if valuation else None,
    }
    explanation = ifind_skill_client.generate_stock_reason(code, display_name, stock_data)
    explanation_lineage = build_local_template_lineage() if explanation else build_unavailable_lineage("explanation unavailable")

    score_meta = _score_diagnostics(
        [quote_lineage, valuation_lineage, financial_lineage],
        pe=valuation.pe if valuation else None,
        pb=valuation.pb if valuation else None,
        roe=financial.roe if financial else None,
        eps=financial.eps if financial else None,
        change_pct=quote.changePct if quote else None,
    )

    aggregate = compute_aggregate(
        profile=profile_lineage,
        quote=quote_lineage,
        valuation=valuation_lineage,
        financial=financial_lineage,
        kline=kline_lineage,
        concepts=concept_lineage,
        score_lineage=score_meta["scoreLineage"],
    )

    duration_ms = int((time.time() - started_at) * 1000)
    return {
        "code": code,
        "displayName": display_name,
        "quote": asdict(quote) if quote else None,
        "quoteLineage": _lineage_dict(quote_lineage),
        "profile": asdict(profile) if profile else None,
        "profileLineage": _lineage_dict(profile_lineage),
        "klines": [asdict(item) for item in bars[-250:]] if bars else [],
        "klineCount": len(bars),
        "klineLineage": _lineage_dict(kline_lineage),
        # 本地历史行情 fallback：独立从 daily_prices 读取, 不依赖 klines/外部 Provider
        "price_history": [asdict(item) for item in database_market_provider.get_database_klines(code, limit=250)],
        "weekChangePct": _calc_week_change_pct(bars),
        "valuation": asdict(valuation) if valuation else None,
        "valuationLineage": _lineage_dict(valuation_lineage),
        "financial": asdict(financial) if financial else None,
        "financialLineage": _lineage_dict(financial_lineage),
        "concepts": concepts,
        "conceptLineage": _lineage_dict(concept_lineage),
        "score": score_meta["score"],
        "rating": score_meta["rating"],
        "scoreSource": score_meta["scoreSource"],
        "scoreStatus": score_meta["scoreStatus"],
        "scoreConfidence": score_meta["scoreConfidence"],
        "scoreWarnings": score_meta["scoreWarnings"],
        "scoreLineage": _lineage_dict(score_meta["scoreLineage"]),
        # 评分口径区分：本接口使用 simplified_score 快照分，非正式五维评分
        # 前端必须标 "快照观察分"，不得当正式评分展示
        "scoreKind": "snapshot",
        "scoreLabel": "快照观察分",
        "scoreVersion": "simplified_snapshot_v1",
        "entryLogic": generate_entry_logic(sector, financial.roe if financial else None, valuation.pe if valuation else None, valuation.pb if valuation else None, quote.changePct if quote else None),
        "riskTags": generate_risk_tags(valuation.pe if valuation else None, valuation.pb if valuation else None, financial.roe if financial else None, quote.changePct if quote else None, concept_lineage.sourceStatus if concept_lineage else ""),
        "source": quote_lineage.sourceStatus if quote_lineage else "unavailable",
        "updatedAt": quote.updatedAt if quote else "",
        "aiExplanation": asdict(explanation) if explanation else None,
        "aiExplanationStatus": "local_template" if explanation else "not_generated",
        "aiExplanationSource": "local_template",
        "aiExplanationLabel": "基础说明（iFinD 解读暂不可用）" if explanation else "尚未生成",
        "aiExplanationLineage": _lineage_dict(explanation_lineage),
        "aggregateLineage": {
            "sourceIntegrity": aggregate.sourceIntegrity,
            "usable": aggregate.usable,
            "reasons": aggregate.reasons,
            "componentStatuses": aggregate.componentStatuses,
        },
        "debug": {
            "durationMs": duration_ms,
            "requestMode": request_mode,
            "allowPublicFallback": allow_public_fallback,
        },
    }


def get_stock_library(*, request_mode: str = "cache_only", allow_public_fallback: bool = False) -> dict:
    items: list[dict] = []
    errors: list[dict] = []
    latest_date = ""
    started_at = time.time()

    for code in GAINERS_CANDIDATES:
        try:
            quote, quote_lineage = provider_router.get_quote(code, request_mode=request_mode, allow_public_fallback=allow_public_fallback)
            if not quote:
                errors.append({"code": code, "error": "quote unavailable"})
                continue
            profile, profile_lineage = provider_router.get_stock_profile(code, request_mode=request_mode, allow_public_fallback=allow_public_fallback)
            valuation, valuation_lineage = provider_router.get_valuation(code, request_mode=request_mode)
            financial, financial_lineage = provider_router.get_financial_indicator(code, request_mode=request_mode)
            concepts, concept_lineage = provider_router.get_concepts(code)

            score_meta = _score_diagnostics(
                [quote_lineage, valuation_lineage, financial_lineage],
                pe=valuation.pe if valuation else None,
                pb=valuation.pb if valuation else None,
                roe=financial.roe if financial else None,
                eps=financial.eps if financial else None,
                change_pct=quote.changePct,
            )
            aggregate = compute_aggregate(
                profile=profile_lineage,
                quote=quote_lineage,
                valuation=valuation_lineage,
                financial=financial_lineage,
                concepts=concept_lineage,
                score_lineage=score_meta["scoreLineage"],
            )

            if quote.updatedAt and quote.updatedAt > latest_date:
                latest_date = quote.updatedAt

            items.append(
                {
                    "code": quote.code,
                    "displayName": (profile.name if profile else "") or quote.name or code,
                    "market": "A股" if len(code) == 6 else "港股",
                    "sector": (profile.industry if profile else "") or quote.sector,
                    "concepts": concepts,
                    "conceptSource": concept_lineage.sourceStatus if concept_lineage else "none",
                    "latestPrice": quote.latestPrice,
                    "changePct": quote.changePct,
                    "pe": valuation.pe if valuation else None,
                    "pb": valuation.pb if valuation else None,
                    "roe": financial.roe if financial else None,
                    "eps": financial.eps if financial else None,
                    "score": score_meta["score"],
                    "rating": score_meta["rating"],
                    "scoreSource": score_meta["scoreSource"],
                    "scoreStatus": score_meta["scoreStatus"],
                    "scoreConfidence": score_meta["scoreConfidence"],
                    "scoreWarnings": score_meta["scoreWarnings"],
                    "entryLogic": generate_entry_logic((profile.industry if profile else "") or quote.sector, financial.roe if financial else None, valuation.pe if valuation else None, valuation.pb if valuation else None, quote.changePct),
                    "riskTags": generate_risk_tags(valuation.pe if valuation else None, valuation.pb if valuation else None, financial.roe if financial else None, quote.changePct, concept_lineage.sourceStatus if concept_lineage else ""),
                    "sourceStatus": quote_lineage.sourceStatus if quote_lineage else "unavailable",
                    "updatedAt": quote.updatedAt,
                    "aggregateLineage": {
                        "sourceIntegrity": aggregate.sourceIntegrity,
                        "usable": aggregate.usable,
                        "reasons": aggregate.reasons,
                    },
                }
            )
        except Exception as exc:  # pragma: no cover - defensive
            errors.append({"code": code, "error": str(exc)[:120]})
            logger.warning("library build failed for %s: %s", code, exc)

    duration_ms = int((time.time() - started_at) * 1000)
    return {
        "items": items,
        "source": "tushare_primary",
        "universeType": "watchlist_candidate",
        "candidateCount": len(GAINERS_CANDIDATES),
        "updatedAt": latest_date,
        "errors": errors or None,
        "disclaimer": "股票库默认基于缓存链路展示研究样本；如需实时刷新，请显式触发，不构成投资建议。",
        "debug": {
            "durationMs": duration_ms,
            "requestMode": request_mode,
            "allowPublicFallback": allow_public_fallback,
            "liveFetchCount": sum(1 for item in items if item["sourceStatus"] == "tushare_proxy_live"),
            "cacheHitCount": sum(1 for item in items if "cache" in item["sourceStatus"]),
            "publicFallbackCount": sum(1 for item in items if item["sourceStatus"] == "public_live"),
        },
    }


def generate_ai_explanation(code: str) -> Optional[SkillExplanation]:
    quote, _ = provider_router.get_quote(code, request_mode="cache_first")
    profile, _ = provider_router.get_stock_profile(code, request_mode="cache_first")
    valuation, _ = provider_router.get_valuation(code, request_mode="cache_first")
    name = (quote.name if quote else "") or (profile.name if profile else "") or code
    sector = (quote.sector if quote else "") or (profile.industry if profile else "")
    stock_data = {
        "latestPrice": quote.latestPrice if quote else 0,
        "changePct": quote.changePct if quote else 0,
        "sector": sector,
        "pe": valuation.pe if valuation else None,
        "pb": valuation.pb if valuation else None,
    }
    return ifind_skill_client.generate_ai_stock_analysis(code, name, stock_data)


def get_sector_rank() -> list[SectorRankItem]:
    sectors, _ = provider_router.get_sectors()
    return sectors


def get_data_source_status(force_check: bool = False) -> dict:
    return provider_router.get_data_source_status(force_check=force_check)
