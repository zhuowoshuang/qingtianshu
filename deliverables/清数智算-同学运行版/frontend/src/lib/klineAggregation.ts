/**
 * K 线周期聚合工具
 * 将日线数据聚合为周线、月线、年线
 */
import type { KLineBar } from "./technicalIndicators";

export type KlinePeriod = "daily" | "weekly" | "monthly" | "yearly";

function aggregateBy(bars: KLineBar[], keyFn: (d: Date) => string): KLineBar[] {
  if (!bars || bars.length === 0) return [];
  const sorted = [...bars].sort((a, b) => a.date.localeCompare(b.date));
  const groups = new Map<string, KLineBar[]>();

  for (const bar of sorted) {
    const d = new Date(bar.date);
    const key = keyFn(d);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key)!.push(bar);
  }

  const result: KLineBar[] = [];
  const entries = Array.from(groups.entries());
  for (const [, group] of entries) {
    if (group.length === 0) continue;
    result.push({
      date: group[group.length - 1].date,
      open: group[0].open,
      close: group[group.length - 1].close,
      high: Math.max(...group.map((b: KLineBar) => b.high)),
      low: Math.min(...group.map((b: KLineBar) => b.low)),
      volume: group.reduce((sum: number, b: KLineBar) => sum + (b.volume || 0), 0),
    });
  }
  return result.sort((a, b) => a.date.localeCompare(b.date));
}

/** 周线：按 ISO 周（周一~周日）聚合 */
export function aggregateToWeekly(bars: KLineBar[]): KLineBar[] {
  return aggregateBy(bars, (d) => {
    const day = d.getDay();
    const diff = d.getDate() - day + (day === 0 ? -6 : 1);
    const monday = new Date(d);
    monday.setDate(diff);
    return monday.toISOString().slice(0, 10);
  });
}

/** 月线：按 YYYY-MM 聚合 */
export function aggregateToMonthly(bars: KLineBar[]): KLineBar[] {
  return aggregateBy(bars, (d) => d.toISOString().slice(0, 7));
}

/** 年线：按 YYYY 聚合 */
export function aggregateToYearly(bars: KLineBar[]): KLineBar[] {
  return aggregateBy(bars, (d) => d.toISOString().slice(0, 4));
}

/** 根据周期聚合 K 线数据 */
export function aggregateKlines(bars: KLineBar[], period: KlinePeriod): KLineBar[] {
  switch (period) {
    case "daily":
      return [...bars].sort((a, b) => a.date.localeCompare(b.date));
    case "weekly":
      return aggregateToWeekly(bars);
    case "monthly":
      return aggregateToMonthly(bars);
    case "yearly":
      return aggregateToYearly(bars);
    default:
      return bars;
  }
}
