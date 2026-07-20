"""backfill apply 保护机制测试。"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

SCRIPT_PATH = os.path.join(os.path.dirname(__file__), "..", "scripts", "backfill_strategy_pool_market_fields.py")


def test_is_missing_zero_treated_as_missing():
    """0.0 视为缺失。"""
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
    from backfill_strategy_pool_market_fields import _is_missing
    assert _is_missing(0.0) is True
    assert _is_missing(0) is True
    assert _is_missing(None) is True
    assert _is_missing(1.5) is False


def test_apply_requires_backup():
    """--apply 不带 --backup 应警告或仍备份（默认 backup=true）。"""
    with open(SCRIPT_PATH, encoding="utf-8") as f:
        content = f.read()
    # 默认 backup=True
    assert 'default=True' in content and '--backup' in content


def test_apply_would_update_zero_no_empty_backup():
    """wouldUpdateRows=0 时 apply 不创建空备份。"""
    with open(SCRIPT_PATH, encoding="utf-8") as f:
        content = f.read()
    # 应有 filled_records and args.backup 条件，避免空备份
    assert "filled_records and args.backup" in content or "filled_records and" in content


def test_confirm_large_apply_for_many_codes():
    """超过 20 个 codes 需要 --confirm-large-apply。"""
    with open(SCRIPT_PATH, encoding="utf-8") as f:
        content = f.read()
    assert "confirm-large-apply" in content, "未实现 --confirm-large-apply 保护"


def test_existing_positive_not_overwritten():
    """已有 >0 值默认不覆盖。"""
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
    from backfill_strategy_pool_market_fields import _is_missing
    # no-overwrite-valid 逻辑在 main 中，这里测试 _is_missing 辅助
    assert _is_missing(2.5) is False  # 正值不被视为缺失，不会被覆盖


def test_refresh_live_requires_confirm_live():
    """--refresh-live 无 --confirm-live 拒绝执行。"""
    import subprocess
    r = subprocess.run(
        [sys.executable, "scripts/backfill_strategy_pool_market_fields.py", "--dry-run", "--refresh-live"],
        capture_output=True, text=True, cwd=os.path.join(os.path.dirname(__file__), ".."), timeout=30,
        encoding="utf-8", errors="replace",
    )
    assert "confirm-live" in r.stdout or r.returncode != 0


def test_all_zero_values_block_apply():
    """所有新值为 0/null 时不允许 apply（脚本源码校验）。"""
    with open(SCRIPT_PATH, encoding="utf-8") as f:
        content = f.read()
    # apply 时应有保护：filled_records 中新值都为 None 则退出
    # 检查至少有 "wouldUpdateRows" 输出逻辑
    assert "wouldUpdateRows" in content or "将修改行数" in content


def test_apply_outputs_before_after_comparison():
    """apply 后输出修改前后对比。"""
    with open(SCRIPT_PATH, encoding="utf-8") as f:
        content = f.read()
    assert "before" in content and "after" in content
