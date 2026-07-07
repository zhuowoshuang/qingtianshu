# -*- coding: utf-8 -*-
"""
qszs-akshare-lab AKShare 数据提供层
==================================
设计原则：
- 每个函数及时返回 raw DataFrame，不做任何字段修改。
- timeout + retry 通过 tenacity 实现（借鉴 daily_stock_analysis akshare_fetcher.py:443-448）。
- 所有函数返回结构化结果 (success, data, error, elapsed_ms)。
- probe_* 函数只探测不采集；get_* 函数用于正式采集。
- 交易日判断借鉴 akshare-stock-data-fetcher stock_zh_a_spot_em.py:12-21。
"""

import logging
import os
import random
import time
from contextlib import contextmanager
from datetime import datetime, date
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import requests as _requests
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
    before_sleep_log,
)

from app.config import (
    REQUEST_TIMEOUT_SECONDS,
    REQUEST_MAX_RETRIES,
    REQUEST_RETRY_BACKOFF_MIN,
    REQUEST_RETRY_BACKOFF_MAX,
    REQUEST_SLEEP_MIN,
    REQUEST_SLEEP_MAX,
    ALLOW_NON_TRADING_DAY_REFRESH,
    CACHE_TTL_SECONDS,
    KLINE_DEFAULT_DAYS,
)

logger = logging.getLogger(__name__)

# ── User-Agent 池（借鉴 daily_stock_analysis akshare_fetcher.py:70-76）──
USER_AGENTS = [
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0',
]

# ── 结构化返回类型 ─────────────────────────────────────────

def _make_result(success: bool, data: Any = None, error: Optional[str] = None,
                 error_type: Optional[str] = None, elapsed_ms: int = 0) -> Dict:
    return {
        "success": success,
        "data": data,
        "error": error,
        "error_type": error_type,
        "elapsed_ms": elapsed_ms,
    }


# ── 代理绕过上下文 ─────────────────────────────────────────

_SPOT_EM_DISABLE_PROXY = os.getenv("QSZS_DISABLE_PROXY_FOR_SPOT", "true").lower() == "true"


@contextmanager
def _no_proxy_context():
    """
    临时禁用 HTTP 代理的上下文管理器。
    仅影响当前 Python 进程，退出后恢复原始环境变量。
    针对 AKShare spot_em 接口的 ProxyError 问题。
    """
    saved = {}
    proxy_vars = ["HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"]
    for var in proxy_vars:
        saved[var] = os.environ.pop(var, None)
    os.environ["NO_PROXY"] = "*"
    try:
        yield
    finally:
        for var, val in saved.items():
            if val is not None:
                os.environ[var] = val
            elif var in os.environ:
                del os.environ[var]


def _is_proxy_error(exc: Exception) -> bool:
    """判断异常是否与代理/连接相关。"""
    msg = str(exc).lower()
    keywords = ["proxy", "remotedisconnected", "connection aborted",
                "connection reset", "max retries exceeded"]
    return any(k in msg for k in keywords)


def _random_sleep() -> None:
    """随机休眠（防反爬）。"""
    s = random.uniform(REQUEST_SLEEP_MIN, REQUEST_SLEEP_MAX)
    logger.debug("sleep %.2fs", s)
    time.sleep(s)


# ── 交易日判断 ─────────────────────────────────────────────
# 借鉴 akshare-stock-data-fetcher stock_zh_a_spot_em.py:12-21

def is_trading_day() -> Tuple[bool, Optional[str]]:
    """
    判断今天是否为 A股交易日。
    返回 (is_trading, error_message)。
    """
    try:
        import akshare as ak
        calendar_df = ak.tool_trade_date_hist_sina()
        today = date.today()
        today_str = today.strftime("%Y-%m-%d")
        trade_dates = calendar_df['trade_date'].astype(str).tolist()
        if today_str in trade_dates:
            return True, None
        return False, f"{today_str} 不在交易日历中"
    except Exception as e:
        return False, str(e)


