"""测试信号去重与 source 交叉污染修复结果。"""
from __future__ import annotations
import sqlite3
import os
from app.db.session import SessionLocal

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "stock_agent.db")


def _get_db():
    return sqlite3.connect(DB_PATH)


def test_no_duplicate_signals():
    """同 stock_id + signal_date + signal_source 不应有重复（排除 DUPLICATE 状态）"""
    conn = _get_db()
    c = conn.cursor()
    dup_count = c.execute("""
        SELECT COUNT(*) FROM (
            SELECT stock_id, signal_date, signal_source, COUNT(*) as cnt
            FROM trade_signals
            WHERE status NOT IN ('DUPLICATE', 'EXCLUDED')
            GROUP BY stock_id, signal_date, signal_source
            HAVING cnt > 1
        )
    """).fetchone()[0]
    conn.close()
    assert dup_count == 0, f"仍有 {dup_count} 组重复信号"


def test_no_real_score_demo_signal_cross():
    """real_calculated 评分不应关联 quick_seed_demo 信号"""
    conn = _get_db()
    c = conn.cursor()
    cross_count = c.execute("""
        SELECT COUNT(*) FROM trade_signals ts
        JOIN stock_scores ss ON ts.stock_id = ss.stock_id AND ts.signal_date = ss.score_date
        WHERE ss.score_source = 'real_calculated'
          AND ts.signal_source = 'quick_seed_demo'
          AND ts.status NOT IN ('DUPLICATE', 'EXCLUDED')
    """).fetchone()[0]
    conn.close()
    assert cross_count == 0, f"仍有 {cross_count} 条 real score + demo signal 交叉"


def test_no_demo_score_real_signal_cross():
    """quick_seed_demo 评分不应关联 real_calculated 信号"""
    conn = _get_db()
    c = conn.cursor()
    cross_count = c.execute("""
        SELECT COUNT(*) FROM trade_signals ts
        JOIN stock_scores ss ON ts.stock_id = ss.stock_id AND ts.signal_date = ss.score_date
        WHERE ss.score_source = 'quick_seed_demo'
          AND ts.signal_source = 'real_calculated'
          AND ts.status NOT IN ('DUPLICATE', 'EXCLUDED')
    """).fetchone()[0]
    conn.close()
    assert cross_count == 0, f"仍有 {cross_count} 条 demo score + real signal 交叉"
