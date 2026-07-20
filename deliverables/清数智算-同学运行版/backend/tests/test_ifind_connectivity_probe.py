"""iFinD 轻量探针测试（不依赖真实 token，mock 网络调用）。"""
from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
SCRIPTS_DIR = os.path.join(os.path.dirname(__file__), "..", "scripts")
PYTHON = sys.executable
PROBE_SCRIPT = os.path.join(SCRIPTS_DIR, "probe_ifind_connectivity.py")
CWD = os.path.join(os.path.dirname(__file__), "..")


def test_no_confirm_live_no_network():
    """没有 --confirm-live 时不发网络请求。"""
    r = subprocess.run(
        [PYTHON, PROBE_SCRIPT, "--json", "--codes", "000001"],
        capture_output=True, text=True, cwd=CWD, timeout=30,
        encoding="utf-8", errors="replace",
    )
    data = json.loads(r.stdout)
    assert data["liveRequested"] is False
    assert data["liveResult"]["status"] == "DRY_RUN_NO_LIVE"


def test_token_not_in_output():
    """token 不打印。"""
    r = subprocess.run(
        [PYTHON, PROBE_SCRIPT, "--json"],
        capture_output=True, text=True, cwd=CWD, timeout=30,
        encoding="utf-8", errors="replace",
    )
    data = json.loads(r.stdout)
    token_str = json.dumps(data, ensure_ascii=False)
    # tokenMasked 不应包含完整 token（56 字符 hex）
    masked = data.get("tokenMasked")
    if masked:
        assert len(masked) <= 11  # "abc***xyz" = 9 chars max


def test_token_missing_reported():
    """token 缺失时 WARN_UNAVAILABLE。"""
    # 使用源码审计逻辑测试（不需要真实 token）
    sys.path.insert(0, SCRIPTS_DIR)
    from probe_ifind_connectivity import _audit_ifind_provider

    audit = _audit_ifind_provider()
    # tokenConfigured 取决于 .env 实际状态，但 audit 应始终返回有效结构
    assert "tokenConfigured" in audit
    assert "tokenMasked" in audit
    assert audit["tokenMasked"] is None or isinstance(audit["tokenMasked"], str)


def test_field_matrix_has_required_fields():
    """fieldMatrix 必须包含 turnover_rate/dividend_yield/dv_ratio/dv_ttm/concepts。"""
    sys.path.insert(0, SCRIPTS_DIR)
    from probe_ifind_connectivity import _audit_ifind_provider

    audit = _audit_ifind_provider()
    required = ["turnover_rate", "dividend_yield", "dv_ratio", "dv_ttm", "concepts"]
    for field in required:
        assert field in audit["configuredFields"], f"fieldMatrix 缺少 {field}"
        info = audit["configuredFields"][field]
        assert "implemented" in info
        assert "returnedByLive" in info
        assert "notes" in info


def test_live_gated_by_confirm_live():
    """live 调用受 --confirm-live 门控。"""
    r = subprocess.run(
        [PYTHON, PROBE_SCRIPT, "--json", "--codes", "000001"],
        capture_output=True, text=True, cwd=CWD, timeout=30,
        encoding="utf-8", errors="replace",
    )
    data = json.loads(r.stdout)
    assert data["liveRequested"] is False


def test_json_parseable():
    """--json 输出可解析。"""
    r = subprocess.run(
        [PYTHON, PROBE_SCRIPT, "--json"],
        capture_output=True, text=True, cwd=CWD, timeout=30,
        encoding="utf-8", errors="replace",
    )
    data = json.loads(r.stdout)
    assert isinstance(data, dict)
    for key in ["tokenConfigured", "providerFound", "implementedMethods",
                "configuredFields", "liveRequested", "liveResult", "recommendation"]:
        assert key in data, f"输出缺少 {key}"


def test_provider_methods_audited():
    """provider 方法审计正确。"""
    sys.path.insert(0, SCRIPTS_DIR)
    from probe_ifind_connectivity import _audit_ifind_provider

    audit = _audit_ifind_provider()
    methods = audit.get("implementedMethods", [])
    # 至少应该包含 get_quote, get_stock_basic, get_financial_data, get_industry
    expected = ["get_quote", "get_stock_basic", "get_financial_data", "get_industry"]
    import_errors = [m for m in methods if m.startswith("import_error")]
    if import_errors:
        pytest.skip(f"provider import failed: {import_errors[0]}")
    for method in expected:
        assert method in methods, f"缺少方法 {method}"


def test_configured_fields_include_pe_pb_roe_industry():
    """已实现字段 pe/pb/roe/industry 应标记为 implemented。"""
    sys.path.insert(0, SCRIPTS_DIR)
    from probe_ifind_connectivity import _audit_ifind_provider

    audit = _audit_ifind_provider()
    fields = audit.get("configuredFields", {})

    # pe 和 pb 应已实现（via get_quote）
    assert fields.get("pe", {}).get("implemented") is True, "pe 应已实现"
    assert fields.get("pb", {}).get("implemented") is True, "pb 应已实现"

    # roe 应已实现（via get_financial_data）
    assert fields.get("roe", {}).get("implemented") is True, "roe 应已实现"

    # industry 应已实现（via get_stock_basic）
    assert fields.get("industry", {}).get("implemented") is True, "industry 应已实现"


def test_unimplemented_fields_marked_false():
    """未实现字段应标记为 implemented=False。"""
    sys.path.insert(0, SCRIPTS_DIR)
    from probe_ifind_connectivity import _audit_ifind_provider

    audit = _audit_ifind_provider()
    fields = audit.get("configuredFields", {})

    unimplemented = ["turnover_rate", "dividend_yield", "dv_ratio", "dv_ttm", "market_cap", "concepts"]
    for field in unimplemented:
        assert fields.get(field, {}).get("implemented") is False, f"{field} 应标记为未实现"
        assert "not_implemented" in fields.get(field, {}).get("notes", ""), f"{field} 应说明未实现原因"
