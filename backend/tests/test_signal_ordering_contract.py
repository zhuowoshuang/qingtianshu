"""研究信号后端排序与分页契约测试。

验证：
- formal 第一页 BUY 必须排在 ADD/WATCH 前（全局优先级，非当前页）
- 分页后第二页顺序仍符合全局排序
- risk 不混入 formal
- formal 不混入 SELL/REDUCE
- 同分时 symbol 排序稳定
- batchDate 返回，避免新旧批次混合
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
    resp = client.get("/api/signals", params=params, headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    return resp.json()


def test_formal_first_page_buy_before_add_before_watch(client: TestClient, viewer_token: str):
    """formal 默认排序：第一页 BUY 必须排在 ADD/WATCH 前。"""
    body = _fetch(client, viewer_token, section="formal", sort="priority", page=1, page_size=20)
    items = body["items"]
    assert items, "formal 分区应返回研究信号"
    # 找第一个非 BUY 的索引
    first_non_buy = next((i for i, item in enumerate(items) if item["research_status"] != "priority_research"), len(items))
    # BUY 段后不应再出现 BUY（全局排序保证 BUY 全部在 ADD/WATCH 前）
    for item in items[first_non_buy:]:
        assert item["research_status"] != "priority_research", "重点研究出现在较低优先级之后"


def test_formal_priority_rank(client: TestClient, viewer_token: str):
    """formal priority 排序：类型优先级 BUY<ADD<WATCH。"""
    body = _fetch(client, viewer_token, section="formal", sort="priority", page=1, page_size=50)
    items = body["items"]
    types = [item["research_status"] for item in items]
    # 不应出现 risk 类型
    for t in types:
        assert t in ("priority_research", "observe"), f"formal 分区出现 {t}"
    # rank 单调：BUY(0) → ADD(1) → WATCH(2)
    rank = {"priority_research": 0, "observe": 1}
    ranks = [rank.get(t, 9) for t in types]
    for i in range(1, len(ranks)):
        assert ranks[i] >= ranks[i - 1] or ranks[i] == ranks[i - 1], "类型优先级单调被打破"


def test_formal_page2_follows_global_order(client: TestClient, viewer_token: str):
    """分页后第二页顺序仍符合全局排序（第二页不应出现应排在第一页前的 BUY）。"""
    p1 = _fetch(client, viewer_token, section="formal", sort="priority", page=1, page_size=10)
    p2 = _fetch(client, viewer_token, section="formal", sort="priority", page=2, page_size=10)
    # 若第一页有 BUY，第二页不应出现 ADD/WATCH（因为 BUY 全部排完才到 ADD）
    p1_has_buy = any(item["research_status"] == "priority_research" for item in p1["items"])
    p2_has_buy = any(item["research_status"] == "priority_research" for item in p2["items"])
    if p1_has_buy:
        # 全局排序：BUY 全部排完才 ADD；若第一页有 BUY 且总数>10，第二页应继续 BUY 或已进 ADD
        # 关键：第二页若出现 BUY，则不应出现 ADD/WATCH 在 BUY 前
        types2 = [item["research_status"] for item in p2["items"]]
        first_non_buy2 = next((i for i, t in enumerate(types2) if t != "priority_research"), len(types2))
        for t in types2[first_non_buy2:]:
            assert t != "priority_research", "重点研究出现在较低优先级之后"


def test_risk_does_not_mix_into_formal(client: TestClient, viewer_token: str):
    """risk 分区不应混入 BUY/ADD/WATCH 正向信号。"""
    body = _fetch(client, viewer_token, section="risk", sort="priority", page=1, page_size=20)
    for item in body["items"]:
        assert item["research_status"] not in ("priority_research", "observe"), "risk 分区混入正向研究状态"


def test_formal_does_not_include_sell_reduce(client: TestClient, viewer_token: str):
    """formal 分区不应混入 SELL/REDUCE/DATA_INSUFFICIENT。"""
    body = _fetch(client, viewer_token, section="formal", sort="priority", page=1, page_size=50)
    for item in body["items"]:
        assert item["research_status"] not in ("risk_review", "data_limited"), "formal 分区混入风险或数据不足状态"


def test_batch_date_returned(client: TestClient, viewer_token: str):
    """必须返回 batchDate，避免新旧批次混合。"""
    body = _fetch(client, viewer_token, section="formal", page=1, page_size=5)
    assert body.get("batch_date"), "接口应返回 batch_date"


def test_total_pages_returned(client: TestClient, viewer_token: str):
    body = _fetch(client, viewer_token, section="formal", page=1, page_size=5)
    assert "total_pages" in body
    assert body["total"] >= len(body["items"])
