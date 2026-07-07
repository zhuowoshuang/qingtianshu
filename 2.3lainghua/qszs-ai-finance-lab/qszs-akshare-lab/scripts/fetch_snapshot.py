# -*- coding: utf-8 -*-
"""
qszs-akshare-lab 快照采集脚本 (多源 fallback 版)
=============================================
使用 market_snapshot_router 的多级 fallback 链采集快照。
A股: tencent_direct → sina_direct → kline_fallback
港股: sina_hk_direct → kline_fallback
"""

import logging
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import LOG_DIR, LOG_LEVEL, LOG_FORMAT, load_watchlist, get_enabled_stocks
from app import storage
from app.market_snapshot_router import fetch_a_share_snapshots, fetch_hk_share_snapshots

os.makedirs(LOG_DIR, exist_ok=True)
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format=LOG_FORMAT,
    handlers=[
        logging.FileHandler(LOG_DIR / "fetch_snapshot.log", encoding="utf-8"),
        logging.StreamHandler(sys.stderr),
    ],
)
logger = logging.getLogger("fetch_snapshot")


def main():
    logger.info("=" * 60)
    logger.info("qszs-akshare-lab 快照采集 (多源 fallback) 开始")
    logger.info("=" * 60)

    storage.init_db()

    watchlist = load_watchlist()
    stocks = get_enabled_stocks(watchlist)
    a_codes = [s["code"] for s in stocks if s["market"] == "A"]
    hk_codes = [s["code"] for s in stocks if s["market"] == "HK"]
    logger.info("股票池: A股=%d, 港股=%d", len(a_codes), len(hk_codes))

    total_count = 0

    # ── A股多源路由 ──
    logger.info(">>> A股快照 (tencent→sina→kline_fallback)...")
    t0 = time.time()
    a_records = fetch_a_share_snapshots(a_codes)
    a_elapsed = int((time.time() - t0) * 1000)

    a_success = [r for r in a_records if r.get("price") is not None]
    a_ok = len(a_success)
    logger.info("A股快照: %d/%d 有可用价格, %dms", a_ok, len(a_codes), a_elapsed)

    for rec in a_records:
        storage.upsert_snapshot(rec)
        total_count += 1

    providers = {}
    for r in a_records:
        pu = r.get("provider_used", "unknown")
        providers[pu] = providers.get(pu, 0) + 1
    for pu, cnt in providers.items():
        storage.log_fetch(
            code=None, market="A", data_type="snapshot",
            interface_name=pu, success=True, rows_count=cnt,
            elapsed_ms=a_elapsed,
        )
        logger.info("  provider=%s: %d 只", pu, cnt)

    # ── 港股多源路由 ──
    logger.info(">>> 港股快照 (sina_hk→kline_fallback)...")
    t0 = time.time()
    hk_records = fetch_hk_share_snapshots(hk_codes)
    hk_elapsed = int((time.time() - t0) * 1000)

    hk_success = [r for r in hk_records if r.get("price") is not None]
    hk_ok = len(hk_success)
    logger.info("港股快照: %d/%d 有可用价格, %dms", hk_ok, len(hk_codes), hk_elapsed)

    for rec in hk_records:
        storage.upsert_snapshot(rec)
        total_count += 1

    hk_providers = {}
    for r in hk_records:
        pu = r.get("provider_used", "unknown")
        hk_providers[pu] = hk_providers.get(pu, 0) + 1
    for pu, cnt in hk_providers.items():
        storage.log_fetch(
            code=None, market="HK", data_type="snapshot",
            interface_name=pu, success=True, rows_count=cnt,
            elapsed_ms=hk_elapsed,
        )

    storage.upsert_cache_state(
        cache_key="snapshot_all", data_type="snapshot",
        ttl_seconds=1200, record_count=total_count,
        is_stale=False, is_used=True,
    )

    logger.info("快照采集完成: 共入库 %d 条 (A=%d HK=%d)", total_count, a_ok, hk_ok)


if __name__ == "__main__":
    main()
