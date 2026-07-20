"""Durable Redis-backed worker for persisted backtest tasks."""
from __future__ import annotations

from datetime import datetime, timedelta
import json
import logging
import socket
import time
import uuid

from app.core.redis import (
    ack_backtest_task,
    dequeue_backtest_task,
    enqueue_backtest_task,
    list_processing_backtest_tasks,
    publish_backtest_worker_heartbeat,
)
from app.db.session import SessionLocal
from app.models.report import BacktestTask
from app.schemas.backtest import BacktestRequest
from app.services.backtest import BacktestCancelledError, run_backtest
from app.core.config import settings

logger = logging.getLogger(__name__)
TERMINAL_STATES = {"completed", "failed", "cancelled", "expired"}


def new_worker_id() -> str:
    return f"{socket.gethostname()}:{uuid.uuid4().hex[:12]}"


def _mark_cancelled(task_id: str, message: str = "回测任务已取消") -> None:
    db = SessionLocal()
    try:
        task = db.query(BacktestTask).filter(BacktestTask.task_id == task_id).first()
        if task and task.status not in TERMINAL_STATES:
            task.status = "cancelled"
            task.current_step = "cancelled"
            task.error_message = message
            task.finished_at = datetime.now()
            task.heartbeat_at = datetime.now()
            db.commit()
    finally:
        db.close()


def _cancel_probe(task_id: str, worker_id: str):
    started = time.monotonic()

    def probe() -> bool:
        if time.monotonic() - started > settings.BACKTEST_MAX_RUNTIME_SECONDS:
            raise TimeoutError("backtest runtime limit exceeded")
        db = SessionLocal()
        try:
            task = db.query(BacktestTask).filter(BacktestTask.task_id == task_id).first()
            if not task:
                return True
            task.heartbeat_at = datetime.now()
            task.worker_id = worker_id
            cancelled = bool(task.cancel_requested or task.status == "cancelled")
            db.commit()
            return cancelled
        finally:
            db.close()

    return probe


def process_backtest_task(task_id: str, worker_id: str) -> str:
    db = SessionLocal()
    try:
        task = db.query(BacktestTask).filter(BacktestTask.task_id == task_id).first()
        if not task or task.status in TERMINAL_STATES:
            return "skipped"
        if task.cancel_requested:
            _mark_cancelled(task_id)
            return "cancelled"

        claimed = (
            db.query(BacktestTask)
            .filter(
                BacktestTask.task_id == task_id,
                BacktestTask.status == "pending",
                BacktestTask.cancel_requested.is_(False),
            )
            .update(
                {
                    BacktestTask.status: "running",
                    BacktestTask.current_step: "calculating",
                    BacktestTask.worker_id: worker_id,
                    BacktestTask.started_at: datetime.now(),
                    BacktestTask.heartbeat_at: datetime.now(),
                    BacktestTask.attempt_count: BacktestTask.attempt_count + 1,
                },
                synchronize_session=False,
            )
        )
        db.commit()
        if claimed != 1:
            return "skipped"

        task = db.query(BacktestTask).filter(BacktestTask.task_id == task_id).first()
        request = BacktestRequest.model_validate(json.loads(task.payload_json or "{}"))
        result = run_backtest(
            db=db,
            strategy=request.resolved_strategy_id,
            market=request.market,
            start_date=request.start_date,
            end_date=request.end_date,
            rebalance=request.resolved_rebalance_frequency,
            initial_capital=request.initial_capital,
            stock_code=request.resolved_stock_code,
            should_cancel=_cancel_probe(task_id, worker_id),
        )
        db.expire_all()
        task = db.query(BacktestTask).filter(BacktestTask.task_id == task_id).first()
        if task.cancel_requested or task.status == "cancelled":
            _mark_cancelled(task_id)
            return "cancelled"

        result.update(
            {
                "task_id": task.task_id,
                "request_id": task.request_id,
                "idempotent_reuse": False,
                "data_version": task.data_version,
            }
        )
        task.strategy_name = result.get("strategy_name")
        task.result_json = json.dumps(result, ensure_ascii=False)
        task.status = "failed" if result.get("error") else "completed"
        task.current_step = task.status
        task.error_message = result.get("error")
        task.finished_at = datetime.now()
        task.heartbeat_at = datetime.now()
        db.commit()
        return task.status
    except BacktestCancelledError:
        db.rollback()
        _mark_cancelled(task_id)
        return "cancelled"
    except Exception as exc:
        db.rollback()
        retry_db = SessionLocal()
        try:
            task = retry_db.query(BacktestTask).filter(BacktestTask.task_id == task_id).first()
            if not task:
                return "failed"
            task.error_message = str(exc)[:500]
            task.heartbeat_at = datetime.now()
            if task.cancel_requested:
                task.status = "cancelled"
                task.current_step = "cancelled"
                task.finished_at = datetime.now()
                retry_db.commit()
                return "cancelled"
            if task.attempt_count < task.max_attempts:
                task.status = "pending"
                task.current_step = "retry_queued"
                task.worker_id = None
                task.queued_at = datetime.now()
                retry_db.commit()
                try:
                    enqueue_backtest_task(task_id, max_pending=settings.BACKTEST_QUEUE_MAX_PENDING)
                    return "retry_queued"
                except Exception as queue_exc:
                    task.status = "failed"
                    task.current_step = "failed"
                    task.error_message = f"{exc}; requeue failed: {queue_exc}"[:500]
            else:
                task.status = "failed"
                task.current_step = "failed"
            task.finished_at = datetime.now()
            retry_db.commit()
            logger.exception("backtest task failed: %s", task_id)
            return "failed"
        finally:
            retry_db.close()
    finally:
        db.close()


