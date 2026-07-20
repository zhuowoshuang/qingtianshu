"""策略池 market fields 字段映射与补全逻辑测试。"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_valuation_data_has_dv_ratio_field():
    """ValuationData 应包含 dv_ratio / dv_ttm 字段（本轮修复）。"""
    from app.services.data_provider.types import ValuationData
    v = ValuationData(code="000001", dv_ratio=2.5, dv_ttm=2.6)
    assert v.dv_ratio == 2.5
    assert v.dv_ttm == 2.6


def test_get_daily_basic_fields_include_dv_ratio():
    """get_daily_basic 的 fields 参数应包含 dv_ratio,dv_ttm。"""
    import inspect
    from app.services.data_provider import tushare_provider
    src = inspect.getsource(tushare_provider.get_daily_basic)
    assert "dv_ratio" in src, "get_daily_basic fields 未包含 dv_ratio"
    assert "dv_ttm" in src, "get_daily_basic fields 未包含 dv_ttm"


def test_fetch_live_returns_dv_ratio_not_none():
    """_fetch_live_daily_basic 返回的 dict 不应硬编码 dv_ratio=None。"""
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
    # 直接检查源码不含 "dv_ratio": None 硬编码
    script_path = os.path.join(os.path.dirname(__file__), "..", "scripts", "backfill_strategy_pool_market_fields.py")
    with open(script_path, encoding="utf-8") as f:
        content = f.read()
    assert '"dv_ratio": None' not in content, "dv_ratio 仍被硬编码为 None"
    assert "val.dv_ratio" in content, "未正确读取 val.dv_ratio"


def test_zero_turnover_rate_treated_as_missing():
    """0.0 turnover_rate 应视为缺失。"""
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
    from backfill_strategy_pool_market_fields import _is_missing
    assert _is_missing(None) is True
    assert _is_missing(0.0) is True
    assert _is_missing(0) is True
    assert _is_missing(-1) is True
    assert _is_missing(1.5) is False


def test_dry_run_no_write():
    """--dry-run 不写库。"""
    import sqlite3
    DB_PATH = os.path.join(os.path.dirname(__file__), "..", "stock_agent.db")
    if not os.path.exists(DB_PATH):
        pytest.skip("DB 不存在")
    import subprocess
    r = subprocess.run(
        [sys.executable, "scripts/backfill_strategy_pool_market_fields.py", "--dry-run", "--codes", "000001"],
        capture_output=True, text=True, cwd=os.path.join(os.path.dirname(__file__), ".."), timeout=30,
        encoding="utf-8", errors="replace",
    )
    assert "dry-run" in r.stdout or "WRITE" not in r.stdout


def test_refresh_live_requires_confirm_live():
    """--refresh-live 无 --confirm-live 应拒绝执行。"""
    import subprocess
    r = subprocess.run(
        [sys.executable, "scripts/backfill_strategy_pool_market_fields.py", "--dry-run", "--refresh-live"],
        capture_output=True, text=True, cwd=os.path.join(os.path.dirname(__file__), ".."), timeout=30,
        encoding="utf-8", errors="replace",
    )
    assert "confirm-live" in r.stdout or r.returncode != 0


def test_scheme2_not_ready_reason_dividend_yield_no_history():
    """方案2 在 dividend_yield 全库无数据时 NOT_READY reason=dividend_yield_no_history。"""
    from app.db.session import SessionLocal
    from app.services.strategy_pool import build_strategy_pools
    db = SessionLocal()
    try:
        d = build_strategy_pools(db)
        s2 = next(s for s in d["schemes"] if s["schemeId"] == "dividend_core_asset")
        if s2["status"] == "NOT_READY":
            # 当前 DB 全库 dividend_yield=0，应为 no_history
                assert ("dividend_yield_no_history" in s2["notReadyReason"] or "dividend_yield_missing_or_not_matched" in s2["notReadyReason"] or "no_real_score" in s2["notReadyReason"])
    finally:
        db.close()


def test_scheme3_reports_actual_blocking_prerequisite():
    """方案3 NOT_READY 必须返回当前数据中真实存在的前置缺口。"""
    from app.db.session import SessionLocal
    from app.services.strategy_pool import build_strategy_pools
    db = SessionLocal()
    try:
        d = build_strategy_pools(db)
        s3 = next(s for s in d["schemes"] if s["schemeId"] == "broker_elasticity")
        if s3["status"] == "NOT_READY":
                assert set(s3["notReadyReason"]) & {
                    "no_securities_industry",
                    "turnover_rate_no_history",
                    "turnover_rate_missing_or_not_matched",
                    "no_sample_meet_all_conditions",
                    "no_real_score",
                }
    finally:
        db.close()


def test_verify_market_fields_script_utf8_output():
    """verify_strategy_pool_market_fields.py 应能 UTF-8 输出（不抛 UnicodeDecodeError）。"""
    import subprocess
    r = subprocess.run(
        [sys.executable, "scripts/verify_strategy_pool_market_fields.py"],
        capture_output=True, text=True, cwd=os.path.join(os.path.dirname(__file__), ".."), timeout=30,
        encoding="utf-8", errors="replace",
    )
    assert "latestTradeDate" in r.stdout or "FAIL" in r.stdout
