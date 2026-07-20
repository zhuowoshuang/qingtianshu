"use client";

import { CalendarDays, ChevronRight, CircleAlert, Database, Layers3, ListChecks, X } from "lucide-react";

import GlassCard from "@/components/ui/GlassCard";
import { cn } from "@/lib/utils";
import type { StrategyValidationReplay, StrategyValidationReplayItem, StrategyValidationReplayOption, StrategyValidationSummary } from "@/types";

export const VALIDATION_PERIODS = [
  ["next_open", "次日开盘收益"],
  ["holding_3d", "持有3日收益"],
  ["holding_5d", "持有5日收益"],
  ["holding_10d", "持有10日收益"],
] as const;

type PeriodKey = typeof VALIDATION_PERIODS[number][0];

export function formatPercent(value: number | null | undefined) {
  return value === null || value === undefined ? "--" : `${value >= 0 ? "+" : ""}${(value * 100).toFixed(2)}%`;
}
export function modeLabel(value: string) { return value === "diversified" ? "组合分散" : "主线集中"; }
export function dateText(value: string | null | undefined) { return value ? value.slice(0, 10) : "--"; }

function OutcomeCell({ outcome, compact = false }: { outcome: StrategyValidationReplayItem["outcomes"][string] | undefined; compact?: boolean }) {
  const status = outcome?.status || "pending";
  const label = status === "available" ? "已回填" : status === "not_matured" ? "尚未到期" : status === "unavailable" || status === "data_missing" ? "数据暂不可用" : status === "excluded" ? "不纳入统计" : "等待回填";
  const isAvailable = status === "available";
  return <div className={compact ? "" : "rounded-lg border border-slate-100 bg-slate-50/70 px-2.5 py-2"}>
    {isAvailable ? <><p className={cn("text-sm font-semibold", (outcome?.actual_return ?? 0) < 0 ? "text-emerald-600" : "text-slate-800")}>{formatPercent(outcome?.actual_return)}</p><p className="mt-0.5 text-[11px] text-slate-500">已回填</p></> : <p className="text-xs text-slate-500">{label}</p>}
  </div>;
}

export function ValidationCapabilityNotice() {
  return <div className="rounded-xl border border-orange-200 bg-orange-50 px-4 py-2.5 text-xs leading-5 text-orange-800"><b>数据能力提示：</b>当前只验证已持久化候选批次的实际结果。各周期有效结果达到统计门槛前，仅展示回填进度；连续净值、最大回撤、夏普比率和盈亏比暂不提供。</div>;
}

function SummaryCard({ icon: Icon, title, children }: { icon: typeof CalendarDays; title: string; children: React.ReactNode }) {
  return <GlassCard className="min-w-0 p-4"><div className="flex items-start gap-3"><span className="rounded-xl bg-primary-50 p-2 text-primary-600"><Icon className="h-4 w-4" /></span><div className="min-w-0"><p className="text-sm font-semibold text-slate-800">{title}</p>{children}</div></div></GlassCard>;
}

export function ValidationSummaryCards({ summary }: { summary: StrategyValidationSummary }) {
  const completed = summary.outcome_completion;
  const threshold = summary.metadata.minimum_distribution_sample;
  const nextOpen = summary.statistics_readiness.next_open;
  return <section className="grid gap-3 md:grid-cols-3" aria-label="策略验证摘要">
    <SummaryCard icon={CalendarDays} title="历史候选批次"><p className="mt-2 text-xl font-bold text-slate-900">{summary.batch_summary.batch_count} 个批次</p><p className="mt-1 text-sm text-slate-600">{summary.batch_summary.candidate_count} 只候选股票</p><p className="mt-2 text-xs text-slate-400">最近批次：{dateText(summary.batch_summary.latest_batch_date)}</p></SummaryCard>
    <SummaryCard icon={ListChecks} title="结果回填"><div className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-xs text-slate-600">{VALIDATION_PERIODS.map(([key, label]) => <p key={key}>{label}：<b className="text-slate-800">{completed[key]}只</b></p>)}</div><p className="mt-3 text-xs text-slate-400">后续持有结果按到期日持续回填</p></SummaryCard>
    <SummaryCard icon={Layers3} title="统计成熟度"><p className="mt-2 text-xl font-bold text-slate-900">次日开盘 {nextOpen.sample_size} / {threshold}</p><p className="mt-1 text-xs text-slate-500">还需 {Math.max(0, threshold - nextOpen.sample_size)} 个有效结果形成该周期统计</p><div className="mt-3 space-y-1">{VALIDATION_PERIODS.slice(1).map(([key, label]) => <p key={key} className="text-[11px] text-slate-400">{label} {summary.statistics_readiness[key].sample_size} / {threshold}</p>)}</div></SummaryCard>
  </section>;
}

