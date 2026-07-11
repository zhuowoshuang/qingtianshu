"""清理演示数据残留（quick_seed_demo 评分与信号）。

用途：曾在 MOCK_DATA=true 下运行过 seed 后切回真实环境，演示行不会被自动清除。
本命令显式删除 score_source='quick_seed_demo' 的评分与 signal_source='quick_seed_demo' 的信号。

用法：
  python -m app.commands.cleanup_demo_data --dry-run
  python -m app.commands.cleanup_demo_data --apply --backup

原则：
- dry-run 不写库（默认），只统计待清理行数
- --apply 必须先备份（--backup）或显式跳过（--no-backup）
- 不删除 mock 股票本身（当前库无 mock_% 股票，且股票表属基础设施）
- 不删除 unknown_legacy 或 real_calculated 行，只针对 quick_seed_demo
- 删除前打印明细摘要，避免盲删
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "stock_agent.db")
BACKUP_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "backups")


def _backup(db_path: str) -> str:
    os.makedirs(BACKUP_DIR, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = os.path.join(BACKUP_DIR, f"stock_agent_before_cleanup_demo_{stamp}.db")
    import shutil
    shutil.copy2(db_path, backup_path)
    return backup_path


def main() -> int:
    parser = argparse.ArgumentParser(description="清理 quick_seed_demo 演示数据残留")
    parser.add_argument("--dry-run", action="store_true", default=True)
    parser.add_argument("--apply", dest="dry_run", action="store_false")
    parser.add_argument("--backup", action="store_true", default=False)
    parser.add_argument("--no-backup", action="store_true", default=False)
    args = parser.parse_args()

    write = not args.dry_run

    if not os.path.exists(DB_PATH):
        print(f"FAIL: DB not found {DB_PATH}")
        return 1

    if write and not args.backup and not args.no_backup:
        print("FAIL: --apply 必须配 --backup（备份）或 --no-backups（显式跳过备份）")
        return 1

    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row

    # 统计待清理行
    demo_scores = c.execute(
        "SELECT COUNT(*) FROM stock_scores WHERE score_source = 'quick_seed_demo'"
    ).fetchone()[0]
    demo_signals = c.execute(
        "SELECT COUNT(*) FROM trade_signals WHERE signal_source = 'quick_seed_demo'"
    ).fetchone()[0]

    # 明细：按股票聚合，便于人工核对
    detail_scores = c.execute(
        """SELECT s.symbol, s.name, COUNT(*) AS cnt
           FROM stock_scores sc JOIN stocks s ON s.id = sc.stock_id
           WHERE sc.score_source = 'quick_seed_demo'
           GROUP BY s.symbol, s.name ORDER BY cnt DESC LIMIT 10"""
    ).fetchall()
    detail_signals = c.execute(
        """SELECT s.symbol, s.name, COUNT(*) AS cnt
           FROM trade_signals ts JOIN stocks s ON s.id = ts.stock_id
           WHERE ts.signal_source = 'quick_seed_demo'
           GROUP BY s.symbol, s.name ORDER BY cnt DESC LIMIT 10"""
    ).fetchall()

    print("=== 演示数据残留审计 ===")
    print(f"demo_scores_to_clean: {demo_scores}")
    print(f"demo_signals_to_clean: {demo_signals}")
    print(f"\nTop 10 stocks with demo scores:")
    for r in detail_scores:
        print(f"  {r['symbol']} ({r['name']}): {r['cnt']}")
    print(f"\nTop 10 stocks with demo signals:")
    for r in detail_signals:
        print(f"  {r['symbol']} ({r['name']}): {r['cnt']}")

    if not write:
        print("\ndry-run: 不写库。确认后用 --apply --backup 执行。")
        c.close()
        return 0

    # 备份
    if args.backup:
        backup_path = _backup(DB_PATH)
        print(f"\nbackup: {backup_path}")

    # 执行删除
    c.execute("DELETE FROM stock_scores WHERE score_source = 'quick_seed_demo'")
    c.execute("DELETE FROM trade_signals WHERE signal_source = 'quick_seed_demo'")
    c.commit()

    # 验证
    after_scores = c.execute(
        "SELECT COUNT(*) FROM stock_scores WHERE score_source = 'quick_seed_demo'"
    ).fetchone()[0]
    after_signals = c.execute(
        "SELECT COUNT(*) FROM trade_signals WHERE signal_source = 'quick_seed_demo'"
    ).fetchone()[0]
    integrity = c.execute("PRAGMA integrity_check").fetchone()[0]

    print(f"\n=== 清理完成 ===")
    print(f"demo_scores_after: {after_scores}")
    print(f"demo_signals_after: {after_signals}")
    print(f"integrity_check: {integrity}")
    c.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
