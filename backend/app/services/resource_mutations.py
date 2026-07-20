from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import logging

from sqlalchemy import event, func
from sqlalchemy.orm import Session

from app.models.daily_price import DailyPrice
from app.models.stock import Stock
from app.services.data_freshness import advance_resource_version
from app.services.resource_events import ResourceEvent, publish_resource_event


MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
logger = logging.getLogger(__name__)
_STAGED_EVENTS_KEY = "resource_events_after_commit"
PATH_RESOURCES: tuple[tuple[str, str, bool], ...] = (
    ("/api/research-list", "research-list", True),
    ("/api/tracking", "tracking", True),
    ("/api/reports", "reports", True),
    ("/api/memory-review", "memories", True),
    ("/api/memories", "memories", True),
    ("/api/reflections", "memories", True),
    ("/api/patterns", "memories", True),
    ("/api/memory-reports", "memories", True),
    ("/api/conversations", "assistant", True),
    # Compatibility prefixes for older clients. Current routes do not use
    # the /api/ai namespace, but retaining these mappings is harmless.
    ("/api/ai/memories", "memories", True),
    ("/api/ai/reflections", "memories", True),
    ("/api/ai/patterns", "memories", True),
    ("/api/ai/memory-reports", "memories", True),
    ("/api/ai/conversations", "assistant", True),
    ("/api/candidates", "candidates", False),
)


def mutation_resource(method: str, path: str) -> tuple[str, bool] | None:
    if method.upper() not in MUTATING_METHODS:
        return None
    for prefix, resource, private in PATH_RESOURCES:
        if path.startswith(prefix):
            return resource, private
    return None


def record_resource_mutation(
    db: Session,
    *,
    resource: str,
    user_id: int | None,
    request_id: str,
    method: str,
    path: str,
) -> ResourceEvent:
    data_as_of = (
        db.query(func.max(DailyPrice.trade_date))
        .join(Stock, Stock.id == DailyPrice.stock_id)
        .filter(Stock.market == "A_SHARE", Stock.status == "ACTIVE")
        .scalar()
    )
    digest = hashlib.sha256(f"{request_id}:{method}:{path}".encode("utf-8")).hexdigest()
    version = advance_resource_version(
        db,
        resource_name=resource,
        data_as_of=data_as_of,
        pipeline_run_id=None,
        payload_digest=digest,
        user_id=user_id,
    )
    db.flush()
    db.refresh(version)
    event_payload = ResourceEvent(
        resource=resource,
        version=version.version,
        changed_at=datetime.now(timezone.utc),
        data_as_of=version.data_as_of,
        pipeline_run_id=None,
        user_id=user_id,
    )
    db.info.setdefault(_STAGED_EVENTS_KEY, []).append(event_payload)
    return event_payload


def deliver_resource_mutation(event: ResourceEvent) -> None:
    publish_resource_event(event)


@event.listens_for(Session, "after_commit")
def _deliver_committed_resource_mutations(session: Session) -> None:
    events = session.info.pop(_STAGED_EVENTS_KEY, [])
    for item in events:
        try:
            deliver_resource_mutation(item)
        except Exception as exc:
            # The version is already durable. Clients recover through the
            # authenticated 15-second status poll when Redis is unavailable.
            logger.warning(
                "resource event delivery deferred to polling resource=%s version=%s type=%s",
                item.resource,
                item.version,
                type(exc).__name__,
            )


@event.listens_for(Session, "after_rollback")
def _discard_rolled_back_resource_mutations(session: Session) -> None:
    session.info.pop(_STAGED_EVENTS_KEY, None)
