# -*- coding: utf-8 -*-
"""
qszs-akshare-lab 字段标准化器
============================
设计原则：
- 不修改原始 DataFrame（provider 返回什么就记录什么）。
- 负责：字段映射 → 单位推断 → 安全类型转换 → 缺失字段标注。
- 所有的单位标注都基于"推断"而非"确信"——在 probe 确认前必须标注为 INFERRED。
"""

import logging
import math
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# ── 列名映射表 ─────────────────────────────────────────────
# 格式: {"原始列名": "标准列名"}
# 东方财富 A股快照 stock_zh_a_spot_em() 字段映射
A_SPOT_EM_COLUMN_MAP = {
    "代码": "code",
    "名称": "name",
    "最新价": "price",
    "涨跌幅": "change_pct",
    "涨跌额": "change_amount",
    "成交量": "volume",
    "成交额": "amount",
    "振幅": "amplitude",
    "换手率": "turnover_rate",
    "量比": "volume_ratio",
    "市盈率-动态": "pe_ratio",
    "市净率": "pb_ratio",
    "总市值": "total_market_cap",
    "流通市值": "float_market_cap",
    "最高": "high",
    "最低": "low",
    "今开": "open_price",
    "昨收": "pre_close",
    "60日涨跌幅": "change_60d",
    "52周最高": "high_52w",
    "52周最低": "low_52w",
}

# 东方财富 A股日K线 stock_zh_a_hist() 字段映射
A_KLINE_EM_COLUMN_MAP = {
    "日期": "trade_date",
    "开盘": "open",
    "收盘": "close",
    "最高": "high",
    "最低": "low",
    "成交量": "volume",
    "成交额": "amount",
    "涨跌幅": "pct_chg",
    "涨跌额": "change_amount",
    "振幅": "amplitude",
    "换手率": "turnover_rate",
}

# 东方财富港股快照 stock_hk_spot_em() 字段映射 (字段名可能与A股相同或不同, 需probe确认)
HK_SPOT_EM_COLUMN_MAP = {
    "代码": "code",
    "名称": "name",
    "最新价": "price",
    "涨跌幅": "change_pct",
    "成交量": "volume",
    "成交额": "amount",
    "换手率": "turnover_rate",
    "量比": "volume_ratio",
    "市盈率": "pe_ratio",
    "市净率": "pb_ratio",
    "总市值": "total_market_cap",
    "流通市值": "float_market_cap",
    "振幅": "amplitude",
    "52周最高": "high_52w",
    "52周最低": "low_52w",
}

# 东方财富港股日K线 stock_hk_hist() 字段映射
HK_KLINE_EM_COLUMN_MAP = A_KLINE_EM_COLUMN_MAP  # 港股K线与A股K线字段名相同

# ── 单位推断规则 ───────────────────────────────────────────
# 推断基于 daily_stock_analysis 源码交叉验证:
#   - akshare_fetcher.py:1020-1042: safe_float(row.get('总市值')) 直接取值, 不转换, 说明东财返回"元"
#   - akshare_fetcher.py:1329: circ_mv=safe_float(fields[44]) * 100000000 腾讯市值从"亿"转换为"元"

UNIT_INFERENCE = {
    "price": {"unit": "CNY", "source": "inferred_from_source_usage"},
    "volume": {"unit": "shares", "source": "inferred_from_source_usage"},
    "amount": {"unit": "CNY", "source": "inferred_from_source_usage"},
    "total_market_cap": {"unit": "CNY", "source": "inferred_from_daily_stock_analysis_akshare_fetcher_L1020"},
    "float_market_cap": {"unit": "CNY", "source": "inferred_from_daily_stock_analysis_akshare_fetcher_L1020"},
    "pe_ratio": {"unit": "multiple", "source": "standard"},
    "pb_ratio": {"unit": "multiple", "source": "standard"},
    "change_pct": {"unit": "percent", "source": "standard"},
    "turnover_rate": {"unit": "percent", "source": "standard"},
    "volume_ratio": {"unit": "multiple", "source": "standard"},
    "amplitude": {"unit": "percent", "source": "standard"},
    "pct_chg": {"unit": "percent", "source": "standard"},
    "open": {"unit": "CNY", "source": "same_as_price"},
    "high": {"unit": "CNY", "source": "same_as_price"},
    "low": {"unit": "CNY", "source": "same_as_price"},
    "close": {"unit": "CNY", "source": "same_as_price"},
    "pre_close": {"unit": "CNY", "source": "same_as_price"},
    "open_price": {"unit": "CNY", "source": "same_as_price"},
}

