"""信号中心 API."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, case, func, or_
from sqlalchemy.orm import Session

from app.api.auth import get_current_user
from app.db.session import get_db
from app.models.daily_price import DailyPrice
from app.models.stock import Stock
from app.models.stock_score import StockScore
from app.models.trade_signal import TradeSignal
from app.services.data_credibility import (
    DEMO_SIGNAL_SOURCE,
    REAL_SIGNAL_SOURCE,
    include_demo_enabled,
    research_display_label,
    research_status_for_signal,
    research_status_label,
)
from app.services.compliance import signal_display_label, sanitize_research_text
from app.services.research_display_summary import build_research_display_summary

router = APIRouter(prefix="/api/signals", tags=["信号"])

# 正式研究信号（formal）契约：signal_source=real_calculated 且 signal_type ∈ {BUY,ADD,WATCH}
# 风险观察样本（risk）契约：signal_type ∈ {SELL,REDUCE,DATA_INSUFFICIENT} 或 total_score<55
FORMAL_TYPES = ("BUY", "ADD", "WATCH")
RISK_TYPES = ("SELL", "REDUCE", "DATA_INSUFFICIENT")

# 全局优先级排序键（越小越靠前）：formal=BUY→ADD→WATCH，risk=SELL→REDUCE→DATA_INSUFFICIENT
_FORMAL_RANK = {"BUY": 0, "ADD": 1, "WATCH": 2}
_RISK_RANK = {"SELL": 0, "REDUCE": 1, "DATA_INSUFFICIENT": 2}


def _fast_counts(db: Session, latest_signal_date: str | None, include_demo: bool) -> dict:
    """轻量统计 — 直接 COUNT，替代 build_research_display_summary 的完整扫描."""
    real_score_count = 0
    demo_score_count = 0
    if latest_signal_date:
        real_score_count = (
            db.query(func.count(StockScore.id))
            .filter(StockScore.score_date == latest_signal_date, StockScore.score_source == REAL_SIGNAL_SOURCE)
            .scalar() or 0
        )
        demo_score_count = (
            db.query(func.count(StockScore.id))
            .filter(StockScore.score_date == latest_signal_date, StockScore.score_source == DEMO_SIGNAL_SOURCE)
            .scalar() or 0
        )
    real_signal_count = (
        db.query(func.count(TradeSignal.id))
        .filter(TradeSignal.signal_source == REAL_SIGNAL_SOURCE, TradeSignal.signal_date == latest_signal_date)
        .scalar() or 0
    ) if latest_signal_date else 0
    demo_signal_count = (
        db.query(func.count(TradeSignal.id))
        .filter(TradeSignal.signal_source == DEMO_SIGNAL_SOURCE)
        .scalar() or 0
    )
    return {
        "include_demo": include_demo,
        "system": {
            "data_mode": "real" if real_score_count > 0 else "demo",
            "real_score_count": real_score_count,
            "demo_score_count": demo_score_count,
            "real_signal_count": real_signal_count,
            "demo_signal_count": demo_signal_count,
        },
        "diagnostics": {
            "real_count": real_score_count,
            "demo_count": demo_score_count,
            "formal_real_count": real_signal_count,
            "real_observation_count": 0,
            "data_quality_limited_count": 0,
            "risk_observation_count": 0,
            "risk_rising_count": 0,
            "avoid_observation_count": 0,
            "top_reasons": [],
            "items": [],
        },
    }


@router.get("")
def list_signals(
    market: str = Query(None, description="市场: A_SHARE / HK"),
    signal_type: str = Query(None, description="信号类型: BUY/ADD/WATCH/REDUCE/SELL"),
    min_score: float = Query(None, description="最低评分"),
    signal_date: str = Query(None, description="信号日期 YYYY-MM-DD"),
    section: str = Query("formal", description="分区: formal|risk|all"),
    sort: str = Query("priority", description="排序: priority|strength|date"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    include_demo: bool = Query(False, description="是否包含演示信号"),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    """获取信号列表，默认仅返回真实信号。

    排序与分页全部在数据库层完成，前端不二次排序。
    formal 分区默认按 BUY→ADD→WATCH 优先级，同类按 signal_strength DESC。
    risk 分区默认按 SELL→REDUCE→DATA_INSUFFICIENT 优先级。
    """
    include_demo = include_demo_enabled(include_demo)
    query = db.query(TradeSignal, Stock, StockScore.total_score).join(Stock, TradeSignal.stock_id == Stock.id).outerjoin(StockScore, (StockScore.stock_id == TradeSignal.stock_id) & (StockScore.score_date == TradeSignal.signal_date))
    if include_demo:
        latest = db.query(func.max(TradeSignal.signal_date)).scalar()
    else:
        query = query.filter(TradeSignal.signal_source == REAL_SIGNAL_SOURCE)
        query = query.filter(or_(
            TradeSignal.calculation_mode.in_(["full_fundamental", "partial_fundamental", "price_driven"]),
            and_(TradeSignal.calculation_mode.is_(None), StockScore.score_source == REAL_SIGNAL_SOURCE),
            and_(TradeSignal.calculation_mode == "unknown", TradeSignal.missing_fields.is_(None),
                 TradeSignal.batch_id.is_(None), StockScore.score_source == REAL_SIGNAL_SOURCE),
        ))
        latest = db.query(func.max(TradeSignal.signal_date)).filter(TradeSignal.signal_source == REAL_SIGNAL_SOURCE).scalar()

    if signal_date:
        query = query.filter(TradeSignal.signal_date == signal_date)
    elif latest:
        query = query.filter(TradeSignal.signal_date == latest)

    if market:
        query = query.filter(Stock.market == market)

    # section 分区过滤（不改变 signal_type 真实值，只控制可见范围）
    if signal_type:
        query = query.filter(TradeSignal.signal_type == signal_type)
    elif not include_demo:
        if section == "risk":
            query = query.filter(TradeSignal.signal_type.in_(list(RISK_TYPES)))
        elif section == "all":
            pass  # 不按类型过滤
        else:  # formal（默认）
            query = query.filter(TradeSignal.signal_type.in_(list(FORMAL_TYPES)))

    total = query.count()

    # 全局优先级排序：必须在 limit/offset 前
    if sort == "strength":
        order_cols = [TradeSignal.signal_strength.desc(), Stock.symbol.asc()]
    elif sort == "date":
        order_cols = [TradeSignal.signal_date.desc(), Stock.symbol.asc()]
    else:  # priority（默认）
        rank_map = _RISK_RANK if section == "risk" else _FORMAL_RANK
        # 用 case 构造类型优先级列；nullslast 保证空值稳定
        whens = [(TradeSignal.signal_type == k, v) for k, v in rank_map.items()]
        type_rank = case(*whens, else_=99)
        order_cols = [type_rank.asc(), TradeSignal.signal_strength.desc(), StockScore.total_score.desc().nullslast(), Stock.symbol.asc()]

    results = query.order_by(*order_cols).offset((page - 1) * page_size).limit(page_size).all()

    stock_ids = [stock.id for _, stock, _ in results]
    price_map = {}
    if stock_ids:
        ranked_prices = (
            db.query(
                DailyPrice.stock_id,
                DailyPrice.close,
                DailyPrice.pre_close,
                DailyPrice.trade_date,
                func.row_number()
                .over(partition_by=DailyPrice.stock_id, order_by=DailyPrice.trade_date.desc())
                .label("price_rank"),
            )
            .filter(DailyPrice.stock_id.in_(stock_ids))
            .subquery("ranked_signal_prices")
        )
        prices = db.query(ranked_prices).filter(ranked_prices.c.price_rank <= 2).all()
        price_map = {}
        previous_price_map = {}
        for price in prices:
            if price.price_rank == 1:
                price_map[price.stock_id] = price
            else:
                previous_price_map[price.stock_id] = price

    items = []
    for sig, stock, total_score in results:
        price = price_map.get(stock.id)
        items.append(
            {
                "id": sig.id,
                "stock_id": stock.id,
                "symbol": stock.symbol,
                "name": stock.name,
                "market": stock.market,
                "signal_type": sig.signal_type,
                "signal_strength": sig.signal_strength,
                "research_status": research_status_for_signal(sig.signal_type),
                "research_status_label": research_status_label(research_status_for_signal(sig.signal_type)),
                "signal_label": research_status_label(research_status_for_signal(sig.signal_type)),
                "signal_scope": "research_only",
                "calculation_mode": getattr(sig, "calculation_mode", "unknown") or "unknown",
                "completeness_score": getattr(sig, "completeness_score", None),
                "missing_fields": getattr(sig, "missing_fields", None) or [],
                "batch_id": getattr(sig, "batch_id", None),
                "as_of": str(getattr(sig, "as_of", None) or sig.signal_date),
                "logic": sig.logic_json,
                "risk": sig.risk_json,
                "status": sig.status,
                "signal_date": str(sig.signal_date),
                "total_score": total_score,
                "latest_close": price.close if price else None,
                "change_pct": (
                    round(
                        (price.close - (price.pre_close if price.pre_close is not None else previous_price_map[stock.id].close))
                        / (price.pre_close if price.pre_close is not None else previous_price_map[stock.id].close)
                        * 100,
                        2,
                    )
                    if price
                    and price.close is not None
                    and (price.pre_close is not None or stock.id in previous_price_map)
                    and (price.pre_close if price.pre_close is not None else previous_price_map[stock.id].close) not in (None, 0)
                    else None
                ),
                "signal_source": sig.signal_source,
                "updated_at": str(sig.signal_date) if sig.signal_date else None,
                "source_type": "研究信号",
                "source_name": "trade_signals",
            }
        )

    latest_real_signal_date = (
        db.query(func.max(TradeSignal.signal_date))
        .filter(TradeSignal.signal_source == REAL_SIGNAL_SOURCE)
        .scalar()
    )

    summary = _fast_counts(db, latest_real_signal_date, include_demo)
    diagnostics = summary["diagnostics"]
    system_status = summary["system"]
    risk_rising_count = 0
    avoid_observation_count = 0
    if latest_real_signal_date:
        risk_rising_count = (
            db.query(func.count(TradeSignal.id))
            .filter(
                TradeSignal.signal_source == REAL_SIGNAL_SOURCE,
                TradeSignal.signal_date == latest_real_signal_date,
                TradeSignal.signal_type == "REDUCE",
            )
            .scalar()
            or 0
        )
        avoid_observation_count = (
            db.query(func.count(TradeSignal.id))
            .filter(
                TradeSignal.signal_source == REAL_SIGNAL_SOURCE,
                TradeSignal.signal_date == latest_real_signal_date,
                TradeSignal.signal_type == "SELL",
            )
            .scalar()
            or 0
        )
    real_observation_count = risk_rising_count + avoid_observation_count
    formal_signal_count = sum(1 for item in items if item.get("signal_source") == REAL_SIGNAL_SOURCE) if include_demo else total
    risk_observation_items = []
    for item in diagnostics.get("items", []):
        signal_type_value = item.get("signal_type")
        if signal_type_value not in {"REDUCE", "SELL"}:
            continue
        risk_observation_items.append(
            {
                "symbol": item.get("stock_code"),
                "name": sanitize_research_text(item.get("stock_name")),
                "research_status": research_status_for_signal(signal_type_value),
                "research_status_label": research_status_label(research_status_for_signal(signal_type_value)),
                "score": item.get("total_score"),
                "score_source": item.get("score_source"),
                "primary_low_score_reason": sanitize_research_text(item.get("primary_low_score_reason")),
                "display_tier": item.get("display_tier"),
            }
        )
    risk_observation_items = sorted(
        risk_observation_items,
        key=lambda item: (0 if item.get("signal_type") == "SELL" else 1, item.get("score") or 999, item.get("symbol") or ""),
    )[:8]
    data_quality_limited_items = []
    for item in diagnostics.get("items", []):
        if item.get("display_tier") != "data_quality_limited":
            continue
        data_quality_limited_items.append(
            {
                "symbol": item.get("stock_code"),
                "name": sanitize_research_text(item.get("stock_name")),
                "research_status": research_status_for_signal(item.get("signal_type")),
                "research_status_label": research_status_label(research_status_for_signal(item.get("signal_type"))),
                "score": item.get("total_score"),
                "score_source": item.get("score_source"),
                "primary_low_score_reason": sanitize_research_text(item.get("primary_low_score_reason")),
                "display_tier": item.get("display_tier"),
                "blocking_reasons": item.get("blocking_reasons") or [],
            }
        )
    data_quality_limited_items = sorted(
        data_quality_limited_items,
        key=lambda item: (item.get("score") or 999, item.get("symbol") or ""),
    )[:8]
    message = None
    if not include_demo and total == 0:
        message = "当前暂无正式研究信号。真实样本仍以风险观察和数据质量受限样本为主，请先查看风险观察样本或前往个股评分库。"

    total_pages = (total + page_size - 1) // page_size if page_size else 1
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "batch_date": str(latest_real_signal_date) if latest_real_signal_date else None,
        "section": section,
        "sort": sort,
        "items": items,
        "message": message,
        "risk_observation_count": real_observation_count,
        "risk_observation_summary": {
            "risk_rising_count": risk_rising_count,
            "avoid_observation_count": avoid_observation_count,
        },
        "risk_observation_items": risk_observation_items,
        "data_quality_limited_items": data_quality_limited_items,
        "meta": {
            "include_demo": include_demo,
            "real_signal_count": system_status.get("real_signal_count", 0),
            "demo_signal_count": system_status.get("demo_signal_count", 0),
            "data_mode": system_status.get("data_mode"),
            "warning": system_status.get("warning"),
            "demo_isolated": not include_demo and system_status.get("demo_signal_count", 0) > 0,
            "demo_source_key": DEMO_SIGNAL_SOURCE,
            "summary": {
                "real_signal_count": system_status.get("real_signal_count", 0),
                "formal_signal_count": formal_signal_count,
                "demo_signal_count": system_status.get("demo_signal_count", 0),
                "risk_rising_count": risk_rising_count,
                "avoid_observation_count": avoid_observation_count,
                "data_quality_limited_count": diagnostics.get("data_quality_limited_count", 0),
            },
            "message": message,
        },
        "diagnostics": {
            "real_score_count": diagnostics.get("real_count", 0),
            "formal_real_count": diagnostics.get("formal_real_count", 0),
            "real_observation_count": real_observation_count,
            "risk_observation_count": real_observation_count,
            "risk_rising_count": risk_rising_count,
            "avoid_observation_count": avoid_observation_count,
            "data_quality_limited_count": diagnostics.get("data_quality_limited_count", 0),
            "top_reasons": diagnostics.get("top_reasons", []),
            "launch_data_status": diagnostics.get("launch_data_status"),
        },
        "data_status": "available" if items else "insufficient",
        "calculation_mode": "mixed" if len({item.get("calculation_mode") for item in items}) > 1 else (items[0].get("calculation_mode") if items else "insufficient"),
        "as_of": str(latest_real_signal_date) if latest_real_signal_date else None,
        "batch_id": f"signal-{latest_real_signal_date}" if latest_real_signal_date else None,
        "source": "database",
        "coverage": (sum((item.get("completeness_score") or 0) for item in items) / len(items)) if items else 0,
        "missing_fields": sorted({field for item in items for field in (item.get("missing_fields") or [])}),
        "is_stale": False,
        "method_version": None,
        "confidence": (sum((item.get("completeness_score") or 0) for item in items) / len(items)) if items else 0,
    }
