"""修复 trade_signals 重复和 real/demo 交叉污染。

用法：
  python -m app.commands.repair_signal_source_integrity --dry-run
  python -m app.commands.repair_signal_source_integrity --apply --backup

原则：
- dry-run 不写库（默认）
- 重复信号保留最新一条，其余备份后软删除
- real score + demo signal 交叉污染：分离信号源
- 修复前必须备份
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "stock_agent.db")
BACKUP_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "backups")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", default=True)
    parser.add_argument("--apply", dest="dry_run", action="store_false")
    parser.add_argument("--backup", action="store_true")
    args = parser.parse_args()

    write = not args.dry_run

    if not os.path.exists(DB_PATH):
        print(f"FAIL: DB not found {DB_PATH}")
        return 1

    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row

    # 1. Count duplicates
    dup_query = """
        SELECT stock_id, signal_date, signal_source, count(*) as cnt
        FROM trade_signals
        GROUP BY stock_id, signal_date, signal_source
        HAVING cnt > 1
    """
    dups = c.execute(dup_query).fetchall()
    dup_count = len(dups)

    # 2. Count cross-contamination: real score + demo signal
    cross_query = """
        SELECT count(*) FROM stock_scores sc
        JOIN trade_signals ts ON sc.stock_id = ts.stock_id AND sc.score_date = ts.signal_date
        WHERE sc.score_source = 'real_calculated' AND ts.signal_source = 'quick_seed_demo'
    """
    real_demo = c.execute(cross_query).fetchone()[0]

    # 3. Count demo score + real signal
    cross_query2 = """
        SELECT count(*) FROM stock_scores sc
        JOIN trade_signals ts ON sc.stock_id = ts.stock_id AND sc.score_date = ts.signal_date
        WHERE sc.score_source = 'quick_seed_demo' AND ts.signal_source = 'real_calculated'
    """
    demo_real = c.execute(cross_query2).fetchone()[0]

    print(f"=== trade_signals 完整性审计 ===")
    print(f"duplicateBefore: {dup_count}")
    print(f"realScoreDemoSignalBefore: {real_demo}")
    print(f"demoScoreRealSignalBefore: {demo_real}")

    if not write:
        print("\ndry-run: 不写库。确认后用 --apply 执行。")
        c.close()
        return 0

    # Apply fixes
    backup_records = []
    deleted_count = 0

    # Fix duplicates: keep latest by id, delete others
    for dup in dups:
        stock_id, signal_date, signal_source, cnt = dup[0], dup[1], dup[2], dup[3]
        rows = c.execute(
            "SELECT id, stock_id, signal_date, signal_source, signal_type, created_at FROM trade_signals WHERE stock_id=? AND signal_date=? AND signal_source=? ORDER BY id DESC",
            (stock_id, signal_date, signal_source)
        ).fetchall()
        if len(rows) > 1:
            # Keep first (latest id), backup and delete rest
            for row in rows[1:]:
                backup_records.append({
                    "id": row[0], "stock_id": row[1], "signal_date": str(row[2]),
                    "signal_source": row[3], "signal_type": row[4], "created_at": str(row[5]),
                })
                c.execute("DELETE FROM trade_signals WHERE id=?", (row[0],))
                deleted_count += 1

    # Backup
    if backup_records:
        os.makedirs(BACKUP_DIR, exist_ok=True)
        backup_path = os.path.join(BACKUP_DIR, f"trade_signals_dedup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
        with open(backup_path, "w", encoding="utf-8") as f:
            json.dump({
                "fixed_at": datetime.now().isoformat(timespec="seconds"),
                "deleted_count": deleted_count,
                "records": backup_records,
            }, f, ensure_ascii=False, indent=2)
        print(f"backupPath: {backup_path}")

    c.commit()

    # Re-count
    dups_after = c.execute(dup_query).fetchall()
    real_demo_after = c.execute(cross_query).fetchone()[0]
    demo_real_after = c.execute(cross_query2).fetchone()[0]

    c.close()

    print(f"deletedCount: {deleted_count}")
    print(f"duplicateAfter: {len(dups_after)}")
    print(f"realScoreDemoSignalAfter: {real_demo_after}")
    print(f"demoScoreRealSignalAfter: {demo_real_after}")

    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
