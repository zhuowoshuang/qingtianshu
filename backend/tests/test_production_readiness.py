"""Production readiness and score lineage contracts."""
from datetime import date

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.migration_guard import EXPECTED_SCHEMA_REVISION
from app.models.daily_price import DailyPrice
from app.models.stock import Stock
from app.models.stock_score import StockScore
from app.models.setting import Setting
from app.models.user import User
from app.api.auth import hash_password
from app.services.data_credibility import REAL_SCORE_SOURCE, REAL_SIGNAL_SOURCE
from app.services.production_readiness import build_production_readiness
from app.services.scoring import SCORE_METHOD_VERSION
from app.services.signal import generate_all_signals


def _db():
    import app.models.user  # noqa: F401
    import app.models.report  # noqa: F401

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"))
        connection.execute(
            text("INSERT INTO alembic_version(version_num) VALUES (:revision)"),
            {"revision": EXPECTED_SCHEMA_REVISION},
        )
    return sessionmaker(bind=engine)()


def _formal_score(db):
    stock = Stock(symbol="600519", name="贵州茅台", market="A_SHARE", exchange="SH", status="ACTIVE")
    db.add(stock)
    db.flush()
    db.add(DailyPrice(stock_id=stock.id, trade_date=date(2026, 7, 10), open=100, high=102, low=99, close=101))
    db.add(
        StockScore(
            stock_id=stock.id,
            score_date=date(2026, 7, 10),
            total_score=50,
            quality_score=10,
            valuation_score=10,
            growth_score=10,
            trend_score=10,
            risk_score=10,
            rating="WATCH",
            score_source=REAL_SCORE_SOURCE,
            method_version=SCORE_METHOD_VERSION,
            input_data_version="price:2026-07-10|financial:none|technical:none",
        )
    )
    db.commit()
    return stock


def _active_admin(db):
    db.add(
        User(
            username="production-admin",
            user_id="production-admin",
            phone="13800138000",
            password_hash=hash_password("AdminPass123"),
            role="admin",
            status="active",
            is_active=True,
        )
    )
    db.commit()


def test_formal_score_generates_formal_signal_with_lineage():
    db = _db()
    stock = _formal_score(db)
    signals = generate_all_signals(db, date(2026, 7, 10), stock_ids=[stock.id])
    assert len(signals) == 1
    assert signals[0].signal_source == REAL_SIGNAL_SOURCE
    assert signals[0].logic_json["score_method_version"] == SCORE_METHOD_VERSION
    assert signals[0].logic_json["score_input_data_version"].startswith("price:2026-07-10")


def test_readiness_fails_closed_without_redis_and_worker(monkeypatch):
    db = _db()
    _formal_score(db)
    generate_all_signals(db, date(2026, 7, 10))
    monkeypatch.setattr("app.services.production_readiness.redis_backend.is_redis_available", lambda: False)
    monkeypatch.setattr("app.services.production_readiness.redis_backend.cache_backend_mode", lambda: "memory")

    result = build_production_readiness(db)

    assert result["ready"] is False
    codes = {item["code"] for item in result["blockers"]}
    assert "redis_unavailable" in codes
    assert "durable_worker_missing" in codes
    assert "data_pipeline_scheduler_missing" in codes
    assert result["data"]["current_method_scores"] == 1


def test_readiness_fails_closed_when_redis_disconnects_during_heartbeat_lookup(monkeypatch):
    db = _db()
    _formal_score(db)
    _active_admin(db)
    generate_all_signals(db, date(2026, 7, 10))
    db.add(Setting(key="runtime.async_backtest_enabled", value="true"))
    db.commit()
    monkeypatch.setattr("app.services.production_readiness.redis_backend.is_redis_available", lambda: True)
    monkeypatch.setattr("app.services.production_readiness.redis_backend.cache_backend_mode", lambda: "memory")
    monkeypatch.setattr(
        "app.services.production_readiness.redis_backend.get_backtest_worker_heartbeat",
        lambda: (_ for _ in ()).throw(ConnectionError("Redis connection lost")),
    )
    monkeypatch.setattr(
        "app.services.production_readiness.build_data_status",
        lambda _db: {"state": "ready", "target_session": "2026-07-17", "latest_successful_session": "2026-07-17", "coverage": {"ratio": 0.99}},
    )

    result = build_production_readiness(db)

    assert result["ready"] is False
    assert {item["code"] for item in result["blockers"]} >= {
        "redis_unavailable",
        "durable_worker_missing",
        "data_pipeline_scheduler_missing",
    }


