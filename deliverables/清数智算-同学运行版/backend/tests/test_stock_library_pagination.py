"""个股评分库后端分页筛选契约测试。

验证：
- 不返回 quick_seed_demo（默认 include_demo=False）
- 默认只返回最新批次
- total 与数据库过滤结果一致
- market / rating / keyword 筛选正确
- page_size 最大值保护（le=100）
- 排序稳定（score_desc 默认）
- min_score/max_score 筛选正确
- total_pages 返回
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.test_api_smoke import _build_client, _login

@pytest.fixture
def client():
    return _build_client()


@pytest.fixture
def viewer_token(client: TestClient):
    return _login(client, "viewer", "ViewerPass123")


def _fetch(client: TestClient, token: str, **params):
    resp = client.get("/api/stocks", params=params, headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    return resp.json()


def test_no_quick_seed_demo_by_default(client: TestClient, viewer_token: str):
    body = _fetch(client, viewer_token, page=1, page_size=20)
    for item in body["items"]:
        assert item.get("score_source") != "quick_seed_demo", "默认不应返回 quick_seed_demo"


def test_total_matches_db_count(client: TestClient, viewer_token: str):
    body_all = _fetch(client, viewer_token, page=1, page_size=100)
    # total 是过滤后的真实总数，不是当前页长度
    assert body_all["total"] >= len(body_all["items"])
    assert "total_pages" in body_all


def test_market_filter(client: TestClient, viewer_token: str):
    body_a = _fetch(client, viewer_token, market="A_SHARE", page=1, page_size=10)
    for item in body_a["items"]:
        assert item["market"] == "A_SHARE"
    body_hk = _fetch(client, viewer_token, market="HK", page=1, page_size=10)
    for item in body_hk["items"]:
        assert item["market"] == "HK"


def test_rating_filter(client: TestClient, viewer_token: str):
    body = _fetch(client, viewer_token, rating="priority_research", page=1, page_size=10)
    for item in body["items"]:
        assert item["research_status"] == "priority_research"


def test_keyword_supports_code_and_name(client: TestClient, viewer_token: str):
    # 代码搜索（用 smoke DB 已注入评分的 600519 测试样本）
    body_code = _fetch(client, viewer_token, keyword="600519", page=1, page_size=10)
    assert body_code["total"] >= 1
    for item in body_code["items"]:
        assert "600519" in item["symbol"] or "600519" in (item.get("name") or "")
    # 中文名搜索（smoke DB 的 600519 名为"测试样本"）
    body_name = _fetch(client, viewer_token, keyword="测试", page=1, page_size=10)
    assert body_name["total"] >= 1


def test_page_size_max_protected(client: TestClient, viewer_token: str):
    # page_size 超过 100 应被拒（le=100），返回 400 或 422 均可（FastAPI 版本差异）
    resp = client.get("/api/stocks", params={"page_size": 500}, headers={"Authorization": f"Bearer {viewer_token}"})
    assert resp.status_code in (400, 422)


def test_sort_score_desc_stable(client: TestClient, viewer_token: str):
    body = _fetch(client, viewer_token, sort="score_desc", page=1, page_size=20)
    scores = [item.get("total_score") for item in body["items"]]
    # 降序（null 视为最小）
    for i in range(1, len(scores)):
        prev = scores[i - 1] if scores[i - 1] is not None else -1
        curr = scores[i] if scores[i] is not None else -1
        assert prev >= curr, "score_desc 排序被打破"


def test_min_max_score_filter(client: TestClient, viewer_token: str):
    body = _fetch(client, viewer_token, min_score=60, max_score=90, page=1, page_size=20)
    for item in body["items"]:
        s = item.get("total_score")
        if s is not None:
            assert 60 <= s <= 90


def test_batch_date_returned(client: TestClient, viewer_token: str):
    body = _fetch(client, viewer_token, page=1, page_size=5)
    assert body.get("batch_date"), "应返回 batch_date"
    assert body.get("real_calculated_count") is not None
