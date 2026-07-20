import type { ReportItem } from "@/types";

export const REPORTS_PREVIEW_NOTICE = "以下为受控验收样本，仅用于核对报告列表与阅读器；不会写入正式报告库，也不会在生产环境自动回退展示。";

export const REPORTS_PREVIEW_ITEMS: ReportItem[] = [
  { id: 9001, report_date: "2026-07-14", report_type: "DAILY_CANDIDATE", category: "daily_candidate", title: "2026-07-14 每日候选报告", summary: "记录当日候选批次、历史条件收益情景、风险与失效条件。", created_at: "2026-07-14 19:12:36", report_data_status: "real_observation", data_as_of: "2026-07-14", source_batch_id: 108, generation_status: "completed" },
  { id: 9005, report_date: "2026-07-13", report_type: "DAILY_CANDIDATE", category: "daily_candidate", title: "2026-07-13 每日候选报告", summary: "历史批次回放报告，保留当时的数据截止与候选理由快照。", created_at: "2026-07-13 18:20:03", report_data_status: "real_observation", data_as_of: "2026-07-13", source_batch_id: 107, generation_status: "completed" },
  { id: 9002, report_date: "2026-07-14", report_type: "STOCK", category: "stock_research", stock_code: "600999", stock_name: "招商证券", title: "招商证券 研究摘要", summary: "候选来源、量价条件、历史情景与风险复核的结构化摘要。", created_at: "2026-07-14 18:43:18", report_data_status: "real_observation", data_as_of: "2026-07-14", source_batch_id: 108, candidate_item_id: 502, generation_status: "completed" },
  { id: 9003, report_date: "2026-07-14", report_type: "STOCK", category: "stock_research", stock_code: "601881", stock_name: "中国银河", title: "中国银河 研究摘要", summary: "研究清单来源的单股数据与历史条件分布说明。", created_at: "2026-07-14 17:20:10", report_data_status: "real_observation", data_as_of: "2026-07-14", source_batch_id: 108, candidate_item_id: 503, generation_status: "completed" },
  { id: 9004, report_date: "2026-07-13", report_type: "STRATEGY", category: "strategy_validation", title: "候选策略验证报告", summary: "历史候选批次的可回填结果、研究口径和样本成熟度说明。", created_at: "2026-07-13 20:05:00", report_data_status: "data_quality_limited", data_as_of: "2026-07-13", generation_status: "partial" },
  { id: 9006, report_date: "2026-07-12", report_type: "STRATEGY", category: "strategy_validation", title: "历史批次回放验证报告", summary: "聚焦单个已完成批次的候选与后续实际结果，不展示组合净值。", created_at: "2026-07-12 20:05:00", report_data_status: "real_observation", data_as_of: "2026-07-12", generation_status: "completed" },
];

const DAILY_CONTENT = ["# 2026-07-14 每日候选报告", "", "## 一、市场与板块概览", "- 研究日期：2026-07-14；数据截止：2026-07-14。", "- 本报告关联候选批次 #108，策略版本和候选理由在生成时固定保存。", "- 当前未取得可追溯的外部催化证据，候选主要由市场与量价因子驱动。", "", "## 二、今日候选", "- 候选以数据完整度、流动性与收盘价结构为基本筛选条件。", "- 历史条件收益仅在样本满足最低门槛时展示；样本不足不输出概率或分位数。", "- 当前批次的实际结果仍按到期时间回填，不提前写入未来收益。", "", "## 三、风险与失效条件", "- 历史表现不代表未来，研究结论不构成投资建议。", "- 数据过期、停牌、无法形成可交易开盘价格或流动性不足时，候选不形成正式结论。", "- 本产品仅供研究参考，不自动执行交易。"].join("\n");
const STOCK_CONTENT = ["# 单股研究摘要", "", "## 一、来源与定位", "- 来源：系统候选批次 #108；数据截止固定为 2026-07-14。", "- 该摘要不使用最新数据改写生成日的候选理由。", "", "## 二、历史条件收益情景", "- 仅展示真实可计算的次日开盘、T+3、T+5、T+10 条件收益分布。", "- 若样本量不足 30，报告明确标记“历史样本不足”，不以零值或伪造概率补齐。", "", "## 三、风险复核", "- 需复核流动性、价格波动、行业集中与数据完整度。", "- 当前未取得可追溯的外部催化证据，候选主要由市场与量价因子驱动。"].join("\n");
const VALIDATION_CONTENT = ["# 历史候选批次验证报告", "", "## 一、验证范围", "- 验证对象为已经持久化的历史候选批次，不包含用户手工添加标的。", "- 当前仅展示批次级结果回填；不展示连续净值、夏普、最大回撤或盈亏比。", "", "## 二、结果成熟度", "- 次日开盘、T+3、T+5、T+10 按实际可得日线回填。", "- 样本不足时仅展示积累进度与不可用原因，不用静态数字替代。", "", "## 三、研究边界", "- 观察收益与 T+1 开盘可交易口径严格分开。", "- 报告为研究辅助，不自动交易，不承诺收益。"].join("\n");

export const getPreviewReportContent = (item: ReportItem) => {
  const content = item.category === "daily_candidate" ? DAILY_CONTENT : item.category === "stock_research" ? STOCK_CONTENT : VALIDATION_CONTENT;
  return { ...item, content_markdown: content.replace("# 单股研究摘要", "# " + item.title), content_json: { preview: true, controlled: true } };
};