function ReplayDesktopRow({ item, onOpen }: { item: StrategyValidationReplayItem; onOpen: () => void }) {
  return <div className="hidden min-w-0 grid-cols-[1.05fr_1.8fr_repeat(4,minmax(76px,.72fr))_.66fr] items-center gap-3 border-t border-slate-100 px-4 py-3 lg:grid">
    <button onClick={onOpen} className="min-w-0 text-left"><p className="truncate text-sm font-semibold text-slate-900">{item.stock_name}</p><p className="mt-0.5 font-mono text-[11px] text-slate-400">{item.symbol}</p></button>
    <div className="min-w-0 text-xs leading-5 text-slate-600"><p className="truncate">{item.reasons[0] || "未保存可展示的入选理由"}</p><p className="truncate">{item.reasons[1] || ""}</p></div>
    {VALIDATION_PERIODS.map(([key]) => <OutcomeCell key={key} compact outcome={item.outcomes[key]} />)}
    <button onClick={onOpen} className="text-xs font-medium text-primary-600 hover:text-primary-700">查看详情</button>
  </div>;
}

function ReplayMobileCard({ item, onOpen }: { item: StrategyValidationReplayItem; onOpen: () => void }) {
  return <article className="border-t border-slate-100 px-4 py-4 lg:hidden"><div className="flex items-start justify-between gap-3"><button onClick={onOpen} className="text-left"><p className="text-sm font-semibold text-slate-900">{item.stock_name}</p><p className="mt-0.5 font-mono text-[11px] text-slate-400">{item.symbol}</p></button><button onClick={onOpen} className="shrink-0 text-xs font-medium text-primary-600">查看详情</button></div><div className="mt-3 grid grid-cols-2 gap-2">{VALIDATION_PERIODS.map(([key, label]) => <div key={key} className="rounded-lg border border-slate-100 bg-slate-50/70 px-2.5 py-2"><p className="text-[11px] text-slate-500">{label}</p><OutcomeCell compact outcome={item.outcomes[key]} /></div>)}</div></article>;
}

export function HistoricalReplaySection({ replays, replay, selectedBatchId, onSelect, onOpen }: { replays: StrategyValidationReplayOption[]; replay: StrategyValidationReplay | null; selectedBatchId: number | null; onSelect: (id: number) => void; onOpen: (item: StrategyValidationReplayItem) => void }) {
  return <GlassCard className="min-w-0 p-5"><div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between"><div><h2 className="text-base font-semibold text-slate-900">历史批次回放</h2><p className="mt-1 text-xs leading-5 text-slate-500">选择已形成实际结果的候选批次，查看当时入选依据和后续结果。</p></div><label className="w-full text-xs text-slate-600 lg:w-64">选择批次<select value={selectedBatchId ?? ""} onChange={(event) => onSelect(Number(event.target.value))} className="mt-1 block w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-700"><option value="" disabled>暂无可回放批次</option>{replays.map((item) => <option key={item.batch_id} value={item.batch_id}>{dateText(item.research_date)}｜{modeLabel(item.portfolio_mode)}｜{item.candidate_count}只候选</option>)}</select></label></div>
    {replay ? <div className="mt-4 overflow-hidden rounded-xl border border-slate-100"><div className="hidden grid-cols-[1.05fr_1.8fr_repeat(4,minmax(76px,.72fr))_.66fr] gap-3 bg-slate-50 px-4 py-3 text-xs text-slate-500 lg:grid"><span>股票</span><span>当时入选依据</span>{VALIDATION_PERIODS.map(([, label]) => <span key={label}>{label}</span>)}<span>操作</span></div>{replay.items.map((item) => <div key={item.candidate_item_id}><ReplayDesktopRow item={item} onOpen={() => onOpen(item)} /><ReplayMobileCard item={item} onOpen={() => onOpen(item)} /></div>)}</div> : <div data-testid="strategy-validation-formal-empty" className="mt-4 rounded-xl border border-dashed border-slate-200 px-5 py-10 text-center"><p className="text-sm font-medium text-slate-700">当前没有已形成可回放结果的候选批次。</p><p className="mt-1 text-xs leading-5 text-slate-500">已生成的正式候选仍在等待结果到期与回填；页面不会使用预览数据补齐。</p></div>}
  </GlassCard>;
}

