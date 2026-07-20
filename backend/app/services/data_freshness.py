from __future__ import annotations

from datetime import date, datetime, time
from typing import Any

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.data_contract import TradingCalendarSession
from app.models.data_pipeline_run import DataPipelineRun
from app.models.data_resource_version import DataResourceVersion
from app.models.daily_price import DailyPrice
from app.models.stock import Stock


PUBLIC_OWNER_KEY = "public"
ACTIVE_PIPELINE_STATES = {
    "pending",
    "fetching",
    "validating",
    "writing",
    "scoring",
    "generating_candidates",
    "backfilling",
    "publishing",
    "running",  # compatibility with the previous pipeline state
}


def resource_owner_key(user_id: int | None) -> str:
    return PUBLIC_OWNER_KEY if user_id is None else f"user:{int(user_id)}"


def _dialect_insert(db: Session):
    dialect = db.get_bind().dialect.name
    if dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert

        return insert
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert

        return insert
    return None


def advance_resource_version(
    db: Session,
    *,
    resource_name: str,
    data_as_of: date | None,
    pipeline_run_id: int | None,
    payload_digest: str | None,
    user_id: int | None = None,
) -> DataResourceVersion:
    """Atomically advance one resource scope inside the caller transaction."""
    normalized_name = resource_name.strip().lower()
    if not normalized_name:
        raise ValueError("resource_name is required")
    owner_key = resource_owner_key(user_id)
    insert = _dialect_insert(db)
    values = {
        "resource_name": normalized_name,
        "owner_key": owner_key,
        "user_id": user_id,
        "version": 1,
        "data_as_of": data_as_of,
        "pipeline_run_id": pipeline_run_id,
        "payload_digest": payload_digest,
    }
    if insert is not None:
        statement = insert(DataResourceVersion).values(**values).on_conflict_do_update(
            index_elements=["resource_name", "owner_key"],
            set_={
                "version": DataResourceVersion.version + 1,
                "user_id": user_id,
                "data_as_of": data_as_of,
                "pipeline_run_id": pipeline_run_id,
                "payload_digest": payload_digest,
                "updated_at": func.now(),
            },
        ).returning(DataResourceVersion.id)
        row_id = db.execute(statement).scalar_one()
        row = db.get(DataResourceVersion, row_id)
        if row is None:  # pragma: no cover - defensive guard
            raise RuntimeError("resource version upsert did not return a row")
        db.refresh(row)
        return row

    row = (
        db.query(DataResourceVersion)
        .filter(
            DataResourceVersion.resource_name == normalized_name,
            DataResourceVersion.owner_key == owner_key,
        )
        .with_for_update()
        .one_or_none()
    )
    if row is None:
        row = DataResourceVersion(**values)
        db.add(row)
    else:
        row.version += 1
        row.user_id = user_id
        row.data_as_of = data_as_of
        row.pipeline_run_id = pipeline_run_id
        row.payload_digest = payload_digest
    try:
        db.flush()
    except IntegrityError:
        raise RuntimeError("concurrent resource version update must be retried")
    return row


DATA_CLOSE_READY_AT = time(15, 10)


def latest_complete_session(db: Session, current_time: datetime) -> date | None:
    """Return the latest completed A-share session, never today's intraday bar."""
    upper_bound = current_time.date()
    current_is_open = bool(
        db.query(TradingCalendarSession.id)
        .filter(
            TradingCalendarSession.market == "A_SHARE",
            TradingCalendarSession.session_date == upper_bound,
            TradingCalendarSession.is_open.is_(True),
        )
        .first()
    )
    if current_is_open and current_time.time() < DATA_CLOSE_READY_AT:
        query = db.query(TradingCalendarSession.session_date).filter(
            TradingCalendarSession.session_date < upper_bound,
        )
    else:
        query = db.query(TradingCalendarSession.session_date).filter(
            TradingCalendarSession.session_date <= upper_bound,
        )
    return (
        query
        .filter(
            TradingCalendarSession.market == "A_SHARE",
            TradingCalendarSession.is_open.is_(True),
        )
        .order_by(TradingCalendarSession.session_date.desc())
        .limit(1)
        .scalar()
    )


def _latest_a_share_price_session(db: Session) -> date | None:
    return (
        db.query(func.max(DailyPrice.trade_date))
        .join(Stock, Stock.id == DailyPrice.stock_id)
        .filter(Stock.market == "A_SHARE", Stock.status == "ACTIVE")
        .scalar()
    )


def _lag_sessions(db: Session, latest: date | None, target: date | None) -> int | None:
    if target is None:
        return None
    query = db.query(func.count(TradingCalendarSession.id)).filter(
        TradingCalendarSession.market == "A_SHARE",
        TradingCalendarSession.is_open.is_(True),
        TradingCalendarSession.session_date <= target,
    )
    if latest is not None:
        query = query.filter(TradingCalendarSession.session_date > latest)
    return int(query.scalar() or 0)


def build_data_status(db: Session, *, now: datetime | None = None, user_id: int | None = None) -> dict[str, Any]:
    current_time = now or datetime.now()
    target = latest_complete_session(db, current_time)
    latest = _latest_a_share_price_session(db)
    active_run = None
    if target is not None:
        active_run = (
            db.query(DataPipelineRun)
            .filter(DataPipelineRun.expected_session == target)
            .order_by(DataPipelineRun.id.desc())
            .first()
        )

    if target is None:
        state = "calendar_unavailable"
    elif active_run and active_run.status in ACTIVE_PIPELINE_STATES:
        state = "syncing"
    elif active_run and active_run.status == "waiting_provider":
        state = "waiting_provider"
    elif active_run and active_run.status == "partial":
        state = "quality_blocked"
    elif active_run and active_run.status == "failed":
        state = "failed"
    elif latest is not None and latest >= target:
        state = "ready"
    else:
        state = "stale"

    coverage = active_run.coverage_json if active_run and isinstance(active_run.coverage_json, dict) else {}
    ratio = coverage.get("ratio")
    progress = round(float(ratio) * 100, 1) if isinstance(ratio, (int, float)) else None
    owner_keys = [PUBLIC_OWNER_KEY]
    if user_id is not None:
        owner_keys.append(resource_owner_key(user_id))
    versions = {
        row.resource_name: {
            "version": row.version,
            "data_as_of": row.data_as_of.isoformat() if row.data_as_of else None,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        }
        for row in db.query(DataResourceVersion)
        .filter(DataResourceVersion.owner_key.in_(owner_keys))
        .all()
    }
    latest_success_at = versions.get("market-data", {}).get("updated_at")

    return {
        "state": state,
        "market": "A_SHARE",
        "target_session": target.isoformat() if target else None,
        "latest_successful_session": latest.isoformat() if latest else None,
        "lag_sessions": _lag_sessions(db, latest, target),
        "serving_stale_snapshot": bool(target and (state != "ready" or latest is None or latest < target)),
        "current_stage": active_run.current_stage if active_run else None,
        "progress": progress,
        "coverage": coverage,
        "pipeline_run_id": active_run.id if active_run else None,
        "next_retry_at": active_run.next_retry_at.isoformat() if active_run and active_run.next_retry_at else None,
        "latest_success_at": latest_success_at,
        "resource_versions": versions,
    }
