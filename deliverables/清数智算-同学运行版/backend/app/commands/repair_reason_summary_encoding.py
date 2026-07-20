"""修复 reason_summary 编码脏数据（dry-run 优先，安全替换，幂等）。

用法：
  python -m app.commands.repair_reason_summary_encoding --dry-run --limit 20
  python -m app.commands.repair_reason_summary_encoding --apply --backup
  python -m app.commands.repair_reason_summary_encoding --apply --only-real --symbols 002027,600519

原则：
- dry-run 不写库（默认）
- 只修明显编码误存（GBK→UTF-8 误存的"优势"/"风险"前缀乱码变体）
- 修复前必须备份到 backend/backups/reason_summary_encoding_YYYYMMDD_HHMMSS.json
- 幂等：已修复的不重复处理（修复后文本不含乱码，try_fix 返回 changed=False）
- 不重写研究内容，不改含义
- 不可靠修复保持原样，仅记录
- 正常中文不处理（可读性评分不提升则不应用）
- 每次候选修复都计算中文可读性评分，只有明显优于原文才应用

乱码变体（GBK 字节被当 UTF-8 解码）：
- "优势" GBK 字节 → ä¼˜åŠ¿ / 浼樺娍
- "风险" GBK 字节 → é£Žé™© / 椋庨櫓
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "stock_agent.db")
BACKUP_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "backups")

# 已知 GBK→UTF-8 误存映射（前缀部分，含三类变体）
# 变体1：拉丁补充区（ä¼˜åŠ¿ / é£Žé™©）
# 变体2：错位汉字（浼樺娍 / 椋庨櫓）—— 本轮新增
# 变体3：带冒号
PREFIX_FIXES = {
    # 拉丁补充区变体
    "ä¼˜åŠ¿": "优势",
    "é£Žé™©": "风险",
    "ä¼˜åŠ¿:": "优势:",
    "é£Žé™©:": "风险:",
    # 错位汉字变体（本轮新增，实测数据中出现的真实乱码）
    "浼樺娍": "优势",
    "椋庨櫓": "风险",
    "浼樺娍:": "优势:",
    "椋庨櫓:": "风险:",
}

# 典型 mojibake 字符（用于检测，不直接处理）
# 含三类变体字符：错位汉字（浼樺娍/椋庨櫓）、拉丁补充区、其他已知乱码
MOJIBAKE_CHARS = set("浼樺娍椋庨櫓锛鏈鏂涓鎶鐢äåé£Ž姘蹇鑾鑼鐚閿闁鑴")


def _chinese_ratio(text: str) -> float:
    """中文字符比例（CJK 统一表意文字范围）。"""
    if not text:
        return 0.0
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    return cjk / len(text)


def _mojibake_count(text: str) -> int:
    """典型 mojibake 字符出现次数。"""
    if not text:
        return 0
    return sum(1 for ch in text if ch in MOJIBAKE_CHARS)


def _readability_score(text: str) -> float:
    """中文可读性评分 = 中文字符比例 - mojibake 字符比例。越高越可读。"""
    if not text:
        return 0.0
    n = len(text)
    return _chinese_ratio(text) - _mojibake_count(text) / n


def try_fix(text: str) -> tuple[str, bool]:
    """尝试安全替换已知乱码前缀。返回 (fixed_text, changed)。

    只有候选结果可读性评分 >= 原文才应用（避免把正常中文二次转码）。
    """
    if not text:
        return text, False
    fixed = text
    changed = False
    for bad, good in PREFIX_FIXES.items():
        if bad in fixed:
            candidate = fixed.replace(bad, good)
            # 可读性必须提升（或至少持平且 mojibake 下降）才应用
            if _readability_score(candidate) >= _readability_score(fixed) and _mojibake_count(candidate) <= _mojibake_count(fixed):
                fixed = candidate
                changed = True
    return fixed, changed


def is_mojibake(text: str) -> bool:
    """检测文本是否疑似乱码（含典型 mojibake 字符或拉丁补充区乱码片段）。"""
    if not text:
        return False
    if "\ufffd" in text:
        return True
    if _mojibake_count(text) >= 1:
        return True
    # 拉丁补充区乱码片段（ä/é/å 开头的多字符序列）
    for bad in PREFIX_FIXES:
        if bad in text:
            return True
    return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", default=True, help="只扫描不写库（默认）")
    parser.add_argument("--apply", dest="dry_run", action="store_false", help="实际写库")
    parser.add_argument("--limit", type=int, default=0, help="最多扫描条数，0=全部")
    parser.add_argument("--backup", action="store_true", help="apply 时强制备份（默认 apply 即备份）")
    parser.add_argument("--only-real", action="store_true", help="只处理 real_calculated 评分")
    parser.add_argument("--symbols", type=str, default="", help="只处理指定 symbol，逗号分隔，如 002027,600519")
    args = parser.parse_args()

    write = not args.dry_run

    if not os.path.exists(DB_PATH):
        print(f"FAIL: DB 不存在 {DB_PATH}")
        return 1

    symbols_filter = [s.strip() for s in args.symbols.split(",") if s.strip()] if args.symbols else []

    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    try:
        sql = """SELECT ss.id, s.symbol, ss.reason_summary, ss.score_source
                 FROM stock_scores ss JOIN stocks s ON ss.stock_id=s.id
                 WHERE ss.reason_summary IS NOT NULL AND length(ss.reason_summary) > 0"""
        params: list = []
        conditions = []
        if args.only_real:
            conditions.append("ss.score_source = 'real_calculated'")
        if symbols_filter:
            placeholders = ",".join(["?"] * len(symbols_filter))
            conditions.append(f"s.symbol IN ({placeholders})")
            params.extend(symbols_filter)
        if conditions:
            sql += " AND " + " AND ".join(conditions)
        sql += " ORDER BY ss.id"
        rows = c.execute(sql, params).fetchall()
    except Exception as e:
        c.close()
        print(f"FAIL: {e}")
        return 1

    if args.limit > 0:
        rows = rows[: args.limit]

    fixed_records = []
    fixed_count = 0
    skipped_clean = 0
    skipped_unreliable = 0

    for row in rows:
        raw = row["reason_summary"]
        fixed, changed = try_fix(raw)
        if changed:
            # 二次校验：修复后仍含典型乱码则标记为不可靠，不强修
            if is_mojibake(fixed) and _mojibake_count(fixed) > 0:
                skipped_unreliable += 1
                continue
            fixed_count += 1
            fixed_records.append({
                "score_id": row["id"],
                "symbol": row["symbol"],
                "score_source": row["score_source"],
                "before": raw[:200],
                "after": fixed[:200],
                "readability_before": round(_readability_score(raw), 3),
                "readability_after": round(_readability_score(fixed), 3),
            })
            if write:
                c.execute(
                    "UPDATE stock_scores SET reason_summary=? WHERE id=?",
                    (fixed, row["id"]),
                )
        else:
            # 未变化：可能是正常中文，也可能是无法识别的乱码
            if is_mojibake(raw):
                skipped_unreliable += 1
            else:
                skipped_clean += 1

    backup_path = None
    if write and fixed_records:
        os.makedirs(BACKUP_DIR, exist_ok=True)
        backup_path = os.path.join(
            BACKUP_DIR, f"reason_summary_encoding_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        )
        with open(backup_path, "w", encoding="utf-8") as f:
            json.dump({
                "fixed_at": datetime.now().isoformat(timespec="seconds"),
                "fixed_count": fixed_count,
                "records": fixed_records,
            }, f, ensure_ascii=False, indent=2)
        c.commit()
        print(f"备份已写入: {backup_path}")

    c.close()

    print("=" * 60)
    print(f"reason_summary 编码修复 ({'dry-run' if not write else 'WRITE'})")
    print("=" * 60)
    print(f"扫描数: {len(rows)}")
    print(f"修复数: {fixed_count}")
    print(f"正常未变数: {skipped_clean}")
    print(f"不可靠未修数: {skipped_unreliable}")
    if backup_path:
        print(f"备份文件: {backup_path}")
    print("--- 修复示例（前 10）---")
    for r in fixed_records[:10]:
        print(f"  score_id={r['score_id']} {r['symbol']} ({r['score_source']})")
        print(f"    before: {r['before']!r}")
        print(f"    after:  {r['after']!r}")
        print(f"    可读性: {r['readability_before']} → {r['readability_after']}")

    if not write and fixed_count > 0:
        print("-" * 60)
        print("dry-run 未写库。确认后用 --apply 执行实际修复。")
    return 0


if __name__ == "__main__":
    import sys

    sys.exit(main())
