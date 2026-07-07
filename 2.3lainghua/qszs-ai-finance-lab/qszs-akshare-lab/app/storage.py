# -*- coding: utf-8 -*-
"""
qszs-akshare-lab SQLite 存储层
=============================
设计原则：
- 使用唯一键 (code, date) / (code, date, adjust) 实现 upsert。
- 所有表包含 fetched_at 时间戳，区分数据时间 vs 采集时间。
- raw_probes 表保存接口探测原始结果，不修改任何数据。
- fetch_log 记录每次接口调用的成/败/耗时/错误。
- cache_state 记录快照缓存的 TTL / stale 状态。
"""

import json
import logging
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.config import DB_PATH

logger = logging.getLogger(__name__)

# ── DDL ────────────────────────────────────────────────────

DDL_RAW_PROBES = """
CREATE TABLE IF NOT EXISTS raw_probes (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    interface_name  TEXT NOT NULL,
    call_args       TEXT,
    success         INTEGER NOT NULL DEFAULT 0,
    columns_json    TEXT,
    head3_json      TEXT,
    shape_row       INTEGER,
    shape_col       INTEGER,
    elapsed_ms      INTEGER,
    error_type      TEXT,
    error_msg       TEXT,
    source_module   TEXT,
    probed_at       TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

DDL_SNAPSHOTS = """
CREATE TABLE IF NOT EXISTS snapshots (
    code            TEXT NOT NULL,
    name            TEXT,
    market          TEXT NOT NULL CHECK(market IN ('A','HK')),
    price           REAL,
    change_pct      REAL,
    volume          REAL,
    amount          REAL,
    turnover_rate   REAL,
    volume_ratio    REAL,
    pe_ratio        REAL,
    pb_ratio        REAL,
    total_market_cap  REAL,
    float_market_cap  REAL,
    high            REAL,
    low             REAL,
    open_price      REAL,
    pre_close       REAL,
    amplitude       REAL,
    source          TEXT,
    source_function TEXT,
    provider_timestamp TEXT,
    provider_used   TEXT,
    fallback_level  INTEGER DEFAULT 0,
    field_confidence TEXT CHECK(field_confidence IN ('HIGH','MEDIUM','LOW')),
    is_realtime_snapshot INTEGER DEFAULT 1,
    is_kline_fallback    INTEGER DEFAULT 0,
    unit_map        TEXT,
    unit_status     TEXT DEFAULT 'INFERRED',
    missing_fields  TEXT,
    fetched_at      TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (market, code)
);
"""

DDL_KLINE_DAILY = """
CREATE TABLE IF NOT EXISTS kline_daily (
    code            TEXT NOT NULL,
    market          TEXT NOT NULL CHECK(market IN ('A','HK')),
    trade_date      TEXT NOT NULL,
    open            REAL,
    high            REAL,
    low             REAL,
    close           REAL,
    volume          REAL,
    amount          REAL,
    pct_chg         REAL,
    adjust          TEXT NOT NULL DEFAULT 'qfq',
    source          TEXT,
    source_function TEXT,
    unit_map        TEXT,
    missing_fields  TEXT,
    fetched_at      TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (market, code, trade_date, adjust)
);
"""

DDL_DATA_QUALITY = """
CREATE TABLE IF NOT EXISTS data_quality (
    code                TEXT NOT NULL,
    market              TEXT NOT NULL CHECK(market IN ('A','HK')),
    snapshot_status     TEXT,
    kline_status        TEXT,
    overall_status      TEXT,
    readiness_level     TEXT,
    missing_fields      TEXT,
    stale_fields        TEXT,
    abnormal_fields     TEXT,
    delay_minutes       INTEGER,
    delay_trading_days  INTEGER,
    cache_status        TEXT,
    conclusion          TEXT,
    updated_at          TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (code, market)
);
"""

DDL_FETCH_LOG = """
CREATE TABLE IF NOT EXISTS fetch_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    code            TEXT,
    market          TEXT,
    data_type       TEXT NOT NULL,
    interface_name  TEXT,
    success         INTEGER NOT NULL DEFAULT 0,
    rows_count      INTEGER,
    elapsed_ms      INTEGER,
    error_type      TEXT,
    error_msg       TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

