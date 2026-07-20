"""Dashboard 数据契约完整性测试。

覆盖：
1. sourceStatus.source 不等于 candidate_pool
2. sourceStatus.scope 可以等于 candidate_pool/risk_observation
3. score=null 时 missingFields 包含 score
4. priorityFocus 全部有 score
5. risk_observation_samples 必须有真实信号
6. losers 不出现正收益，gainers 不出现负收益
"""
from __future__ import annotations
import os
import sys

import pytest

# 确保 backend 在 path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("DEBUG", "false")

from app.db.session import SessionLocal  # noqa: E402
from app.services.dashboard_cockpit import build_cockpit_data  # noqa: E402


@pytest.fixture(scope="module")
def cockpit_data():
    db = SessionLocal()
    try:
        data = build_cockpit_data(db)
    finally:
        db.close()
    return data


def test_priority_focus_has_source_status(cockpit_data):
    """priorityFocus 每条都有 sourceStatus，不为 null。"""
    pf = cockpit_data.get("priorityFocus", [])
    assert len(pf) > 0, "priorityFocus 不应为空"
    for item in pf:
        ss = item.get("sourceStatus")
        assert ss is not None, f"{item.get('symbol')}: sourceStatus 为 null"
        assert ss.get("source") != "candidate_pool", f"{item.get('symbol')}: source=candidate_pool（应放 scope）"


def test_priority_focus_scope_is_candidate_pool(cockpit_data):
    """priorityFocus scope 应为 candidate_pool。"""
    for item in cockpit_data.get("priorityFocus", []):
        ss = item["sourceStatus"]
        assert ss.get("scope") == "candidate_pool", f"{item.get('symbol')}: scope={ss.get('scope')}"


def test_priority_focus_all_have_score(cockpit_data):
    """priorityFocus 全部有 score（真实评分样本）。"""
    for item in cockpit_data.get("priorityFocus", []):
        assert item.get("score") is not None, f"{item.get('symbol')}: score=null"


def test_risk_samples_source_status(cockpit_data):
    """risk_observation_samples 每条有 sourceStatus，source 非 candidate_pool。"""
    ros = cockpit_data.get("sampleObservation", {}).get("risk_observation_samples", [])
    for item in ros:
        ss = item.get("sourceStatus")
        assert ss is not None, f"{item.get('symbol')}: sourceStatus null"
        assert ss.get("source") != "candidate_pool", f"{item.get('symbol')}: source=candidate_pool"


def test_risk_samples_scope_is_risk_observation(cockpit_data):
    """risk_observation_samples scope 应为 risk_observation。"""
    ros = cockpit_data.get("sampleObservation", {}).get("risk_observation_samples", [])
    for item in ros:
        ss = item["sourceStatus"]
        assert ss.get("scope") == "risk_observation", f"{item.get('symbol')}: scope={ss.get('scope')}"


def test_score_null_marked_in_missing_fields(cockpit_data):
    """score=null 时 missingFields 必须包含 score。"""
    ros = cockpit_data.get("sampleObservation", {}).get("risk_observation_samples", [])
    for item in ros:
        if item.get("score") is None:
            ss = item["sourceStatus"]
            assert "score" in (ss.get("missingFields") or []), f"{item.get('symbol')}: score=null 但 missingFields 未含 score"


def test_losers_no_positive_return(cockpit_data):
    """losers3d/losers5d 不允许出现正收益。"""
    sr = cockpit_data.get("shortRankings", {})
    for key in ("losers3d", "losers5d"):
        for item in sr.get(key, []) or []:
            assert item["changePct"] < 0, f"{key} 出现非负收益 {item.get('symbol')}: {item['changePct']}"


def test_gainers_no_negative_return(cockpit_data):
    """gainers3d/gainers5d 不允许出现负收益。"""
    sr = cockpit_data.get("shortRankings", {})
    for key in ("gainers3d", "gainers5d"):
        for item in sr.get(key, []) or []:
            assert item["changePct"] > 0, f"{key} 出现非正收益 {item.get('symbol')}: {item['changePct']}"


def test_rankings_have_window_fields(cockpit_data):
    """涨跌榜项含 window/startDate/endDate 字段。"""
    sr = cockpit_data.get("shortRankings", {})
    for key in ("gainers3d", "losers3d", "gainers5d", "losers5d"):
        for item in sr.get(key, []) or []:
            assert "window" in item, f"{key} 缺 window"
            assert "startDate" in item, f"{key} 缺 startDate"
            assert "endDate" in item, f"{key} 缺 endDate"


def test_concepts_always_array(cockpit_data):
    """concepts 始终为数组。"""
    for item in cockpit_data.get("priorityFocus", []):
        assert isinstance(item.get("concepts"), list), f"{item.get('symbol')}: concepts 非数组"
    ros = cockpit_data.get("sampleObservation", {}).get("risk_observation_samples", [])
    for item in ros:
        assert isinstance(item.get("concepts"), list), f"{item.get('symbol')}: concepts 非数组"


