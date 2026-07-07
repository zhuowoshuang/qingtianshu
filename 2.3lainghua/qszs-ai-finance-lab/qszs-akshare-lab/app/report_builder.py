# -*- coding: utf-8 -*-
"""
qszs-akshare-lab Markdown 报告生成器
====================================
设计原则：
- 不是 AI 报告。仅从 SQLite 已有数据生成数据摘要。
- 数据不足时必须写"当前数据不足以形成完整研究结论"。
- 不允许生成买入/卖出建议。
- 不允许说"实时行情"，只能说"准实时/快照行情"。
- 必须显示数据延迟。
"""

import json
import os
from datetime import datetime, date
from typing import Dict, List, Optional

from app.config import DAILY_REPORT_DIR, AUDIT_REPORT_PATH, PROBE_REPORT_PATH
from app.storage import (
    get_snapshot, get_kline_count, get_recent_klines, get_all_quality,
)


def _fmt(val, decimals: int = 2, suffix: str = "") -> str:
    """安全格式化数值。"""
    if val is None:
        return "—"
    if isinstance(val, float):
        f = f"{val:.{decimals}f}"
        return f"{f}{suffix}"
    return f"{val}{suffix}"


def _fmt_market_cap(val) -> str:
    """市值格式化：自动转换为亿/万亿。"""
    if val is None:
        return "—"
    yi = val / 1e8
    if yi >= 10000:
        return f"{yi/10000:.2f} 万亿"
    return f"{yi:.2f} 亿"


def _status_icon(status: str) -> str:
    icons = {"READY": "✅", "PARTIAL": "⚠️", "NOT_READY": "❌"}
    return icons.get(status, "❓")


def build_single_stock_report(code: str, market: str) -> str:
    """
    生成单只股票 Markdown 数据摘要报告。
    不是 AI 分析，仅数据呈现 + 质量状态。
    """
    today_str = date.today().isoformat()
    snapshot = get_snapshot(code, market)
    kline_count = get_kline_count(code, market)
    recent_klines = get_recent_klines(code, market, limit=5)
    qualities = get_all_quality()
    quality = next((q for q in qualities if q["code"] == code and q["market"] == market), None)

    name = snapshot.get("name", code) if snapshot else code
    market_name = "A股" if market == "A" else "港股"

    lines = []
    lines.append(f"# {name}({code}) 数据摘要")
    lines.append(f"> 市场: {market_name} | 生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M')} | 这不是投资建议")
    lines.append("")

    # ── 数据质量概览 ──
    if quality:
        overall = quality.get("overall_status", "NOT_READY")
        lines.append(f"## 数据质量: {_status_icon(overall)} {overall}")
        lines.append("")
        lines.append(f"- 快照: {_status_icon(quality.get('snapshot_status',''))} {quality.get('snapshot_status','')}")
        lines.append(f"- K线: {_status_icon(quality.get('kline_status',''))} {quality.get('kline_status','')} ({kline_count} 条)")
        if quality.get("delay_minutes"):
            lines.append(f"- 数据延迟: ~{quality['delay_minutes']} 分钟")
        if quality.get("delay_trading_days") is not None:
            lines.append(f"- K线滞后: {quality['delay_trading_days']} 个交易日")
        if quality.get("cache_status"):
            lines.append(f"- 缓存状态: {quality['cache_status']}")
        lines.append("")

        missing = quality.get("missing_fields")
        if missing:
            try:
                mf = json.loads(missing) if isinstance(missing, str) else missing
                if mf:
                    lines.append(f"**缺失字段**: {', '.join(mf)}")
                    lines.append("")
            except (json.JSONDecodeError, TypeError):
                pass

        abnormal = quality.get("abnormal_fields")
        if abnormal:
            try:
                af = json.loads(abnormal) if isinstance(abnormal, str) else abnormal
                if af:
                    lines.append(f"**异常字段**: {', '.join(af)}")
                    lines.append("")
            except (json.JSONDecodeError, TypeError):
                pass

        conclusion = quality.get("conclusion", "")
        if conclusion:
            lines.append(f"> {conclusion}")
            lines.append("")

    # ── 快照行情 ──
    if snapshot:
        lines.append("## 准实时快照行情")
        lines.append("")

        source = snapshot.get("source", "—")
        pts = snapshot.get("provider_timestamp", "—")
        lines.append(f"> 数据源: {source} | 数据时间: {pts}")
        lines.append("")

        lines.append("| 指标 | 数值 | 数据来源 |")
        lines.append("|------|------|----------|")
        lines.append(f"| 最新价 | {_fmt(snapshot.get('price'), 2, ' CNY')} | {source} |")
        lines.append(f"| 涨跌幅 | {_fmt(snapshot.get('change_pct'), 2, '%')} | {source} |")
        lines.append(f"| 成交量 | {_fmt(snapshot.get('volume'), 0, ' 股')} | {source} |")
        lines.append(f"| 成交额 | {_fmt_market_cap(snapshot.get('amount'))} | {source} |")
        lines.append(f"| 市盈率(动态) | {_fmt(snapshot.get('pe_ratio'), 2)} | {source} |")
        lines.append(f"| 市净率 | {_fmt(snapshot.get('pb_ratio'), 2)} | {source} |")
        lines.append(f"| 总市值 | {_fmt_market_cap(snapshot.get('total_market_cap'))} | {source} |")
        lines.append(f"| 流通市值 | {_fmt_market_cap(snapshot.get('float_market_cap'))} | {source} |")
        lines.append(f"| 换手率 | {_fmt(snapshot.get('turnover_rate'), 2, '%')} | {source} |")
        lines.append("")
    else:
        lines.append("## 快照行情: ❌ 无数据")
        lines.append("")
        lines.append("> 快照数据不可用，无法展示行情。")
        lines.append("")

    # ── 最近K线 ──
    lines.append(f"## 最近 {min(5, len(recent_klines))} 根日K线")
    lines.append("")
    if recent_klines:
        lines.append("| 日期 | 开盘 | 最高 | 最低 | 收盘 | 成交量(手) | 涨跌幅 |")
        lines.append("|------|------|------|------|------|-----------|--------|")
        for k in recent_klines:
            vol = k.get("volume", 0) or 0
            vol_wan = vol / 10000 if vol else 0
            lines.append(
                f"| {k.get('trade_date', '—')} "
                f"| {_fmt(k.get('open'), 2)} "
                f"| {_fmt(k.get('high'), 2)} "
                f"| {_fmt(k.get('low'), 2)} "
                f"| {_fmt(k.get('close'), 2)} "
                f"| {_fmt(vol_wan, 0, '万')} "
                f"| {_fmt(k.get('pct_chg'), 2, '%')} |"
            )
        lines.append("")
    else:
        lines.append("> K线数据不可用。")
        lines.append("")

    # ── 数据源与元信息 ──
    lines.append("## 数据来源与字段说明")
    lines.append("")
    lines.append("| 元信息 | 值 |")
    lines.append("|--------|-----|")
    if snapshot:
        lines.append(f"| 数据源 | {snapshot.get('source', '—')} |")
        lines.append(f"| 源函数 | {snapshot.get('source_function', '—')} |")
        lines.append(f"| 单位推断 | 市值/成交额=元, PE/PB=倍数, 涨跌幅=%(基于 daily_stock_analysis 源码交叉验证) |")
    lines.append(f"| 采集时间 | {snapshot.get('fetched_at', '—') if snapshot else '—'} |")
    lines.append("")

    # ── 免责声明 ──
    lines.append("## ⚠️ 使用限制")
    lines.append("")
    if quality and quality.get("overall_status") == "NOT_READY":
        lines.append("**当前数据不足以形成完整研究结论。**")
    else:
        lines.append("- 此报告仅为数据摘要，不是投资建议。")
        lines.append("- 行情为快照数据，非实时数据，存在分钟级延迟。")
        lines.append("- 财务字段尚未入库(第二轮)。")
        lines.append("- 不可据此做出买卖决策。")
    lines.append("")

    return "\n".join(lines)


