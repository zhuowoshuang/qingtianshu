"""
清数智算 — 小样本真实数据覆盖审计脚本
只检查 SMALL_REAL_UNIVERSE 中的股票，不做全市场扫描。

运行方式: python scripts/audit_small_real_universe.py
输出: reports/small_real_universe_audit.md
"""
import sys
import os
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.session import SessionLocal
from app.models.stock import Stock
from app.models.daily_price import DailyPrice
from app.models.financial_metric import FinancialMetric
from app.models.technical_indicator import TechnicalIndicator
from app.models.stock_score import StockScore
from app.models.trade_signal import TradeSignal
from sqlalchemy import func

# ── 小样本真实股票池（A股核心标的）──
SMALL_REAL_UNIVERSE = [
    # 消费
    {"symbol": "600519", "name": "贵州茅台", "sector": "消费/白酒"},
    {"symbol": "000858", "name": "五粮液", "sector": "消费/白酒"},
    {"symbol": "000333", "name": "美的集团", "sector": "消费/家电"},
    # 金融
    {"symbol": "600036", "name": "招商银行", "sector": "金融/银行"},
    {"symbol": "601318", "name": "中国平安", "sector": "金融/保险"},
    {"symbol": "300059", "name": "东方财富", "sector": "金融/券商"},
    # 新能源+制造
    {"symbol": "300750", "name": "宁德时代", "sector": "新能源/锂电池"},
    {"symbol": "002594", "name": "比亚迪", "sector": "新能源/汽车"},
    {"symbol": "601012", "name": "隆基绿能", "sector": "新能源/光伏"},
    {"symbol": "601899", "name": "紫金矿业", "sector": "资源/矿业"},
    # 科技
    {"symbol": "002415", "name": "海康威视", "sector": "科技/安防"},
    {"symbol": "600276", "name": "恒瑞医药", "sector": "医药/制药"},
    # 公用
    {"symbol": "600900", "name": "长江电力", "sector": "公用/电力"},
]

# ── 演示评分源标记 ──
DEMO_SCORE_SOURCE = "quick_seed_demo"
REAL_SCORE_SOURCE = "real_calculated"
DEMO_SIGNAL_SOURCE = "quick_seed_demo"
REAL_SIGNAL_SOURCE = "real_calculated"

OUTPUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reports")
os.makedirs(OUTPUT_DIR, exist_ok=True)
OUTPUT_PATH = os.path.join(OUTPUT_DIR, "small_real_universe_audit.md")


def _safe_val(val, ndigits=None):
    """安全取值，None 返回 '-' """
    if val is None:
        return "-"
    if ndigits is not None:
        return round(float(val), ndigits)
    return val