def get_trade_calendar() -> Dict:
    """
    获取 A股交易日历的探测信息。
    借鉴 akshare-stock-data-fetcher stock_zh_a_spot_em.py:12-21 + get_stock_code_every_day.py。
    """
    start = time.time()
    try:
        import akshare as ak
        calendar_df = ak.tool_trade_date_hist_sina()
        elapsed = int((time.time() - start) * 1000)
        if calendar_df is not None and not calendar_df.empty:
            return _make_result(
                success=True,
                data={
                    "columns": list(calendar_df.columns),
                    "shape": calendar_df.shape,
                    "head_3": calendar_df.head(3).to_dict(orient="records"),
                    "tail_3": calendar_df.tail(3).to_dict(orient="records"),
                    "today_in_calendar": date.today().strftime("%Y-%m-%d") in calendar_df['trade_date'].astype(str).tolist(),
                },
                elapsed_ms=elapsed,
            )
        return _make_result(success=False, error="交易日历返回空数据", error_type="EMPTY", elapsed_ms=elapsed)
    except Exception as e:
        elapsed = int((time.time() - start) * 1000)
        return _make_result(success=False, error=str(e), error_type=type(e).__name__, elapsed_ms=elapsed)


# ── P0 接口 probe ──────────────────────────────────────────

def probe_a_spot() -> Dict:
    """
    探测 A股全市场快照接口: ak.stock_zh_a_spot_em()。
    借鉴 daily_stock_analysis akshare_fetcher.py:952-1051。
    东财失败时自动降级到新浪。
    """
    start = time.time()
    source_used = "em"
    try:
        import akshare as ak
        _random_sleep()
        if _SPOT_EM_DISABLE_PROXY:
            with _no_proxy_context():
                df = ak.stock_zh_a_spot_em()
        else:
            df = ak.stock_zh_a_spot_em()
        elapsed = int((time.time() - start) * 1000)
    except Exception as e:
        if _is_proxy_error(e) or "ConnectionError" in type(e).__name__:
            logger.warning("东财A股快照探测失败, 降级新浪: %s", str(e)[:100])
            _random_sleep()
            try:
                import akshare as ak
                with _no_proxy_context():
                    df = ak.stock_zh_a_spot()
                source_used = "sina_fallback"
                elapsed = int((time.time() - start) * 1000)
            except Exception as e2:
                elapsed = int((time.time() - start) * 1000)
                return _make_result(success=False, error=f"东财: {e}; 新浪: {e2}",
                                   error_type="ALL_SOURCES_FAILED", elapsed_ms=elapsed)
        else:
            elapsed = int((time.time() - start) * 1000)
            return _make_result(success=False, error=str(e), error_type=type(e).__name__, elapsed_ms=elapsed)

    if df is not None and not df.empty:
        return _make_result(
            success=True,
            data={
                "interface": "ak.stock_zh_a_spot_em()" if source_used == "em" else "ak.stock_zh_a_spot() [sina fallback]",
                "source": "东方财富" if source_used == "em" else "新浪财经(fallback)",
                "columns": list(df.columns),
                "shape": df.shape,
                "head_3": df.head(3).to_dict(orient="records"),
                "source_used": source_used,
            },
            elapsed_ms=elapsed,
        )
    return _make_result(success=False, error="返回空 DataFrame", error_type="EMPTY", elapsed_ms=elapsed)


