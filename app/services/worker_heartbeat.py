from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.db import Database
from app.utils import utc_now


class WorkerHeartbeat:
    VALID_STATES = {"starting", "idle", "working", "stopping", "stopped"}

    def __init__(self, database: Database):
        self.database = database

    def record(
        self,
        worker_id: str,
        *,
        state: str,
        task_id: str | None = None,
        successful: bool = False,
    ) -> None:
        if state not in self.VALID_STATES:
            raise ValueError("invalid worker heartbeat state")
        now = utc_now()
        with self.database.connect() as connection:
            connection.execute(
                """
                INSERT INTO worker_heartbeats(
                    worker_id, state, task_id, last_loop_at,
                    last_success_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(worker_id) DO UPDATE SET
                    state = excluded.state,
                    task_id = excluded.task_id,
                    last_loop_at = excluded.last_loop_at,
                    last_success_at = CASE
                        WHEN excluded.last_success_at IS NOT NULL
                        THEN excluded.last_success_at
                        ELSE worker_heartbeats.last_success_at
                    END,
                    updated_at = excluded.updated_at
                """,
                (
                    worker_id,
                    state,
                    task_id,
                    now,
                    now if successful else None,
                    now,
                ),
            )

    def latest(self, worker_id: str) -> dict[str, Any] | None:
        with self.database.connect() as connection:
            row = connection.execute(
                """
                SELECT * FROM worker_heartbeats
                WHERE worker_id = ?
                """,
                (worker_id,),
            ).fetchone()
        return dict(row) if row is not None else None

    def is_fresh(self, worker_id: str, max_age_seconds: int) -> bool:
        if max_age_seconds < 1:
            raise ValueError("max_age_seconds must be at least 1")
        row = self.latest(worker_id)
        if row is None or row["state"] in {"stopping", "stopped"}:
            return False
        updated_at = datetime.fromisoformat(str(row["updated_at"]))
        if updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=timezone.utc)
        age = datetime.now(timezone.utc) - updated_at.astimezone(timezone.utc)
        return age.total_seconds() <= max_age_seconds
