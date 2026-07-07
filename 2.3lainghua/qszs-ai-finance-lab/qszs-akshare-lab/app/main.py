# -*- coding: utf-8 -*-
"""
qszs-akshare-lab CLI 入口
=========================
命令:
  python -m app.main probe            → 探测 P0 接口
  python -m app.main fetch-snapshot    → 拉取快照行情
  python -m app.main fetch-kline       → 拉取日K线
  python -m app.main audit             → 全池数据质量审计
  python -m app.main report <code>     → 生成单股 Markdown 报告
  python -m app.main all               → 一键运行全部(probe→fetch→audit→report)
"""

import logging
import os
import sys
import time
from pathlib import Path
from datetime import datetime

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import (
    LOG_DIR, LOG_LEVEL, LOG_FORMAT, DAILY_REPORT_DIR, load_watchlist, get_enabled_stocks,
)
from app import storage
from app.report_builder import build_single_stock_report, save_report

os.makedirs(LOG_DIR, exist_ok=True)
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format=LOG_FORMAT,
    handlers=[
        logging.FileHandler(LOG_DIR / "main.log", encoding="utf-8"),
        logging.StreamHandler(sys.stderr),
    ],
)
logger = logging.getLogger("main")


def cmd_probe():
    """运行接口探测。"""
    from scripts.probe_akshare import main as probe_main
    probe_main()


def cmd_fetch_snapshot():
    """运行快照采集。"""
    from scripts.fetch_snapshot import main as snap_main
    snap_main()


def cmd_fetch_kline():
    """运行K线采集。"""
    from scripts.fetch_kline import main as kline_main
    kline_main()


def cmd_audit():
    """运行质量审计。"""
    from scripts.audit_universe import main as audit_main
    audit_main()


def cmd_report(code: str):
    """生成单股 Markdown 报告。"""
    storage.init_db()

    # 推断 market
    watchlist = load_watchlist()
    stocks = get_enabled_stocks(watchlist)
    match = next((s for s in stocks if s["code"] == code), None)
    if not match:
        # 尝试按代码前缀判断
        if code.isdigit() and len(code) <= 5:
            market = "HK"
        else:
            market = "A"
    else:
        market = match["market"]

    report = build_single_stock_report(code, market)
    today_str = datetime.now().strftime("%Y%m%d")
    path = DAILY_REPORT_DIR / f"{code}_{today_str}.md"
    save_report(report, str(path))
    logger.info("报告已保存: %s", path)
    print(report)


def cmd_all():
    """一键执行全流程。"""
    logger.info("=" * 60)
    logger.info("qszs-akshare-lab P0 全流程开始")
    logger.info("=" * 60)

    total_start = time.time()

    logger.info(">>> Step 1/5: probe_akshare")
    cmd_probe()

    logger.info(">>> Step 2/5: fetch_snapshot")
    cmd_fetch_snapshot()

    logger.info(">>> Step 3/5: fetch_kline")
    cmd_fetch_kline()

    logger.info(">>> Step 4/5: audit_universe")
    cmd_audit()

    logger.info(">>> Step 5/5: 生成报告")
    storage.init_db()
    watchlist = load_watchlist()
    stocks = get_enabled_stocks(watchlist)
    for s in stocks:
        logger.info("  生成报告: [%s] %s", s["market"], s["code"])
        cmd_report(s["code"])

    total_elapsed = int(time.time() - total_start)
    logger.info("全流程完成: %ds", total_elapsed)


def print_usage():
    print("qszs-akshare-lab CLI")
    print("====================")
    print("  python -m app.main probe           探测 P0 接口")
    print("  python -m app.main fetch-snapshot   采集快照行情")
    print("  python -m app.main fetch-kline      采集日K线")
    print("  python -m app.main audit            数据质量审计")
    print("  python -m app.main report <code>    生成单股 Markdown 报告")
    print("  python -m app.main all              一键全流程")
    print("")
    print("示例:")
    print("  python -m app.main report 600519")
    print("  python -m app.main report 00700")


def main():
    if len(sys.argv) < 2:
        print_usage()
        sys.exit(0)

    cmd = sys.argv[1]
    if cmd == "probe":
        cmd_probe()
    elif cmd in ("fetch-snapshot", "fetch_snapshot"):
        cmd_fetch_snapshot()
    elif cmd in ("fetch-kline", "fetch_kline"):
        cmd_fetch_kline()
    elif cmd == "audit":
        cmd_audit()
    elif cmd == "report":
        if len(sys.argv) < 3:
            print("用法: python -m app.main report <股票代码>")
            sys.exit(1)
        cmd_report(sys.argv[2])
    elif cmd == "all":
        cmd_all()
    else:
        print(f"未知命令: {cmd}")
        print_usage()
        sys.exit(1)


if __name__ == "__main__":
    main()
