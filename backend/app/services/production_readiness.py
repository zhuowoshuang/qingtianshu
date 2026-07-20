"""Fail-closed production readiness checks without exposing secrets."""
from __future__ import annotations

from typing import Any

from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.core import redis as redis_backend
from app.db.migration_guard import EXPECTED_SCHEMA_REVISION
from app.models.stock_score import StockScore
from app.models.trade_signal import TradeSignal
from app.models.user import User
from app.services.data_credibility import (
    DEMO_SCORE_SOURCE,
    DEMO_SIGNAL_SOURCE,
    REAL_SCORE_SOURCE,
    REAL_SIGNAL_SOURCE,
)
from app.services.scoring import SCORE_METHOD_VERSION
from app.services.runtime_settings import get_runtime_bool
from app.services.data_freshness import build_data_status


def build_production_readiness(db: Session) -> dict[str, Any]:
    blockers: list[dict[str, str]] = []

    revision = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
    schema_ok = revision == EXPECTED_SCHEMA_REVISION
    if not schema_ok:
        blockers.append({"code": "schema_outdated", "message": "数据库迁移版本未达到当前发布要求"})

    redis_ok = redis_backend.is_redis_available()
    if not redis_ok:
        blockers.append({"code": "redis_unavailable", "message": "Redis 不可用，无法提供跨实例限流、缓存和持久任务协调"})

    demo_scores = db.query(func.count(StockScore.id)).filter(StockScore.score_source == DEMO_SCORE_SOURCE).scalar() or 0
    demo_signals = db.query(func.count(TradeSignal.id)).filter(TradeSignal.signal_source == DEMO_SIGNAL_SOURCE).scalar() or 0
    if demo_scores or demo_signals:
        blockers.append({"code": "demo_data_present", "message": "正式结果表仍含演示评分或信号"})

    current_scores = (
        db.query(func.count(StockScore.id))
        .filter(
            StockScore.score_source == REAL_SCORE_SOURCE,
            StockScore.method_version == SCORE_METHOD_VERSION,
            StockScore.input_data_version.isnot(None),
        )
        .scalar()
        or 0
    )
    real_signals = db.query(func.count(TradeSignal.id)).filter(TradeSignal.signal_source == REAL_SIGNAL_SOURCE).scalar() or 0
    if current_scores == 0:
        blockers.append({"code": "current_scores_missing", "message": "尚未生成当前方法版本的可追溯正式评分"})
    if real_signals == 0:
        blockers.append({"code": "real_signals_missing", "message": "尚未生成正式研究信号"})

    active_admins = (
        db.query(func.count(User.id))
        .filter(User.role == "admin", User.is_active.is_(True), User.status == "active")
        .scalar()
        or 0
    )
    if active_admins == 0:
        blockers.append({"code": "active_admin_missing", "message": "未配置可用的生产管理员账号"})

    async_backtest_enabled = get_runtime_bool(db, "runtime.async_backtest_enabled")
    worker_id = None
    pipeline_scheduler_id = None
    if redis_ok:
        try:
            worker_id = redis_backend.get_backtest_worker_heartbeat()
            pipeline_scheduler_id = redis_backend.get_data_pipeline_scheduler_heartbeat()
        except Exception:
            redis_ok = False
            blockers.append({"code": "redis_unavailable", "message": "Redis 不可用，无法提供跨实例限流、缓存和持久任务协调"})
    if not async_backtest_enabled:
        blockers.append({"code": "async_backtest_disabled", "message": "数据库运行设置尚未启用异步回测"})
    if not worker_id:
        blockers.append({"code": "durable_worker_missing", "message": "未检测到持久回测 Worker 心跳"})
    if not pipeline_scheduler_id:
        blockers.append({"code": "data_pipeline_scheduler_missing", "message": "未检测到A股数据流水线调度器心跳"})

    data_freshness = build_data_status(db)
    if data_freshness.get("state") != "ready":
        blockers.append({
            "code": "market_data_not_ready",
            "message": "A股最新完整交易日数据尚未通过覆盖率与新鲜度门禁",
        })

    return {
        "ready": not blockers,
        "schema": {"ok": schema_ok, "current": revision, "expected": EXPECTED_SCHEMA_REVISION},
        "redis": {"ok": redis_ok, "backend": redis_backend.cache_backend_mode()},
        "worker": {"ok": bool(worker_id), "worker_id": worker_id, "async_backtest_enabled": async_backtest_enabled},
        "data_pipeline_scheduler": {"ok": bool(pipeline_scheduler_id), "process_id": pipeline_scheduler_id},
        "data_freshness": data_freshness,
        "data": {
            "demo_scores": int(demo_scores),
            "demo_signals": int(demo_signals),
            "current_method_scores": int(current_scores),
            "real_signals": int(real_signals),
            "score_method_version": SCORE_METHOD_VERSION,
            "active_admins": int(active_admins),
        },
        "blockers": blockers,
    }