export function StatisticsReadinessPanel({ summary }: { summary: StrategyValidationSummary }) {
  const ready = VALIDATION_PERIODS.filter(([key]) => summary.statistics_readiness[key].is_ready);
  if (ready.length) return <GlassCard className="p-5"><h2 className="text-base font-semibold text-slate-900">跨批次统计</h2><div className="mt-4 grid gap-3 md:grid-cols-2 xl:grid-cols-4">{ready.map(([key, label]) => { const stat = summary.period_statistics[key]; return <div key={key} className="rounded-lg bg-slate-50 p-3 text-xs text-slate-600"><p className="font-medium text-slate-800">{label}</p><p className="mt-2">20分位 {formatPercent(stat.return_p20)} · 中位数 {formatPercent(stat.return_p50)} · 80分位 {formatPercent(stat.return_p80)}</p><p className="mt-1">正收益占比 {formatPercent(stat.positive_ratio)} · 样本 {stat.sample_size}</p></div>; })}</div></GlassCard>;
  return <GlassCard className="p-5"><div className="flex gap-3"><span className="rounded-xl bg-primary-50 p-2 text-primary-600"><Database className="h-5 w-5" /></span><div><h2 className="text-base font-semibold text-slate-900">跨批次统计</h2><p className="mt-1 text-xs leading-5 text-slate-500">四个收益周期分别积累有效结果。单个周期达到最低样本后，才展示20分位、中位数、80分位和正收益占比。</p></div></div><div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{VALIDATION_PERIODS.map(([key, label]) => { const item = summary.statistics_readiness[key]; return <div key={key} className="rounded-lg border border-slate-100 px-3 py-2"><p className="text-xs font-medium text-slate-700">{label}</p><p className="mt-1 text-sm text-slate-600">有效结果 {item.sample_size} / {item.minimum_required}</p></div>; })}</div></GlassCard>;
}

export function ReplayCandidateDrawer({ item, onClose }: { item: StrategyValidationReplayItem | null; onClose: () => void }) {
  if (!item) return null;
  return <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label="候选详情"><button className="absolute inset-0 cursor-default bg-slate-950/25" onClick={onClose} aria-label="关闭候选详情" /><aside className="relative h-full w-full max-w-lg overflow-y-auto bg-white p-5 shadow-2xl sm:p-6"><div className="flex items-start justify-between gap-4"><div><h2 className="text-lg font-semibold text-slate-900">{item.stock_name}</h2><p className="mt-1 font-mono text-xs text-slate-500">{item.symbol}</p></div><button onClick={onClose} aria-label="关闭"><X className="h-5 w-5 text-slate-400" /></button></div><dl className="mt-6 grid grid-cols-2 gap-4 text-xs"><div><dt className="text-slate-400">信号日期</dt><dd className="mt-1 text-slate-700">{dateText(item.signal_date)}</dd></div><div><dt className="text-slate-400">目标开盘日</dt><dd className="mt-1 text-slate-700">{dateText(item.target_open_date)}</dd></div><div><dt className="text-slate-400">组合模式</dt><dd className="mt-1 text-slate-700">{modeLabel(item.portfolio_mode)}</dd></div><div><dt className="text-slate-400">价格口径</dt><dd className="mt-1 text-slate-700">{item.price_basis}</dd></div></dl><section className="mt-6"><h3 className="text-sm font-semibold text-slate-800">当时三日收盘结构</h3><p className="mt-2 text-sm text-slate-600">{item.recent_three_closes?.length ? item.recent_three_closes.map((value) => value.toFixed(2)).join(" → ") : "未保存完整三日收盘结构。"}</p></section><section className="mt-6"><h3 className="text-sm font-semibold text-slate-800">完整入选理由</h3><ul className="mt-2 space-y-2 text-sm leading-6 text-slate-600">{item.reasons.map((reason) => <li key={reason}>· {reason}</li>)}</ul></section><section className="mt-6"><h3 className="text-sm font-semibold text-slate-800">实际结果</h3><div className="mt-3 grid grid-cols-2 gap-2">{VALIDATION_PERIODS.map(([key, label]) => <div key={key} className="rounded-lg border border-slate-100 bg-slate-50/70 px-3 py-2"><p className="text-xs text-slate-500">{label}</p><OutcomeCell outcome={item.outcomes[key]} /></div>)}</div></section><details className="mt-6 rounded-lg border border-slate-200 p-3 text-xs text-slate-500"><summary className="cursor-pointer font-medium text-slate-700">技术详情</summary><p className="mt-2">数据状态：{item.data_status}</p></details></aside></div>;
}

export function ValidationErrorState({ onRetry }: { onRetry: () => void }) { return <GlassCard className="py-12 text-center"><CircleAlert className="mx-auto h-9 w-9 text-rose-400" /><p className="mt-3 text-sm text-slate-700">策略验证数据加载失败，暂时无法形成验证结论。</p><button onClick={onRetry} className="mt-4 rounded-lg bg-primary-500 px-4 py-2 text-sm text-white">重新加载</button></GlassCard>; }
