"""清数智算 A 股研究、陪伴与复盘工作台 FastAPI 主入口。"""
from __future__ import annotations

# 必须在所有其他导入之前加载 .env，确保环境变量可用
from pathlib import Path
from dotenv import load_dotenv
_env_path = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(_env_path, override=False)

from contextlib import asynccontextmanager
import logging
import uuid

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse

from sqlalchemy import text
from app.core.config import settings
from app.db.base import Base
from app.db.session import engine

# 导入所有模型（确保表被创建）
from app.models import stock, daily_price, financial_metric, technical_indicator
from app.models import stock_score, trade_signal, report, portfolio, user, setting
from app.models import research_report, api_config, stock_status_history, watchlist, refresh_job_run
from app.models import ai_memory, candidate, research_item, tracking_record

# 导入路由
from app.api.dashboard import router as dashboard_router
from app.api.stocks import router as stocks_router
from app.api.signals import router as signals_router
from app.api.pools import router as pools_router
from app.api.strategy_pool import router as strategy_pool_router
from app.api.reports import router as reports_router
from app.api.backtest import router as backtest_router
from app.api.auth import router as auth_router
from app.api.adata import router as adata_router
from app.api.settings import router as settings_router
from app.api.admin import router as admin_router
from app.api.free_stocks import router as free_stocks_router
from app.api.candidates import router as candidates_router
from app.api.profile import router as profile_router
from app.api.research import router as research_router
from app.api.tracking import router as tracking_router
from app.api.strategy_validation import router as strategy_validation_router
from app.api.ai_memory import router as ai_memory_router
from app.api.memory_review import router as memory_review_router
from app.api.data_runtime import router as data_runtime_router
from app.services.data_credibility import mark_existing_scores_as_demo
from app.services.financial_periods import normalize_report_period_to_date

logger = logging.getLogger(__name__)