# ── 安全类型转换 ───────────────────────────────────────────

def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    """安全转换为 float，处理 None / NaN / 空字符串 / '-'。"""
    if value is None:
        return default
    if isinstance(value, (int, float)):
        try:
            if math.isnan(float(value)):
                return default
            return float(value)
        except (ValueError, TypeError):
            return default
    s = str(value).strip().replace(",", "")
    if s in ("", "-", "--", "nan", "NaN", "None", "null", "NA", "N/A"):
        return default
    try:
        return float(s)
    except (ValueError, TypeError):
        return default


def safe_int(value: Any, default: Optional[int] = None) -> Optional[int]:
    """安全转换为 int。"""
    f = safe_float(value, default=None)
    if f is not None:
        return int(f)
    return default


# ── 代码标准化 ─────────────────────────────────────────────

def normalize_symbol(code: str, market: str) -> str:
    """
    标准化股票代码。
    A股: 保持6位数字。如 'sh600519' → '600519', '600519.SH' → '600519'。
    港股: 保持5位数字。如 'HK00700' → '00700', '1810.HK' → '01810'。
    基于 daily_stock_analysis base.py:70-149 normalize_stock_code() 的简化版。
    """
    c = str(code).strip().upper()
    if market == "A":
        if "." in c:
            base, suffix = c.rsplit(".", 1)
            if suffix in ("SH", "SZ", "BJ") and base.isdigit():
                return base
            if base in ("SH", "SZ", "BJ") and suffix.isdigit():
                return suffix
        for prefix in ("SH", "SZ", "BJ"):
            if c.startswith(prefix) and len(c) > 2 and c[2:].isdigit():
                return c[2:]
        if c.isdigit() and len(c) == 6:
            return c
        return c
    elif market == "HK":
        if c.endswith(".HK"):
            digits = c[:-3]
            if digits.isdigit():
                return digits.zfill(5)
        if c.startswith("HK"):
            digits = c[2:]
            if digits.isdigit():
                return digits.zfill(5)
        if c.isdigit() and len(c) <= 5:
            return c.zfill(5)
        return c
    return c


def normalize_market(code: str, market_hint: str) -> str:
    """推断市场标记。"""
    market = str(market_hint).upper().strip()
    if market in ("A", "HK"):
        return market
    c = str(code).strip().upper()
    if c.startswith("HK") or c.endswith(".HK"):
        return "HK"
    if c.isdigit() and len(c) <= 5:
        return "HK"
    return "A"


# ── 单位推断 ───────────────────────────────────────────────

def infer_unit(field: str) -> Dict:
    """返回字段的单位信息。{unit, source, confidence}。"""
    info = UNIT_INFERENCE.get(field, {})
    return {
        "field": field,
        "unit": info.get("unit", "UNKNOWN"),
        "source": info.get("source", "no_evidence"),
        "confidence": "HIGH" if info.get("source") == "standard" else ("MEDIUM" if info.get("source", "").startswith("inferred_") else "LOW"),
    }


# ── 字段标准化 ─────────────────────────────────────────────

def validate_required_fields(data: Dict, required_fields: List[str]) -> List[str]:
    """检查必填字段，返回缺失字段列表。"""
    missing = []
    for f in required_fields:
        v = data.get(f)
        if v is None or (isinstance(v, float) and math.isnan(v)):
            missing.append(f)
    return missing


def _build_unit_map(fields: List[str]) -> Dict[str, Dict]:
    return {f: infer_unit(f) for f in fields}


