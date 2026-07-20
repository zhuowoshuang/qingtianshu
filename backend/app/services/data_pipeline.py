"""Auditable A-share close-to-research daily pipeline."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
import logging
import uuid
from typing import Any

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.redis import bump_cache_namespace, publish_resource_changed
from app.db.session import SessionLocal
from app.models.data_pipeline_run import DataPipelineRun
from app.models.daily_price import DailyPrice
from app.models.stock import Stock
from app.models.stock_score import StockScore
from app.services.candidate_loop import generate_candidate_batch
from app.services.data_freshness import advance_resource_version, latest_complete_session
from app.services.market_data_ingestion import (
    BatchProviderResult,
    assess_a_share_price_coverage,
    fetch_tushare_daily_batch,
    persist_tushare_daily_batch,
)
from app.services.outcome_backfill import backfill_v2_outcomes
from app.services.resource_events import ResourceEvent, publish_resource_event
from app.services.scoring import score_all_stocks


logger = logging.getLogger(__name__)
RETRY_DELAY = timedelta(minutes=5)
PUBLIC_PIPELINE_RESOURCES = ("market-data", "dashboard", "candidates", "strategy-validation")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _expected_session(db: Session, today: date | None) -> date | None:
    current_time = datetime.combine(today, time(23, 59)) if today else datetime.now()
    return latest_complete_session(db, current_time)


def _latest_fact_dates(db: Session) -> tuple[date | None, date | None]:
    price_date = (
        db.query(func.max(DailyPrice.trade_date))
        .join(Stock, Stock.id == DailyPrice.stock_id)
        .filter(Stock.market == "A_SHARE", Stock.status == "ACTIVE")
        .scalar()
    )
    score_date = (
        db.query(func.max(StockScore.score_date))
        .join(Stock, Stock.id == StockScore.stock_id)
        .filter(Stock.market == "A_SHARE", Stock.status == "ACTIVE", StockScore.score_source == "real_calculated")
        .scalar()
    )
    return price_date, score_date


def _claim_run(db: Session, expected: date) -> tuple[DataPipelineRun, bool]:
    run_key = f"a-share-close:{expected.isoformat()}"
    existing = db.query(DataPipelineRun).filter(DataPipelineRun.run_key == run_key).first()
    now = _utcnow()
    if existing:
        retryable = existing.status in {"failed", "partial", "waiting_provider"} or (
            existing.status in {"running", "fetching", "validating", "writing", "scoring", "generating_candidates", "backfilling", "publishing"}
            and existing.started_at
            and existing.started_at < now - timedelta(minutes=20)
        )
        if retryable:
            existing.status = "running"
            existing.current_stage = "claimed"
            existing.stage_started_at = now
            existing.attempt_count += 1
            existing.request_id = str(uuid.uuid4())
            existing.started_at = now
            existing.finished_at = None
            existing.next_retry_at = None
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
        stage_started_at=now,
        request_id=str(uuid.uuid4()),
        attempt_count=1,
        started_at=now,
    )
    db.add(run)
    try:
        db.commit()
        db.refresh(run)
        return run, True
    except IntegrityError:
        db.rollback()
        return db.query(DataPipelineRun).filter(DataPipelineRun.run_key == run_key).one(), False


def _set_stage(db: Session, run: DataPipelineRun, stage: str, *, status: str | None = None) -> None:
    run.current_stage = stage
    run.stage_started_at = _utcnow()
    if status:
        run.status = status
    db.commit()


def decide_ingestion_state(
    provider_result: BatchProviderResult,
    coverage: dict[str, Any] | None,
) -> dict[str, bool | str]:
    if not provider_result.ok:
        return {
            "status": "waiting_provider" if provider_result.retryable else "failed",
            "continue_pipeline": False,
            "retry": provider_result.retryable,
        }
    if not coverage or not coverage.get("ready"):
        return {"status": "partial", "continue_pipeline": False, "retry": True}
    return {"status": "ready", "continue_pipeline": True, "retry": False}


def _stop_after_ingestion(
    db: Session,
    run: DataPipelineRun,
    *,
    decision: dict[str, bool | str],
    provider_result: BatchProviderResult,
    coverage: dict[str, Any] | None,
    write_result: dict[str, Any] | None,
) -> dict[str, Any]:
    run.status = str(decision["status"])
    run.current_stage = "provider_wait" if run.status == "waiting_provider" else "quality_gate"
    run.coverage_json = coverage
    run.next_retry_at = _utcnow() + RETRY_DELAY if decision["retry"] else None
    run.error_type = "provider_unavailable" if not provider_result.ok else "coverage_below_threshold"
    run.error_detail = (provider_result.error or "A-share price coverage is below 98%")[:2000]
    run.finished_at = _utcnow()
    result = {
        "expected_session": run.expected_session,
        "provider_state": provider_result.provider_state,
        "coverage": coverage,
        "write": write_result,
        "next_retry_at": run.next_retry_at,
    }
    run.result_json = json.loads(json.dumps(result, ensure_ascii=False, default=str))
    db.commit()
    return {"status": run.status, "run_id": run.id, **result}


def _payload_digest(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def run_daily_data_pipeline(*, sync_market_data: bool = True, today: date | None = None) -> dict[str, Any]:
    """Run once for the latest complete A-share session; concurrent calls coalesce."""
    db = SessionLocal()
    run: DataPipelineRun | None = None
    try:
        expected = _expected_session(db, today)
        if expected is None:
            return {"status": "calendar_unavailable", "expected_session": None}
        run, claimed = _claim_run(db, expected)
        if not claimed:
            return {
                "status": run.status,
                "run_id": run.id,
                "duplicate": True,
                "expected_session": expected,
                "coverage": run.coverage_json,
            }

        write_result: dict[str, Any] | None = None
        if sync_market_data:
            _set_stage(db, run, "fetching", status="fetching")
            provider_result = fetch_tushare_daily_batch(expected)
            coverage: dict[str, Any] | None = None
            if provider_result.ok:
                _set_stage(db, run, "writing", status="writing")
                write_result = persist_tushare_daily_batch(
                    db,
                    expected_session=expected,
                    daily_rows=provider_result.daily_rows,
                    daily_basic_rows=provider_result.daily_basic_rows,
                )
                db.commit()
                _set_stage(db, run, "validating", status="validating")
                coverage = assess_a_share_price_coverage(db, expected)
                run.coverage_json = coverage
                run.data_as_of = expected if coverage.get("covered") else None
                db.commit()
            decision = decide_ingestion_state(provider_result, coverage)
            if not decision["continue_pipeline"]:
                return _stop_after_ingestion(
                    db,
                    run,
                    decision=decision,
                    provider_result=provider_result,
                    coverage=coverage,
                    write_result=write_result,
                )
        else:
            coverage = assess_a_share_price_coverage(db, expected)
            provider_result = BatchProviderResult(ok=True, daily_rows=[], daily_basic_rows=[], provider_state="database_only")
            decision = decide_ingestion_state(provider_result, coverage)
            if not decision["continue_pipeline"]:
                return _stop_after_ingestion(
                    db,
                    run,
                    decision=decision,
                    provider_result=provider_result,
                    coverage=coverage,
                    write_result=None,
                )

        _set_stage(db, run, "scoring", status="scoring")
        scores = score_all_stocks(db, expected, financial_as_of_date=expected, markets=("A_SHARE",))
        score_count = len(scores)

        _set_stage(db, run, "generating_candidates", status="generating_candidates")
        candidate_batches: dict[str, Any] = {}
        for mode in ("concentrated", "diversified"):
            batch = generate_candidate_batch(db, expected, mode, force=False, batch_type="close_confirmed")
            candidate_batches[mode] = {
                "id": batch.get("id"),
                "status": batch.get("status"),
                "candidate_count": batch.get("candidate_count"),
            }

        _set_stage(db, run, "backfilling", status="backfilling")
        outcome_result = backfill_v2_outcomes(db, data_as_of=expected)
        price_date, score_date = _latest_fact_dates(db)
        results: dict[str, Any] = {
            "expected_session": expected,
            "price_date": price_date,
            "score_date": score_date,
            "score_count": score_count,
            "coverage": coverage,
            "write": write_result,
            "candidate_batches": candidate_batches,
            "outcome_backfill": outcome_result,
        }
        run.data_as_of = expected
        run.data_version = f"A_SHARE:{expected}:score:{score_date or 'none'}"
        run.status = "completed"
        run.current_stage = "publishing"
        run.stage_started_at = _utcnow()
        run.next_retry_at = None
        run.error_type = None
        run.error_detail = None
        run.finished_at = _utcnow()
        run.result_json = json.loads(json.dumps(results, ensure_ascii=False, default=str))

        digest = _payload_digest(results)
        version_rows = [
            advance_resource_version(
                db,
                resource_name=name,
                data_as_of=expected,
                pipeline_run_id=run.id,
                payload_digest=digest,
            )
            for name in PUBLIC_PIPELINE_RESOURCES
        ]
        db.commit()

        delivery_errors: list[str] = []
        versions: dict[str, int] = {}
        for row in version_rows:
            db.refresh(row)
            versions[row.resource_name] = row.version
            bump_cache_namespace(row.resource_name)
            try:
                publish_resource_event(
                    ResourceEvent(
                        resource=row.resource_name,
                        version=row.version,
                        changed_at=_utcnow(),
                        data_as_of=row.data_as_of,
                        pipeline_run_id=run.id,
                    )
                )
            except Exception as exc:  # DB version allows scheduler reconciliation after Redis recovery.
                logger.error("Resource event delivery failed for %s: %s", row.resource_name, exc)
                delivery_errors.append(row.resource_name)
        publish_resource_changed(
            "market-data",
            {
                "run_id": run.id,
                "data_version": run.data_version,
                "data_as_of": expected,
                "status": run.status,
                "resource_versions": versions,
            },
        )
        return {
            "status": run.status,
            "run_id": run.id,
            "data_version": run.data_version,
            "resource_versions": versions,
            "event_delivery": "degraded" if delivery_errors else "delivered",
            "event_delivery_failures": delivery_errors,
            **results,
        }
    except Exception as exc:
        logger.exception("A-share daily pipeline failed")
        db.rollback()
        if run is not None:
            recovered = db.query(DataPipelineRun).filter(DataPipelineRun.id == run.id).first()
            if recovered:
                recovered.status = "failed"
                recovered.current_stage = "failed"
                recovered.error_type = type(exc).__name__
                recovered.error_detail = str(exc)[:2000]
                recovered.next_retry_at = _utcnow() + RETRY_DELAY
                recovered.finished_at = _utcnow()
                db.commit()
        raise
    finally:
        db.close()
