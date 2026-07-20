import type {
  ConfirmedPatternItem,
  MemoryEntryItem,
  MemoryReviewOverview,
  ReflectionItem,
  ReviewTaskItem,
  WeeklyReflectionItem,
} from "@/lib/api";

export const MEMORY_REVIEW_PREVIEW_NOTICE = "10日模拟预览数据（2026-07-06 至 2026-07-15），仅用于验收页面与交互，不写入正式数据库、不进入AI长期上下文，也不代表真实投资记录。";

const rows: Array<Pick<MemoryEntryItem, "memory_level" | "symbol" | "stock_name" | "original_text" | "ai_summary" | "emotional_state" | "expectation" | "main_concern" | "validation_question"> & { day: string }> = [
  { day: "2026-07-06", memory_level: "quick", symbol: "300750", stock_name: "宁德时代", original_text: "今天先记录对电池产业链的关注，不因单日上涨改变判断，等待销量与价格数据继续验证。", ai_summary: "关注点是产业数据能否持续，而非追随单日价格。", emotional_state: "谨慎", expectation: "后续产业数据保持稳定", main_concern: "价格波动放大主观判断", validation_question: "新的产业数据是否支持原假设" },
  { day: "2026-07-07", memory_level: "deep", symbol: "688981", stock_name: "中芯国际", original_text: "把国产替代视为长期研究线索，但需要区分行业叙事、公司经营事实和市场价格表现。", ai_summary: "将长期叙事拆成可核验的公司事实。", emotional_state: "期待", expectation: "经营数据逐步改善", main_concern: "用行业故事替代公司证据", validation_question: "哪些经营指标真正发生变化" },
  { day: "2026-07-08", memory_level: "quick", symbol: "000807", stock_name: "云铝股份", original_text: "周期品研究先看价格与成本的相对变化，暂不把短期反弹理解成盈利趋势已经反转。", ai_summary: "等待价格、成本和盈利三者形成一致证据。", emotional_state: "克制", expectation: "价差改善得到后续数据确认", main_concern: "过早确认周期反转", validation_question: "价差改善能否持续两个观察期" },
  { day: "2026-07-09", memory_level: "deep", symbol: "300014", stock_name: "亿纬锂能", original_text: "对储能需求保持关注，但把订单、产能利用率和现金流分别记录，避免只看需求口径。", ai_summary: "研究重点是需求兑现到经营质量的传导。", emotional_state: "平静", expectation: "需求改善传导到经营数据", main_concern: "收入增长但现金流承压", validation_question: "需求改善是否带来更好的现金流" },
  { day: "2026-07-10", memory_level: "quick", symbol: "000636", stock_name: "风华高科", original_text: "当前只把元件景气修复当作待验证假设，下一步检查库存、价格与公司收入是否同向。", ai_summary: "景气判断需要多项事实交叉验证。", emotional_state: "谨慎", expectation: "库存与价格信号逐步改善", main_concern: "行业修复没有传导到公司", validation_question: "库存、价格和收入是否出现同向改善" },
  { day: "2026-07-11", memory_level: "quick", symbol: null, stock_name: null, original_text: "周末回看发现，连续盯盘会放大对短期涨跌的关注，下周只在收盘后统一更新观察记录。", ai_summary: "将观察节奏从盘中情绪切换为盘后事实核对。", emotional_state: "焦虑后缓和", expectation: "减少盘中噪声干扰", main_concern: "频繁查看价格影响原计划", validation_question: "盘后记录是否能减少临时改变判断" },
  { day: "2026-07-12", memory_level: "deep", symbol: "600519", stock_name: "贵州茅台", original_text: "消费公司研究需要同时看需求、渠道与现金流，不因为估值变化直接推断基本面变化。", ai_summary: "把估值变化和经营事实分开记录。", emotional_state: "耐心", expectation: "经营韧性有可核验数据支持", main_concern: "估值波动替代基本面分析", validation_question: "渠道与现金流数据是否保持一致" },
  { day: "2026-07-13", memory_level: "quick", symbol: "688981", stock_name: "中芯国际", original_text: "重新检查之前的判断，目前仍缺少足够的公司层证据，维持观察而不提高结论强度。", ai_summary: "证据不足时维持观察级别。", emotional_state: "克制", expectation: "等待下一次正式披露", main_concern: "受到板块热度影响", validation_question: "正式披露是否补足公司层证据" },
  { day: "2026-07-14", memory_level: "deep", symbol: "300866", stock_name: "安克创新", original_text: "关注海外收入和产品迭代，但需要继续验证渠道效率、费用投入与现金流能否同步改善。", ai_summary: "关注增长质量，而不只关注收入增速。", emotional_state: "好奇", expectation: "增长与现金流质量同步", main_concern: "费用扩张快于收入兑现", validation_question: "渠道效率和现金流是否同步改善" },
  { day: "2026-07-15", memory_level: "deep", symbol: "300750", stock_name: "宁德时代", original_text: "十天观察后，最重要的变化不是价格，而是我开始把每个判断写成可验证问题，暂不形成方向性结论。", ai_summary: "研究方式从价格驱动转为证据驱动。", emotional_state: "稳定", expectation: "继续按固定周期复核", main_concern: "再次回到追随价格的习惯", validation_question: "下一周期是否仍能按计划记录证据" },
];

