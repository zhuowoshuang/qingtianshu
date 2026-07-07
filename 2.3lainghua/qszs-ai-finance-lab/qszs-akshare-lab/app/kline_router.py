# -*- coding: utf-8 -*-
"""
K线多源路由层
=============
A股: akshare_zh_a_hist → tencent_a_kline
港股: akshare_hk_hist → tencent_hk_kline
所有 provider 返回统一结构, normalizer 统一标准化。
"""

import logging
from datetime import datetime, timezone
from typing import Dict, List, Optional

from app import akshare_provider as akp
from app.providers.tencent_kline import fetch_tencent_a_kline, fetch_tencent_hk_kline

logger = logging.getLogger(__name__)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def fetch_a_kline(code: str, adjust: str = "qfq") -> Dict:
    """
    A股日K线二级路由: akshare → tencent
    返回: {success, data: [{raw_record}], provider_used, fallback_level, elapsed_ms, error}
    """
    # Level 0: AKShare
    result = akp.get_a_kline(code)
    if result["success"] and result["data"] is not None and not result["data"].empty:
        df = result["data"]
        records = []
        for _, row in df.iterrows():
            d = row.to_dict()
            records.append({
                "code": code,
                "trade_date": str(d.get("日期", d.get("date", ""))),
                "open": d.get("开盘", d.get("open")),
                "high": d.get("最高", d.get("high")),
                "low": d.get("最低", d.get("low")),
                "close": d.get("收盘", d.get("close")),
                "volume": d.get("成交量", d.get("volume")),
                "amount": d.get("成交额", d.get("amount")),
                "pct_chg": d.get("涨跌幅", d.get("pct_chg")),
            })
        return {"success": True, "provider_used": "akshare_zh_a_hist", "fallback_level": 0,
                "data": records, "elapsed_ms": result.get("elapsed_ms", 0)}

    # Level 1: Tencent
    logger.info("[Kline/A] AKShare failed for %s, fallback to tencent_kline", code)
    tc = fetch_tencent_a_kline(code)
    if tc["success"] and tc.get("data"):
        for r in tc["data"]:
            r["code"] = code  # inject code into tencent records
        return {"success": True, "provider_used": "tencent_a_kline", "fallback_level": 1,
                "data": tc["data"], "elapsed_ms": tc.get("elapsed_ms", 0)}

    return {"success": False, "provider_used": "ALL_FAILED", "fallback_level": 99,
            "error": f"akshare: {result.get('error','')}; tencent: {tc.get('error','')}",
            "data": [], "elapsed_ms": 0}


def fetch_hk_kline(code: str, adjust: str = "qfq") -> Dict:
    """
    港股日K线二级路由: akshare → tencent
    """
    # Level 0: AKShare
    result = akp.get_hk_kline(code)
    if result["success"] and result["data"] is not None and not result["data"].empty:
        df = result["data"]
        records = []
        for _, row in df.iterrows():
            d = row.to_dict()
            records.append({
                "code": code,
                "trade_date": str(d.get("日期", d.get("date", ""))),
                "open": d.get("开盘", d.get("open")),
                "high": d.get("最高", d.get("high")),
                "low": d.get("最低", d.get("low")),
                "close": d.get("收盘", d.get("close")),
                "volume": d.get("成交量", d.get("volume")),
                "amount": d.get("成交额", d.get("amount")),
                "pct_chg": d.get("涨跌幅", d.get("pct_chg")),
            })
        return {"success": True, "provider_used": "akshare_hk_hist", "fallback_level": 0,
                "data": records, "elapsed_ms": result.get("elapsed_ms", 0)}

    # Level 1: Tencent
    logger.info("[Kline/HK] AKShare failed for %s, fallback to tencent_kline", code)
    tc = fetch_tencent_hk_kline(code)
    if tc["success"] and tc.get("data"):
        for r in tc["data"]:
            r["code"] = code  # inject code into tencent records
        return {"success": True, "provider_used": "tencent_hk_kline", "fallback_level": 1,
                "data": tc["data"], "elapsed_ms": tc.get("elapsed_ms", 0)}

    return {"success": False, "provider_used": "ALL_FAILED", "fallback_level": 99,
            "error": f"akshare: {result.get('error','')}; tencent: {tc.get('error','')}",
            "data": [], "elapsed_ms": 0}
