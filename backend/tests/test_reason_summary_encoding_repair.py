"""reason_summary 编码修复测试。

覆盖：
1. try_fix 能修复错位汉字变体（浼樺娍 / 椋庨櫓）
2. try_fix 能修复拉丁补充区变体（ä¼˜åŠ¿ / é£Žé™©）
3. try_fix 对正常中文不改动（幂等）
4. try_fix 修复后文本可读性提升
5. is_mojibake 能识别乱码
6. dry-run 不写库
7. --only-real / --symbols 过滤
"""
from __future__ import annotations

import os
import sys
import sqlite3

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "stock_agent.db")


def _import_repair():
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app", "commands"))
    from repair_reason_summary_encoding import try_fix, is_mojibake, _readability_score
    return try_fix, is_mojibake, _readability_score


def test_fix_displaced_hanzi_variant():
    """try_fix 能修复错位汉字变体（实测数据中的真实乱码）。"""
    try_fix, _, _ = _import_repair()
    fixed, changed = try_fix("浼樺娍: 经营现金流, PE, PB | 椋庨櫓: ROE, ROE趋势, 毛利率")
    assert changed
    assert "优势" in fixed
    assert "风险" in fixed
    assert "浼樺娍" not in fixed
    assert "椋庨櫓" not in fixed


def test_fix_latin_supplement_variant():
    """try_fix 能修复拉丁补充区变体。"""
    try_fix, _, _ = _import_repair()
    fixed, changed = try_fix("ä¼˜åŠ¿: 估值低 é£Žé™©: 流动性差")
    assert changed
    assert "优势" in fixed
    assert "风险" in fixed


def test_fix_idempotent():
    """try_fix 对已修复文本不改动（幂等）。"""
    try_fix, _, _ = _import_repair()
    text = "优势: 经营现金流 | 风险: ROE"
    fixed, changed = try_fix(text)
    assert not changed
    assert fixed == text


def test_fix_clean_text_unchanged():
    """try_fix 对正常中文不改动。"""
    try_fix, _, _ = _import_repair()
    fixed, changed = try_fix("正常中文文本，无乱码")
    assert not changed
    assert fixed == "正常中文文本，无乱码"


def test_fix_empty_text():
    """try_fix 对空文本不改动。"""
    try_fix, _, _ = _import_repair()
    fixed, changed = try_fix("")
    assert not changed
    assert fixed == ""


def test_readability_improves():
    """修复后可读性评分应提升。"""
    try_fix, _, readability = _import_repair()
    raw = "浼樺娍: 经营现金流 | 椋庨櫓: ROE"
    fixed, _ = try_fix(raw)
    assert readability(fixed) > readability(raw)


def test_is_mojibake_detects_garble():
    """is_mojibake 能识别乱码。"""
    _, is_mojibake, _ = _import_repair()
    assert is_mojibake("浼樺娍: 经营现金流")
    assert is_mojibake("ä¼˜åŠ¿: 估值低")
    assert is_mojibake("text with \ufffd replacement")
    assert not is_mojibake("优势: 经营现金流")
    assert not is_mojibake("正常中文")
    assert not is_mojibake("")


def test_dry_run_no_write():
    """repair --dry-run 不写库。"""
    if not os.path.exists(DB_PATH):
        pytest.skip("DB 不存在")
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

    c = sqlite3.connect(DB_PATH)
    after = c.execute("SELECT reason_summary FROM stock_scores WHERE reason_summary IS NOT NULL LIMIT 1").fetchone()
    c.close()
    assert after[0] == before_val, "dry-run 写库了"


def test_only_real_filter():
    """--only-real 只处理 real_calculated 评分。"""
    import subprocess
    r = subprocess.run(
        [sys.executable, "-m", "app.commands.repair_reason_summary_encoding", "--dry-run", "--only-real", "--limit", "20"],
        capture_output=True, text=True, cwd=os.path.join(os.path.dirname(__file__), ".."),
        timeout=30,
    )
    assert "扫描数" in r.stdout


def test_symbols_filter():
    """--symbols 过滤指定 symbol。"""
    import subprocess
    r = subprocess.run(
        [sys.executable, "-m", "app.commands.repair_reason_summary_encoding", "--dry-run", "--symbols", "002027,600519"],
        capture_output=True, text=True, cwd=os.path.join(os.path.dirname(__file__), ".."),
        timeout=30,
    )
    assert "扫描数" in r.stdout