def recover_stale_tasks(worker_id: str, *, stale_seconds: int = 120) -> dict[str, int]:
    cutoff = datetime.now() - timedelta(seconds=stale_seconds)
    db = SessionLocal()
    summary = {"requeued": 0, "cancelled": 0, "failed": 0, "acked": 0}
    try:
        processing_ids = list_processing_backtest_tasks()
        if processing_ids:
            processing_tasks = {
                task.task_id: task
                for task in db.query(BacktestTask).filter(BacktestTask.task_id.in_(processing_ids)).all()
            }
            for task_id in processing_ids:
                task = processing_tasks.get(task_id)
                if task is None or task.status in TERMINAL_STATES:
                    ack_backtest_task(task_id)
                    summary["acked"] += 1
                elif task.status == "pending":
                    ack_backtest_task(task_id)
                    enqueue_backtest_task(task_id, max_pending=settings.BACKTEST_QUEUE_MAX_PENDING)
                    summary["requeued"] += 1
        stale = db.query(BacktestTask).filter(
            BacktestTask.status == "running",
            BacktestTask.task_id.isnot(None),
            (BacktestTask.heartbeat_at.is_(None)) | (BacktestTask.heartbeat_at < cutoff),
        ).all()
        for task in stale:
            if task.cancel_requested:
                task.status = "cancelled"
                task.current_step = "cancelled"
                task.finished_at = datetime.now()
                summary["cancelled"] += 1
            elif task.attempt_count < task.max_attempts:
                task.status = "pending"
                task.current_step = "recovered_queued"
                task.worker_id = None
                task.queued_at = datetime.now()
                summary["requeued"] += 1
            else:
                task.status = "failed"
                task.current_step = "failed"
                task.error_message = "worker heartbeat expired and retry budget exhausted"
                task.finished_at = datetime.now()
                summary["failed"] += 1
        db.commit()
        for task in stale:
            if task.status == "pending":
                ack_backtest_task(task.task_id)
                enqueue_backtest_task(task.task_id, max_pending=settings.BACKTEST_QUEUE_MAX_PENDING)
        publish_backtest_worker_heartbeat(worker_id)
        return summary
    finally:
        db.close()


def run_worker_once(worker_id: str, *, timeout: int = 5) -> str:
    publish_backtest_worker_heartbeat(worker_id)
    task_id = dequeue_backtest_task(timeout=timeout)
    if not task_id:
        return "idle"
    try:
        return process_backtest_task(task_id, worker_id)
    finally:
        ack_backtest_task(task_id)
