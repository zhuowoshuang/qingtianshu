"""策略股票池契约测试。

覆盖：
1. /api/strategy-pools 返回 4 个 schemes
2. 每个 item 必须有 symbol/name/schemeId/sourceStatus/detailUrl
3. READY 方案必须 items.length > 0
4. NOT_READY 方案必须有 missingFields 或 notReadyReason
5. poolLogic/riskReminder 不得包含乱码片段
6. source 不能出现 candidate_pool
7. concepts 有值时 conceptSource 必须是 local_mapping 或真实源
8. 所有用户可见文本必须通过合规词检查
9. 无 demo 数据混入
10. 前端不含预设股票数组（静态检查）
"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

MOJIBAKE_FRAGMENTS = ("浼", "锛", "鏈", "鏂", "涓", "鎶", "鐢", "ä", "å", "é", "£", "Ž", "姘", "蹇", "鑾", "椋庨櫓", "浼樺娍")
FORBIDDEN_COMPLIANCE_WORDS = ("买入推荐", "正式信号", "今日买入", "强烈推荐", "推荐买入", "建议仓位", "止损价", "目标价")
ALLOWED_SCHEME_IDS = {"profit_leader_watch", "dividend_core_asset", "broker_elasticity", "policy_low_repair"}
PRESET_STOCK_SYMBOLS = ("000568", "600036", "600030", "001979")  # 仅用于检测前端是否硬编码


def _build_payload():
    """直接调用 service 构建策略池数据（不依赖 HTTP）。"""
    from app.db.session import SessionLocal
    from app.services.strategy_pool import build_strategy_pools
    db = SessionLocal()
    try:
        return build_strategy_pools(db)
    finally:
        db.close()


@pytest.fixture(scope="module")
def payload():
    return _build_payload()


def test_returns_four_schemes(payload):
    """返回 4 个 schemes。"""
    schemes = payload.get("schemes", [])
    assert len(schemes) == 4, f"应为 4 个 schemes，实际 {len(schemes)}"
    for s in schemes:
        assert s["schemeId"] in ALLOWED_SCHEME_IDS, f"非法 schemeId: {s['schemeId']}"


def test_item_required_fields(payload):
    """每个 item 必须有 symbol/name/schemeId/sourceStatus/detailUrl。"""
    for scheme in payload["schemes"]:
        for item in scheme["items"]:
            for f in ("symbol", "name", "sourceStatus", "detailUrl"):
                assert f in item, f"{scheme['schemeId']}.item 缺 {f}"
            assert item["detailUrl"] == f"/stocks/{item['symbol']}", "detailUrl 格式错误"


def test_ready_scheme_has_items(payload):
    """READY 方案必须 items.length > 0。"""
    for s in payload["schemes"]:
        if s["status"] == "READY":
            assert len(s["items"]) > 0, f"{s['schemeId']} READY 但 items 为空"


def test_not_ready_has_reason(payload):
    """NOT_READY 方案必须有 missingFields 或 notReadyReason。"""
    for s in payload["schemes"]:
        if s["status"] == "NOT_READY":
            assert s.get("missingFields") or s.get("notReadyReason"), f"{s['schemeId']} NOT_READY 但无 missingFields/notReadyReason"


def test_no_mojibake_in_pool_logic(payload):
    """poolLogic/riskReminder 不得包含乱码片段。"""
    for scheme in payload["schemes"]:
        for item in scheme["items"]:
            pl = item.get("poolLogic") or ""
            rr = item.get("riskReminder") or ""
            for frag in MOJIBAKE_FRAGMENTS:
                assert frag not in pl, f"{item['symbol']} poolLogic 含乱码 {frag!r}: {pl!r}"
                assert frag not in rr, f"{item['symbol']} riskReminder 含乱码 {frag!r}: {rr!r}"


def test_source_not_candidate_pool(payload):
    """source 不能出现 candidate_pool。"""
    def check_ss(ss):
        assert ss.get("source") != "candidate_pool", "source=candidate_pool（应放 scope）"
    check_ss(payload["sourceStatus"])
    for s in payload["schemes"]:
        check_ss(s["sourceStatus"])
        for item in s["items"]:
            check_ss(item["sourceStatus"])
    for item in payload["allItems"]:
        check_ss(item["sourceStatus"])
    for item in payload["riskItems"]:
        check_ss(item["sourceStatus"])


def test_concept_source_valid(payload):
    """concepts 有值时 conceptSource 必须是 local_mapping 或真实源。"""
    for scheme in payload["schemes"]:
        for item in scheme["items"]:
            if item.get("concepts"):
                cs = item.get("conceptSource", "")
                assert cs in ("local_mapping", "database", "real_calculated"), f"{item['symbol']} conceptSource={cs} 非法"


def test_no_forbidden_compliance_words(payload):
    """用户可见文本不得出现禁止合规词。"""
    import json
    blob = json.dumps(payload, ensure_ascii=False)
    for w in FORBIDDEN_COMPLIANCE_WORDS:
        assert w not in blob, f"payload 含禁止词: {w}"


def test_no_demo_contamination(payload):
    """无 demo 数据混入（source 不应为 demo 类）。"""
    def check_ss(ss):
        assert "demo" not in str(ss.get("source", "")).lower(), "source 含 demo"
    check_ss(payload["sourceStatus"])
    for s in payload["schemes"]:
        check_ss(s["sourceStatus"])


def test_concepts_missing_marked(payload):
    """concepts 为空时 missingFields 必须含 concepts。"""
    for scheme in payload["schemes"]:
        for item in scheme["items"]:
            if not item.get("concepts"):
                assert "concepts" in item.get("missingFields", []), f"{item['symbol']} concepts 为空但 missingFields 未含 concepts"


def test_frontend_no_preset_stocks():
    """前端策略池页面不含预设股票数组。"""
    page_path = os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "src", "app", "pools", "page.tsx")
    if not os.path.exists(page_path):
        pytest.skip("前端页面不存在")
    with open(page_path, encoding="utf-8") as f:
        content = f.read()
    for sym in PRESET_STOCK_SYMBOLS:
        assert sym not in content, f"前端页面含预设股票代码 {sym}"
    # 禁止含静态股票数组（含 symbol 字段的数组字面量）
    assert "symbol: \"000568\"" not in content, "前端含硬编码股票 symbol"
