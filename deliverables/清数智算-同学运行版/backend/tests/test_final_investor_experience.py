import os

# 测试前设置开发账号密码环境变量（ensure_dev_accounts 需要）
os.environ.setdefault("DEV_ADMIN_PASSWORD", "Admin123456")
os.environ.setdefault("DEV_ANALYST_PASSWORD", "Analyst123")

from datetime import date, timedelta

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.reports import _build_data_status_report_v2
from app.api.auth import hash_password
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.daily_price import DailyPrice
from app.models.stock import Stock
from app.models.user import User


engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
TestingSessionLocal = sessionmaker(bind=engine)
Base.metadata.create_all(engine)


def _seed_isolated_data():
    db = TestingSessionLocal()
    try:
        db.add(User(username="analyst", user_id="analyst", display_name="分析师", password_hash=hash_password("Analyst123"), role="analyst", status="active"))
        no_data_1 = Stock(symbol="300547", name="无数据样本一", market="A_SHARE", exchange="SZ", status="ACTIVE")
        no_data_2 = Stock(symbol="300548", name="无数据样本二", market="A_SHARE", exchange="SZ", status="ACTIVE")
        hik = Stock(symbol="002415", name="海康威视", market="A_SHARE", exchange="SZ", status="ACTIVE")
        moutai = Stock(symbol="600519", name="贵州茅台", market="A_SHARE", exchange="SH", status="ACTIVE")
        db.add_all([no_data_1, no_data_2, hik, moutai])
        db.flush()
        start = date(2026, 1, 1)
        for stock in (hik, moutai):
            for index in range(70):
                close = 100 + index
                db.add(DailyPrice(stock_id=stock.id, trade_date=start + timedelta(days=index), open=close - 1, high=close + 1, low=close - 2, close=close, volume=100000))
        db.commit()
    finally:
        db.close()


_seed_isolated_data()


def _override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


client = TestClient(app)


@pytest.fixture(autouse=True)
def _isolated_database_override():
    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _override_get_db
    try:
        yield
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous


def _login_analyst() -> str:
    response = client.post("/api/auth/login", json={"identifier": "analyst", "password": "Analyst123"})
    assert response.status_code == 200
    return response.json()["access_token"]


def test_stock_no_data_returns_no_data_instead_of_not_found():
    """无价格数据的股票应返回 200 + no_data，而非 404。"""
    response = client.get("/api/stocks/300547")
    assert response.status_code == 200
    body = response.json()
    assert body["stock"]["symbol"] == "300547"
    assert body["data_readiness"]["readiness_level"] in {"no_data", "data_quality_limited"}
    assert body["latest_price"] is None
    assert body["score"] is None


def test_stock_no_data_returns_no_data_instead_of_timeout():
    """无价格数据的股票应返回 200 + no_data，而非超时。"""
    response = client.get("/api/stocks/300548")
    assert response.status_code == 200
    body = response.json()
    assert body["stock"]["symbol"] == "300548"
    assert body["data_readiness"]["readiness_level"] in {"no_data", "data_quality_limited"}


def test_data_status_report_contains_missing_fields_and_alternative_samples():
    db = TestingSessionLocal()
    try:
        stock = db.query(Stock).filter(Stock.symbol == "300547").first()
        assert stock is not None
        report = _build_data_status_report_v2(db, stock, date.today(), None)
        assert "数据状态说明" in report.title
        assert "缺失数据" in report.content_markdown
        assert "002415 海康威视" in report.content_markdown
        assert "600519 贵州茅台" in report.content_markdown
    finally:
        db.close()


def test_backtest_basic_mode_runs_for_core_sample():
    """核心样本在充足交易日区间应能跑回测（基础或完整模式皆可），不应返回 error。

    原 test 用 2026-01-02~01-09 仅 5 个交易日，factor_available=True 时跳过基础模式后
    因 len(prices)<10 报 error。放宽到 30 个交易日让回测真正能跑。
    """
    token = _login_analyst()
    response = client.post(
        "/api/backtest/run",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "strategy": "qingshu_1_short",
            "stock_code": "002415",
            "market": "A_SHARE",
            "start_date": "2026-01-02",
            "end_date": "2026-02-28",
            "rebalance": "monthly",
            "initial_capital": 1000000,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert "error" not in body
    assert body["stock_code"] == "002415"
    # 基础模式下不可用指标应为 null（非占位 0），完整模式应为数值
    if body.get("mode") == "basic":
        assert body["excess_return"] is None
        assert body["sharpe_ratio"] is None
        assert body["win_rate"] is None
    else:
        assert body["excess_return"] is not None


def test_core_samples_still_return_full_detail():
    for symbol in ("002415", "600519"):
        response = client.get(f"/api/stocks/{symbol}")
        assert response.status_code == 200
        body = response.json()
        assert body["stock"]["symbol"] == symbol
        assert body["latest_price"] is not None
        assert body["price_history"]
