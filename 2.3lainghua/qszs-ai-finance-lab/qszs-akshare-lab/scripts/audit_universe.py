# -*- coding: utf-8 -*-
"""
qszs-akshare-lab 全股票池数据质量审计脚本
=========================================
读取 snapshots + kline_daily → 运行 data_quality 评估 → 写 data_quality 表 → 生成审计报告。
"""

import logging
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import LOG_DIR, LOG_LEVEL, LOG_FORMAT, AUDIT_REPORT_PATH, load_watchlist, get_enabled_stocks
from app import storage
from app import data_quality
from app.report_builder import build_audit_report, save_report

os.makedirs(LOG_DIR, exist_ok=True)
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format=LOG_FORMAT,
    handlers=[
        logging.FileHandler(LOG_DIR / "audit_universe.log", encoding="utf-8"),
        logging.StreamHandler(sys.stderr),
    ],
)
logger = logging.getLogger("audit_universe")


def main():
    logger.info("=" * 60)
    logger.info("qszs-akshare-lab 数据质量审计开始")
    logger.info("=" * 60)

    storage.init_db()

    watchlist = load_watchlist()
    stocks = get_enabled_stocks(watchlist)
    logger.info("审计范围: %d 只股票", len(stocks))

    qualities = []
    for s in stocks:
        code = s["code"]
        market = s["market"]
        logger.info("评估: [%s] %s (%s)", market, code, s.get("name", ""))

        q = data_quality.assess_quality(code, market)
        storage.upsert_quality(q)
        qualities.append(q)

        logger.info("  → %s (snapshot=%s, kline=%s)",
                     q["overall_status"], q["snapshot_status"], q["kline_status"])

    # 统计
    ready = sum(1 for q in qualities if q["overall_status"] == "READY")
    partial = sum(1 for q in qualities if q["overall_status"] == "PARTIAL")
    not_ready = sum(1 for q in qualities if q["overall_status"] == "NOT_READY")
    logger.info("审计完成: READY=%d, PARTIAL=%d, NOT_READY=%d", ready, partial, not_ready)

    # 生成报告
    report = build_audit_report(qualities)
    save_report(report, AUDIT_REPORT_PATH)
    logger.info("审计报告已保存: %s", AUDIT_REPORT_PATH)


if __name__ == "__main__":
    main()
