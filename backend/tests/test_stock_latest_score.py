"""个股最新评分闭环测试。

验证：
- 返回最新 real_calculated 记录
- demo 记录不能覆盖真实记录
- 无真实评分时返回 unavailable=true（不用 0 代替缺失子分）
- symbol 不存在返回 404
- 列表与详情批次一致（同一 score_date）
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.models.stock import Stock
from app.models.stock_score import StockScore
from app.services.data_credibility import REAL_SCORE_SOURCE, DEMO_SCORE_SOURCE
from tests.test_api_smoke import _build_client, _login, _db_session_from_client

@pytest.fixture
def client():
    return _build_client()


@pytest.fixture
def viewer_token(client: TestClient):
    return _login(client, "viewer", "ViewerPass123")


@pytest.fixture
def db(client: TestClient):
    result = _db_session_from_client(client)
    return result[0] if isinstance(result, tuple) else result


def test_returns_latest_real_calculated(client: TestClient, viewer_token: str, db):
    """应返回最新 real_calculated 评分，而非 demo。"""
    # 先确认数据库里至少有一只真实评分的股票
    score = db.query(StockScore).filter(StockScore.score_source == REAL_SCORE_SOURCE).order_by(StockScore.score_date.desc()).first()
    if not score:
        pytest.skip("数据库无真实评分，跳过")
    stock = db.query(Stock).filter(Stock.id == score.stock_id).first()
    resp = client.get(f"/api/stocks/{stock.symbol}/latest-score", headers={"Authorization": f"Bearer {viewer_token}"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["symbol"] == stock.symbol
    assert body["unavailable"] is False
    assert body["score_source"] == REAL_SCORE_SOURCE
    # 应是最新批次的日期
    latest_date = max(
        s.score_date for s in db.query(StockScore).filter(StockScore.stock_id == stock.id, StockScore.score_source == REAL_SCORE_SOURCE).all()
    )
    assert body["score_date"] == str(latest_date)


def test_demo_does_not_override_real(client: TestClient, viewer_token: str, db):
    """若同一股票有 demo 和 real，应返回 real 而非 demo。"""
    # 找一只同时有 demo 和 real 的股票
    real_scores = db.query(StockScore).filter(StockScore.score_source == REAL_SCORE_SOURCE).all()
    demo_scores = db.query(StockScore).filter(StockScore.score_source == DEMO_SCORE_SOURCE).all()
    real_stock_ids = {s.stock_id for s in real_scores}
    demo_stock_ids = {s.stock_id for s in demo_scores}
    overlap = real_stock_ids & demo_stock_ids
    if not overlap:
        pytest.skip("无 demo+real 同股样本，跳过")
    stock_id = next(iter(overlap))
    from app.models.stock import Stock
    stock = db.query(Stock).filter(Stock.id == stock_id).first()
    resp = client.get(f"/api/stocks/{stock.symbol}/latest-score", headers={"Authorization": f"Bearer {viewer_token}"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["score_source"] == REAL_SCORE_SOURCE, "demo 不应覆盖 real"


def test_no_score_returns_unavailable(client: TestClient, viewer_token: str, db):
    """无真实评分时返回 unavailable=true，不返回 0 代替。"""
    from app.models.stock import Stock
    # 找一只没有真实评分的股票
    scored_ids = {s.stock_id for s in db.query(StockScore).filter(StockScore.score_source == REAL_SCORE_SOURCE).all()}
    no_score = db.query(Stock).filter(Stock.status != "DELETED").filter(~Stock.id.in_(scored_ids) if scored_ids else True).first()
    if not no_score:
        pytest.skip("所有股票都有评分，跳过")
    resp = client.get(f"/api/stocks/{no_score.symbol}/latest-score", headers={"Authorization": f"Bearer {viewer_token}"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["unavailable"] is True
    # 不应用 0 代替缺失子分
    assert "total_score" not in body or body.get("total_score") is None


def test_unknown_symbol_returns_404(client: TestClient, viewer_token: str):
    resp = client.get("/api/stocks/NOTEXIST999/latest-score", headers={"Authorization": f"Bearer {viewer_token}"})
    assert resp.status_code == 404


def test_list_and_detail_batch_consistent(client: TestClient, viewer_token: str):
    """列表与详情应使用同一最新批次。"""
    list_body = client.get("/api/stocks", params={"page": 1, "page_size": 5}, headers={"Authorization": f"Bearer {viewer_token}"})
    assert list_body.status_code == 200
    list_data = list_body.json()
    list_batch = list_data.get("batch_date")
    if not list_data["items"]:
        pytest.skip("列表无数据")
    symbol = list_data["items"][0]["symbol"]
    detail = client.get(f"/api/stocks/{symbol}/latest-score", headers={"Authorization": f"Bearer {viewer_token}"})
    assert detail.status_code == 200
    detail_data = detail.json()
    if detail_data.get("unavailable"):
        pytest.skip("该股票无真实评分")
    # 列表 batch_date 应与详情 score_date 同批次
    assert detail_data["score_date"] == list_batch, "列表与详情批次不一致"
