# -*- coding: utf-8 -*-
"""
qszs-akshare-lab 数据质量评估器
==============================
设计原则：
- 只读评估：从 storage 读取已有数据，不拉取新数据。
- 输出 READY / PARTIAL / NOT_READY 三态。
- 针对快照和 K线分别评估。
- 异常值检测、过期检测、缓存状态检测。
- 使用 app/config.py 中定义的阈值。
"""

import json
import logging
from datetime import datetime, date, timedelta
from typing import Any, Dict, List, Optional, Tuple

from app import config
from app.storage import (
    get_snapshot, get_kline_count, get_latest_kline_date, get_recent_klines,
)

logger = logging.getLogger(__name__)


def _days_between(d1: str, d2: str) -> int:
    """计算两个日期字符串的天数差。"""
    try:
        dt1 = datetime.strptime(d1[:10], "%Y-%m-%d").date()
        dt2 = datetime.strptime(d2[:10], "%Y-%m-%d").date()
        return abs((dt2 - dt1).days)
    except (ValueError, TypeError):
        return 999


def _is_stale(provider_timestamp: Optional[str], threshold_minutes: int) -> bool:
    """判断数据是否过期。"""
    if not provider_timestamp:
        return True
    try:
        pts = datetime.fromisoformat(provider_timestamp.replace("Z", "+00:00"))
        age = (datetime.now(pts.tzinfo) - pts).total_seconds() / 60
        return age > threshold_minutes
    except (ValueError, TypeError):
        return True


def _detect_abnormal_fields(snapshot: Optional[Dict], klines: Optional[List[Dict]]) -> List[str]:
    """检测异常值。"""
    abnormal = []
    if snapshot:
        price = snapshot.get("price")
        if price is not None:
            if price <= 0:
                abnormal.append("price<=0(退市或数据错误)")
            if price > 10000:
                abnormal.append("price>10000(疑似单位错误)")

        pe = snapshot.get("pe_ratio")
        if pe is not None and pe < 0:
            abnormal.append("pe_ratio<0(公司亏损)")

        pb = snapshot.get("pb_ratio")
        if pb is not None and pb < 0:
            abnormal.append("pb_ratio<0(净资产为负)")

        vol = snapshot.get("volume")
        amt = snapshot.get("amount")
        if vol is not None and vol == 0 and amt is not None and amt == 0:
            abnormal.append("volume=0&amount=0(可能停牌)")

    return abnormal


def _detect_stale_fields(snapshot: Optional[Dict], klines: Optional[List[Dict]]) -> List[str]:
    """检测过期字段。"""
    stale = []
    if snapshot:
        pts = snapshot.get("provider_timestamp")
        if _is_stale(pts, config.SNAPSHOT_STALE_MINUTES):
            stale.append(f"snapshot_age>{config.SNAPSHOT_STALE_MINUTES}min")

    if klines:
        latest_date = max((k.get("trade_date", "") for k in klines), default="")
        if latest_date:
            days = _days_between(latest_date, date.today().isoformat())
            if days > config.QUALITY_KLINE_FRESHNESS_DAYS:
                stale.append(f"kline_latest_{days}d_ago(threshold:{config.QUALITY_KLINE_FRESHNESS_DAYS}d)")

    return stale