def test_reason_fields_present(cockpit_data):
    """observationReason/riskReminder/reasonSource 字段存在（允许 null）。"""
    for item in cockpit_data.get("priorityFocus", []):
        assert "observationReason" in item, f"{item.get('symbol')}: 缺 observationReason"
        assert "riskReminder" in item, f"{item.get('symbol')}: 缺 riskReminder"
        assert "reasonSource" in item, f"{item.get('symbol')}: 缺 reasonSource"


# ── 任务 4：reason/risk 结构化与白名单校验 ──
REASON_SOURCE_WHITELIST = {
    "stock_score_reason_summary",
    "derived_from_reason_summary",
    "derived_from_score_signal",
    "data_incomplete",
    "fallback_empty",
}
INVESTMENT_RISK_WORDS = ["买入", "卖出", "目标价", "止损", "投资建议", "推荐", "加仓"]
ENGLISH_ENUMS = ["BUY", "SELL", "ADD", "WATCH", "REDUCE", "DATA_INSUFFICIENT"]


def test_priority_focus_observation_reason_not_empty(cockpit_data):
    """priorityFocus 每条 observationReason 不为空。"""
    for item in cockpit_data.get("priorityFocus", []):
        r = item.get("observationReason")
        assert r and r.strip(), f"{item.get('symbol')}: observationReason 为空"


def test_priority_focus_risk_reminder_present(cockpit_data):
    """priorityFocus 每条有 riskReminder 或 reasonSource=data_incomplete。"""
    for item in cockpit_data.get("priorityFocus", []):
        r = item.get("riskReminder")
        src = item.get("reasonSource", "")
        assert (r and r.strip()) or src == "data_incomplete", \
            f"{item.get('symbol')}: riskReminder 空且 reasonSource={src}"


def test_risk_samples_observation_reason_not_empty(cockpit_data):
    """risk_observation_samples 每条 observationReason 不为空。"""
    ros = cockpit_data.get("sampleObservation", {}).get("risk_observation_samples", [])
    for item in ros:
        r = item.get("observationReason")
        assert r and r.strip(), f"{item.get('symbol')}: observationReason 为空"


def test_risk_samples_risk_reminder_present(cockpit_data):
    """risk_observation_samples 每条有 riskReminder 或 missingFields 明确。"""
    ros = cockpit_data.get("sampleObservation", {}).get("risk_observation_samples", [])
    for item in ros:
        r = item.get("riskReminder")
        ss = item.get("sourceStatus", {})
        missing = ss.get("missingFields") or []
        src = item.get("reasonSource", "")
        assert (r and r.strip()) or src == "data_incomplete" or "riskReminder" in missing, \
            f"{item.get('symbol')}: riskReminder 空且无明确 missingFields"


def test_reason_source_whitelist(cockpit_data):
    """reasonSource 只能是白名单值。"""
    for item in cockpit_data.get("priorityFocus", []):
        src = item.get("reasonSource", "")
        assert src in REASON_SOURCE_WHITELIST, f"{item.get('symbol')}: reasonSource={src} 不在白名单"
    ros = cockpit_data.get("sampleObservation", {}).get("risk_observation_samples", [])
    for item in ros:
        src = item.get("reasonSource", "")
        assert src in REASON_SOURCE_WHITELIST, f"{item.get('symbol')}: reasonSource={src} 不在白名单"


def test_reason_no_garbled_chars(cockpit_data):
    """用户可见 reason 不包含乱码（U+FFFD 或大量拉丁补充字符）。"""
    SUSPICIOUS = set("Ãæäåçèéêëìíîïðñòóôõöøùúûüýþÿ")
    all_items = list(cockpit_data.get("priorityFocus", []))
    all_items += cockpit_data.get("sampleObservation", {}).get("risk_observation_samples", [])
    for item in all_items:
        for field in ("observationReason", "riskReminder"):
            text = item.get(field) or ""
            assert "\ufffd" not in text, f"{item.get('symbol')}: {field} 含 U+FFFD"
            sus = sum(1 for ch in text if ch in SUSPICIOUS)
            assert sus < 3, f"{item.get('symbol')}: {field} 疑似乱码({sus}个拉丁字符)"


def test_reason_no_english_enum(cockpit_data):
    """用户可见 reason 不包含 BUY/SELL/ADD 等英文枚举。"""
    all_items = list(cockpit_data.get("priorityFocus", []))
    all_items += cockpit_data.get("sampleObservation", {}).get("risk_observation_samples", [])
    for item in all_items:
        for field in ("observationReason", "riskReminder"):
            text = (item.get(field) or "").upper()
            for enum in ENGLISH_ENUMS:
                assert enum not in text, f"{item.get('symbol')}: {field} 含英文枚举 {enum}"


def test_reason_no_investment_risk_words(cockpit_data):
    """用户可见 reason 不包含投顾风险词。"""
    all_items = list(cockpit_data.get("priorityFocus", []))
    all_items += cockpit_data.get("sampleObservation", {}).get("risk_observation_samples", [])
    for item in all_items:
        for field in ("observationReason", "riskReminder"):
            text = item.get(field) or ""
            for w in INVESTMENT_RISK_WORDS:
                assert w not in text, f"{item.get('symbol')}: {field} 含风险词 {w}"