def probe_hk_spot() -> Dict:
    """
    探测港股全市场快照接口: ak.stock_hk_spot_em()。
    借鉴 daily_stock_analysis akshare_fetcher.py:1487-1527。
    东财失败时自动降级到新浪。
    """
    start = time.time()
    source_used = "em"
    try:
        import akshare as ak
        _random_sleep()
        if _SPOT_EM_DISABLE_PROXY:
            with _no_proxy_context():
                df = ak.stock_hk_spot_em()
        else:
            df = ak.stock_hk_spot_em()
        elapsed = int((time.time() - start) * 1000)
    except Exception as e:
        if _is_proxy_error(e) or "ConnectionError" in type(e).__name__:
            logger.warning("东财港股快照探测失败, 降级新浪: %s", str(e)[:100])
            _random_sleep()
            try:
                import akshare as ak
                with _no_proxy_context():
                    df = ak.stock_hk_spot()
                source_used = "sina_fallback"
                elapsed = int((time.time() - start) * 1000)
            except Exception as e2:
                elapsed = int((time.time() - start) * 1000)
                return _make_result(success=False, error=f"东财: {e}; 新浪: {e2}",
                                   error_type="ALL_SOURCES_FAILED", elapsed_ms=elapsed)
        else:
            elapsed = int((time.time() - start) * 1000)
            return _make_result(success=False, error=str(e), error_type=type(e).__name__, elapsed_ms=elapsed)

    if df is not None and not df.empty:
        return _make_result(
            success=True,
            data={
                "interface": "ak.stock_hk_spot_em()" if source_used == "em" else "ak.stock_hk_spot() [sina fallback]",
                "source": "东方财富" if source_used == "em" else "新浪财经(fallback)",
                "columns": list(df.columns),
                "shape": df.shape,
                "head_3": df.head(3).to_dict(orient="records"),
                "source_used": source_used,
            },
            elapsed_ms=elapsed,
        )
    return _make_result(success=False, error="返回空 DataFrame", error_type="EMPTY", elapsed_ms=elapsed)


def probe_a_kline(symbol: str = "600519") -> Dict:
    """
    探测 A股日K线接口: ak.stock_zh_a_hist()。
    借鉴 daily_stock_analysis akshare_fetcher.py:533-539。
    """
    start = time.time()
    try:
        import akshare as ak
        _random_sleep()
        df = ak.stock_zh_a_hist(symbol=symbol, period="daily", start_date="20260101", end_date="20260707", adjust="qfq")
        elapsed = int((time.time() - start) * 1000)
        if df is not None and not df.empty:
            return _make_result(
                success=True,
                data={
                    "interface": f"ak.stock_zh_a_hist(symbol='{symbol}', period='daily', adjust='qfq')",
                    "source": "东方财富",
                    "columns": list(df.columns),
                    "shape": df.shape,
                    "head_3": df.head(3).to_dict(orient="records"),
                    "tail_3": df.tail(3).to_dict(orient="records"),
                },
                elapsed_ms=elapsed,
            )
        return _make_result(success=False, error="返回空 DataFrame", error_type="EMPTY", elapsed_ms=elapsed)
    except Exception as e:
        elapsed = int((time.time() - start) * 1000)
        return _make_result(success=False, error=str(e), error_type=type(e).__name__, elapsed_ms=elapsed)


def probe_hk_kline(symbol: str = "00700") -> Dict:
    """
    探测港股日K线接口: ak.stock_hk_hist()。
    借鉴 daily_stock_analysis akshare_fetcher.py:840-846。
    """
    start = time.time()
    try:
        import akshare as ak
        _random_sleep()
        df = ak.stock_hk_hist(symbol=symbol, period="daily", start_date="20260101", end_date="20260707", adjust="qfq")
        elapsed = int((time.time() - start) * 1000)
        if df is not None and not df.empty:
            return _make_result(
                success=True,
                data={
                    "interface": f"ak.stock_hk_hist(symbol='{symbol}', period='daily', adjust='qfq')",
                    "source": "东方财富",
                    "columns": list(df.columns),
                    "shape": df.shape,
                    "head_3": df.head(3).to_dict(orient="records"),
                    "tail_3": df.tail(3).to_dict(orient="records"),
                },
                elapsed_ms=elapsed,
            )
        return _make_result(success=False, error="返回空 DataFrame", error_type="EMPTY", elapsed_ms=elapsed)
    except Exception as e:
        elapsed = int((time.time() - start) * 1000)
        return _make_result(success=False, error=str(e), error_type=type(e).__name__, elapsed_ms=elapsed)


