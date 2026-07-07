# -*- coding: utf-8 -*-
"""
Tencent 直连 K线提供层
======================
A股: web.ifzq.gtimg.cn/appstock/app/fqkline/get — 前复权日K
港股: 同上, symbol=hk00700

A股字段: [date, open, close, high, low, volume]
港股字段: [date, open, close, high, low, volume] + optional corp action info
"""

import logging
import time
from typing import Any, Dict, List, Optional

import requests

logger = logging.getLogger(__name__)

TENCENT_KLINE_URL = "http://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36'


def _http_session() -> requests.Session:
    s = requests.Session()
    s.trust_env = False
    return s


def _tx_a_symbol(code: str) -> str:
    c = code.strip()
    if c.startswith(('6', '5', '9')):
        return f"sh{c}"
    return f"sz{c}"


def fetch_tencent_a_kline(code: str, days: int = 160) -> Dict:
    """
    Tencent A股前复权日K线。
    返回: {success, data: [{trade_date, open, high, low, close, volume}], elapsed_ms}
    """
    start = time.time()
    symbol = _tx_a_symbol(code)
    url = f"{TENCENT_KLINE_URL}?param={symbol},day,,,{days},qfq"
    try:
        s = _http_session()
        r = s.get(url, headers={'Referer': 'http://finance.qq.com', 'User-Agent': USER_AGENT}, timeout=15)
        elapsed = int((time.time() - start) * 1000)
        if r.status_code != 200:
            return {"success": False, "error": f"HTTP {r.status_code}", "source": "tencent_kline", "elapsed_ms": elapsed}

        data = r.json()
        klines = data.get("data", {}).get(symbol, {}).get("qfqday", [])
        if not klines:
            klines = data.get("data", {}).get(symbol, {}).get("day", [])
        if not klines:
            return {"success": False, "error": "empty kline data", "source": "tencent_kline", "elapsed_ms": elapsed}

        records = []
        for k in klines:
            if len(k) < 6:
                continue
            records.append({
                "trade_date": str(k[0]),
                "open": float(k[1]) if k[1] else None,
                "close": float(k[2]) if k[2] else None,
                "high": float(k[3]) if k[3] else None,
                "low": float(k[4]) if k[4] else None,
                "volume": float(k[5]) if k[5] else None,
            })
        return {"success": True, "source": "tencent_kline", "elapsed_ms": elapsed, "data": records}
    except Exception as e:
        elapsed = int((time.time() - start) * 1000)
        return {"success": False, "error": str(e), "source": "tencent_kline", "elapsed_ms": elapsed}


def fetch_tencent_hk_kline(code: str, days: int = 160) -> Dict:
    """
    Tencent 港股前复权日K线。
    """
    start = time.time()
    symbol = f"hk{code}"
    url = f"{TENCENT_KLINE_URL}?param={symbol},day,,,{days},qfq"
    try:
        s = _http_session()
        r = s.get(url, headers={'Referer': 'http://finance.qq.com', 'User-Agent': USER_AGENT}, timeout=15)
        elapsed = int((time.time() - start) * 1000)
        if r.status_code != 200:
            return {"success": False, "error": f"HTTP {r.status_code}", "source": "tencent_kline_hk", "elapsed_ms": elapsed}

        data = r.json()
        klines = data.get("data", {}).get(symbol, {}).get("qfqday", [])
        if not klines:
            klines = data.get("data", {}).get(symbol, {}).get("day", [])
        if not klines:
            return {"success": False, "error": "empty kline data", "source": "tencent_kline_hk", "elapsed_ms": elapsed}

        records = []
        for k in klines:
            if len(k) < 6:
                continue
            records.append({
                "trade_date": str(k[0]),
                "open": float(k[1]) if k[1] else None,
                "close": float(k[2]) if k[2] else None,
                "high": float(k[3]) if k[3] else None,
                "low": float(k[4]) if k[4] else None,
                "volume": float(k[5]) if k[5] else None,
            })
        return {"success": True, "source": "tencent_kline_hk", "elapsed_ms": elapsed, "data": records}
    except Exception as e:
        elapsed = int((time.time() - start) * 1000)
        return {"success": False, "error": str(e), "source": "tencent_kline_hk", "elapsed_ms": elapsed}


