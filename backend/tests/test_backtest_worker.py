"""Durable backtest worker state transition tests."""
from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models.daily_price import DailyPrice
from app.models.report import BacktestTask
from app.models.stock import Stock
from app.models.user import User
from app.schemas.backtest import BacktestRequest
from app.services.backtest_worker import process_backtest_task, run_worker_once


def _session_factory():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


def _seed_task(factory, task_id: str = "task-worker-1"):
    db = factory()
    user = User(username="worker-user", password_hash="x", role="user")
    stock = Stock(symbol="600519", name="贵州茅台", market="A_SHARE", exchange="SH", status="ACTIVE")
    db.add_all([user, stock])
    db.flush()
    for offset in range(10):
        close = 100 + offset
        db.add(
            DailyPrice(
                stock_id=stock.id,
                trade_date=date(2026, 1, 1 + offset),
                open=close,
                high=close + 1,
                low=close - 1,
                close=close,
                volume=100000,
            )
        )
    request = BacktestRequest(
        strategy="qingshu_1_short",
        stock_symbol="600519",
        market="A_SHARE",
        start_date="2026-01-01",
        end_date="2026-01-10",
    )
    task = BacktestTask(
        task_id=task_id,
        request_id="worker-request",
        idempotency_key=f"worker-idempotency-{task_id}",
        user_id=user.id,
        stock_code=stock.symbol,
        market=stock.market,
        strategy=request.strategy,
        start_date=request.start_date,
        end_date=request.end_date,
        status="pending",
        current_step="queued",
        payload_json=request.model_dump_json(),
        queue_name="backtest:v1",
        method_version="backtest_v2_t1",
        max_attempts=2,
    )
    db.add(task)
    db.commit()
    db.close()


def test_worker_claims_and_completes_persisted_task(monkeypatch):
    factory = _session_factory()
    _seed_task(factory)
    monkeypatch.setattr("app.services.backtest_worker.SessionLocal", factory)

    status = process_backtest_task("task-worker-1", "worker-test")

    db = factory()
    task = db.query(BacktestTask).filter(BacktestTask.task_id == "task-worker-1").one()
    assert status == "completed"
    assert task.status == "completed"
    assert task.attempt_count == 1
    assert task.worker_id == "worker-test"
    assert task.result_json
    assert task.finished_at is not None
    db.close()


def test_worker_honors_pending_cancellation(monkeypatch):
    factory = _session_factory()
    _seed_task(factory, "task-worker-cancel")
    db = factory()
    task = db.query(BacktestTask).filter(BacktestTask.task_id == "task-worker-cancel").one()
    task.cancel_requested = True
    db.commit()
    db.close()
    monkeypatch.setattr("app.services.backtest_worker.SessionLocal", factory)

    status = process_backtest_task("task-worker-cancel", "worker-test")

    db = factory()
    task = db.query(BacktestTask).filter(BacktestTask.task_id == "task-worker-cancel").one()
    assert status == "cancelled"
    assert task.status == "cancelled"
    assert task.finished_at is not None
    db.close()


def test_worker_acknowledges_processing_item_after_completion(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr("app.services.backtest_worker.publish_backtest_worker_heartbeat", lambda _worker_id: None)
    monkeypatch.setattr("app.services.backtest_worker.dequeue_backtest_task", lambda timeout=5: "task-ack")
    monkeypatch.setattr("app.services.backtest_worker.process_backtest_task", lambda task_id, worker_id: "completed")
    monkeypatch.setattr("app.services.backtest_worker.ack_backtest_task", lambda task_id: calls.append(task_id))

    assert run_worker_once("worker-test", timeout=1) == "completed"
    assert calls == ["task-ack"]