def test_readiness_opens_with_redis_worker_and_async_setting(monkeypatch):
    db = _db()
    _formal_score(db)
    _active_admin(db)
    generate_all_signals(db, date(2026, 7, 10))
    db.add(Setting(key="runtime.async_backtest_enabled", value="true"))
    db.commit()
    monkeypatch.setattr("app.services.production_readiness.redis_backend.is_redis_available", lambda: True)
    monkeypatch.setattr("app.services.production_readiness.redis_backend.cache_backend_mode", lambda: "redis")
    monkeypatch.setattr("app.services.production_readiness.redis_backend.get_backtest_worker_heartbeat", lambda: "worker-test")
    monkeypatch.setattr("app.services.production_readiness.redis_backend.get_data_pipeline_scheduler_heartbeat", lambda: "pipeline-test")
    monkeypatch.setattr(
        "app.services.production_readiness.build_data_status",
        lambda _db: {"state": "ready", "target_session": "2026-07-17", "latest_successful_session": "2026-07-17", "coverage": {"ratio": 0.99}},
    )

    result = build_production_readiness(db)

    assert result["ready"] is True
    assert result["worker"] == {
        "ok": True,
        "worker_id": "worker-test",
        "async_backtest_enabled": True,
    }
    assert result["data_pipeline_scheduler"] == {"ok": True, "process_id": "pipeline-test"}
    assert result["blockers"] == []


@pytest.mark.parametrize(
    ("worker_id", "scheduler_id", "expected_blocker"),
    [
        (None, "pipeline-test", "durable_worker_missing"),
        ("worker-test", None, "data_pipeline_scheduler_missing"),
    ],
    ids=["expired-worker-heartbeat", "expired-scheduler-heartbeat"],
)
def test_readiness_blocks_when_a_heartbeat_is_missing_or_expired(
    monkeypatch,
    worker_id,
    scheduler_id,
    expected_blocker,
):
    db = _db()
    _formal_score(db)
    _active_admin(db)
    generate_all_signals(db, date(2026, 7, 10))
    db.add(Setting(key="runtime.async_backtest_enabled", value="true"))
    db.commit()
    monkeypatch.setattr("app.services.production_readiness.redis_backend.is_redis_available", lambda: True)
    monkeypatch.setattr("app.services.production_readiness.redis_backend.cache_backend_mode", lambda: "redis")
    monkeypatch.setattr("app.services.production_readiness.redis_backend.get_backtest_worker_heartbeat", lambda: worker_id)
    monkeypatch.setattr("app.services.production_readiness.redis_backend.get_data_pipeline_scheduler_heartbeat", lambda: scheduler_id)
    monkeypatch.setattr(
        "app.services.production_readiness.build_data_status",
        lambda _db: {"state": "ready", "target_session": "2026-07-17", "latest_successful_session": "2026-07-17", "coverage": {"ratio": 0.99}},
    )

    result = build_production_readiness(db)

    assert result["ready"] is False
    assert expected_blocker in {item["code"] for item in result["blockers"]}


def test_readiness_blocks_stale_or_quality_rejected_market_data(monkeypatch):
    db = _db()
    _formal_score(db)
    _active_admin(db)
    generate_all_signals(db, date(2026, 7, 10))
    db.add(Setting(key="runtime.async_backtest_enabled", value="true"))
    db.commit()
    monkeypatch.setattr("app.services.production_readiness.redis_backend.is_redis_available", lambda: True)
    monkeypatch.setattr("app.services.production_readiness.redis_backend.cache_backend_mode", lambda: "redis")
    monkeypatch.setattr("app.services.production_readiness.redis_backend.get_backtest_worker_heartbeat", lambda: "worker-test")
    monkeypatch.setattr("app.services.production_readiness.redis_backend.get_data_pipeline_scheduler_heartbeat", lambda: "pipeline-test")
    monkeypatch.setattr(
        "app.services.production_readiness.build_data_status",
        lambda _db: {"state": "quality_blocked", "target_session": "2026-07-17", "latest_successful_session": "2026-07-16", "coverage": {"ratio": 0.97}},
    )

    result = build_production_readiness(db)

    assert result["ready"] is False
    assert result["data_freshness"]["state"] == "quality_blocked"
    assert "market_data_not_ready" in {item["code"] for item in result["blockers"]}


def test_readiness_blocks_when_no_active_admin(monkeypatch):
    db = _db()
    _formal_score(db)
    generate_all_signals(db, date(2026, 7, 10))
    db.add(Setting(key="runtime.async_backtest_enabled", value="true"))
    db.commit()
    monkeypatch.setattr("app.services.production_readiness.redis_backend.is_redis_available", lambda: True)
    monkeypatch.setattr("app.services.production_readiness.redis_backend.cache_backend_mode", lambda: "redis")
    monkeypatch.setattr("app.services.production_readiness.redis_backend.get_backtest_worker_heartbeat", lambda: "worker-test")
    monkeypatch.setattr("app.services.production_readiness.redis_backend.get_data_pipeline_scheduler_heartbeat", lambda: "pipeline-test")

    result = build_production_readiness(db)

    assert result["ready"] is False
    assert result["data"]["active_admins"] == 0
    assert "active_admin_missing" in {item["code"] for item in result["blockers"]}
