# -*- coding: utf-8 -*-
"""
直接 HTTP 快照提供层 (Sina + Tencent)
=====================================
绕过东财 push2 反爬，直连新浪/腾讯财经接口。
单股票查询，每请求 ~0.1s。

借鉴 daily_stock_analysis:
- akshare_fetcher.py:1204-1338 腾讯直连 (parse tencent realtime)
- akshare_fetcher.py:1053-1202 新浪直连 (parse sina realtime)
- realtime_types.py:34-91 safe_float / safe_int
"""

import logging
import time
from typing import Any, Dict, List, Optional

import requests

logger = logging.getLogger(__name__)

SINA_ENDPOINT = "hq.sinajs.cn/list"
TENCENT_ENDPOINT = "qt.gtimg.cn/q"

USER_AGENTS = [
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36',
]


def _safe_float(v: Any) -> Optional[float]:
    if v is None or v == '' or v == '-':
        return None
    try:
        return float(v)
    except (ValueError, TypeError):
        return None


def _safe_int(v: Any) -> Optional[int]:
    f = _safe_float(v)
    if f is not None:
        return int(f)
    return None


def _http_session() -> requests.Session:
    s = requests.Session()
    s.trust_env = False
    return s


def _a_symbol(code: str) -> str:
    """Convert 6-digit A-share code to Sina/Tencent sh/sz prefix."""
    c = code.strip()
    if c.startswith(('6', '5', '9')):
        return f"sh{c}"
    return f"sz{c}"


# ── 新浪 A股 ───────────────────────────────────────────────

def fetch_sina_a_spot(codes: List[str]) -> Dict:
    """
    新浪 A股快照。codes 如 ['600519','000858']。
    字段顺序: 0=name,1=open,2=pre_close,3=price,4=high,5=low,
             8=volume(shares),9=amount(CNY),30=date,31=time
    无 PE/PB/市值。
    """
    start = time.time()
    symbols = [_a_symbol(c) for c in codes]
    url = f"http://{SINA_ENDPOINT}={','.join(symbols)}"
    try:
        s = _http_session()
        r = s.get(url, headers={'Referer': 'http://finance.sina.com.cn',
                                'User-Agent': USER_AGENTS[0]}, timeout=10)
        r.encoding = 'gbk'
        elapsed = int((time.time() - start) * 1000)

        if r.status_code != 200:
            return {"success": False, "error": f"HTTP {r.status_code}",
                    "source": "sina_direct", "elapsed_ms": elapsed, "data": []}

        results = []
        for line in r.text.strip().split('\n'):
            if '=""' in line or not line.strip():
                continue
            try:
                data = line.split('"')[1]
                fields = data.split(',')
                if len(fields) < 32:
                    continue
                name = fields[0]
                # extract code from var name (e.g. hq_str_sh600519 → 600519)
                var_part = line.split('="')[0]
                code = var_part.replace('var hq_str_sh', '').replace('var hq_str_sz', '')
                results.append({
                    "code": code,
                    "name": name,
                    "price": _safe_float(fields[3]),
                    "open_price": _safe_float(fields[1]),
                    "pre_close": _safe_float(fields[2]),
                    "high": _safe_float(fields[4]),
                    "low": _safe_float(fields[5]),
                    "volume": _safe_int(fields[8]),
                    "amount": _safe_float(fields[9]),
                    "change_pct": None,  # will compute
                    "provider_timestamp": f"{fields[30]} {fields[31]}" if len(fields) > 31 else None,
                })
                # compute change_pct
                if results[-1]["price"] and results[-1]["pre_close"] and results[-1]["pre_close"] > 0:
                    results[-1]["change_pct"] = round(
                        (results[-1]["price"] - results[-1]["pre_close"]) / results[-1]["pre_close"] * 100, 2
                    )
            except (IndexError, ValueError) as e:
                continue

        return {"success": True, "source": "sina_direct", "elapsed_ms": elapsed, "data": results}
    except Exception as e:
        elapsed = int((time.time() - start) * 1000)
        return {"success": False, "error": str(e), "source": "sina_direct", "elapsed_ms": elapsed, "data": []}


# ── 腾讯 A股 ───────────────────────────────────────────────

