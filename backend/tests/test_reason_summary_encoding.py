"""reason_summary 编码审计/修复测试。

覆盖：
1. audit 能识别乱码
2. repair dry-run 不写库
3. repair 安全替换已知前缀
4. 不可靠修复保持原样
"""
from __future__ import annotations
import os
import sys
import sqlite3

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "stock_agent.db")


def test_audit_script_runs():
    """audit 脚本能运行并输出统计。"""
    import subprocess
    r = subprocess.run(
        [sys.executable, "scripts/audit_reason_summary_encoding.py"],
        capture_output=True, text=True, cwd=os.path.join(os.path.dirname(__file__), ".."),
        timeout=30,
    )
    assert "非空数" in r.stdout, "audit 未输出统计"
    assert "结论" in r.stdout


def test_repair_dry_run_no_write():
    """repair --dry-run 不写库。"""
    if not os.path.exists(DB_PATH):
        pytest.skip("DB 不存在")
    # 记录修复前某条 reason_summary
    c = sqlite3.connect(DB_PATH)
    before = c.execute("SELECT reason_summary FROM stock_scores WHERE reason_summary IS NOT NULL LIMIT 1").fetchone()
    c.close()
    if not before:
        pytest.skip("无 reason_summary 数据")
    before_val = before[0]

    import subprocess
    r = subprocess.run(
        [sys.executable, "-m", "app.commands.repair_reason_summary_encoding", "--dry-run", "--limit", "50"],
        capture_output=True, text=True, cwd=os.path.join(os.path.dirname(__file__), ".."),
        timeout=30,
    )
    assert "dry-run" in r.stdout, "未标识 dry-run"

    # 验证 DB 未变
    c = sqlite3.connect(DB_PATH)
    after = c.execute("SELECT reason_summary FROM stock_scores WHERE reason_summary IS NOT NULL LIMIT 1").fetchone()
    c.close()
    assert after[0] == before_val, "dry-run 写库了"


def test_try_fix_known_prefix():
    """try_fix 能安全替换已知 GBK 误存前缀。"""
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app", "commands"))
    from repair_reason_summary_encoding import try_fix
    fixed, changed = try_fix("ä¼˜åŠ¿: 估值低 é£Žé™©: 流动性差")
    assert changed
    assert "优势" in fixed
    assert "风险" in fixed


def test_try_fix_no_change_for_clean():
    """try_fix 对正常文本不改动。"""
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app", "commands"))
    from repair_reason_summary_encoding import try_fix
    fixed, changed = try_fix("正常中文文本，无乱码")
    assert not changed
    assert fixed == "正常中文文本，无乱码"
