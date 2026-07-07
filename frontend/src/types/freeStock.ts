/** 清数智算数据中心 — 前端类型定义 */

/** 数据源状态（provider_router 返回的 SourceStatus）
 *  也用于 dashboard 重点信号 / 策略观察池 item 级 sourceStatus 契约。 */
export interface SourceStatus {
  source: string;
  provider: string;
  isRealtime?: boolean;
  isCached?: boolean;
  isStale?: boolean;
  scope?: string;
  message?: string;
  missingFields?: string[];
  updatedAt?: string | null;
}

/** /stock/{code}/explain 响应 */
export interface ExplainResponse {
  code: string;
  status: "ifind_generated" | "local_template" | "ifind_unavailable" | string;
  errorType?: string;
  source?: string;
  explanation: SkillExplanation | null;
  explanationText?: string;
  message?: string;
}

/** /dashboard/market-brief 响应（与新后端结构对齐） */
export interface MarketBriefResponse {
  source: string;
  market: string;
  universeType: string;
  candidateCount: number;
  updatedAt: string;
  summary: {
    watchlistCount: number;
    libraryCount: number;
    tushareAvailable: boolean;
    ifindGenerationAvailable: boolean;
    cacheEnabled: boolean;
  };
  topGainers: WeeklyTopGainerItem[];
  status: {
    tushare: string;
    ifind: string;
    concepts: string;
  };
}

export interface StockProfile {
  code: string;
  name: string;
  market: string;
  exchange: string;
  industry: string;
  area: string;
  list_date: string;
  source: string;
  sourceStatus: string;
}

export interface FreeStockQuote {
  code: string;
  name: string;
  latestPrice: number;
  change?: number | null;
  changePct: number;
  open: number;
  high: number;
  low: number;
  close: number;
  preClose: number;
  volume: number;
  amount: number;
  pe?: number | null;
  pb?: number | null;
  marketCap?: number | null;
  sector: string;
  concepts: string[];
  source: string;
  updatedAt: string;
  sourceStatus: string;
}

export interface ValuationData {
  code: string;
  pe?: number | null;
  pe_ttm?: number | null;
  pb?: number | null;
  ps?: number | null;
  ps_ttm?: number | null;
  total_mv?: number | null;
  circ_mv?: number | null;
  turnover_rate?: number | null;
  turnover_rate_f?: number | null;
  volume_ratio?: number | null;
  source: string;
  sourceStatus: string;
}

export interface FinancialIndicator {
  code: string;
  report_period: string;
  roe?: number | null;
  roe_yoy?: number | null;
  grossprofit_margin?: number | null;
  netprofit_margin?: number | null;
  debt_to_assets?: number | null;
  netprofit_yoy?: number | null;
  or_yoy?: number | null;
  eps?: number | null;
  bps?: number | null;
  source: string;
  sourceStatus: string;
}

export interface WatchStockItem {
  code: string;
  name: string;
  latestPrice: number;
  changePct: number;
  sector: string;
  concepts: string[];
  source: string;
  updatedAt: string;
  sourceStatus: string;
}

export interface WeeklyTopGainerItem {
  rank: number;
  code: string;
  name: string;
  changePct: number;
  sector: string;
  concepts: string[];
  source: string;
}

export interface SectorRankItem {
  rank: number;
  sectorName: string;
  changePct: number;
  leadingStock: string;
  source: string;
  sourceStatus: string;
}

export interface DataLineage {
  provider: string;
  sourceMode: string;
  sourceStatus: string;
  usedCache: boolean;
  usedFallback: boolean;
  liveFetchOk: boolean;
  fallbackProvider: string | null;
  updatedAt: string;
  dataQuality: { complete: boolean; missingFields: string[] };
  error: string | null;
}

export interface AggregateLineage {
  sourceIntegrity: string;
  usable: boolean;
  reasons: string[];
  componentStatuses: Record<string, string>;
}