export const MEMORY_REVIEW_PREVIEW_MEMORIES: MemoryEntryItem[] = rows.map((row, index) => ({
  id: -(index + 1),
  memory_level: row.memory_level,
  status: "confirmed",
  symbol: row.symbol,
  stock_name: row.stock_name,
  source_type: "preview_fixture",
  original_text: row.original_text,
  ai_summary: row.ai_summary,
  ai_observation: "模拟预览中的AI整理仅用于检查内容层级，未调用模型，也不构成事实结论。",
  user_confirmed: true,
  occurred_on: row.day,
  emotional_state: row.emotional_state,
  self_reported_position: null,
  expectation: row.expectation,
  main_concern: row.main_concern,
  validation_question: row.validation_question,
  next_review_date: index < 7 ? `2026-07-${String(16 + (index % 3)).padStart(2, "0")}` : "2026-07-18",
  data_as_of: "2026-07-15T15:00:00",
  confirmed_at: `${row.day}T20:10:00`,
  created_at: `${row.day}T20:00:00`,
  updated_at: `${row.day}T20:10:00`,
}));

const noMarketFacts = (symbol: string | null) => ({
  available: false,
  symbol,
  data_as_of: "2026-07-15",
  data_status: "unavailable" as const,
  message: "模拟预览不提供或伪造行情数值，请在正式公司详情中查看真实日线。",
  latest_close: null,
  price_change_5d: null,
});

export const MEMORY_REVIEW_PREVIEW_TASKS: ReviewTaskItem[] = [0, 3, 6, 8].map((memoryIndex, index) => {
  const source = MEMORY_REVIEW_PREVIEW_MEMORIES[memoryIndex];
  return {
    id: -(101 + index), symbol: source.symbol, stock_name: source.stock_name, source_memory_id: source.id,
    source_reflection_id: null, task_type: index === 0 ? "scheduled_review" : index === 1 ? "judgment_changed" : index === 2 ? "stale_memory" : "user_requested",
    due_at: `2026-07-${String(16 + index).padStart(2, "0")}T09:00:00`,
    trigger_reason: ["计划回看日期已到，核对原判断是否仍有证据支持。", "观察重点发生变化，需要区分事实变化与情绪变化。", "该判断已超过计划复核周期。", "用户主动把这条记忆加入复盘清单。"][index],
    ai_suggested: false, status: index === 1 ? "in_progress" : "pending", started_at: index === 1 ? "2026-07-16T09:30:00" : null,
    completed_at: null, created_at: `2026-07-${String(12 + index).padStart(2, "0")}T20:30:00`, source_memory: source,
    current_facts: noMarketFacts(source.symbol),
  };
});

export const MEMORY_REVIEW_PREVIEW_REFLECTIONS: ReflectionItem[] = [1, 2, 4, 5].map((memoryIndex, index) => {
  const source = MEMORY_REVIEW_PREVIEW_MEMORIES[memoryIndex];
  return {
    id: -(201 + index), status: "confirmed", symbol: source.symbol, stock_name: source.stock_name, source_memory_id: source.id,
    review_task_id: null, original_text: source.original_text, decision_context: source.expectation,
    outcome_text: ["后续没有出现足以提高判断强度的新公司层证据。", "观察期内只确认到价格波动，经营事实仍需等待。", "多项证据尚未形成一致方向。", "减少盘中查看后，临时改变计划的次数下降。"][index],
    ai_summary: "模拟预览复盘摘要，不进入正式记忆。", ai_observation: "仍需由用户基于真实数据确认。",
    market_snapshot: noMarketFacts(source.symbol), data_as_of: "2026-07-15",
    judgment_change: ["从偏乐观调整为继续观察。", "不再把短期反弹视作周期反转。", "维持待验证，不扩大结论。", "把关注点从价格转到执行纪律。"][index],
    feeling_change: ["期待下降，判断更克制。", "焦虑缓和。", "保持谨慎。", "由焦虑转为稳定。"][index],
    user_conclusion: ["证据不足时不提高结论强度。", "周期判断必须等待价格、成本和盈利共同验证。", "行业修复不能代替公司经营证据。", "固定盘后记录有助于减少情绪化操作。"][index],
    future_reminder: "先核对原计划与可验证证据，再看价格变化。", user_confirmed: true, planned_review_date: null,
    confirmed_at: `2026-07-${String(12 + index).padStart(2, "0")}T21:00:00`, created_at: `2026-07-${String(12 + index).padStart(2, "0")}T20:40:00`,
  };
});

