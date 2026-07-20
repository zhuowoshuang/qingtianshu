"""four-boards API 集成测试。

使用 pytest tmp_path 下的独立 SQLite 文件数据库，通过 FastAPI dependency override
替换 get_db，不读取也不写入 backend/stock_agent.db。

覆盖：
- HTTP 200 + schema 契约
- 四板块涨跌结构（基于上一有效 close，非 close>open）
- 估值 PE/PB 来自 valuation_snapshots_staging_v2
- demo 评分被排除
- 涨跌数字勾稽
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text
from sqlalchemy.orm import sessionmaker

# tests/helpers 包；conftest 已把 backend 加入 sys.path，可放心用相对包名 import
from helpers.four_boards_test_db import (
    EXPECTED_BREADTH,
    EXPECTED_DEMO_SCORE_EXCLUDED,
    EXPECTED_PE_BY_BOARD,
    EXPECTED_TOP_PRIORITY_SH_MAIN_SYMBOL,
    PRICE_DAY_TODAY,
    SAMPLE_STOCKS,
    build_session_factory,
    build_test_engine,
    seed_min_data,
)

from app.db.session import get_db
from app.main import app
from app.models import DailyPrice, Stock
from app.services.dashboard_four_boards import _latest_complete_price_date


@pytest.fixture()
def test_engine(tmp_path):
    engine = build_test_engine(tmp_path)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture()
def client(test_engine):
    """建独立 DB → 灌最小数据 → override get_db → TestClient。"""
    SessionFactory = build_session_factory(test_engine)
    seed_data = seed_min_data(SessionFactory())

    def override_get_db():
        db = SessionFactory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


# ============ 集成：HTTP 契约 ============

def test_four_boards_endpoint_returns_200(client):
    response = client.get("/api/dashboard/four-boards?refresh=true")
    assert response.status_code == 200, response.text


def test_latest_complete_price_date_uses_a_share_universe_only(test_engine):
    """An older A+HK row peak must not make a complete A-share day look partial."""
    SessionFactory = build_session_factory(test_engine)
    session = SessionFactory()
    seed_min_data(session)
    older_day = PRICE_DAY_TODAY - timedelta(days=1)
    try:
        for index in range(20):
            stock = Stock(
                symbol=f"HK{index:04d}",
                name=f"HK sample {index}",
                market="HK",
                exchange="HKEX",
                status="ACTIVE",
            )
            session.add(stock)
            session.flush()
            session.add(
                DailyPrice(
                    stock_id=stock.id,
                    trade_date=older_day,
                    open=10,
                    high=10,
                    low=10,
                    close=10,
                    pre_close=10,
                    volume=100,
                    turnover=1000,
                )
            )
        session.commit()

        assert _latest_complete_price_date(session) == PRICE_DAY_TODAY
    finally:
        session.close()


def test_four_boards_degrades_when_optional_snapshot_tables_are_absent(client, test_engine):
    """估值和行业快照是可选数据域；缺表时仍应返回行情/评分聚合，不得整页 500。"""
    with test_engine.begin() as connection:
        connection.execute(text("DROP TABLE valuation_snapshots_staging_v2"))
        connection.execute(text("DROP TABLE stock_industry_snapshots"))
    response = client.get("/api/dashboard/four-boards?refresh=true")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["meta"]["dataStatus"] == "partial"
    assert data["meta"]["valuationAsOf"] is None
    assert data["valuationAndActivity"]["highestPEBoard"] == "暂不可用"
    assert any("估值" in warning for warning in data["dataQuality"]["warnings"])


def test_four_boards_schema_contains_four_boards(client):
    response = client.get("/api/dashboard/four-boards")
    data = response.json()
    assert data["meta"]["priceAsOf"] == PRICE_DAY_TODAY.isoformat()
    assert data["meta"]["dataStatus"] in {"ready", "partial"}
    assert len(data["boards"]) == 4
    assert [item["boardKey"] for item in data["boards"]] == ["sh_main", "sz_main", "star", "chinext"]
    assert set(data["priorityByBoard"].keys()) == {"sh_main", "sz_main", "star", "chinext"}
    assert "marketTemperatureScore" in data["comparison"]["marketTemperature"]
    assert "highestPEBoard" in data["valuationAndActivity"]


# ============ 涨跌结构：使用上一有效 close，非 close>open ============

def test_market_breadth_uses_previous_valid_close(client):
    """600001 prev=10.00/close=11.00(涨), 000001 prev=20.00/close=19.00(跌),
    688001 prev=30.00/close=30.00(平), 300001 无前收(无数据)。"""
    data = client.get("/api/dashboard/four-boards").json()
    breadth = data["marketBreadth"]
    assert breadth["upCount"] == EXPECTED_BREADTH["upCount"]
    assert breadth["downCount"] == EXPECTED_BREADTH["downCount"]
    assert breadth["flatCount"] == EXPECTED_BREADTH["flatCount"]
    assert breadth["noDataCount"] == EXPECTED_BREADTH["noDataCount"]
    assert breadth["totalCount"] == 4


def test_breadth_not_uses_close_gt_open(client):
    """600001 open=11.50/close=11.00（收阴，按 close>open 应判跌），
    但相对前收 10.00 仍涨 +10%。断言它计入上涨而非下跌，证明口径是 prev_close 而非 close>open。"""
    data = client.get("/api/dashboard/four-boards").json()
    sh_main = next(item for item in data["boards"] if item["boardKey"] == "sh_main")
    # sh_main 只有 600001 一只，且它应计入上涨
    assert sh_main["upCount"] == 1
    assert sh_main["downCount"] == 0


# ============ 涨跌数字勾稽 ============

def test_four_boards_counts_reconcile(client):
    data = client.get("/api/dashboard/four-boards").json()
    breadth = data["marketBreadth"]
    assert breadth["upCount"] + breadth["downCount"] + breadth["flatCount"] + breadth["noDataCount"] == breadth["totalCount"]
    # 每板块 stockCount 应能勾稽
    per_board = {item["boardKey"]: item["stockCount"] for item in data["boards"]}
    assert sum(per_board.values()) == breadth["totalCount"]
    # 每板块的 up/down/flat/noData 加总也应等于该板块 stockCount
    for board in data["boards"]:
        assert board["upCount"] + board["downCount"] + board["flatCount"] + board["noDataCount"] == board["stockCount"]


# ============ 估值来自 staging，不来自 daily_prices ============

def test_valuation_comes_from_staging(client):
    """PE/PB 来自 valuation_snapshots_staging_v2，daily_prices 没有 pe/pb 字段（模型已确认）。
    断言每板块 PE 中位数与 staging 灌入值一致，证明不回退到其他来源。"""
    data = client.get("/api/dashboard/four-boards").json()
    pe_by_board = {item["boardKey"]: item["peMedian"] for item in data["boards"]}
    assert pe_by_board["sh_main"] == EXPECTED_PE_BY_BOARD["sh_main"]
    assert pe_by_board["sz_main"] == EXPECTED_PE_BY_BOARD["sz_main"]
    assert pe_by_board["star"] == EXPECTED_PE_BY_BOARD["star"]
    # chinext 无估值样本，应为 None
    assert pe_by_board["chinext"] == EXPECTED_PE_BY_BOARD["chinext"]
    # valuationAsOf 应来自 staging 的 MAX(trade_date)
    assert data["meta"]["valuationAsOf"] == PRICE_DAY_TODAY.isoformat()


# ============ demo 评分被排除 ============

def test_demo_scores_are_excluded(client):
    """灌入了一条 quick_seed_demo 的 99 分 BUY 评分（应被 service 排除），
    sh_main 的 top priority 应仍是 real_calculated 的 600001（88 分）。"""
    data = client.get("/api/dashboard/four-boards").json()
    sh_priority = data["priorityByBoard"]["sh_main"]
    assert len(sh_priority) >= 1
    assert sh_priority[0]["symbol"] == EXPECTED_TOP_PRIORITY_SH_MAIN_SYMBOL
    # demo 评分灌的是 99 分，若被错误计入，sh_priority[0] 的 score 会是 99 而非 88
    assert sh_priority[0]["score"] == 88


# ============ 生产数据库隔离 ============

def test_uses_tmp_path_not_production_db(tmp_path):
    """断言测试数据库就在 pytest tmp_path 下，生产 stock_agent.db 不被读写。"""
    engine = build_test_engine(tmp_path)
    try:
        # SQLite 的 database URL 含 tmp_path
        db_url = str(engine.url)
        assert "stock_agent.db" not in db_url
        assert str(tmp_path) in db_url or ":memory:" in db_url
        # 关键表都建出来了
        tables = inspect(engine).get_table_names()
        assert "daily_prices" in tables
        assert "stocks" in tables
        assert "valuation_snapshots_staging_v2" in tables
        assert "stock_industry_snapshots" in tables
    finally:
        engine.dispose()
