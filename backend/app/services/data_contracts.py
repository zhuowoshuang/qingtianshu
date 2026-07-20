from __future__ import annotations

from dataclasses import dataclass
from datetime import date
try:
    from enum import StrEnum
except ImportError:  # Python 3.9/3.10 runtime compatibility
    from enum import Enum

    class StrEnum(str, Enum):
        """Backport of the string-valued enum behavior used by Python 3.11."""
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.daily_price import DailyPrice
from app.models.financial_metric import FinancialMetric
from app.models.stock_score import StockScore


class DataQualityStatus(StrEnum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    INSUFFICIENT = "insufficient"
    STALE = "stale"
    UNAVAILABLE = "unavailable"
    NOT_APPLICABLE = "not_applicable"


class ResultStatus(StrEnum):
    AVAILABLE = "available"
    PENDING_BACKFILL = "pending_backfill"
    NOT_MATURED = "not_matured"
    UNAVAILABLE = "unavailable"
    EXCLUDED = "excluded"
    NOT_APPLICABLE = "not_applicable"


class SnapshotAlignmentStatus(StrEnum):
    ALIGNED = "aligned"
    PARTIALLY_ALIGNED = "partially_aligned"
    STALE = "stale"
    INCONSISTENT = "inconsistent"


def coverage_payload(
    *, numerator: int, denominator: int, universe_name: str, data_as_of: date | None,
    exclusion_count: int = 0, reason_breakdown: dict[str, int] | None = None,
) -> dict[str, Any]:
    missing_count = max(0, denominator - numerator - exclusion_count)
    return {
        "numerator": numerator,
        "denominator": denominator,
        "ratio": (numerator / denominator) if denominator else None,
        "universe_name": universe_name,
        "data_as_of": data_as_of,
        "missing_count": missing_count,
        "exclusion_count": exclusion_count,
        "reason_breakdown": reason_breakdown or {},
    }


def alignment_status(
    *, market_data_as_of: date | None, financial_data_as_of: date | None,
    valuation_data_as_of: date | None, score_data_as_of: date | None,
) -> SnapshotAlignmentStatus:
    values = [market_data_as_of, financial_data_as_of, valuation_data_as_of, score_data_as_of]
    if market_data_as_of is None or score_data_as_of is None:
        return SnapshotAlignmentStatus.INCONSISTENT
    present = [value for value in values if value is not None]
    if len(present) < len(values):
        return SnapshotAlignmentStatus.PARTIALLY_ALIGNED
    if len(set(present)) == 1:
        return SnapshotAlignmentStatus.ALIGNED
    oldest = min(present)
    if (market_data_as_of - oldest).days > 365:
        return SnapshotAlignmentStatus.STALE
    return SnapshotAlignmentStatus.PARTIALLY_ALIGNED


def database_fact_dates(db: Session) -> dict[str, date | None]:
    market = db.query(func.max(DailyPrice.trade_date)).scalar()
    financial = db.query(func.max(FinancialMetric.created_at)).scalar()
    score = db.query(func.max(StockScore.score_date)).scalar()
    valuation = None
    try:
        row = db.execute(__import__("sqlalchemy").text("SELECT MAX(trade_date) FROM valuation_snapshots_staging_v2 WHERE market='A'" )).scalar()
        valuation = date.fromisoformat(row) if isinstance(row, str) else row
    except Exception:
        valuation = None
    financial_date = financial.date() if hasattr(financial, "date") else financial
    return {
        "market_data_as_of": market,
        "financial_data_as_of": financial_date,
        "valuation_data_as_of": valuation,
        "score_data_as_of": score,
    }
