"""测试 Dashboard demo 隔离：默认响应不含 demo，include_demo=true 有标注。"""
from __future__ import annotations
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_cockpit_default_no_demo_entry():
    """默认请求（include_demo=false）不得包含 demo_entry"""
    resp = client.get("/api/dashboard/cockpit")
    assert resp.status_code == 200
    body = resp.json()
    assert "demo_entry" not in body, "默认响应不应包含 demo_entry"


def test_cockpit_include_demo_has_labeling():
    """include_demo=true 时必须有 demo_entry 和标注字段"""
    resp = client.get("/api/dashboard/cockpit?include_demo=true")
    assert resp.status_code == 200
    body = resp.json()
    assert "demo_entry" in body
    entry = body["demo_entry"]
    assert entry.get("isDemo") is True
    assert entry.get("dataBoundary") == "demo"
    assert "demoDisclaimer" in entry


def test_cockpit_default_no_quick_seed():
    """默认响应不得包含 quick_seed_demo"""
    resp = client.get("/api/dashboard/cockpit")
    body = resp.json()
    import json
    s = json.dumps(body, ensure_ascii=False)
    # summary 中的 demo_score_count 是计数字段，不算混入
    # 但不应有 quick_seed_demo 标识出现在数据项中
    assert "quick_seed_demo" not in s, "默认响应不应包含 quick_seed_demo"


def test_dashboard_default_no_demo_entry():
    """/api/dashboard 默认响应 dashboard_sections 不应包含 demo_entry"""
    resp = client.get("/api/dashboard")
    assert resp.status_code == 200
    body = resp.json()
    sections = body.get("dashboard_sections", {})
    assert "demo_entry" not in sections, "默认 dashboard_sections 不应包含 demo_entry"


def test_cockpit_cache_hit():
    """连续两次请求，第二次应命中缓存"""
    resp1 = client.get("/api/dashboard/cockpit")
    assert resp1.status_code == 200
    meta1 = resp1.json().get("meta", {})
    assert meta1.get("cacheHit") is False or meta1.get("cacheHit") is True

    resp2 = client.get("/api/dashboard/cockpit")
    assert resp2.status_code == 200
    meta2 = resp2.json().get("meta", {})
    assert meta2.get("cacheHit") is True, "第二次请求应命中缓存"
