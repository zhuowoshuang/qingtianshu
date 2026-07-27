from __future__ import annotations

import os

import pytest

from app.db import Database
from app.migrations.runner import MigrationRunner
from scripts.import_sqlite_to_postgres import import_database


pytestmark = pytest.mark.postgres


def postgres_url() -> str:
    value = os.getenv("TEST_POSTGRES_URL", "").strip()
    if not value:
        pytest.skip("TEST_POSTGRES_URL is required for PostgreSQL integration tests")
    return value


def test_sqlite_import_is_audited_and_idempotent(tmp_path) -> None:
    source = Database(tmp_path / "source.db", tmp_path / "workspaces")
    source.initialize()
    user = source.create_user("迁移用户")
    source.create_user_session(user["id"], ttl_days=1)
    runner = MigrationRunner(postgres_url())
    runner.reset_public_schema_for_test()
    runner.apply_all()

    first = import_database(source.path, postgres_url(), batch_size=50)
    second = import_database(source.path, postgres_url(), batch_size=50)

    assert first.mismatches == []
    assert first.source_counts["users"] == 1
    assert first.target_counts["users"] == 1
    assert first.inserted_counts["users"] == 1
    assert second.inserted_counts["users"] == 0