# ── P0 数据采集 ────────────────────────────────────────────

def _ak_retry_decorator():
    """tenacity retry 装饰器，借鉴 daily_stock_analysis akshare_fetcher.py:443-448。"""
    return retry(
        stop=stop_after_attempt(REQUEST_MAX_RETRIES),
        wait=wait_exponential(multiplier=1, min=REQUEST_RETRY_BACKOFF_MIN, max=REQUEST_RETRY_BACKOFF_MAX),
        retry=retry_if_exception_type((ConnectionError, TimeoutError, OSError)),
        before_sleep=before_sleep_log(logger, logging.WARNING),
    )


def get_a_spot() -> Dict:
    """
    获取 A股全市场快照。返回原始 DataFrame（不修改字段）。
    借鉴 daily_stock_analysis akshare_fetcher.py:952-1051。
    策略: 东财优先 — 失败降级新浪 — 都失败则报错。
    东财接口可能因代理/连接问题失败，自动在 no_proxy 环境中重试。
    """
    start = time.time()
    last_error = None

    # ── 策略1: 东财 stock_zh_a_spot_em() ──
    import akshare as ak
    _random_sleep()

    @_ak_retry_decorator()
    def _fetch_em():
        if _SPOT_EM_DISABLE_PROXY:
            with _no_proxy_context():
                return ak.stock_zh_a_spot_em()
        return ak.stock_zh_a_spot_em()

    try:
        df = _fetch_em()
        elapsed = int((time.time() - start) * 1000)
        if df is not None and not df.empty:
            return _make_result(success=True, data=df, elapsed_ms=elapsed)
        last_error = "返回空 DataFrame"
    except Exception as e:
        last_error = str(e)
        if not _is_proxy_error(e):
            elapsed = int((time.time() - start) * 1000)
            return _make_result(success=False, error=str(e), error_type=type(e).__name__, elapsed_ms=elapsed)
        logger.warning("东财A股快照失败(代理/连接), 降级到新浪: %s", str(e)[:100])

    # ── 策略2: 新浪 stock_zh_a_spot() 降级 ──
    logger.info("降级: 使用新浪 A股快照 ak.stock_zh_a_spot()")
    _random_sleep()
    try:
        with _no_proxy_context():
            df_sina = ak.stock_zh_a_spot()
        elapsed = int((time.time() - start) * 1000)
        if df_sina is not None and not df_sina.empty:
            return _make_result(success=True, data=df_sina, elapsed_ms=elapsed)
        return _make_result(success=False, error="东财+新浪均返回空", error_type="EMPTY", elapsed_ms=elapsed)
    except Exception as e2:
        elapsed = int((time.time() - start) * 1000)
        return _make_result(success=False, error=f"东财: {last_error}; 新浪: {e2}",
                           error_type="ALL_SOURCES_FAILED", elapsed_ms=elapsed)


