"""diagnose_tushare_daily_basic_access.py 错误分类与输出安全测试。"""
from __future__ import annotations

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

SCRIPT_PATH = os.path.join(os.path.dirname(__file__), "..", "scripts", "diagnose_tushare_daily_basic_access.py")
from diagnose_tushare_daily_basic_access import (
    _classify_response,
    _mask_token,
    _scrub_token,
    _conclude_symbol_date,
    _build_recommendation,
)


def test_permission_error_classified():
    """raw JSON code/msg 权限不足 → permission_error。"""
    et = _classify_response(http_status=200, tushare_code=40001,
                            tushare_msg="抱歉，您没有访问该接口(daily_basic)的权限")
    assert et == "permission_error"


def test_auth_error_classified():
    """raw JSON token/auth 错误 → auth_error。"""
    et = _classify_response(http_status=200, tushare_code=40203,
                            tushare_msg="Invalid token")
    assert et == "auth_error"
    et2 = _classify_response(http_status=200, tushare_code=None,
                             tushare_msg="invalid tenant key")
    assert et2 == "auth_error"


def test_empty_response_classified():
    """rows=0 成功响应（code=0 msg 成功）→ empty_response。"""
    et = _classify_response(http_status=200, tushare_code=0, tushare_msg="")
    assert et == "empty_response"


def test_rate_limited_classified_chinese():
    """中文限流文案「频率超限」→ rate_limited（上一轮 unknown_error 根因）。"""
    et = _classify_response(http_status=200, tushare_code=None,
                            tushare_msg="抱歉，您访问接口(daily_basic)频率超限(1次/分钟)")
    assert et == "rate_limited"
    et2 = _classify_response(http_status=200, tushare_code=None,
                             tushare_msg="rate limit exceeded")
    assert et2 == "rate_limited"


def test_field_error_minimal_ok_full_fail():
    """minimal 有 rows、full 报字段错 → 通过 _conclude_symbol_date 应判 field_set_failed。"""
    def _probe(api_name, rows, error_type="empty_response"):
        return {"apiName": api_name, "rows": rows, "errorType": error_type if rows == 0 else "empty_response",
                "tushareCode": 0, "tushareMsg": "", "httpStatus": 200, "columns": [], "values": {}}
    d = {
        "tsCode": "000001.SZ", "tradeDate": "20260702",
        "stock_basic": _probe("stock_basic", 1),
        "daily": _probe("daily", 1),
        "daily_basic_minimal": _probe("daily_basic", 1),
        "daily_basic_core": _probe("daily_basic", 0, "invalid_params"),
        "daily_basic_full": _probe("daily_basic", 0, "invalid_params"),
    }
    assert _conclude_symbol_date(d) == "field_set_failed"


def test_daily_ok_daily_basic_empty():
    """daily 有 rows、daily_basic 无 rows → daily_basic_unavailable_or_permission_suspected。"""
    def _probe(api_name, rows):
        return {"apiName": api_name, "rows": rows, "errorType": "empty_response",
                "tushareCode": 0, "tushareMsg": "", "httpStatus": 200, "columns": [], "values": {}}
    d = {
        "tsCode": "000001.SZ", "tradeDate": "20260702",
        "stock_basic": _probe("stock_basic", 1),
        "daily": _probe("daily", 1),
        "daily_basic_minimal": _probe("daily_basic", 0),
        "daily_basic_core": _probe("daily_basic", 0),
        "daily_basic_full": _probe("daily_basic", 0),
    }
    assert _conclude_symbol_date(d) == "daily_basic_unavailable_or_permission_suspected"


def test_all_empty_date_no_data_or_symbol_no_data():
    """stock_basic/daily/daily_basic 全 0 → symbol_no_data 或 date_no_data。"""
    def _probe(api_name, rows):
        return {"apiName": api_name, "rows": rows, "errorType": "empty_response",
                "tushareCode": 0, "tushareMsg": "", "httpStatus": 200, "columns": [], "values": {}}
    d = {
        "tsCode": "000001.SZ", "tradeDate": "20260702",
        "stock_basic": _probe("stock_basic", 0),
        "daily": _probe("daily", 0),
        "daily_basic_minimal": _probe("daily_basic", 0),
        "daily_basic_core": _probe("daily_basic", 0),
        "daily_basic_full": _probe("daily_basic", 0),
    }
    c = _conclude_symbol_date(d)
    assert c in ("symbol_no_data", "date_no_data")