def _audit_action_for_request(path: str, method: str, status_code: int) -> tuple[str, str] | None:
    if path.startswith("/api/admin") and status_code == 403:
        return "permission_denied", "admin"
    if path.startswith("/api/admin/users/") and path.endswith("/reset-password"):
        return "admin_reset_password", "user"
    if path == "/api/admin/users/export":
        return "admin_export_users", "user"
    if path.startswith("/api/admin/api-configs") and method == "POST" and path.endswith("/test"):
        return "admin_api_config_test", "api_config"
    if path.startswith("/api/admin/api-configs") and method == "POST":
        return "admin_api_config_save", "api_config"
    if path.startswith("/api/admin/api-configs") and method == "DELETE":
        return "admin_api_config_delete", "api_config"
    if status_code >= 400 and path.startswith("/api/"):
        return "api_error", "api"
    return None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """启动时创建数据库表、启动调度器；关闭时停止调度器"""
    import os
    import logging
    logger = logging.getLogger(__name__)

    app_env = settings.APP_ENV
    if app_env == "production":
        from app.db.migration_guard import assert_schema_current

        assert_schema_current(engine)
    else:
        # Development/test compatibility only. Production schema changes are
        # exclusively applied by versioned Alembic migrations.
        Base.metadata.create_all(bind=engine)
    if app_env != "production" and settings.DATABASE_URL.startswith("sqlite"):
        with engine.begin() as conn:
            def add_col(table: str, col: str, ddl: str):
                cols = [row[1] for row in conn.execute(text(f"PRAGMA table_info({table})")).fetchall()]
                if col not in cols:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {ddl}"))
            for col, ddl in {
                "phone": "phone VARCHAR(32)",
                "user_id": "user_id VARCHAR(64)",
                "status": "status VARCHAR(20) DEFAULT 'active'",
                "last_login_at": "last_login_at DATETIME",
            }.items():
                add_col("users", col, ddl)
            for col, ddl in {
                "user_id": "user_id INTEGER",
                "stock_code": "stock_code VARCHAR(20)",
                "stock_name": "stock_name VARCHAR(100)",
                "market": "market VARCHAR(30)",
            }.items():
                add_col("reports", col, ddl)
            for col, ddl in {
                "daily_png_limit": "daily_png_limit INTEGER DEFAULT 30",
                "max_api_configs": "max_api_configs INTEGER DEFAULT 5",
            }.items():
                add_col("user_api_quotas", col, ddl)
            for col, ddl in {
                "strategy_name": "strategy_name VARCHAR(120)",
                "rebalance_frequency": "rebalance_frequency VARCHAR(30)",
            }.items():
                add_col("backtest_tasks", col, ddl)
            for col, ddl in {
                "score_source": "score_source VARCHAR(32) DEFAULT 'unknown_legacy'",
                "calculation_mode": "calculation_mode VARCHAR(32) DEFAULT 'unknown'",
                "completeness_score": "completeness_score FLOAT",
                "missing_fields": "missing_fields JSON",
                "batch_id": "batch_id VARCHAR(80)",
                "as_of": "as_of DATE",
            }.items():
                add_col("stock_scores", col, ddl)
            for col, ddl in {
                "signal_source": "signal_source VARCHAR(32) DEFAULT 'unknown_legacy'",
                "calculation_mode": "calculation_mode VARCHAR(32) DEFAULT 'unknown'",
                "completeness_score": "completeness_score FLOAT",
                "missing_fields": "missing_fields JSON",
                "batch_id": "batch_id VARCHAR(80)",
                "as_of": "as_of DATE",
                "signal_scope": "signal_scope VARCHAR(32) DEFAULT 'research_only'",
            }.items():
                add_col("trade_signals", col, ddl)
            for col, ddl in {
                "report_date": "DATE",
            }.items():
                add_col("financial_metrics", col, ddl)
            for col, ddl in {
                "ma5": "ma5 FLOAT",
                "ma10": "ma10 FLOAT",
                "volume_ratio_5_20": "volume_ratio_5_20 FLOAT",
                "weekly_volatility_candidate": "weekly_volatility_candidate FLOAT",
                "monthly_volatility_candidate": "monthly_volatility_candidate FLOAT",
            }.items():
                add_col("technical_indicators", col, ddl)

        from app.db.session import SessionLocal

        credibility_db = SessionLocal()
        try:
            from app.models.financial_metric import FinancialMetric

            missing_dates = credibility_db.query(FinancialMetric).filter(FinancialMetric.report_date.is_(None)).all()
            for row in missing_dates:
                row.report_date = normalize_report_period_to_date(row.report_period)
            credibility_db.commit()
            logger.info("data credibility bootstrap kept unclassifiable legacy rows explicit")
        except Exception as exc:
            logger.error("data credibility bootstrap failed: %s", exc)
        finally:
            credibility_db.close()

    # 检查是否使用 Mock 数据
    use_mock = os.environ.get("MOCK_DATA", "false").lower() in ("true", "1", "yes")

    # 生产环境禁止启用 fixture 冒充 live
    adata_fixtures = os.environ.get("ADATA_USE_FIXTURES", "false").lower() in ("true", "1", "yes")
    if app_env == "production" and adata_fixtures:
        raise RuntimeError("生产环境禁止启用 ADATA_USE_FIXTURES。fixture 仅用于离线验收，不得在 production 冒充 live 数据。")

    from app.db.session import SessionLocal
    from app.services.runtime_settings import get_runtime_bool

    runtime_db = SessionLocal()
    try:
        startup_sync_enabled = get_runtime_bool(runtime_db, "runtime.startup_sync_enabled")
        startup_full_enabled = get_runtime_bool(runtime_db, "runtime.startup_full_score_signal")
        scheduler_enabled = get_runtime_bool(runtime_db, "runtime.scheduler_enabled")
    finally:
        runtime_db.close()

    if not use_mock and startup_sync_enabled:
        # 仅在非 Mock 模式下尝试从真实 API 同步
        from app.db.session import SessionLocal, get_db
        from app.models.stock import Stock
        from app.models.research_report import ResearchReport
        override_get_db = app.dependency_overrides.get(get_db)
        db_gen = override_get_db() if override_get_db else None
        db = next(db_gen) if db_gen else SessionLocal()
        try:
            count = db.query(Stock).count()
            if count == 0:
                logger.info("数据库无股票数据，开始同步...")
                from app.services.stock_sync import sync_stock_list
                result = sync_stock_list(db, market="ALL")
                logger.info(f"股票同步完成: 新增 {result['added']}，共 {result['total']}")

            report_count = db.query(ResearchReport).count()
            if report_count == 0:
                logger.info("开始同步热门股票研报...")
                from app.services.stock_sync import sync_research_reports
                from app.models.stock_score import StockScore
                top_stocks = (
                    db.query(Stock.symbol)
                    .join(StockScore, StockScore.stock_id == Stock.id)
                    .filter(StockScore.total_score >= 70)
                    .distinct()
                    .limit(10)
                    .all()
                )
                if top_stocks:
                    for s in top_stocks:
                        try:
                            sync_research_reports(db, symbol=s[0], max_pages=1)
                        except Exception:
                            pass
                    logger.info("研报同步完成")
        except Exception as e:
            logger.error(f"启动同步失败: {e}")
        finally:
            db.close()
            if db_gen:
                db_gen.close()
    else:
        logger.info("Startup data sync skipped (mock=%s, db setting enabled=%s)", use_mock, startup_sync_enabled)

    # 启动期全量评分+研究信号 — 默认【只读不重算】：上线前用命令一次性算满落库，
    # 线上每次启动直接读已备好的评分库/信号，不触发计算（用户打开即见满数据）。
    # 需要重算时显式设 STARTUP_FULL_SCORE_SIGNAL=true（如上线前预热、或数据大补后刷新）。
    startup_full = startup_full_enabled or os.environ.get("STARTUP_FULL_SCORE_SIGNAL", "false").lower() in ("true", "1", "yes")
    if not use_mock and startup_full:
        try:
            from app.db.session import SessionLocal
            from app.services.real_pipeline import bootstrap_full_scores_and_signals

            bootstrap_db = SessionLocal()
            try:
                result = bootstrap_full_scores_and_signals(bootstrap_db, markets=("A_SHARE", "HK"))
                logger.info("startup full scores/signals bootstrap (forced): %s", result)
            finally:
                bootstrap_db.close()
        except Exception as e:
            logger.error(f"startup full scores/signals bootstrap failed: {e}")
    else:
        logger.info("startup full scores/signals: read-only mode (preset data); set STARTUP_FULL_SCORE_SIGNAL=true to recompute")

    # 启动调度器（Mock 模式下跳过，模拟数据不需要每日刷新）
    from app.jobs.scheduler import start_scheduler, stop_scheduler
    if not use_mock and scheduler_enabled:
        try:
            start_scheduler()
            logger.info("Scheduler started successfully")
        except Exception as e:
            logger.warning(f"Scheduler failed to start: {e}")
    else:
        logger.info("Scheduler skipped (mock=%s, db setting enabled=%s)", use_mock, scheduler_enabled)

    yield

    # 关闭时停止调度器
    if not use_mock and scheduler_enabled:
        stop_scheduler()


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="A股波段研究、候选验证与研究报告系统 API",
    docs_url="/docs" if settings.ENABLE_API_DOCS else None,
    redoc_url="/redoc" if settings.ENABLE_API_DOCS else None,
    openapi_url="/openapi.json" if settings.ENABLE_API_DOCS else None,
    lifespan=lifespan,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.TRUSTED_HOSTS)


