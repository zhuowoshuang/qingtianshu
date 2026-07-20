from collections.abc import Iterator

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.auth import get_current_user
from app.core.redis import is_redis_available
from app.db.session import get_db
from app.services.data_freshness import build_data_status
from app.services.resource_events import (
    ALLOWED_RESOURCES,
    format_sse_event,
    read_resource_event_batch,
)


router = APIRouter(prefix="/api/data", tags=["data-runtime"])


@router.get("/status")
def data_status(
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    """Return user-safe A-share freshness state without provider secrets."""
    return build_data_status(db, user_id=user.id)


def _parse_resources(value: str | None) -> set[str]:
    requested = {item.strip() for item in (value or "").split(",") if item.strip()}
    if not requested:
        return set(ALLOWED_RESOURCES)
    invalid = requested - ALLOWED_RESOURCES
    if invalid:
        raise HTTPException(status_code=422, detail=f"不支持的数据资源：{', '.join(sorted(invalid))}")
    return requested


@router.get("/events")
def data_events(
    resources: str | None = Query(None, description="Comma-separated resource names"),
    cursor: str | None = Query(None),
    last_event_id: str | None = Header(None, alias="Last-Event-ID"),
    user=Depends(get_current_user),
):
    """Authenticated resource change stream; cookie auth keeps EventSource usable."""
    if not is_redis_available():
        raise HTTPException(status_code=503, detail="实时数据通知暂不可用，请使用状态接口轮询")
    requested = _parse_resources(resources)
    initial_cursor = last_event_id or cursor or "$"

    def events() -> Iterator[str]:
        stream_cursor = initial_cursor
        yield "retry: 3000\n\n"
        while True:
            batch = read_resource_event_batch(
                user_id=user.id,
                cursor=stream_cursor,
                resources=requested,
                block_ms=15_000,
            )
            stream_cursor = batch.last_id
            if batch.events:
                for event in batch.events:
                    yield format_sse_event(event)
            else:
                yield ": keep-alive\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )
