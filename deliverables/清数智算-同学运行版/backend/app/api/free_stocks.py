"""清数智算数据中心 API 接口

鉴权策略：
- /watchlist、/top-gainers、/library、/stock/{code}：需要登录
- /stock/{code}/explain：需要登录（消耗 iFinD/AI 资源）
- /catalog/*：公开
- /data-source/status：公开但仅返回非敏感健康状态
"""
from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.auth import get_current_user

from app.services.free_data_source import (
    generate_ai_explanation,
    get_data_source_status,
    get_sector_rank,
    get_stock_detail,
    get_stock_library,
    get_watchlist,
    get_weekly_top_gainers,
)
from app.services.stock_catalog import (
    get_catalog_stats,
    get_concept_list,
    get_industry_list,
    get_stock_by_symbol,
    get_stocks_by_industry,
    search_stocks,
)

router = APIRouter(prefix="/api/free-stocks", tags=["数据中心"])


def _resolve_request_mode(force_live: bool, no_cache: bool, refresh: bool) -> str:
    if force_live:
        return "force_live"
    if no_cache or refresh:
        return "prefer_live"
    return "cache_only"


# ── 核心数据接口（公开，不需要登录）──────────────────

@router.get("/library")
def library(
    refresh: bool = Query(False),
    forceLive: bool = Query(False),
    noCache: bool = Query(False),
    allowPublicFallback: bool = Query(False),
    _user=Depends(get_current_user),
):
    request_mode = _resolve_request_mode(forceLive, noCache, refresh)
    fallback = allowPublicFallback and request_mode != "force_live"
    return get_stock_library(request_mode=request_mode, allow_public_fallback=fallback)


@router.get("/watchlist")
def watchlist(refresh: bool = Query(False), allowPublicFallback: bool = Query(False), _user=Depends(get_current_user)):
    request_mode = "prefer_live" if refresh else "cache_first"
    items = get_watchlist(request_mode=request_mode, allow_public_fallback=allowPublicFallback)
    return {
        "items": [asdict(item) for item in items],
        "count": len(items),
        "disclaimer": "数据来源包括缓存链路与显式公共降级源，仅供研究辅助，不构成投资建议。",
    }


@router.get("/top-gainers")
def top_gainers(
    window: str = Query("5d"),
    limit: int = Query(3, ge=1, le=20),
    refresh: bool = Query(False),
    allowPublicFallback: bool = Query(False),
    _user=Depends(get_current_user),
):
    request_mode = "prefer_live" if refresh else "cache_first"
    items = get_weekly_top_gainers(limit, request_mode=request_mode, allow_public_fallback=allowPublicFallback)
    return {
        "items": [asdict(item) for item in items],
        "window": window,
        "universeType": "watchlist_candidate",
        "candidateCount": 15,
        "scope": f"观察池 Top {limit}",
        "disclaimer": "涨幅数据来自候选池历史行情，仅供研究观察，不构成全市场实时排名。",
    }


@router.get("/stock/{code}")
def stock_detail(
    code: str,
    refresh: bool = Query(False),
    forceLive: bool = Query(False),
    noCache: bool = Query(False),
    allowPublicFallback: bool = Query(False),
    _user=Depends(get_current_user),
):
    request_mode = "cache_first"
    if forceLive:
        request_mode = "force_live"
    elif noCache or refresh:
        request_mode = "prefer_live"
    fallback = allowPublicFallback and request_mode != "force_live"
    detail = get_stock_detail(code, request_mode=request_mode, allow_public_fallback=fallback)
    if not detail:
        raise HTTPException(status_code=404, detail=f"未找到股票 {code} 的数据")
    return detail


@router.post("/stock/{code}/explain")
def stock_explain(code: str, _user=Depends(get_current_user)):
    explanation = generate_ai_explanation(code)
    if not explanation:
        return {
            "code": code,
            "status": "ifind_unavailable",
            "errorType": "FORBIDDEN",
            "source": "local_template",
            "message": "iFinD tools/call 暂不可用，当前返回基础说明。",
        }
    return {
        "code": code,
        "status": "ifind_generated" if explanation.source == "ifind_skill" else "local_template",
        "explanation": asdict(explanation),
    }


@router.get("/market/sectors")
def market_sectors():
    items = get_sector_rank()
    return {
        "items": [asdict(item) for item in items],
        "count": len(items),
        "note": "板块数据仅作为辅助展示，不参与主评分链路。",
    }


@router.get("/data-source/status")
def data_source_status(forceCheck: bool = Query(False)):
    return get_data_source_status(force_check=forceCheck)


# ── 股票目录 API（公开）──────────────────────────────

@router.get("/catalog/stats")
def catalog_stats():
    return get_catalog_stats()


@router.get("/catalog/search")
def catalog_search(
    keyword: str = Query(""),
    market: str = Query(""),
    industry: str = Query(""),
    concept: str = Query(""),
    tag: str = Query(""),
    has_pe: bool = Query(False),
    has_financial: bool = Query(False),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    return search_stocks(
        keyword=keyword, market=market, industry=industry,
        concept=concept, tag=tag, has_pe=has_pe,
        has_financial=has_financial, limit=limit, offset=offset,
    )


@router.get("/catalog/stock/{symbol}")
def catalog_stock(symbol: str):
    stock = get_stock_by_symbol(symbol)
    if not stock:
        raise HTTPException(status_code=404, detail=f"未找到股票 {symbol}")
    return stock


@router.get("/catalog/industries")
def catalog_industries():
    return {"items": get_industry_list()}


@router.get("/catalog/industry/{industry}")
def catalog_stocks_by_industry(industry: str, limit: int = Query(50, ge=1, le=200)):
    return {"industry": industry, "stocks": get_stocks_by_industry(industry, limit)}


@router.get("/catalog/concepts")
def catalog_concepts():
    return {"items": get_concept_list()}
