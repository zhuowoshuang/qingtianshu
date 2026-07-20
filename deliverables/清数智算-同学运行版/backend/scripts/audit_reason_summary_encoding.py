"""审计 reason_summary 编码脏数据（只读扫描）。

用法：
  python scripts/audit_reason_summary_encoding.py

输出：非空数 / 疑似乱码数 / 包含 U+FFFD 数 / 异常字符数 / 正常"优势:"数 / 正常"风险:"数 / 示例前 20 条
"""
from __future__ import annotations
import os
import sys
import sqlite3

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "stock_agent.db")

# GBK→UTF-8 误存的典型乱码字符（拉丁补充区 + 错位汉字）
SUSPICIOUS_CHARS = set("ÃæäåçèéêëìíîïðñòóôõöøùúûüýþÿÄÅÆÇÈÉÊËÌÍÎÏÐÑÒÓÔÕÖØÙÚÛÜÝÞß")


def is_suspicious(text: str) -> bool:
    if not text:
        return False
    if "\ufffd" in text:  # U+FFFD replacement char
        return True
    # 含大量拉丁补充区字符 = GBK 误存
    sus_count = sum(1 for ch in text if ch in SUSPICIOUS_CHARS)
    return sus_count >= 3


def main() -> int:
    if not os.path.exists(DB_PATH):
        print(f"FAIL: DB 不存在 {DB_PATH}")
        return 1
    c = sqlite3.connect(DB_PATH)
    try:
        rows = c.execute(
            """SELECT ss.id, s.symbol, ss.reason_summary
               FROM stock_scores ss JOIN stocks s ON ss.stock_id=s.id
               WHERE ss.reason_summary IS NOT NULL AND length(ss.reason_summary) > 0"""
        ).fetchall()
    finally:
        c.close()

    total = len(rows)
    suspicious = 0
    has_replacement = 0
    has_abnormal = 0
    has_you = 0  # 含"优势"或其乱码变体
    has_feng = 0  # 含"风险"或其乱码变体
    samples = []

    for sid, symbol, raw in rows:
        if not raw:
            continue
        if "\ufffd" in raw:
            has_replacement += 1
        if is_suspicious(raw):
            suspicious += 1
        if any(ch in SUSPICIOUS_CHARS for ch in raw):
            has_abnormal += 1
        if "优势" in raw or "ä¼˜" in raw:
            has_you += 1
        if "风险" in raw or "é£Ž" in raw:
            has_feng += 1
        if len(samples) < 20:
            samples.append((sid, symbol, raw[:120]))

    print("=" * 60)
    print("reason_summary 编码审计")
    print("=" * 60)
    print(f"非空数: {total}")
    print(f"疑似乱码数: {suspicious}")
    print(f"包含 U+FFFD 数: {has_replacement}")
    print(f"含异常拉丁字符数: {has_abnormal}")
    print(f"含'优势'(或乱码变体)数: {has_you}")
    print(f"含'风险'(或乱码变体)数: {has_feng}")
    print("--- 示例前 20 条 ---")
    for sid, symbol, raw in samples:
        print(f"  score_id={sid} {symbol}: {raw!r}")

    print("-" * 60)
    if suspicious == 0:
        print("结论: PASS 无乱码")
        return 0
    print(f"结论: WARN 发现 {suspicious} 条疑似乱码，可用 repair 命令 dry-run 修复")
    return 0


if __name__ == "__main__":
    sys.exit(main())
