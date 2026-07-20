"""股票相关 API"""
from __future__ import annotations

from datetime import date, timedelta
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy import and_, case, func, or_
from sqlalchemy.orm import Session
import threading
import time

from app.db.session import get_db
from app.models.stock import Stock
from app.models.daily_price import DailyPrice
from app.models.financial_metric import FinancialMetric
from app.models.technical_indicator import TechnicalIndicator
from app.api.auth import get_current_admin, get_member_user
from app.models.stock_score import StockScore
from app.models.trade_signal import TradeSignal
from app.models.report import Report
from app.models.research_report import ResearchReport
from app.core.constants import ReportType
from app.services.compliance import signal_display_label, sanitize_nested_payload, sanitize_research_text
from app.services.data_coverage import get_stock_data_coverage
from app.services.data_credibility import (
    DEMO_SCORE_SOURCE,
    include_demo_enabled,
    REAL_SCORE_SOURCE,
    REAL_SIGNAL_SOURCE,
    UNKNOWN_SCORE_SOURCE,
    valuation_readiness,
    build_data_readiness,
    score_is_real,
    score_label,
    research_display_label,
    research_status_for_signal,
    research_status_label,
)
from app.services.company_news_service import get_company_news_summary
from app.services.earnings_signal_service import get_earnings_signal
from app.services.industry_news_service import get_industry_support
from app.services.shareholder_signal_service import get_shareholder_signal
from app.services.volatility_signal_service import get_volatility_signal
from app.services.scoring import (
    _latest_financial_for_stock,
    _previous_financial_for_stock,
    calculate_trend_score_v2,
)
from app.services.score_diagnostics import diagnose_real_scores, diagnose_single_stock_score
from app.services.data_availability import build_availability_ledger

router = APIRouter(prefix="/api/stocks", tags=["股票"])

# ── 内存缓存：诊断汇总 5 分钟 TTL ──
# 单进程多线程（FastAPI 同步路由用 run_in_threadpool）下需加锁，避免读-算-写竞态导致重复计算或读到半写入 dict。
_diag_cache: dict = {}
_DIAG_CACHE_TTL = 300
_diag_cache_lock = threading.Lock()

_RISK_ELEVATED_TYPES = ("REDUCE", "SELL")
_REAL_OBSERVATION_SIGNAL_TYPES = ("REDUCE", "SELL", "DATA_INSUFFICIENT")
_DISPLAY_TIER_LABELS = {
    "formal_real": "正式真实",
    "real_observation": "真实观察",
    "data_quality_limited": "数据质量受限",
    "data_insufficient": "数据不足",
    "demo_only": "仅演示",
}
_READINESS_LABELS = {
    "no_data": "无可用数据",
    "price_only": "仅行情可用",
    "technical_ready": "技术指标已就绪",
    "financial_ready": "财务数据已就绪",
    "score_ready": "真实评分已生成",
    "signal_ready": "真实信号已生成",
    "ready_full": "真实数据完整",
    "demo_only": "仅演示评分",
    "mixed_partial": "部分数据就绪",
}


@router.get("/presets")
def stock_presets(
    db: Session = Depends(get_db),
    user=Depends(get_member_user),
):
    """快速预设接口：返回前10只评分最高的股票（仅数据库查询，无外部API）。

    用于首屏秒加载。使用两步查询策略：先取 top 10 ID，再批量查价格，避免 130 万行 window function。
    """
    latest_date = (
        db.query(func.max(StockScore.score_date))
        .filter(StockScore.score_source == REAL_SCORE_SOURCE)
        .scalar()
    )
    if not latest_date:
        return {"items": [], "source": "presets", "batch_date": None}

    # Step 1: 取评分最高的前10只股票的 ID（快速索引扫描）
    top_ids = [
        row[0]
        for row in db.query(Stock.id)
        .join(StockScore, StockScore.stock_id == Stock.id)
        .filter(
            StockScore.score_source == REAL_SCORE_SOURCE,
            StockScore.score_date == latest_date,
            Stock.status != "DELETED",
        )
        .order_by(StockScore.total_score.desc())
        .limit(10)
        .all()
    ]

    if not top_ids:
        return {"items": [], "source": "presets", "batch_date": str(latest_date)}

    # Step 2: 批量获取最新行情（前10最小数据集）
    price_rows = (
        db.query(DailyPrice)
        .filter(DailyPrice.stock_id.in_(top_ids))
        .order_by(DailyPrice.stock_id, DailyPrice.trade_date.desc())
        .all()
    )
    price_map: dict[int, DailyPrice] = {}
    for p in price_rows:
        if p.stock_id not in price_map or p.trade_date > price_map[p.stock_id].trade_date:
            price_map[p.stock_id] = p

    # Step 3: 批量获取股票和评分
    stock_rows = {s.id: s for s in db.query(Stock).filter(Stock.id.in_(top_ids)).all()}
    score_rows = {
        s.stock_id: s
        for s in db.query(StockScore).filter(
            StockScore.stock_id.in_(top_ids),
            StockScore.score_source == REAL_SCORE_SOURCE,
            StockScore.score_date == latest_date,
        ).all()
    }

    items = []
    for stock_id in top_ids:
        stock = stock_rows.get(stock_id)
        score = score_rows.get(stock_id)
        price = price_map.get(stock_id)
        if not stock or not score:
            continue
        items.append({
            "stock_id": stock.id,
            "symbol": stock.symbol,
            "name": stock.name,
            "market": stock.market,
            "exchange": stock.exchange,
            "industry": stock.industry,
            "total_score": score.total_score,
            "quality_score": score.quality_score,
            "valuation_score": score.valuation_score,
            "growth_score": score.growth_score,
            "trend_score": score.trend_score,
            "risk_score": score.risk_score,
            "rating": score.rating,
            "rating_label": research_status_label(research_status_for_signal(score.rating)),
            "research_status": research_status_for_signal(score.rating),
            "research_status_label": research_status_label(research_status_for_signal(score.rating)),
            "latest_close": price.close if price else None,
            "change_pct": None,
            "pe": price.pe if price else None,
            "pb": price.pb if price else None,
            "score_date": str(score.score_date) if score.score_date else None,
            "score_source": score.score_source,
            "completeness_score": score.completeness_score,
            "calculation_mode": score.calculation_mode,
            "batch_id": score.batch_id,
            "as_of": str(score.as_of) if score.as_of else None,
            "method_version": score.method_version,
            "reason_summary": sanitize_research_text(score.reason_summary) if score.reason_summary else None,
            "missing_fields": score.missing_fields or [],
            "display_tier": "formal_real",
            "display_tier_label": "正式真实",
        })

    count = (
        db.query(func.count(StockScore.id))
        .filter(
            StockScore.score_source == REAL_SCORE_SOURCE,
            StockScore.score_date == latest_date,
        )
        .scalar()
    )

    return {
        "items": items,
        "source": "presets",
        "batch_date": str(latest_date) if latest_date else None,
        "total_scored": count or 0,
        "disclaimer": "预设热门标的，仅研究观察，不构成投资建议。",
    }


def _latest_signal_id_subquery(db: Session, *, real_only: bool, name: str):
    signal_filters = [TradeSignal.signal_source == REAL_SIGNAL_SOURCE] if real_only else []
    latest_signal_date_subquery = (
        db.query(
            TradeSignal.stock_id.label("stock_id"),
            func.max(TradeSignal.signal_date).label("latest_signal_date"),
        )
        .filter(*signal_filters)
        .group_by(TradeSignal.stock_id)
        .subquery(f"{name}_date")
    )
    return (
        db.query(
            TradeSignal.stock_id.label("stock_id"),
            func.max(TradeSignal.id).label("latest_signal_id"),
        )
        .join(
            latest_signal_date_subquery,
            and_(
                TradeSignal.stock_id == latest_signal_date_subquery.c.stock_id,
                TradeSignal.signal_date == latest_signal_date_subquery.c.latest_signal_date,
            ),
        )
        .filter(*signal_filters)
        .group_by(TradeSignal.stock_id)
        .subquery(name)
    )


def _latest_price_id_subquery(db: Session, name: str):
    latest_trade_date_subquery = (
        db.query(
            DailyPrice.stock_id.label("stock_id"),
            func.max(DailyPrice.trade_date).label("latest_trade_date"),
        )
        .group_by(DailyPrice.stock_id)
        .subquery(f"{name}_date")
    )
    return (
        db.query(
            DailyPrice.stock_id.label("stock_id"),
            func.max(DailyPrice.id).label("latest_price_id"),
        )
        .join(
            latest_trade_date_subquery,
            and_(
                DailyPrice.stock_id == latest_trade_date_subquery.c.stock_id,
                DailyPrice.trade_date == latest_trade_date_subquery.c.latest_trade_date,
            ),
        )
        .group_by(DailyPrice.stock_id)
        .subquery(name)
    )


def _resolve_coverage_level(
    *,
    has_price: bool,
    has_financial: bool,
    has_technical: bool,
    has_real_score: bool,
    has_real_signal: bool,
    has_demo_score: bool,
) -> str:
    if not has_price:
        return "no_data"
    if has_real_score and has_real_signal and has_financial and has_technical:
        return "ready_full"
    if has_real_signal and has_real_score:
        return "signal_ready"
    if has_real_score:
        return "score_ready"
    if has_financial and has_technical:
        return "mixed_partial"
    if has_financial:
        return "financial_ready"
    if has_technical:
        return "technical_ready"
    if has_demo_score:
        return "demo_only"
    return "price_only"


def _coverage_payload(
    *,
    price_count: int,
    pe: float | None,
    pb: float | None,
    has_financial: bool,
    has_technical: bool,
    has_real_score: bool,
    has_real_signal: bool,
    has_demo_score: bool,
) -> tuple[str, list[str]]:
    has_price = price_count > 0
    has_valuation = pe is not None or pb is not None
    coverage_level = _resolve_coverage_level(
        has_price=has_price,
        has_financial=has_financial,
        has_technical=has_technical,
        has_real_score=has_real_score,
        has_real_signal=has_real_signal,
        has_demo_score=has_demo_score,
    )
    blocking_reasons: list[str] = []
    if not has_price:
        blocking_reasons.append("行情数据缺失")
    elif price_count < 30:
        blocking_reasons.append("行情记录不足30条")
    if not has_financial:
        blocking_reasons.append("财务数据未刷新")
    if has_price and not has_valuation:
        blocking_reasons.append("PE/PB 估值数据缺失")
    if not has_technical:
        blocking_reasons.append("技术指标未计算")
    if not has_real_score:
        blocking_reasons.append("真实评分未生成")
    if has_real_score and not has_real_signal:
        blocking_reasons.append("真实信号未生成")
    return coverage_level, blocking_reasons


