import type { ResearchItem, ResearchListResponse } from "@/lib/api";

/**
 * PAGE-02D UI acceptance fixtures.
 *
 * These records exist only in the browser session. They are deliberately kept
 * out of the API client and database so they can never affect strategy
 * validation, user totals, reports, or tracking performance.
 */
export const RESEARCH_LIST_PREVIEW_NOTICE = "预览模式｜当前数据仅用于页面结构验收，不写入正式数据。";

export type PreviewResearchItem = ResearchItem & {
  sector: string;
  data_as_of: string;
};

const readyScenario = (p50: number, p20: number, p80: number, positiveRatio: number, sampleSize: number) => ({
  sample_size: sampleSize,
  p20,
  p50,
  p80,
  positive_ratio: positiveRatio,
});

export const RESEARCH_LIST_PREVIEW_ITEMS: PreviewResearchItem[] = [
  {
    id: -1, user_id: -1, symbol: "300308", stock_name: "中际旭创", sector: "通信设备",
    source_type: "system_candidate", source_history: ["system_candidate"],
    candidate_batch_id: null, candidate_item_id: null,
    added_reason: "最近三个交易日收盘重心上移，流动性满足研究门槛。",
    research_status: "priority_research", planned_horizon: "10", user_note: null,
    strategy_version: "preview_only", signal_date: "2026-07-14", data_as_of: "2026-07-14",
    scenario_snapshot: readyScenario(0.0038, -0.0022, 0.0091, 0.58, 84),
    outcome_progress: [
      { horizon: "next_open", status: "available", actual_return: 0.0041 },
      { horizon: "t3", status: "waiting", actual_return: null },
      { horizon: "t5", status: "waiting", actual_return: null },
      { horizon: "t10", status: "waiting", actual_return: null },
    ], tracking_status: "not_tracking", tracking_record_id: null,
    added_at: "2026-07-14T15:00:00", updated_at: "2026-07-15T10:32:00",
  },
  {
    id: -2, user_id: -1, symbol: "300059", stock_name: "东方财富", sector: "证券",
    source_type: "system_candidate", source_history: ["system_candidate"],
    candidate_batch_id: null, candidate_item_id: null,
    added_reason: "成交活跃度提升，历史次日开盘情景满足门槛。",
    research_status: "priority_research", planned_horizon: "10", user_note: null,
    strategy_version: "preview_only", signal_date: "2026-07-14", data_as_of: "2026-07-14",
    scenario_snapshot: readyScenario(0.0042, -0.0018, 0.0112, 0.61, 78),
    outcome_progress: [
      { horizon: "next_open", status: "available", actual_return: 0.0036 },
      { horizon: "t3", status: "available", actual_return: 0.0121 },
      { horizon: "t5", status: "waiting", actual_return: null },
      { horizon: "t10", status: "waiting", actual_return: null },
    ], tracking_status: "watching", tracking_record_id: null,
    added_at: "2026-07-14T15:00:00", updated_at: "2026-07-15T09:45:00",
  },
  {
    id: -3, user_id: -1, symbol: "601138", stock_name: "工业富联", sector: "消费电子",
    source_type: "system_candidate", source_history: ["system_candidate"],
    candidate_batch_id: null, candidate_item_id: null,
    added_reason: "价格结构改善，等待后续结果验证。",
    research_status: "pending_review", planned_horizon: "10", user_note: null,
    strategy_version: "preview_only", signal_date: "2026-07-14", data_as_of: "2026-07-14",
    scenario_snapshot: readyScenario(0.0031, -0.0025, 0.0084, 0.56, 90),
    outcome_progress: [
      { horizon: "next_open", status: "available", actual_return: -0.0011 },
      { horizon: "t3", status: "available", actual_return: 0.0062 },
      { horizon: "t5", status: "available", actual_return: 0.0048 },
      { horizon: "t10", status: "waiting", actual_return: null },
    ], tracking_status: "not_tracking", tracking_record_id: null,
    added_at: "2026-07-14T15:00:00", updated_at: "2026-07-15T09:45:00",
  },
  {
    id: -4, user_id: -1, symbol: "002142", stock_name: "宁波银行", sector: "银行",
    source_type: "user_added", source_history: ["user_added"],
    candidate_batch_id: null, candidate_item_id: null,
    added_reason: "用于观察金融板块的分散效果。",
    research_status: "observe", planned_horizon: "5", user_note: "非系统候选",
    strategy_version: null, signal_date: null, data_as_of: "2026-07-14",
    scenario_snapshot: null, outcome_progress: [
      { horizon: "next_open", status: "not_applicable", actual_return: null },
      { horizon: "t3", status: "not_applicable", actual_return: null },
      { horizon: "t5", status: "not_applicable", actual_return: null },
      { horizon: "t10", status: "not_applicable", actual_return: null },
    ], tracking_status: "not_tracking", tracking_record_id: null,
    added_at: "2026-07-14T14:50:00", updated_at: "2026-07-14T14:50:00",
  },
  {
    id: -5, user_id: -1, symbol: "601881", stock_name: "中国银河", sector: "证券",
    source_type: "system_candidate", source_history: ["system_candidate", "user_added"],
    candidate_batch_id: null, candidate_item_id: null,
    added_reason: "系统候选后补充个人研究理由，观察证券主线扩散。",
    research_status: "priority_research", planned_horizon: "5", user_note: "补充研究",
    strategy_version: "preview_only", signal_date: "2026-07-13", data_as_of: "2026-07-13",
    scenario_snapshot: readyScenario(0.0029, -0.0031, 0.0086, 0.55, 76),
    outcome_progress: [
      { horizon: "next_open", status: "available", actual_return: 0.0024 },
      { horizon: "t3", status: "waiting", actual_return: null },
      { horizon: "t5", status: "waiting", actual_return: null },
      { horizon: "t10", status: "waiting", actual_return: null },
    ], tracking_status: "not_tracking", tracking_record_id: null,
    added_at: "2026-07-13T15:00:00", updated_at: "2026-07-15T10:32:00",
  },
  {
    id: -6, user_id: -1, symbol: "000333", stock_name: "美的集团", sector: "白色家电",
    source_type: "risk_change", source_history: ["risk_change"],
    candidate_batch_id: null, candidate_item_id: null,
    added_reason: "实际结果偏离历史情景，进入风险复核。",
    research_status: "risk_review", planned_horizon: "5", user_note: "需要复盘",
    strategy_version: "preview_only", signal_date: "2026-07-12", data_as_of: "2026-07-12",
    scenario_snapshot: readyScenario(0.0016, -0.0042, 0.0061, 0.51, 68),
    outcome_progress: [
      { horizon: "next_open", status: "available", actual_return: -0.0023 },
      { horizon: "t3", status: "available", actual_return: -0.0054 },
      { horizon: "t5", status: "available", actual_return: -0.0080 },
      { horizon: "t10", status: "waiting", actual_return: null },
    ], tracking_status: "watching", tracking_record_id: null,
    added_at: "2026-07-12T15:00:00", updated_at: "2026-07-15T09:12:00",
  },
];