def build_probe_report(probe_results: Dict[str, Dict], p0_ok: bool) -> str:
    """生成接口探测报告。"""
    lines = []
    lines.append("# AKShare P0 接口探测报告")
    lines.append(f"> 生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    lines.append(f"> P0 整体结果: {'✅ 通过(>=4/5)' if p0_ok else '❌ P0 失败(<4/5)'}")
    lines.append("")

    lines.append("## P0 接口探测结果")
    lines.append("")
    lines.append("| 接口 | 结果 | 耗时(ms) | Shape | 列数 | 失败原因 |")
    lines.append("|------|------|----------|-------|------|----------|")
    for name, result in probe_results.items():
        success = result.get("success", False)
        icon = "✅" if success else "❌"
        elapsed = result.get("elapsed_ms", 0)
        data = result.get("data", {}) or {}
        shape = data.get("shape", (0, 0))
        cols = len(data.get("columns", []))
        error = result.get("error", "")[:80] if not success else ""
        lines.append(f"| {name} | {icon} | {elapsed} | {shape} | {cols} | {error} |")
    lines.append("")

    # 详细字段
    lines.append("## 各接口字段详情")
    lines.append("")
    for name, result in probe_results.items():
        lines.append(f"### {name}")
        lines.append("")
        if result.get("success"):
            data = result.get("data", {}) or {}
            lines.append(f"- **接口**: `{data.get('interface', name)}`")
            lines.append(f"- **数据源**: {data.get('source', '—')}")
            lines.append(f"- **Shape**: {data.get('shape', '—')}")
            lines.append(f"- **Columns**: {data.get('columns', [])}")
            lines.append("")
            head3 = data.get("head_3", [])
            if head3:
                lines.append("**Head(3)**:")
                lines.append("```json")
                lines.append(json.dumps(head3, ensure_ascii=False, indent=2, default=str))
                lines.append("```")
                lines.append("")
        else:
            lines.append(f"- ❌ 失败: {result.get('error', '—')} (type: {result.get('error_type', '—')})")
            lines.append("")

    lines.append("## P0 适合入库判断")
    lines.append("")
    lines.append("| 接口 | 是否适合第一轮入库 | 是否适合未来上线 | 备注 |")
    lines.append("|------|---------------------|-------------------|------|")
    for name, result in probe_results.items():
        if name.startswith("probe_a_spot") or name.startswith("probe_hk_spot"):
            lines.append(f"| {name} | ✅ 适合 | ⚠️ 需监控延迟 | 快照全量拉取，按股票池过滤 |")
        elif name.startswith("probe_a_kline") or name.startswith("probe_hk_kline"):
            lines.append(f"| {name} | ✅ 适合 | ✅ 适合 | 单只请求，延迟可控 |")
        elif name.startswith("probe_trade"):
            lines.append(f"| {name} | ✅ 适合 | ✅ 适合 | 交易日判断 |")
        else:
            lines.append(f"| {name} | ❌ 不适合 | ⚠️ 待评估 | 接口探测失败 |")
    lines.append("")

    return "\n".join(lines)


def build_audit_report(qualities: List[Dict]) -> str:
    """生成全股票池数据质量审计报告。"""
    lines = []
    lines.append("# 全股票池数据质量审计报告")
    lines.append(f"> 生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    lines.append(f"> 审计范围: {len(qualities)} 只股票")
    lines.append("")

    # 统计
    ready = sum(1 for q in qualities if q.get("overall_status") == "READY")
    partial = sum(1 for q in qualities if q.get("overall_status") == "PARTIAL")
    not_ready = sum(1 for q in qualities if q.get("overall_status") == "NOT_READY")
    lines.append(f"## 总览: READY={ready} | PARTIAL={partial} | NOT_READY={not_ready}")
    lines.append("")

    # 明细表
    lines.append("## 逐只股票详情")
    lines.append("")
    lines.append("| 代码 | 市场 | 快照 | K线 | 综合 | K线条数 | 延迟(分) | 滞后(交易日) | 缺失字段 | 异常 |")
    lines.append("|------|------|------|-----|------|---------|----------|-------------|----------|------|")
    for q in qualities:
        code = q["code"]
        market = q["market"]
        ss = q.get("snapshot_status", "—")
        ks = q.get("kline_status", "—")
        overall = q.get("overall_status", "—")
        delay = q.get("delay_minutes", "—")
        lag = q.get("delay_trading_days", "—")
        missing = ""
        try:
            mf = json.loads(q.get("missing_fields", "[]") or "[]")
            missing = ", ".join(mf[:3])
        except (json.JSONDecodeError, TypeError):
            pass
        abnormal = ""
        try:
            af = json.loads(q.get("abnormal_fields", "[]") or "[]")
            abnormal = ", ".join(af[:2])
        except (json.JSONDecodeError, TypeError):
            pass
        # kline count lookup
        kline_cnt = "—"
        lines.append(
            f"| {code} | {market} | {_status_icon(ss)} {ss} | {_status_icon(ks)} {ks} "
            f"| {_status_icon(overall)} {overall} | {kline_cnt} | {delay} | {lag} "
            f"| {missing} | {abnormal} |"
        )
    lines.append("")

    # 上线判断
    lines.append("## 上线候选判断")
    lines.append("")
    ready_stocks = [q for q in qualities if q.get("overall_status") == "READY"]
    partial_stocks = [q for q in qualities if q.get("overall_status") == "PARTIAL"]
    not_ready_stocks = [q for q in qualities if q.get("overall_status") == "NOT_READY"]

    lines.append(f"### ✅ 可用于上线候选 ({len(ready_stocks)} 只)")
    if ready_stocks:
        for q in ready_stocks:
            lines.append(f"- {q['code']} ({q['market']})")
    else:
        lines.append("- 无")
    lines.append("")

    lines.append(f"### ⚠️ 仅作补充参考 ({len(partial_stocks)} 只)")
    if partial_stocks:
        for q in partial_stocks:
            lines.append(f"- {q['code']} ({q['market']})")
    else:
        lines.append("- 无")
    lines.append("")

    lines.append(f"### ❌ 当前不能信 ({len(not_ready_stocks)} 只)")
    if not_ready_stocks:
        for q in not_ready_stocks:
            lines.append(f"- {q['code']} ({q['market']})")
    else:
        lines.append("- 无")
    lines.append("")

    # 风险
    lines.append("## 剩余风险")
    lines.append("")
    lines.append("- 财务指标未入库(第二轮)")
    lines.append("- 港股数据来自东财接口，交易所直连数据待验证")
    lines.append("- 涨跌停/停牌等边界情况未经充分测试")
    lines.append("- 单位推断基于源码交叉验证，未经实际对比确认")
    lines.append("")

    return "\n".join(lines)


def save_report(content: str, path: str) -> str:
    """保存报告到文件。"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(content)
    return path