@app.middleware("http")
async def request_identity_and_security_headers(request: Request, call_next):
    """Attach a bounded request id and baseline browser security headers."""
    supplied = request.headers.get("x-request-id", "").strip()
    request_id = supplied if supplied and len(supplied) <= 64 and supplied.replace("-", "").isalnum() else uuid.uuid4().hex
    request.state.request_id = request_id
    response = await call_next(request)
    from app.services.resource_mutations import mutation_resource

    mutation = mutation_resource(request.method, request.url.path)
    if mutation and 200 <= response.status_code < 300:
        resource, private = mutation
        user_id = getattr(request.state, "user_id", None)
        if not private or user_id is not None:
            from app.services.resource_mutations import record_resource_mutation

            mutation_db = getattr(request.state, "db_session", None)
            if mutation_db is None:
                logger.error("resource mutation missing request transaction path=%s", request.url.path)
                return JSONResponse(
                    status_code=503,
                    content={"detail": "操作未能进入一致性提交阶段，请重试。", "request_id": request_id},
                )
            try:
                record_resource_mutation(
                    mutation_db,
                    resource=resource,
                    user_id=user_id if private else None,
                    request_id=request_id,
                    method=request.method,
                    path=request.url.path,
                )
                # Commit on the same request session. This is atomic for
                # routes that rely on the standard get_db transaction and is
                # still lock-free for legacy routes that explicitly commit.
                mutation_db.commit()
            except Exception:
                mutation_db.rollback()
                logger.exception("resource mutation version recording failed")
                return JSONResponse(
                    status_code=503,
                    content={"detail": "操作未完成一致性提交，请重试。", "request_id": request_id},
                )
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if settings.APP_ENV == "production" and request.headers.get("x-forwarded-proto") == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


# ── 将 Pydantic 校验错误转为中文 400（禁止英文堆栈泄漏到前端）──
_FIELD_LABELS: dict[str, str] = {
    "phone": "手机号",
    "user_id": "用户ID",
    "username": "用户名",
    "password": "密码",
    "confirm_password": "确认密码",
    "display_name": "显示名称",
    "identifier": "手机号或用户ID",
}