def assess_quality(code: str, market: str) -> Dict:
    """
    评估单只股票的数据质量。
    返回完整的 data_quality 记录 dict。
    """
    today = date.today().isoformat()

    # ── 获取数据 ──
    snapshot = get_snapshot(code, market)
    kline_count = get_kline_count(code, market)
    latest_kline_date = get_latest_kline_date(code, market)
    recent_klines = get_recent_klines(code, market, limit=5)

    klines_list = recent_klines if recent_klines else []

    # ── 快照评估 ──
    snapshot_status = "NOT_READY"
    if snapshot:
        price = snapshot.get("price")
        change_pct = snapshot.get("change_pct")
        if price is not None and change_pct is not None:
            missing = []
            for f in config.QUALITY_SNAPSHOT_EXTENDED_FIELDS:
                if snapshot.get(f) is None:
                    missing.append(f)
            if missing:
                snapshot_status = "PARTIAL"
            else:
                snapshot_status = "READY"

    # ── K线评估 ──
    kline_status = "NOT_READY"
    if kline_count > 0:
        first_kline = klines_list[0] if klines_list else {}
        has_ohlcv = all(first_kline.get(f) is not None for f in ["open", "high", "low", "close", "volume"])
        if has_ohlcv:
            if kline_count >= config.KLINE_MIN_BARS_THRESHOLD:
                kline_status = "READY"
            else:
                kline_status = "PARTIAL"

    # ── 综合状态 ──
    if snapshot_status == "READY" and kline_status == "READY":
        overall_status = "READY"
    elif snapshot_status == "NOT_READY" and kline_status == "NOT_READY":
        overall_status = "NOT_READY"
    else:
        overall_status = "PARTIAL"

    # ── 缺失/异常/过期 ──
    missing_fields = []
    if snapshot:
        for f in config.QUALITY_SNAPSHOT_EXTENDED_FIELDS:
            if snapshot.get(f) is None:
                missing_fields.append(f"snapshot.{f}")
    if kline_count < config.KLINE_MIN_BARS_THRESHOLD:
        missing_fields.append(f"kline_count={kline_count}(<{config.KLINE_MIN_BARS_THRESHOLD})")

    abnormal_fields = _detect_abnormal_fields(snapshot, klines_list)
    stale_fields = _detect_stale_fields(snapshot, klines_list)

    # ── 延迟计算 ──
    delay_minutes = None
    if snapshot and snapshot.get("provider_timestamp"):
        try:
            pts = datetime.fromisoformat(snapshot["provider_timestamp"].replace("Z", "+00:00"))
            delay_minutes = int((datetime.now(pts.tzinfo) - pts).total_seconds() / 60)
        except (ValueError, TypeError):
            pass

    delay_trading_days = None
    if latest_kline_date:
        delay_trading_days = _days_between(latest_kline_date, today)

    # ── 缓存状态 ──
    cache_status = "NOT_CACHED"
    if snapshot and snapshot.get("fetched_at"):
        try:
            fa = datetime.fromisoformat(snapshot["fetched_at"])
            age = (datetime.now() - fa).total_seconds()
            if age < config.CACHE_TTL_SECONDS:
                cache_status = "FRESH"
            elif age < config.CACHE_STALE_TTL_SECONDS:
                cache_status = "STALE_BUT_USABLE"
            else:
                cache_status = "EXPIRED"
        except (ValueError, TypeError):
            cache_status = "UNKNOWN"

    # ── conclusion ──
    parts = []
    if overall_status == "READY":
        parts.append("数据完整，可用于投研分析")
    elif overall_status == "PARTIAL":
        parts.append("部分数据缺失或过期，仅作参考")
    else:
        parts.append("数据不足，无法形成有效结论")
    if abnormal_fields:
        parts.append(f"异常字段: {', '.join(abnormal_fields)}")
    if snapshot_status == "NOT_READY":
        parts.append("快照数据不可用")
    if kline_status == "NOT_READY":
        parts.append("K线数据不可用")

    return {
        "code": code,
        "market": market,
        "snapshot_status": snapshot_status,
        "kline_status": kline_status,
        "overall_status": overall_status,
        "missing_fields": json.dumps(missing_fields, ensure_ascii=False) if missing_fields else None,
        "stale_fields": json.dumps(stale_fields, ensure_ascii=False) if stale_fields else None,
        "abnormal_fields": json.dumps(abnormal_fields, ensure_ascii=False) if abnormal_fields else None,
        "delay_minutes": delay_minutes,
        "delay_trading_days": delay_trading_days,
        "cache_status": cache_status,
        "conclusion": "; ".join(parts) if parts else "未评估",
    }
