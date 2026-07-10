/**
 * 研究信号与评分库的纯函数：排序、筛选态合成、URL query 同步、原因映射。
 * 不依赖 React，可在 node 环境直接测试。
 * 仅本轮收口逻辑抽离，不改评分算法权重与生成阈值。
 */

// ──────────────────────────────────────────────────────────────────
// signals 排序：formal=BUY→ADD→WATCH，risk=SELL→REDUCE→DATA_INSUFFICIENT
// 同类按 signal_strength DESC，再按 total_score DESC，再按 symbol ASC（稳定）
// ──────────────────────────────────────────────────────────────────

const REASON_TEXT: Record<string, string> = {
  sample_not_selected: "尚未选择回测样本",
  price_history_missing: "选定区间内缺少价格行情",
  insufficient_trading_days: "可用交易日数量不足",
  requested_range_out_of_coverage: "请求区间超出数据覆盖范围",
  factor_data_missing: "扩展因子（财务/技术指标）缺失",
  strategy_fields_missing: "策略必要字段缺失",
  market_not_supported: "该市场暂不支持",
  strategy_not_supported: "该策略暂不支持",
  data_source_unavailable: "数据源暂不可用",
};

const MISSING_TEXT: Record<string, string> = {
  stock: "股票样本",
  date_range: "日期范围",
  price_history: "价格行情",
  financial_snapshot: "财务快照",
  technical_indicator: "技术指标",
};

export function describeReasons(codes: string[]): string {
  if (!codes.length) return "";
  const seen = new Set<string>();
  const out: string[] = [];
  for (const code of codes) {
    if (seen.has(code)) continue;
    seen.add(code);
    out.push(REASON_TEXT[code] || code);
  }
  return out.join("；");
}

/** 把 missingFields 数组转为可读文案（去重） */
export function describeMissing(fields: string[]): string {
  if (!fields.length) return "无";
  const seen = new Set<string>();
  const out: string[] = [];
  for (const field of fields) {
    if (seen.has(field)) continue;
    seen.add(field);
    out.push(MISSING_TEXT[field] || field);
  }
  return out.join("、");
}

// ──────────────────────────────────────────────────────────────────
// backtest readiness 状态聚合纯函数
// 不改评分算法权重与 BUY/ADD/WATCH 阈值，只把页面内联的状态聚合抽离为可测纯函数
// ──────────────────────────────────────────────────────────────────

export type ReadinessStatus = "READY" | "PARTIAL" | "NOT_READY";

export interface BacktestReadinessInput {
  status: ReadinessStatus;
  priceBarsAvailable: boolean;
  factorDataAvailable: boolean;
  availableTradingDays: number;
  requiredTradingDays: number;
}

export function canRunBasicBacktest(r: BacktestReadinessInput | null): boolean {
  if (!r) return false;
  if (r.status === "READY" || r.status === "PARTIAL") return true;
  return r.priceBarsAvailable === true && r.availableTradingDays >= r.requiredTradingDays;
}

/** 完整因子是否可运行：仅 READY */
export function canRunFullBacktest(r: BacktestReadinessInput | null): boolean {
  return r?.status === "READY";
}

/** 运行按钮是否可点：基础回测可用即可（不绕过数据可用性校验） */
export function canRunBacktest(r: BacktestReadinessInput | null): boolean {
  return canRunBasicBacktest(r);
}

/** 运行按钮文案：READY=运行回测，PARTIAL=运行基础行情回测，其他=暂不满足回测条件 */