from __future__ import annotations

import pytest

from app.config import Settings


def test_production_settings_require_secure_session_cookie(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRODUCTION_MODE", "true")
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "false")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:secret@postgres/qingshu")

    with pytest.raises(ValueError, match="SESSION_COOKIE_SECURE"):
        Settings.from_env()


def test_production_settings_require_redis(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRODUCTION_MODE", "true")
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "true")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:secret@postgres/qingshu")
    monkeypatch.delenv("REDIS_URL", raising=False)

    with pytest.raises(ValueError, match="REDIS_URL"):
        Settings.from_env()


def test_production_settings_require_database_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PRODUCTION_MODE", "true")
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "true")
    monkeypatch.setenv("REDIS_URL", "redis://redis:6379/0")
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(ValueError, match="DATABASE_URL is required"):
        Settings.from_env()


def test_production_settings_reject_sqlite_database_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PRODUCTION_MODE", "true")
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "true")
    monkeypatch.setenv("REDIS_URL", "redis://redis:6379/0")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///data/qingshu.db")

    with pytest.raises(ValueError, match="PostgreSQL"):
        Settings.from_env()


def test_database_pool_settings_are_configurable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_POOL_MIN_SIZE", "2")
    monkeypatch.setenv("DATABASE_POOL_MAX_SIZE", "8")
    monkeypatch.setenv("DATABASE_CONNECT_TIMEOUT_SECONDS", "4")

    settings = Settings.from_env()

    assert settings.database_pool_min_size == 2
    assert settings.database_pool_max_size == 8
    assert settings.database_connect_timeout_seconds == 4


def test_readiness_checks_database_schema_and_local_redis_policy(client) -> None:
    response = client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "checks": {"database": True, "schema": True, "redis": True},
    }


def test_readiness_rejects_stale_migration_head(client) -> None:
    database = client.app.state.database
    with database.connect() as connection:
        connection.execute(
            """
            DELETE FROM schema_migrations
            WHERE migration_id = ?
            """,
            (database.expected_schema_head(),),
        )

    response = client.get("/ready")

    assert response.status_code == 503
    assert response.json()["checks"]["schema"] is False