def get_hk_spot() -> Dict:
    """
    获取港股全市场快照。返回原始 DataFrame。
    借鉴 daily_stock_analysis akshare_fetcher.py:1487-1527。
    策略: 东财优先 — 失败降级新浪 — 都失败则报错。
    """
    start = time.time()
    last_error = None

    # ── 策略1: 东财 stock_hk_spot_em() ──
    import akshare as ak
    _random_sleep()

    @_ak_retry_decorator()
    def _fetch_em():
        if _SPOT_EM_DISABLE_PROXY:
            with _no_proxy_context():
                return ak.stock_hk_spot_em()
        return ak.stock_hk_spot_em()

    try:
        df = _fetch_em()
        elapsed = int((time.time() - start) * 1000)
        if df is not None and not df.empty:
            return _make_result(success=True, data=df, elapsed_ms=elapsed)
        last_error = "返回空 DataFrame"
    except Exception as e:
        last_error = str(e)
        if not _is_proxy_error(e):
            elapsed = int((time.time() - start) * 1000)
            return _make_result(success=False, error=str(e), error_type=type(e).__name__, elapsed_ms=elapsed)
        logger.warning("东财港股快照失败(代理/连接), 降级到新浪: %s", str(e)[:100])

    # ── 策略2: 新浪 stock_hk_spot() 降级 ──
    logger.info("降级: 使用新浪港股快照 ak.stock_hk_spot()")
    _random_sleep()
    try:
        with _no_proxy_context():
            df_sina = ak.stock_hk_spot()
        elapsed = int((time.time() - start) * 1000)
        if df_sina is not None and not df_sina.empty:
            return _make_result(success=True, data=df_sina, elapsed_ms=elapsed)
        return _make_result(success=False, error="东财+新浪港股均返回空", error_type="EMPTY", elapsed_ms=elapsed)
    except Exception as e2:
        elapsed = int((time.time() - start) * 1000)
        return _make_result(success=False, error=f"东财: {last_error}; 新浪: {e2}",
                           error_type="ALL_SOURCES_FAILED", elapsed_ms=elapsed)


def get_a_kline(symbol: str, start_date: str = None, end_date: str = None) -> Dict:
    """
    获取单只 A股日K线。
    借鉴 daily_stock_analysis akshare_fetcher.py:533-539。
    日期格式: YYYYMMDD (无分隔符)。
    """
    if start_date is None:
        from datetime import timedelta
        start_date = (datetime.now() - timedelta(days=KLINE_DEFAULT_DAYS * 2)).strftime("%Y%m%d")
    if end_date is None:
        end_date = datetime.now().strftime("%Y%m%d")

    start = time.time()
    try:
        import akshare as ak
        _random_sleep()

        @_ak_retry_decorator()
        def _fetch():
            return ak.stock_zh_a_hist(symbol=symbol, period="daily",
                                      start_date=start_date, end_date=end_date,
                                      adjust="qfq")

        df = _fetch()
        elapsed = int((time.time() - start) * 1000)
        if df is not None and not df.empty:
            return _make_result(success=True, data=df, elapsed_ms=elapsed)
        return _make_result(success=False, error="返回空 DataFrame", error_type="EMPTY", elapsed_ms=elapsed)
    except Exception as e:
        elapsed = int((time.time() - start) * 1000)
        return _make_result(success=False, error=str(e), error_type=type(e).__name__, elapsed_ms=elapsed)


def get_hk_kline(symbol: str, start_date: str = None, end_date: str = None) -> Dict:
    """
    获取单只港股日K线。
    借鉴 daily_stock_analysis akshare_fetcher.py:840-846。
    symbol 需5位数字（如 '00700'）。
    """
    if start_date is None:
        from datetime import timedelta
        start_date = (datetime.now() - timedelta(days=KLINE_DEFAULT_DAYS * 2)).strftime("%Y%m%d")
    if end_date is None:
        end_date = datetime.now().strftime("%Y%m%d")

    start = time.time()
    try:
        import akshare as ak
        _random_sleep()

        @_ak_retry_decorator()
        def _fetch():
            return ak.stock_hk_hist(symbol=symbol, period="daily",
                                    start_date=start_date, end_date=end_date,
                                    adjust="qfq")

        df = _fetch()
        elapsed = int((time.time() - start) * 1000)
        if df is not None and not df.empty:
            return _make_result(success=True, data=df, elapsed_ms=elapsed)
        return _make_result(success=False, error="返回空 DataFrame", error_type="EMPTY", elapsed_ms=elapsed)
    except Exception as e:
        elapsed = int((time.time() - start) * 1000)
        return _make_result(success=False, error=str(e), error_type=type(e).__name__, elapsed_ms=elapsed)


