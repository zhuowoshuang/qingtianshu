import type { StrategyValidationReplay, StrategyValidationReplayOption, StrategyValidationSummary } from "@/types";

/** UI-only fixtures for isolated acceptance. Never sent to the API or database. */
export const STRATEGY_VALIDATION_PREVIEW_NOTICE = "当前内容仅用于页面结构和交互验收";
export const STRATEGY_VALIDATION_PREVIEW_NATURE = "preview";

const periods = {
  next_open: { status: "available", sample_size: 1230, return_p20: -0.0082, return_p50: 0.0018, return_p80: 0.0128, positive_ratio: 0.5126 },
  holding_3d: { status: "available", sample_size: 1219, return_p20: -0.0135, return_p50: 0.0063, return_p80: 0.0236, positive_ratio: 0.5601 },
  holding_5d: { status: "available", sample_size: 1205, return_p20: -0.0173, return_p50: 0.0102, return_p80: 0.0326, positive_ratio: 0.5883 },
  holding_10d: { status: "available", sample_size: 1168, return_p20: -0.0242, return_p50: 0.0168, return_p80: 0.0512, positive_ratio: 0.6177 },
} as const;

export const STRATEGY_VALIDATION_PREVIEW_SUMMARY: StrategyValidationSummary = {
  status: "ready",
  data_mode: "preview",
  validation_stage: "cross_batch_statistics",
  metadata: { strategy_version: "open_gap_rules_v1", validation_start: "2026-07-10", validation_end: "2026-07-14", portfolio_mode: "concentrated", data_as_of: "2026-07-14", data_nature: STRATEGY_VALIDATION_PREVIEW_NATURE, price_basis: "next_open_from_signal_close", minimum_distribution_sample: 30, formal_data_only: false },
  batch_summary: { batch_count: 18, candidate_count: 75, completed_batch_count: 18, completed_outcome_count: 482, latest_batch_date: "2026-07-14" },
  outcome_completion: { next_open: 1230, holding_3d: 1219, holding_5d: 1205, holding_10d: 1168 },
  statistics_readiness: {
    next_open: { sample_size: 1230, minimum_required: 30, is_ready: true },
    holding_3d: { sample_size: 1219, minimum_required: 30, is_ready: true },
    holding_5d: { sample_size: 1205, minimum_required: 30, is_ready: true },
    holding_10d: { sample_size: 1168, minimum_required: 30, is_ready: true },
  },
  period_statistics: periods,
  maturity: {
    next_open: { available_outcome_count: 1230, remaining_to_distribution: 0, distribution_ready: true },
    holding_3d: { available_outcome_count: 1219, remaining_to_distribution: 0, distribution_ready: true },
    holding_5d: { available_outcome_count: 1205, remaining_to_distribution: 0, distribution_ready: true },
    holding_10d: { available_outcome_count: 1168, remaining_to_distribution: 0, distribution_ready: true },
  },
  unavailable_metrics: ["continuous_portfolio_nav", "cumulative_return", "annualized_return", "benchmark_return", "excess_return", "max_drawdown", "sharpe_ratio", "profit_loss_ratio"],
};

const dates = ["2026-07-10", "2026-07-11", "2026-07-12", "2026-07-13", "2026-07-14"];
export const STRATEGY_VALIDATION_PREVIEW_REPLAYS: StrategyValidationReplayOption[] = Array.from({ length: 18 }, (_, index) => ({
  batch_id: -(index + 1), research_date: dates[index % dates.length], portfolio_mode: index % 3 === 0 ? "diversified" : "concentrated",
  status: "ready", candidate_count: index < 3 ? 5 : 4, completed_outcome_count: 16 + (index % 4), data_as_of: dates[index % dates.length], data_nature: STRATEGY_VALIDATION_PREVIEW_NATURE,
}));

const stocks = [
  ["中际旭创", "300308", "通信设备", [0.0062, 0.0135, 0.0241, 0.0412]],
  ["东方财富", "300059", "证券", [-0.0018, 0.0022, 0.0103, 0.0186]],
  ["工业富联", "601138", "消费电子", [0.0035, -0.0041, 0.0012, 0.0073]],
  ["宁波银行", "002142", "银行", [0.0122, 0.0231, 0.0368, 0.0625]],
  ["美的集团", "000333", "白色家电", [-0.0005, 0.0018, 0.0095, 0.0142]],
] as const;
const position = (value: number, p20: number, p50: number, p80: number) => value > p80 ? "above_p80" : value >= p50 ? "p50_to_p80" : value >= p20 ? "p20_to_p50" : "below_p20";

export function getStrategyValidationPreviewReplay(batchId: number): StrategyValidationReplay {
  const option = STRATEGY_VALIDATION_PREVIEW_REPLAYS.find((entry) => entry.batch_id === batchId) || STRATEGY_VALIDATION_PREVIEW_REPLAYS[0];
  return {
    batch: { batch_id: option.batch_id, research_date: option.research_date, portfolio_mode: option.portfolio_mode, status: option.status, data_as_of: option.data_as_of, data_nature: STRATEGY_VALIDATION_PREVIEW_NATURE, strategy_version: "open_gap_rules_v1" },
    items: stocks.map(([stock_name, symbol, sector, values], index) => {
      const status = index === 4 ? "pending" : "available";
      const makeOutcome = (key: keyof typeof periods, value: number) => ({ status, actual_return: status === "available" ? value : null, result_position: status === "available" ? position(value, periods[key].return_p20, periods[key].return_p50, periods[key].return_p80) : "unavailable" });
      return {
        candidate_item_id: -100 - index, stock_name, symbol, sector, signal_date: option.research_date, target_open_date: "2026-07-15", portfolio_mode: option.portfolio_mode,
        reasons: index % 2 === 0 ? ["近三个交易日收盘结构改善", "流动性满足候选门槛"] : ["板块相对强度提升", "历史同条件样本满足门槛"],
        recent_three_closes: [10.2 + index, 10.35 + index, 10.48 + index], scenarios: { NEXT_OPEN: periods.next_open, "T+3": periods.holding_3d, "T+5": periods.holding_5d, "T+10": periods.holding_10d },
        outcomes: { next_open: makeOutcome("next_open", values[0]), holding_3d: makeOutcome("holding_3d", values[1]), holding_5d: makeOutcome("holding_5d", values[2]), holding_10d: makeOutcome("holding_10d", values[3]) }, data_status: "available", price_basis: "信号日收盘至下一交易日开盘",
      };
    }),
  };
}
