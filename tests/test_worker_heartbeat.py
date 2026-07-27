from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.db import Database
from app.services.worker_heartbeat import WorkerHeartbeat


def test_worker_heartbeat_records_last_success(tmp_path) -> None:
    database = Database(tmp_path / "app.db", tmp_path / "workspaces")
    database.initialize()
    heartbeat = WorkerHeartbeat(database)

    heartbeat.record("worker-a", state="idle", successful=True)
    row = heartbeat.latest("worker-a")

    assert row is not None
    assert row["state"] == "idle"
    assert row["last_success_at"] is not None
    assert heartbeat.is_fresh("worker-a", max_age_seconds=15) is True


def test_worker_heartbeat_detects_stale_worker(tmp_path) -> None:
    database = Database(tmp_path / "app.db", tmp_path / "workspaces")
    database.initialize()
    heartbeat = WorkerHeartbeat(database)
    heartbeat.record("worker-a", state="idle")
    stale_at = (
        datetime.now(timezone.utc) - timedelta(seconds=60)
    ).isoformat(timespec="seconds")
    with database.connect() as connection:
        connection.execute(
            "UPDATE worker_heartbeats SET updated_at = ? WHERE worker_id = ?",
            (stale_at, "worker-a"),
        )

    assert heartbeat.is_fresh("worker-a", max_age_seconds=15) is False