# ── 腾讯港股估值快照 ───────────────────────────────────────

def fetch_tencent_hk_spot(codes: List[str]) -> Dict:
    """
    腾讯港股快照（含PE/市值字段）。
    HK字段(不同于A股): [1]=name,[2]=code,[3]=price,[4]=pre_close,[5]=open,
    [6]=volume,[30]=datetime,[31]=change_amount,[32]=change_pct(%),
    [33]=high,[34]=low,[36]=volume,[37]=amount(HKD),
    [39]=pe_ratio,[43]=amplitude,[44]=circ_mv(亿HKD),[45]=total_mv(亿HKD),
    [46]=english_name(NOT pb!), [48]=52w_high,[49]=52w_low,
    [75]=currency(HKD)
    注意: PB 在港股腾讯接口中不可用([46]是英文简写非数值)
    """
    start = time.time()
    symbols = [f"hk{c}" for c in codes]
    url = f"http://qt.gtimg.cn/q={','.join(symbols)}"
    try:
        s = _http_session()
        r = s.get(url, headers={'Referer': 'http://finance.qq.com', 'User-Agent': USER_AGENT}, timeout=10)
        r.encoding = 'gbk'
        elapsed = int((time.time() - start) * 1000)

        if r.status_code != 200:
            return {"success": False, "error": f"HTTP {r.status_code}", "source": "tencent_hk_spot", "elapsed_ms": elapsed}

        results = []
        for line in r.text.strip().split('\n'):
            if '="' not in line or '=""' in line:
                continue
            try:
                data = line.split('"')[1]
                fields = data.split('~')
                if len(fields) < 50:
                    continue
                code = fields[2] if len(fields) > 2 else ""
                name = fields[1] if len(fields) > 1 else ""
                total_mv_yi = float(fields[45]) if len(fields) > 45 and fields[45] and fields[45] != '0' else None
                circ_mv_yi = float(fields[44]) if len(fields) > 44 and fields[44] and fields[44] != '0' else None
                results.append({
                    "code": code,
                    "name": name,
                    "price": float(fields[3]) if len(fields) > 3 and fields[3] else None,
                    "pre_close": float(fields[4]) if len(fields) > 4 and fields[4] else None,
                    "open_price": float(fields[5]) if len(fields) > 5 and fields[5] else None,
                    "high": float(fields[33]) if len(fields) > 33 and fields[33] else None,
                    "low": float(fields[34]) if len(fields) > 34 and fields[34] else None,
                    "volume": float(fields[6]) if len(fields) > 6 and fields[6] else None,
                    "amount": float(fields[37]) if len(fields) > 37 and fields[37] else None,
                    "change_pct": float(fields[32]) if len(fields) > 32 and fields[32] else None,
                    "change_amount": float(fields[31]) if len(fields) > 31 and fields[31] else None,
                    "pe_ratio": float(fields[39]) if len(fields) > 39 and fields[39] and fields[39] != '0' else None,
                    "pb_ratio": None,  # HK Tencent: field[46] is english name, not PB
                    "total_market_cap": total_mv_yi * 1e8 if total_mv_yi else None,
                    "float_market_cap": circ_mv_yi * 1e8 if circ_mv_yi else None,
                    "amplitude": float(fields[43]) if len(fields) > 43 and fields[43] else None,
                    "turnover_rate": float(fields[38]) if len(fields) > 38 and fields[38] and fields[38] != '0' else None,
                    "volume_ratio": None,
                    "currency": fields[75] if len(fields) > 75 else "HKD",
                    "provider_timestamp": fields[30] if len(fields) > 30 else None,
                })
            except (IndexError, ValueError, TypeError) as e:
                continue
        return {"success": len(results) > 0, "source": "tencent_hk_spot", "elapsed_ms": elapsed, "data": results}
    except Exception as e:
        elapsed = int((time.time() - start) * 1000)
        return {"success": False, "error": str(e), "source": "tencent_hk_spot", "elapsed_ms": elapsed}