export const MEMORY_REVIEW_PREVIEW_PATTERNS: ConfirmedPatternItem[] = [
  { id: -301, status: "confirmed", symbol: null, pattern_type: "decision_habit", original_text: "看到价格快速变化时，先回到原观察计划核对证据，而不是立即改变判断。", ai_summary: "由两条模拟复盘整理的预览模式。", user_confirmed: true, evidence_memory_ids: [-6, -10], evidence_reflection_ids: [-204], use_in_future_context: false, disabled_at: null, confirmed_at: "2026-07-15T21:30:00", created_at: "2026-07-15T21:20:00" },
  { id: -302, status: "confirmed", symbol: null, pattern_type: "evidence_rule", original_text: "行业叙事只有落实到公司经营事实后，才能提高研究结论强度。", ai_summary: "模拟预览模式，不进入AI上下文。", user_confirmed: true, evidence_memory_ids: [-2, -5, -9], evidence_reflection_ids: [-201, -203], use_in_future_context: false, disabled_at: null, confirmed_at: "2026-07-15T21:35:00", created_at: "2026-07-15T21:25:00" },
  { id: -303, status: "draft", symbol: null, pattern_type: "review_rhythm", original_text: "盘后集中记录可能比盘中频繁查看更适合当前研究节奏。", ai_summary: "证据仍少，仅作为待确认预览草稿。", user_confirmed: false, evidence_memory_ids: [-6], evidence_reflection_ids: [-204], use_in_future_context: false, disabled_at: null, confirmed_at: null, created_at: "2026-07-15T21:40:00" },
];

const weeklyContent = {
  method_version: "preview_facts_v1",
  period_start: "2026-07-09",
  period_end: "2026-07-15",
  counts: { new_memories: 7, completed_reflections: 4, judgment_changes: 3, focus_stocks: 6, unresolved_questions: 6 },
  focus_stocks: [
    { symbol: "300750", stock_name: "宁德时代", memory_count: 2 },
    { symbol: "688981", stock_name: "中芯国际", memory_count: 2 },
    { symbol: "300866", stock_name: "安克创新", memory_count: 1 },
  ],
  recurring_emotions: [{ label: "谨慎", count: 3 }, { label: "克制", count: 2 }, { label: "稳定", count: 1 }],
  unresolved_questions: ["哪些经营事实支持提高判断强度？", "盘后记录能否持续减少短期价格干扰？", "增长能否同步改善现金流质量？"],
  observation_status: "preview",
  observation: "十天预览记录展示了从价格关注转向证据核对的过程；该描述仅用于界面验收。",
  notice: "本周模拟记录集中在证据质量、观察纪律和判断变化。所有内容均为预览，不代表真实用户结论。",
};

export const MEMORY_REVIEW_PREVIEW_WEEKLY: WeeklyReflectionItem[] = [{
  id: -401, period_start: weeklyContent.period_start, period_end: weeklyContent.period_end, data_as_of: "2026-07-15",
  status: "confirmed", user_confirmed: true, content: weeklyContent, source_memory_ids: MEMORY_REVIEW_PREVIEW_MEMORIES.slice(3).map((item) => item.id),
  source_reflection_ids: MEMORY_REVIEW_PREVIEW_REFLECTIONS.map((item) => item.id), generated_at: "2026-07-15T22:00:00", confirmed_at: "2026-07-15T22:10:00",
}];

export const MEMORY_REVIEW_PREVIEW_OVERVIEW: MemoryReviewOverview = {
  counts: { total_memories: 10, pending_reviews: 4, completed_reflections: 4, pending_patterns: 1, week_new: 7 },
  due_tasks: MEMORY_REVIEW_PREVIEW_TASKS,
  recent_memories: [...MEMORY_REVIEW_PREVIEW_MEMORIES].reverse().slice(0, 5),
  pending_patterns: [{ id: -303, original_text: MEMORY_REVIEW_PREVIEW_PATTERNS[2].original_text, ai_summary: MEMORY_REVIEW_PREVIEW_PATTERNS[2].ai_summary, evidence_count: 2 }],
  weekly_summary_preview: weeklyContent,
  data_as_of: "2026-07-15",
  data_status: "preview",
  message: "当前展示隔离的10日模拟预览；行情数值不参与展示。",
};

export function filterPreviewMemories(params: URLSearchParams): MemoryEntryItem[] {
  const query = (params.get("q") || "").trim().toLowerCase();
  const type = params.get("type") || "";
  const source = params.get("source") || "";
  const emotion = (params.get("emotion") || "").trim().toLowerCase();
  return MEMORY_REVIEW_PREVIEW_MEMORIES.filter((item) => {
    if (type && item.memory_level !== type) return false;
    if (source && item.source_type !== source) return false;
    if (emotion && !(item.emotional_state || "").toLowerCase().includes(emotion)) return false;
    if (query && !`${item.stock_name || ""}${item.symbol || ""}${item.original_text}`.toLowerCase().includes(query)) return false;
    return true;
  });
}
