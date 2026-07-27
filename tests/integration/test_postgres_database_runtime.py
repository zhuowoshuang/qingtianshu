from __future__ import annotations

import os
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.db import Database
from app.db_runtime import DatabaseRuntime
from app.migrations.runner import MigrationRunner
from app.services.worker_heartbeat import WorkerHeartbeat


pytestmark = pytest.mark.postgres


def postgres_url() -> str:
    value = os.getenv("TEST_POSTGRES_URL", "").strip()
    if not value:
        pytest.skip("TEST_POSTGRES_URL is required for PostgreSQL integration tests")
    return value


def postgres_database(tmp_path: Path) -> Database:
    url = postgres_url()
    runner = MigrationRunner(url)
    runner.reset_public_schema_for_test()
    database = Database(
        tmp_path / "unused.db",
        tmp_path / "workspaces",
        runtime=DatabaseRuntime.postgresql(url),
    )
    database.initialize()
    return database


def test_postgres_database_persists_users_and_sessions(tmp_path) -> None:
    database = postgres_database(tmp_path)

    user = database.create_user("生产验收用户")
    session = database.create_user_session(user["id"], ttl_days=1)
    restored = database.get_user_by_session(session["token"])

    assert restored is not None
    assert restored["id"] == user["id"]
    assert restored["name"] == "生产验收用户"


def test_postgres_research_task_lifecycle_is_persistent(tmp_path) -> None:
    database = postgres_database(tmp_path)
    user = database.create_user("研究任务用户")
    conversation = database.create_conversation(user["id"])

    run, reused = database.create_ai_research_submission(
        user_id=user["id"],
        conversation_id=conversation["id"],
        idempotency_key="postgres-research-1",
        request_fingerprint="fingerprint-1",
        targets=[{"symbol": "300750.SZ", "name": "宁德时代"}],
        question="分析经营质量",
        snapshot={},
        dimensions={},
        workspace_path=tmp_path / "workspaces" / user["id"],
        request_id="request-1",
        trace_id="trace-1",
    )
    task = database.claim_research_task(run["task_id"], "worker-a", 60)
    finished = database.finish_research_task(run["task_id"], "completed")

    assert reused is False
    assert task is not None
    assert task["lease_owner"] == "worker-a"
    assert finished is True
    assert database.get_research_task(run["task_id"])["status"] == "completed"


def test_postgres_duplicate_research_submission_is_idempotent(tmp_path) -> None:
    database = postgres_database(tmp_path)
    user = database.create_user("幂等任务用户")
    conversation = database.create_conversation(user["id"])

    def submit():
        return database.create_ai_research_submission(
            user_id=user["id"],
            conversation_id=conversation["id"],
            idempotency_key="same-key",
            request_fingerprint="same-fingerprint",
            targets=[{"symbol": "600519.SS", "name": "贵州茅台"}],
            question="分析经营质量",
            snapshot={},
            dimensions={},
            workspace_path=tmp_path / "workspaces" / user["id"],
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: submit(), range(2)))

    assert len({item[0]["run_id"] for item in results}) == 1
    assert sorted(item[1] for item in results) == [False, True]


def test_postgres_expires_timed_out_research_task(tmp_path) -> None:
    database = postgres_database(tmp_path)
    user = database.create_user("超时任务用户")
    conversation = database.create_conversation(user["id"])
    run, _ = database.create_ai_research_submission(
        user_id=user["id"],
        conversation_id=conversation["id"],
        idempotency_key="timeout-key",
        request_fingerprint="timeout-fingerprint",
        targets=[{"symbol": "000001.SZ", "name": "平安银行"}],
        question="分析风险",
        snapshot={},
        dimensions={},
        workspace_path=tmp_path / "workspaces" / user["id"],
        timeout_seconds=1,
    )
    with database.connect() as connection:
        connection.execute(
            "UPDATE research_tasks SET created_at = ? WHERE id = ?",
            ("2020-01-01T00:00:00+00:00", run["task_id"]),
        )

    assert database.expire_timed_out_research_tasks() == 1
    assert database.get_research_task(run["task_id"])["status"] == "expired"


def test_postgres_worker_heartbeat_is_queryable(tmp_path) -> None:
    database = postgres_database(tmp_path)
    heartbeat = WorkerHeartbeat(database)

    heartbeat.record("postgres-worker", state="idle", successful=True)

    assert heartbeat.is_fresh("postgres-worker", max_age_seconds=15) is True
