from datetime import date, datetime

from fastapi.testclient import TestClient

from app.main import app
from app.services.resource_events import (
    ResourceEvent,
    format_sse_event,
    publish_resource_event,
    read_resource_event_batch,
    read_resource_events,
)


class FakeStreamBackend:
    def __init__(self):
        self.rows: list[tuple[str, dict[str, str]]] = []

    def append(self, payload: dict[str, str]) -> str:
        event_id = f"{len(self.rows) + 1}-0"
        self.rows.append((event_id, payload))
        return event_id

    def read(self, cursor: str, *, block_ms: int, count: int):
        cursor_index = int(cursor.split("-", 1)[0]) if cursor not in {"$", ""} else len(self.rows)
        return self.rows[cursor_index : cursor_index + count]


def _event(resource: str, *, version: int, user_id: int | None = None) -> ResourceEvent:
    return ResourceEvent(
        resource=resource,
        version=version,
        changed_at=datetime(2026, 7, 18, 16, 5, 0),
        data_as_of=date(2026, 7, 17),
        pipeline_run_id=9,
        user_id=user_id,
    )


def test_public_and_owned_events_are_visible_without_cross_user_leakage():
    backend = FakeStreamBackend()
    publish_resource_event(_event("market-data", version=3), backend=backend)
    publish_resource_event(_event("reports", version=4, user_id=11), backend=backend)
    publish_resource_event(_event("reports", version=8, user_id=12), backend=backend)

    events = read_resource_events(
        user_id=11,
        cursor="0-0",
        resources={"market-data", "reports"},
        backend=backend,
        block_ms=0,
    )

    assert [(event.resource, event.version, event.user_id) for event in events] == [
        ("market-data", 3, None),
        ("reports", 4, 11),
    ]
    assert events[-1].event_id == "2-0"


def test_resource_filter_does_not_emit_unrequested_resources():
    backend = FakeStreamBackend()
    publish_resource_event(_event("market-data", version=1), backend=backend)
    publish_resource_event(_event("candidates", version=2), backend=backend)

    events = read_resource_events(
        user_id=11,
        cursor="0-0",
        resources={"candidates"},
        backend=backend,
        block_ms=0,
    )

    assert [event.resource for event in events] == ["candidates"]


def test_filtered_private_events_advance_the_resume_cursor():
    backend = FakeStreamBackend()
    publish_resource_event(_event("reports", version=1, user_id=12), backend=backend)
    publish_resource_event(_event("reports", version=2, user_id=11), backend=backend)

    batch = read_resource_event_batch(
        user_id=11,
        cursor="0-0",
        resources={"reports"},
        backend=backend,
        block_ms=0,
    )

    assert [event.version for event in batch.events] == [2]
    assert batch.last_id == "2-0"


def test_sse_frame_contains_resume_id_and_structured_payload():
    event = _event("market-data", version=5)
    event.event_id = "7-0"

    frame = format_sse_event(event)

    assert frame.startswith("id: 7-0\nevent: resource_changed\n")
    assert '"resource":"market-data"' in frame
    assert '"version":5' in frame
    assert frame.endswith("\n\n")


def test_resource_event_stream_requires_an_authenticated_user():
    response = TestClient(app).get("/api/data/events")

    assert response.status_code == 401


def test_private_event_cannot_be_published_without_owner():
    backend = FakeStreamBackend()

    try:
        publish_resource_event(_event("reports", version=1), backend=backend)
    except ValueError as exc:
        assert "requires user_id" in str(exc)
    else:  # pragma: no cover - assertion guard
        raise AssertionError("private event without user_id must be rejected")
