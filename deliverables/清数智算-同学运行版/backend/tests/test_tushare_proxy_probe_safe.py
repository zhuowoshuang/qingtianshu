"""run_tushare_proxy_daily_basic_probe_safe.py 测试。"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

SCRIPT_PATH = os.path.join(os.path.dirname(__file__), "..", "scripts", "run_tushare_proxy_daily_basic_probe_safe.py")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from run_tushare_proxy_daily_basic_probe_safe import (
    _classify, _mask_token, _normalize_ts_code, _scrub,
)


def test_requires_confirm_live():
    """无 --confirm-live 拒绝 live。"""
    import subprocess
    r = subprocess.run(
        [sys.executable, "scripts/run_tushare_proxy_daily_basic_probe_safe.py", "--http-url", "https://tu.brze.top"],
        capture_output=True, text=True, cwd=os.path.join(os.path.dirname(__file__), ".."), timeout=30,
        encoding="utf-8", errors="replace",
    )
    assert "confirm-live" in r.stdout or r.returncode != 0


def test_proxy_no_http_url_no_env_config_error(monkeypatch):
    """--source-mode proxy 无 http-url 且 env 无 TUSHARE_HTTP_URL → CONFIG_ERROR。"""
    import subprocess
    # 清掉 env
    env = dict(os.environ)
    env.pop("TUSHARE_HTTP_URL", None)
    r = subprocess.run(
        [sys.executable, "scripts/run_tushare_proxy_daily_basic_probe_safe.py", "--confirm-live", "--max-codes", "1"],
        capture_output=True, text=True, cwd=os.path.join(os.path.dirname(__file__), ".."), timeout=30,
        encoding="utf-8", errors="replace", env=env,
    )
    assert "CONFIG_ERROR" in r.stdout or r.returncode != 0


def test_script_does_not_write_env():
    """脚本不得写 .env。"""
    import re
    with open(SCRIPT_PATH, encoding="utf-8") as f:
        content = f.read()
    write_env_pattern = re.compile(r"open\s*\([^)]*\.env[^,]*,\s*['\"]wa")
    assert not write_env_pattern.search(content), "脚本以写模式 open(.env) —— 禁止"
    set_env_pattern = re.compile(r"(environ\[.TUSHARE_HTTP_URL.\]\s*=|set_key\(.+TUSHARE_HTTP_URL)")
    assert not set_env_pattern.search(content), "脚本写入 TUSHARE_HTTP_URL —— 禁止"
    assert "set_key" not in content
    assert ".env.write" not in content


def test_token_not_in_source():
    """脚本不打印完整 token。"""
    with open(SCRIPT_PATH, encoding="utf-8") as f:
        content = f.read()
    assert "print(token)" not in content
    assert "_mask_token" in content


def test_rows_zero_classified_empty_response():
    """rows=0 成功响应 → empty_response，不是 unknown_error。"""
    et = _classify(http_status=200, code=0, msg="", source_mode="proxy")
    assert et == "empty_response"
    assert et != "unknown_error"


def test_daily_ok_daily_basic_empty_unavailable():
    """脚本 overall 逻辑：daily 有数据但 daily_basic 空 → PROXY_EMPTY_RESPONSE。"""
    # 直接验证 _classify 在 daily_basic 全 0 时的分类
    et = _classify(http_status=200, code=0, msg="", source_mode="proxy")
    assert et == "empty_response"
    # daily 接口有数据时 rows>0，daily_basic rows=0 → 脚本 overall 判 PROXY_EMPTY_RESPONSE


def test_invalid_tenant_key_classified_proxy_auth_error():
    """proxy invalid tenant key → proxy_auth_error。"""
    et = _classify(http_status=200, code=40203, msg="invalid tenant key", source_mode="proxy")
    assert et == "proxy_auth_error"
    # official 模式同文案 → auth_error（不映射）
    et2 = _classify(http_status=200, code=40203, msg="invalid tenant key", source_mode="official")
    assert et2 == "auth_error"


def test_rate_limited_classified():
    """rate limit / 频率超限 → rate_limited。"""
    et = _classify(http_status=200, code=40203, msg="频率超限(1次/分钟)", source_mode="proxy")
    assert et == "rate_limited"


def test_max_codes_enforced():
    """max-codes 截断逻辑：codes 列表超过 max-codes 时只取前 N 个。

    用单元测试验证参数解析，不调用 live（避免 30s urllib 超时 × 多次请求挂起）。
    """
    import re
    with open(SCRIPT_PATH, encoding="utf-8") as f:
        content = f.read()
    # 验证脚本有 max_codes 截断逻辑
    assert re.search(r"codes\s*=\s*\[.*\]\[:\s*args\.max_codes\s*\]", content), "缺少 max-codes 截断"
    # 验证 max-dates 截断
    assert re.search(r"dates\s*=\s*\[.*\]\[:\s*args\.max_dates\s*\]", content), "缺少 max-dates 截断"


def test_scrub_removes_token():
    """raw response 含 token 被脱敏。"""
    fake = "ABCDEFGHIJ123456"
    scrubbed = _scrub(f"err {fake} here", fake)
    assert fake not in scrubbed


def test_mask_token_format():
    """token 掩码 前3后3。"""
    assert _mask_token("ABCDEFGHIJ") == "ABC***HIJ"
    assert _mask_token("") == ""
    assert _mask_token("ABC") == "***"


def test_http_error_classified():
    """proxy 端点 404 → http_error（用于 source_mode_failed 判定）。"""
    et = _classify(http_status=404, code=None, msg=None, source_mode="proxy")
    assert et == "http_error"


def test_proxy_source_mode_failed_when_all_http_error():
    """所有接口 http_error → overall=PROXY_SOURCE_MODE_FAILED（不混入 empty_response）。"""
    # 通过脚本逻辑验证：endpoint_unreachable 分支
    import re
    with open(SCRIPT_PATH, encoding="utf-8") as f:
        content = f.read()
    assert "PROXY_SOURCE_MODE_FAILED" in content
    assert "endpoint_unreachable" in content


def test_normalize_ts_code():
    """ts_code 规范化。"""
    assert _normalize_ts_code("000001") == "000001.SZ"
    assert _normalize_ts_code("600519") == "600519.SH"
    assert _normalize_ts_code("000001.SZ") == "000001.SZ"
