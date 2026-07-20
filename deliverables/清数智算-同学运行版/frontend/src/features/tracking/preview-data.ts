export type OutcomeState = "completed" | "pending" | "not_due" | "limited";
export type PreviewTrackingItem = {
  id: number; symbol: string; stockName: string; sector: string; source: "system" | "manual"; mode: "watch" | "simulated";
  candidateDate?: string; batchId?: number; reason: string; status: "观察中" | "模拟持仓" | "待复盘" | "风险复核" | "已完成";
  nextOpen: OutcomeState; t3: OutcomeState; t5: OutcomeState; t10: OutcomeState; simulatedReturn?: number; entryPrice?: number; currentPrice?: number; holdingDays?: number;
  risk?: string; riskId?: number; review?: string; updatedAt: string;
  lifecycle?: "active" | "completed" | "archived";
};

export const TRACKING_PREVIEW_ITEMS: PreviewTrackingItem[] = [
  { id: 1, symbol: "300901", stockName: "星云通信", sector: "通信设备", source: "system", mode: "watch", candidateDate: "2026-07-14", batchId: 108, reason: "近三日收盘重心上移，成交确认达到候选门槛。", status: "观察中", nextOpen: "completed", t3: "completed", t5: "not_due", t10: "not_due", updatedAt: "10:32" },
  { id: 2, symbol: "688902", stockName: "远望科技", sector: "电子设备", source: "system", mode: "simulated", candidateDate: "2026-07-14", batchId: 108, reason: "量价结构改善，流动性满足研究观察条件。", status: "模拟持仓", nextOpen: "completed", t3: "completed", t5: "pending", t10: "not_due", entryPrice: 16.8, currentPrice: 17.32, simulatedReturn: 3.1, holdingDays: 3, updatedAt: "10:18" },
  { id: 3, symbol: "601903", stockName: "中衡证券", sector: "证券", source: "manual", mode: "watch", reason: "观察证券板块扩散情况，补充个人研究。", status: "观察中", nextOpen: "limited", t3: "not_due", t5: "not_due", t10: "not_due", updatedAt: "09:45" },
  { id: 4, symbol: "300904", stockName: "华诺制造", sector: "机械设备", source: "system", mode: "watch", candidateDate: "2026-07-11", batchId: 105, reason: "趋势持续性与流动性条件均满足候选规则。", status: "风险复核", nextOpen: "completed", t3: "completed", t5: "completed", t10: "pending", risk: "收盘结构转弱：连续两日收盘低于观察均线。", updatedAt: "昨天" },
  { id: 5, symbol: "300905", stockName: "澜海医药", sector: "医药制造", source: "system", mode: "simulated", candidateDate: "2026-07-10", batchId: 102, reason: "价格趋势平稳，板块相对强度改善。", status: "待复盘", nextOpen: "completed", t3: "completed", t5: "completed", t10: "pending", entryPrice: 22.4, currentPrice: 22.88, simulatedReturn: 2.15, holdingDays: 5, risk: "实际结果低于加入时历史情景的20分位。", updatedAt: "昨天" },
  { id: 6, symbol: "300906", stockName: "岭南家电", sector: "家用电器", source: "manual", mode: "watch", reason: "补充跟踪消费板块的相对表现。", status: "待复盘", nextOpen: "completed", t3: "pending", t5: "not_due", t10: "not_due", updatedAt: "昨天" },
  { id: 7, symbol: "300907", stockName: "云岭软件", sector: "软件服务", source: "system", mode: "watch", candidateDate: "2026-07-04", batchId: 98, reason: "趋势、成交额变化及板块强度综合满足规则。", status: "已完成", nextOpen: "completed", t3: "completed", t5: "completed", t10: "completed", review: "结果符合加入时观察，后续转入归档观察。", updatedAt: "07-14" },
  { id: 8, symbol: "300908", stockName: "启航能源", sector: "电力设备", source: "system", mode: "watch", candidateDate: "2026-07-09", batchId: 101, reason: "成交活跃度改善，价格结构仍需持续验证。", status: "风险复核", nextOpen: "completed", t3: "completed", t5: "pending", t10: "not_due", risk: "流动性跌破候选日截面门槛。", updatedAt: "07-14" },
  { id: 9, symbol: "688909", stockName: "南岳材料", sector: "新材料", source: "manual", mode: "watch", reason: "跟踪材料行业供需变化，不计入策略绩效。", status: "观察中", nextOpen: "not_due", t3: "not_due", t5: "not_due", t10: "not_due", updatedAt: "07-14" },
  { id: 10, symbol: "002910", stockName: "青岚银行", sector: "银行", source: "system", mode: "watch", candidateDate: "2026-07-03", batchId: 96, reason: "规则分散候选，用于检验行业覆盖。", status: "已完成", nextOpen: "completed", t3: "completed", t5: "completed", t10: "completed", review: "完成十日复盘，保留为历史研究记录。", updatedAt: "07-12" },
];

export const PREVIEW_EVENTS = [
  { time: "10:32", type: "结果回填", text: "星云通信次日开盘与T+3结果已更新" },
  { time: "10:18", type: "模拟持仓", text: "远望科技保持模拟观察，收益按研究口径计算" },
  { time: "09:45", type: "风险提醒", text: "华诺制造收盘结构转弱，进入风险复核" },
  { time: "昨天", type: "待复盘", text: "澜海医药五日结果到期，等待研究结论" },
  { time: "07-14", type: "完成复盘", text: "云岭软件复盘结论已保存" },
];

export const PREVIEW_REVIEWS = TRACKING_PREVIEW_ITEMS.filter((item) => item.review).map((item) => ({ item, reviewDate: "2026-07-14", horizon: "持有10日", actual: "结果已回填", conclusion: item.review || "" }));
export const PREVIEW_RISKS = TRACKING_PREVIEW_ITEMS.filter((item) => item.risk);
