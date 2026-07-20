"""Backtest APIs."""

from __future__ import annotations

from datetime import date
from datetime import datetime
import hashlib
import json
from pathlib import Path
import time
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.api.auth import get_member_user
from app.db.session import get_db
from app.models.report import BacktestTask
from app.models.stock import Stock
from app.schemas.backtest import BacktestRequest, SimulateRequest
from app.services.audit import log_operation
from app.services.backtest import BACKTEST_METHOD_VERSION, assess_backtest_readiness, get_backtest_metadata, run_backtest, simulate_portfolio
from app.services.quota import check_quota
from app.services.runtime_settings import get_runtime_bool
from app.core.redis import enqueue_backtest_task
from app.core.config import settings

router = APIRouter(prefix="/api/backtest", tags=["回测"])


@router.get("/strategies")
def list_strategies(user=Depends(get_member_user)):
    base = Path(__file__).resolve().parents[1] / "strategies"
    items = []
    for name in ["qingshu_1_short.json", "qingshu_2_mid.json", "qingshu_3_mid_long.json", "qingshu_4_long.json"]:
        with open(base / name, "r", encoding="utf-8") as f:
            item = json.load(f)
        item["key"] = name.replace(".json", "")
        items.append(item)
    return {"items": items}


@router.get("/meta")
def get_backtest_meta(market: str = "A_SHARE", db: Session = Depends(get_db), user=Depends(get_member_user)):
    return get_backtest_metadata(db, market)


@router.get("/readiness")
def get_backtest_readiness(
    stock_code: str = Query(..., description="样本股票代码"),
    market: str = Query("A_SHARE", description="市场: A_SHARE / HK"),
    strategy: str = Query("qingshu_1_short", description="研究策略 ID"),
    start_date: str = Query(..., description="回测开始日期 YYYY-MM-DD"),
    end_date: str = Query(..., description="回测结束日期 YYYY-MM-DD"),
    db: Session = Depends(get_db),
    user=Depends(get_member_user),
):
    """回测准备状态契约接口：返回 READY / PARTIAL / NOT_READY 与原因。

    严格复用 services.backtest.assess_backtest_readiness 的判断语义，
    不引入新的可用性口径，不绕过数据可用性校验，不伪造可回测状态。
    """
    return assess_backtest_readiness(db, stock_code, market, strategy, start_date, end_date)


@router.get("/tasks/{task_id}")
def get_backtest_task(task_id: str, db: Session = Depends(get_db), user=Depends(get_member_user)):
    task = db.query(BacktestTask).filter(BacktestTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="回测任务不存在")
    if user.role != "admin" and task.user_id != user.id:
        raise HTTPException(status_code=403, detail="无权访问该回测任务")
    payload = {
        "task_id": task.task_id,
        "request_id": task.request_id,
        "status": task.status,
        "current_step": task.current_step,
        "attempt_count": task.attempt_count,
        "method_version": task.method_version,
        "data_version": task.data_version,
        "queue_name": task.queue_name,
        "worker_id": task.worker_id,
        "cancel_requested": bool(task.cancel_requested),
        "error": task.error_message,
        "queued_at": str(task.queued_at) if task.queued_at else None,
        "heartbeat_at": str(task.heartbeat_at) if task.heartbeat_at else None,
        "created_at": str(task.created_at) if task.created_at else None,
        "started_at": str(task.started_at) if task.started_at else None,
        "finished_at": str(task.finished_at) if task.finished_at else None,
    }
    if task.status == "completed" and task.result_json:
        payload["result"] = json.loads(task.result_json)
    return payload


@router.post("/tasks/{task_id}/cancel")
def cancel_backtest_task(task_id: str, db: Session = Depends(get_db), user=Depends(get_member_user)):
    task = db.query(BacktestTask).filter(BacktestTask.task_id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="回测任务不存在")
    if user.role != "admin" and task.user_id != user.id:
        raise HTTPException(status_code=403, detail="无权取消该回测任务")
    if task.status in {"completed", "failed", "cancelled", "expired"}:
        return {"task_id": task.task_id, "status": task.status, "cancel_requested": bool(task.cancel_requested)}
    task.cancel_requested = True
    if task.status == "pending":
        task.status = "cancelled"
        task.current_step = "cancelled"
        task.finished_at = datetime.now()
    else:
        task.current_step = "cancellation_requested"
    db.commit()
    return {"task_id": task.task_id, "status": task.status, "cancel_requested": True}


