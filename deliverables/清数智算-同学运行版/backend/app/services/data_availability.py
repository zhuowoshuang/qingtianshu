"""Read-only availability ledger derived from the existing research tables."""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.daily_price import DailyPrice
from app.models.financial_metric import FinancialMetric
from app.models.stock import Stock
from app.models.stock_score import StockScore
from app.models.technical_indicator import TechnicalIndicator
from app.services.data_credibility import REAL_SCORE_SOURCE


AVAILABILITY_STATUSES = (
    "full_fundamental",
    "partial_fundamental",
    "price_driven",
    "insufficient",
    "not_scored",
    "no_price",
    "stale",
    "calculation_failed",
    "unsupported_market",
)


def _latest_rows(db: Session) -> dict[str, Any]:
    latest_batch = (
        db.query(func.max(StockScore.score_date))
        .filter(StockScore.score_source == REAL_SCORE_SOURCE)
        .scalar()
    )
    price_dates = dict(
        db.query(DailyPrice.stock_id, func.max(DailyPrice.trade_date))
        .group_by(DailyPrice.stock_id)
        .all()
    )
    financial_dates = dict(
        db.query(FinancialMetric.stock_id, func.max(FinancialMetric.report_date))
        .group_by(FinancialMetric.stock_id)
        .all()
    )
    technical_dates = dict(
        db.query(TechnicalIndicator.stock_id, func.max(TechnicalIndicator.trade_date))
        .group_by(TechnicalIndicator.stock_id)
        .all()
    )
    score_rows = (
        db.query(StockScore)
        .filter(StockScore.score_source == REAL_SCORE_SOURCE)
        .order_by(StockScore.score_date.desc(), StockScore.id.desc())
        .all()
    )
    latest_scores: dict[int, StockScore] = {}
    current_scores: dict[int, StockScore] = {}
    for score in score_rows:
        latest_scores.setdefault(score.stock_id, score)
        if latest_batch and score.score_date == latest_batch:
            current_scores.setdefault(score.stock_id, score)
    return {
        "latest_batch": latest_batch,
        "price_dates": price_dates,
        "financial_dates": financial_dates,
        "technical_dates": technical_dates,
        "latest_scores": latest_scores,
        "current_scores": current_scores,
    }


def _status_for_stock(stock: Stock, data: dict[str, Any], *, current_batch: date | None) -> tuple[str, str | None]:
    if stock.market not in {"A_SHARE", "HK"}:
        return "unsupported_market", "market_not_supported"
    price_as_of = data["price_dates"].get(stock.id)
    score = data["current_scores"].get(stock.id)
    if price_as_of is None:
        return "no_price", "price_not_available"
    if score is None:
        if data["latest_scores"].get(stock.id) is None:
            return "not_scored", "no_current_score"
        return "stale", "score_not_in_current_batch"
    mode = getattr(score, "calculation_mode", None)
    if mode in {"full_fundamental", "partial_fundamental", "price_driven", "insufficient"}:
        if current_batch and price_as_of < current_batch - timedelta(days=10):
            return "stale", "price_older_than_current_batch"
        return mode, None
    if mode in {"unknown", "demo"} or mode is None:
        return "calculation_failed", "score_mode_unresolved"
    return "insufficient", "score_mode_unresolved"


def build_availability_ledger(db: Session, *, include_items: bool = True) -> dict[str, Any]:
    data = _latest_rows(db)
    current_batch = data["latest_batch"]
    stocks = db.query(Stock).filter(Stock.status == "ACTIVE").order_by(Stock.symbol.asc()).all()
    items: list[dict[str, Any]] = []
    counts = Counter()
    for stock in stocks:
        status, reason = _status_for_stock(stock, data, current_batch=current_batch)
        score = data["current_scores"].get(stock.id)
        price_as_of = data["price_dates"].get(stock.id)
        financial_as_of = data["financial_dates"].get(stock.id)
        technical_as_of = data["technical_dates"].get(stock.id)
        counts[status] += 1
        items.append(
            {
                "symbol": stock.symbol,
                "market": stock.market,
                "availability_status": status,
                "calculation_mode": getattr(score, "calculation_mode", None) if score else None,
                "data_status": "available" if status == "full_fundamental" else "partial" if status in {"partial_fundamental", "price_driven"} else "insufficient",
                "price_as_of": str(price_as_of) if price_as_of else None,
                "valuation_as_of": str(price_as_of) if price_as_of else None,
                "financial_as_of": str(financial_as_of) if financial_as_of else None,
                "technical_as_of": str(technical_as_of) if technical_as_of else None,
                "score_as_of": str(getattr(score, "score_date", None)) if score else None,
                "batch_id": getattr(score, "batch_id", None) if score else None,
                "completeness_score": getattr(score, "completeness_score", None) if score else None,
                "missing_fields": getattr(score, "missing_fields", None) or ([reason] if reason else []),
                "failure_reason": reason,
                "source": "database",
                "method_version": getattr(score, "method_version", None) if score else None,
            }
        )
    current = [item for item in items if item["score_as_of"] == str(current_batch)]
    result = {
        "universe_total": len(items),
        "current_batch_id": f"score-{current_batch}" if current_batch else None,
        "current_batch_as_of": str(current_batch) if current_batch else None,
        "current_batch_security_count": len(current),
        "historical_scored_security_count": sum(1 for item in items if item["score_as_of"]),
        "counts": {status: int(counts.get(status, 0)) for status in AVAILABILITY_STATUSES},
        "record_counts": {
            "historical_score_records": db.query(func.count(StockScore.id)).filter(StockScore.score_source == REAL_SCORE_SOURCE).scalar() or 0,
            "current_batch_score_records": db.query(func.count(StockScore.id)).filter(StockScore.score_source == REAL_SCORE_SOURCE, StockScore.score_date == current_batch).scalar() or 0,
            "current_batch_unique_securities": len(current),
        },
        "definition": "ACTIVE stocks; current status uses latest real score batch and latest available price/financial/technical evidence.",
    }
    if include_items:
        result["items"] = items
    return result
