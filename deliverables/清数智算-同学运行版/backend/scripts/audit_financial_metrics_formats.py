"""只读审计脚本：financial_metrics 双格式统计

用法:
    python -m app.scripts.audit_financial_metrics_formats
    python -m app.scripts.audit_financial_metrics_formats --limit 20

不写数据库，仅输出统计报告。
"""
from __future__ import annotations

import argparse
import logging
import os
import re
import sys
from collections import Counter

from app.db.session import SessionLocal
from app.models.financial_metric import FinancialMetric
from app.services.financial_normalizer import normalize_report_period, normalize_percent_value

logger = logging.getLogger(__name__)

CHINESE_PERIOD_PATTERN = re.compile(r"^\d{4}(一季报|中报|半年报|三季报|年报)$")
QUARTER_PERIOD_PATTERN = re.compile(r"^\d{4}Q[1-4]$")


def _classify_period(raw: str | None) -> str:
    if not raw:
        return "null"
    value = str(raw).strip()
    if CHINESE_PERIOD_PATTERN.match(value):
        return "chinese"
    if QUARTER_PERIOD_PATTERN.match(value.upper()):
        return "quarter"
    return "unrecognized"


def audit(db, limit: int = 10) -> dict:
    rows = db.query(FinancialMetric).all()
    total = len(rows)

    period_classes = Counter(_classify_period(r.report_period) for r in rows)
    period_values = Counter((r.report_period or "null") for r in rows)

    # ROE 单位分布
    roe_gt_1 = 0
    roe_0_to_1 = 0
    roe_le_0_or_null = 0
    roe_decimal_samples: list = []
    roe_percent_samples: list = []
    for r in rows:
        roe = r.roe
        if roe is None or roe <= 0:
            roe_le_0_or_null += 1
        elif 0 < roe <= 1:
            roe_0_to_1 += 1
            if len(roe_decimal_samples) < limit:
                roe_decimal_samples.append({"stock_id": r.stock_id, "report_period": r.report_period, "roe": roe})
        elif roe > 1:
            roe_gt_1 += 1
            if len(roe_percent_samples) < limit:
                roe_percent_samples.append({"stock_id": r.stock_id, "report_period": r.report_period, "roe": roe})

    # 同 stock_id + 标准化报告期重复
    std_pairs: Counter = Counter()
    for r in rows:
        std = normalize_report_period(r.report_period)
        if std:
            std_pairs[(r.stock_id, std)] += 1
    duplicates = {k: v for k, v in std_pairs.items() if v > 1}

    # 样本抽取
    chinese_samples: list = []
    quarter_samples: list = []
    unrecognized_samples: list = []
    for r in rows:
        cls = _classify_period(r.report_period)
        if cls == "chinese" and len(chinese_samples) < limit:
            chinese_samples.append({"stock_id": r.stock_id, "report_period": r.report_period, "roe": r.roe})
        elif cls == "quarter" and len(quarter_samples) < limit:
            quarter_samples.append({"stock_id": r.stock_id, "report_period": r.report_period, "roe": r.roe})
        elif cls == "unrecognized" and len(unrecognized_samples) < limit:
            unrecognized_samples.append({"stock_id": r.stock_id, "report_period": r.report_period, "roe": r.roe})

    # 修复建议
    fix_chinese = period_classes["chinese"]
    fix_decimal = roe_0_to_1
    fix_unrecognized = period_classes["unrecognized"]

    return {
        "total_rows": total,
        "period_classes": dict(period_classes),
        "period_values_top": dict(period_values.most_common(10)),
        "roe_gt_1_percent_format": roe_gt_1,
        "roe_0_to_1_decimal_format": roe_0_to_1,
        "roe_le_0_or_null": roe_le_0_or_null,
        "roe_decimal_samples": roe_decimal_samples,
        "roe_percent_samples": roe_percent_samples,
        "chinese_samples": chinese_samples,
        "quarter_samples": quarter_samples,
        "unrecognized_samples": unrecognized_samples,
        "duplicate_std_period_pairs": dict(duplicates),
        "duplicate_pairs_count": len(duplicates),
        "suggested_fix": {
            "chinese_to_quarter": fix_chinese,
            "decimal_to_percent": fix_decimal,
            "unrecognized_need_review": fix_unrecognized,
            "duplicate_need_review": len(duplicates),
        },
    }


def _print_report(report: dict, limit: int) -> None:
    print("=" * 70)
    print("financial_metrics 双格式审计报告")
    print("=" * 70)
    print(f"总记录数: {report['total_rows']}")
    print()
    print("--- report_period 格式分布 ---")
    for cls, cnt in report["period_classes"].items():
        print(f"  {cls}: {cnt}")
    print(f"  值 Top10: {report['period_values_top']}")
    print()
    print("--- ROE 单位分布 ---")
    print(f"  百分比格式 (>1):     {report['roe_gt_1_percent_format']}")
    print(f"  小数格式 (0,1]:     {report['roe_0_to_1_decimal_format']}")
    print(f"  <=0 或 null:        {report['roe_le_0_or_null']}")
    print()
    print(f"--- 样本 (limit={limit}) ---")
    print(f"中文格式样本 ({len(report['chinese_samples'])}):")
    for s in report["chinese_samples"]:
        print(f"  stock_id={s['stock_id']} period={s['report_period']} roe={s['roe']}")
    print(f"Q 格式样本 ({len(report['quarter_samples'])}):")
    for s in report["quarter_samples"]:
        print(f"  stock_id={s['stock_id']} period={s['report_period']} roe={s['roe']}")
    print(f"无法识别样本 ({len(report['unrecognized_samples'])}):")
    for s in report["unrecognized_samples"]:
        print(f"  stock_id={s['stock_id']} period={s['report_period']} roe={s['roe']}")
    print(f"小数 ROE 样本 ({len(report['roe_decimal_samples'])}):")
    for s in report["roe_decimal_samples"]:
        print(f"  stock_id={s['stock_id']} period={s['report_period']} roe={s['roe']}")
    print(f"百分比 ROE 样本 ({len(report['roe_percent_samples'])}):")
    for s in report["roe_percent_samples"]:
        print(f"  stock_id={s['stock_id']} period={s['report_period']} roe={s['roe']}")
    print()
    print("--- 同 stock_id + 标准化报告期重复 ---")
    print(f"  重复对数: {report['duplicate_pairs_count']}")
    if report["duplicate_pairs_count"]:
        print(f"  重复明细: {report['duplicate_std_period_pairs']}")
    print()
    print("--- 建议修复数量 ---")
    for k, v in report["suggested_fix"].items():
        print(f"  {k}: {v}")


def main() -> None:
    parser = argparse.ArgumentParser(description="financial_metrics 双格式只读审计")
    parser.add_argument("--limit", type=int, default=10, help="样本抽取数量")
    parser.add_argument("--apply", action="store_true", help="无效果，本脚本只读")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        report = audit(db, limit=args.limit)
        _print_report(report, limit=args.limit)
    finally:
        db.close()


if __name__ == "__main__":
    if os.environ.get("LOG_LEVEL", "").upper() == "DEBUG":
        logging.basicConfig(level=logging.DEBUG)
    sys.exit(main())