@router.post("/run")
def run_backtest_api(req: BacktestRequest, request: Request, db: Session = Depends(get_db), user=Depends(get_member_user)):
    from app.api.admin import log_api_call

    meta = get_backtest_metadata(db, req.market, req.resolved_stock_code)
    data_version = f"price:{meta.get('latest_date') or 'none'}:{meta.get('price_count', 0)}"
    raw_key = req.idempotency_key or "|".join(
        str(value) for value in (
            req.resolved_stock_code,
            req.market,
            req.resolved_strategy_id,
            req.start_date,
            req.end_date,
            req.resolved_rebalance_frequency,
            req.initial_capital,
            BACKTEST_METHOD_VERSION,
            data_version,
        )
    )
    idempotency_key = hashlib.sha256(f"{user.id}|{raw_key}".encode("utf-8")).hexdigest()
    async_enabled = get_runtime_bool(db, "runtime.async_backtest_enabled")
    existing_task = db.query(BacktestTask).filter(
        BacktestTask.idempotency_key == idempotency_key,
        BacktestTask.user_id == user.id,
    ).first()
    if existing_task and existing_task.status == "completed" and existing_task.result_json:
        cached_result = json.loads(existing_task.result_json)
        cached_result["task_id"] = existing_task.task_id
        cached_result["idempotent_reuse"] = True
        return cached_result
    if existing_task and existing_task.status in {"pending", "running"}:
        if async_enabled:
            return JSONResponse(
                status_code=202,
                content={
                    "task_id": existing_task.task_id,
                    "request_id": existing_task.request_id,
                    "status": existing_task.status,
                    "queued": existing_task.status == "pending",
                    "idempotent_reuse": True,
                },
            )
        raise HTTPException(status_code=409, detail="相同回测请求正在处理中，请稍后查询任务状态")

    if async_enabled:
        active_tasks = db.query(BacktestTask).filter(BacktestTask.status.in_(["pending", "running"])).count()
        if active_tasks >= settings.BACKTEST_QUEUE_MAX_PENDING:
            raise HTTPException(status_code=429, detail="回测任务队列已满，请稍后重试")

    allowed, msg = check_quota(db, user, "backtest")
    if not allowed:
        log_operation(db, user=user, action="backtest_run", target_type="backtest", status="failed", message=msg)
        raise HTTPException(status_code=429, detail=msg)

    if meta["earliest_date"] and req.start_date < meta["earliest_date"]:
        msg = f"开始日期超出可回测范围，最早日期为 {meta['earliest_date']}"
        log_operation(db, user=user, action="backtest_run", target_type="backtest", status="failed", message=msg)
        raise HTTPException(status_code=400, detail=msg)
    if meta["latest_date"] and req.end_date > meta["latest_date"]:
        msg = f"结束日期超出可回测范围，最晚日期为 {meta['latest_date']}"
        log_operation(db, user=user, action="backtest_run", target_type="backtest", status="failed", message=msg)
        raise HTTPException(status_code=400, detail=msg)
    if date.fromisoformat(req.start_date) >= date.fromisoformat(req.end_date):
        msg = "开始日期必须早于结束日期"
        log_operation(db, user=user, action="backtest_run", target_type="backtest", status="failed", message=msg)
        raise HTTPException(status_code=400, detail=msg)

    start_time = time.time()
    request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
    task = BacktestTask(
        task_id=str(uuid.uuid4()),
        request_id=request_id,
        idempotency_key=idempotency_key,
        user_id=user.id,
        stock_code=req.resolved_stock_code,
        stock_name=req.stock_name,
        market=req.market,
        strategy=req.resolved_strategy_id,
        rebalance_frequency=req.resolved_rebalance_frequency,
        start_date=req.start_date,
        end_date=req.end_date,
        status="pending",
        current_step="queued",
        attempt_count=0,
        method_version=BACKTEST_METHOD_VERSION,
        data_version=data_version,
        payload_json=req.model_dump_json(),
        queue_name="backtest:v1" if async_enabled else None,
        queued_at=datetime.now() if async_enabled else None,
        max_attempts=2,
    )
    db.add(task)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        concurrent_task = db.query(BacktestTask).filter(BacktestTask.idempotency_key == idempotency_key).first()
        if concurrent_task and concurrent_task.status == "completed" and concurrent_task.result_json:
            cached_result = json.loads(concurrent_task.result_json)
            cached_result["task_id"] = concurrent_task.task_id
            cached_result["idempotent_reuse"] = True
            return cached_result
        raise HTTPException(status_code=409, detail="相同回测请求正在处理中，请稍后查询任务状态")
    db.refresh(task)
    if async_enabled:
        try:
            queue_size = enqueue_backtest_task(task.task_id, max_pending=settings.BACKTEST_QUEUE_MAX_PENDING)
        except OverflowError as exc:
            task.status = "failed"
            task.current_step = "queue_rejected"
            task.error_message = "回测任务队列已满"
            task.finished_at = datetime.now()
            db.commit()
            raise HTTPException(status_code=429, detail="回测任务队列已满，请稍后重试") from exc
        except Exception as exc:
            task.status = "failed"
            task.current_step = "queue_failed"
            task.error_message = "Redis 队列不可用"
            task.finished_at = datetime.now()
            db.commit()
            raise HTTPException(status_code=503, detail="异步回测队列不可用，请联系管理员") from exc
        log_api_call(db, user.id, user.username, "system", "/api/backtest/run", "POST", 202, 0)
        log_operation(
            db,
            user=user,
            action="backtest_run",
            target_type="backtest",
            target_id=task.id,
            status="success",
            message=f"queued {req.resolved_strategy_id} {req.resolved_stock_code}",
        )
        return JSONResponse(
            status_code=202,
            content={
                "task_id": task.task_id,
                "request_id": request_id,
                "status": "pending",
                "queued": True,
                "queue_position_upper_bound": queue_size,
                "idempotent_reuse": False,
            },
        )
    try:
        task.status = "running"
        task.current_step = "calculating"
        task.attempt_count = 1
        task.started_at = datetime.now()
        db.commit()
        result = run_backtest(
            db=db,
            strategy=req.resolved_strategy_id,
            market=req.market,
            start_date=req.start_date,
            end_date=req.end_date,
            rebalance=req.resolved_rebalance_frequency,
            initial_capital=req.initial_capital,
            stock_code=req.resolved_stock_code,
        )
        elapsed = int((time.time() - start_time) * 1000)
        status_code = 400 if result.get("error") else 200
        log_api_call(db, user.id, user.username, "system", "/api/backtest/run", "POST", status_code, elapsed, result.get("error"))

        symbol = req.resolved_stock_code
        stock = db.query(Stock).filter(Stock.symbol == symbol).first() if symbol else None
        task.stock_name = req.stock_name or (stock.name if stock else None)
        task.strategy_name = result.get("strategy_name")
        task.status = "failed" if result.get("error") else "completed"
        task.current_step = "failed" if result.get("error") else "completed"
        task.error_message = result.get("error")
        task.finished_at = datetime.now()
        result["task_id"] = task.task_id
        result["request_id"] = request_id
        result["idempotent_reuse"] = False
        result["data_version"] = data_version
        task.result_json = json.dumps(result, ensure_ascii=False)
        db.commit()
        db.refresh(task)
        log_operation(db, user=user, action="backtest_run", target_type="backtest", target_id=task.id, status="failed" if result.get("error") else "success", message=result.get("error") or f"{req.strategy} {symbol or req.market}")
        if result.get("error"):
            result["meta"] = result.get("meta") or meta
        return result
    except Exception as exc:
        task.status = "failed"
        task.current_step = "failed"
        task.error_message = str(exc)[:500]
        task.finished_at = datetime.now()
        db.commit()
        elapsed = int((time.time() - start_time) * 1000)
        log_api_call(db, user.id, user.username, "system", "/api/backtest/run", "POST", 500, elapsed, str(exc)[:500])
        log_operation(db, user=user, action="backtest_run", target_type="backtest", status="failed", message="回测执行异常")
        raise


