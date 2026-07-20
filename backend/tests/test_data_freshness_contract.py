from datetime import date, datetime
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401 - register the complete metadata graph
from app.db.base import Base
from app.models.daily_price import DailyPrice
from app.models.stock import Stock
from app.models.data_contract import TradingCalendarSession
from app.models.data_pipeline_run import DataPipelineRun
from app.models.data_resource_version import DataResourceVersion
from app.services.data_freshness import advance_resource_version, build_data_status


def _db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_public_resource_version_increments_atomically_in_one_scope():
    db = _db()

    first = advance_resource_version(
        db,
        resource_name="market-data",
        data_as_of=date(2026, 7, 17),
        pipeline_run_id=None,
        payload_digest="batch-a",
    )
    assert first.version == 1
    second = advance_resource_version(
        db,
        resource_name="market-data",
        data_as_of=date(2026, 7, 17),
        pipeline_run_id=None,
        payload_digest="batch-b",
    )

    assert second.version == 2
    assert db.query(DataResourceVersion).count() == 1
    assert second.owner_key == "public"


def test_private_resource_versions_are_isolated_by_owner():
    db = _db()

    first = advance_resource_version(
        db,
        resource_name="reports",
        data_as_of=date(2026, 7, 17),
        pipeline_run_id=None,
        payload_digest="u1",
        user_id=11,
    )
    second = advance_resource_version(
        db,
        resource_name="reports",
        data_as_of=date(2026, 7, 17),
        pipeline_run_id=None,
        payload_digest="u2",
        user_id=12,
    )

    assert first.owner_key == "user:11"
    assert second.owner_key == "user:12"
    assert first.version == second.version == 1
    assert db.query(DataResourceVersion).count() == 2


def test_status_reports_latest_completed_trading_session_as_stale():
    db = _db()
    for session_date in (date(2026, 7, 16), date(2026, 7, 17)):
        db.add(
            TradingCalendarSession(
                market="A_SHARE",
                session_date=session_date,
                is_open=True,
                session_status="confirmed_open",
                source_name="test-calendar",
            )
        )
    stock = Stock(
        symbol="600000",
        name="浦发银行",
        market="A_SHARE",
        exchange="SH",
        status="ACTIVE",
    )
    db.add(stock)
    db.flush()
    db.add(
        DailyPrice(
            stock_id=stock.id,
            trade_date=date(2026, 7, 15),
            open=10,
            high=10.3,
            low=9.9,
            close=10.2,
            volume=100,
            turnover=1000,
        )
    )
    db.commit()

    status = build_data_status(db, now=datetime(2026, 7, 18, 9, 0))

    assert status["state"] == "stale"
    assert status["target_session"] == "2026-07-17"
    assert status["latest_successful_session"] == "2026-07-15"
    assert status["lag_sessions"] == 2
    assert status["serving_stale_snapshot"] is True


def test_intraday_status_targets_previous_complete_session():
    db = _db()
    for session_date in (date(2026, 7, 16), date(2026, 7, 17)):
        db.add(
            TradingCalendarSession(
                market="A_SHARE",
                session_date=session_date,
                is_open=True,
                session_status="confirmed_open",
                source_name="test-calendar",
            )
        )
    db.commit()

    status = build_data_status(db, now=datetime(2026, 7, 17, 10, 0))

    assert status["target_session"] == "2026-07-16"


def test_partial_target_session_is_quality_blocked_not_ready():
    db = _db()
    target = date(2026, 7, 17)
    db.add(
        TradingCalendarSession(
            market="A_SHARE",
            session_date=target,
            is_open=True,
            session_status="confirmed_open",
            source_name="test-calendar",
        )
    )
    stock = Stock(symbol="600000", name="浦发银行", market="A_SHARE", exchange="SH", status="ACTIVE")
    db.add(stock)
    db.flush()
    db.add(
        DailyPrice(
            stock_id=stock.id,
            trade_date=target,
            open=10,
            high=10.3,
            low=9.9,
            close=10.2,
            volume=100,
            turnover=1000,
        )
    )
    db.add(
        DataPipelineRun(
            run_key="a-share-close:2026-07-17",
            expected_session=target,
            status="partial",
            current_stage="quality_gate",
            coverage_json={"covered": 97, "eligible": 100, "ratio": 0.97, "minimum_ratio": 0.98, "ready": False},
        )
    )
    db.commit()

    status = build_data_status(db, now=datetime(2026, 7, 18, 9, 0))

    assert status["state"] == "quality_blocked"
    assert status["progress"] == 97.0
    assert status["serving_stale_snapshot"] is True


def test_status_includes_only_current_users_private_resource_versions():
    db = _db()
    advance_resource_version(
        db,
        resource_name="reports",
        data_as_of=date(2026, 7, 17),
        pipeline_run_id=None,
        payload_digest="u11",
        user_id=11,
    )
    advance_resource_version(
        db,
        resource_name="tracking",
        data_as_of=date(2026, 7, 17),
        pipeline_run_id=None,
        payload_digest="u12",
        user_id=12,
    )
    db.commit()

    status = build_data_status(db, now=datetime(2026, 7, 18, 9, 0), user_id=11)

    assert status["resource_versions"]["reports"]["version"] == 1
    assert "tracking" not in status["resource_versions"]


def test_concurrent_private_resource_updates_do_not_lose_versions(tmp_path):
    database = tmp_path / "resource-versions.db"
    engine = create_engine(
        f"sqlite:///{database}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)

    def advance(index: int) -> int:
        session = factory()
        try:
            row = advance_resource_version(
                session,
                resource_name="reports",
                data_as_of=date(2026, 7, 17),
                pipeline_run_id=None,
                payload_digest=f"concurrent-{index}",
                user_id=11,
            )
            session.commit()
            return row.version
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=4) as pool:
        versions = list(pool.map(advance, range(12)))

    with factory() as session:
        persisted = session.query(DataResourceVersion).filter_by(
            resource_name="reports", owner_key="user:11"
        ).one()
        assert persisted.version == 12
        assert session.query(DataResourceVersion).count() == 1
    assert sorted(versions) == list(range(1, 13))