def audit_stock(db, info: dict) -> dict:
    symbol = info["symbol"]
    expected_name = info["name"]
    result = {
        "symbol": symbol,
        "expected_name": expected_name,
        "actual_name": "",
        "in_db": False,
        "has_kline": False,
        "kline_rows": 0,
        "latest_price_date": "",
        "has_ohlcv": False,
        "has_volume": False,
        "has_valuation": False,
        "pe": None,
        "pb": None,
        "market_cap": None,
        "dividend_yield": None,
        "valuation_missing_fields": [],
        "has_financials": False,
        "financial_rows": 0,
        "latest_report_period": "",
        "roe": None,
        "eps": None,
        "revenue_yoy": None,
        "net_profit_yoy": None,
        "gross_margin": None,
        "debt_ratio": None,
        "free_cashflow": None,
        "financial_missing_fields": [],
        "has_real_score": False,
        "has_real_signal": False,
        "score_source": "",
        "score_total": None,
        "score_rating": "",
        "signal_type": "",
        "source_status": "",
        "is_demo_contaminated": False,
        "conclusion": "NOT_READY",
        "notes": [],
    }

    # 1. 股票基础信息
    stock = db.query(Stock).filter(Stock.symbol == symbol).first()
    if not stock:
        result["notes"].append("股票未入库")
        return result
    result["in_db"] = True
    result["actual_name"] = stock.name or ""

    if stock.name != expected_name:
        result["notes"].append(f"名称不匹配: DB={stock.name}, 预期={expected_name}")

    # 2. 行情/K线
    prices = db.query(DailyPrice).filter(DailyPrice.stock_id == stock.id).order_by(DailyPrice.trade_date.desc()).all()
    result["kline_rows"] = len(prices)

    if len(prices) >= 30:
        result["has_kline"] = True
        latest = prices[0]
        result["latest_price_date"] = str(latest.trade_date) if latest.trade_date else ""

        # OHLCV 完整性
        ohlcv_ok = all([
            latest.open is not None and latest.open > 0,
            latest.high is not None and latest.high > 0,
            latest.low is not None and latest.low > 0,
            latest.close is not None and latest.close > 0,
        ])
        result["has_ohlcv"] = ohlcv_ok
        result["has_volume"] = latest.volume is not None and latest.volume > 0

        # 估值字段
        has_pe = latest.pe is not None and latest.pe > 0
        has_pb = latest.pb is not None and latest.pb > 0
        result["pe"] = round(latest.pe, 2) if has_pe else None
        result["pb"] = round(latest.pb, 2) if has_pb else None
        result["market_cap"] = round(latest.market_cap, 0) if latest.market_cap else None
        result["dividend_yield"] = round(latest.dividend_yield, 2) if latest.dividend_yield else None

        result["has_valuation"] = has_pe and has_pb
        if not has_pe:
            result["valuation_missing_fields"].append("PE")
        if not has_pb:
            result["valuation_missing_fields"].append("PB")
        if not latest.market_cap:
            result["valuation_missing_fields"].append("总市值")
        if not latest.dividend_yield:
            result["valuation_missing_fields"].append("股息率")

        # 数据时效性
        if latest.trade_date:
            days_ago = (date.today() - latest.trade_date).days
            if days_ago > 5:
                result["notes"].append(f"行情延迟 {days_ago} 天")
            result["source_status"] = "tushare_cache" if days_ago > 1 else "tushare_live"
    else:
        result["notes"].append(f"K线不足: 仅 {len(prices)} 条 (需 ≥30)")

    # 3. 财务数据
    financials = db.query(FinancialMetric).filter(FinancialMetric.stock_id == stock.id).order_by(FinancialMetric.report_period.desc()).all()
    result["financial_rows"] = len(financials)

    if financials:
        result["has_financials"] = True
        latest_fin = financials[0]
        result["latest_report_period"] = latest_fin.report_period or ""

        result["roe"] = round(latest_fin.roe, 2) if latest_fin.roe is not None else None
        result["eps"] = round(latest_fin.eps, 2) if latest_fin.eps is not None else None
        result["revenue_yoy"] = round(latest_fin.revenue_yoy, 2) if latest_fin.revenue_yoy is not None else None
        result["net_profit_yoy"] = round(latest_fin.net_profit_yoy, 2) if latest_fin.net_profit_yoy is not None else None
        result["gross_margin"] = round(latest_fin.gross_margin, 2) if latest_fin.gross_margin is not None else None
        result["debt_ratio"] = round(latest_fin.debt_ratio, 2) if latest_fin.debt_ratio is not None else None
        result["free_cashflow"] = round(latest_fin.free_cashflow, 2) if latest_fin.free_cashflow is not None else None

        for field, label in [
            ("roe", "ROE"), ("eps", "EPS"), ("revenue_yoy", "营收同比"),
            ("net_profit_yoy", "净利润同比"), ("gross_margin", "毛利率"),
            ("debt_ratio", "资产负债率"), ("free_cashflow", "自由现金流"),
        ]:
            if getattr(latest_fin, field, None) is None:
                result["financial_missing_fields"].append(label)
    else:
        result["notes"].append("无财务数据")

    # 4. 评分
    score = db.query(StockScore).filter(StockScore.stock_id == stock.id).order_by(StockScore.score_date.desc()).first()
    if score:
        result["score_source"] = score.score_source or ""
        result["score_total"] = score.total_score
        result["score_rating"] = score.rating or ""

        if score.score_source == REAL_SCORE_SOURCE:
            result["has_real_score"] = True
        elif score.score_source == DEMO_SCORE_SOURCE:
            result["is_demo_contaminated"] = True
            result["notes"].append("评分来源为 quick_seed_demo（演示数据）")
        else:
            result["notes"].append(f"评分来源未知: {score.score_source}")
    else:
        result["notes"].append("无评分记录")

    # 5. 信号
    signal = db.query(TradeSignal).filter(TradeSignal.stock_id == stock.id).order_by(TradeSignal.signal_date.desc()).first()
    if signal:
        result["signal_type"] = signal.signal_type or ""
        if signal.signal_source == REAL_SIGNAL_SOURCE:
            result["has_real_signal"] = True
        elif signal.signal_source == DEMO_SIGNAL_SOURCE:
            result["is_demo_contaminated"] = True
            if "quick_seed_demo" not in str(result["notes"]):
                result["notes"].append("信号来源为 quick_seed_demo（演示数据）")

    # 6. 综合结论
    if result["has_kline"] and result["has_valuation"] and result["has_financials"] and result["has_real_score"] and result["has_real_signal"]:
        result["conclusion"] = "READY"
    elif result["has_kline"] and result["has_valuation"]:
        result["conclusion"] = "PARTIAL"
    else:
        result["conclusion"] = "NOT_READY"

    # 如果有演示污染但数据完整，降级为 PARTIAL
    if result["is_demo_contaminated"] and result["conclusion"] == "READY":
        result["conclusion"] = "PARTIAL"

    return result


