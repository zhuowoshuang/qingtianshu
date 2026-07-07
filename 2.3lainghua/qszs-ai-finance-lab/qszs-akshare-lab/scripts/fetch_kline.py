# -*- coding: utf-8 -*-
"""
K线采集 (多源 fallback 版)
==========================
A股: akshare → tencent
港股: akshare → tencent
"""

import logging, os, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import LOG_DIR, LOG_LEVEL, LOG_FORMAT, KLINE_DEFAULT_ADJUST, load_watchlist, get_enabled_stocks
from app import storage, normalizer
from app.kline_router import fetch_a_kline, fetch_hk_kline
from app.storage import log_fetch, upsert_provider_stat

os.makedirs(LOG_DIR, exist_ok=True)
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format=LOG_FORMAT,
    handlers=[logging.FileHandler(LOG_DIR / "fetch_kline.log", encoding="utf-8"),
              logging.StreamHandler(sys.stderr)],
)
logger = logging.getLogger("fetch_kline")


def main():
    logger.info("=" * 60)
    logger.info("K线采集 (多源fallback) 开始")
    logger.info("=" * 60)

    storage.init_db()
    watchlist = load_watchlist()
    stocks = get_enabled_stocks(watchlist)
    a_stocks = [s for s in stocks if s["market"] == "A"]
    hk_stocks = [s for s in stocks if s["market"] == "HK"]
    logger.info("A=%d, HK=%d", len(a_stocks), len(hk_stocks))

    total = 0
    adjust = KLINE_DEFAULT_ADJUST

    for s in a_stocks + hk_stocks:
        code, market = s["code"], s["market"]
        logger.info("  [%s/%s] %s", market, code, s.get("name", ""))

        t0 = time.time()
        if market == "A":
            result = fetch_a_kline(code, adjust)
        else:
            result = fetch_hk_kline(code, adjust)
        elapsed_ms = int((time.time() - t0) * 1000)

        provider = result.get("provider_used", "unknown")
        fb_level = result.get("fallback_level", 99)
        success = result.get("success", False)

        upsert_provider_stat(
            provider_name=provider, market=market, data_type="kline_daily",
            success=success, latency_ms=elapsed_ms,
            error=result.get("error", "") if not success else None,
        )

        if success and result.get("data"):
            records = result["data"]
            normalized = []
            for r in records:
                nr = normalizer.normalize_kline(r, market,
                                                source=provider,
                                                source_function=f"kline_router.{provider}",
                                                adjust=adjust)
                nr["provider_used"] = provider
                nr["fallback_level"] = fb_level
                normalized.append(nr)

            count = storage.upsert_klines_batch(normalized)
            total += count
            logger.info("    ✅ %d bars via %s (L%d), %dms", count, provider, fb_level, elapsed_ms)
            log_fetch(code=code, market=market, data_type="kline_daily",
                      interface_name=provider, success=True, rows_count=count, elapsed_ms=elapsed_ms)
        else:
            err = result.get("error", "unknown")[:200]
            logger.warning("    ❌ %s (L%d): %s", provider, fb_level, err)
            log_fetch(code=code, market=market, data_type="kline_daily",
                      interface_name=provider, success=False,
                      error_type=provider, error_msg=err[:200], elapsed_ms=elapsed_ms)

    storage.upsert_cache_state("kline_daily_all", "kline_daily", 3600, total, False, True)
    logger.info("K线采集完成: %d 条", total)


if __name__ == "__main__":
    main()
