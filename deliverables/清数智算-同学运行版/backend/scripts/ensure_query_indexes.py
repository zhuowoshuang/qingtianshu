"""幂等数据库查询索引维护脚本.

用法:
  python scripts/ensure_query_indexes.py --dry-run     # 检查但不创建
  python scripts/ensure_query_indexes.py --apply        # 创建索引
  python scripts/ensure_query_indexes.py --verify       # 验证索引命中
  python scripts/ensure_query_indexes.py --rollback     # 删除本轮新增索引
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

DB = Path(__file__).resolve().parents[1] / "stock_agent.db"

INDEXES = {
    # P0: signals 核心过滤索引 — 覆盖 WHERE signal_source + signal_date + signal_type
    "ix_trade_signals_source_date_type": (
        "CREATE INDEX IF NOT EXISTS ix_trade_signals_source_date_type "
        "ON trade_signals (signal_source, signal_date, signal_type)"
    ),
    # P0: scores 最新正式评分索引 — 覆盖 WHERE stock_id + score_source + ORDER BY score_date DESC
    "ix_stock_scores_stock_source_date": (
        "CREATE INDEX IF NOT EXISTS ix_stock_scores_stock_source_date "
        "ON stock_scores (stock_id, score_source, score_date DESC)"
    ),
}

# 按此顺序删除 (逆序)
ROLLBACK_ORDER = list(INDEXES.keys())[::-1]


def _connect():
    conn = sqlite3.connect(str(DB))
    conn.row_factory = sqlite3.Row
    return conn


def show_indexes(conn):
    cur = conn.cursor()
    for table in ["trade_signals", "stock_scores", "daily_prices", "stocks"]:
        cur.execute(f"PRAGMA index_list({table})")
        for r in cur.fetchall():
            print(f"  {table}: {r['name']} (unique={r['unique']})")


def explain_queries(conn):
    """验证新索引是否被查询计划使用."""
    cur = conn.cursor()
    queries = [
        ("signals formal filter", """
            EXPLAIN QUERY PLAN
            SELECT ts.id, ts.stock_id, ts.signal_type, ts.signal_date
            FROM trade_signals ts
            WHERE ts.signal_source = 'real_calculated'
              AND ts.signal_date = '2026-07-08'
              AND ts.signal_type IN ('BUY', 'ADD', 'WATCH')
            ORDER BY ts.signal_strength DESC LIMIT 5
        """),
        ("latest real score", """
            EXPLAIN QUERY PLAN
            SELECT ss.id, ss.total_score FROM stock_scores ss
            WHERE ss.stock_id = 1087
              AND ss.score_source = 'real_calculated'
              AND ss.total_score IS NOT NULL
            ORDER BY ss.score_date DESC, ss.id DESC LIMIT 1
        """),
    ]
    for name, sql in queries:
        print(f"\n--- {name} ---")
        cur.execute(sql)
        for r in cur.fetchall():
            print(f"  {dict(r)}")


def cmd_dry_run():
    conn = _connect()
    print("=== CURRENT INDEXES ===")
    show_indexes(conn)
    print("\n=== INDEXES TO CREATE ===")
    for name, sql in INDEXES.items():
        print(f"  {name}")
        print(f"    {sql[:100]}...")
    print("\n=== EXPLAIN BEFORE ===")
    explain_queries(conn)
    conn.close()


def cmd_apply():
    conn = _connect()
    cur = conn.cursor()
    for name, sql in INDEXES.items():
        print(f"Creating: {name}")
        cur.execute(sql)
    conn.commit()
    print("\n=== INDEXES AFTER ===")
    show_indexes(conn)
    print("\n=== EXPLAIN AFTER ===")
    explain_queries(conn)
    conn.close()


def cmd_verify():
    conn = _connect()
    explain_queries(conn)
    conn.close()


def cmd_rollback():
    conn = _connect()
    cur = conn.cursor()
    for name in ROLLBACK_ORDER:
        print(f"Dropping: {name}")
        cur.execute(f"DROP INDEX IF EXISTS {name}")
    conn.commit()
    print("\n=== INDEXES AFTER ROLLBACK ===")
    show_indexes(conn)
    conn.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="只检查，不创建")
    parser.add_argument("--apply", action="store_true", help="创建索引")
    parser.add_argument("--verify", action="store_true", help="验证索引命中")
    parser.add_argument("--rollback", action="store_true", help="删除本轮新增索引")
    args = parser.parse_args()

    if not DB.exists():
        print(f"Database not found: {DB}")
        sys.exit(1)

    if args.apply:
        cmd_apply()
    elif args.verify:
        cmd_verify()
    elif args.rollback:
        cmd_rollback()
    else:
        cmd_dry_run()


if __name__ == "__main__":
    main()
