from __future__ import annotations

from app.db import Database


class FakeRedis:
    def __init__(self) -> None:
        self.fail_next_add = False
        self.messages: list[dict[str, str]] = []

    def xadd(self, stream_name: str, fields: dict[str, str]) -> str:
        assert stream_name == "qingshu:research"
        if self.fail_next_add:
            self.fail_next_add = False
            raise ConnectionError("redis unavailable")
        self.messages.append(fields)
        return "1-0"

    def xgroup_create(self, *args, **kwargs) -> None:
        return None

    def xreadgroup(self, *args, **kwargs):
        if not self.messages:
            return []
        message = self.messages.pop(0)
        return [("qingshu:research", [("1-0", message)])]

    def xack(self, stream_name: str, group_name: str, message_id: str) -> int:
        assert (stream_name, group_name, message_id) == (
            "qingshu:research",
            "qingshu-research-workers",
            "1-0",
        )
        return 1


def test_research_submission_replays_same_idempotency_key(tmp_path):
    database = Database(tmp_path / "app.db", tmp_path / "workspaces")
    database.initialize()
    user = database.create_user("research queue user")
    conversation = database.create_conversation(user["id"], "research")
    payload = {
        "user_id": user["id"],
        "conversation_id": conversation["id"],
        "idempotency_key": "key-000000000001",
        "request_fingerprint": "same-request",
        "targets": [],
        "question": "research question",
        "snapshot": {},
        "dimensions": {},
        "workspace_path": user["workspace_path"],
    }

    first, first_replay = database.create_ai_research_submission(**payload)
    second, second_replay = database.create_ai_research_submission(**payload)

    assert first["run_id"] == second["run_id"]
    assert first_replay is False
    assert second_replay is True


def test_research_run_transition_requires_expected_version(tmp_path):
    database = Database(tmp_path / "app.db", tmp_path / "workspaces")
    database.initialize()
    user = database.create_user("research cas user")
    conversation = database.create_conversation(user["id"], "research")
    run, _ = database.create_ai_research_submission(
        user_id=user["id"],
        conversation_id=conversation["id"],
        idempotency_key="key-000000000002",
        request_fingerprint="cas-request",
        targets=[],
        question="research question",
        snapshot={},
        dimensions={},
        workspace_path=user["workspace_path"],
    )

    updated = database.transition_ai_research_run(
        user_id=user["id"],
        run_id=run["run_id"],
        expected_version=run["version"],
        allowed_execution_statuses=("pending",),
        execution_status="running",
    )
    stale = database.transition_ai_research_run(
        user_id=user["id"],
        run_id=run["run_id"],
        expected_version=run["version"],
        allowed_execution_statuses=("pending",),
        execution_status="cancelled",
    )

    assert updated is not None
    assert updated["execution_status"] == "running"
    assert stale is None


def test_outbox_is_republished_after_redis_failure(tmp_path):
    from app.services.research_queue import ResearchQueue

    database = Database(tmp_path / "app.db", tmp_path / "workspaces")
    database.initialize()
    user = database.create_user("outbox user")
    conversation = database.create_conversation(user["id"], "research")
    run, _ = database.create_ai_research_submission(
        user_id=user["id"],
        conversation_id=conversation["id"],
        idempotency_key="key-000000000003",
        request_fingerprint="outbox-request",
        targets=[],
        question="research question",
        snapshot={},
        dimensions={},
        workspace_path=user["workspace_path"],
    )
    fake_redis = FakeRedis()
    queue = ResearchQueue(database, fake_redis)
    fake_redis.fail_next_add = True

    assert queue.publish_pending() == 0
    assert database.pending_research_outbox_count() == 1
    assert queue.publish_pending() == 1
    assert fake_redis.messages == [{"task_id": run["task_id"]}]


def test_worker_claims_task_executes_handler_and_acks_stream(tmp_path):
    from app.services.research_queue import ResearchQueue
    from app.services.research_worker import ResearchWorker

    database = Database(tmp_path / "app.db", tmp_path / "workspaces")
    database.initialize()
    user = database.create_user("worker user")
    conversation = database.create_conversation(user["id"], "research")
    run, _ = database.create_ai_research_submission(
        user_id=user["id"],
        conversation_id=conversation["id"],
        idempotency_key="key-000000000004",
        request_fingerprint="worker-request",
        targets=[],
        question="research question",
        snapshot={},
        dimensions={},
        workspace_path=user["workspace_path"],
    )
    fake_redis = FakeRedis()
    queue = ResearchQueue(database, fake_redis)
    executed: list[str] = []
    worker = ResearchWorker(
        database, queue, fake_redis, "worker-1", lambda task: executed.append(task["id"])
    )

    assert worker.run_once() == 1
    assert executed == [run["task_id"]]
    assert database.get_research_task(run["task_id"])["status"] == "completed"
