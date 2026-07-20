"""Unified research-display summary for dashboard, signals, stocks, and pools."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.daily_price import DailyPrice
from app.models.financial_metric import FinancialMetric
from app.models.report import Report
from app.models.research_report import ResearchReport
from app.models.stock import Stock
from app.models.stock_score import StockScore
from app.models.technical_indicator import TechnicalIndicator
from app.models.trade_signal import TradeSignal
from app.services.data_coverage import CORE_STOCKS
from app.services.data_credibility import DEMO_SCORE_SOURCE, DEMO_SIGNAL_SOURCE, REAL_SCORE_SOURCE, REAL_SIGNAL_SOURCE
from app.services.score_diagnostics import diagnose_real_scores
from app.services.system_status import build_system_status


def build_dashboard_research_summary(
    db: Session,
    *,
    include_demo: bool = False,
    score_date: date | None = None,
) -> dict[str, Any]:
    """Build the dashboard summary from persisted facts only.

    The full diagnostics service intentionally assembles per-stock price,
    financial, technical and coverage snapshots.  That is appropriate for a
    drill-down page but is too expensive for an interactive dashboard request.
    This projection uses the persisted scoring contract and never changes a
    score, signal or financial calculation.
    """
    selected_date = score_date or db.query(func.max(StockScore.score_date)).scalar()
    score_query = db.query(StockScore).filter(StockScore.score_date == selected_date)
    if not include_demo:
        score_query = score_query.filter(StockScore.score_source == REAL_SCORE_SOURCE)
    score_rows = score_query.all() if selected_date else []

    signal_query = db.query(TradeSignal).filter(TradeSignal.signal_date == selected_date)
    if not include_demo:
        signal_query = signal_query.filter(TradeSignal.signal_source == REAL_SIGNAL_SOURCE)
    signal_rows = signal_query.all() if selected_date else []
    signal_by_stock = {row.stock_id: row.signal_type for row in signal_rows}

    tier_counts = {
        "formal_real": 0,
        "real_observation": 0,
        "data_quality_limited": 0,
        "data_insufficient": 0,
        "demo_only": 0,
    }
    real_rows: list[StockScore] = []
    for row in score_rows:
        if row.score_source == DEMO_SCORE_SOURCE:
            tier_counts["demo_only"] += 1
            continue
        real_rows.append(row)
        signal_type = signal_by_stock.get(row.stock_id)
        if row.total_score is None or row.calculation_mode in {None, "unknown"}:
            tier_counts["data_insufficient"] += 1
        elif row.calculation_mode in {"price_driven", "partial_fundamental"}:
            tier_counts["data_quality_limited"] += 1
        elif signal_type in {"REDUCE", "SELL", "DATA_INSUFFICIENT"} or row.total_score < 55:
            tier_counts["real_observation"] += 1
        else:
            tier_counts["formal_real"] += 1

    signal_bucket_map = {
        "BUY": "HIGH_ATTENTION",
        "ADD": "ENHANCED_ATTENTION",
        "WATCH": "OBSERVATION",
        "REDUCE": "RISK_RISING",
        "SELL": "AVOID_OBSERVATION",
        "DATA_INSUFFICIENT": "DATA_INSUFFICIENT",
    }
    signal_distribution: dict[str, int] = {}
    for row in signal_rows:
        bucket = signal_bucket_map.get(row.signal_type or "NO_SIGNAL", row.signal_type or "NO_SIGNAL")
        signal_distribution[bucket] = signal_distribution.get(bucket, 0) + 1

    def _mean(field: str) -> float | None:
        values = [getattr(row, field) for row in real_rows if getattr(row, field) is not None]
        return round(sum(values) / len(values), 4) if values else None

    all_counts = {
        "stocks": db.query(func.count(Stock.id)).scalar() or 0,
        "prices": db.query(func.count(DailyPrice.id)).scalar() or 0,
        "financial_metrics": db.query(func.count(FinancialMetric.id)).scalar() or 0,
        "technical_indicators": db.query(func.count(TechnicalIndicator.id)).scalar() or 0,
        "scores": db.query(func.count(StockScore.id)).scalar() or 0,
        "signals": db.query(func.count(TradeSignal.id)).scalar() or 0,
        "reports": db.query(func.count(Report.id)).scalar() or 0,
        "research_reports": db.query(func.count(ResearchReport.id)).scalar() or 0,
    }
    real_score_count = db.query(func.count(StockScore.id)).filter(StockScore.score_source == REAL_SCORE_SOURCE).scalar() or 0
    demo_score_count = db.query(func.count(StockScore.id)).filter(StockScore.score_source == DEMO_SCORE_SOURCE).scalar() or 0
    real_signal_count = db.query(func.count(TradeSignal.id)).filter(TradeSignal.signal_source == REAL_SIGNAL_SOURCE).scalar() or 0
    demo_signal_count = db.query(func.count(TradeSignal.id)).filter(TradeSignal.signal_source == DEMO_SIGNAL_SOURCE).scalar() or 0

    if real_score_count and real_signal_count and all_counts["financial_metrics"] and all_counts["technical_indicators"]:
        data_mode, data_mode_label, warning = "real_ready", "真实数据已就绪", None
    elif real_score_count:
        data_mode, data_mode_label, warning = "real_partial", "真实评分部分就绪", "部分数据域仍待补齐，请结合数据状态阅读。"
    elif all_counts["prices"]:
        data_mode, data_mode_label, warning = "price_only", "真实行情已接入，评分待生成", "当前尚未形成可用的真实评分与信号。"
    else:
        data_mode, data_mode_label, warning = "unknown", "待核验", "当前数据链路状态尚未确认。"

    risk_rising_count = signal_distribution.get("RISK_RISING", 0)
    avoid_count = signal_distribution.get("AVOID_OBSERVATION", 0)
    launch_status = (
        "ready_for_internal" if tier_counts["formal_real"] else
        "limited_real_data" if tier_counts["real_observation"] else
        "data_quality_limited" if tier_counts["data_quality_limited"] else
        "demo_only" if tier_counts["demo_only"] and not real_rows else
        "not_ready"
    )
    summary_message = {
        "ready_for_internal": "当前已有可展示的真实研究样本，仍需结合风险提示阅读。",
        "limited_real_data": "当前真实样本处于研究观察阶段，暂不形成高关注结论。",
        "data_quality_limited": "真实评分链路已接通，但部分样本受数据完整度限制。",
        "demo_only": "当前仅有演示评分，不作为正式研究结论。",
        "not_ready": "当前尚未形成可展示的真实研究样本。",
    }[launch_status]

    core_ids = {
        row[0]
        for row in db.query(Stock.id).filter(Stock.symbol.in_(CORE_STOCKS)).all()
    }
    core_ready = sum(1 for row in real_rows if row.stock_id in core_ids and row.calculation_mode == "full_fundamental")
    averages = {name: _mean(name) for name in ("total_score", "quality_score", "valuation_score", "growth_score", "trend_score", "risk_score")}

    return {
        "include_demo": include_demo,
        "headline": summary_message,
        "system": {
            "data_mode": data_mode,
            "data_mode_label": data_mode_label,
            "warning": warning,
            "provider_mode": "live",
            "real_score_count": int(real_score_count),
            "demo_score_count": int(demo_score_count),
            "real_signal_count": int(real_signal_count),
            "demo_signal_count": int(demo_signal_count),
            "latest_updates": {
                "prices": str(db.query(func.max(DailyPrice.trade_date)).scalar() or "") or None,
                "scores": str(db.query(func.max(StockScore.score_date)).scalar() or "") or None,
                "signals": str(db.query(func.max(TradeSignal.signal_date)).scalar() or "") or None,
                "financials": str(db.query(func.max(FinancialMetric.report_date)).scalar() or "") or None,
                "technicals": str(db.query(func.max(TechnicalIndicator.trade_date)).scalar() or "") or None,
            },
            "counts": all_counts,
            "financial_metrics_count": int(all_counts["financial_metrics"]),
            "technical_indicators_count": int(all_counts["technical_indicators"]),
        },
        "diagnostics": {
            "score_date": str(selected_date) if selected_date else None,
            "real_count": len(real_rows),
            "demo_count": tier_counts["demo_only"],
            "formal_real_count": tier_counts["formal_real"],
            "real_observation_count": tier_counts["real_observation"],
            "data_quality_limited_count": tier_counts["data_quality_limited"],
            "data_insufficient_count": tier_counts["data_insufficient"],
            "risk_observation_count": risk_rising_count + avoid_count,
            "risk_rising_count": risk_rising_count,
            "avoid_observation_count": avoid_count,
            "core_total": len(CORE_STOCKS),
            "core_ready_full_count": core_ready,
            "launch_data_status": launch_status,
            "message": summary_message,
            "signal_distribution": signal_distribution,
            "display_tier_distribution": {key: value for key, value in tier_counts.items() if value},
            "top_reasons": [],
            "avg_total_score": averages["total_score"],
            "avg_quality_score": averages["quality_score"],
            "avg_valuation_score": averages["valuation_score"],
            "avg_growth_score": averages["growth_score"],
            "avg_trend_score": averages["trend_score"],
            "avg_risk_score": averages["risk_score"],
            "real_highest_score": round(max((row.total_score or 0) for row in real_rows), 1) if real_rows else 0,
            "items": [],
            "projection_method": "persisted_score_contract_v1",
        },
    }


def build_research_display_summary(
    db: Session,
    *,
    include_demo: bool = False,
    score_date: date | None = None,
) -> dict[str, Any]:
    system_status = build_system_status(db)
    diagnostics = diagnose_real_scores(db, score_date=score_date)
    diagnostics_summary = diagnostics.get("summary", {})
    low_score_reasons = diagnostics.get("low_score_reasons", [])[:5]
    diagnostics_items = diagnostics.get("items", [])
    real_items = [item for item in diagnostics_items if item.get("score_source") == "real_calculated"]
    signal_distribution = diagnostics.get("signal_distribution", {})
    risk_rising_count = signal_distribution.get("RISK_RISING", 0)
    avoid_observation_count = signal_distribution.get("AVOID_OBSERVATION", 0)
    risk_observation_count = risk_rising_count + avoid_observation_count
    real_highest_score = max((item.get("total_score") or 0) for item in real_items) if real_items else 0

    if diagnostics_summary.get("formal_real_count", 0) > 0:
        headline = "当前已有正式研究样本，可继续查看重点信号、股票池和个股追溯。"
    elif diagnostics_summary.get("real_count", 0) > 0:
        headline = "当前真实样本仍处于研究观察阶段，暂不形成正式高关注结论。"
    else:
        headline = "当前尚未形成可展示的真实研究样本，页面仅展示数据状态与待补齐项。"

    return {
        "include_demo": include_demo,
        "headline": headline,
        "system": {
            "data_mode": system_status.get("data_mode"),
            "data_mode_label": system_status.get("data_mode_label"),
            "warning": system_status.get("warning"),
            "provider_mode": system_status.get("provider_mode"),
            "real_score_count": system_status.get("real_score_count", 0),
            "demo_score_count": system_status.get("demo_score_count", 0),
            "real_signal_count": system_status.get("real_signal_count", 0),
            "demo_signal_count": system_status.get("demo_signal_count", 0),
            "latest_updates": system_status.get("latest_updates", {}),
            "counts": system_status.get("counts", {}),
            "financial_metrics_count": system_status.get("financial_metrics_count", 0),
            "technical_indicators_count": system_status.get("technical_indicators_count", 0),
        },
        "diagnostics": {
            "score_date": diagnostics_summary.get("score_date"),
            "real_count": diagnostics_summary.get("real_count", 0),
            "demo_count": diagnostics_summary.get("demo_count", 0),
            "formal_real_count": diagnostics_summary.get("formal_real_count", 0),
            "real_observation_count": diagnostics_summary.get("real_observation_count", 0),
            "data_quality_limited_count": diagnostics_summary.get("data_quality_limited_count", 0),
            "data_insufficient_count": diagnostics_summary.get("data_insufficient_count", 0),
            "risk_observation_count": risk_observation_count,
            "risk_rising_count": risk_rising_count,
            "avoid_observation_count": avoid_observation_count,
            "core_total": diagnostics_summary.get("core_total", 0),
            "core_ready_full_count": diagnostics_summary.get("core_ready_full_count", 0),
            "launch_data_status": diagnostics_summary.get("launch_data_status"),
            "message": diagnostics_summary.get("message"),
            "signal_distribution": diagnostics.get("signal_distribution", {}),
            "display_tier_distribution": diagnostics.get("display_tier_distribution", {}),
            "top_reasons": low_score_reasons,
            "avg_total_score": diagnostics_summary.get("avg_total_score"),
            "avg_quality_score": diagnostics_summary.get("avg_quality_score"),
            "avg_valuation_score": diagnostics_summary.get("avg_valuation_score"),
            "avg_growth_score": diagnostics_summary.get("avg_growth_score"),
            "avg_trend_score": diagnostics_summary.get("avg_trend_score"),
            "avg_risk_score": diagnostics_summary.get("avg_risk_score"),
            "real_highest_score": round(real_highest_score, 1) if real_highest_score else 0,
            "items": real_items[:20],
        },
    }
