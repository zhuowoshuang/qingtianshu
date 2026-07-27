from __future__ import annotations

import os

import pytest

from app.migrations.runner import MigrationRunner


pytestmark = pytest.mark.postgres


def postgres_url() -> str:
    value = os.getenv("TEST_POSTGRES_URL", "").strip()
    if not value:
        pytest.skip("TEST_POSTGRES_URL is required for PostgreSQL integration tests")
    return value


def test_empty_postgres_reaches_unique_head() -> None:
    runner = MigrationRunner(postgres_url())
    runner.reset_public_schema_for_test()

    applied = runner.apply_all()

    assert applied == [path.stem for path in runner.paths]
    assert runner.current_head() == runner.expected_head
    assert runner.apply_all() == []


def test_postgres_baseline_contains_core_persistent_tables() -> None:
    runner = MigrationRunner(postgres_url())
    runner.reset_public_schema_for_test()
    runner.apply_all()

    tables = runner.list_public_tables()

    assert {
        "users",
        "user_sessions",
        "ai_research_runs",
        "research_task_outbox",
        "data_refresh_tasks",
        "positions",
        "trades",
    } <= tables


def test_market_volume_uses_64_bit_integer() -> None:
    runner = MigrationRunner(postgres_url())
    runner.reset_public_schema_for_test()
    runner.apply_all()

    with runner._connect() as connection:
        row = connection.execute(
            """
            SELECT data_type
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'market_bars'
              AND column_name = 'volume'
            """
        ).fetchone()

    assert row["data_type"] == "bigint"