# ── 非 P0 接口探测（不阻塞第一轮）──────────────────────────

def probe_financial(symbol: str = "600519") -> Dict:
    """探测 A股财务指标接口。"""
    start = time.time()
    try:
        import akshare as ak
        _random_sleep()
        df = ak.stock_financial_analysis_indicator_em(symbol=symbol)
        elapsed = int((time.time() - start) * 1000)
        if df is not None and not df.empty:
            return _make_result(
                success=True,
                data={
                    "interface": f"ak.stock_financial_analysis_indicator_em(symbol='{symbol}')",
                    "columns": list(df.columns),
                    "shape": df.shape,
                    "head_3": df.head(3).to_dict(orient="records"),
                },
                elapsed_ms=elapsed,
            )
        return _make_result(success=False, error="返回空 DataFrame", error_type="EMPTY", elapsed_ms=elapsed)
    except Exception as e:
        elapsed = int((time.time() - start) * 1000)
        return _make_result(success=False, error=str(e), error_type=type(e).__name__, elapsed_ms=elapsed)


def probe_news(symbol: str = "600519") -> Dict:
    """探测个股新闻接口。"""
    start = time.time()
    try:
        import akshare as ak
        _random_sleep()
        df = ak.stock_news_em(symbol=symbol)
        elapsed = int((time.time() - start) * 1000)
        if df is not None and not df.empty:
            return _make_result(
                success=True,
                data={
                    "interface": f"ak.stock_news_em(symbol='{symbol}')",
                    "columns": list(df.columns),
                    "shape": df.shape,
                    "head_3": df.head(3).to_dict(orient="records"),
                },
                elapsed_ms=elapsed,
            )
        return _make_result(success=False, error="返回空 DataFrame", error_type="EMPTY", elapsed_ms=elapsed)
    except Exception as e:
        elapsed = int((time.time() - start) * 1000)
        return _make_result(success=False, error=str(e), error_type=type(e).__name__, elapsed_ms=elapsed)


def probe_notice() -> Dict:
    """探测公告接口。"""
    start = time.time()
    try:
        import akshare as ak
        _random_sleep()
        df = ak.stock_notice_report()
        elapsed = int((time.time() - start) * 1000)
        if df is not None and not df.empty:
            return _make_result(
                success=True,
                data={
                    "interface": "ak.stock_notice_report()",
                    "columns": list(df.columns),
                    "shape": df.shape,
                    "head_3": df.head(3).to_dict(orient="records"),
                },
                elapsed_ms=elapsed,
            )
        return _make_result(success=False, error="返回空 DataFrame", error_type="EMPTY", elapsed_ms=elapsed)
    except Exception as e:
        elapsed = int((time.time() - start) * 1000)
        return _make_result(success=False, error=str(e), error_type=type(e).__name__, elapsed_ms=elapsed)


def probe_research_report(symbol: str = "600519") -> Dict:
    """探测研报接口。"""
    start = time.time()
    try:
        import akshare as ak
        _random_sleep()
        df = ak.stock_research_report_em(symbol=symbol)
        elapsed = int((time.time() - start) * 1000)
        if df is not None and not df.empty:
            return _make_result(
                success=True,
                data={
                    "interface": f"ak.stock_research_report_em(symbol='{symbol}')",
                    "columns": list(df.columns),
                    "shape": df.shape,
                    "head_3": df.head(3).to_dict(orient="records"),
                },
                elapsed_ms=elapsed,
            )
        return _make_result(success=False, error="返回空 DataFrame", error_type="EMPTY", elapsed_ms=elapsed)
    except Exception as e:
        elapsed = int((time.time() - start) * 1000)
        return _make_result(success=False, error=str(e), error_type=type(e).__name__, elapsed_ms=elapsed)
