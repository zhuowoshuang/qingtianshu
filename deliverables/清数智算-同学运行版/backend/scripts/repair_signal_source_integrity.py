"""
信号去重与 source 交叉污染修复脚本

功能：
1. 找出重复 trade_signals（同 stock_id + signal_date + signal_source）
2. 保留最新 created_at 或 id 最大的一条，其余软删除（status='DUPLICATE'）
3. 找出 real score + demo signal 交叉污染
4. 将交叉污染的 demo signal 标记为 EXCLUDED（不参与正式视图）

用法：
  cd backend && PYTHONPATH=. python scripts/repair_signal_source_integrity.py
"""
from __future__ import annotations

import sqlite3
import sys
import os
import json
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "stock_agent.db")


def main():
    if not os.path.exists(DB_PATH):
        print(f"ERROR: 数据库文件不存在: {DB_PATH}")
        sys.exit(1)

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    print("=" * 60)
    print("信号去重与 source 交叉污染修复")
    print(f"数据库: {DB_PATH}")
    print(f"时间: {datetime.now().isoformat()}")
    print("=" * 60)

    # ── 1. 重复信号检测 ──
    print("\n[1] 重复信号检测")
    duplicates = c.execute("""
        SELECT stock_id, signal_date, signal_source, COUNT(*) as cnt
        FROM trade_signals
        WHERE status != 'DUPLICATE'
        GROUP BY stock_id, signal_date, signal_source
        HAVING cnt > 1
        ORDER BY cnt DESC
    """).fetchall()

    duplicate_before = sum(row[3] - 1 for row in duplicates)
    print(f"  重复组数: {len(duplicates)}")
    print(f"  重复记录数（需清理）: {duplicate_before}")

    # 执行去重：保留 id 最大的，其余标记为 DUPLICATE
    dedup_count = 0
    for stock_id, signal_date, signal_source, cnt in duplicates:
        max_id_row = c.execute("""
            SELECT MAX(id) FROM trade_signals
            WHERE stock_id = ? AND signal_date = ? AND signal_source = ? AND status != 'DUPLICATE'
        """, (stock_id, signal_date, signal_source)).fetchone()
        keep_id = max_id_row[0] if max_id_row else None
        ids_to_remove = c.execute("""
            SELECT id FROM trade_signals
            WHERE stock_id = ? AND signal_date = ? AND signal_source = ? AND status != 'DUPLICATE'
              AND id != ?
        """, (stock_id, signal_date, signal_source, keep_id)).fetchall()
        for (row_id,) in ids_to_remove:
            c.execute(
                "UPDATE trade_signals SET status = 'DUPLICATE' WHERE id = ?",
                (row_id,)
            )
            dedup_count += 1

    conn.commit()
    print(f"  已软删除（标记 DUPLICATE）: {dedup_count} 条")

    # 验证去重后
    duplicate_after = c.execute("""
        SELECT COUNT(*) FROM (
            SELECT stock_id, signal_date, signal_source, COUNT(*) as cnt
            FROM trade_signals
            WHERE status != 'DUPLICATE'
            GROUP BY stock_id, signal_date, signal_source
            HAVING cnt > 1
        )
    """).fetchone()[0]
    print(f"  去重后重复组数: {duplicate_after}")

    # ── 2. real score + demo signal 交叉污染检测 ──
    print("\n[2] real score + demo signal 交叉污染检测")
    cross_before = c.execute("""
        SELECT COUNT(*) FROM trade_signals ts
        JOIN stock_scores ss ON ts.stock_id = ss.stock_id AND ts.signal_date = ss.score_date
        WHERE ss.score_source = 'real_calculated'
          AND ts.signal_source = 'quick_seed_demo'
          AND ts.status != 'DUPLICATE'
          AND ts.status != 'EXCLUDED'
    """).fetchone()[0]
    print(f"  交叉污染记录数: {cross_before}")

    # 将交叉污染的 demo signal 标记为 EXCLUDED
    cross_ids = c.execute("""
        SELECT ts.id FROM trade_signals ts
        JOIN stock_scores ss ON ts.stock_id = ss.stock_id AND ts.signal_date = ss.score_date
        WHERE ss.score_source = 'real_calculated'
          AND ts.signal_source = 'quick_seed_demo'
          AND ts.status != 'DUPLICATE'
          AND ts.status != 'EXCLUDED'
    """).fetchall()

    excluded_count = 0
    for (row_id,) in cross_ids:
        c.execute(
            "UPDATE trade_signals SET status = 'EXCLUDED' WHERE id = ?",
            (row_id,)
        )
        excluded_count += 1

    conn.commit()
    print(f"  已标记 EXCLUDED: {excluded_count} 条")

    # 验证交叉污染修复后
    cross_after = c.execute("""
        SELECT COUNT(*) FROM trade_signals ts
        JOIN stock_scores ss ON ts.stock_id = ss.stock_id AND ts.signal_date = ss.score_date
        WHERE ss.score_source = 'real_calculated'
          AND ts.signal_source = 'quick_seed_demo'
          AND ts.status NOT IN ('DUPLICATE', 'EXCLUDED')
    """).fetchone()[0]
    print(f"  修复后交叉污染: {cross_after}")

    # ── 3. demo score + real signal 交叉检测（应为 0） ──
    print("\n[3] demo score + real signal 交叉检测")
    demo_real_cross = c.execute("""
        SELECT COUNT(*) FROM trade_signals ts
        JOIN stock_scores ss ON ts.stock_id = ss.stock_id AND ts.signal_date = ss.score_date
        WHERE ss.score_source = 'quick_seed_demo'
          AND ts.signal_source = 'real_calculated'
          AND ts.status NOT IN ('DUPLICATE', 'EXCLUDED')
    """).fetchone()[0]
    print(f"  demo score + real signal 交叉: {demo_real_cross}")

    # ── 4. 汇总 ──
    print("\n" + "=" * 60)
    print("修复汇总")
    print("=" * 60)

    result = {
        "duplicateBefore": duplicate_before,
        "duplicateAfter": duplicate_after,
        "crossSourceBefore": cross_before,
        "crossSourceAfter": cross_after,
        "demoRealCross": demo_real_cross,
        "dedupedCount": dedup_count,
        "excludedCount": excluded_count,
        "timestamp": datetime.now().isoformat(),
    }

    print(json.dumps(result, indent=2, ensure_ascii=False))

    # 保存结果到文件
    result_path = os.path.join(os.path.dirname(__file__), "..", "signal_repair_result.json")
    with open(result_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    print(f"\n结果已保存: {result_path}")

    conn.close()
    print("\n完成。")


if __name__ == "__main__":
    main()
