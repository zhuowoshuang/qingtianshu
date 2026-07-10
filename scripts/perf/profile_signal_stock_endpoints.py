"""
Performance audit script for /api/signals and /api/stocks endpoints.
Read-only analysis — no data modification. Saves evidence to reports/.
Run from backend directory: python scripts/perf/profile_signal_stock_endpoints.py
"""
from __future__ import annotations

import json
import os
import sys
import time
from collections import defaultdict

# Add backend to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "backend"))

import sqlalchemy as sa
from sqlalchemy import event, text
from app.db.session import SessionLocal, engine
from app.models.stock import Stock
from app.models.stock_score import StockScore
from app.models.trade_signal import TradeSignal
from app.models.daily_price import DailyPrice

OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "reports")
DB_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "backend", "stock_agent.db")

evidence = {
    "environment": {},
    "database": {},
    "tableStatistics": {},
    "indexes": {},
    "queryPlans": {},
    "sqlTimings": {},
    "batchQueryTimings": {},
    "countTimings": {},
    "offsetTimings": {},
    "payloadSizes": {},
}

# ============================================================
# SQL capture listener
# ============================================================
sql_log = []

@event.listens_for(engine, "before_cursor_execute")
def _capture_sql(conn, cursor, statement, parameters, context, executemany):
    sql_log.append({"sql": statement, "params": parameters, "start": time.perf_counter()})

@event.listens_for(engine, "after_cursor_execute")
def _capture_sql_end(conn, cursor, statement, parameters, context, executemany):
    if sql_log:
        sql_log[-1]["end"] = time.perf_counter()
        sql_log[-1]["duration_ms"] = (sql_log[-1]["end"] - sql_log[-1]["start"]) * 1000


