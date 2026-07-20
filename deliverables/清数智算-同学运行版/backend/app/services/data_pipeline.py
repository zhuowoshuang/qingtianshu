"""Auditable A-share close-to-research daily pipeline."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import logging
import os
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.redis import bump_cache_namespace, publish_resource_changed
from app.db.session import SessionLocal
from app.models.data_contract import TradingCalendarSession
from app.models.data_pipeline_run import DataPipelineRun
from app.models.daily_price import DailyPrice
from app.models.stock_score import StockScore
from app.services.candidate_loop import generate_candidate_batch
from app.services.outcome_backfill import backfill_v2_outcomes


logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _expected_session(db: Session, today: date) -> date | None:
    return db.query(TradingCalendarSession.session_date).filter(
        TradingCalendarSession.market == "A_SHARE",
        TradingCalendarSession.is_open.is_(True),
        TradingCalendarSession.session_date <= today,
    ).order_by(TradingCalendarSession.session_date.desc()).limit(1).scalar()


def _latest_fact_dates(db: Session) -> tuple[date | None, date | None]:
    price_date = db.query(DailyPrice.trade_date).order_by(DailyPrice.trade_date.desc()).limit(1).scalar()
    score_date = db.query(StockScore.score_date).order_by(StockScore.score_date.desc()).limit(1).scalar()
    return price_date, score_date


def _claim_run(db: Session, expected: date) -> tuple[DataPipelineRun, bool]:
    run_key = f"a-share-close:{expected.isoformat()}"
    existing = db.query(DataPipelineRun).filter(DataPipelineRun.run_key == run_key).first()
    if existing:
        retryable = existing.status in {"failed", "partial"} or (
            existing.status == "running" and existing.started_at and existing.started_at < _utcnow() - timedelta(hours=2)
        )
        if retryable:
            existing.status = "running"
            existing.current_stage = "claimed"
            existing.attempt_count += 1
            existing.started_at = _utcnow()
            existing.finished_at = None
            existing.error_type = None
            existing.error_detail = None
            db.commit()
            return existing, True
        return existing, False
    run = DataPipelineRun(
        run_key=run_key,
        expected_session=expected,
        status="running",
        current_stage="claimed",
        attempt_count=1,
        started_at=_utcnow(),
    )
    db.add(run)
    try:
        db.commit()
        db.refresh(run)
        return run, True
    except IntegrityError:
        db.rollback()
        return db.query(DataPipelineRun).filter(DataPipelineRun.run_key == run_key).one(), False


def run_daily_data_pipeline(*, sync_market_data: bool = True, today: date | None = None) -> dict[str, Any]:
    """Run once for an A-share session; concurrent invocations coalesce."""
    db = SessionLocal()
    today = today or date.today()
    run: DataPipelineRun | None = None
    try:
        expected = _expected_session(db, today)
        if expected is None:
            return {"status": "calendar_unavailable", "expected_session": None}
        run, claimed = _claim_run(db, expected)
        if not claimed:
            return {"status": run.status, "run_id": run.id, "duplicate": True, "expected_session": expected}

        if sync_market_data:
            run.current_stage = "market_data_sync"
            db.commit()
            from app.seed import refresh_daily
            refresh_daily()
            db.expire_all()

        run.current_stage = "quality_gate"
        price_date, score_date = _latest_fact_dates(db)
        run.data_as_of = price_date
        run.data_version = f"A_SHARE:{price_date or 'none'}:score:{score_date or 'none'}"
        db.commit()

        results: dict[str, Any] = {
            "expected_session": expected,
            "price_date": price_date,
            "score_date": score_date,
            "candidate_batches": {},
        }
        fresh = bool(price_date and score_date and price_date >= expected and score_date >= expected)
        if fresh:
            run.current_stage = "candidate_generation"
            db.commit()
            for mode in ("concentrated", "diversified"):
                batch = generate_candidate_batch(db, expected, mode, force=False, batch_type="close_confirmed")
                results["candidate_batches"][mode] = {
                    "id": batch.get("id"), "status": batch.get("status"), "candidate_count": batch.get("candidate_count")
                }

        run.current_stage = "outcome_backfill"
        db.commit()
        results["outcome_backfill"] = backfill_v2_outcomes(db, data_as_of=price_date)
        run.status = "completed" if fresh else "partial"
        run.current_stage = "completed"
        run.result_json = json.loads(json.dumps(results, ensure_ascii=False, default=str))
        run.finished_at = _utcnow()
        db.commit()

        versions = {name: bump_cache_namespace(name) for name in ("dashboard", "candidates", "strategy-validation", "tracking")}
        publish_resource_changed("market-data", {
            "run_id": run.id, "data_version": run.data_version, "data_as_of": price_date,
            "status": run.status, "cache_versions": versions,
        })
        return {"status": run.status, "run_id": run.id, "data_version": run.data_version, **results}
    except Exception as exc:
        logger.exception("A-share daily pipeline failed")
        db.rollback()
        if run is not None:
            run = db.query(DataPipelineRun).filter(DataPipelineRun.id == run.id).first()
            if run:
                run.status = "failed"
                run.current_stage = "failed"
                run.error_type = type(exc).__name__
                run.error_detail = str(exc)[:2000]
                run.finished_at = _utcnow()
                db.commit()
        raise
    finally:
        db.close()
