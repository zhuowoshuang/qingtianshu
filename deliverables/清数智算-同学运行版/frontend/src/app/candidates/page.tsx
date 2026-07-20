"use client";

import { useEffect, useState } from "react";
import { CalendarDays, CheckCircle2, ChevronDown, CircleAlert, Clock3, Database, Layers3, Loader2, Target } from "lucide-react";
import { useRouter } from "next/navigation";

import PageShell from "@/components/layout/PageShell";
import EmptyState from "@/components/ui/EmptyState";
import { showToast } from "@/components/ui/Toast";
import { addResearchItem, createCandidateItemReport, createTrackingRecord, getCandidateBatch, getCandidateReplay, getResearchList, getTrackingList } from "@/lib/api";
import type { CandidateBatchResponse, CandidateItem, CandidateScenario } from "@/types";
import { useResourceAutoRefresh } from "@/lib/useResourceAutoRefresh";

const REPLAY_START = "2026-07-10";
const percent = (value: number | null | undefined) => value == null ? "—" : `${(value * 100).toFixed(2)}%`;
const statusLabel = (status?: string) => ({ ready: "已生成", partial: "部分生成", no_qualified_candidates: "无合格候选", pending: "计算中", calculating: "计算中" }[status || ""] || "尚未生成");
const modeLabel = (mode?: string) => mode === "diversified" ? "组合分散" : "主线集中";

function NextOpenScenario({ scenario }: { scenario?: CandidateScenario }) {
  const insufficient = !scenario || scenario.result_status === "sample_insufficient" || scenario.sample_size < 30;
  return <section className="rounded-lg border border-violet-100 bg-violet-50/40 p-3 text-xs text-slate-600">
    <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-semibold text-slate-900">隔夜跳空表现历史样本</h3><span className="rounded bg-white px-2 py-0.5 text-[10px] text-violet-700">隔夜观察</span></div>
    <p className="mt-1 text-[11px] leading-5">隔夜跳空表现为下一交易日开盘价相对信号日收盘价的变化，不是用户在开盘后可获得的收益。</p>
    {insufficient ? <p className="mt-2 font-medium text-amber-700">历史相似样本不足（实际样本 {scenario?.sample_size ?? 0}）</p> : <>
      <div className="mt-2 grid grid-cols-3 gap-2"><Metric label="P20" value={percent(scenario?.return_p20)} /><Metric label="P50" value={percent(scenario?.return_p50)} /><Metric label="P80" value={percent(scenario?.return_p80)} /></div>
      <p className="mt-2">正值样本占比 <b className="text-slate-900">{percent(scenario?.up_ratio)}</b> · 该股滚动窗口 <b className="text-slate-900">{scenario?.sample_size}</b></p>
    </>}
    <p className="mt-1 text-[11px]">样本区间：{scenario?.sample_start || "—"} 至 {scenario?.sample_end || "—"}</p>
  </section>;
}

function Metric({ label, value }: { label: string; value: string }) {
  return <div className="rounded border border-violet-100 bg-white px-2 py-1.5"><p className="text-[10px] text-slate-500">{label}</p><p className="font-semibold text-violet-700">{value}</p></div>;
}

function FollowUp({ item }: { item: CandidateItem }) {
  return <details className="mt-3 rounded-lg border border-slate-100 bg-slate-50/70 p-3 text-xs text-slate-600">
    <summary className="cursor-pointer list-none font-semibold text-slate-800">后续持有结果跟踪 <ChevronDown className="ml-1 inline h-3.5 w-3.5" /></summary>
    <p className="mt-1 text-[11px]">以信号后下一交易日开盘作为观察起点。</p>
    <div className="mt-2 grid gap-2 sm:grid-cols-3">{["T+3", "T+5", "T+10"].map((horizon) => {
      const scenario = item.scenarios.find((value) => value.horizon === horizon);
      const outcome = item.realized_outcomes.find((value) => value.horizon === horizon);
      return <div key={horizon} className="rounded border border-slate-200 bg-white p-2"><b className="text-slate-900">{horizon}</b><p className="mt-1">历史情景：{scenario?.sample_size && scenario.sample_size >= 30 ? `${percent(scenario.return_p20)} ~ ${percent(scenario.return_p80)}` : "样本不足"}</p><p>实际结果：{outcome?.result_status === "available" ? percent(outcome.actual_return) : "待回填"}</p></div>;
    })}</div>
  </details>;
}