def _display_tier_for_item(
    *,
    score_source: str | None,
    total_score: float | None,
    signal_type: str | None,
    blocking_reasons: list[str],
) -> str:
    if score_source != REAL_SCORE_SOURCE:
        return "demo_only"
    if total_score is None or "行情数据缺失" in blocking_reasons:
        return "data_insufficient"
    critical_blocking = {"行情记录不足30条", "财务数据未刷新", "技术指标未计算"}
    if any(reason in critical_blocking for reason in blocking_reasons):
        return "data_quality_limited"
    if signal_type in _REAL_OBSERVATION_SIGNAL_TYPES or total_score < 55:
        return "real_observation"
    return "formal_real"


def _build_diagnostic_summary_row(db: Session, diagnostics_rows):
    """计算诊断汇总行（5 类计数 + 最高分）。不缓存，由调用方负责 TTL/Lock。"""
    return (
        db.query(
            db.query(func.count(StockScore.id))
            .filter(StockScore.score_source == REAL_SCORE_SOURCE)
            .scalar_subquery()
            .label("real_score_count"),
            db.query(func.count(StockScore.id))
            .filter(StockScore.score_source == DEMO_SCORE_SOURCE)
            .scalar_subquery()
            .label("demo_score_count"),
            func.sum(
                case(
                    (
                        and_(
                            diagnostics_rows.c.score_source == REAL_SCORE_SOURCE,
                            diagnostics_rows.c.total_score.is_not(None),
                            diagnostics_rows.c.price_count >= 30,
                            diagnostics_rows.c.financial_count > 0,
                            diagnostics_rows.c.technical_count > 0,
                            ~func.coalesce(diagnostics_rows.c.real_signal_type, "").in_(_REAL_OBSERVATION_SIGNAL_TYPES),
                            diagnostics_rows.c.total_score >= 55,
                        ),
                        1,
                    ),
                    else_=0,
                )
            ).label("formal_real_count"),
            func.sum(
                case(
                    (
                        and_(
                            diagnostics_rows.c.score_source == REAL_SCORE_SOURCE,
                            diagnostics_rows.c.total_score.is_not(None),
                            diagnostics_rows.c.price_count >= 30,
                            diagnostics_rows.c.financial_count > 0,
                            diagnostics_rows.c.technical_count > 0,
                            or_(
                                diagnostics_rows.c.real_signal_type.in_(_REAL_OBSERVATION_SIGNAL_TYPES),
                                diagnostics_rows.c.total_score < 55,
                            ),
                        ),
                        1,
                    ),
                    else_=0,
                )
            ).label("real_observation_count"),
            func.sum(
                case(
                    (
                        and_(
                            diagnostics_rows.c.score_source == REAL_SCORE_SOURCE,
                            diagnostics_rows.c.total_score.is_not(None),
                            diagnostics_rows.c.price_count > 0,
                            or_(
                                diagnostics_rows.c.price_count < 30,
                                diagnostics_rows.c.financial_count <= 0,
                                diagnostics_rows.c.technical_count <= 0,
                            ),
                        ),
                        1,
                    ),
                    else_=0,
                )
            ).label("data_quality_limited_count"),
            func.sum(
                case(
                    (
                        and_(
                            diagnostics_rows.c.score_source == REAL_SCORE_SOURCE,
                            or_(
                                diagnostics_rows.c.total_score.is_(None),
                                diagnostics_rows.c.price_count <= 0,
                            ),
                        ),
                        1,
                    ),
                    else_=0,
                )
            ).label("data_insufficient_count"),
            func.max(
                case(
                    (diagnostics_rows.c.score_source == REAL_SCORE_SOURCE, diagnostics_rows.c.total_score),
                    else_=None,
                )
            ).label("real_highest_score"),
        )
        .select_from(diagnostics_rows)
        .one()
    )


def _get_diagnostic_summary(db: Session, diagnostics_rows, *, cache_key: tuple) -> object:
    """诊断汇总：5 分钟 TTL 内存缓存 + 线程锁保护读-算-写。

    单进程多线程（FastAPI 同步路由用 run_in_threadpool）下避免竞态导致重复计算或读到半写入 dict。
    """
    with _diag_cache_lock:
        cached = _diag_cache.get("_diag_data")
        if (
            cached
            and cached.get("_key") == cache_key
            and (time.time() - cached.get("_ts", 0)) < _DIAG_CACHE_TTL
        ):
            return cached["_data"]
        row = _build_diagnostic_summary_row(db, diagnostics_rows)
        _diag_cache["_diag_data"] = {"_key": cache_key, "_ts": time.time(), "_data": row}
        return row


