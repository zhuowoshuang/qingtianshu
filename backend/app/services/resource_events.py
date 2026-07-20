from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime
import json
from typing import Protocol

from app.core.redis import append_resource_event, read_resource_event_rows


PUBLIC_RESOURCES = {
    "market-data",
    "dashboard",
    "candidates",
    "strategy-validation",
}
PRIVATE_RESOURCES = {
    "research-list",
    "reports",
    "tracking",
    "memories",
    "assistant",
}
ALLOWED_RESOURCES = PUBLIC_RESOURCES | PRIVATE_RESOURCES


class ResourceEventBackend(Protocol):
    def append(self, payload: dict[str, str]) -> str: ...

    def read(self, cursor: str, *, block_ms: int, count: int) -> list[tuple[str, dict[str, str]]]: ...


class RedisResourceEventBackend:
    def append(self, payload: dict[str, str]) -> str:
        return append_resource_event(payload)

    def read(self, cursor: str, *, block_ms: int, count: int) -> list[tuple[str, dict[str, str]]]:
        return read_resource_event_rows(cursor, block_ms=block_ms, count=count)


@dataclass
class ResourceEvent:
    resource: str
    version: int
    changed_at: datetime
    data_as_of: date | None
    pipeline_run_id: int | None
    user_id: int | None = None
    event_id: str | None = None

    def to_stream_fields(self) -> dict[str, str]:
        return {
            "resource": self.resource,
            "version": str(int(self.version)),
            "changed_at": self.changed_at.isoformat(),
            "data_as_of": self.data_as_of.isoformat() if self.data_as_of else "",
            "pipeline_run_id": str(self.pipeline_run_id) if self.pipeline_run_id is not None else "",
            "user_id": str(self.user_id) if self.user_id is not None else "",
        }

    def to_payload(self) -> dict:
        payload = asdict(self)
        payload["changed_at"] = self.changed_at.isoformat()
        payload["data_as_of"] = self.data_as_of.isoformat() if self.data_as_of else None
        return payload


@dataclass
class ResourceEventBatch:
    events: list[ResourceEvent]
    last_id: str


def _validate_event(event: ResourceEvent) -> None:
    if event.resource not in ALLOWED_RESOURCES:
        raise ValueError(f"unsupported resource event: {event.resource}")
    if event.resource in PRIVATE_RESOURCES and event.user_id is None:
        raise ValueError(f"private resource requires user_id: {event.resource}")
    if event.resource in PUBLIC_RESOURCES and event.user_id is not None:
        raise ValueError(f"public resource must not include user_id: {event.resource}")
    if event.version < 1:
        raise ValueError("resource version must be positive")


def publish_resource_event(
    event: ResourceEvent,
    *,
    backend: ResourceEventBackend | None = None,
) -> str:
    _validate_event(event)
    event_id = (backend or RedisResourceEventBackend()).append(event.to_stream_fields())
    event.event_id = event_id
    return event_id


def _parse_row(event_id: str, fields: dict[str, str]) -> ResourceEvent:
    data_as_of = fields.get("data_as_of") or None
    pipeline_run_id = fields.get("pipeline_run_id") or None
    user_id = fields.get("user_id") or None
    event = ResourceEvent(
        resource=fields["resource"],
        version=int(fields["version"]),
        changed_at=datetime.fromisoformat(fields["changed_at"]),
        data_as_of=date.fromisoformat(data_as_of) if data_as_of else None,
        pipeline_run_id=int(pipeline_run_id) if pipeline_run_id else None,
        user_id=int(user_id) if user_id else None,
        event_id=event_id,
    )
    _validate_event(event)
    return event


def read_resource_event_batch(
    *,
    user_id: int,
    cursor: str,
    resources: set[str],
    backend: ResourceEventBackend | None = None,
    block_ms: int = 15_000,
    count: int = 100,
) -> ResourceEventBatch:
    invalid = resources - ALLOWED_RESOURCES
    if invalid:
        raise ValueError(f"unsupported resources: {', '.join(sorted(invalid))}")
    rows = (backend or RedisResourceEventBackend()).read(cursor, block_ms=block_ms, count=count)
    visible: list[ResourceEvent] = []
    last_id = cursor
    for event_id, fields in rows:
        last_id = event_id
        event = _parse_row(event_id, fields)
        if event.resource not in resources:
            continue
        if event.user_id is not None and event.user_id != user_id:
            continue
        visible.append(event)
    return ResourceEventBatch(events=visible, last_id=last_id)


def read_resource_events(**kwargs) -> list[ResourceEvent]:
    return read_resource_event_batch(**kwargs).events


def format_sse_event(event: ResourceEvent) -> str:
    if not event.event_id:
        raise ValueError("SSE event requires event_id")
    payload = json.dumps(event.to_payload(), ensure_ascii=False, separators=(",", ":"))
    return f"id: {event.event_id}\nevent: resource_changed\ndata: {payload}\n\n"
