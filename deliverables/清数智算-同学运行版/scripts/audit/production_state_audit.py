"""Read-only production-state audit artifact generator.

This script only reads source files and the SQLite database in read-only mode.
It emits CSV evidence for the external audit report; it does not mutate schema,
business data, or application code.
"""

from __future__ import annotations

import csv
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "reports"
DB_PATH = ROOT / "backend" / "stock_agent.db"
AUDIT_AT = datetime.now(timezone.utc).isoformat()


def query(conn: sqlite3.Connection, sql: str, params: tuple = ()):
    return conn.execute(sql, params).fetchone()[0]


def write_csv(path: Path, headers: list[str], rows: list[dict[str, object]]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    REPORTS.mkdir(parents=True, exist_ok=True)
    uri = f"file:{DB_PATH.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        tables = {
            "stocks": query(conn, "SELECT COUNT(*) FROM stocks"),
            "stock_scores": query(conn, "SELECT COUNT(*) FROM stock_scores"),
            "trade_signals": query(conn, "SELECT COUNT(*) FROM trade_signals"),
            "daily_prices": query(conn, "SELECT COUNT(*) FROM daily_prices"),
            "financial_metrics": query(conn, "SELECT COUNT(*) FROM financial_metrics"),
        }
        score_real = query(conn, "SELECT COUNT(*) FROM stock_scores WHERE score_source='real_calculated'")
        score_date = query(conn, "SELECT MAX(score_date) FROM stock_scores")
        signal_date = query(conn, "SELECT MAX(signal_date) FROM trade_signals")
        price_date = query(conn, "SELECT MAX(trade_date) FROM daily_prices")
        financial_stocks = query(conn, "SELECT COUNT(DISTINCT stock_id) FROM financial_metrics")
        price_stocks = query(conn, "SELECT COUNT(DISTINCT stock_id) FROM daily_prices")
        valuation_latest = query(
            conn,
            """SELECT COUNT(*) FROM valuation_snapshots_staging_v2
               WHERE is_latest=1""",
        )
        valuation_missing = query(
            conn,
            """SELECT COUNT(*) FROM valuation_snapshots_staging_v2
               WHERE is_latest=1 AND pe_ratio IS NULL AND pb_ratio IS NULL""",
        )
        invalid_ohlc = query(
            conn,
            """SELECT COUNT(*) FROM daily_prices
               WHERE open IS NULL OR high IS NULL OR low IS NULL OR close IS NULL
                  OR high < low OR high < open OR high < close
                  OR low > open OR low > close""",
        )
        pre_close_missing = query(conn, "SELECT COUNT(*) FROM daily_prices WHERE pre_close IS NULL")
        summary_rows = [
            {"audit_at": AUDIT_AT, "metric": "stocks", "value": tables["stocks"], "unit": "rows", "evidence": "backend/stock_agent.db"},
            {"audit_at": AUDIT_AT, "metric": "stock_scores", "value": tables["stock_scores"], "unit": "rows", "evidence": "backend/stock_agent.db"},
            {"audit_at": AUDIT_AT, "metric": "stock_scores_real_calculated", "value": score_real, "unit": "rows", "evidence": "stock_scores.score_source"},
            {"audit_at": AUDIT_AT, "metric": "trade_signals", "value": tables["trade_signals"], "unit": "rows", "evidence": "backend/stock_agent.db"},
            {"audit_at": AUDIT_AT, "metric": "daily_prices", "value": tables["daily_prices"], "unit": "rows", "evidence": "backend/stock_agent.db"},
            {"audit_at": AUDIT_AT, "metric": "daily_price_distinct_stocks", "value": price_stocks, "unit": "stocks", "evidence": "daily_prices.stock_id"},
            {"audit_at": AUDIT_AT, "metric": "financial_metrics", "value": tables["financial_metrics"], "unit": "rows", "evidence": "backend/stock_agent.db"},
            {"audit_at": AUDIT_AT, "metric": "financial_metric_distinct_stocks", "value": financial_stocks, "unit": "stocks", "evidence": "financial_metrics.stock_id"},
            {"audit_at": AUDIT_AT, "metric": "latest_valuation_rows", "value": valuation_latest, "unit": "rows", "evidence": "valuation_snapshots_staging_v2"},
            {"audit_at": AUDIT_AT, "metric": "latest_valuation_pe_pb_both_missing", "value": valuation_missing, "unit": "rows", "evidence": "valuation_snapshots_staging_v2"},
            {"audit_at": AUDIT_AT, "metric": "invalid_ohlc_rows", "value": invalid_ohlc, "unit": "rows", "evidence": "daily_prices constraints query"},
            {"audit_at": AUDIT_AT, "metric": "daily_price_pre_close_missing", "value": pre_close_missing, "unit": "rows", "evidence": "daily_prices.pre_close"},
            {"audit_at": AUDIT_AT, "metric": "latest_stock_score_date", "value": score_date, "unit": "date", "evidence": "MAX(stock_scores.score_date)"},
            {"audit_at": AUDIT_AT, "metric": "latest_signal_date", "value": signal_date, "unit": "date", "evidence": "MAX(trade_signals.signal_date)"},
            {"audit_at": AUDIT_AT, "metric": "latest_price_date", "value": price_date, "unit": "date", "evidence": "MAX(daily_prices.trade_date)"},
        ]
    finally:
        conn.close()

    write_csv(REPORTS / "audit-data-summary.csv", ["audit_at", "metric", "value", "unit", "evidence"], summary_rows)

    route_rows = [
        ("/", "首页/入口", "展示可用", "未做浏览器验证", "frontend/src/app/page.tsx"),
        ("/login", "登录注册", "代码与后端测试覆盖", "未做真实登录态走查", "frontend/src/app/login/page.tsx; backend/app/api/auth.py"),
        ("/stocks", "个股评分库", "数据可读、接口与测试存在", "财务覆盖不足，未做运行态验证", "frontend/src/app/stocks/page.tsx; backend/app/api/stocks.py"),
        ("/stocks/[symbol]", "个股详情", "代码存在", "未验证全链路", "frontend/src/app/stocks/[symbol]/page.tsx"),
        ("/signals", "研究信号", "数据可读、接口存在", "未验证运行态延迟", "frontend/src/app/signals/page.tsx; backend/app/api/signals.py"),
        ("/pools", "策略池", "代码与测试存在", "策略适用性未完成实盘验证", "frontend/src/app/pools/page.tsx; backend/app/api/pools.py"),
        ("/dashboard", "仪表盘", "页面与接口存在", "数据口径需持续核验", "frontend/src/app/dashboard/page.tsx; backend/app/api/dashboard.py"),
        ("/reports", "报告中心", "生成与状态代码存在", "报告事实性依赖数据状态", "frontend/src/app/reports/page.tsx; backend/app/api/reports.py"),
        ("/backtest", "回测", "点时与队列代码、测试存在", "Redis worker/浏览器未运行验证", "frontend/src/app/backtest/page.tsx; backend/app/api/backtest.py"),
        ("/free-stocks", "免费股票库", "页面与接口存在", "与评分库存在定位重叠", "frontend/src/app/free-stocks/page.tsx; backend/app/api/free_stocks.py"),
        ("/profile", "个人中心", "代码与权限测试存在", "未做真实用户走查", "frontend/src/app/profile/page.tsx; backend/app/api/profile.py"),
        ("/settings", "设置", "代码存在", "外部数据源配置未做生产验证", "frontend/src/app/settings/page.tsx; backend/app/api/settings.py"),
        ("/admin", "管理后台", "接口、角色测试存在", "未做生产权限/审计现场验证", "frontend/src/app/admin/page.tsx; backend/app/api/admin.py"),
    ]
    write_csv(
        REPORTS / "audit-function-matrix.csv",
        ["route", "function", "evidence_status", "limitation", "evidence"],
        [{"route": r, "function": f, "evidence_status": s, "limitation": l, "evidence": e} for r, f, s, l, e in route_rows],
    )

    risk_rows = [
        ("R-001", "P0", "评分来源语义不足", "real_calculated 可包含价格驱动降级评分，可能被误解为完整基本面评分", "score_source 与 batch_score.py", "暂停对外投资结论；增加完整性分层与强制提示", "待修复"),
        ("R-002", "P0", "生产链路未现场验证", "本机无服务监听、无浏览器走查，无法证明登录、权限、接口和页面闭环", "端口检查、启动尝试、无浏览器能力", "部署隔离环境后执行真实用户验收", "未验证"),
        ("R-003", "P1", "基本面覆盖不足", "8421只股票中仅545只存在财务指标记录", "audit-data-summary.csv", "补齐来源或明确数据覆盖边界", "待修复"),
        ("R-004", "P1", "估值字段缺失", "最新估值快照中342行PE/PB同时为空", "audit-data-summary.csv", "区分缺失、过期与不可用，不用默认值掩盖", "待修复"),
        ("R-005", "P1", "行情字段完整性", "daily_prices.pre_close 全量缺失；当前OHLC异常行已为0", "audit-data-summary.csv", "修复采集契约并阻断不完整数据进入计算", "待修复"),
        ("R-006", "P1", "异步回测依赖", "生产 compose 依赖 Redis worker，但本机未验证运行态", "infra/docker-compose.production.yml; app/core/redis.py", "部署后做队列、重试、恢复与监控验收", "未验证"),
        ("R-007", "P2", "工程质量警告", "lint 有依赖数组与 img 警告；无 typecheck 脚本", "npm run lint/typecheck", "补齐类型检查并清理警告", "待改进"),
        ("R-008", "P2", "产品入口重叠", "评分库与免费股票库定位和数据边界可能让用户困惑", "前端路由与功能矩阵", "合并或明确入口职责", "建议"),
        ("R-009", "P2", "供应商授权与成本证据不足", "代码有 Tushare 适配器，iFinD 明确未配置，未见授权/预算证明", "data_provider 目录与配置", "补齐供应商合同、预算、限频和数据血缘记录", "未验证"),
        ("R-010", "P3", "部署可复现性", "Docker CLI 不可用，无法验证生产 compose", "docker compose config", "在 CI/部署环境验证镜像与迁移", "未验证"),
    ]
    write_csv(
        REPORTS / "audit-risk-register.csv",
        ["risk_id", "severity", "title", "evidence_finding", "evidence", "recommendation", "status"],
        [{"risk_id": i, "severity": p, "title": t, "evidence_finding": f, "evidence": e, "recommendation": r, "status": s} for i, p, t, f, e, r, s in risk_rows],
    )
    print(f"audit_at={AUDIT_AT}")
    print(f"db={DB_PATH}")
    print(f"reports={REPORTS}")
    print(f"metrics={len(summary_rows)} routes={len(route_rows)} risks={len(risk_rows)}")


if __name__ == "__main__":
    main()
