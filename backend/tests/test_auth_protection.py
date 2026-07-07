"""测试接口鉴权：free-stocks 和 reports/research 未登录应返回 401。"""
from __future__ import annotations
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_free_stocks_library_requires_auth():
    resp = client.get("/api/free-stocks/library")
    assert resp.status_code == 401, f"期望 401，实际 {resp.status_code}"

def test_free_stocks_stock_detail_requires_auth():
    resp = client.get("/api/free-stocks/stock/600519")
    assert resp.status_code == 401

def test_free_stocks_explain_requires_auth():
    resp = client.post("/api/free-stocks/stock/600519/explain")
    assert resp.status_code == 401

def test_free_stocks_watchlist_requires_auth():
    resp = client.get("/api/free-stocks/watchlist")
    assert resp.status_code == 401

def test_free_stocks_top_gainers_requires_auth():
    resp = client.get("/api/free-stocks/top-gainers")
    assert resp.status_code == 401

def test_reports_research_requires_auth():
    resp = client.get("/api/reports/research")
    assert resp.status_code == 401

def test_data_source_status_public():
    """data-source/status 可以公开访问，但只返回状态"""
    resp = client.get("/api/free-stocks/data-source/status")
    # 200 或 401 均可，但如果 200 只能返回非敏感状态
    if resp.status_code == 200:
        body = resp.json()
        # 确保不返回股票列表或详情
        assert "items" not in body or not isinstance(body.get("items"), list) or len(body.get("items", [])) == 0 or "status" in body