DDL_CACHE_STATE = """
CREATE TABLE IF NOT EXISTS cache_state (
    cache_key       TEXT NOT NULL PRIMARY KEY,
    data_type       TEXT NOT NULL,
    ttl_seconds     INTEGER,
    cached_at       TEXT,
    expires_at      TEXT,
    is_stale        INTEGER NOT NULL DEFAULT 0,
    is_used         INTEGER NOT NULL DEFAULT 0,
    record_count    INTEGER,
    updated_at      TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

DDL_PROVIDER_STATS = """
CREATE TABLE IF NOT EXISTS provider_stats (
    provider_name   TEXT NOT NULL,
    market          TEXT NOT NULL,
    data_type       TEXT NOT NULL,
    success_count   INTEGER NOT NULL DEFAULT 0,
    failure_count   INTEGER NOT NULL DEFAULT 0,
    avg_latency_ms  REAL,
    last_success_at TEXT,
    last_failure_at TEXT,
    last_error      TEXT,
    consecutive_failures INTEGER DEFAULT 0,
    updated_at      TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (provider_name, market, data_type)
);
"""

ALL_DDLS = [DDL_RAW_PROBES, DDL_SNAPSHOTS, DDL_KLINE_DAILY, DDL_DATA_QUALITY, DDL_FETCH_LOG, DDL_CACHE_STATE, DDL_PROVIDER_STATS]

DDL_FIELD_COVERAGE = """
CREATE TABLE IF NOT EXISTS field_coverage (
    market TEXT NOT NULL,
    code TEXT NOT NULL,
    data_type TEXT NOT NULL,
    field_name TEXT NOT NULL,
    is_available INTEGER NOT NULL DEFAULT 0,
    value_sample TEXT,
    source TEXT,
    provider_used TEXT,
    missing_reason TEXT,
    unit_status TEXT DEFAULT 'INFERRED',
    latest_data_date TEXT,
    fetched_at TEXT DEFAULT (datetime('now')),
    confidence_level TEXT DEFAULT 'MEDIUM',
    PRIMARY KEY (market, code, data_type, field_name)
);
"""

DDL_COVERAGE_SUMMARY = """
CREATE TABLE IF NOT EXISTS coverage_audit_summary (
    market TEXT NOT NULL,
    data_type TEXT NOT NULL,
    field_name TEXT NOT NULL,
    total_symbols INTEGER,
    checked_count INTEGER DEFAULT 0,
    not_checked_count INTEGER DEFAULT 0,
    available_count INTEGER,
    truly_missing_count INTEGER DEFAULT 0,
    universe_coverage_pct REAL,
    checked_coverage_pct REAL,
    ready_count INTEGER DEFAULT 0,
    partial_count INTEGER DEFAULT 0,
    not_ready_count INTEGER DEFAULT 0,
    generated_at TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (market, data_type, field_name)
);
"""

# ── 连接管理 ───────────────────────────────────────────────

_connection: Optional[sqlite3.Connection] = None


def get_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    """获取数据库连接（模块级单例）。"""
    global _connection
    if _connection is not None:
        try:
            _connection.execute("SELECT 1")
            return _connection
        except sqlite3.ProgrammingError:
            _connection = None
    path = db_path or DB_PATH
    _connection = sqlite3.connect(str(path))
    _connection.row_factory = sqlite3.Row
    _connection.execute("PRAGMA journal_mode=WAL")
    _connection.execute("PRAGMA busy_timeout=5000")
    _connection.execute("PRAGMA foreign_keys=ON")
    return _connection


def close_connection() -> None:
    global _connection
    if _connection is not None:
        try:
            _connection.close()
        except Exception:
            pass
        _connection = None


def init_db(db_path: Optional[str] = None) -> sqlite3.Connection:
    """初始化数据库：建表。可重复执行（IF NOT EXISTS）。"""
    conn = get_connection(db_path)
    for ddl in ALL_DDLS:
        conn.execute(ddl)
    # Extra DDLs added later
    for ddl in [DDL_FIELD_COVERAGE, DDL_COVERAGE_SUMMARY]:
        conn.execute(ddl)
    conn.commit()
    logger.info("数据库初始化完成: %s", db_path or DB_PATH)
    return conn


# ── raw_probes ─────────────────────────────────────────────

def save_raw_probe(interface_name: str, success: bool, columns: Optional[List[str]],
                   head3: Optional[List[Dict]], shape: Optional[Tuple[int, int]],
                   elapsed_ms: int, error_type: Optional[str] = None,
                   error_msg: Optional[str] = None, call_args: Optional[str] = None,
                   source_module: Optional[str] = None) -> int:
    conn = get_connection()
    row = {
        "interface_name": interface_name,
        "call_args": call_args,
        "success": 1 if success else 0,
        "columns_json": json.dumps(columns, ensure_ascii=False) if columns else None,
        "head3_json": json.dumps(head3, ensure_ascii=False, default=str) if head3 else None,
        "shape_row": shape[0] if shape else None,
        "shape_col": shape[1] if shape else None,
        "elapsed_ms": elapsed_ms,
        "error_type": error_type,
        "error_msg": error_msg,
        "source_module": source_module,
    }
    cur = conn.execute(
        """INSERT INTO raw_probes (interface_name, call_args, success, columns_json, head3_json,
           shape_row, shape_col, elapsed_ms, error_type, error_msg, source_module)
           VALUES (:interface_name, :call_args, :success, :columns_json, :head3_json,
           :shape_row, :shape_col, :elapsed_ms, :error_type, :error_msg, :source_module)""",
        row
    )
    conn.commit()
    return cur.lastrowid


# ── snapshots ──────────────────────────────────────────────

def upsert_snapshot(record: Dict[str, Any]) -> None:
    """写入或更新一条快照记录。唯一键: (market, code)。"""
    conn = get_connection()
    required = ["code", "market"]
    for k in required:
        if k not in record:
            raise ValueError(f"snapshots 缺少必填字段: {k}")

    columns = [
        "code", "name", "market", "price", "change_pct", "volume", "amount",
        "turnover_rate", "volume_ratio", "pe_ratio", "pb_ratio",
        "total_market_cap", "float_market_cap", "high", "low", "open_price",
        "pre_close", "amplitude", "source", "source_function",
        "provider_timestamp", "provider_used", "fallback_level",
        "field_confidence", "is_realtime_snapshot", "is_kline_fallback",
        "unit_map", "unit_status", "missing_fields"
    ]
    placeholders = {c: record.get(c) for c in columns}
    placeholders["unit_map"] = json.dumps(record.get("unit_map"), ensure_ascii=False) if record.get("unit_map") else None
    placeholders["missing_fields"] = json.dumps(record.get("missing_fields"), ensure_ascii=False) if record.get("missing_fields") else None

    set_clause = ", ".join(f"{c}=excluded.{c}" for c in columns if c not in ("code", "market"))
    sql = f"""
        INSERT INTO snapshots ({', '.join(columns)})
        VALUES ({', '.join(':' + c for c in columns)})
        ON CONFLICT(market, code) DO UPDATE SET {set_clause}
    """
    conn.execute(sql, placeholders)
    conn.commit()


def upsert_snapshots_batch(records: List[Dict[str, Any]]) -> int:
    """批量写入快照。返回写入行数。"""
    count = 0
    for rec in records:
        upsert_snapshot(rec)
        count += 1
    return count


def get_snapshot(code: str, market: str) -> Optional[Dict]:
    conn = get_connection()
    row = conn.execute(
        "SELECT * FROM snapshots WHERE code=? AND market=?", (code, market)
    ).fetchone()
    return dict(row) if row else None


# ── kline_daily ────────────────────────────────────────────

def upsert_kline(record: Dict[str, Any]) -> None:
    """写入或更新一条日K线。唯一键: (market, code, trade_date, adjust)。"""
    conn = get_connection()
    required = ["code", "market", "trade_date"]
    for k in required:
        if k not in record:
            raise ValueError(f"kline_daily 缺少必填字段: {k}")
    if not record.get("code") or record["code"] == "":
        raise ValueError("kline_daily code 为空, 拒绝写入")

    columns = [
        "code", "market", "trade_date", "open", "high", "low", "close",
        "volume", "amount", "pct_chg", "adjust", "source", "source_function",
        "unit_map", "missing_fields"
    ]
    placeholders = {c: record.get(c) for c in columns}
    placeholders.setdefault("adjust", "qfq")
    placeholders["unit_map"] = json.dumps(record.get("unit_map"), ensure_ascii=False) if record.get("unit_map") else None
    placeholders["missing_fields"] = json.dumps(record.get("missing_fields"), ensure_ascii=False) if record.get("missing_fields") else None

    set_clause = ", ".join(f"{c}=excluded.{c}" for c in columns if c not in ("market", "code", "trade_date", "adjust"))
    sql = f"""
        INSERT INTO kline_daily ({', '.join(columns)})
        VALUES ({', '.join(':' + c for c in columns)})
        ON CONFLICT(market, code, trade_date, adjust) DO UPDATE SET {set_clause}
    """
    conn.execute(sql, placeholders)
    conn.commit()


def upsert_klines_batch(records: List[Dict[str, Any]]) -> int:
    count = 0
    for rec in records:
        upsert_kline(rec)
        count += 1
    return count


def get_kline_count(code: str, market: str) -> int:
    conn = get_connection()
    row = conn.execute(
        "SELECT COUNT(*) as cnt FROM kline_daily WHERE code=? AND market=?",
        (code, market)
    ).fetchone()
    return row["cnt"] if row else 0


def get_latest_kline_date(code: str, market: str) -> Optional[str]:
    conn = get_connection()
    row = conn.execute(
        "SELECT MAX(trade_date) as dt FROM kline_daily WHERE code=? AND market=?",
        (code, market)
    ).fetchone()
    return row["dt"] if row else None


def get_recent_klines(code: str, market: str, limit: int = 5) -> List[Dict]:
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM kline_daily WHERE code=? AND market=? ORDER BY trade_date DESC LIMIT ?",
        (code, market, limit)
    ).fetchall()
    return [dict(r) for r in rows]


# ── data_quality ───────────────────────────────────────────

def upsert_quality(record: Dict[str, Any]) -> None:
    conn = get_connection()
    columns = [
        "code", "market", "snapshot_status", "kline_status", "overall_status",
        "missing_fields", "stale_fields", "abnormal_fields", "delay_minutes",
        "delay_trading_days", "cache_status", "conclusion"
    ]
    placeholders = {c: record.get(c) for c in columns}
    for json_field in ("missing_fields", "stale_fields", "abnormal_fields"):
        placeholders[json_field] = json.dumps(record.get(json_field), ensure_ascii=False) if record.get(json_field) else None

    set_clause = ", ".join(f"{c}=excluded.{c}" for c in columns if c not in ("code", "market"))
    sql = f"""
        INSERT INTO data_quality ({', '.join(columns)}, updated_at)
        VALUES ({', '.join(':' + c for c in columns)}, datetime('now'))
        ON CONFLICT(code, market) DO UPDATE SET {set_clause}, updated_at=excluded.updated_at
    """
    conn.execute(sql, placeholders)
    conn.commit()


def get_all_quality() -> List[Dict]:
    conn = get_connection()
    rows = conn.execute("SELECT * FROM data_quality ORDER BY market, code").fetchall()
    return [dict(r) for r in rows]


# ── fetch_log ──────────────────────────────────────────────

def log_fetch(code: Optional[str], market: Optional[str], data_type: str,
              interface_name: str, success: bool, rows_count: Optional[int] = None,
              elapsed_ms: Optional[int] = None, error_type: Optional[str] = None,
              error_msg: Optional[str] = None) -> int:
    conn = get_connection()
    cur = conn.execute(
        """INSERT INTO fetch_log (code, market, data_type, interface_name, success,
           rows_count, elapsed_ms, error_type, error_msg)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (code, market, data_type, interface_name, 1 if success else 0,
         rows_count, elapsed_ms, error_type, error_msg)
    )
    conn.commit()
    return cur.lastrowid