function CandidateCard({ item, batch, replay, researched, tracked, onResearchAdded, onTrackingAdded }: { item: CandidateItem; batch: CandidateBatchResponse; replay: boolean; researched: boolean; tracked: boolean; onResearchAdded: (itemId: number) => void; onTrackingAdded: (itemId: number) => void }) {
  const router = useRouter();
  const [researchAdded, setResearchAdded] = useState(researched);
  const [trackingAdded, setTrackingAdded] = useState(tracked);
  const [pending, setPending] = useState<"research" | "tracking" | "report" | null>(null);
  useEffect(() => setResearchAdded(researched), [researched]);
  useEffect(() => setTrackingAdded(tracked), [tracked]);
  const detail = item.detail || {};
  const dates = Array.isArray(detail.recent_three_trading_dates) ? detail.recent_three_trading_dates : [];
  const closes = Array.isArray(detail.recent_three_closes) ? detail.recent_three_closes : [];
  const scenario = item.scenarios.find((value) => value.horizon === "NEXT_OPEN");
  const addResearch = async () => { setPending("research"); try { await addResearchItem({ symbol: item.symbol, source_type: "system_candidate", candidate_batch_id: batch.id, candidate_item_id: item.id }); setResearchAdded(true); onResearchAdded(item.id); showToast("success", "已加入研究清单"); } catch (error) { showToast("error", error instanceof Error ? error.message : "加入研究清单失败"); } finally { setPending(null); } };
  const addTracking = async () => { setPending("tracking"); try { await createTrackingRecord({ symbol: item.symbol, tracking_type: "simulated_position", candidate_batch_id: batch.id, candidate_item_id: item.id }); setTrackingAdded(true); onTrackingAdded(item.id); showToast("success", "已加入模拟跟踪"); } catch (error) { showToast("error", error instanceof Error ? error.message : "加入模拟跟踪失败"); } finally { setPending(null); } };
  const report = async () => { setPending("report"); try { const result = await createCandidateItemReport(item.id); router.push(`/reports/${result.report_id}`); } catch (error) { showToast("error", error instanceof Error ? error.message : "研究摘要生成失败"); } finally { setPending(null); } };
  return <article className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm last:xl:col-span-2">
    <header className="flex gap-3"><span className="grid h-7 w-7 shrink-0 place-items-center rounded-md bg-primary-600 text-sm font-bold text-white">{item.rank}</span><div className="min-w-0 flex-1"><div className="flex flex-wrap items-center gap-2"><h2 className="font-bold text-slate-950">{item.name}</h2><span className="text-xs text-slate-400">{item.symbol}</span><span className="rounded bg-violet-50 px-1.5 py-0.5 text-[10px] text-violet-700">{item.sector || "未分类"}</span></div><p className="mt-1 text-xs text-slate-500">来源：系统候选 · 资格：正式候选 · 数据：{item.data_status === "available" ? "完整" : "部分"}</p></div><div className="text-right"><p className="text-[10px] text-slate-500">候选强度分</p><p className="text-2xl font-bold text-primary-600">{item.total_score == null ? "—" : Math.round(item.total_score)}</p><p className="text-[10px] text-slate-400">用于合格候选内部排序，不代表预计收益或上涨概率</p></div></header>
    <div className="mt-3 grid gap-3 lg:grid-cols-[minmax(0,1fr)_minmax(290px,1fr)]"><div className="min-w-0"><section className="rounded-lg bg-slate-50 p-3 text-xs text-slate-600"><p className="font-semibold text-slate-800">最近三个完整交易日收盘结构</p>{dates.length === 3 && closes.length === 3 ? <><p className="mt-1 leading-5">{dates.join(" · ")}</p><p className="mt-1 font-medium text-slate-900">{closes.map((value) => Number(value).toFixed(2)).join(" / ")}</p><p className="mt-1">{String(detail.close_structure_summary || "收盘结构数据不完整")}</p></> : <p className="mt-1 text-amber-700">收盘结构数据不完整</p>}</section><ul className="mt-3 space-y-1.5 text-xs leading-5 text-slate-700">{item.positive_reasons.slice(0, 3).map((reason) => <li key={reason} className="flex gap-2"><span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-primary-500" />{reason}</li>)}</ul></div><NextOpenScenario scenario={scenario} /></div>
    {replay ? <p className="mt-3 rounded-lg bg-violet-50 px-3 py-2 text-xs text-violet-800">该批次为使用当时可用数据补生成的历史回放批次；实际次日开盘结果及后续状态均读取已持久化回填。</p> : null}
    <FollowUp item={item} />
    <footer className="mt-3 flex flex-wrap gap-2 border-t border-slate-100 pt-3"><button onClick={() => router.push(`/stocks/${item.symbol}`)} className="rounded-md border border-slate-200 px-3 py-1.5 text-xs text-slate-600">查看详情</button><button disabled={pending !== null || researchAdded} onClick={addResearch} className="rounded-md border border-primary-200 px-3 py-1.5 text-xs font-semibold text-primary-700 disabled:opacity-60">{researchAdded ? "已加入研究清单" : pending === "research" ? "处理中…" : "加入研究清单"}</button><button disabled={pending !== null || trackingAdded} onClick={addTracking} className="rounded-md border border-primary-200 px-3 py-1.5 text-xs font-semibold text-primary-700 disabled:opacity-60">{trackingAdded ? "已加入模拟跟踪" : pending === "tracking" ? "处理中…" : "加入模拟跟踪"}</button><button disabled={pending !== null} onClick={report} className="ml-auto text-xs font-semibold text-primary-700 disabled:opacity-60">{pending === "report" ? "生成中…" : "生成研究摘要"}</button></footer>
  </article>;
}

export default function CandidatesPage() {
  const [batch, setBatch] = useState<CandidateBatchResponse | null>(null);
  const [mode, setMode] = useState<"concentrated" | "diversified">("concentrated");
  const [replayDate, setReplayDate] = useState("");
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [researched, setResearched] = useState<Set<number>>(new Set());
  const [tracked, setTracked] = useState<Set<number>>(new Set());
  const load = async (replay?: string, background = false) => { if (!background) setLoading(true); setFailed(false); try { setBatch(replay ? await getCandidateReplay(replay, mode) : await getCandidateBatch({ portfolio_mode: mode })); } catch { if (!background) setBatch(null); setFailed(true); } finally { if (!background) setLoading(false); } };
  const loadMemberships = async (batchId: number) => { try { const [research, tracking] = await Promise.all([getResearchList({ page_size: 100 }), getTrackingList({ page_size: 100 })]); setResearched(new Set(research.items.filter((value) => value.candidate_batch_id === batchId && value.candidate_item_id != null).map((value) => value.candidate_item_id!))); setTracked(new Set(tracking.items.filter((value) => value.candidate_batch_id === batchId && value.candidate_item_id != null && value.tracking_type === "simulated_position").map((value) => value.candidate_item_id!))); } catch { /* Preserve optimistic state when a background membership refresh fails. */ } };
  useEffect(() => { void load(replayDate || undefined); // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode]);
  useResourceAutoRefresh(() => { void load(undefined, true); if (batch?.id) void loadMemberships(batch.id); }, { disabled: Boolean(replayDate), intervalMs: 60_000 });
  useEffect(() => { if (batch?.id) void loadMemberships(batch.id); // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [batch?.id]);
  const replay = batch?.display_mode === "historical_replay";
  const displayMode = batch?.display_mode || batch?.status || "not_generated";
  const generatedAt = batch?.generated_at ? new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false }).format(new Date(batch.generated_at)) : "—";
  return <PageShell title="今日候选" subtitle="基于最近三个完整交易日，重点分析收盘价格结构，研究下一交易日开盘相对前收的收益表现。" badges={<span className="rounded-full border border-slate-200 bg-white px-3 py-1 text-xs text-slate-600">仅供研究参考，不自动交易</span>} searchPlaceholder="搜索A股股票、板块或代码" aShareSearchOnly>
    {batch?.is_test_sample ? <p className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs font-medium text-amber-800">隔离验收环境｜当前展示测试样本，不代表真实市场候选。</p> : null}
    <section className="rounded-xl border border-slate-200 bg-white px-4 py-3 shadow-sm"><div className="grid gap-x-4 gap-y-3 text-xs text-slate-600 sm:grid-cols-2 xl:grid-cols-5"><span><CalendarDays className="mr-1 inline h-4 w-4 text-primary-500" />信号日期：<b>{batch?.actual_signal_date || batch?.research_date || "—"}</b></span><span><Target className="mr-1 inline h-4 w-4 text-primary-500" />目标开盘日：<b>{batch?.target_open_date || "交易日待确认"}</b></span><span><Clock3 className="mr-1 inline h-4 w-4 text-primary-500" />数据截止：<b>{batch?.data_as_of || "数据字段缺失"}</b></span><span><Clock3 className="mr-1 inline h-4 w-4 text-primary-500" />批次生成：<b>{generatedAt}</b></span><span><Layers3 className="mr-1 inline h-4 w-4 text-primary-500" />策略版本：<b>{batch?.strategy_version || "—"}</b></span><span><Target className="mr-1 inline h-4 w-4 text-primary-500" />观察目标：<b>隔夜跳空表现</b></span><span>数据窗口：<b>最近3个完整交易日</b></span><span>组合模式：<b>{modeLabel(batch?.portfolio_mode || mode)}</b></span><span><CheckCircle2 className="mr-1 inline h-4 w-4 text-primary-500" />批次状态：<b>{statusLabel(batch?.status)}</b></span><span>候选数量：<b>{batch?.candidate_count ?? 0}</b></span></div></section>
    <section className="mt-4 flex flex-col justify-between gap-3 lg:flex-row lg:items-center"><div className="flex flex-wrap items-center gap-2"><label className="text-sm font-semibold text-slate-700">历史日期回放</label><input type="date" min={REPLAY_START} value={replayDate} onChange={(event) => setReplayDate(event.target.value)} className="h-9 rounded-lg border border-slate-200 px-2 text-xs" /><button disabled={!replayDate || loading} onClick={() => void load(replayDate)} className="h-9 rounded-lg border border-primary-200 px-3 text-xs font-semibold text-primary-700 disabled:opacity-50">回放该日期</button>{replayDate ? <button onClick={() => { setReplayDate(""); void load(); }} className="text-xs text-slate-500">返回当前</button> : null}</div><div className="flex w-full rounded-lg border border-slate-200 bg-white p-0.5 sm:w-auto"><button onClick={() => setMode("concentrated")} className={`flex-1 rounded-md px-4 py-2 text-xs font-semibold ${mode === "concentrated" ? "bg-primary-600 text-white" : "text-slate-600"}`}>主线集中</button><button onClick={() => setMode("diversified")} className={`flex-1 rounded-md px-4 py-2 text-xs font-semibold ${mode === "diversified" ? "bg-primary-600 text-white" : "text-slate-600"}`}>组合分散</button></div></section>
    {displayMode === "latest_available" ? <p className="mt-3 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">{batch?.fallback_reason}</p> : null}
    <p className="mt-3 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-600">当前未形成可验证的主线板块结论，本批候选主要依据个股收盘结构、成交确认与流动性规则筛选。</p>
    <section className="mt-4" aria-label="候选批次内容">{loading ? <div className="grid min-h-52 place-items-center rounded-xl border border-slate-200 bg-white text-sm text-slate-500"><Loader2 className="mr-2 inline h-4 w-4 animate-spin" />正在加载候选批次与历史情景…</div> : failed ? <div className="rounded-xl border border-red-200 bg-red-50 p-5 text-sm text-red-700">候选数据加载失败，暂时无法判断当日是否存在候选。</div> : displayMode === "not_generated" ? <EmptyState message="今日候选尚未生成" description={batch?.reason || "当前没有可用候选批次。"} /> : displayMode === "no_qualified_candidates" ? <EmptyState message="当前批次没有达到候选门槛的股票。" description={batch?.reason || "未使用低质量标的补足候选。"} /> : <div className="grid gap-3 xl:grid-cols-2">{batch?.items.slice(0, 5).map((item) => <CandidateCard key={item.id} item={item} batch={batch} replay={Boolean(replay)} researched={researched.has(item.id)} tracked={tracked.has(item.id)} onResearchAdded={(itemId) => setResearched((current) => new Set(current).add(itemId))} onTrackingAdded={(itemId) => setTracked((current) => new Set(current).add(itemId))} />)}</div>}</section>
    <details className="mt-5 rounded-xl border border-slate-200 bg-white p-4 text-xs text-slate-600"><summary className="cursor-pointer font-semibold text-slate-800"><Database className="mr-1 inline h-4 w-4 text-primary-500" />数据说明与技术详情</summary><div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-3"><span>batch_id：{batch?.id || "—"}</span><span>method_version：{batch?.strategy_version || "—"}</span><span>source：本地A股日线与评分数据</span><span>calculation_mode：按候选项展示</span><span>coverage：{batch ? `${batch.items.length}/5` : "—"}</span></div></details>
    <footer className="mt-5 flex gap-3 rounded-xl border border-primary-100 bg-primary-50/50 p-4 text-xs leading-5 text-slate-600"><CircleAlert className="h-4 w-4 shrink-0 text-primary-600" /><p>历史表现不代表未来；当前为研究辅助，不构成投资建议，不自动执行交易。</p></footer>
  </PageShell>;
}
