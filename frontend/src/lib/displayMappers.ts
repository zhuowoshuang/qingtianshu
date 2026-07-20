export const SIGNAL_LABEL_MAP: Record<string, string> = {
  BUY: "高关注观察",
  ADD: "增强观察",
  WATCH: "观察",
  REDUCE: "风险升高",
  SELL: "风险回避观察",
  DATA_INSUFFICIENT: "数据质量受限",
  推荐: "重点观察",
  买入: "高关注观察",
  增持: "增强观察",
  减持: "风险升高",
  卖出: "风险回避观察",
  "高关注": "高关注观察",
  "增强关注": "增强观察",
  "回避观察": "风险回避观察",
};

export function mapSignalLabel(value: string | null | undefined): string {
  if (!value) return "观察";
  return SIGNAL_LABEL_MAP[value] || value;
}

export function mapScoreSource(value: string | null | undefined): string {
  const map: Record<string, string> = {
    real_calculated: "真实数据计算",
    quick_seed_demo: "演示样本",
    database: "数据库样本",
    local_database: "本地A股日线",
    cache: "缓存样本",
    stale_cache: "历史缓存",
  };
  return map[value || ""] || "待确认";
}

export function mapSourceScope(value: string | null | undefined): string {
  const map: Record<string, string> = {
    candidate_pool: "候选样本池",
    strategy_pool: "策略观察池",
    risk_observation: "风险观察样本",
    single_stock: "单股观察",
    watchlist: "关注列表",
  };
  return map[value || ""] || "待确认";
}

export function mapReadinessLabel(value: string | null | undefined): string {
  const map: Record<string, string> = {
    READY: "数据可用",
    NOT_READY: "数据不足",
    PARTIAL: "部分可用",
    DATA_INSUFFICIENT: "数据质量受限",
    ready_full: "数据可用",
    no_data: "数据不足",
    data_quality_limited: "数据质量受限",
    risk_observation: "风险观察样本",
    formal_real: "正式研究样本",
  };
  return map[value || ""] || "待确认";
}

export function mapMissingField(value: string | null | undefined): string {
  const map: Record<string, string> = {
    dividendYield: "股息率",
    dividend_yield: "股息率",
    valuation: "估值字段",
    assetQuality: "资产质量字段",
    marketCap: "市值字段",
    market_cap: "市值字段",
    turnoverRate: "换手率",
    turnover_rate: "换手率",
    roe: "ROE",
    pe: "市盈率",
    pb: "市净率",
    concepts: "概念标签",
    poolLogic: "入池逻辑",
    riskReminder: "风险提示",
    score: "观察分",
    updatedAt: "更新时间",
    reason_summary: "研究摘要",
    reasonSummary: "研究摘要",
  };
  return map[value || ""] || (value || "待确认字段");
}

export function mapMissingFields(values: string[] | null | undefined): string[] {
  return (values || []).map((value) => mapMissingField(value));
}

export function mapDataStatus(value: string | null | undefined): string {
  const map: Record<string, string> = {
    OK: "数据可用",
    PARTIAL: "部分可用",
    EMPTY: "数据待更新",
    ERROR: "数据异常",
    DATA_INSUFFICIENT: "数据质量受限",
    stale_cache: "历史缓存",
    cache: "缓存数据",
    public_live: "公开数据",
    real_calculated: "真实数据计算",
    database: "数据库样本",
    local_database: "本地A股日线",
    unavailable: "数据待更新",
  };
  return map[value || ""] || "待确认";
}

export function mapSourceLabel(value: string | null | undefined): string {
  const map: Record<string, string> = {
    real_calculated: "真实数据计算",
    database: "数据库样本",
    local_database: "本地A股日线",
    cache: "缓存数据",
    stale_cache: "历史缓存",
    public_live: "公开数据",
    unavailable: "数据待更新",
    tushare_live: "Tushare 实时",
    tushare_cache: "Tushare 缓存",
  };
  return map[value || ""] || "待确认";
}