def _friendly_validation_detail(errors: list) -> str:
    msgs: list[str] = []
    for err in errors:
        loc = err.get("loc", [])
        raw_msg: str = err.get("msg", "")
        field_name = ""
        for part in reversed(loc):
            if isinstance(part, str) and part not in ("body", "query", "path"):
                field_name = part
                break
        label = _FIELD_LABELS.get(field_name, "")
        if label and ("required" in raw_msg.lower() or "field required" in raw_msg.lower()):
            msgs.append(f"{label}不能为空")
        elif label and raw_msg:
            # Pydantic v2 "Value error, xxx" → "xxx"
            clean = raw_msg
            for prefix in ("Value error, ", "Assertion failed, "):
                if clean.startswith(prefix):
                    clean = clean[len(prefix):]
            if clean:
                msgs.append(clean)
            else:
                msgs.append(f"{label}格式不正确")
        elif raw_msg:
            clean = raw_msg
            for prefix in ("Value error, ", "Assertion failed, "):
                if clean.startswith(prefix):
                    clean = clean[len(prefix):]
            msgs.append(clean if clean else "注册信息格式不正确")
    if not msgs:
        return "注册信息格式不正确，请检查填写信息后重试"
    return "；".join(msgs)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_request: Request, exc: RequestValidationError):
    errors_list = exc.errors() if callable(exc.errors) else []
    return JSONResponse(status_code=400, content={"detail": _friendly_validation_detail(errors_list)})


@app.middleware("http")
async def audit_admin_and_errors(request, call_next):
    response = await call_next(request)
    audit = _audit_action_for_request(request.url.path, request.method, response.status_code)
    if audit:
        from app.api.auth import verify_token
        from app.db.session import SessionLocal, get_db
        from app.models.user import User
        from app.services.audit import log_operation

        action, target_type = audit
        override_get_db = app.dependency_overrides.get(get_db)
        db_gen = override_get_db() if override_get_db else None
        db = next(db_gen) if db_gen else SessionLocal()
        try:
            user = None
            authorization = request.headers.get("authorization", "")
            if authorization.startswith("Bearer "):
                payload = verify_token(authorization.split(" ", 1)[1])
                if payload:
                    user = db.query(User).filter(User.username == payload.get("sub")).first()
            log_operation(
                db,
                user=user,
                action=action,
                target_type=target_type,
                target_id=request.path_params.get("user_id") or request.path_params.get("config_id"),
                status="failed" if response.status_code >= 400 else "success",
                message=f"{request.method} {request.url.path} HTTP {response.status_code}",
                request=request,
            )
        finally:
            db.close()
            if db_gen:
                db_gen.close()
    return response

# 注册路由
app.include_router(auth_router)
app.include_router(adata_router)
app.include_router(dashboard_router)
app.include_router(stocks_router)
app.include_router(signals_router)
app.include_router(pools_router)
app.include_router(strategy_pool_router)
app.include_router(reports_router)
app.include_router(backtest_router)
app.include_router(settings_router)
app.include_router(admin_router)
app.include_router(profile_router)
app.include_router(free_stocks_router)
app.include_router(candidates_router)
app.include_router(research_router)
app.include_router(tracking_router)
app.include_router(strategy_validation_router)
app.include_router(ai_memory_router)
app.include_router(memory_review_router)
app.include_router(data_runtime_router)


@app.get("/")
def root():
    return {
        "name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "docs": "/docs" if settings.ENABLE_API_DOCS else None,
        "disclaimer": "本系统仅用于研究和辅助分析，不构成任何投资建议。",
    }


@app.get("/api/health")
def health():
    """健康检查（含数据库和 Redis 连通性）"""
    from app.db.session import SessionLocal
    from app.core.redis import is_redis_available
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    finally:
        db.close()
    redis_ok = is_redis_available()
    status = "ok" if db_ok and redis_ok else ("degraded" if db_ok else "error")
    return {"status": status, "database": "ok" if db_ok else "error", "redis": "ok" if redis_ok else "unavailable"}


@app.get("/api/ready")
def readiness(response: Response):
    """Deployment readiness is fail-closed; liveness remains `/api/health`."""
    from app.db.session import SessionLocal
    from app.services.production_readiness import build_production_readiness

    db = SessionLocal()
    try:
        payload = build_production_readiness(db)
    except Exception:
        logger.exception("production readiness check failed")
        response.status_code = 503
        return {"ready": False, "blockers": [{"code": "readiness_check_failed", "message": "就绪检查执行失败"}]}
    finally:
        db.close()
    if not payload["ready"]:
        response.status_code = 503
    return payload