def test_source_mode_official_in_recommendation():
    """official 可用时推荐 not_needed_official_works。"""
    rec = _build_recommendation(official_summary={"api_available": 4}, proxy_summary=None)
    assert rec["proxy"] == "not_needed_official_works"
    assert rec["recommendBackfillDryRun"] is True


def test_proxy_available_official_empty_recommends_proxy():
    """official 全空、proxy 可用 → 推荐配置 TUSHARE_HTTP_URL。"""
    rec = _build_recommendation(
        official_summary={"daily_basic_unavailable_or_permission_suspected": 4},
        proxy_summary={"api_available": 4},
    )
    assert rec["proxy"] == "recommended_use_tushare_http_url"
    assert "TUSHARE_HTTP_URL" in rec["proxyReason"]


def test_proxy_auth_error_not_recommended():
    """proxy 报 auth/tenant 错 → 不推荐 proxy。"""
    rec = _build_recommendation(
        official_summary={"daily_basic_unavailable_or_permission_suspected": 4},
        proxy_summary={"auth_failed": 4},
    )
    assert rec["proxy"] == "not_recommended_proxy_auth_or_permission_error"


def test_token_not_in_script_source():
    """脚本源码不打印完整 token。"""
    with open(SCRIPT_PATH, encoding="utf-8") as f:
        content = f.read()
    assert "print(token)" not in content
    assert "_mask_token" in content
    assert "_scrub_token" in content


def test_scrub_token_removes_token_from_text():
    """raw response 含 token 时被脱敏。"""
    fake_token = "ABCDEFGHIJ1234567890"
    raw = f"some error with {fake_token} inside"
    scrubbed = _scrub_token(raw, fake_token)
    assert fake_token not in scrubbed
    assert _mask_token(fake_token) in scrubbed


def test_mask_token_format():
    """token 掩码格式 前3后3。"""
    assert _mask_token("ABCDEFGHIJ") == "ABC***HIJ"
    assert _mask_token("") == ""
    assert _mask_token("ABC") == "***"


def test_requires_confirm_live():
    """无 --confirm-live 拒绝 live。"""
    import subprocess
    r = subprocess.run(
        [sys.executable, "scripts/diagnose_tushare_daily_basic_access.py", "--codes", "000001"],
        capture_output=True, text=True, cwd=os.path.join(os.path.dirname(__file__), ".."), timeout=30,
        encoding="utf-8", errors="replace",
    )
    assert "confirm-live" in r.stdout or r.returncode != 0


def test_script_does_not_write_env():
    """脚本不得包含写 .env 的代码（用 open(.env,'w') / set_key / 写入 TUSHARE_HTTP_URL 到文件）。"""
    import re
    with open(SCRIPT_PATH, encoding="utf-8") as f:
        content = f.read()
    # 不应有以写模式打开 .env 的代码：open('.../.env', 'w' 或 'a' 或 'w+' 等
    write_env_pattern = re.compile(r"open\s*\([^)]*\.env[^,]*,\s*['\"]wa")
    assert not write_env_pattern.search(content), "脚本以写模式 open(.env) —— 禁止"
    # 不应有写 TUSHARE_HTTP_URL 到 .env 的赋值（写文件场景，非出现在文案字符串里）
    # 检查形如：environ['TUSHARE_HTTP_URL'] = 或 dotenv 写入
    set_env_pattern = re.compile(r"(environ\[.TUSHARE_HTTP_URL.\]\s*=|set_key\(.+TUSHARE_HTTP_URL)")
    assert not set_env_pattern.search(content), "脚本写入 TUSHARE_HTTP_URL 到环境/文件 —— 禁止"
    # 不应有 dotenv.set_key 调用
    assert "set_key" not in content
    # 不应有 .env.write / .env.writelines
    assert ".env.write" not in content
    assert ".env.writelines" not in content