export const PREVIEW_RECENT_EVENTS = [
  { time: "10:32", type: "手工添加", stock: "中国银河（601881）", description: "加入原因：观察证券主线扩散机会", actor: "小羽毛" },
  { time: "09:45", type: "状态变更", stock: "工业富联（601138）", description: "研究状态更新为“待复盘”", actor: "系统" },
  { time: "09:12", type: "结果回填", stock: "中际旭创（300308）", description: "次日开盘结果已回填", actor: "系统" },
];

export function buildPreviewResponse(items: ResearchItem[] = RESEARCH_LIST_PREVIEW_ITEMS): ResearchListResponse {
  const hasSource = (item: ResearchItem, source: string) => (item.source_history || [item.source_type]).includes(source);
  return {
    total: items.length,
    page: 1,
    page_size: 20,
    total_pages: 1,
    research_date: "2026-07-15",
    data_as_of: "2026-07-15",
    stats: {
      total: items.length,
      system_candidate: items.filter((item) => hasSource(item, "system_candidate")).length,
      user_added: items.filter((item) => hasSource(item, "user_added") && !hasSource(item, "system_candidate")).length,
      risk_change: items.filter((item) => hasSource(item, "risk_change")).length,
      pending_review: items.filter((item) => item.research_status === "pending_review").length,
      completed: items.filter((item) => item.research_status === "completed").length,
    },
    items,
  };
}
