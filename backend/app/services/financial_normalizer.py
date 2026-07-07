"""财务指标标准化工具 — 解决 financial_metrics 双格式问题

问题背景：
- 同一字段 report_period 同时存在 "2026一季报" / "2026Q1" 等格式
- 同一字段 roe 同时存在 10.57 (百分比) 和 0.105687 (小数) 格式
- 前端/评分/报告读取时可能随机读到不同单位

本模块只做读取层标准化（方案 A），不改数据库表结构。
所有函数纯函数，不写库。
"""
from __future__ import annotations

from datetime import date
from typing import Any, Optional

from app.services.financial_periods import (
    CHINESE_REPORT_SUFFIXES,
    QUARTER_REPORT_SUFFIXES,
    normalize_report_period_to_date,
)


# ==================== report_period 标准化 ====================

# 中文 → Q 标准映射
_CHINESE_TO_QUARTER = {
    "一季报": "Q1",
    "中报": "Q2",
    "半年报": "Q2",
    "三季报": "Q3",
    "年报": "Q4",
}


def normalize_report_period(raw: str | None) -> str | None:
    """统一 report_period 为 "YYYYQn" 格式。

    输入示例:
        "2026一季报" → "2026Q1"
        "2026中报"  → "2026Q2"
        "2026三季报" → "2026Q3"
        "2026年报"  → "2026Q4"
        "2026Q1"    → "2026Q1"
        "2026Q4"    → "2026Q4"

    无法识别返回 None（不猜，不默认）。
    """
    if not raw:
        return None
    value = str(raw).strip()
    if not value:
        return None

    normalized = value.upper().replace(" ", "")

    # 已是 YYYYQn 格式
    if len(normalized) >= 6 and normalized[:4].isdigit() and normalized[4] in ("Q",) and normalized[5] in ("1", "2", "3", "4"):
        return f"{normalized[:4]}Q{normalized[5]}"

    # 中文格式
    for cn, q in _CHINESE_TO_QUARTER.items():
        if normalized.endswith(cn.upper()) and len(normalized) >= 4:
            year = normalized[:4]
            if year.isdigit():
                return f"{year}{q}"

    # Q 格式（防 lowercase）
    for suffix in ("Q1", "Q2", "Q3", "Q4"):
        if normalized.endswith(suffix) and len(normalized) >= 6:
            year = normalized[:4]
            if year.isdigit():
                return f"{year}{suffix}"

    return None


def report_period_sort_key(period: str | None) -> tuple[int, int] | None:
    """报告期排序键。

    "2026Q1" → (2026, 1)
    "2026Q4" → (2026, 4)
    无法识别返回 None（降级，不优先选）。
    """
    std = normalize_report_period(period)
    if not std or len(std) < 6:
        return None
    try:
        year = int(std[:4])
        quarter = int(std[5])
        if quarter < 1 or quarter > 4:
            return None
        return (year, quarter)
    except (ValueError, IndexError):
        return None


# ==================== 百分比字段标准化 ====================

def normalize_percent_value(value: float | None) -> float | None:
    """统一百分比字段为百分比数值。

    规则:
        0.105687  → 10.5687  （小数 → 百分比）
        10.57      → 10.57    （已是百分比，不动）
        None       → None

    边界:
        - 不把 105.0 再乘 100（>1 视为已是百分比）
        - 不对 PE/PB/EPS/收入/利润使用（仅 ROE/ROA/gross_margin/net_margin/debt_ratio）
        - 0 返回 0.0（不算缺失）
        - 负值（如负 ROE）保留符号，按绝对值判断是否小数
    """
    if value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if not (abs(v) == 0.0 or abs(v) == float("inf")) and v != v:  # NaN 检查
        return None
    if v == 0.0:
        return 0.0
    # |v| <= 1 视为小数格式（如 0.105687），乘 100 转百分比
    # |v| > 1 视为已是百分比（如 10.57），不动
    if abs(v) <= 1.0:
        return round(v * 100, 6)
    return v


# ==================== 行级标准化 ====================

# 百分比类字段清单（仅这些字段用 normalize_percent_value）
_PERCENT_FIELDS = ("roe", "roa", "gross_margin", "net_margin", "debt_to_assets", "roe_yoy", "or_yoy", "netprofit_yoy", "grossprofit_margin", "netprofit_margin")


def normalize_financial_metric_row(metric: Any) -> dict:
    """返回标准化后的字段值字典。不写数据库。

    返回字段:
        report_period_std: 标准化报告期 "YYYYQn" 或 None
        report_period_sort_key: (year, quarter) 或 None
        roe_pct, roa_pct, gross_margin_pct, net_margin_pct, debt_to_assets_pct: 百分比数值
    """
    if metric is None:
        return {
            "report_period_std": None,
            "report_period_sort_key": None,
            "roe_pct": None,
            "roa_pct": None,
            "gross_margin_pct": None,
            "net_margin_pct": None,
            "debt_to_assets_pct": None,
        }

    raw_period = getattr(metric, "report_period", None)
    std_period = normalize_report_period(raw_period)
    sort_key = report_period_sort_key(std_period) if std_period else None

    result: dict = {
        "report_period_std": std_period,
        "report_period_sort_key": sort_key,
    }

    for field in ("roe", "roa", "gross_margin", "net_margin", "debt_to_assets"):
        raw_val = getattr(metric, field, None)
        result[f"{field}_pct"] = normalize_percent_value(raw_val)

    return result


# ==================== 最新财报选择器 ====================

def select_latest_financial_metric(metrics: list[Any]) -> Any | None:
    """基于 normalize_report_period + report_period_sort_key 选择最新一期。

    - 不用中文字符串 max/desc 判最新
    - 无法识别 period 的记录降级，不优先选
    - 同期多条取 id 最大（最新写入）
    """
    if not metrics:
        return None
    candidates: list[tuple[tuple[int, int], int, Any]] = []
    for m in metrics:
        key = report_period_sort_key(getattr(m, "report_period", None))
        if key is None:
            continue
        mid = int(getattr(m, "id", 0) or 0)
        candidates.append((key, mid, m))
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return candidates[0][2]


def select_previous_financial_metric(metrics: list[Any], current: Any | None) -> Any | None:
    """选当前期的前一期财务记录。"""
    if current is None:
        return None
    current_key = report_period_sort_key(getattr(current, "report_period", None))
    if current_key is None:
        return None
    candidates: list[tuple[tuple[int, int], int, Any]] = []
    for m in metrics:
        if m is current:
            continue
        key = report_period_sort_key(getattr(m, "report_period", None))
        if key is None or key >= current_key:
            continue
        mid = int(getattr(m, "id", 0) or 0)
        candidates.append((key, mid, m))
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return candidates[0][2]
