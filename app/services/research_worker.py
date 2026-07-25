from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.db import Database
from app.services.research_queue import ResearchQueue


class ResearchWorker:
    STREAM_NAME = "qingshu:research"
    GROUP_NAME = "qingshu-research-workers"

    def __init__(
        self,
        database: Database,
        queue: ResearchQueue,
        redis_client: Any,
        worker_id: str,
        handler: Callable[[dict[str, Any]], None],
    ) -> None:
        self.database = database
        self.queue = queue
        self.redis_client = redis_client
        self.worker_id = worker_id
        self.handler = handler

    def run_once(self) -> int:
        self.queue.publish_pending()
        try:
            self.redis_client.xgroup_create(
                self.STREAM_NAME, self.GROUP_NAME, id="0", mkstream=True
            )
        except Exception:
            pass
        records = self.redis_client.xreadgroup(
            self.GROUP_NAME,
            self.worker_id,
            {self.STREAM_NAME: ">"},
            count=1,
            block=1,
        )
        processed = 0
        for stream_name, messages in records or []:
            for message_id, fields in messages:
                task_id = str(fields.get("task_id") or "")
                task = self.database.claim_research_task(task_id, self.worker_id)
                if task is None:
                    self.redis_client.xack(stream_name, self.GROUP_NAME, message_id)
                    continue
                try:
                    self.handler(task)
                except Exception as exc:
                    self.database.finish_research_task(task_id, "failed", type(exc).__name__)
                else:
                    self.database.finish_research_task(task_id, "completed")
                self.redis_client.xack(stream_name, self.GROUP_NAME, message_id)
                processed += 1
        return processed
