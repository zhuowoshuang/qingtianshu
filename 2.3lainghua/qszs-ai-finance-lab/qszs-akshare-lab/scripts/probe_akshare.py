# -*- coding: utf-8 -*-
"""
qszs-akshare-lab P0 接口探测脚本
================================
实际调用 AKShare 的 P0 + 可选接口，记录字段/样例/耗时/失败原因。
输出: data/probes/*.json + reports/probe_akshare_result.md
"""

import json
import logging
import os
import sys
import time
from pathlib import Path
from datetime import datetime

# 确保项目根在 sys.path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import PROBE_DIR, PROBE_REPORT_PATH, LOG_DIR, LOG_LEVEL, LOG_FORMAT
from app import akshare_provider as provider
from app import storage
from app.report_builder import build_probe_report, save_report

os.makedirs(LOG_DIR, exist_ok=True)
os.makedirs(PROBE_DIR, exist_ok=True)

logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format=LOG_FORMAT,
    handlers=[
        logging.FileHandler(LOG_DIR / "probe_akshare.log", encoding="utf-8"),
        logging.StreamHandler(sys.stderr),
    ],
)
logger = logging.getLogger("probe_akshare")


def run_probes() -> dict:
    """运行所有接口探测，返回探测结果 dict。"""
    results = {}

    # ── P0: 必须成功的 5 个接口 ──
    p0_probes = [
        ("probe_a_spot", provider.probe_a_spot),
        ("probe_hk_spot", provider.probe_hk_spot),
        ("probe_a_kline", lambda: provider.probe_a_kline("600519")),
        ("probe_hk_kline", lambda: provider.probe_hk_kline("00700")),
        ("probe_trade_calendar", provider.get_trade_calendar),
    ]

    for name, func in p0_probes:
        logger.info("探测 P0 接口: %s", name)
        result = func()
        results[name] = result
        # 保存到 raw_probes 表
        success = result.get("success", False)
        data = result.get("data", {}) or {}
        storage.save_raw_probe(
            interface_name=name,
            success=success,
            columns=data.get("columns"),
            head3=data.get("head_3") or data.get("head_3"),
            shape=data.get("shape"),
            elapsed_ms=result.get("elapsed_ms", 0),
            error_type=result.get("error_type"),
            error_msg=result.get("error"),
            source_module="akshare",
        )
        # 保存 JSON 到 probes 目录
        probe_file = PROBE_DIR / f"{name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        with open(probe_file, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2, default=str)

        if success:
            logger.info("  ✅ 成功: %dms, shape=%s", result.get("elapsed_ms", 0), data.get("shape"))
        else:
            logger.warning("  ❌ 失败: %s (%s)", result.get("error", "?"), result.get("error_type", "?"))

    # ── 非 P0: 可选探测 ──
    optional_probes = [
        ("probe_financial", lambda: provider.probe_financial("600519")),
        ("probe_news", lambda: provider.probe_news("600519")),
        ("probe_notice", provider.probe_notice),
        ("probe_research_report", lambda: provider.probe_research_report("600519")),
    ]

    for name, func in optional_probes:
        logger.info("探测可选接口: %s", name)
        try:
            result = func()
        except Exception as e:
            result = {"success": False, "error": str(e), "error_type": type(e).__name__, "elapsed_ms": 0}
        results[name] = result
        success = result.get("success", False)
        data = result.get("data", {}) or {}
        storage.save_raw_probe(
            interface_name=name,
            success=success,
            columns=data.get("columns"),
            head3=data.get("head_3") or data.get("head_3"),
            shape=data.get("shape"),
            elapsed_ms=result.get("elapsed_ms", 0),
            error_type=result.get("error_type"),
            error_msg=result.get("error"),
            source_module="akshare",
        )
        if success:
            logger.info("  ✅ 成功: %dms", result.get("elapsed_ms", 0))
        else:
            logger.info("  ⚠️ 非阻塞失败: %s", result.get("error", "?"))

    return results


def main():
    logger.info("=" * 60)
    logger.info("qszs-akshare-lab P0 接口探测开始")
    logger.info("=" * 60)

    # 初始化数据库
    storage.init_db()

    # 运行探测
    results = run_probes()

    # 判断 P0 是否通过
    p0_keys = ["probe_a_spot", "probe_hk_spot", "probe_a_kline", "probe_hk_kline", "probe_trade_calendar"]
    p0_success = sum(1 for k in p0_keys if results.get(k, {}).get("success"))
    p0_ok = p0_success >= 4

    # 生成报告
    report = build_probe_report(results, p0_ok)
    save_report(report, PROBE_REPORT_PATH)

    logger.info("探测报告已保存: %s", PROBE_REPORT_PATH)
    logger.info("P0 结果: %d/5 通过 → %s", p0_success, "✅ PASS" if p0_ok else "❌ FAIL (阻塞后续)")

    if not p0_ok:
        logger.error("P0 接口未通过(>=4/5), 停止后续实现!")
        sys.exit(1)

    logger.info("P0 probe 完成, 可以继续 fetch_snapshot + fetch_kline")


if __name__ == "__main__":
    main()