export interface DataSourceStatus {
  // 新字段
  tushareConfigured: boolean;
  tushareAvailable: boolean;
  tushareMode: string;
  proxyHost: string;
  proxyHealth: {
    status: string;
    lastCheckAt: string;
    successCount: number;
    failureCount: number;
    failureRate: number;
    maxDurationMs: number;
    emptyRowsCount: number;
    timeoutRisk: boolean;
  };
  dataMode: string;
  recommendedDisplayStatus: string;
  publicFallbackEnabled: boolean;
  freshCacheCount?: number;
  staleCacheCount?: number;
  legacyCacheCount?: number;
  // 兼容旧字段
  tushare_configured: boolean;
  tushare_available: boolean;
  tushare_proxy_configured: boolean;
  tushare_last_error: string;
  ifind_configured: boolean;
  ifind_available: boolean;
  ifind_tools_list_available: boolean;
  ifind_tools_call_available: boolean;
  ifind_generation_available: boolean;
  ifind_mode: string;
  ifind_last_error: string;
  baostock_available: boolean;
  akshare_available: boolean;
  cache_enabled: boolean;
  cache_item_count: number;
  mode: string;
  disclaimer: string;
}

export interface SkillExplanation {
  type: string;
  content: string;
  source: string;
  generatedAt: string;
  cached?: boolean;
}

export interface KlineBar {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  amount?: number | null;
  turnover?: number | null;
  changePct: number;
  source: string;
}

/** 本地历史行情 fallback 条目（与 KlineBar 同构，但字段都可选） */
export interface PriceHistoryBar {
  date: string;
  open?: number | null;
  high?: number | null;
  low?: number | null;
  close?: number | null;
  volume?: number | null;
  amount?: number | null;
  turnover?: number | null;
}

export interface StockDetailResponse {
  code: string;
  displayName: string;
  quote: FreeStockQuote | null;
  quoteLineage: DataLineage;
  profile: StockProfile | null;
  profileLineage: DataLineage;
  klines: KlineBar[];
  klineCount: number;
  klineLineage: DataLineage;
  /** 本地历史行情 fallback（与 quote 行情缓存同构，前端在 klines 为空时使用） */
  price_history?: PriceHistoryBar[];
  /** 近一周涨幅（近 5 个交易日 close 涨跌幅，%） */
  weekChangePct?: number | null;
  valuation: ValuationData | null;
  valuationLineage: DataLineage;
  financial: FinancialIndicator | null;
  financialLineage: DataLineage;
  concepts: string[];
  conceptLineage: DataLineage;
  score: number | null;
  rating: string;
  scoreSource: string;
  scoreStatus: string;
  scoreConfidence?: string;
  scoreWarnings: string[];
  scoreLineage: DataLineage;
  /** 评分口径：formal=正式观察分 / snapshot=快照观察分 / data_insufficient=待生成 */
  scoreKind?: "formal" | "snapshot" | "demo" | "data_insufficient";
  /** 评分口径文案（前端展示用，由后端 score_facade 提供） */
  scoreLabel?: string;
  /** 评分版本标识 */
  scoreVersion?: string;
  entryLogic: string;
  riskTags: string[];
  source: string;
  updatedAt: string;
  aiExplanation: SkillExplanation | null;
  aiExplanationStatus: string;
  aiExplanationSource: string;
  aiExplanationLabel: string;
  aggregateLineage: AggregateLineage;
}

export interface LibraryItem {
  code: string;
  displayName: string;
  market: string;
  sector: string;
  concepts: string[];
  conceptSource: string;
  latestPrice: number;
  changePct: number;
  pe: number | null;
  pb: number | null;
  roe: number | null;
  eps: number | null;
  score: number | null;
  rating: string;
  scoreSource: string;
  scoreStatus: string;
  scoreConfidence?: string;
  scoreWarnings: string[];
  entryLogic: string;
  riskTags: string[];
  sourceStatus: string;
  updatedAt: string;
  aggregateLineage: AggregateLineage;
}
