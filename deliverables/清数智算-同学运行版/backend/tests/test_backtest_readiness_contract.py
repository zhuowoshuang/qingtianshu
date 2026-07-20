"""回测准备状态（readiness）接口契约测试。

只验证 GET /api/backtest/readiness 的状态契约：
- 三态 READY / PARTIAL / NOT_READY
- reasonCodes / missingFields / availableRange / availableTradingDays / requiredTradingDays
- 不伪造可用性、不绕过数据可用性校验
- symbol 必须与请求一致

复用 test_api_smoke._build_client 的同一套内存数据库与登录链路。
"""
from __future__ import annotations

from datetime import date

import pytest

from fastapi.testclient import TestClient

from app.models.daily_price import DailyPrice
from app.models.financial_metric import FinancialMetric
from app.models.stock import Stock
from app.models.technical_indicator import TechnicalIndicator

# 复用 smoke 模块的基础设施，避免重复 fixture
from tests.test_api_smoke import _build_client, _login, _db_session_from_client


def _open_db(client: TestClient):
    """_db_session_from_client 在 smoke 里返回 (session, generator) 元组，这里只取 session。"""
    result = _db_session_from_client(client)
    if isinstance(result, tuple):
        return result[0]
    return result


@pytest.fixture
def client():
    return _build_client()


@pytest.fixture
def viewer_token(client: TestClient):
    return _login(client, "viewer", "ViewerPass123")


def _add_stock_with_prices(db, symbol: str, *, price_count: int, with_financial: bool = True, with_technical: bool = True):
    stock = Stock(symbol=symbol, name=f"样本{symbol}", market="A_SHARE", exchange="SH", industry="测试", sector="测试", status="ACTIVE")
    db.add(stock)
    db.flush()
    base = date(2026, 1, 2)
    for i in range(price_count):
        db.add(
            DailyPrice(
                stock_id=stock.id,
                trade_date=date(2026, 1, 2 + i),
                open=100 + i, high=110 + i, low=99 + i, close=108 + i, pre_close=100,
                volume=100000, turnover=1000000, pe=20, pb=3, market_cap=1e9, dividend_yield=2.5,
            )
        )
    if with_financial:
        db.add(FinancialMetric(stock_id=stock.id, report_period="2025Q4", report_date=date(2026, 1, 1), revenue=100, revenue_yoy=12, net_profit=20, net_profit_yoy=15, gross_margin=45, net_margin=18, roe=22, roa=10, debt_ratio=35, operating_cashflow=30, free_cashflow=22, eps=5.5, book_value_per_share=35))
    if with_technical:
        db.add(TechnicalIndicator(stock_id=stock.id, trade_date=date(2026, 1, 3), ma5=109, ma10=107, ma20=105, ma60=98, ma120=90, macd=1.2, macd_signal=0.8, macd_hist=0.4, rsi14=61, boll_upper=115, boll_middle=105, boll_lower=95, volume_ma5=110000, volume_ma20=100000, volume_ratio_5_20=1.1, weekly_volatility_candidate=12.5, monthly_volatility_candidate=18.2))
    db.commit()
    return stock


def test_readiness_ready_when_full_data(client: TestClient, viewer_token: str):
    """有足够行情 + 财务 + 技术指标 → READY。"""
    db = _open_db(client)
    _add_stock_with_prices(db, "002415", price_count=20, with_financial=True, with_technical=True)

    resp = client.get(
        "/api/backtest/readiness",
        params={
            "stock_code": "002415",
            "market": "A_SHARE",
            "strategy": "qingshu_1_short",
            "start_date": "2026-01-02",
            "end_date": "2026-02-01",
        },
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "READY"
    assert body["symbol"] == "002415"
    assert body["priceBarsAvailable"] is True
    assert body["factorDataAvailable"] is True
    assert body["availableTradingDays"] >= 20
    assert body["requiredTradingDays"] == 10
    assert body["requestedRange"]["startDate"] == "2026-01-02"
    assert body["availableRange"]["startDate"] == "2026-01-02"
    assert body["missingFields"] == []
    # READY 不应再报 factor_data_missing
    assert "factor_data_missing" not in body["reasonCodes"]


def test_readiness_partial_when_factor_missing(client: TestClient, viewer_token: str):
    """有足够行情但缺财务/技术 → PARTIAL，基础回测仍可用。"""
    db = _open_db(client)
    _add_stock_with_prices(db, "688261", price_count=20, with_financial=False, with_technical=False)

    resp = client.get(
        "/api/backtest/readiness",
        params={
            "stock_code": "688261",
            "market": "A_SHARE",
            "strategy": "qingshu_1_short",
            "start_date": "2026-01-02",
            "end_date": "2026-02-01",
        },
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "PARTIAL"
    assert body["priceBarsAvailable"] is True
    assert body["factorDataAvailable"] is False
    # PARTIAL 必须把扩展因子缺失写进 reasonCodes / missingFields
    assert "factor_data_missing" in body["reasonCodes"]
    fields = {f for f in body["missingFields"]}
    assert "financial_snapshot" in fields
    assert "technical_indicator" in fields


def test_readiness_not_ready_when_no_price(client: TestClient, viewer_token: str):
    """区间内无任何行情 → NOT_READY，并给出明确原因。"""
    db = _open_db(client)
    _add_stock_with_prices(db, "000776", price_count=20, with_financial=True, with_technical=True)

    # 请求一个完全在数据范围之外的区间
    resp = client.get(
        "/api/backtest/readiness",
        params={
            "stock_code": "000776",
            "market": "A_SHARE",
            "strategy": "qingshu_1_short",
            "start_date": "2027-01-01",
            "end_date": "2027-06-30",
        },
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "NOT_READY"
    assert body["priceBarsAvailable"] is False
    assert body["availableTradingDays"] == 0
    assert body["availableRange"]["startDate"] is None
    assert "price_history_missing" in body["reasonCodes"]
    assert "insufficient_trading_days" in body["reasonCodes"]
    # 不能伪造可用性
    assert body["factorDataAvailable"] is False


def test_readiness_not_ready_when_insufficient_trading_days(client: TestClient, viewer_token: str):
    """行情条数不足策略最低要求 → NOT_READY，message 必须提示缺口。"""
    db = _open_db(client)
    _add_stock_with_prices(db, "300001", price_count=3, with_financial=True, with_technical=True)

    resp = client.get(
        "/api/backtest/readiness",
        params={
            "stock_code": "300001",
            "market": "A_SHARE",
            "strategy": "qingshu_1_short",
            "start_date": "2026-01-02",
            "end_date": "2026-02-01",
        },
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "NOT_READY"
    assert "insufficient_trading_days" in body["reasonCodes"]
    # message 必须可读地说明缺口
    assert "3" in body["message"]
    assert "10" in body["message"]


def test_readiness_symbol_must_match_request(client: TestClient, viewer_token: str):
    """返回的 symbol 必须与请求一致，防止竞态覆盖。"""
    db = _open_db(client)
    _add_stock_with_prices(db, "002415", price_count=20, with_financial=True, with_technical=True)

    resp = client.get(
        "/api/backtest/readiness",
        params={
            "stock_code": "002415",
            "market": "A_SHARE",
            "strategy": "qingshu_1_short",
            "start_date": "2026-01-02",
            "end_date": "2026-02-01",
        },
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["symbol"] == "002415"
    assert body["market"] == "A_SHARE"
    assert body["strategyId"] == "qingshu_1_short"