@router.post("/simulate")
def simulate_portfolio_api(req: SimulateRequest, db: Session = Depends(get_db), user=Depends(get_member_user)):
    from app.api.admin import log_api_call

    allowed, msg = check_quota(db, user, "backtest")
    if not allowed:
        log_operation(db, user=user, action="backtest_run", target_type="simulation", status="failed", message=msg)
        raise HTTPException(status_code=429, detail=msg)

    start_time = time.time()
    holdings = [holding.model_dump() for holding in req.holdings]
    try:
        result = simulate_portfolio(db=db, holdings=holdings)
        elapsed = int((time.time() - start_time) * 1000)
        status_code = 400 if result.get("error") else 200
        log_api_call(db, user.id, user.username, "system", "/api/backtest/simulate", "POST", status_code, elapsed, result.get("error"))
        log_operation(db, user=user, action="backtest_run", target_type="simulation", status="failed" if result.get("error") else "success", message=result.get("error") or "portfolio simulation")
        return result
    except Exception as exc:
        elapsed = int((time.time() - start_time) * 1000)
        log_api_call(db, user.id, user.username, "system", "/api/backtest/simulate", "POST", 500, elapsed, str(exc)[:500])
        log_operation(db, user=user, action="backtest_run", target_type="simulation", status="failed", message="组合测算执行异常")
        raise