@router.get("")
@router.get("/")
def list_stocks(
    market: str | None = Query(None, description="市场: A_SHARE / HK"),
    rating: str | None = Query(None, description="研究评级: BUY / ADD / WATCH / REDUCE / SELL"),
    keyword: str | None = Query(None, description="代码或名称关键词"),
    min_score: float | None = Query(None, description="最低评分"),
    max_score: float | None = Query(None, description="最高评分"),
    sort: str = Query("score_desc", description="排序: score_desc / date_desc / symbol"),
    batch_date: str | None = Query(None, description="指定评分批次 YYYY-MM-DD，默认最新批次"),
    include_demo: bool = Query(False, description="是否包含演示评分"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    user=Depends(get_member_user),
):
    """真实个股评分库列表，聚合股票、评分、信号与最新行情。

    默认仅返回 real_calculated，不返回 quick_seed_demo。
    搜索、市场、评级、min/max_score、批次筛选与排序均在数据库层完成。
    分页在过滤与排序后执行。返回真实 total 与 totalPages。
    """
    include_demo = include_demo_enabled(include_demo)
    # Formal callers use research statuses; legacy rating values remain an
    # internal compatibility adapter at the API boundary.
    rating = {
        "priority_research": "BUY",
        "observe": "WATCH",
        "risk_review": "REDUCE",
        "data_limited": "DATA_INSUFFICIENT",
    }.get(rating, rating)
    latest_real_score_date = (
        db.query(func.max(StockScore.score_date))
        .filter(StockScore.score_source == REAL_SCORE_SOURCE)
        .scalar()
    )
    active_score_date = batch_date or latest_real_score_date
    use_current_batch_path = bool(active_score_date and not include_demo)

    price_stats_subquery = (
        db.query(
            DailyPrice.stock_id.label("stock_id"),
            func.count(DailyPrice.id).label("price_count"),
        )
        .group_by(DailyPrice.stock_id)
        .subquery("price_stats")
    )
    financial_stats_subquery = (
        db.query(
            FinancialMetric.stock_id.label("stock_id"),
            func.count(FinancialMetric.id).label("financial_count"),
        )
        .group_by(FinancialMetric.stock_id)
        .subquery("financial_stats")
    )
    technical_stats_subquery = (
        db.query(
            TechnicalIndicator.stock_id.label("stock_id"),
            func.count(TechnicalIndicator.id).label("technical_count"),
        )
        .group_by(TechnicalIndicator.stock_id)
        .subquery("technical_stats")
    )
    demo_flag_subquery = (
        db.query(
            StockScore.stock_id.label("stock_id"),
            func.max(case((StockScore.score_source == DEMO_SCORE_SOURCE, 1), else_=0)).label("has_demo_score"),
        )
        .group_by(StockScore.stock_id)
        .subquery("demo_score_flags")
    )
    latest_display_score_subquery = (
        db.query(
            StockScore.stock_id.label("stock_id"),
            func.max(StockScore.score_date).label("latest_score_date"),
        )
        .filter(StockScore.score_source.in_([REAL_SCORE_SOURCE, DEMO_SCORE_SOURCE]))
        .group_by(StockScore.stock_id)
        .subquery("latest_display_score")
    )
    diagnostics_rows = (
        db.query(
            Stock.id.label("stock_id"),
            StockScore.score_source.label("score_source"),
            StockScore.total_score.label("total_score"),
            func.coalesce(price_stats_subquery.c.price_count, 0).label("price_count"),
            func.coalesce(financial_stats_subquery.c.financial_count, 0).label("financial_count"),
            func.coalesce(technical_stats_subquery.c.technical_count, 0).label("technical_count"),
            TradeSignal.signal_type.label("real_signal_type"),
        )
        .select_from(latest_display_score_subquery)
        .join(Stock, Stock.id == latest_display_score_subquery.c.stock_id)
        .join(
            StockScore,
            and_(
                StockScore.stock_id == latest_display_score_subquery.c.stock_id,
                StockScore.score_date == latest_display_score_subquery.c.latest_score_date,
            ),
        )
        .outerjoin(price_stats_subquery, price_stats_subquery.c.stock_id == Stock.id)
        .outerjoin(financial_stats_subquery, financial_stats_subquery.c.stock_id == Stock.id)
        .outerjoin(technical_stats_subquery, technical_stats_subquery.c.stock_id == Stock.id)
        .outerjoin(
            TradeSignal,
            and_(
                TradeSignal.stock_id == Stock.id,
                TradeSignal.signal_source == REAL_SIGNAL_SOURCE,
                TradeSignal.signal_date == StockScore.score_date,
            ),
        )
        .subquery("diagnostics_rows")
    )

    if use_current_batch_path:
        core_query = (
            db.query(
                Stock.id.label("stock_id"),
                Stock.symbol,
                Stock.name,
                Stock.market,
                Stock.exchange,
                Stock.industry,
                Stock.status.label("stock_status"),
                StockScore.total_score,
                StockScore.quality_score,
                StockScore.valuation_score,
                StockScore.growth_score,
                StockScore.trend_score,
                StockScore.risk_score,
                StockScore.rating,
                StockScore.score_source,
                StockScore.calculation_mode,
                StockScore.completeness_score,
                StockScore.missing_fields,
                StockScore.batch_id,
                StockScore.as_of,
                StockScore.method_version,
                StockScore.score_date,
                StockScore.reason_summary,
                TradeSignal.signal_type,
                TradeSignal.signal_strength,
                TradeSignal.signal_source,
                TradeSignal.signal_date,
                TradeSignal.logic_json,
                func.coalesce(financial_stats_subquery.c.financial_count, 0).label("financial_count"),
                func.coalesce(technical_stats_subquery.c.technical_count, 0).label("technical_count"),
                func.coalesce(demo_flag_subquery.c.has_demo_score, 0).label("has_demo_score"),
            )
            .select_from(StockScore)
            .join(Stock, Stock.id == StockScore.stock_id)
            .outerjoin(
                TradeSignal,
                and_(
                    TradeSignal.stock_id == Stock.id,
                    TradeSignal.signal_source == REAL_SIGNAL_SOURCE,
                    TradeSignal.signal_date == StockScore.score_date,
                ),
            )
            .outerjoin(financial_stats_subquery, financial_stats_subquery.c.stock_id == Stock.id)
            .outerjoin(technical_stats_subquery, technical_stats_subquery.c.stock_id == Stock.id)
            .outerjoin(demo_flag_subquery, demo_flag_subquery.c.stock_id == Stock.id)
            .filter(
                Stock.status != "DELETED",
                StockScore.score_source == REAL_SCORE_SOURCE,
                StockScore.score_date == active_score_date,
            )
        )
    else:
        latest_score_subquery = (
            db.query(
                StockScore.stock_id.label("stock_id"),
                func.max(StockScore.score_date).label("latest_score_date"),
            )
            .group_by(StockScore.stock_id)
            .subquery("latest_score")
        )
        latest_signal_subquery = _latest_signal_id_subquery(db, real_only=False, name="latest_signal")
        latest_price_subquery = _latest_price_id_subquery(db, "latest_price")
        core_query = (
            db.query(
                Stock.id.label("stock_id"),
                Stock.symbol,
                Stock.name,
                Stock.market,
                Stock.exchange,
                Stock.industry,
                Stock.status.label("stock_status"),
                StockScore.total_score,
                StockScore.quality_score,
                StockScore.valuation_score,
                StockScore.growth_score,
                StockScore.trend_score,
                StockScore.risk_score,
                StockScore.rating,
                StockScore.score_source,
                StockScore.calculation_mode,
                StockScore.completeness_score,
                StockScore.missing_fields,
                StockScore.batch_id,
                StockScore.as_of,
                StockScore.method_version,
                StockScore.score_date,
                StockScore.reason_summary,
                TradeSignal.signal_type,
                TradeSignal.signal_strength,
                TradeSignal.signal_source,
                TradeSignal.signal_date,
                TradeSignal.logic_json,
                DailyPrice.close.label("latest_close"),
                DailyPrice.pe.label("pe"),
                DailyPrice.pb.label("pb"),
                DailyPrice.trade_date.label("trade_date"),
                DailyPrice.turnover_rate,
                func.coalesce(price_stats_subquery.c.price_count, 0).label("price_count"),
                func.coalesce(financial_stats_subquery.c.financial_count, 0).label("financial_count"),
                func.coalesce(technical_stats_subquery.c.technical_count, 0).label("technical_count"),
                func.coalesce(demo_flag_subquery.c.has_demo_score, 0).label("has_demo_score"),
            )
            .select_from(latest_score_subquery)
            .join(Stock, Stock.id == latest_score_subquery.c.stock_id)
            .join(
                StockScore,
                and_(
                    StockScore.stock_id == latest_score_subquery.c.stock_id,
                    StockScore.score_date == latest_score_subquery.c.latest_score_date,
                ),
            )
            .outerjoin(latest_signal_subquery, latest_signal_subquery.c.stock_id == Stock.id)
            .outerjoin(TradeSignal, TradeSignal.id == latest_signal_subquery.c.latest_signal_id)
            .outerjoin(latest_price_subquery, latest_price_subquery.c.stock_id == Stock.id)
            .outerjoin(DailyPrice, DailyPrice.id == latest_price_subquery.c.latest_price_id)
            .outerjoin(price_stats_subquery, price_stats_subquery.c.stock_id == Stock.id)
            .outerjoin(financial_stats_subquery, financial_stats_subquery.c.stock_id == Stock.id)
            .outerjoin(technical_stats_subquery, technical_stats_subquery.c.stock_id == Stock.id)
            .outerjoin(demo_flag_subquery, demo_flag_subquery.c.stock_id == Stock.id)
            .filter(Stock.status != "DELETED")
        )
        if not include_demo:
            core_query = core_query.filter(StockScore.score_source == REAL_SCORE_SOURCE)

    if market:
        core_query = core_query.filter(Stock.market == market)
    if rating:
        core_query = core_query.filter(StockScore.rating == rating)
    if keyword:
        escaped = keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        core_query = core_query.filter(
            (Stock.symbol.like(f"%{escaped}%", escape="\\")) | (Stock.name.like(f"%{escaped}%", escape="\\"))
        )
    if min_score is not None:
        core_query = core_query.filter(StockScore.total_score >= min_score)
    if max_score is not None:
        core_query = core_query.filter(StockScore.total_score <= max_score)
    if batch_date and not use_current_batch_path:
        core_query = core_query.filter(StockScore.score_date == batch_date)

    filtered_rows = (
        core_query.with_entities(
            Stock.id.label("stock_id"),
            Stock.symbol.label("symbol"),
            Stock.market.label("market"),
            StockScore.total_score.label("total_score"),
            StockScore.rating.label("rating"),
            StockScore.score_source.label("score_source"),
            TradeSignal.signal_type.label("signal_type"),
        )
        .order_by(None)
        .subquery("filtered_stock_rows")
    )
    filtered_summary_row = (
        db.query(
            func.count(filtered_rows.c.stock_id).label("total"),
            func.sum(case((filtered_rows.c.market == "A_SHARE", 1), else_=0)).label("a_share"),
            func.sum(case((filtered_rows.c.market == "HK", 1), else_=0)).label("hk"),
            func.max(case((filtered_rows.c.score_source == REAL_SCORE_SOURCE, filtered_rows.c.total_score), else_=None)).label("highest_score"),
            func.sum(
                case(
                    (
                        and_(
                            filtered_rows.c.score_source == REAL_SCORE_SOURCE,
                            func.coalesce(filtered_rows.c.signal_type, filtered_rows.c.rating).in_(_RISK_ELEVATED_TYPES),
                        ),
                        1,
                    ),
                    else_=0,
                )
            ).label("risk_elevated"),
        )
        .select_from(filtered_rows)
        .one()
    )
    # ── 诊断汇总缓存 (5分钟TTL, 避免每次请求都重算复杂聚合) ──
    _cache_key = (str(latest_real_score_date), str(batch_date), include_demo)
    diagnostics_summary_row = _get_diagnostic_summary(db, diagnostics_rows, cache_key=_cache_key)

    total = int(filtered_summary_row.total or 0)
    a_share = int(filtered_summary_row.a_share or 0)
    hk = int(filtered_summary_row.hk or 0)
    highest_score = float(filtered_summary_row.highest_score or 0)
    risk_elevated_count = int(filtered_summary_row.risk_elevated or 0)

    if sort == "date_desc":
        order_cols = [StockScore.score_date.desc().nullslast(), Stock.symbol.asc()]
    elif sort == "symbol":
        order_cols = [Stock.symbol.asc(), StockScore.score_date.desc().nullslast()]
    else:
        order_cols = [
            StockScore.total_score.desc().nullslast(),
            StockScore.score_date.desc().nullslast(),
            Stock.symbol.asc(),
        ]
    if not use_current_batch_path:
        order_cols = [case((StockScore.score_source == REAL_SCORE_SOURCE, 1), else_=0).desc(), *order_cols]

    rows = (
        core_query.order_by(*order_cols)
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    # ── 兜底：评分数据为空时展示所有 ACTIVE 股票（如港股） ──
    # 仅查 Stock 基本信息，不 join DailyPrice（避免每只股票的 N 条行情膨胀成 N 行）；
    # 行情字段在下游 price_payload 缺省回 None，符合"无评分无行情"的兜底展示语义。
    _fallback_mode = total == 0 and use_current_batch_path
    if _fallback_mode:
        fb_query = (
            db.query(
                Stock.id.label("stock_id"),
                Stock.symbol.label("symbol"),
                Stock.name.label("name"),
                Stock.market.label("market"),
                Stock.exchange.label("exchange"),
                Stock.industry.label("industry"),
                Stock.status.label("stock_status"),
            )
            .filter(Stock.status == "ACTIVE")
        )
        if market:
            fb_query = fb_query.filter(Stock.market == market)
        if keyword:
            escaped = keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            fb_query = fb_query.filter(
                (Stock.symbol.like(f"%{escaped}%", escape="\\")) | (Stock.name.like(f"%{escaped}%", escape="\\"))
            )
        fb_total = fb_query.count()
        rows = fb_query.order_by(Stock.symbol.asc()).offset((page - 1) * page_size).limit(page_size).all()
        total = fb_total
        if fb_total > 0:
            use_current_batch_path = False
    # ── 兜底结束 ──

    page_price_by_stock_id: dict[int, dict[str, object]] = {}
    if use_current_batch_path and rows:
        page_stock_ids = [row.stock_id for row in rows]
        latest_page_trade_date_subquery = (
            db.query(
                DailyPrice.stock_id.label("stock_id"),
                func.max(DailyPrice.trade_date).label("latest_trade_date"),
            )
            .filter(DailyPrice.stock_id.in_(page_stock_ids))
            .group_by(DailyPrice.stock_id)
            .subquery("page_latest_trade_date")
        )
        latest_page_price_subquery = (
            db.query(
                DailyPrice.stock_id.label("stock_id"),
                func.max(DailyPrice.id).label("latest_price_id"),
            )
            .join(
                latest_page_trade_date_subquery,
                and_(
                    DailyPrice.stock_id == latest_page_trade_date_subquery.c.stock_id,
                    DailyPrice.trade_date == latest_page_trade_date_subquery.c.latest_trade_date,
                ),
            )
            .group_by(DailyPrice.stock_id)
            .subquery("page_latest_price")
        )
        previous_page_trade_date_subquery = (
            db.query(
                DailyPrice.stock_id.label("stock_id"),
                func.max(DailyPrice.trade_date).label("previous_trade_date"),
            )
            .join(
                latest_page_trade_date_subquery,
                and_(
                    DailyPrice.stock_id == latest_page_trade_date_subquery.c.stock_id,
                    DailyPrice.trade_date < latest_page_trade_date_subquery.c.latest_trade_date,
                ),
            )
            .group_by(DailyPrice.stock_id)
            .subquery("page_previous_trade_date")
        )
        previous_page_price_subquery = (
            db.query(
                DailyPrice.stock_id.label("stock_id"),
                DailyPrice.close.label("previous_close"),
            )
            .join(
                previous_page_trade_date_subquery,
                and_(
                    DailyPrice.stock_id == previous_page_trade_date_subquery.c.stock_id,
                    DailyPrice.trade_date == previous_page_trade_date_subquery.c.previous_trade_date,
                ),
            )
            .subquery("page_previous_price")
        )
        page_price_count_subquery = (
            db.query(
                DailyPrice.stock_id.label("stock_id"),
                func.count(DailyPrice.id).label("price_count"),
            )
            .filter(DailyPrice.stock_id.in_(page_stock_ids))
            .group_by(DailyPrice.stock_id)
            .subquery("page_price_count")
        )
        page_price_rows = (
            db.query(
                DailyPrice.stock_id.label("stock_id"),
                DailyPrice.close.label("latest_close"),
                DailyPrice.pe.label("pe"),
                DailyPrice.pb.label("pb"),
                DailyPrice.trade_date.label("trade_date"),
                DailyPrice.turnover_rate.label("turnover_rate"),
                previous_page_price_subquery.c.previous_close,
                func.coalesce(page_price_count_subquery.c.price_count, 0).label("price_count"),
            )
            .select_from(latest_page_price_subquery)
            .join(DailyPrice, DailyPrice.id == latest_page_price_subquery.c.latest_price_id)
            .outerjoin(previous_page_price_subquery, previous_page_price_subquery.c.stock_id == DailyPrice.stock_id)
            .outerjoin(page_price_count_subquery, page_price_count_subquery.c.stock_id == DailyPrice.stock_id)
            .all()
        )
        page_price_by_stock_id = {
            row.stock_id: {
                "latest_close": row.latest_close,
                "pe": row.pe,
                "pb": row.pb,
                "trade_date": row.trade_date,
                "turnover_rate": row.turnover_rate,
                "previous_close": row.previous_close,
                "price_count": int(row.price_count or 0),
            }
            for row in page_price_rows
        }

    items = []
    for row in rows:
        price_payload = page_price_by_stock_id.get(
            row.stock_id,
            {
                "latest_close": getattr(row, "latest_close", None),
                "pe": getattr(row, "pe", None),
                "pb": getattr(row, "pb", None),
                "trade_date": getattr(row, "trade_date", None),
                "turnover_rate": getattr(row, "turnover_rate", None),
                "previous_close": getattr(row, "previous_close", None),
                "price_count": int(getattr(row, "price_count", 0) or 0),
            },
        )
        # 安全取值 — 兜底行可能缺少评分/信号字段
        logic_json = getattr(row, "logic_json", None)
        qs = getattr(row, "quality_score", None)
        rs = getattr(row, "risk_score", None)
        gs = getattr(row, "growth_score", None)
        ts = getattr(row, "trend_score", None)
        tsig = getattr(row, "signal_type", None)
        tsig_src = getattr(row, "signal_source", None)
        tscore = getattr(row, "total_score", None)
        vs = getattr(row, "valuation_score", None)
        ssrc = getattr(row, "score_source", None)
        calculation_mode = getattr(row, "calculation_mode", None) or "unknown"
        completeness_score = getattr(row, "completeness_score", None)
        missing_fields = getattr(row, "missing_fields", None) or []
        score_batch_id = getattr(row, "batch_id", None)
        fin_cnt = getattr(row, "financial_count", 0) or 0
        tech_cnt = getattr(row, "technical_count", 0) or 0
        demo_cnt = getattr(row, "has_demo_score", 0) or 0
        reason = getattr(row, "reason_summary", None)
        sdate = getattr(row, "score_date", None)
        score_as_of = getattr(row, "as_of", None) or sdate
        method_version = getattr(row, "method_version", None)
        sigdate = getattr(row, "signal_date", None)
        rating = getattr(row, "rating", None)
        sigstrength = getattr(row, "signal_strength", None)

        price_change = None
        if logic_json and isinstance(logic_json, dict):
            raw_change = logic_json.get("change_pct")
            if isinstance(raw_change, (int, float)):
                price_change = raw_change
        if price_change is None:
            latest_close = price_payload.get("latest_close")
            previous_close = price_payload.get("previous_close")
            if isinstance(latest_close, (int, float)) and isinstance(previous_close, (int, float)) and previous_close != 0:
                price_change = round((latest_close / previous_close - 1) * 100, 4)

        risk_flags = []
        stock_name = row.name or ""
        stock_status = (getattr(row, "stock_status", "") or "").upper()
        if "ST" in stock_name.upper():
            risk_flags.append("ST/风险警示")
        if "退" in stock_name or stock_status == "DELISTED":
            risk_flags.append("退市风险")
        if isinstance(price_payload["turnover_rate"], (int, float)) and price_payload["turnover_rate"] < 0.2:
            risk_flags.append("流动性风险")
        if isinstance(price_payload["pe"], (int, float)) and price_payload["pe"] >= 60:
            risk_flags.append("估值偏高")
        if isinstance(price_payload["pe"], (int, float)) and price_payload["pe"] < 0:
            risk_flags.append("亏损状态")
        if isinstance(qs, (int, float)) and qs < 10:
            risk_flags.append("财务质量偏弱")
        if isinstance(rs, (int, float)) and rs < 4:
            risk_flags.append("风险评分偏低")
        if isinstance(gs, (int, float)) and gs < 5:
            risk_flags.append("成长动能不足")
        if isinstance(ts, (int, float)) and ts < 5:
            risk_flags.append("趋势走弱")
        if tsig in ("REDUCE", "SELL"):
            risk_flags.append("风险升高")

        missing = []
        if tscore is None:
            missing.append("总分")
        if qs is None:
            missing.append("质量")
        if vs is None:
            missing.append("估值")
        if missing:
            risk_flags.append(f"数据缺失({','.join(missing)})")
        risk_flags.append("宏观/行业变化需关注")

        coverage_level, blocking_reasons = _coverage_payload(
            price_count=int(price_payload["price_count"] or 0),
            pe=price_payload["pe"],
            pb=price_payload["pb"],
            has_financial=bool(fin_cnt),
            has_technical=bool(tech_cnt),
            has_real_score=ssrc == REAL_SCORE_SOURCE,
            has_real_signal=bool(tsig and tsig_src == REAL_SIGNAL_SOURCE),
            has_demo_score=bool(demo_cnt),
        )
        display_tier = _display_tier_for_item(
            score_source=ssrc,
            total_score=tscore,
            signal_type=tsig,
            blocking_reasons=blocking_reasons,
        )
        items.append(
            {
                "stock_id": row.stock_id,
                "symbol": row.symbol,
                "name": sanitize_research_text(row.name or ""),
                "market": getattr(row, "market", None),
                "exchange": getattr(row, "exchange", None),
                "industry": sanitize_research_text(getattr(row, "industry", None)) if getattr(row, "industry", None) else None,
                "rating_label": research_status_label(research_status_for_signal(rating or tsig)) if ssrc == REAL_SCORE_SOURCE else score_label(ssrc),
                "research_status": research_status_for_signal(rating or tsig),
                "research_status_label": research_status_label(research_status_for_signal(rating or tsig)),
                "signal_label": research_status_label(research_status_for_signal(tsig)) if tsig else None,
                "total_score": tscore if ssrc == REAL_SCORE_SOURCE else None,
                "quality_score": qs if ssrc == REAL_SCORE_SOURCE else None,
                "valuation_score": vs if ssrc == REAL_SCORE_SOURCE else None,
                "growth_score": gs if ssrc == REAL_SCORE_SOURCE else None,
                "trend_score": ts if ssrc == REAL_SCORE_SOURCE else None,
                "risk_score": rs if ssrc == REAL_SCORE_SOURCE else None,
                "latest_close": price_payload["latest_close"],
                "change_pct": price_change,
                "updated_at": str(sdate or sigdate or price_payload["trade_date"]) if (sdate or sigdate or price_payload["trade_date"]) else None,
                "score_date": str(sdate) if sdate else None,
                "signal_date": str(sigdate) if sigdate else None,
                "reason_summary": "该股票暂无真实评分，数据待补齐" if ssrc != REAL_SCORE_SOURCE else sanitize_research_text(reason),
                "score_source": ssrc or UNKNOWN_SCORE_SOURCE,
                "score_label": score_label(ssrc),
                "calculation_mode": calculation_mode,
                "completeness_score": completeness_score,
                "missing_fields": missing_fields,
                "method_version": method_version,
                "batch_id": score_batch_id,
                "as_of": str(score_as_of) if score_as_of else None,
                "data_status": "available" if calculation_mode == "full_fundamental" else "partial" if calculation_mode in {"partial_fundamental", "price_driven"} else "insufficient",
                "signal_scope": "research_only",
                "valuation_status": valuation_readiness(price_payload["pe"], price_payload["pb"]),
                "risk_flags": risk_flags[:3],
                "coverage_level": coverage_level,
                "readiness_label": _READINESS_LABELS.get(coverage_level, coverage_level),
                "display_tier": display_tier,
                "display_tier_label": _DISPLAY_TIER_LABELS.get(display_tier, display_tier),
                "primary_low_score_reason": (
                    (blocking_reasons or [None])[0]
                    or ("估值字段缺失" if price_payload["pe"] is None and price_payload["pb"] is None else None)
                    or ("行业标签缺失" if not getattr(row, "industry", None) else None)
                    or ("质量评分偏低" if isinstance(qs, (int, float)) and qs < 12 else None)
                    or ("估值性价比不足" if isinstance(vs, (int, float)) and vs < 8 else None)
                    or ("成长动能偏弱" if isinstance(gs, (int, float)) and gs < 8 else None)
                    or ("趋势评分偏低" if isinstance(ts, (int, float)) and ts < 8 else None)
                    or ("风险承压" if isinstance(rs, (int, float)) and rs < 5 else None)
                    or ("评分结构正常" if ssrc == REAL_SCORE_SOURCE else "暂无正式评分")
                ),
                "blocking_reasons": blocking_reasons,
            }
        )

    total_pages = (total + page_size - 1) // page_size if total and page_size else 0
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "batch_date": str(latest_real_score_date) if latest_real_score_date else None,
        "sort": sort,
        "real_calculated_count": int(diagnostics_summary_row.real_score_count or 0),
        "items": items,
        "summary": {
            "rated_stocks": total,
            "rated_records_total": total,
            "current_result_count": total,
            "current_page_count": len(items),
            "current_page_items_count": len(items),
            "a_share": a_share,
            "hk": hk,
            "highest_score": round(highest_score, 1) if highest_score else 0,
            "risk_elevated": risk_elevated_count,
            "real_score_count": int(diagnostics_summary_row.real_score_count or 0),
            "demo_score_count": int(diagnostics_summary_row.demo_score_count or 0),
            "formal_real_count": int(diagnostics_summary_row.formal_real_count or 0),
            "real_observation_count": int(diagnostics_summary_row.real_observation_count or 0),
            "data_quality_limited_count": int(diagnostics_summary_row.data_quality_limited_count or 0),
            "data_insufficient_count": int(diagnostics_summary_row.data_insufficient_count or 0),
            "real_highest_score": round(float(diagnostics_summary_row.real_highest_score or 0), 1) if diagnostics_summary_row.real_highest_score else 0,
            "include_demo": include_demo,
        },
        "data_status": "available" if items and all(item.get("calculation_mode") == "full_fundamental" for item in items) else "partial" if items else "insufficient",
        "calculation_mode": "mixed" if len({item.get("calculation_mode") for item in items}) > 1 else (items[0].get("calculation_mode") if items else "insufficient"),
        "as_of": str(latest_real_score_date) if latest_real_score_date else None,
        "batch_id": f"score-{latest_real_score_date}" if latest_real_score_date else None,
        "source": "database",
        "coverage": (sum((item.get("completeness_score") or 0) for item in items) / len(items)) if items else 0,
        "missing_fields": sorted({field for item in items for field in (item.get("missing_fields") or [])}),
        "is_stale": False,
        "method_version": next((item.get("method_version") for item in items if item.get("method_version")), None),
        "confidence": (sum((item.get("completeness_score") or 0) for item in items) / len(items)) if items else 0,
    }


@router.get("/availability")
def stock_availability(
    include_items: bool = Query(True, description="是否返回逐证券 availability 明细"),
    db: Session = Depends(get_db),
    user=Depends(get_member_user),
):
    """Return the read-only all-universe availability ledger for research users."""
    return build_availability_ledger(db, include_items=include_items)


@router.get("/search")
def search_stocks(
    keyword: str = Query(..., description="股票代码/名称/关键词"),
    market: str = Query(None, description="市场: A_SHARE / HK"),
    db: Session = Depends(get_db),
):
    """
    搜索股票（三级降级）
    1. 本地数据库
    2. 预置股票宇宙（268 只）
    3. 公开数据源实时 API（任意股票）
    """
    query = db.query(Stock).filter(Stock.status == "ACTIVE")
    if market:
        query = query.filter(Stock.market == market)
    query = query.filter(
        (Stock.symbol.contains(keyword)) | (Stock.name.contains(keyword))
    )
    stocks = query.limit(20).all()

    # 本地无结果时，从预置股票宇宙中查找并自动入库
    if not stocks:
        from app.stock_universe import search_stocks_local
        candidates = search_stocks_local(keyword, market=market, limit=10)
        for c in candidates:
            existing = db.query(Stock).filter(Stock.symbol == c["symbol"]).first()
            if existing:
                stocks.append(existing)
            else:
                new_stock = Stock(
                    symbol=c["symbol"],
                    name=c["name"],
                    market=c["market"],
                    exchange=c["exchange"],
                    industry=c.get("industry"),
                    sector=c.get("sector"),
                    status="ACTIVE",
                )
                db.add(new_stock)
                db.flush()
                stocks.append(new_stock)
        if stocks:
            db.commit()

    # 仍然无结果时，从东方财富实时 API 搜索
    # ⚠️ DEPRECATED: 此处使用东方财富 searchapi 是旧口径残留。
    # 新数据路径已迁移至 tushare_provider / ifind_provider（见 app/services/data_provider/）。
    # 本段仅作为 DB 无匹配时的兜底搜索保留，token 为东方财富公开搜索 API 的固定凭据（非私密）。
    # 后续应迁移至 provider_router 统一搜索接口，删除此处硬编码。
    if not stocks:
        try:
            from app.data_providers.http_client import get_json
            import logging
            logger = logging.getLogger(__name__)
            # 东方财富公开搜索 API（固定 token，非私密凭据）
            _EM_SEARCH_TOKEN = "D43BF722C8E33BDC906FB84D85E326E8"
            url = f"https://searchapi.eastmoney.com/api/suggest/get?input={keyword}&type=14&token={_EM_SEARCH_TOKEN}&count=10"
            data = get_json(url, timeout=5)
            items = data.get("QuotationCodeTable", {}).get("Data", []) or []
            for item in items:
                code = item.get("Code", "")
                name = item.get("Name", "")
                market_type = item.get("MktNum", "")
                if not code or not name:
                    continue
                # 判断市场
                if market_type == "1" or code.startswith(("6", "5", "9")):
                    stk_market, exchange = "A_SHARE", "SH"
                elif market_type == "0" or code.startswith(("0", "3")):
                    stk_market, exchange = "A_SHARE", "SZ"
                elif market_type in ("2", "128"):
                    stk_market, exchange = "HK", "HK"
                else:
                    stk_market, exchange = "A_SHARE", "SZ"
                if market and stk_market != market:
                    continue
                # 检查是否已存在
                existing = db.query(Stock).filter(Stock.symbol == code).first()
                if existing:
                    stocks.append(existing)
                else:
                    new_stock = Stock(
                        symbol=code, name=name, market=stk_market,
                        exchange=exchange, industry="", status="ACTIVE",
                    )
                    db.add(new_stock)
                    db.flush()
                    stocks.append(new_stock)
            if stocks:
                db.commit()
                logger.info(f"公开数据源搜索 '{keyword}' 找到 {len(stocks)} 只")
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning(f"公开数据源搜索 API 失败: {e}")

    return [
        {
            "id": s.id,
            "symbol": s.symbol,
            "name": s.name,
            "market": s.market,
            "exchange": s.exchange,
            "industry": s.industry,
        }
        for s in stocks
    ]


@router.get("/available-for-backtest")
def get_available_for_backtest(
    market: str = Query("A_SHARE", description="市场: A_SHARE / HK"),
    min_price_count: int = Query(30, ge=1, le=3650),
    min_date_range_days: int = Query(0, ge=0, le=3650),
    start_date: str | None = Query(None),
    end_date: str | None = Query(None),
    limit: int = Query(12, ge=1, le=50),
    db: Session = Depends(get_db),
    user=Depends(get_member_user),
):
    full_threshold = max(120, min_price_count)
    basic_threshold = max(60, min_price_count)
    preview_threshold = max(30, min_price_count)
    price_filters = [DailyPrice.stock_id == Stock.id]
    if start_date:
        price_filters.append(DailyPrice.trade_date >= start_date)
    if end_date:
        price_filters.append(DailyPrice.trade_date <= end_date)

    stock_rows = (
        db.query(
            Stock.id.label("stock_id"),
            Stock.symbol.label("stock_code"),
            Stock.name.label("stock_name"),
            Stock.market,
            Stock.industry,
            func.min(DailyPrice.trade_date).label("available_start_date"),
            func.max(DailyPrice.trade_date).label("available_end_date"),
            func.count(DailyPrice.id).label("price_count"),
        )
        .outerjoin(DailyPrice, and_(*price_filters))
        .filter(Stock.market == market, Stock.status == "ACTIVE")
        .group_by(Stock.id, Stock.symbol, Stock.name, Stock.market, Stock.industry)
        .order_by(func.count(DailyPrice.id).desc(), Stock.symbol.asc())
        .all()
    )

    def classify_support(price_count: int, available_start, available_end):
        if price_count <= 0:
            return (
                "no_price",
                False,
                "当前日期范围内暂无可用行情样本，暂时无法进行回测。",
                "暂无可用行情样本，请调整日期范围或等待数据刷新。",
            )

        range_days = 0
        if available_start and available_end:
            range_days = max((available_end - available_start).days, 0)
        if min_date_range_days and range_days < min_date_range_days:
            return (
                "insufficient",
                False,
                f"已有 {price_count} 条行情，但覆盖天数仅 {range_days} 天，暂不满足回测范围要求。",
                f"样本覆盖天数不足，至少需要 {min_date_range_days} 天。",
            )
        if price_count >= full_threshold:
            return ("full", True, f"已有 {price_count} 条真实行情样本，可进行完整回测观察。", None)
        if price_count >= basic_threshold:
            return ("basic", True, f"已有 {price_count} 条真实行情样本，可进行基础回测观察。", None)
        if price_count >= preview_threshold:
            return ("preview", True, f"已有 {price_count} 条真实行情样本，仅建议做预览回测，不代表完整结论。", None)
        return (
            "insufficient",
            False,
            f"当前仅有 {price_count} 条真实行情样本，暂时无法完成回测。",
            f"真实行情样本不足，至少需要 {preview_threshold} 条。",
        )

    items = []
    for row in stock_rows:
        has_financial = db.query(FinancialMetric.id).filter(FinancialMetric.stock_id == row.stock_id).first() is not None
        has_technical = db.query(TechnicalIndicator.id).filter(TechnicalIndicator.stock_id == row.stock_id).first() is not None
        price_count = int(row.price_count or 0)
        support_level, supports_backtest, reason, missing_reason = classify_support(
            price_count,
            row.available_start_date,
            row.available_end_date,
        )
        items.append(
            {
                "stock_code": row.stock_code,
                "stock_name": sanitize_research_text(row.stock_name),
                "market": row.market,
                "industry": sanitize_research_text(row.industry) if row.industry else None,
                "available_start_date": _as_str(row.available_start_date),
                "available_end_date": _as_str(row.available_end_date),
                "price_count": price_count,
                "supports_backtest": supports_backtest,
                "support_level": support_level,
                "reason": reason,
                "missing_reason": missing_reason,
                "supports_report": bool(price_count > 0),
                "supports_watchlist": True,
                "has_financial_snapshot": has_financial,
                "has_technical_snapshot": has_technical,
            }
        )

    level_order = {"full": 0, "basic": 1, "preview": 2, "insufficient": 3, "no_price": 4}
    items.sort(key=lambda item: (level_order.get(item["support_level"], 9), -item["price_count"], item["stock_code"]))
    full_items = [item for item in items if item["support_level"] == "full"]
    basic_items = [item for item in items if item["support_level"] == "basic"]
    preview_items = [item for item in items if item["support_level"] == "preview"]
    unsupported = [item for item in items if item["support_level"] in {"insufficient", "no_price"}]
    price_stock_count = sum(1 for item in items if item["price_count"] > 0)
    return {
        "market": market,
        "total_price_stocks": price_stock_count,
        "supported_count": len(full_items) + len(basic_items) + len(preview_items),
        "full_count": len(full_items),
        "basic_count": len(basic_items),
        "preview_count": len(preview_items),
        "partial_count": len(preview_items),
        "unsupported_count": len(unsupported),
        "requirements": {
            "full_backtest_min_price_count": full_threshold,
            "basic_backtest_min_price_count": basic_threshold,
            "preview_min_price_count": preview_threshold,
            "min_date_range_days": min_date_range_days,
        },
        "items": items[:limit],
        "unavailable_examples": unsupported[: min(8, len(unsupported))],
        "summary": {
            "market": market,
            "supported_count": len(full_items) + len(basic_items) + len(preview_items),
            "full_count": len(full_items),
            "basic_count": len(basic_items),
            "preview_count": len(preview_items),
            "unsupported_count": len(unsupported),
            "price_stock_count": price_stock_count,
            "financial_coverage_count": sum(1 for item in items if item["has_financial_snapshot"]),
            "technical_coverage_count": sum(1 for item in items if item["has_technical_snapshot"]),
            "diagnosis": "回测可用性按真实行情样本分层判断；财务和技术快照仅用于说明覆盖状态，不再阻断回测入口。",
        },
    }


@router.post("/sync")
def sync_stocks(
    market: str = Query("ALL", description="同步市场: A_SHARE / HK / ALL"),
    db: Session = Depends(get_db),
    user=Depends(get_current_admin),
):
    """从公开数据源同步全部股票列表到数据库"""
    from app.services.stock_sync import sync_stock_list
    result = sync_stock_list(db, market=market)
    return {
        "status": "ok",
        "message": f"同步完成: 新增 {result['added']}，更新 {result['updated']}，共 {result['total']}",
        **result,
    }


@router.get("/count")
def stock_count(db: Session = Depends(get_db)):
    """获取数据库中的股票数量"""
    total = db.query(Stock).filter(Stock.status == "ACTIVE").count()
    a_share = db.query(Stock).filter(Stock.status == "ACTIVE", Stock.market == "A_SHARE").count()
    hk = db.query(Stock).filter(Stock.status == "ACTIVE", Stock.market == "HK").count()
    return {"total": total, "a_share": a_share, "hk": hk}


@router.post("/data/fetch")
def add_stock_and_fetch(
    symbol: str = Query(..., description="股票代码，如 600519 或 00700"),
    db: Session = Depends(get_db),
    user=Depends(get_member_user),
):
    """添加股票并获取行情/财务/评分/信号数据（支持任意A股/港股）"""
    import numpy as np
    from app.data_providers import get_provider
    from app.services.scoring import calculate_quality_score, calculate_valuation_score, calculate_growth_score, calculate_trend_score, calculate_risk_score, get_rating
    from app.services.signal import determine_signal_type, calculate_position, calculate_prices

    provider = get_provider()
    today = date.today()

    # 检查股票是否已存在
    stock = db.query(Stock).filter(Stock.symbol == symbol).first()
    if not stock:
        # 判断市场
        if len(symbol) == 5 and symbol.isdigit():
            market, exchange = "HK", "HK"
            currency = "HKD"
        elif symbol.startswith(("6", "5")):
            market, exchange = "A_SHARE", "SH"
            currency = "CNY"
        else:
            market, exchange = "A_SHARE", "SZ"
            currency = "CNY"

        stock = Stock(
            symbol=symbol,
            name=symbol,  # 先用代码作为名称
            market=market,
            exchange=exchange,
            currency=currency,
            status="ACTIVE",
        )
        db.add(stock)
        db.flush()

    stock_id = stock.id
    results = {"symbol": symbol, "steps": []}

    # 1. 获取行情数据
    try:
        start = today - timedelta(days=180)
        df = provider.fetch_daily_prices(symbol, start, today)
        if not df.empty:
            price_count = 0
            for _, row in df.iterrows():
                trade_date = row["trade_date"]
                if hasattr(trade_date, "date"):
                    trade_date = trade_date.date()
                existing = db.query(DailyPrice).filter(
                    DailyPrice.stock_id == stock_id,
                    DailyPrice.trade_date == trade_date
                ).first()
                if not existing:
                    # 安全取值：None 时不 round，避免 TypeError
                    def _safe_round(val, ndigits):
                        return round(val, ndigits) if val is not None else None

                    dp = DailyPrice(
                        stock_id=stock_id,
                        trade_date=trade_date,
                        open=_safe_round(row.get("open"), 2),
                        high=_safe_round(row.get("high"), 2),
                        low=_safe_round(row.get("low"), 2),
                        close=_safe_round(row.get("close"), 2),
                        volume=_safe_round(row.get("volume"), 0) or 0,
                        turnover=_safe_round(row.get("turnover"), 0) or 0,
                    )
                    db.add(dp)
                    price_count += 1
            db.commit()

            # 更新股票名称（从行情数据获取）
            if stock.name == symbol:
                try:
                    quote = provider.fetch_realtime_quote(symbol)
                    # 名称可能在其他地方获取
                except Exception:
                    pass

            results["steps"].append(f"行情数据: {price_count}条")
        else:
            results["steps"].append("行情数据: 无数据")
    except Exception as e:
        results["steps"].append(f"行情数据: 获取失败({str(e)[:50]})")

    # 2. 获取财务数据
    try:
        df = provider.fetch_financial_metrics(symbol)
        if not df.empty:
            fin_count = 0
            for _, row in df.iterrows():
                existing = db.query(FinancialMetric).filter(
                    FinancialMetric.stock_id == stock_id,
                    FinancialMetric.report_period == row.get("report_period", "")
                ).first()
                if not existing:
                    from app.seed import _safe_round
                    fm = FinancialMetric(
                        stock_id=stock_id,
                        report_period=row.get("report_period", ""),
                        revenue=_safe_round(row.get("revenue"), 2),
                        revenue_yoy=_safe_round(row.get("revenue_yoy"), 2),
                        net_profit=_safe_round(row.get("net_profit"), 2),
                        net_profit_yoy=_safe_round(row.get("net_profit_yoy"), 2),
                        gross_margin=_safe_round(row.get("gross_margin"), 2),
                        net_margin=_safe_round(row.get("net_margin"), 2),
                        roe=_safe_round(row.get("roe"), 2),
                        roa=_safe_round(row.get("roa"), 2),
                        debt_ratio=_safe_round(row.get("debt_ratio"), 2),
                        operating_cashflow=_safe_round(row.get("operating_cashflow"), 2),
                        eps=_safe_round(row.get("eps"), 2),
                        book_value_per_share=_safe_round(row.get("book_value_per_share"), 2),
                    )
                    db.add(fm)
                    fin_count += 1
            db.commit()
            results["steps"].append(f"财务数据: {fin_count}条")
        else:
            results["steps"].append("财务数据: 无数据")
    except Exception as e:
        results["steps"].append(f"财务数据: 获取失败({str(e)[:50]})")

    # 3. 计算技术指标
    try:
        prices = db.query(DailyPrice).filter(DailyPrice.stock_id == stock_id).order_by(DailyPrice.trade_date).all()
        if len(prices) >= 20:
            closes = [p.close for p in prices]
            volumes = [p.volume for p in prices]
            last_p = prices[-1]
            i = len(prices) - 1

            ma5 = np.mean(closes[max(0, i-4):i+1]) if i >= 4 else None
            ma10 = np.mean(closes[max(0, i-9):i+1]) if i >= 9 else None
            ma20 = np.mean(closes[max(0, i-19):i+1])
            ma60 = np.mean(closes[max(0, i-59):i+1]) if i >= 59 else None
            ma120 = np.mean(closes[max(0, i-119):i+1]) if i >= 119 else None
            vol_ma5 = np.mean(volumes[max(0, i-4):i+1])
            vol_ma20 = np.mean(volumes[max(0, i-19):i+1])
            volume_ratio_5_20 = (vol_ma5 / vol_ma20) if vol_ma20 else None

            # EMA 计算
            def _ema(data, period):
                ema_vals = [data[0]]
                k = 2 / (period + 1)
                for v in data[1:]:
                    ema_vals.append(v * k + ema_vals[-1] * (1 - k))
                return ema_vals

            ema12_arr = _ema(closes, 12)
            ema26_arr = _ema(closes, 26) if len(closes) >= 26 else ema12_arr
            dif_arr = [ema12_arr[j] - ema26_arr[j] for j in range(len(closes))]
            dea_arr = _ema(dif_arr, 9)
            macd = dif_arr[-1]
            macd_signal = dea_arr[-1]

            # RSI14 计算
            if len(closes) >= 15:
                deltas = [closes[j] - closes[j-1] for j in range(1, len(closes))]
                gains = [d if d > 0 else 0 for d in deltas[-14:]]
                losses = [-d if d < 0 else 0 for d in deltas[-14:]]
                avg_gain = np.mean(gains)
                avg_loss = np.mean(losses)
                rsi14 = round(100 - 100 / (1 + avg_gain / avg_loss), 2) if avg_loss > 0 else (100.0 if avg_gain > 0 else 50.0)
            else:
                rsi14 = None

            # 布林带计算 (MA20 ± 2σ)
            boll_std = np.std(closes[max(0, i-19):i+1], ddof=1)
            boll_upper = ma20 + 2 * boll_std
            boll_lower = ma20 - 2 * boll_std

            weekly_volatility_candidate = None
            monthly_volatility_candidate = None
            if len(closes) >= 6:
                weekly_returns = [(closes[j] - closes[j - 1]) / closes[j - 1] for j in range(max(1, len(closes) - 5), len(closes)) if closes[j - 1] > 0]
                if weekly_returns:
                    weekly_volatility_candidate = float(np.std(weekly_returns, ddof=1) * (252 ** 0.5) * 100) if len(weekly_returns) > 1 else 0.0
            if len(closes) >= 21:
                monthly_returns = [(closes[j] - closes[j - 1]) / closes[j - 1] for j in range(max(1, len(closes) - 20), len(closes)) if closes[j - 1] > 0]
                if monthly_returns:
                    monthly_volatility_candidate = float(np.std(monthly_returns, ddof=1) * (252 ** 0.5) * 100) if len(monthly_returns) > 1 else 0.0

            existing_tech = db.query(TechnicalIndicator).filter(
                TechnicalIndicator.stock_id == stock_id,
                TechnicalIndicator.trade_date == last_p.trade_date
            ).first()
            if not existing_tech:
                ti = TechnicalIndicator(
                    stock_id=stock_id,
                    trade_date=last_p.trade_date,
                    ma5=round(ma5, 2) if ma5 is not None else None,
                    ma10=round(ma10, 2) if ma10 is not None else None,
                    ma20=round(ma20, 2),
                    ma60=round(ma60, 2) if ma60 else None,
                    ma120=round(ma120, 2) if ma120 else None,
                    macd=round(macd, 4),
                    macd_signal=round(macd_signal, 4),
                    macd_hist=round(macd - macd_signal, 4),
                    rsi14=rsi14,
                    boll_upper=round(boll_upper, 2),
                    boll_middle=round(ma20, 2),
                    boll_lower=round(boll_lower, 2),
                    volume_ma5=round(vol_ma5, 0),
                    volume_ma20=round(vol_ma20, 0),
                    volume_ratio_5_20=round(volume_ratio_5_20, 4) if volume_ratio_5_20 is not None else None,
                    weekly_volatility_candidate=round(weekly_volatility_candidate, 4) if weekly_volatility_candidate is not None else None,
                    monthly_volatility_candidate=round(monthly_volatility_candidate, 4) if monthly_volatility_candidate is not None else None,
                )
                db.add(ti)
            else:
                existing_tech.ma5 = round(ma5, 2) if ma5 is not None else None
                existing_tech.ma10 = round(ma10, 2) if ma10 is not None else None
                existing_tech.ma20 = round(ma20, 2)
                existing_tech.ma60 = round(ma60, 2) if ma60 else None
                existing_tech.ma120 = round(ma120, 2) if ma120 else None
                existing_tech.macd = round(macd, 4)
                existing_tech.macd_signal = round(macd_signal, 4)
                existing_tech.macd_hist = round(macd - macd_signal, 4)
                existing_tech.rsi14 = rsi14
                existing_tech.boll_upper = round(boll_upper, 2)
                existing_tech.boll_middle = round(ma20, 2)
                existing_tech.boll_lower = round(boll_lower, 2)
                existing_tech.volume_ma5 = round(vol_ma5, 0)
                existing_tech.volume_ma20 = round(vol_ma20, 0)
                existing_tech.volume_ratio_5_20 = round(volume_ratio_5_20, 4) if volume_ratio_5_20 is not None else None
                existing_tech.weekly_volatility_candidate = round(weekly_volatility_candidate, 4) if weekly_volatility_candidate is not None else None
                existing_tech.monthly_volatility_candidate = round(monthly_volatility_candidate, 4) if monthly_volatility_candidate is not None else None
                db.commit()
            results["steps"].append("技术指标: 已计算")
        else:
            results["steps"].append("技术指标: 数据不足")
    except Exception as e:
        results["steps"].append(f"技术指标: 计算失败({str(e)[:50]})")

    # 4. 评分
    try:
        price = db.query(DailyPrice).filter(DailyPrice.stock_id == stock_id).order_by(DailyPrice.trade_date.desc()).first()
        financial = _latest_financial_for_stock(db, stock_id)
        tech = db.query(TechnicalIndicator).filter(TechnicalIndicator.stock_id == stock_id).order_by(TechnicalIndicator.trade_date.desc()).first()

        if price:
            q_score, _ = calculate_quality_score(financial) if financial else (15, "无财务数据")
            v_score, _ = calculate_valuation_score(price, financial) if financial else (10, "无财务数据")
            g_score, _ = calculate_growth_score(financial) if financial else (10, "无财务数据")
            t_score, _ = calculate_trend_score(price, tech) if tech else (10, "无技术数据")
            r_score, _ = calculate_risk_score(financial, price) if financial else (5, "无财务数据")
            total = q_score + v_score + g_score + t_score + r_score
            rating = get_rating(total)

            existing_score = db.query(StockScore).filter(
                StockScore.stock_id == stock_id, StockScore.score_date == today
            ).first()
            if not existing_score:
                score = StockScore(
                    stock_id=stock_id,
                    score_date=today,
                    total_score=round(total, 1),
                    quality_score=round(q_score, 1),
                    valuation_score=round(v_score, 1),
                    growth_score=round(g_score, 1),
                    trend_score=round(t_score, 1),
                    risk_score=round(r_score, 1),
                    rating=rating,
                    score_source=REAL_SCORE_SOURCE,
                    reason_summary=f"质量{q_score:.0f} 估值{v_score:.0f} 成长{g_score:.0f} 趋势{t_score:.0f} 风险{r_score:.0f}",
                )
                db.add(score)
                db.commit()
            results["steps"].append(f"评分: {total:.0f}分 ({rating})")
        else:
            results["steps"].append("评分: 无行情数据")
    except Exception as e:
        results["steps"].append(f"评分: 失败({str(e)[:50]})")

    # 5. 生成信号
    try:
        score = db.query(StockScore).filter(
            StockScore.stock_id == stock_id, StockScore.score_date == today
        ).first()
        price = db.query(DailyPrice).filter(DailyPrice.stock_id == stock_id).order_by(DailyPrice.trade_date.desc()).first()

        if score and price:
            sig_type, strength, logic = determine_signal_type(score)
            position = calculate_position(sig_type, strength)
            entry, target, stop_loss = calculate_prices(price, sig_type)
            holding_map = {"BUY": "3-6个月", "ADD": "2-4个月", "WATCH": "-", "REDUCE": "逐步减仓", "SELL": "立即"}

            existing_sig = db.query(TradeSignal).filter(
                TradeSignal.stock_id == stock_id, TradeSignal.signal_date == today
            ).first()
            if not existing_sig:
                signal = TradeSignal(
                    stock_id=stock_id,
                    signal_date=today,
                    signal_type=sig_type,
                    signal_strength=strength,
                    suggested_position=position,
                    entry_price=entry,
                    target_price=target,
                    stop_loss_price=stop_loss,
                    holding_period=holding_map.get(sig_type, "-"),
                    signal_source=REAL_SIGNAL_SOURCE,
                    logic_json={"total_score": score.total_score, "reason": logic},
                    status="ACTIVE",
                )
                db.add(signal)
                db.commit()
            results["steps"].append(f"信号: {sig_type}")
        else:
            results["steps"].append("信号: 数据不足")
    except Exception as e:
        results["steps"].append(f"信号: 失败({str(e)[:50]})")

    results["status"] = "ok"
    results["stock_id"] = stock_id
    results["stock_name"] = stock.name
    return results


def _as_str(value):
    return str(value) if value is not None else None


def _missing_fields(latest_price, latest_financial, tech, score, signal):
    fields = []
    if not latest_price:
        fields.extend(["latest_price", "pe", "pb", "market_cap"])
    else:
        for name in ["close", "pe", "pb", "market_cap", "dividend_yield"]:
            if getattr(latest_price, name, None) is None:
                fields.append(name)
    if not latest_financial:
        fields.extend(["revenue_yoy", "net_profit_yoy", "roe", "gross_margin", "debt_ratio", "operating_cashflow"])
    else:
        for name in ["revenue_yoy", "net_profit_yoy", "roe", "gross_margin", "debt_ratio", "operating_cashflow", "free_cashflow", "eps", "book_value_per_share"]:
            if getattr(latest_financial, name, None) is None:
                fields.append(name)
    if not tech:
        fields.extend(["ma5", "ma10", "ma20", "ma60", "macd", "rsi14"])
    if not score:
        fields.extend(["quality_score", "valuation_score", "growth_score", "trend_score", "risk_score"])
    if not signal:
        fields.append("signal")
    return sorted(set(fields))


def _score_trace(score, latest_price, latest_financial, previous_financial, tech, signal, stock_name):
    if not score:
        return None

    signal_risks = []
    if signal and isinstance(signal.risk_json, dict):
        signal_risks = signal.risk_json.get("items") or []

    return {
        "quality": {
            "score": score.quality_score,
            "weight": 0.30,
            "updated_at": _as_str(getattr(score, "score_date", None)),
            "summary": "Focuses on profitability, cashflow quality, and balance-sheet pressure.",
            "indicators": [
                {"label": "ROE", "value": getattr(latest_financial, "roe", None), "unit": "%"},
                {"label": "Gross Margin", "value": getattr(latest_financial, "gross_margin", None), "unit": "%"},
                {"label": "Operating Cashflow", "value": getattr(latest_financial, "operating_cashflow", None), "unit": "bn"},
                {"label": "Debt Ratio", "value": getattr(latest_financial, "debt_ratio", None), "unit": "%"},
            ],
        },
        "valuation": {
            "score": score.valuation_score,
            "weight": 0.20,
            "updated_at": _as_str(getattr(latest_price, "trade_date", None)),
            "summary": "Uses database valuation fields for research comparison, not execution pricing.",
            "indicators": [
                {"label": "PE", "value": getattr(latest_price, "pe", None)},
                {"label": "PB", "value": getattr(latest_price, "pb", None)},
                {"label": "Dividend Yield", "value": getattr(latest_price, "dividend_yield", None), "unit": "%"},
                {"label": "Book Value / Share", "value": getattr(latest_financial, "book_value_per_share", None)},
            ],
        },
        "growth": {
            "score": score.growth_score,
            "weight": 0.20,
            "updated_at": _as_str(getattr(latest_financial, "report_date", None) or getattr(score, "score_date", None)),
            "summary": "Tracks revenue and earnings momentum from the latest stored financial reports.",
            "indicators": [
                {"label": "Revenue YoY", "value": getattr(latest_financial, "revenue_yoy", None), "unit": "%"},
                {"label": "Net Profit YoY", "value": getattr(latest_financial, "net_profit_yoy", None), "unit": "%"},
                {"label": "EPS", "value": getattr(latest_financial, "eps", None)},
                {"label": "Prior ROE", "value": getattr(previous_financial, "roe", None), "unit": "%"},
            ],
        },
        "trend": {
            "score": score.trend_score,
            "weight": 0.20,
            "updated_at": _as_str(getattr(tech, "trade_date", None) or getattr(latest_price, "trade_date", None)),
            "summary": "Built from technical indicators stored in the database and used for research observation only.",
            "indicators": [
                {"label": "MA20", "value": getattr(tech, "ma20", None)},
                {"label": "MA60", "value": getattr(tech, "ma60", None)},
                {"label": "MACD", "value": getattr(tech, "macd", None)},
                {"label": "RSI14", "value": getattr(tech, "rsi14", None)},
            ],
        },
        "risk": {
            "score": score.risk_score,
            "weight": 0.10,
            "updated_at": _as_str(getattr(signal, "signal_date", None) or getattr(score, "score_date", None)),
            "summary": "Flags valuation stretch, stock-status warnings, and stored signal risk items.",
            "indicators": [
                {"label": "Signal Risk Count", "value": len(signal_risks)},
                {"label": "High PE Warning", "value": "yes" if getattr(latest_price, "pe", 0) and latest_price.pe >= 60 else "no"},
                {"label": "ST / Delisting Flag", "value": "yes" if ("ST" in (stock_name or "")) or ("?" in (stock_name or "")) else "no"},
                {"label": "Debt Ratio", "value": getattr(latest_financial, "debt_ratio", None), "unit": "%"},
            ],
        },
    }


@router.get("/diagnostics")
def stock_score_diagnostics(
    score_date: date | None = Query(None, description="可选评分日期"),
    db: Session = Depends(get_db),
    user=Depends(get_member_user),
):
    """Expose score diagnostics for current stored scores without changing model output."""
    return diagnose_real_scores(db, score_date=score_date)


@router.get("/{symbol}")
def get_stock_detail(symbol: str, db: Session = Depends(get_db)):
    """Return stock detail sourced from current database tables."""
    stock = db.query(Stock).filter(Stock.symbol == symbol).first()
    if not stock:
        raise HTTPException(status_code=404, detail="未找到该股票详情，请检查股票代码后重试")

    latest_price = db.query(DailyPrice).filter(DailyPrice.stock_id == stock.id).order_by(DailyPrice.trade_date.desc()).first()
    prices = db.query(DailyPrice).filter(DailyPrice.stock_id == stock.id).order_by(DailyPrice.trade_date.desc()).limit(120).all()
    all_financials = db.query(FinancialMetric).filter(FinancialMetric.stock_id == stock.id).all()
    financials = sorted(
        all_financials,
        key=lambda item: ((item.report_date or date.min), item.id or 0),
        reverse=True,
    )[:8]
    latest_financial = _latest_financial_for_stock(db, stock.id)
    previous_financial = _previous_financial_for_stock(db, stock.id, latest_financial)
    tech = db.query(TechnicalIndicator).filter(TechnicalIndicator.stock_id == stock.id).order_by(TechnicalIndicator.trade_date.desc()).first()
    score = db.query(StockScore).filter(StockScore.stock_id == stock.id).order_by(StockScore.score_date.desc()).first()
    signal = db.query(TradeSignal).filter(TradeSignal.stock_id == stock.id).order_by(TradeSignal.signal_date.desc()).first()
    research_reports = db.query(ResearchReport).filter(ResearchReport.stock_code == symbol).order_by(ResearchReport.publish_date.desc()).limit(10).all()

    if not research_reports:
        try:
            from app.services.stock_sync import sync_research_reports
            result = sync_research_reports(db, symbol=symbol, max_pages=1)
            if result.get("added", 0) > 0:
                research_reports = db.query(ResearchReport).filter(ResearchReport.stock_code == symbol).order_by(ResearchReport.publish_date.desc()).limit(10).all()
        except Exception:
            pass

    score_trace = _score_trace(score, latest_price, latest_financial, previous_financial, tech, signal, stock.name)
    company_news = get_company_news_summary(stock.symbol)
    industry_support = get_industry_support(stock.symbol, stock.industry)
    shareholder_signal = get_shareholder_signal(db, stock.symbol)
    earnings_signal = get_earnings_signal(latest_financial)
    volatility_signal = get_volatility_signal([p.close for p in reversed(prices) if p.close is not None])
    trend_score_v2, trend_score_v2_details = calculate_trend_score_v2(latest_price, tech, list(reversed(prices)))
    readiness = build_data_readiness(
        has_price=latest_price is not None,
        has_financial=latest_financial is not None,
        has_technical=tech is not None,
        has_score=score is not None,
        score_source=getattr(score, "score_source", None),
    )
    score_mode = getattr(score, "calculation_mode", None) or "unknown"
    readiness["calculation_mode"] = score_mode
    if latest_price is not None:
        if score_mode == "full_fundamental":
            readiness["readiness_level"] = "ready_full"
        elif score_mode in {"partial_fundamental", "price_driven"}:
            readiness["readiness_level"] = score_mode
        elif score is not None:
            readiness["readiness_level"] = "insufficient"
    data_coverage = get_stock_data_coverage(db, symbol)
    diagnostics = diagnose_single_stock_score(db, symbol)

    return {
        "stock": {
            "id": stock.id,
            "symbol": stock.symbol,
            "name": stock.name,
            "market": stock.market,
            "exchange": stock.exchange,
            "industry": stock.industry,
            "sector": stock.sector,
        },
        "data_source": {
            "prices": "数据库行情表（daily_prices）",
            "financials": "数据库财务表（financial_metrics）",
            "scores": "数据库评分表（stock_scores）",
            "signals": "数据库信号表（trade_signals）",
            "reports": "数据库研报表（research_reports，可按需同步）",
        },
        "latest_updates": {
            "price": _as_str(getattr(latest_price, "trade_date", None)),
            "financial": _as_str(getattr(latest_financial, "report_date", None) or getattr(latest_financial, "report_period", None)),
            "technical": _as_str(getattr(tech, "trade_date", None)),
            "score": _as_str(getattr(score, "score_date", None)),
            "signal": _as_str(getattr(signal, "signal_date", None)),
            "reports": _as_str(getattr(research_reports[0], "publish_date", None)) if research_reports else None,
        },
        "missing_fields": _missing_fields(latest_price, latest_financial, tech, score, signal),
        "data_readiness": readiness,
        "data_coverage": data_coverage,
        "coverage_level": data_coverage.get("coverage_level"),
        "readiness_label": data_coverage.get("readiness_label"),
        "blocking_reasons": data_coverage.get("blocking_reasons", []),
        "data_status": "available" if score_mode == "full_fundamental" else "partial" if score_mode in {"partial_fundamental", "price_driven"} else "insufficient",
        "calculation_mode": score_mode,
        "as_of": _as_str(getattr(score, "as_of", None) or getattr(score, "score_date", None)),
        "batch_id": getattr(score, "batch_id", None),
        "source": "database",
        "coverage": getattr(score, "completeness_score", None),
        "missing_fields": getattr(score, "missing_fields", None) or data_coverage.get("blocking_reasons", []),
        "is_stale": False,
        "method_version": getattr(score, "method_version", None),
        "confidence": getattr(score, "completeness_score", None),
        "diagnostics": diagnostics,
        "trace": score_trace,
        "latest_price": {
            "trade_date": _as_str(getattr(latest_price, "trade_date", None)),
            "close": getattr(latest_price, "close", None),
            "open": getattr(latest_price, "open", None),
            "high": getattr(latest_price, "high", None),
            "low": getattr(latest_price, "low", None),
            "volume": getattr(latest_price, "volume", None),
            "turnover": getattr(latest_price, "turnover", None),
            "pe": getattr(latest_price, "pe", None),
            "pb": getattr(latest_price, "pb", None),
            "market_cap": getattr(latest_price, "market_cap", None),
            "dividend_yield": getattr(latest_price, "dividend_yield", None),
        } if latest_price else None,
        "price_history": [
            {
                "date": _as_str(p.trade_date),
                "open": p.open,
                "high": p.high,
                "low": p.low,
                "close": p.close,
                "volume": p.volume,
            }
            for p in reversed(prices)
        ],
        "price_data_quality": {
            "has_ohlc": all(p.open is not None and p.high is not None and p.low is not None and p.close is not None for p in prices[:10]) if prices else False,
            "has_volume": any(p.volume is not None and p.volume > 0 for p in prices[:10]) if prices else False,
            "price_count": len(prices),
            "can_render_kline": (all(p.open is not None and p.high is not None and p.low is not None and p.close is not None for p in prices[:10]) and len(prices) >= 5) if prices else False,
            "fallback_reason": None,
        },
        "financial_metrics": [
            {
                "period": f.report_period,
                "report_date": _as_str(f.report_date),
                "revenue": f.revenue,
                "revenue_yoy": f.revenue_yoy,
                "net_profit": f.net_profit,
                "net_profit_yoy": f.net_profit_yoy,
                "gross_margin": f.gross_margin,
                "net_margin": f.net_margin,
                "roe": f.roe,
                "roa": f.roa,
                "debt_ratio": f.debt_ratio,
                "operating_cashflow": f.operating_cashflow,
                "free_cashflow": f.free_cashflow,
                "eps": f.eps,
                "book_value_per_share": f.book_value_per_share,
            }
            for f in financials
        ],
        "technical_indicators": {
            "ma5": getattr(tech, "ma5", None),
            "ma10": getattr(tech, "ma10", None),
            "ma20": getattr(tech, "ma20", None),
            "ma60": getattr(tech, "ma60", None),
            "ma120": getattr(tech, "ma120", None),
            "macd": getattr(tech, "macd", None),
            "macd_signal": getattr(tech, "macd_signal", None),
            "macd_hist": getattr(tech, "macd_hist", None),
            "rsi14": getattr(tech, "rsi14", None),
            "volume_ma5": getattr(tech, "volume_ma5", None),
            "volume_ma20": getattr(tech, "volume_ma20", None),
            "volume_ratio_5_20": getattr(tech, "volume_ratio_5_20", None),
            "weekly_volatility_candidate": getattr(tech, "weekly_volatility_candidate", None),
            "monthly_volatility_candidate": getattr(tech, "monthly_volatility_candidate", None),
            "trend_score_v2": trend_score_v2,
            "trend_score_v2_details": trend_score_v2_details,
        } if tech else None,
        "score": {
            "total": score.total_score,
            "quality": score.quality_score,
            "valuation": score.valuation_score,
            "growth": score.growth_score,
            "trend": score.trend_score,
            "trend_v2": trend_score_v2,
            "risk": score.risk_score,
        "research_status": research_status_for_signal(score.rating),
        "research_status_label": research_status_label(research_status_for_signal(score.rating)),
            "reason": sanitize_research_text(score.reason_summary) if score_is_real(score.score_source) else "当前评分来源为演示评分，正式结果待真实评分生成。",
            "date": _as_str(score.score_date),
            "score_source": getattr(score, "score_source", UNKNOWN_SCORE_SOURCE),
            "score_label": score_label(getattr(score, "score_source", None)),
            "trace": score_trace,
        } if score else None,
        "signal": {
            "research_status": research_status_for_signal(signal.signal_type),
            "research_status_label": research_status_label(research_status_for_signal(signal.signal_type)),
            "signal_scope": "research_only",
            "logic": sanitize_nested_payload(signal.logic_json),
            "risk": sanitize_nested_payload(signal.risk_json),
            "date": _as_str(signal.signal_date),
            "source": "数据库信号表（trade_signals）",
            "signal_source": getattr(signal, "signal_source", UNKNOWN_SCORE_SOURCE),
            "market": stock.market,
        } if signal else None,
        "reports": [
            {
                "title": sanitize_research_text(r.title),
                "org_name": r.org_name,
                "publish_date": _as_str(r.publish_date) or "",
                "rating": sanitize_research_text(r.rating),
                "researcher": r.researcher,
                "url": r.url,
            }
            for r in research_reports
        ],
        "analysis_status": {
            "company_news": company_news,
            "industry_support": industry_support,
            "shareholder_signal": shareholder_signal,
            "earnings_signal": earnings_signal,
            "volatility_signal": volatility_signal,
        },
    }


# ──────────────────────────────────────────────────────────────────
# 个股最新评分闭环接口
# 列表与详情使用同一最新 real_calculated 批次，不展示 quick_seed_demo
# ──────────────────────────────────────────────────────────────────
@router.get("/{symbol}/latest-score")
def get_stock_latest_score(
    symbol: str,
    db: Session = Depends(get_db),
    user=Depends(get_member_user),
):
    """获取指定股票的最新真实评分记录。

    返回与列表接口同一批次的最新 real_calculated 评分，确保列表与详情一致。
    无真实评分时返回 unavailable=true（不返回 0 代替缺失子分）。
    symbol 不存在返回 404。
    """
    stock = db.query(Stock).filter(Stock.symbol == symbol, Stock.status != "DELETED").first()
    if not stock:
        raise HTTPException(status_code=404, detail="股票不存在")

    # 只取 real_calculated 的最新一条（不取 quick_seed_demo）
    score = (
        db.query(StockScore)
        .filter(
            StockScore.stock_id == stock.id,
            StockScore.score_source == REAL_SCORE_SOURCE,
        )
        .order_by(StockScore.score_date.desc())
        .first()
    )

    if not score:
        return {
            "symbol": stock.symbol,
            "name": stock.name,
            "market": stock.market,
            "unavailable": True,
            "message": "当前股票暂无正式评分",
            "note": "观察分用于结构化整理研究信息，不构成投资建议。",
        }

    # 数据完整度（已有字段数 / 应有字段数）
    sub_fields = {
        "valuation_score": score.valuation_score,
        "quality_score": score.quality_score,
        "growth_score": score.growth_score,
        "trend_score": score.trend_score,
        "risk_score": score.risk_score,
    }
    present_count = sum(1 for v in sub_fields.values() if v is not None)
    completeness = round(present_count / len(sub_fields) * 100, 1)

    return {
        "symbol": stock.symbol,
        "name": stock.name,
        "market": stock.market,
        "industry": stock.industry,
        "unavailable": False,
        "total_score": score.total_score,
        "research_status": research_status_for_signal(score.rating),
        "research_status_label": research_status_label(research_status_for_signal(score.rating)),
        "score_date": str(score.score_date),
        "score_source": score.score_source,
        "valuation_score": score.valuation_score,
        "quality_score": score.quality_score,
        "growth_score": score.growth_score,
        "trend_score": score.trend_score,
        "risk_score": score.risk_score,
        "reason_summary": sanitize_research_text(score.reason_summary),
        "data_completeness": round((score.completeness_score or 0) * 100, 1),
        "completeness_score": score.completeness_score,
        "calculation_mode": score.calculation_mode or "unknown",
        "data_status": "available" if score.calculation_mode == "full_fundamental" else "partial" if score.calculation_mode in {"partial_fundamental", "price_driven"} else "insufficient",
        "as_of": str(score.as_of or score.score_date) if (score.as_of or score.score_date) else None,
        "batch_id": score.batch_id,
        "source": "database",
        "missing_fields": score.missing_fields or [],
        "is_stale": False,
        "method_version": score.method_version,
        "confidence": score.completeness_score,
        "signal_scope": "research_only",
        "note": "观察分用于结构化整理研究信息，不构成投资建议。",
    }