# ── cache_state ────────────────────────────────────────────

def upsert_cache_state(cache_key: str, data_type: str, ttl_seconds: int,
                       record_count: Optional[int] = None, is_stale: bool = False,
                       is_used: bool = False) -> None:
    conn = get_connection()
    now = datetime.now(timezone.utc).isoformat()
    expires = None
    if ttl_seconds > 0:
        from datetime import timedelta
        expires = (datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)).isoformat()
    conn.execute(
        """INSERT INTO cache_state (cache_key, data_type, ttl_seconds, cached_at, expires_at,
           is_stale, is_used, record_count)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(cache_key) DO UPDATE SET
           ttl_seconds=excluded.ttl_seconds, cached_at=excluded.cached_at,
           expires_at=excluded.expires_at, is_stale=excluded.is_stale,
           is_used=excluded.is_used, record_count=excluded.record_count,
           updated_at=datetime('now')""",
        (cache_key, data_type, ttl_seconds, now, expires, 1 if is_stale else 0,
         1 if is_used else 0, record_count)
    )
    conn.commit()


# ── provider_stats ────────────────────────────────────────

def upsert_provider_stat(provider_name: str, market: str, data_type: str,
                         success: bool, latency_ms: int = 0,
                         error: Optional[str] = None) -> None:
    """更新 provider 稳定性统计。"""
    conn = get_connection()
    now = datetime.now(timezone.utc).isoformat()

    existing = conn.execute(
        "SELECT success_count, failure_count, avg_latency_ms, consecutive_failures FROM provider_stats WHERE provider_name=? AND market=? AND data_type=?",
        (provider_name, market, data_type)
    ).fetchone()

    if existing:
        sc = existing["success_count"]
        fc = existing["failure_count"]
        old_avg = existing["avg_latency_ms"] or 0
        total_calls = sc + fc + 1

        if success:
            sc += 1
            new_avg = (old_avg * (total_calls - 1) + latency_ms) / total_calls
            conn.execute(
                """UPDATE provider_stats SET success_count=?, avg_latency_ms=?,
                   last_success_at=?, consecutive_failures=0, updated_at=?
                   WHERE provider_name=? AND market=? AND data_type=?""",
                (sc, new_avg, now, now, provider_name, market, data_type)
            )
        else:
            fc += 1
            cf = existing["consecutive_failures"] + 1
            conn.execute(
                """UPDATE provider_stats SET failure_count=?, last_failure_at=?,
                   last_error=?, consecutive_failures=?, updated_at=?
                   WHERE provider_name=? AND market=? AND data_type=?""",
                (fc, now, error, cf, now, provider_name, market, data_type)
            )
    else:
        conn.execute(
            """INSERT INTO provider_stats (provider_name, market, data_type,
               success_count, failure_count, avg_latency_ms, last_success_at,
               last_failure_at, last_error, consecutive_failures)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (provider_name, market, data_type,
             1 if success else 0, 0 if success else 1,
             float(latency_ms) if success else None,
             now if success else None,
             now if not success else None,
             error if not success else None,
             0 if success else 1)
        )
    conn.commit()