def generate_report(results: list[dict]) -> str:
    ready = [r for r in results if r["conclusion"] == "READY"]
    partial = [r for r in results if r["conclusion"] == "PARTIAL"]
    not_ready = [r for r in results if r["conclusion"] == "NOT_READY"]

    now = date.today().isoformat()

    lines = []
    lines.append(f"# 小样本真实数据覆盖审计报告")
    lines.append(f"")
    lines.append(f"> 审计日期: {now} | 股票池: {len(results)} 只 A 股核心标的 | 审计模式: 只读")
    lines.append(f"")
    lines.append(f"## 0. 摘要")
    lines.append(f"")
    lines.append(f"- **READY（完整真实闭环）**: {len(ready)} 只")
    lines.append(f"- **PARTIAL（部分可用）**: {len(partial)} 只")
    lines.append(f"- **NOT_READY（数据不足）**: {len(not_ready)} 只")
    lines.append(f"")
    if ready:
        lines.append(f"✅ 真实闭环通过: {', '.join(r['symbol'] + ' ' + r['actual_name'] for r in ready)}")
    if partial:
        lines.append(f"⚠️ 部分可用: {', '.join(r['symbol'] + ' ' + r['actual_name'] for r in partial)}")
    if not_ready:
        lines.append(f"❌ 数据不足: {', '.join(r['symbol'] + ' ' + r['actual_name'] for r in not_ready)}")
    lines.append(f"")

    # ── 主数据表 ──
    lines.append(f"## 1. 数据覆盖明细表")
    lines.append(f"")
    lines.append(f"| Symbol | Name | K线 | K线条数 | 最新行情日 | 估值 | 估值缺失 | 财务 | 财务缺失 | 真实评分 | 真实信号 | 数据源 | 演示污染 | 结论 |")
    lines.append(f"|--------|------|:---:|--------|-----------|:---:|----------|:---:|----------|:-------:|:-------:|--------|:-------:|:-----:|")

    for r in results:
        kline_icon = "✅" if r["has_kline"] else "❌"
        val_icon = "✅" if r["has_valuation"] else "❌"
        fin_icon = "✅" if r["has_financials"] else "❌"
        score_icon = "✅" if r["has_real_score"] else ("⚠️" if r["score_total"] is not None else "❌")
        sig_icon = "✅" if r["has_real_signal"] else "❌"
        demo_flag = "⚠️ 是" if r["is_demo_contaminated"] else "否"
        conc = {"READY": "✅ READY", "PARTIAL": "⚠️ PARTIAL", "NOT_READY": "❌ NOT_READY"}[r["conclusion"]]

        val_missing = ", ".join(r["valuation_missing_fields"]) if r["valuation_missing_fields"] else "-"
        fin_missing = ", ".join(r["financial_missing_fields"]) if r["financial_missing_fields"] else "-"

        lines.append(
            f"| {r['symbol']} | {r['actual_name']} | {kline_icon} | {r['kline_rows']} | {r['latest_price_date']} | {val_icon} | {val_missing} | {fin_icon} | {fin_missing} | {score_icon} | {sig_icon} | {r['source_status']} | {demo_flag} | {conc} |"
        )

    lines.append(f"")

    # ── 详细分析 ──
    lines.append(f"## 2. 逐只详细分析")
    lines.append(f"")

    for r in results:
        lines.append(f"### {r['symbol']} {r['actual_name']}")
        lines.append(f"")
        lines.append(f"- **结论**: {r['conclusion']}")
        lines.append(f"- **K线**: {r['kline_rows']} 条, 最新 {r['latest_price_date']}")
        lines.append(f"- **估值**: PE={r['pe']}, PB={r['pb']}, 市值={r['market_cap']}, 股息率={r['dividend_yield']}")
        lines.append(f"- **财务**: {r['financial_rows']} 期, 最新 {r['latest_report_period']}, ROE={r['roe']}%, EPS={r['eps']}")
        lines.append(f"- **评分**: {r['score_total']} 分 ({r['score_rating']}), 来源={r['score_source']}")
        lines.append(f"- **信号**: {r['signal_type']}")
        if r["notes"]:
            lines.append(f"- **备注**: {'; '.join(r['notes'])}")
        lines.append(f"")

    # ── 字段单位核查 ──
    lines.append(f"## 3. 字段单位核查")
    lines.append(f"")
    lines.append(f"| 字段 | 当前值示例 | 可疑单位 | 判断 |")
    lines.append(f"|------|-----------|---------|------|")

    # 从数据库中采样检查
    pe_samples = [r["pe"] for r in results if r["pe"] is not None]
    pb_samples = [r["pb"] for r in results if r["pb"] is not None]
    roe_samples = [r["roe"] for r in results if r["roe"] is not None]

    if pe_samples:
        avg_pe = sum(pe_samples) / len(pe_samples)
        pe_unit = "倍数（正常）" if 1 < avg_pe < 500 else "⚠️ 单位可疑"
        lines.append(f"| PE | 均值 {avg_pe:.1f} | 应为倍数 | {pe_unit} |")

    if pb_samples:
        avg_pb = sum(pb_samples) / len(pb_samples)
        pb_unit = "倍数（正常）" if 0.1 < avg_pb < 50 else "⚠️ 单位可疑"
        lines.append(f"| PB | 均值 {avg_pb:.2f} | 应为倍数 | {pb_unit} |")

    if roe_samples:
        avg_roe = sum(roe_samples) / len(roe_samples)
        roe_unit = "百分比（正常）" if -50 < avg_roe < 100 else "⚠️ 单位可疑"
        lines.append(f"| ROE | 均值 {avg_roe:.1f} | 应为 % | {roe_unit} |")

    # 市值检查
    mc_samples = [r["market_cap"] for r in results if r["market_cap"] is not None]
    if mc_samples:
        avg_mc = sum(mc_samples) / len(mc_samples)
        # 市值应该以亿或万元为单位。如果是 > 10^10 则可能是元
        mc_unit = "亿（正常）" if 10 < avg_mc < 100000 else ("万元" if 10000 < avg_mc < 500000 else "⚠️ 可能为元")
        lines.append(f"| 总市值 | 均值 {avg_mc:.0f} | 应为亿 | {mc_unit} |")

    dy_samples = [r["dividend_yield"] for r in results if r["dividend_yield"] is not None]
    if dy_samples:
        avg_dy = sum(dy_samples) / len(dy_samples)
        dy_unit = "百分比（正常）" if 0 < avg_dy < 20 else ("小数（需 ×100）" if 0 < avg_dy < 1 else "⚠️ 单位可疑")
        lines.append(f"| 股息率 | 均值 {avg_dy:.2f} | 应为 % | {dy_unit} |")

    lines.append(f"")

    # ── 演示污染检查 ──
    lines.append(f"## 4. 演示污染检查")
    lines.append(f"")
    contaminated = [r for r in results if r["is_demo_contaminated"]]
    if contaminated:
        lines.append(f"⚠️ 以下股票存在演示数据污染：")
        for r in contaminated:
            lines.append(f"- {r['symbol']} {r['actual_name']}: {r['score_source']}")
    else:
        lines.append(f"✅ 所有股票均无演示数据污染。")
    lines.append(f"")

    # ── 数据源分布 ──
    lines.append(f"## 5. 数据源分布")
    lines.append(f"")
    sources = {}
    for r in results:
        src = r["source_status"] or "unknown"
        sources[src] = sources.get(src, 0) + 1
    for src, cnt in sorted(sources.items()):
        lines.append(f"- {src}: {cnt} 只")
    lines.append(f"")

    # ── 建议 ──
    lines.append(f"## 6. 修正建议")
    lines.append(f"")
    if not_ready:
        lines.append(f"### 需要补数据")
        for r in not_ready:
            missing = []
            if not r["has_kline"]:
                missing.append("K线")
            if not r["has_valuation"]:
                missing.append(f"估值({', '.join(r['valuation_missing_fields'])})")
            if not r["has_financials"]:
                missing.append("财务数据")
            lines.append(f"- {r['symbol']} {r['actual_name']}: 缺失 {', '.join(missing)}")
        lines.append(f"")
    lines.append(f"### 建议操作")
    lines.append(f"1. 对 NOT_READY 股票，检查 Tushare 代理是否支持这些代码")
    lines.append(f"2. 检查 601138（工业富联）是否以其他代码入库")
    lines.append(f"3. 对于演示评分的股票（如 300059 东方财富），重新运行 real_pipeline 生成真实评分")
    lines.append(f"4. 对 600900 长江电力，确认估值字段为何缺失（可能是 Tushare daily_basic 接口未覆盖）")
    lines.append(f"")

    return "\n".join(lines)


def main():
    db = SessionLocal()
    try:
        results = []
        for info in SMALL_REAL_UNIVERSE:
            r = audit_stock(db, info)
            results.append(r)
            status = {"READY": "[OK]", "PARTIAL": "[PARTIAL]", "NOT_READY": "[FAIL]"}[r["conclusion"]]
            print(f"{status} {r['symbol']} {r['actual_name']:<10} {r['conclusion']:<12} K-lines:{r['kline_rows']:<5} val:{str(r['has_valuation']):<6} fin:{str(r['has_financials']):<6} score_src:{r['score_source']:<20}")

        report = generate_report(results)
        with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
            f.write(report)
        print(f"\n报告已写入: {OUTPUT_PATH}")

        # 摘要
        ready = [r for r in results if r["conclusion"] == "READY"]
        partial = [r for r in results if r["conclusion"] == "PARTIAL"]
        not_ready = [r for r in results if r["conclusion"] == "NOT_READY"]
        print(f"\n摘要: READY={len(ready)} PARTIAL={len(partial)} NOT_READY={len(not_ready)}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
