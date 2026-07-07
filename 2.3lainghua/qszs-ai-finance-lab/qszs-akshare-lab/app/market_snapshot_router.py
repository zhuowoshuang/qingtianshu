# -*- coding: utf-8 -*-
"""
快照多源路由层
A股: tencent_direct → sina_direct → kline_fallback
港股: tencent_hk_spot → sina_hk_direct → kline_fallback
"""

import logging
from datetime import datetime, timezone
from typing import Dict, List

from app.providers.direct_http import fetch_tencent_a_spot, fetch_sina_a_spot, fetch_sina_hk_spot
from app.providers.tencent_kline import fetch_tencent_hk_spot
from app.storage import get_latest_kline_date, get_snapshot

logger = logging.getLogger(__name__)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _field_confidence(record: Dict) -> str:
    has_price = record.get("price") is not None
    has_pe = record.get("pe_ratio") is not None
    has_mv = record.get("total_market_cap") is not None
    if has_price and has_pe and has_mv:
        return "HIGH"
    elif has_price:
        return "MEDIUM"
    return "LOW"


def _build_snapshot_record(raw: Dict, market: str, provider_used: str,
                           fallback_level: int, is_realtime: bool,
                           is_kline_fb: bool, missing_fields: List[str]) -> Dict:
    return {
        "code": raw.get("code", ""),
        "market": market,
        "name": raw.get("name", ""),
        "price": raw.get("price"),
        "change_pct": raw.get("change_pct"),
        "volume": raw.get("volume"),
        "amount": raw.get("amount"),
        "turnover_rate": raw.get("turnover_rate"),
        "volume_ratio": raw.get("volume_ratio"),
        "pe_ratio": raw.get("pe_ratio"),
        "pb_ratio": raw.get("pb_ratio"),
        "total_market_cap": raw.get("total_market_cap"),
        "float_market_cap": raw.get("float_market_cap"),
        "high": raw.get("high"),
        "low": raw.get("low"),
        "open_price": raw.get("open_price"),
        "pre_close": raw.get("pre_close"),
        "amplitude": raw.get("amplitude"),
        "source": provider_used,
        "source_function": f"direct_http.{provider_used}",
        "provider_timestamp": raw.get("provider_timestamp") or _now_iso(),
        "provider_used": provider_used,
        "fallback_level": fallback_level,
        "field_confidence": _field_confidence(raw),
        "is_realtime_snapshot": 1 if is_realtime else 0,
        "is_kline_fallback": 1 if is_kline_fb else 0,
        "missing_fields": [f for f in missing_fields if raw.get(f) is None],
        "unit_map": {"price": "CNY", "total_market_cap": "CNY",
                     "pe_ratio": "multiple", "pb_ratio": "multiple",
                     "change_pct": "percent", "unit_status": "INFERRED"},
    }


def fetch_a_share_snapshots(codes: List[str]) -> List[Dict]:
    results = []
    remaining = set(codes)
    missing_all = ["price", "change_pct", "volume", "amount", "turnover_rate",
                   "pe_ratio", "pb_ratio", "total_market_cap", "float_market_cap"]

    logger.info("[Router/A] Level 0: tencent_direct (%d codes)", len(remaining))
    tc = fetch_tencent_a_spot(list(remaining))
    if tc["success"] and tc.get("data"):
        for r in tc["data"]:
            if r["code"] in remaining:
                results.append(_build_snapshot_record(r, "A", "tencent_direct", 0, True, False, missing_all))
                remaining.discard(r["code"])

    if remaining:
        logger.info("[Router/A] Level 1: sina_direct (%d codes)", len(remaining))
        sina = fetch_sina_a_spot(list(remaining))
        if sina["success"] and sina.get("data"):
            for r in sina["data"]:
                if r["code"] in remaining:
                    results.append(_build_snapshot_record(r, "A", "sina_direct", 1, True, False, missing_all))
                    remaining.discard(r["code"])

    if remaining:
        for code in list(remaining):
            existing = get_snapshot(code, "A")
            if existing:
                rec = dict(existing)
                rec.update(provider_used="kline_fallback", fallback_level=2,
                           field_confidence="LOW", is_realtime_snapshot=0, is_kline_fallback=1)
                results.append(rec)
                remaining.discard(code)

    for code in remaining:
        results.append({
            "code": code, "market": "A", "name": "",
            "provider_used": "ALL_FAILED", "fallback_level": 99,
            "field_confidence": "LOW", "is_realtime_snapshot": 0, "is_kline_fallback": 0,
            "missing_fields": missing_all, "source": "none", "source_function": "ALL_FAILED",
            "provider_timestamp": _now_iso(),
        })
    return results


def fetch_hk_share_snapshots(codes: List[str]) -> List[Dict]:
    """
    港股三级路由: tencent_hk(PE+市值,缺PB) → sina_hk(基本行情) → kline_close
    """
    results = []
    remaining = set(codes)
    missing_val = ["pe_ratio", "pb_ratio", "total_market_cap", "float_market_cap"]
    missing_basic = ["price", "change_pct", "volume", "amount"]

    logger.info("[Router/HK] Level 0: tencent_hk_spot (%d codes)", len(remaining))
    tc = fetch_tencent_hk_spot(list(remaining))
    if tc["success"] and tc.get("data"):
        for r in tc["data"]:
            if r["code"] in remaining:
                rec = _build_snapshot_record(r, "HK", "tencent_hk_spot", 0, True, False, missing_val)
                rec["unit_map"]["price"] = "HKD"
                rec["unit_map"]["total_market_cap"] = "HKD"
                if "pb_ratio" not in (rec.get("missing_fields") or []):
                    mf = rec.get("missing_fields") or []
                    if "pb_ratio" not in mf:
                        mf.append("pb_ratio")
                    rec["missing_fields"] = mf
                results.append(rec)
                remaining.discard(r["code"])

    if remaining:
        logger.info("[Router/HK] Level 1: sina_hk_direct (%d codes)", len(remaining))
        sina = fetch_sina_hk_spot(list(remaining))
        if sina["success"] and sina.get("data"):
            for r in sina["data"]:
                if r["code"] in remaining:
                    results.append(_build_snapshot_record(r, "HK", "sina_hk_direct", 1, True, False, missing_basic))
                    remaining.discard(r["code"])

    if remaining:
        for code in list(remaining):
            existing = get_snapshot(code, "HK")
            if existing:
                rec = dict(existing)
                rec.update(provider_used="kline_fallback", fallback_level=2,
                           field_confidence="LOW", is_realtime_snapshot=0, is_kline_fallback=1)
                results.append(rec)
                remaining.discard(code)

    for code in remaining:
        results.append({
            "code": code, "market": "HK", "name": "",
            "provider_used": "ALL_FAILED", "fallback_level": 99,
            "field_confidence": "LOW", "is_realtime_snapshot": 0, "is_kline_fallback": 0,
            "missing_fields": missing_basic, "source": "none", "source_function": "ALL_FAILED",
            "provider_timestamp": _now_iso(),
        })
    return results
