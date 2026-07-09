/**
 * 研究信号与评分库的纯函数：排序、筛选态合成、URL query 同步、原因映射。
 * 不依赖 React，可在 node 环境直接测试。
 * 仅本轮收口逻辑抽离，不改评分算法权重与生成阈值。
 */

// ──────────────────────────────────────────────────────────────────
// signals 排序：formal=BUY→ADD→WATCH，risk=SELL→REDUCE→DATA_INSUFFICIENT
// 同类按 signal_strength DESC，再按 total_score DESC，再按 symbol ASC（稳定）
// ──────────────────────────────────────────────────────────────────

export const FORMAL_TYPE_RANK: Record<string, number> = { BUY: 0, ADD: 1, WATCH: 2 };
export const RISK_TYPE_RANK: Record<string, number> = {
  SELL: 0,
  REDUCE: 1,
  DATA_INSUFFICIENT: 2,
};

export const FORMAL_TYPES = ["BUY", "ADD", "WATCH"] as const;
export const RISK_TYPES = ["SELL", "REDUCE", "DATA_INSUFFICIENT"] as const;

/** 正式研究信号分区判定（契约：source=real 且 type ∈ {BUY,ADD,WATCH}） */
export function isFormalSignal(signalType: string, signalSource: string): boolean {
  if (signalSource !== "real_calculated") return false;
  return (FORMAL_TYPES as readonly string[]).includes(signalType);
}

/** 风险观察样本分区判定（契约：type ∈ {SELL,REDUCE,DATA_INSUFFICIENT}） */
export function isRiskSignal(signalType: string): boolean {
  return (RISK_TYPES as readonly string[]).includes(signalType);
}

/** signals 优先级排序键：返回负数表示 a 应排在 b 前 */
export function signalPriorityCompare(
  a: { signal_type: string; signal_strength?: number | null; total_score?: number | null; symbol: string },
  b: { signal_type: string; signal_strength?: number | null; total_score?: number | null; symbol: string },
  section: "formal" | "risk",
): number {
  const rankMap = section === "risk" ? RISK_TYPE_RANK : FORMAL_TYPE_RANK;
  const ar = rankMap[a.signal_type] ?? 99;
  const br = rankMap[b.signal_type] ?? 99;
  if (ar !== br) return ar - br;
  // 同类按 signal_strength DESC
  const as = a.signal_strength ?? 0;
  const bs = b.signal_strength ?? 0;
  if (as !== bs) return bs - as;
  // 再按 total_score DESC
  const at = a.total_score ?? 0;
  const bt = b.total_score ?? 0;
  if (at !== bt) return bt - at;
  // 最后按 symbol ASC，保证稳定排序
  return a.symbol < b.symbol ? -1 : a.symbol > b.symbol ? 1 : 0;
}

/** 对 signals 数组做全局优先级排序（不改原数组，返回新数组） */
export function sortSignalsByPriority(
  items: Array<{ signal_type: string; signal_strength?: number | null; total_score?: number | null; symbol: string }>,
  section: "formal" | "risk",
): typeof items {
  return [...items].sort((a, b) => signalPriorityCompare(a, b, section));
}

// ──────────────────────────────────────────────────────────────────
// stocks URL query 同步：筛选态 ↔ URLSearchParams 双向转换
// ──────────────────────────────────────────────────────────────────

export interface StocksFilterState {
  keyword: string;
  market: string;
  rating: string;
  page: number;
}

/** 把筛选态合成 URL query string（无值则省略，page=1 省略） */
export function stocksFilterToQueryString(state: StocksFilterState): string {
  const params = new URLSearchParams();
  if (state.keyword) params.set("keyword", state.keyword);
  if (state.market) params.set("market", state.market);
  if (state.rating) params.set("rating", state.rating);
  if (state.page > 1) params.set("page", String(state.page));
  const qs = params.toString();
  return qs ? `/stocks?${qs}` : "/stocks";
}

/** 从 URLSearchParams 解析筛选态（缺省回默认值） */
export function parseStocksFilterFromParams(
  searchParams: URLSearchParams,
  defaults: StocksFilterState = { keyword: "", market: "", rating: "", page: 1 },
): StocksFilterState {
  const q = searchParams.get("keyword") || "";
  const m = searchParams.get("market") || "";
  const r = searchParams.get("rating") || "";
  const pRaw = searchParams.get("page");
  const p = pRaw != null && Number.isFinite(Number(pRaw)) && Number(pRaw) >= 1 ? Number(pRaw) : defaults.page;
  return { keyword: q, market: m, rating: r, page: p };
}

// ──────────────────────────────────────────────────────────────────
// readiness 原因码与缺失字段的可读映射（避免把技术码直接抛给用户）
// ──────────────────────────────────────────────────────────────────

export const REASON_TEXT: Record<string, string> = {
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

export const MISSING_TEXT: Record<string, string> = {
  stock: "股票样本",
  date_range: "日期范围",
  price_history: "价格行情",
  financial_snapshot: "财务快照",
  technical_indicator: "技术指标",
};

/** 把 reasonCodes 数组转为可读文案（去重，保持顺序） */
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

/** 基础行情是否可运行：READY 或 PARTIAL，或（priceBars 且交易日达标） */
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
export function backtestRunButtonLabel(r: BacktestReadinessInput | null, running = false): string {
  if (running) return "正在执行回测…";
  if (r?.status === "READY") return "运行回测";
  if (r?.status === "PARTIAL") return "运行基础行情回测";
  return "暂不满足回测条件";
}

/** 状态可读文案：READY=数据准备完成，PARTIAL=基础行情可用，NOT_READY=暂不满足回测条件 */
export function readinessStatusLabel(r: BacktestReadinessInput | null): string {
  if (r?.status === "READY") return "数据准备完成";
  if (r?.status === "PARTIAL") return "基础行情可用";
  if (r?.status === "NOT_READY") return "暂不满足回测条件";
  return "正在检查";
}

/** 请求与可用区间是否一致（用于校验返回 symbol 是否匹配当前选中，防竞态覆盖） */
export function isReadinessForSymbol(
  r: { symbol: string } | null,
  currentSymbol: string,
): boolean {
  if (!r || !currentSymbol) return false;
  return r.symbol === currentSymbol;
}
