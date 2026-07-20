"""Idempotent V2 candidate outcome maturity and backfill service."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.models.candidate import CandidateBatch, CandidateItem, RealizedOutcome
from app.models.daily_price import DailyPrice
from app.models.stock import Stock
from app.models.tracking_record import TrackingRecord, TrackingReviewTask
from app.services.return_protocol_v2 import RETURN_PROTOCOL_VERSION, build_outcome


ELIGIBLE_STATUSES = {"not_matured", "pending_backfill"}


def latest_a_share_price_date(db: Session) -> date | None:
    return db.query(DailyPrice.trade_date).order_by(DailyPrice.trade_date.desc()).limit(1).scalar()


def _apply_outcome(target: RealizedOutcome, values: dict[str, Any]) -> bool:
    generated_at = values.get("calculation_generated_at")
    changed = False
    for field, value in values.items():
        if field in {"horizon", "calculation_generated_at"}:
            continue
        if getattr(target, field) != value:
            setattr(target, field, value)
            changed = True
    if changed and generated_at is not None:
        target.calculation_generated_at = generated_at
    return changed


def _sync_tracking_state(db: Session, candidate_item_id: int) -> int:
    outcomes = {
        row.horizon: row
        for row in db.query(RealizedOutcome).filter(
            RealizedOutcome.candidate_item_id == candidate_item_id,
            RealizedOutcome.return_protocol_version == RETURN_PROTOCOL_VERSION,
        )
    }
    records = db.query(TrackingRecord).filter(
        TrackingRecord.candidate_item_id == candidate_item_id,
        TrackingRecord.lifecycle_status != "archived",
    ).all()
    touched = 0
    for record in records:
        for horizon, field in (("T+3", "t3_outcome_status"), ("T+5", "t5_outcome_status"), ("T+10", "t10_outcome_status")):
            outcome = outcomes.get(horizon)
            status = outcome.result_status if outcome else "not_matured"
            if getattr(record, field) != status:
                setattr(record, field, status)
                touched += 1
            if outcome and outcome.result_status == "available":
                horizon_days = int(horizon.removeprefix("T+"))
                task = db.query(TrackingReviewTask).filter(
                    TrackingReviewTask.user_id == record.user_id,
                    TrackingReviewTask.tracking_id == record.id,
                    TrackingReviewTask.horizon == horizon_days,
                ).first()
                if task is None:
                    db.add(TrackingReviewTask(
                        user_id=record.user_id,
                        tracking_id=record.id,
                        horizon=horizon_days,
                        status="pending",
                        due_at=datetime.combine(outcome.target_date, datetime.min.time()) if outcome.target_date else None,
                    ))
                    touched += 1
        if outcomes.get("T+10") and outcomes["T+10"].result_status == "available" and record.review_status == "tracking":
            record.review_status = "pending_review"
            touched += 1
    return touched


def backfill_v2_outcomes(db: Session, *, data_as_of: date | None = None) -> dict[str, Any]:
    """Advance all persisted V2 outcomes using the latest complete stored bars.

    The function is safe to run repeatedly. It never computes with a date later
    than the newest stored daily bar and it never touches legacy outcomes.
    """
    cutoff = data_as_of or latest_a_share_price_date(db)
    if cutoff is None:
        return {"status": "no_market_data", "data_as_of": None, "scanned": 0, "updated": 0, "available": 0, "tracking_updates": 0}

    rows = (
        db.query(RealizedOutcome, CandidateItem, CandidateBatch, Stock)
        .join(CandidateItem, CandidateItem.id == RealizedOutcome.candidate_item_id)
        .join(CandidateBatch, CandidateBatch.id == CandidateItem.batch_id)
        .join(Stock, Stock.symbol == CandidateItem.symbol)
        .filter(
            RealizedOutcome.return_protocol_version == RETURN_PROTOCOL_VERSION,
            RealizedOutcome.result_status.in_(ELIGIBLE_STATUSES),
            Stock.market == "A_SHARE",
        )
        .all()
    )
    updated = available = tracking_updates = 0
    touched_items: set[int] = set()
    for outcome, item, batch, stock in rows:
        values = build_outcome(db, stock.id, batch.research_date, outcome.horizon, cutoff)
        if _apply_outcome(outcome, values):
            updated += 1
            touched_items.add(item.id)
        if outcome.result_status == "available":
            available += 1

    for item_id in touched_items:
        tracking_updates += _sync_tracking_state(db, item_id)
    db.commit()
    return {
        "status": "completed",
        "data_as_of": cutoff,
        "scanned": len(rows),
        "updated": updated,
        "available": available,
        "tracking_updates": tracking_updates,
        "generated_at": datetime.now(timezone.utc).replace(tzinfo=None),
        "return_protocol_version": RETURN_PROTOCOL_VERSION,
    }