def run():
    print("=" * 80)
    print("Performance Audit: /api/signals & /api/stocks")
    print("=" * 80)

    # ---- Environment ----
    evidence["environment"] = {
        "python": sys.version,
        "project_root": os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")),
    }

    # ---- Database ----
    db_stat = os.stat(DB_PATH)
    evidence["database"] = {
        "url": f"sqlite:///{DB_PATH}",
        "absolute_path": DB_PATH,
        "size_bytes": db_stat.st_size,
        "size_mb": round(db_stat.st_size / (1024 * 1024), 1),
        "last_modified": time.ctime(db_stat.st_mtime),
    }

    # ---- Table Statistics ----
    print("\n[1] Table Statistics")
    db = SessionLocal()
    try:
        tables_info = {}
        for table_name in ["stocks", "stock_scores", "trade_signals", "daily_prices"]:
            count = db.execute(text(f"SELECT COUNT(*) FROM {table_name}")).scalar()
            tables_info[table_name] = {"total_rows": count}

        # stock_scores sources
        sources = db.execute(text(
            "SELECT score_source, COUNT(*) FROM stock_scores GROUP BY score_source"
        )).fetchall()
        tables_info["stock_scores"]["by_source"] = {r[0]: r[1] for r in sources}

        # trade_signals sources
        sources = db.execute(text(
            "SELECT signal_source, COUNT(*) FROM trade_signals GROUP BY signal_source"
        )).fetchall()
        tables_info["trade_signals"]["by_source"] = {r[0]: r[1] for r in sources}

        # Latest real batches
        latest_score = db.execute(text(
            "SELECT MAX(score_date) FROM stock_scores WHERE score_source='real_calculated'"
        )).scalar()
        latest_signal = db.execute(text(
            "SELECT MAX(signal_date) FROM trade_signals WHERE signal_source='real_calculated'"
        )).scalar()

        # Batch sizes
        score_batches = db.execute(text(
            "SELECT score_date, COUNT(*) FROM stock_scores WHERE score_source='real_calculated' GROUP BY score_date ORDER BY score_date DESC LIMIT 10"
        )).fetchall()
        signal_batches = db.execute(text(
            "SELECT signal_date, COUNT(*) FROM trade_signals WHERE signal_source='real_calculated' GROUP BY signal_date ORDER BY signal_date DESC LIMIT 10"
        )).fetchall()

        tables_info["latest_real_score_date"] = str(latest_score) if latest_score else None
        tables_info["latest_real_signal_date"] = str(latest_signal) if latest_signal else None
        tables_info["score_batches"] = {str(r[0]): r[1] for r in score_batches}
        tables_info["signal_batches"] = {str(r[0]): r[1] for r in signal_batches}

        # Latest batch counts with real_calculated
        if latest_score:
            count = db.execute(text(
                f"SELECT COUNT(*) FROM stock_scores WHERE score_date='{latest_score}' AND score_source='real_calculated'"
            )).scalar()
            tables_info["latest_batch_real_score_count"] = count
        if latest_signal:
            count = db.execute(text(
                f"SELECT COUNT(*) FROM trade_signals WHERE signal_date='{latest_signal}' AND signal_source='real_calculated'"
            )).scalar()
            tables_info["latest_batch_real_signal_count"] = count

        # Field distributions
        # stock_scores ratings
        ratings = db.execute(text(
            "SELECT rating, COUNT(*) FROM stock_scores WHERE score_source='real_calculated' GROUP BY rating"
        )).fetchall()
        tables_info["stock_scores"]["rating_distribution"] = {r[0]: r[1] for r in ratings}

        # trade_signals signal_types
        signal_types = db.execute(text(
            "SELECT signal_type, COUNT(*) FROM trade_signals WHERE signal_source='real_calculated' GROUP BY signal_type"
        )).fetchall()
        tables_info["trade_signals"]["signal_type_distribution"] = {r[0]: r[1] for r in signal_types}

        # Stock market distribution
        markets = db.execute(text(
            "SELECT market, COUNT(*) FROM stocks GROUP BY market"
        )).fetchall()
        tables_info["stocks"]["market_distribution"] = {r[0]: r[1] for r in markets}

        evidence["tableStatistics"] = tables_info

        for k, v in tables_info.items():
            if isinstance(v, dict):
                print(f"  {k}: {v}")
            else:
                print(f"  {k}: {v}")
    finally:
        db.close()

    # ---- Indexes ----
    print("\n[2] Indexes")
    conn = engine.raw_connection()
    try:
        cursor = conn.cursor()
        index_info = {}
        for table in ["stocks", "stock_scores", "trade_signals"]:
            table_indexes = {}
            for row in cursor.execute(f"PRAGMA index_list('{table}')"):
                idx_name = row[1]
                idx_unique = bool(row[2])
                idx_origin = row[3]  # c=CREATE INDEX, u=UNIQUE, pk=PRIMARY KEY
                cols = []
                for ic in cursor.execute(f"PRAGMA index_info('{idx_name}')"):
                    cols.append({"seq": ic[0], "cid": ic[1], "name": ic[2]})
                table_indexes[idx_name] = {
                    "unique": idx_unique,
                    "origin": idx_origin,
                    "columns": cols,
                }
            index_info[table] = table_indexes
        evidence["indexes"] = index_info

        for table, idxs in index_info.items():
            print(f"  {table}:")
            for name, info in idxs.items():
                col_names = [c["name"] for c in info["columns"]]
                print(f"    {name}: {col_names} (unique={info['unique']}, origin={info['origin']})")
    finally:
        conn.close()

    # ---- EXPLAIN QUERY PLAN ----
    print("\n[3] EXPLAIN QUERY PLAN")
    conn = engine.raw_connection()
    try:
        cursor = conn.cursor()
        latest_sd = tables_info.get("latest_real_signal_date")
        latest_scd = tables_info.get("latest_real_score_date")

        plans = {}

        def _plan_rows(sql):
            rows = cursor.execute(sql).fetchall()
            return [{"id": r[0], "parent": r[1], "notused": r[2], "detail": r[3]} for r in rows]

        # Query 1: signals formal count
        plans["signals_formal_count"] = _plan_rows(
            f"EXPLAIN QUERY PLAN SELECT COUNT(*) FROM trade_signals JOIN stocks ON trade_signals.stock_id = stocks.id LEFT OUTER JOIN stock_scores ON stock_scores.stock_id = trade_signals.stock_id AND stock_scores.score_date = trade_signals.signal_date WHERE trade_signals.signal_source = 'real_calculated' AND trade_signals.signal_date = '{latest_sd}' AND trade_signals.signal_type IN ('BUY', 'ADD', 'WATCH')")

        # Query 2: signals formal items (with ORDER BY + LIMIT)
        plans["signals_formal_items"] = _plan_rows(
            f"EXPLAIN QUERY PLAN SELECT trade_signals.*, stocks.*, stock_scores.total_score FROM trade_signals JOIN stocks ON trade_signals.stock_id = stocks.id LEFT OUTER JOIN stock_scores ON stock_scores.stock_id = trade_signals.stock_id AND stock_scores.score_date = trade_signals.signal_date WHERE trade_signals.signal_source = 'real_calculated' AND trade_signals.signal_date = '{latest_sd}' AND trade_signals.signal_type IN ('BUY', 'ADD', 'WATCH') ORDER BY CASE WHEN trade_signals.signal_type = 'BUY' THEN 0 WHEN trade_signals.signal_type = 'ADD' THEN 1 WHEN trade_signals.signal_type = 'WATCH' THEN 2 ELSE 99 END ASC, trade_signals.signal_strength DESC, stock_scores.total_score DESC, stocks.symbol ASC LIMIT 20 OFFSET 0")

        # Query 3: signals risk items
        plans["signals_risk_items"] = _plan_rows(
            f"EXPLAIN QUERY PLAN SELECT trade_signals.*, stocks.*, stock_scores.total_score FROM trade_signals JOIN stocks ON trade_signals.stock_id = stocks.id LEFT OUTER JOIN stock_scores ON stock_scores.stock_id = trade_signals.stock_id AND stock_scores.score_date = trade_signals.signal_date WHERE trade_signals.signal_source = 'real_calculated' AND trade_signals.signal_date = '{latest_sd}' AND trade_signals.signal_type IN ('SELL', 'REDUCE', 'DATA_INSUFFICIENT') ORDER BY CASE WHEN trade_signals.signal_type = 'SELL' THEN 0 WHEN trade_signals.signal_type = 'REDUCE' THEN 1 WHEN trade_signals.signal_type = 'DATA_INSUFFICIENT' THEN 2 ELSE 99 END ASC, trade_signals.signal_strength DESC, stock_scores.total_score DESC, stocks.symbol ASC LIMIT 20 OFFSET 0")

        # Query 4: stocks base query EXPLAIN
        plans["stocks_base"] = _plan_rows(
            f"EXPLAIN QUERY PLAN SELECT stocks.id, ss.total_score FROM (SELECT stock_id, MAX(score_date) AS latest_score_date FROM stock_scores GROUP BY stock_id) ls JOIN stocks ON stocks.id = ls.stock_id JOIN stock_scores ss ON ss.stock_id = ls.stock_id AND ss.score_date = ls.latest_score_date WHERE stocks.status != 'DELETED' AND ss.score_source = 'real_calculated'")

        # Query 5: stocks count
        plans["stocks_count"] = _plan_rows(
            f"EXPLAIN QUERY PLAN SELECT COUNT(*) FROM (SELECT stock_id, MAX(score_date) AS latest_score_date FROM stock_scores GROUP BY stock_id) ls JOIN stocks ON stocks.id = ls.stock_id JOIN stock_scores ss ON ss.stock_id = ls.stock_id AND ss.score_date = ls.latest_score_date WHERE stocks.status != 'DELETED' AND ss.score_source = 'real_calculated'")

        # Query 6: stocks with ORDER + LIMIT
        plans["stocks_items_page1"] = _plan_rows(
            f"EXPLAIN QUERY PLAN SELECT stocks.id, stocks.symbol, ss.total_score FROM (SELECT stock_id, MAX(score_date) AS latest_score_date FROM stock_scores GROUP BY stock_id) ls JOIN stocks ON stocks.id = ls.stock_id JOIN stock_scores ss ON ss.stock_id = ls.stock_id AND ss.score_date = ls.latest_score_date WHERE stocks.status != 'DELETED' AND ss.score_source = 'real_calculated' ORDER BY ss.total_score DESC LIMIT 50 OFFSET 0")

        # Query 7: stocks keyword search
        plans["stocks_keyword_scan"] = _plan_rows(
            "EXPLAIN QUERY PLAN SELECT * FROM stocks WHERE stocks.status != 'DELETED' AND (stocks.symbol LIKE '%茅台%' OR stocks.name LIKE '%茅台%')")

        # Query 8: stocks rating + score range
        plans["stocks_filtered"] = _plan_rows(
            "EXPLAIN QUERY PLAN SELECT * FROM stock_scores WHERE score_source = 'real_calculated' AND rating = 'BUY' AND total_score >= 60 AND total_score <= 80")

        # Query 9: Batch lookup queries
        plans["batch_lookup_score"] = _plan_rows(
            "EXPLAIN QUERY PLAN SELECT MAX(score_date) FROM stock_scores WHERE score_source = 'real_calculated'")
        plans["batch_lookup_signal"] = _plan_rows(
            "EXPLAIN QUERY PLAN SELECT MAX(signal_date) FROM trade_signals WHERE signal_source = 'real_calculated'")

        evidence["queryPlans"] = plans

        for name, plan in plans.items():
            print(f"  {name}:")
            for row in plan:
                print(f"    {row}")
    finally:
        conn.close()

    # ---- SQL Timings (actual query execution) ----
    print("\n[4] Actual Query Timings (warm + 5 runs)")
    conn = engine.raw_connection()
    try:
        cursor = conn.cursor()
        timings = {}

        queries_to_test = {
            "signals_formal_count": (
                f"SELECT COUNT(*) FROM trade_signals "
                f"JOIN stocks ON trade_signals.stock_id = stocks.id "
                f"LEFT OUTER JOIN stock_scores ON stock_scores.stock_id = trade_signals.stock_id AND stock_scores.score_date = trade_signals.signal_date "
                f"WHERE trade_signals.signal_source = 'real_calculated' AND trade_signals.signal_date = '{latest_sd}' "
                f"AND trade_signals.signal_type IN ('BUY', 'ADD', 'WATCH')"
            ),
            "signals_formal_items_page1": (
                f"SELECT trade_signals.*, stocks.*, stock_scores.total_score FROM trade_signals "
                f"JOIN stocks ON trade_signals.stock_id = stocks.id "
                f"LEFT OUTER JOIN stock_scores ON stock_scores.stock_id = trade_signals.stock_id AND stock_scores.score_date = trade_signals.signal_date "
                f"WHERE trade_signals.signal_source = 'real_calculated' AND trade_signals.signal_date = '{latest_sd}' "
                f"AND trade_signals.signal_type IN ('BUY', 'ADD', 'WATCH') "
                f"ORDER BY CASE WHEN trade_signals.signal_type = 'BUY' THEN 0 WHEN trade_signals.signal_type = 'ADD' THEN 1 WHEN trade_signals.signal_type = 'WATCH' THEN 2 ELSE 99 END ASC, "
                f"trade_signals.signal_strength DESC, stock_scores.total_score DESC, stocks.symbol ASC LIMIT 20 OFFSET 0"
            ),
            "signals_risk_items_page1": (
                f"SELECT trade_signals.*, stocks.*, stock_scores.total_score FROM trade_signals "
                f"JOIN stocks ON trade_signals.stock_id = stocks.id "
                f"LEFT OUTER JOIN stock_scores ON stock_scores.stock_id = trade_signals.stock_id AND stock_scores.score_date = trade_signals.signal_date "
                f"WHERE trade_signals.signal_source = 'real_calculated' AND trade_signals.signal_date = '{latest_sd}' "
                f"AND trade_signals.signal_type IN ('SELL', 'REDUCE', 'DATA_INSUFFICIENT') "
                f"ORDER BY CASE WHEN trade_signals.signal_type = 'SELL' THEN 0 WHEN trade_signals.signal_type = 'REDUCE' THEN 1 WHEN trade_signals.signal_type = 'DATA_INSUFFICIENT' THEN 2 ELSE 99 END ASC, "
                f"trade_signals.signal_strength DESC, stock_scores.total_score DESC, stocks.symbol ASC LIMIT 20 OFFSET 0"
            ),
            "max_signal_date": (
                "SELECT MAX(signal_date) FROM trade_signals WHERE signal_source = 'real_calculated'"
            ),
            "max_score_date": (
                "SELECT MAX(score_date) FROM stock_scores WHERE score_source = 'real_calculated'"
            ),
            "signals_formal_count_simple": (
                f"SELECT COUNT(*) FROM trade_signals "
                f"WHERE trade_signals.signal_source = 'real_calculated' AND trade_signals.signal_date = '{latest_sd}' "
                f"AND trade_signals.signal_type IN ('BUY', 'ADD', 'WATCH')"
            ),
        }

        # Warm up
        for name, q in queries_to_test.items():
            cursor.execute(q).fetchall()

        # Measure
        for name, q in queries_to_test.items():
            times = []
            for _ in range(5):
                start = time.perf_counter()
                cursor.execute(q).fetchall()
                elapsed = (time.perf_counter() - start) * 1000
                times.append(elapsed)
            times.sort()
            timings[name] = {
                "min_ms": round(min(times), 2),
                "p50_ms": round(times[2], 2),
                "p95_ms": round(times[4], 2),
                "max_ms": round(max(times), 2),
                "avg_ms": round(sum(times) / len(times), 2),
            }
            print(f"  {name}: P50={timings[name]['p50_ms']}ms, P95={timings[name]['p95_ms']}ms")

        evidence["sqlTimings"] = timings
    finally:
        conn.close()

    # ---- Stocks main query timings ----
    print("\n[5] Stocks Main Query Timings")
    conn = engine.raw_connection()
    try:
        cursor = conn.cursor()

        # Stocks base query (the complex one with all subqueries)
        stocks_base_sql = f"""
        SELECT stocks.id, stocks.symbol, stocks.name, stocks.market, stocks.exchange, stocks.industry, stocks.status,
               ss.total_score, ss.quality_score, ss.valuation_score, ss.growth_score, ss.trend_score, ss.risk_score,
               ss.rating, ss.score_source, ss.score_date, ss.reason_summary,
               ts.signal_type, ts.signal_strength, ts.signal_source, ts.signal_date, ts.logic_json,
               dp.close, dp.pe, dp.pb, dp.trade_date, dp.turnover_rate
        FROM (
            SELECT stock_id, MAX(score_date) AS latest_score_date
            FROM stock_scores GROUP BY stock_id
        ) ls
        JOIN stocks ON stocks.id = ls.stock_id
        JOIN stock_scores ss ON ss.stock_id = ls.stock_id AND ss.score_date = ls.latest_score_date
        LEFT OUTER JOIN (
            SELECT stock_id, MAX(signal_date) AS latest_signal_date
            FROM trade_signals GROUP BY stock_id
        ) lsi ON lsi.stock_id = stocks.id
        LEFT OUTER JOIN trade_signals ts ON ts.stock_id = lsi.stock_id AND ts.signal_date = lsi.latest_signal_date
        LEFT OUTER JOIN (
            SELECT stock_id, MAX(trade_date) AS latest_trade_date
            FROM daily_prices GROUP BY stock_id
        ) lp ON lp.stock_id = stocks.id
        LEFT OUTER JOIN daily_prices dp ON dp.stock_id = lp.stock_id AND dp.trade_date = lp.latest_trade_date
        WHERE stocks.status != 'DELETED' AND ss.score_source = 'real_calculated'
        ORDER BY CASE WHEN ss.score_source = 'real_calculated' THEN 1 ELSE 0 END DESC,
                 ss.total_score DESC, ss.score_date DESC, stocks.symbol ASC
        LIMIT 50 OFFSET 0
        """

        # Warm up
        cursor.execute(stocks_base_sql).fetchall()

        times = []
        for _ in range(5):
            start = time.perf_counter()
            rows = cursor.execute(stocks_base_sql).fetchall()
            elapsed = (time.perf_counter() - start) * 1000
            times.append(elapsed)
        times.sort()
        print(f"  stocks_items_page1: P50={times[2]:.1f}ms, P95={times[4]:.1f}ms, rows={len(rows)}")

        # Stocks count
        stocks_count_sql = f"""
        SELECT COUNT(*)
        FROM (
            SELECT stock_id, MAX(score_date) AS latest_score_date
            FROM stock_scores GROUP BY stock_id
        ) ls
        JOIN stocks ON stocks.id = ls.stock_id
        JOIN stock_scores ss ON ss.stock_id = ls.stock_id AND ss.score_date = ls.latest_score_date
        WHERE stocks.status != 'DELETED' AND ss.score_source = 'real_calculated'
        """
        cursor.execute(stocks_count_sql).fetchall()  # warm
        times = []
        for _ in range(5):
            start = time.perf_counter()
            total = cursor.execute(stocks_count_sql).fetchone()[0]
            elapsed = (time.perf_counter() - start) * 1000
            times.append(elapsed)
        times.sort()
        print(f"  stocks_count: P50={times[2]:.1f}ms, P95={times[4]:.1f}ms, total={total}")

        # Stocks keyword search
        kw_sql = f"""
        SELECT stocks.id, stocks.symbol, stocks.name, stocks.market, stocks.exchange, stocks.industry, stocks.status,
               ss.total_score, ss.quality_score, ss.valuation_score, ss.growth_score, ss.trend_score, ss.risk_score,
               ss.rating, ss.score_source, ss.score_date, ss.reason_summary,
               ts.signal_type, ts.signal_strength, ts.signal_source, ts.signal_date, ts.logic_json,
               dp.close, dp.pe, dp.pb, dp.trade_date, dp.turnover_rate
        FROM (
            SELECT stock_id, MAX(score_date) AS latest_score_date
            FROM stock_scores GROUP BY stock_id
        ) ls
        JOIN stocks ON stocks.id = ls.stock_id
        JOIN stock_scores ss ON ss.stock_id = ls.stock_id AND ss.score_date = ls.latest_score_date
        LEFT OUTER JOIN (
            SELECT stock_id, MAX(signal_date) AS latest_signal_date
            FROM trade_signals GROUP BY stock_id
        ) lsi ON lsi.stock_id = stocks.id
        LEFT OUTER JOIN trade_signals ts ON ts.stock_id = lsi.stock_id AND ts.signal_date = lsi.latest_signal_date
        LEFT OUTER JOIN (
            SELECT stock_id, MAX(trade_date) AS latest_trade_date
            FROM daily_prices GROUP BY stock_id
        ) lp ON lp.stock_id = stocks.id
        LEFT OUTER JOIN daily_prices dp ON dp.stock_id = lp.stock_id AND dp.trade_date = lp.latest_trade_date
        WHERE stocks.status != 'DELETED' AND ss.score_source = 'real_calculated'
        AND (stocks.symbol LIKE '%茅台%' ESCAPE '\\' OR stocks.name LIKE '%茅台%' ESCAPE '\\')
        ORDER BY CASE WHEN ss.score_source = 'real_calculated' THEN 1 ELSE 0 END DESC,
                 ss.total_score DESC, ss.score_date DESC, stocks.symbol ASC
        LIMIT 50 OFFSET 0
        """
        cursor.execute(kw_sql).fetchall()
        times = []
        for _ in range(5):
            start = time.perf_counter()
            rows = cursor.execute(kw_sql).fetchall()
            elapsed = (time.perf_counter() - start) * 1000
            times.append(elapsed)
        times.sort()
        print(f"  stocks_keyword_茅台: P50={times[2]:.1f}ms, P95={times[4]:.1f}ms, rows={len(rows)}")

        # Deep offset
        for page, offset in [("page1", 0), ("page10", 450), ("page50", 2450)]:
            offset_sql = stocks_base_sql.replace("LIMIT 50 OFFSET 0", f"LIMIT 50 OFFSET {offset}")
            cursor.execute(offset_sql).fetchall()
            times = []
            for _ in range(5):
                start = time.perf_counter()
                rows = cursor.execute(offset_sql).fetchall()
                elapsed = (time.perf_counter() - start) * 1000
                times.append(elapsed)
            times.sort()
            print(f"  stocks_{page}: offset={offset}, P50={times[2]:.1f}ms, P95={times[4]:.1f}ms")

        # Similarly for signals deep offset
        sig_items_sql = queries_to_test["signals_formal_items_page1"]
        for page, offset in [("page1", 0), ("page10", 180), ("page50", 980)]:
            offset_sql = sig_items_sql.replace("LIMIT 20 OFFSET 0", f"LIMIT 20 OFFSET {offset}")
            cursor.execute(offset_sql).fetchall()
            times = []
            for _ in range(5):
                start = time.perf_counter()
                rows = cursor.execute(offset_sql).fetchall()
                elapsed = (time.perf_counter() - start) * 1000
                times.append(elapsed)
            times.sort()
            print(f"  signals_formal_{page}: offset={offset}, P50={times[2]:.1f}ms, P95={times[4]:.1f}ms")

    finally:
        conn.close()

    # ---- ORM-level timing breakdown ----
    print("\n[6] ORM-level timing breakdown (signals)")
    db = SessionLocal()
    try:
        from sqlalchemy import case, func

        REAL_SIGNAL_SOURCE = "real_calculated"
        FORMAL_TYPES = ("BUY", "ADD", "WATCH")
        RISK_TYPES = ("SELL", "REDUCE", "DATA_INSUFFICIENT")

        # Clear SQL log and measure phases
        sql_log.clear()

        t0 = time.perf_counter()

        # Phase 1: batch lookup
        t1 = time.perf_counter()
        latest_sig = db.query(func.max(TradeSignal.signal_date)).filter(
            TradeSignal.signal_source == REAL_SIGNAL_SOURCE
        ).scalar()
        t2 = time.perf_counter()

        # Phase 2: build query
        query = db.query(TradeSignal, Stock, StockScore.total_score).join(
            Stock, TradeSignal.stock_id == Stock.id
        ).outerjoin(
            StockScore,
            (StockScore.stock_id == TradeSignal.stock_id) & (StockScore.score_date == TradeSignal.signal_date)
        ).filter(
            TradeSignal.signal_source == REAL_SIGNAL_SOURCE,
            TradeSignal.signal_date == latest_sig,
            TradeSignal.signal_type.in_(list(FORMAL_TYPES))
        )

        # Phase 3: COUNT
        t3 = time.perf_counter()
        total = query.count()
        t4 = time.perf_counter()

        # Phase 4: items with ORDER + LIMIT
        _FORMAL_RANK = {"BUY": 0, "ADD": 1, "WATCH": 2}
        whens = [(TradeSignal.signal_type == k, v) for k, v in _FORMAL_RANK.items()]
        type_rank = case(*whens, else_=99)
        order_cols = [
            type_rank.asc(),
            TradeSignal.signal_strength.desc(),
            StockScore.total_score.desc().nullslast(),
            Stock.symbol.asc()
        ]

        t5 = time.perf_counter()
        results = query.order_by(*order_cols).offset(0).limit(20).all()
        t6 = time.perf_counter()

        # Phase 5: ORM row loop
        items = []
        for sig, stock, total_score in results:
            items.append({
                "symbol": stock.symbol,
                "name": stock.name,
                "market": stock.market,
                "signal_type": sig.signal_type,
                "total_score": total_score,
            })
        t7 = time.perf_counter()

        breakdown = {
            "signals_formal": {
                "batch_lookup_ms": round((t2 - t1) * 1000, 2),
                "query_build_ms": round((t3 - t2) * 1000, 2),
                "count_ms": round((t4 - t3) * 1000, 2),
                "order_build_ms": round((t5 - t4) * 1000, 2),
                "items_fetch_ms": round((t6 - t5) * 1000, 2),
                "orm_loop_ms": round((t7 - t6) * 1000, 2),
                "total_ms": round((t7 - t0) * 1000, 2),
                "sql_count": len([s for s in sql_log if s.get("duration_ms") is not None]),
                "total_items": total,
            }
        }

        print(f"  signals_formal: count={total}")
        print(f"    batch_lookup: {breakdown['signals_formal']['batch_lookup_ms']}ms")
        print(f"    count: {breakdown['signals_formal']['count_ms']}ms")
        print(f"    items_fetch: {breakdown['signals_formal']['items_fetch_ms']}ms")
        print(f"    orm_loop: {breakdown['signals_formal']['orm_loop_ms']}ms")
        print(f"    total: {breakdown['signals_formal']['total_ms']}ms")
        print(f"    SQL statements: {breakdown['signals_formal']['sql_count']}")

        evidence["ormTimings"] = breakdown

        # Also trace SQL statements from the ORM run
        sql_trace = []
        for entry in sql_log:
            if entry.get("duration_ms") is not None:
                sql_trace.append({
                    "sql": entry["sql"][:200],
                    "duration_ms": round(entry["duration_ms"], 3),
                })
        evidence["sqlTrace"] = sql_trace

        print("\n  SQL Trace:")
        for s in sql_trace:
            print(f"    [{s['duration_ms']:.1f}ms] {s['sql'][:120]}...")

    finally:
        db.close()

    # ---- Payload size estimation ----
    print("\n[7] Payload Sizes")
    # Estimate single item JSON sizes
    sample_signal_item = {
        "id": 1, "stock_id": 100, "symbol": "600519", "name": "贵州茅台",
        "market": "A_SHARE", "signal_type": "BUY", "signal_label": "买入",
        "signal_strength": 4, "suggested_position": 15.5, "entry_price": 1800.5,
        "target_price": 2200.0, "stop_loss_price": 1650.0, "holding_period": "3-6个月",
        "logic": {"total_score": 78.5, "reason": "综合评估看好"}, "risk": None,
        "status": "ACTIVE", "signal_date": "2026-07-08", "total_score": 78.5,
        "latest_close": 1850.0, "change_pct": 2.35, "signal_source": "real_calculated",
        "updated_at": "2026-07-08", "source_type": "研究信号", "source_name": "trade_signals"
    }
    sample_stock_item = {
        "stock_id": 100, "symbol": "600519", "name": "贵州茅台", "market": "A_SHARE",
        "exchange": "SH", "industry": "白酒", "rating": "BUY", "rating_label": "买入",
        "signal_type": "BUY", "signal_label": "买入", "signal_strength": 4,
        "total_score": 78.5, "quality_score": 23.0, "valuation_score": 15.0,
        "growth_score": 16.0, "trend_score": 16.0, "risk_score": 8.5,
        "latest_close": 1850.0, "change_pct": 2.35,
        "updated_at": "2026-07-08", "score_date": "2026-07-08", "signal_date": "2026-07-08",
        "reason_summary": "质量23 估值15 成长16 趋势16 风险9",
        "score_source": "real_calculated", "score_label": "正式评分",
        "risk_flags": ["估值偏高"], "coverage_level": "good", "readiness_label": "数据完整",
        "display_tier": "formal_real", "display_tier_label": "正式真实",
        "primary_low_score_reason": "评分结构正常", "blocking_reasons": []
    }

    sig_item_bytes = len(json.dumps(sample_signal_item, ensure_ascii=False).encode())
    stock_item_bytes = len(json.dumps(sample_stock_item, ensure_ascii=False).encode())

    # Estimate full response sizes
    sig_page_20 = sig_item_bytes * 20 + 5000  # items + metadata
    stock_page_50 = stock_item_bytes * 50 + 5000

    payload = {
        "signal_item_bytes": sig_item_bytes,
        "stock_item_bytes": stock_item_bytes,
        "signal_page_20_estimated_bytes": sig_page_20,
        "stock_page_50_estimated_bytes": stock_page_50,
        "signal_page_20_estimated_kb": round(sig_page_20 / 1024, 1),
        "stock_page_50_estimated_kb": round(stock_page_50 / 1024, 1),
    }
    evidence["payloadSizes"] = payload
    print(f"  Signal item: {sig_item_bytes} bytes")
    print(f"  Stock item: {stock_item_bytes} bytes")
    print(f"  Signal page (20 items): ~{payload['signal_page_20_estimated_kb']} KB")
    print(f"  Stock page (50 items): ~{payload['stock_page_50_estimated_kb']} KB")

    # ---- SQLite PRAGMAs ----
    print("\n[8] SQLite Configuration")
    conn = engine.raw_connection()
    try:
        cursor = conn.cursor()
        pragmas = {}
        for p in ["journal_mode", "synchronous", "busy_timeout", "cache_size", "temp_store",
                   "page_size", "page_count", "freelist_count", "mmap_size"]:
            try:
                val = cursor.execute(f"PRAGMA {p}").fetchone()
                pragmas[p] = val[0] if val else None
            except Exception:
                pragmas[p] = "ERROR"
        evidence["sqliteConfig"] = pragmas
        for k, v in pragmas.items():
            print(f"  {k}: {v}")
    finally:
        conn.close()

    # ---- Save evidence ----
    evidence_path = os.path.join(OUTPUT_DIR, "signal_stock_performance_evidence.json")

    # Custom JSON encoder for non-serializable types
    class EvidenceEncoder(json.JSONEncoder):
        def default(self, obj):
            if hasattr(obj, '__dict__'):
                return str(obj)
            return str(obj)

    with open(evidence_path, "w", encoding="utf-8") as f:
        json.dump(evidence, f, ensure_ascii=False, indent=2, cls=EvidenceEncoder, default=str)
    print(f"\nEvidence saved to: {evidence_path}")


if __name__ == "__main__":
    run()