def fetch_tencent_a_spot(codes: List[str]) -> Dict:
    """
    腾讯 A股快照。codes 如 ['600519','000858']。
    字段（~分割）: 1=name,3=price,4=pre_close,5=open,6=volume(手*100=股),
             31=change_amount,32=change_pct(%),33=high,34=low,
             38=turnover_rate(%),39=pe_ratio,43=amplitude(%),
             44=circ_mv(亿),45=total_mv(亿),46=pb_ratio,49=volume_ratio
    关键: 包含 PE/PB/市值!
    """
    start = time.time()
    symbols = [_a_symbol(c) for c in codes]
    url = f"http://{TENCENT_ENDPOINT}={','.join(symbols)}"
    try:
        s = _http_session()
        r = s.get(url, headers={'Referer': 'http://finance.qq.com',
                                'User-Agent': USER_AGENTS[1]}, timeout=10)
        r.encoding = 'gbk'
        elapsed = int((time.time() - start) * 1000)

        if r.status_code != 200:
            return {"success": False, "error": f"HTTP {r.status_code}",
                    "source": "tencent_direct", "elapsed_ms": elapsed, "data": []}

        results = []
        for line in r.text.strip().split('\n'):
            if '="""' in line or '=""' in line or not line.strip():
                continue
            try:
                data = line.split('"')[1]
                fields = data.split('~')
                if len(fields) < 45:
                    continue
                code = fields[2] if len(fields) > 2 else ""
                name = fields[1] if len(fields) > 1 else ""
                volume_raw = _safe_int(fields[6])
                # Tencent returns volume in lots (手) = 100 shares
                volume = volume_raw * 100 if volume_raw else None
                circ_mv_yi = _safe_float(fields[44]) if len(fields) > 44 else None
                total_mv_yi = _safe_float(fields[45]) if len(fields) > 45 else None
                results.append({
                    "code": code,
                    "name": name,
                    "price": _safe_float(fields[3]),
                    "open_price": _safe_float(fields[5]),
                    "pre_close": _safe_float(fields[4]),
                    "high": _safe_float(fields[33]) if len(fields) > 33 else None,
                    "low": _safe_float(fields[34]) if len(fields) > 34 else None,
                    "volume": volume,
                    "amount": None,  # Tencent amount format varies
                    "change_pct": _safe_float(fields[32]),
                    "turnover_rate": _safe_float(fields[38]) if len(fields) > 38 else None,
                    "pe_ratio": _safe_float(fields[39]) if len(fields) > 39 else None,
                    "pb_ratio": _safe_float(fields[46]) if len(fields) > 46 else None,
                    "total_market_cap": total_mv_yi * 1e8 if total_mv_yi else None,
                    "float_market_cap": circ_mv_yi * 1e8 if circ_mv_yi else None,
                    "amplitude": _safe_float(fields[43]) if len(fields) > 43 else None,
                    "volume_ratio": _safe_float(fields[49]) if len(fields) > 49 else None,
                    "provider_timestamp": None,
                })
            except (IndexError, ValueError):
                continue
        return {"success": True, "source": "tencent_direct", "elapsed_ms": elapsed, "data": results}
    except Exception as e:
        elapsed = int((time.time() - start) * 1000)
        return {"success": False, "error": str(e), "source": "tencent_direct", "elapsed_ms": elapsed, "data": []}


# ── 新浪港股 ───────────────────────────────────────────────

def fetch_sina_hk_spot(codes: List[str]) -> Dict:
    """
    新浪港股快照。codes 如 ['00700','09988']。
    字段: 0=name,1=open,2=pre_close,3=high,4=low,5=price,
          6=change_amount,7=change_pct(%),8=bid,9=ask,
          10=amount,11=volume,12=year_high,13=year_low,14=date
    无 PE/PB/市值。
    """
    start = time.time()
    symbols = [f"hk{c}" for c in codes]
    url = f"http://{SINA_ENDPOINT}={','.join(symbols)}"
    try:
        s = _http_session()
        r = s.get(url, headers={'Referer': 'http://finance.sina.com.cn',
                                'User-Agent': USER_AGENTS[0]}, timeout=10)
        if 'gbk' in (r.apparent_encoding or '').lower() or 'gb' in (r.apparent_encoding or '').lower():
            r.encoding = 'gbk'
        else:
            r.encoding = 'utf-8'
        elapsed = int((time.time() - start) * 1000)

        if r.status_code != 200:
            return {"success": False, "error": f"HTTP {r.status_code}",
                    "source": "sina_hk_direct", "elapsed_ms": elapsed, "data": []}

        results = []
        for line in r.text.strip().split('\n'):
            if '=""' in line or not line.strip():
                continue
            try:
                data = line.split('"')[1]
                fields = data.split(',')
                if len(fields) < 12:
                    continue
                code = line.split('_hk')[1].split('=')[0] if '_hk' in line else ""
                results.append({
                    "code": code,
                    "name": fields[0],
                    "price": _safe_float(fields[5]) or _safe_float(fields[6]),  # fallback
                    "open_price": _safe_float(fields[1]),
                    "pre_close": _safe_float(fields[2]),
                    "high": _safe_float(fields[3]),
                    "low": _safe_float(fields[4]),
                    "volume": _safe_int(fields[11]) if len(fields) > 11 else None,
                    "amount": _safe_float(fields[10]) if len(fields) > 10 else None,
                    "change_pct": _safe_float(fields[7]) if len(fields) > 7 else None,
                    "provider_timestamp": fields[14] if len(fields) > 14 else None,
                })
            except (IndexError, ValueError):
                continue
        return {"success": True, "source": "sina_hk_direct", "elapsed_ms": elapsed, "data": results}
    except Exception as e:
        elapsed = int((time.time() - start) * 1000)
        return {"success": False, "error": str(e), "source": "sina_hk_direct", "elapsed_ms": elapsed, "data": []}
