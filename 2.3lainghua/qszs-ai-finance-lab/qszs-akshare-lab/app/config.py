# -*- coding: utf-8 -*-
"""
qszs-akshare-lab 全局配置
======================
设计原则：所有可调参数集中管理，不硬编码在业务模块中。
"""

import json
import os
from pathlib import Path
from typing import Dict, List, Optional

# ── 项目根目录 ─────────────────────────────────────────────
ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
REPORTS_DIR = ROOT_DIR / "reports"

# ── 数据库路径 ─────────────────────────────────────────────
DB_PATH = os.getenv("QSZS_DB_PATH", str(DATA_DIR / "qszs.db"))

# ── 股票池路径 ─────────────────────────────────────────────
WATCHLIST_PATH = os.getenv("QSZS_WATCHLIST_PATH", str(DATA_DIR / "watchlist.json"))

# ── 缓存配置 ───────────────────────────────────────────────
CACHE_ENABLED = os.getenv("QSZS_CACHE_ENABLED", "true").lower() == "true"
CACHE_TTL_SECONDS = int(os.getenv("QSZS_CACHE_TTL", "1200"))          # 默认 20 分钟
CACHE_STALE_TTL_SECONDS = int(os.getenv("QSZS_CACHE_STALE_TTL", "3600"))  # 过期但可用 1 小时

# ── 请求配置 ───────────────────────────────────────────────
REQUEST_TIMEOUT_SECONDS = int(os.getenv("QSZS_REQUEST_TIMEOUT", "15"))
REQUEST_MAX_RETRIES = int(os.getenv("QSZS_REQUEST_MAX_RETRIES", "3"))
REQUEST_RETRY_BACKOFF_MIN = float(os.getenv("QSZS_REQUEST_RETRY_BACKOFF_MIN", "1.0"))
REQUEST_RETRY_BACKOFF_MAX = float(os.getenv("QSZS_REQUEST_RETRY_BACKOFF_MAX", "10.0"))
REQUEST_SLEEP_MIN = float(os.getenv("QSZS_REQUEST_SLEEP_MIN", "1.0"))
REQUEST_SLEEP_MAX = float(os.getenv("QSZS_REQUEST_SLEEP_MAX", "3.0"))

# ── 交易日配置 ─────────────────────────────────────────────
ALLOW_NON_TRADING_DAY_REFRESH = os.getenv("QSZS_ALLOW_NON_TRADING_DAY", "false").lower() == "true"

# ── K线配置 ────────────────────────────────────────────────
KLINE_DEFAULT_DAYS = int(os.getenv("QSZS_KLINE_DAYS", "120"))
KLINE_MIN_BARS_THRESHOLD = int(os.getenv("QSZS_KLINE_MIN_BARS", "60"))
KLINE_DEFAULT_ADJUST = os.getenv("QSZS_KLINE_ADJUST", "qfq")

# ── 快照配置 ───────────────────────────────────────────────
SNAPSHOT_STALE_MINUTES = int(os.getenv("QSZS_SNAPSHOT_STALE_MINUTES", "30"))
SNAPSHOT_HK_FALLBACK_ENABLED = os.getenv("QSZS_HK_FALLBACK_ENABLED", "true").lower() == "true"

# ── 数据质量配置 ───────────────────────────────────────────
QUALITY_SNAPSHOT_CORE_FIELDS = [
    "price", "change_pct"
]
QUALITY_SNAPSHOT_EXTENDED_FIELDS = [
    "volume", "amount", "pe_ratio", "pb_ratio", "total_market_cap", "float_market_cap",
    "turnover_rate"
]
QUALITY_KLINE_CORE_FIELDS = [
    "open", "high", "low", "close", "volume"
]
QUALITY_KLINE_EXTENDED_FIELDS = [
    "amount", "pct_chg"
]
QUALITY_KLINE_FRESHNESS_DAYS = 3
QUALITY_FINANCIAL_FRESHNESS_QUARTERS = 4

# ── 日志配置 ───────────────────────────────────────────────
LOG_DIR = DATA_DIR / "logs"
LOG_LEVEL = os.getenv("QSZS_LOG_LEVEL", "INFO")
LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"

# ── Probe 配置 ──────────────────────────────────────────────
PROBE_DIR = DATA_DIR / "probes"

# ── 输出报告配置 ───────────────────────────────────────────
DAILY_REPORT_DIR = REPORTS_DIR / "daily"
AUDIT_REPORT_PATH = REPORTS_DIR / "universe_data_quality_audit.md"
PROBE_REPORT_PATH = REPORTS_DIR / "probe_akshare_result.md"


def load_watchlist(path: Optional[str] = None) -> Dict:
    """加载股票池配置。"""
    p = path or WATCHLIST_PATH
    with open(p, "r", encoding="utf-8") as fh:
        return json.load(fh)


def get_enabled_stocks(watchlist: Optional[Dict] = None) -> List[Dict]:
    """返回所有 enabled=True 的股票列表。"""
    if watchlist is None:
        watchlist = load_watchlist()
    stocks = []
    for market_key in ("a_share", "hk_share"):
        for s in watchlist.get("stocks", {}).get(market_key, []):
            if s.get("enabled", True):
                stocks.append(s)
    return stocks


def get_config_summary() -> Dict:
    """返回配置摘要，用于报告 header。"""
    return {
        "db_path": DB_PATH,
        "watchlist_path": WATCHLIST_PATH,
        "cache_enabled": CACHE_ENABLED,
        "cache_ttl_seconds": CACHE_TTL_SECONDS,
        "request_timeout": REQUEST_TIMEOUT_SECONDS,
        "request_max_retries": REQUEST_MAX_RETRIES,
        "request_sleep_range": f"{REQUEST_SLEEP_MIN}-{REQUEST_SLEEP_MAX}s",
        "allow_non_trading_day": ALLOW_NON_TRADING_DAY_REFRESH,
        "kline_default_days": KLINE_DEFAULT_DAYS,
        "kline_min_bars": KLINE_MIN_BARS_THRESHOLD,
        "kline_adjust": KLINE_DEFAULT_ADJUST,
        "snapshot_stale_minutes": SNAPSHOT_STALE_MINUTES,
    }
