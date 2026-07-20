"""Helpers for separating real-calculated data from demo seed data."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, inspect
from sqlalchemy.orm import Session

from app.models.stock_score import StockScore
from app.models.trade_signal import TradeSignal

REAL_SCORE_SOURCE = "real_calculated"
DEMO_SCORE_SOURCE = "quick_seed_demo"
UNKNOWN_SCORE_SOURCE = "unknown_legacy"

REAL_SIGNAL_SOURCE = "real_calculated"
DEMO_SIGNAL_SOURCE = "quick_seed_demo"
UNKNOWN_SIGNAL_SOURCE = "unknown_legacy"

VALUATION_READY = "ready"
VALUATION_PARTIAL = "partial"
VALUATION_MISSING = "missing"

REPORT_STATUS_REAL = "real_backed"
REPORT_STATUS_PARTIAL = "partial_real"
REPORT_STATUS_PARTIAL_NO_VALUATION = "partial_real_no_valuation"
REPORT_STATUS_DEMO = "demo_backed"
REPORT_STATUS_INSUFFICIENT = "data_insufficient"

CALCULATION_MODES = {"full_fundamental", "partial_fundamental", "price_driven", "insufficient", "demo", "unknown"}
RESEARCH_SIGNAL_SCOPE = "research_only"
REQUIRED_FUNDAMENTAL_FIELDS = ("roe", "operating_cashflow", "gross_margin", "debt_ratio", "revenue_yoy", "net_profit_yoy")
RESEARCH_LABELS = {
    "BUY": "重点研究",
    "ADD": "重点研究",
    "WATCH": "持续观察",
    "REDUCE": "风险观察",
    "SELL": "风险观察",
    "DATA_INSUFFICIENT": "数据不足",
}
RESEARCH_STATUS_LABELS = {
    "priority_research": "重点研究",
    "observe": "持续观察",
    "risk_review": "风险观察",
    "data_limited": "数据不足",
    "not_available": "暂不可用",
}


def research_display_label(value: str | None) -> str:
    return RESEARCH_LABELS.get(value or "", "数据不足")


def research_status_for_signal(value: str | None) -> str:
    if value in {"BUY", "ADD"}:
        return "priority_research"
    if value == "WATCH":
        return "observe"
    if value in {"REDUCE", "SELL"}:
        return "risk_review"
    return "data_limited"


def research_status_label(value: str | None) -> str:
    return RESEARCH_STATUS_LABELS.get(value or "", "暂不可用")


def classify_calculation_mode(*, score_source: str | None, has_price: bool, has_financial: bool,
                              has_technical: bool, has_valuation: bool = False,
                              has_complete_fundamental: bool = False,
                              missing_financial_fields: list[str] | None = None) -> tuple[str, float | None, list[str]]:
    """Classify from persisted evidence only; missing fundamentals are never zero-filled."""
    if score_source == DEMO_SCORE_SOURCE:
        return "demo", 0.0, ["source"]
    if score_source != REAL_SCORE_SOURCE:
        return "unknown", None, ["score_source"]
    missing: list[str] = []
    if not has_price:
        missing.append("price")
    if not has_financial:
        missing.append("financial")
    if not has_technical:
        missing.append("technical")
    if not has_valuation:
        missing.append("valuation")
    if not has_price:
        return "insufficient", 0.0, missing
    if has_complete_fundamental and has_technical and has_valuation:
        return "full_fundamental", 1.0, []
    if has_financial:
        missing = [f"financial.{field}" for field in (missing_financial_fields or [])] + missing
        return "partial_fundamental", round(max(0.1, (4 - len(missing)) / 4), 2), missing
    return "price_driven", round((4 - len(missing)) / 4, 2), missing


def state_payload(*, calculation_mode: str | None, as_of: Any = None, batch_id: str | None = None,
                  source: str | None = None, missing_fields: list[str] | None = None,
                  completeness_score: float | None = None, method_version: str | None = None,
                  error: bool = False) -> dict[str, Any]:
    mode = calculation_mode or "unknown"
    if error:
        status = "unavailable"
    elif mode in {"unknown", "insufficient"}:
        status = "insufficient"
    elif mode in {"price_driven", "partial_fundamental", "demo"}:
        status = "partial"
    else:
        status = "complete"
    return {
        "data_status": status,
        "calculation_mode": mode,
        "as_of": str(as_of) if as_of else None,
        "batch_id": batch_id,
        "source": source or "database",
        "coverage": completeness_score,
        "missing_fields": missing_fields or [],
        "is_stale": False,
        "method_version": method_version,
        # Completeness is a data-quality ratio, not statistical confidence.
        "confidence": None,
    }


def apply_score_credibility(score: Any, *, has_price: bool, has_financial: bool,
                            has_technical: bool, has_valuation: bool = False,
                            has_complete_fundamental: bool = False,
                            missing_financial_fields: list[str] | None = None) -> Any:
    mode, completeness, missing = classify_calculation_mode(
        score_source=getattr(score, "score_source", None), has_price=has_price,
        has_financial=has_financial, has_technical=has_technical, has_valuation=has_valuation,
        has_complete_fundamental=has_complete_fundamental,
        missing_financial_fields=missing_financial_fields,
    )
    score.calculation_mode = mode
    score.completeness_score = completeness
    score.missing_fields = missing
    score.batch_id = f"score-{score.score_date}" if getattr(score, "score_date", None) else None
    score.as_of = getattr(score, "score_date", None)
    return score


def include_demo_enabled(value: str | bool | None) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}


def score_label(source: str | None) -> str:
    if source == REAL_SCORE_SOURCE:
        return "真实评分"
    if source == DEMO_SCORE_SOURCE:
        return "演示评分"
    return "待生成"


def valuation_readiness(pe: float | None, pb: float | None) -> str:
    has_pe = isinstance(pe, (int, float)) and pe > 0
    has_pb = isinstance(pb, (int, float)) and pb > 0
    if has_pe and has_pb:
        return VALUATION_READY
    if has_pe or has_pb:
        return VALUATION_PARTIAL
    return VALUATION_MISSING


def report_data_status(source: str | None, *, pe: float | None = None, pb: float | None = None) -> str:
    readiness = valuation_readiness(pe, pb)
    if source == REAL_SCORE_SOURCE:
        if readiness == VALUATION_READY:
            return REPORT_STATUS_REAL
        if readiness == VALUATION_PARTIAL:
            return REPORT_STATUS_PARTIAL
        return REPORT_STATUS_PARTIAL_NO_VALUATION
    if source == DEMO_SCORE_SOURCE:
        return REPORT_STATUS_DEMO
    return REPORT_STATUS_INSUFFICIENT


def score_is_real(source: str | None) -> bool:
    return source == REAL_SCORE_SOURCE


def build_data_readiness(
    *,
    has_price: bool,
    has_financial: bool,
    has_technical: bool,
    has_score: bool,
    score_source: str | None,
) -> dict[str, Any]:
    is_real = score_is_real(score_source)
    if not has_price:
        readiness_level = "no_data"
    elif has_score and is_real and has_financial and has_technical:
        readiness_level = "ready_full"
    elif has_score and not is_real:
        readiness_level = "demo_score"
    elif has_price:
        readiness_level = "price_only"
    else:
        readiness_level = "no_data"

    return {
        "has_price": has_price,
        "has_financial": has_financial,
        "has_technical": has_technical,
        "has_score": has_score,
        "score_is_real": is_real,
        "readiness_level": readiness_level,
    }


def _has_column(db: Session, table: str, column: str) -> bool:
    inspector = inspect(db.get_bind())
    return any(item.get("name") == column for item in inspector.get_columns(table))


def mark_existing_scores_as_demo(db: Session) -> dict[str, int]:
    if not _has_column(db, "stock_scores", "score_source"):
        raise RuntimeError("stock_scores.score_source 字段不存在，无法标记历史评分来源")
    if not _has_column(db, "trade_signals", "signal_source"):
        raise RuntimeError("trade_signals.signal_source 字段不存在，无法标记历史信号来源")

    real_score_count = db.query(func.count(StockScore.id)).filter(StockScore.score_source == REAL_SCORE_SOURCE).scalar() or 0
    real_signal_count = db.query(func.count(TradeSignal.id)).filter(TradeSignal.signal_source == REAL_SIGNAL_SOURCE).scalar() or 0

    score_marked_count = (
        db.query(StockScore)
        .filter((StockScore.score_source.is_(None)) | (StockScore.score_source == UNKNOWN_SCORE_SOURCE))
        .update({StockScore.score_source: DEMO_SCORE_SOURCE}, synchronize_session=False)
    )
    signal_marked_count = (
        db.query(TradeSignal)
        .filter((TradeSignal.signal_source.is_(None)) | (TradeSignal.signal_source == UNKNOWN_SIGNAL_SOURCE))
        .update({TradeSignal.signal_source: DEMO_SIGNAL_SOURCE}, synchronize_session=False)
    )
    db.commit()

    demo_score_count = db.query(func.count(StockScore.id)).filter(StockScore.score_source == DEMO_SCORE_SOURCE).scalar() or 0
    demo_signal_count = db.query(func.count(TradeSignal.id)).filter(TradeSignal.signal_source == DEMO_SIGNAL_SOURCE).scalar() or 0

    return {
        "score_marked_count": int(score_marked_count or 0),
        "signal_marked_count": int(signal_marked_count or 0),
        "real_score_count": int(real_score_count),
        "demo_score_count": int(demo_score_count),
        "real_signal_count": int(real_signal_count),
        "demo_signal_count": int(demo_signal_count),
    }
