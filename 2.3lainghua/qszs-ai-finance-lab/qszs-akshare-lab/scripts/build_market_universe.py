# -*- coding: utf-8 -*-
"""Build A+H market universe from AKShare Sina (bypass eastmoney block)."""
import logging, os, sys, time
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import LOG_DIR, LOG_LEVEL, LOG_FORMAT
from app import storage
from app.normalizer import normalize_symbol

os.makedirs(LOG_DIR, exist_ok=True)
logging.basicConfig(level=getattr(logging, LOG_LEVEL, logging.INFO), format=LOG_FORMAT,
                    handlers=[logging.FileHandler(LOG_DIR / "build_universe.log", encoding="utf-8"),
                              logging.StreamHandler(sys.stderr)])
logger = logging.getLogger("build_universe")

DDL_UNIVERSE = """
CREATE TABLE IF NOT EXISTS market_universe (
    market TEXT NOT NULL CHECK(market IN ('A','HK')),
    code TEXT NOT NULL,
    raw_code TEXT,
    name TEXT,
    exchange TEXT,
    status TEXT DEFAULT 'ACTIVE',
    source TEXT,
    first_seen_at TEXT,
    last_seen_at TEXT,
    is_enabled INTEGER DEFAULT 1,
    notes TEXT,
    PRIMARY KEY (market, code)
);
"""


def build():
    storage.init_db()
    conn = storage.get_connection()
    conn.execute(DDL_UNIVERSE)
    conn.commit()

    now = datetime.now(timezone.utc).isoformat()

    # ── A-share ──
    logger.info("Fetching A-share universe via ak.stock_zh_a_spot()...")
    t0 = time.time()
    try:
        import akshare as ak
        import os as _os
        _os.environ['NO_PROXY'] = '*'
        df = ak.stock_zh_a_spot()
        elapsed = time.time() - t0
        logger.info("A-share: %d stocks, %.1fs", len(df), elapsed)

        count = 0
        for _, row in df.iterrows():
            raw_code = str(row.get("代码", ""))
            name = str(row.get("名称", ""))
            if not raw_code:
                continue
            # Normalize: sh600519→600519, sz000001→000001, bj920xxx→920xxx
            code = normalize_symbol(raw_code, "A")
            prefix = raw_code[:2]
            exchange = "SH" if prefix == "sh" else ("SZ" if prefix == "sz" else "BJ")
            market = "A"
            conn.execute(
                """INSERT OR REPLACE INTO market_universe
                   (market, code, raw_code, name, exchange, status, source, first_seen_at, last_seen_at)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (market, code, raw_code, name, exchange, "ACTIVE", "akshare_sina_spot", now, now)
            )
            count += 1
        conn.commit()
        logger.info("A-share universe: %d inserted", count)
    except Exception as e:
        logger.error("A-share universe failed: %s", e)

    # ── HK ──
    logger.info("Fetching HK universe via ak.stock_hk_spot()...")
    t0 = time.time()
    hk_ok = False
    try:
        import akshare as ak
        import os as _os
        _os.environ['NO_PROXY'] = '*'
        df = ak.stock_hk_spot()
        elapsed = time.time() - t0
        logger.info("HK: %d stocks, %.1fs", len(df), elapsed)

        count = 0
        for _, row in df.iterrows():
            code = str(row.get("代码", "")).zfill(5)
            name = str(row.get("名称", ""))
            if not code or code == "0":
                continue
            conn.execute(
                """INSERT OR REPLACE INTO market_universe
                   (market, code, name, exchange, status, source, first_seen_at, last_seen_at, notes)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                ("HK", code, name, "HKEX", "ACTIVE", "akshare_sina_hk_spot", now, now,
                 "source_coverage_may_not_be_complete_official_list")
            )
            count += 1
        conn.commit()
        hk_ok = count > 0
        logger.info("HK universe: %d inserted (source_coverage_unknown)", count)
    except Exception as e:
        logger.warning("HK universe via Sina failed: %s", e)

    # Fallback: if Sina HK failed, at minimum insert core 8 HK stocks
    if not hk_ok:
        logger.info("HK fallback: inserting core 8 HK stocks into universe")
        CORE_HK = [
            ("00700", "腾讯控股"), ("09988", "阿里巴巴-W"), ("03690", "美团-W"),
            ("01810", "小米集团-W"), ("00941", "中国移动"), ("00883", "中国海洋石油"),
            ("02318", "中国平安"), ("01299", "友邦保险"),
        ]
        for code, name in CORE_HK:
            conn.execute(
                """INSERT OR REPLACE INTO market_universe
                   (market, code, raw_code, name, exchange, status, source, first_seen_at, last_seen_at, notes)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                ("HK", code, code, name, "HKEX", "ACTIVE", "core_watchlist_fallback", now, now,
                 "HK_universe_incomplete_sina_rate_limited_only_core_pool")
            )
        conn.commit()
        logger.info("HK fallback: 8 core stocks inserted")

    # Summary
    for market in ("A", "HK"):
        cnt = conn.execute("SELECT COUNT(*) FROM market_universe WHERE market=?", (market,)).fetchone()[0]
        logger.info("market_universe[%s]: %d", market, cnt)


if __name__ == "__main__":
    build()