def normalize_snapshot(raw_row: Dict, market: str, source: str,
                       source_function: str) -> Dict:
    """
    标准化一条快照记录。
    返回的 dict 可直接传给 storage.upsert_snapshot()。
    """
    # 代码标准化
    raw_code = str(raw_row.get("code", raw_row.get("代码", "")))
    normalized_code = normalize_symbol(raw_code, market)
    actual_market = normalize_market(normalized_code, market)

    record = {
        "code": normalized_code,
        "market": actual_market,
        "name": str(raw_row.get("name", raw_row.get("名称", ""))),
        "source": source,
        "source_function": source_function,
        "provider_timestamp": datetime.now(timezone.utc).isoformat(),
    }

    # 数值字段映射
    numeric_fields = [
        ("price", "price"),
        ("change_pct", "change_pct"),
        ("volume", "volume"),
        ("amount", "amount"),
        ("turnover_rate", "turnover_rate"),
        ("volume_ratio", "volume_ratio"),
        ("pe_ratio", "pe_ratio"),
        ("pb_ratio", "pb_ratio"),
        ("total_market_cap", "total_market_cap"),
        ("float_market_cap", "float_market_cap"),
        ("high", "high"),
        ("low", "low"),
        ("open_price", "open_price"),
        ("pre_close", "pre_close"),
        ("amplitude", "amplitude"),
    ]

    for std_key, raw_key in numeric_fields:
        record[std_key] = safe_float(raw_row.get(raw_key))

    # 单位映射
    populated_fields = [k for k, v in record.items() if v is not None and k not in ("code", "market", "name", "source", "source_function", "provider_timestamp")]
    record["unit_map"] = _build_unit_map(populated_fields)

    # 缺失字段
    required = ["price", "change_pct", "volume", "amount", "pe_ratio", "pb_ratio", "total_market_cap", "float_market_cap"]
    record["missing_fields"] = validate_required_fields(record, required)

    return record


def normalize_kline(raw_row: Dict, market: str, source: str,
                    source_function: str, adjust: str = "qfq") -> Dict:
    """
    标准化一条K线记录。
    返回的 dict 可直接传给 storage.upsert_kline()。
    """
    raw_code = str(raw_row.get("code", raw_row.get("代码", "")))
    normalized_code = normalize_symbol(raw_code, market)
    actual_market = normalize_market(normalized_code, market)

    trade_date = str(raw_row.get("trade_date", raw_row.get("日期", "")))
    if not trade_date or trade_date == "None":
        trade_date = datetime.now().strftime("%Y-%m-%d")

    record = {
        "code": normalized_code,
        "market": actual_market,
        "trade_date": trade_date,
        "adjust": adjust,
        "source": source,
        "source_function": source_function,
    }

    numeric_fields = [
        ("open", "open"),
        ("high", "high"),
        ("low", "low"),
        ("close", "close"),
        ("volume", "volume"),
        ("amount", "amount"),
        ("pct_chg", "pct_chg"),
    ]

    for std_key, raw_key in numeric_fields:
        record[std_key] = safe_float(raw_row.get(raw_key))

    populated_fields = [k for k, v in record.items() if v is not None and k not in ("code", "market", "trade_date", "adjust", "source", "source_function")]
    record["unit_map"] = _build_unit_map(populated_fields)

    required = ["open", "high", "low", "close", "volume"]
    record["missing_fields"] = validate_required_fields(record, required)

    return record


def normalize_snapshots_from_df(df, market: str, source: str,
                                source_function: str) -> List[Dict]:
    """
    从 AKShare 返回的原始 DataFrame 批量标准化快照。
    列名预计为中文(东方财富格式)。使用 A_SPOT_EM_COLUMN_MAP 映射。
    """
    if df is None or df.empty:
        return []

    # 建立列名映射
    column_map = A_SPOT_EM_COLUMN_MAP if market == "A" else HK_SPOT_EM_COLUMN_MAP

    # 将中文列名先转为英文
    df_mapped = df.rename(columns=column_map)

    results = []
    for _, row in df_mapped.iterrows():
        record = normalize_snapshot(row.to_dict(), market, source, source_function)
        results.append(record)
    return results


def normalize_klines_from_df(df, code: str, market: str, source: str,
                              source_function: str, adjust: str = "qfq") -> List[Dict]:
    """
    从 AKShare 返回的原始 DataFrame 批量标准化K线。
    """
    if df is None or df.empty:
        return []

    column_map = A_KLINE_EM_COLUMN_MAP  # A股和港股K线字段名相同

    df_mapped = df.rename(columns=column_map)
    if "code" not in df_mapped.columns:
        df_mapped["code"] = code

    results = []
    for _, row in df_mapped.iterrows():
        record = normalize_kline(row.to_dict(), market, source, source_function, adjust)
        results.append(record)
    return results
