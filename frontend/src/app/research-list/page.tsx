"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Archive, BarChart3, CheckCircle2, ChevronDown, ClipboardList, Eye, FileText,
  Filter, ListChecks, MoreHorizontal, Plus, Search, ShieldAlert, X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";

import PageShell from "@/components/layout/PageShell";
import { useResourceAutoRefresh } from "@/lib/useResourceAutoRefresh";
import GlassCard from "@/components/ui/GlassCard";
import { SkeletonTable } from "@/components/ui/Skeleton";
import { showToast } from "@/components/ui/Toast";
import { cn } from "@/lib/utils";
import {
  addResearchItem, createCandidateItemReport, createTrackingRecord, deleteResearchItem,
  generateReport, getResearchEvents, getResearchList, searchStocks, updateResearchItem,
  type ResearchItem, type ResearchListResponse,
} from "@/lib/api";
import type { StockSearchResult } from "@/types";
import {
  buildPreviewResponse, PREVIEW_RECENT_EVENTS, RESEARCH_LIST_PREVIEW_ITEMS,
  RESEARCH_LIST_PREVIEW_NOTICE, type PreviewResearchItem,
} from "@/features/research-list/preview-data";
import { isResearchPreviewEnabled } from "@/lib/researchPreviewMode";

const PAGE_SIZE = 20;
const NON_PRODUCTION_ENVIRONMENTS = new Set(["isolated_acceptance", "development", "test"]);

const TABS = [
  ["all", "全部"], ["system_candidate", "系统候选"], ["user_added", "我的研究"],
  ["risk_change", "风险变化"], ["pending_review", "待复盘"], ["completed", "已完成"],
] as const;

const SOURCE_LABELS: Record<string, string> = {
  system_candidate: "系统候选", user_added: "手工添加", risk_change: "风险变化", historical_candidate: "历史候选",
};
const SOURCE_COLORS: Record<string, string> = {
  system_candidate: "border-violet-100 bg-violet-50 text-violet-700",
  user_added: "border-emerald-100 bg-emerald-50 text-emerald-700",
  risk_change: "border-orange-100 bg-orange-50 text-orange-700",
  historical_candidate: "border-slate-200 bg-slate-50 text-slate-600",
  mixed: "border-sky-100 bg-sky-50 text-sky-700",
};
const STATUS_LABELS: Record<string, string> = {
  priority_research: "优先研究", observe: "持续观察", risk_review: "风险复核",
  pending_review: "待复盘", completed: "已完成", in_progress: "研究中",
};
const STATUS_COLORS: Record<string, string> = {
  priority_research: "border-emerald-100 bg-emerald-50 text-emerald-700",
  observe: "border-sky-100 bg-sky-50 text-sky-700",
  risk_review: "border-rose-100 bg-rose-50 text-rose-700",
  pending_review: "border-amber-100 bg-amber-50 text-amber-700",
  completed: "border-slate-200 bg-slate-50 text-slate-600",
  in_progress: "border-violet-100 bg-violet-50 text-violet-700",
};

function formatDate(value: string | null | undefined) {
  if (!value) return "--";
  return value.slice(0, 10);
}
function percentage(value: number | null | undefined) {
  if (value === null || value === undefined) return "--";
  return `${value >= 0 ? "+" : ""}${(value * 100).toFixed(2)}%`;
}
function sourceLabel(item: ResearchItem) {
  const values = new Set(item.source_history || [item.source_type]);
  return values.has("system_candidate") && values.has("user_added")
    ? "系统候选＋手工研究"
    : SOURCE_LABELS[item.source_type] || item.source_type;
}
function sourceColor(item: ResearchItem) {
  const values = new Set(item.source_history || [item.source_type]);
  return values.has("system_candidate") && values.has("user_added") ? SOURCE_COLORS.mixed : SOURCE_COLORS[item.source_type] || SOURCE_COLORS.historical_candidate;
}
function itemSector(item: ResearchItem) {
  return item.sector || "--";
}
function itemDataDate(item: ResearchItem) {
  return formatDate(item.added_at);
}
function isSystemCandidate(item: ResearchItem) {
  return (item.source_history || [item.source_type]).includes("system_candidate");
}
function reasonNeedsSupplement(reason: string | null | undefined) {
  const value = reason?.trim();
  if (!value) return true;
  const invalidReasons = new Set(["1", "看看", "上涨", "下跌", "医药", "这个是风华", "现在在下跌"]);
  return value.length < 2 || invalidReasons.has(value);
}
function nextOpenScenario(item: ResearchItem) {
  if (!isSystemCandidate(item)) return <span className="text-xs leading-5 text-slate-400">未关联系统候选规则<br />不提供候选历史统计</span>;
  const snapshot = item.scenario_snapshot;
  if (!snapshot) return <span className="text-xs text-slate-400">候选历史参考暂不可用</span>;
  if (snapshot.sample_size < 30) return <span className="text-xs text-amber-600">历史样本不足</span>;
  return <div className="whitespace-nowrap text-[11px] leading-5 text-slate-600">
    <div><span className="font-semibold text-primary-600">中位数 {percentage(snapshot.p50)}</span><span className="text-slate-400"> · 正收益样本 {snapshot.positive_ratio == null ? "--" : `${Math.round(snapshot.positive_ratio * 100)}%`}</span></div>
    <div className="text-slate-400">区间 {percentage(snapshot.p20)} ～ {percentage(snapshot.p80)} · 样本 {snapshot.sample_size}</div>
  </div>;
}
function outcomeProgress(item: ResearchItem) {
  if (item.tracking_status === "not_tracking") return <span className="text-xs text-slate-500">尚未开始结果跟踪</span>;
  if (!item.outcome_progress?.length) return <span className="text-xs text-slate-400">结果状态暂不可用</span>;
  const map = new Map((item.outcome_progress || []).map((entry) => [entry.horizon, entry.status]));
  const steps: Array<[string, string]> = [["次日", "next_open"], ["T+3", "t3"], ["T+5", "t5"], ["T+10", "t10"]];
  return <div className="flex flex-wrap gap-x-2 gap-y-1 text-[11px] whitespace-nowrap">
    {steps.map(([label, key]) => {
      const state = map.get(key) || "pending";
      const available = state === "available";
      const notMatured = state === "not_matured" || state === "waiting";
      const unavailable = state === "unavailable" || state === "data_missing";
      return <span key={key} className={cn("inline-flex items-center gap-1", available ? "text-emerald-600" : unavailable ? "text-rose-500" : notMatured ? "text-slate-500" : "text-amber-600")}>
        <span className={cn("h-1.5 w-1.5 rounded-full", available ? "bg-emerald-500" : unavailable ? "bg-rose-400" : notMatured ? "bg-slate-300" : "bg-amber-400")} />
        {label}{available ? "已回填" : unavailable ? "数据待补" : notMatured ? "尚未到期" : "待回填"}
      </span>;
    })}
  </div>;
}

interface AddDrawerProps {
  open: boolean;
  preview: boolean;
  existingSymbols: Set<string>;
  onClose: () => void;
  onAdded: (item?: ResearchItem) => void;
}
function AddDrawer({ open, preview, existingSymbols, onClose, onAdded }: AddDrawerProps) {
  const [keyword, setKeyword] = useState("");
  const [results, setResults] = useState<StockSearchResult[]>([]);
  const [selected, setSelected] = useState<StockSearchResult | null>(null);
  const [reason, setReason] = useState("");
  const [horizon, setHorizon] = useState("5");
  const [note, setNote] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const requestRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (!open) return;
    setKeyword(""); setResults([]); setSelected(null); setReason(""); setHorizon("5"); setNote(""); setSearchError(null); setSubmitError(null);
  }, [open]);
  useEffect(() => {
    if (!keyword.trim()) { setResults([]); setSearchError(null); return; }
    if (requestRef.current) clearTimeout(requestRef.current);
    requestRef.current = setTimeout(async () => {
      setSearchError(null);
      if (preview) {
        const local = RESEARCH_LIST_PREVIEW_ITEMS.filter((item) => `${item.symbol}${item.stock_name}`.includes(keyword.trim()))
          .map((item) => ({ symbol: item.symbol, name: item.stock_name || item.symbol, industry: item.sector } as StockSearchResult));
        setResults(local);
        const normalized = keyword.trim().toLowerCase();
        const exact = local.length === 1 && [local[0].symbol, local[0].name].some((value) => value.toLowerCase() === normalized) ? local[0] : null;
        if (exact && !existingSymbols.has(exact.symbol)) setSelected(exact);
        return;
      }
      try {
        const rows = (await searchStocks(keyword.trim())).slice(0, 20);
        setResults(rows);
        const normalized = keyword.trim().toLowerCase();
        const exact = rows.length === 1 && [rows[0].symbol, rows[0].name].some((value) => value.toLowerCase() === normalized) ? rows[0] : null;
        if (exact && !existingSymbols.has(exact.symbol)) setSelected(exact);
      } catch (error) {
        setResults([]);
        setSearchError(error instanceof Error ? error.message : "A股搜索失败，请稍后重试");
      }
    }, 220);
    return () => { if (requestRef.current) clearTimeout(requestRef.current); };
  }, [existingSymbols, keyword, preview]);

  const submit = async () => {
    if (!selected || !reason.trim()) { setSubmitError(!selected ? "请先点击一条A股搜索结果完成选择。" : "请填写加入原因。"); return; }
    setSubmitError(null);
    setSubmitting(true);
    try {
      if (preview) {
        onAdded({
          id: -Date.now(), user_id: -1, symbol: selected.symbol, stock_name: selected.name, source_type: "user_added",
          source_history: ["user_added"], candidate_batch_id: null, candidate_item_id: null, added_reason: reason.trim(),
          research_status: "observe", planned_horizon: horizon, user_note: note || null, strategy_version: null, signal_date: null,
          scenario_snapshot: null, outcome_progress: [], tracking_status: "not_tracking", tracking_record_id: null,
          added_at: new Date().toISOString(), updated_at: new Date().toISOString(),
        });
        showToast("success", "预览操作已加入本次页面会话，不写入正式数据。");
      } else {
        const result = await addResearchItem({ symbol: selected.symbol, stock_name: selected.name, source_type: "user_added", added_reason: reason.trim(), planned_horizon: horizon, user_note: note || undefined });
        onAdded(); showToast(result.duplicate ? "info" : "success", result.message || (result.duplicate ? "该股票已在研究清单中" : "已添加到研究清单"));
      }
      onClose();
    } catch (error) {
      const message = error instanceof Error ? error.message : "添加失败，请稍后重试";
      setSubmitError(message);
      showToast("error", message);
    }
    finally { setSubmitting(false); }
  };
  if (!open) return null;
  return <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label="添加研究标的">
    <button aria-label="关闭抽屉" className="absolute inset-0 cursor-default bg-slate-950/25" onClick={onClose} />
    <section className="relative flex h-full w-full max-w-md flex-col bg-white shadow-2xl">
      <header className="flex items-center justify-between border-b border-slate-100 px-5 py-4"><h2 className="font-semibold text-slate-900">添加研究标的</h2><button onClick={onClose} className="rounded-lg p-1 text-slate-400 hover:bg-slate-100"><X className="h-5 w-5" /></button></header>
      {preview && <p className="mx-5 mt-4 rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-700">预览操作不会写入正式数据库。</p>}
      <div className="flex-1 space-y-4 overflow-y-auto p-5">
        <label className="block text-sm font-medium text-slate-700">A股搜索<input value={keyword} onChange={(event) => { setKeyword(event.target.value); setSelected(null); setSubmitError(null); }} placeholder="股票名称或代码" className="mt-1.5 w-full rounded-lg border border-slate-200 px-3 py-2.5 text-sm outline-none focus:border-primary-400" /></label>
        {searchError ? <p role="alert" className="-mt-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">{searchError}</p> : null}
        {results.length > 0 && <div className="-mt-2 overflow-hidden rounded-lg border border-slate-200" aria-label="A股搜索结果">{results.map((item) => { const exists = existingSymbols.has(item.symbol); const active = selected?.symbol === item.symbol; return <button key={item.symbol} type="button" disabled={exists} aria-pressed={active} onClick={() => { setSelected(item); setKeyword(`${item.name} ${item.symbol}`); setResults([]); setSubmitError(null); }} className={cn("flex w-full items-center justify-between px-3 py-2.5 text-left text-sm hover:bg-primary-50 disabled:cursor-not-allowed disabled:bg-slate-50 disabled:text-slate-400", active && "bg-primary-50 text-primary-800")}><span><b>{item.name}</b><span className="ml-2 font-mono text-slate-500">{item.symbol}</span></span><span className="text-xs text-slate-400">{exists ? "已在研究清单" : active ? "已选择" : `${item.industry || "A股"} · 点击选择`}</span></button>; })}</div>}
        {selected ? <div className="rounded-lg border border-primary-200 bg-primary-50 px-3 py-2 text-sm text-primary-700" data-testid="selected-stock">已选择：<b>{selected.name}</b>（{selected.symbol}）</div> : keyword.trim() && !searchError ? <p className="text-xs text-amber-700">请点击搜索结果完成选择；只有输入名称不会提交。</p> : <p className="text-xs text-slate-500">输入A股名称或6位代码，并从结果中选择一只股票。</p>}
        <label className="block text-sm font-medium text-slate-700">加入原因<textarea value={reason} onChange={(event) => { setReason(event.target.value); setSubmitError(null); }} rows={3} placeholder="例如：关注海外收入增长能否持续，等待下一次经营数据验证" className="mt-1.5 w-full rounded-lg border border-slate-200 px-3 py-2 text-sm outline-none focus:border-primary-400" /></label>
        <label className="block text-sm font-medium text-slate-700">计划周期<select value={horizon} onChange={(event) => setHorizon(event.target.value)} className="mt-1.5 w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"><option value="3">T+3</option><option value="5">T+5</option><option value="10">T+10</option></select></label>
        <label className="block text-sm font-medium text-slate-700">用户备注<textarea value={note} onChange={(event) => setNote(event.target.value)} rows={2} className="mt-1.5 w-full rounded-lg border border-slate-200 px-3 py-2 text-sm outline-none focus:border-primary-400" /></label>
      </div>
      <footer className="border-t border-slate-100 p-5">{submitError ? <p role="alert" className="mb-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs leading-5 text-rose-700">添加未完成：{submitError}</p> : null}<div className="flex gap-3"><button type="button" onClick={onClose} className="flex-1 rounded-lg border border-slate-200 py-2.5 text-sm">取消</button><button type="button" disabled={submitting || !selected || !reason.trim()} onClick={() => void submit()} className="flex-1 rounded-lg bg-primary-500 py-2.5 text-sm font-medium text-white disabled:cursor-not-allowed disabled:opacity-50">{submitting ? "正在添加…" : !selected ? "请先选择股票" : !reason.trim() ? "请填写加入原因" : "确认添加"}</button></div></footer>
    </section>
  </div>;
}

export default function ResearchListPage() {
  const params = useSearchParams();
  const router = useRouter();
  const [apiData, setApiData] = useState<ResearchListResponse | null>(null);
  const [previewItems, setPreviewItems] = useState<ResearchItem[]>(RESEARCH_LIST_PREVIEW_ITEMS);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState("all");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [filterOpen, setFilterOpen] = useState(false);
  const [batchOpen, setBatchOpen] = useState(false);
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
  const [dataExplanationOpen, setDataExplanationOpen] = useState(false);
  const [recentEvents, setRecentEvents] = useState<Array<{ id: number; event_type: string; symbol: string; stock_name: string | null; description: string | null; created_at: string; actor_type: string }>>([]);
  const [noticeVisible, setNoticeVisible] = useState(true);
  const appEnv = process.env.NEXT_PUBLIC_APP_ENV || "production";
  const previewAllowed = NON_PRODUCTION_ENVIRONMENTS.has(appEnv);
  const forcedPreview = isResearchPreviewEnabled(appEnv, params.get("preview"));
  const usePreview = previewAllowed && forcedPreview;

  const load = useCallback(async () => {
    setLoading(true); setFailed(null);
    try {
      const [listResult, eventsResult] = await Promise.allSettled([getResearchList({ page: 1, page_size: PAGE_SIZE }), getResearchEvents()]);
      if (listResult.status === "rejected") throw listResult.reason;
      setApiData(listResult.value);
      setRecentEvents(eventsResult.status === "fulfilled" ? eventsResult.value.items || [] : []);
    }
    catch (error) { setFailed(error instanceof Error ? error.message : "研究清单加载失败"); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { void load(); }, [load]);
  useResourceAutoRefresh(() => { void load(); }, { disabled: usePreview, resources: ["market-data", "research-list", "tracking"] });

  const mode = usePreview ? "preview" : failed ? "failed" : apiData?.items.length ? "real" : "empty";
  const resolvedData = useMemo(() => usePreview ? buildPreviewResponse(previewItems) : apiData, [apiData, previewItems, usePreview]);
  const stats = resolvedData?.stats;
  const items = useMemo(() => (resolvedData?.items || []).filter((item) => {
    const sources = item.source_history || [item.source_type];
    if (activeTab === "system_candidate") return sources.includes("system_candidate");
    if (activeTab === "user_added") return sources.includes("user_added") && !sources.includes("system_candidate");
    if (activeTab === "risk_change") return sources.includes("risk_change");
    if (activeTab === "pending_review" || activeTab === "completed") return item.research_status === activeTab;
    return true;
  }), [activeTab, resolvedData]);

  const mutatePreviewStatus = (id: number, status: string) => setPreviewItems((current) => current.map((item) => item.id === id ? { ...item, research_status: status, updated_at: new Date().toISOString() } : item));
  const archive = async (item: ResearchItem) => {
    if (mode === "preview") { setPreviewItems((current) => current.filter((entry) => entry.id !== item.id)); showToast("success", "预览研究项已从本次会话移除。"); return; }
    try { await deleteResearchItem(item.id); await load(); showToast("success", "研究标的已归档"); } catch (error) { showToast("error", error instanceof Error ? error.message : "归档失败"); }
  };
  const markComplete = async (item: ResearchItem) => {
    if (mode === "preview") { mutatePreviewStatus(item.id, "completed"); showToast("success", "预览状态已更新，不写入正式数据。"); return; }
    try { await updateResearchItem(item.id, { research_status: "completed" }); await load(); showToast("success", "已标记为完成"); } catch (error) { showToast("error", error instanceof Error ? error.message : "更新失败"); }
  };
  const generateSummary = async (item: ResearchItem) => {
    if (mode === "preview") { showToast("info", "预览模式不写入正式报告。"); return; }
    try {
      if (item.candidate_item_id) {
        const report = await createCandidateItemReport(item.candidate_item_id);
        showToast("success", "研究摘要已生成");
        router.push(`/reports/${report.report_id}`);
      } else {
        await generateReport({ report_type: "stock", stock_symbol: item.symbol, style: "research_summary" });
        showToast("success", "个股研究摘要已生成");
        router.push("/reports");
      }
    } catch (error) { showToast("error", error instanceof Error ? error.message : "摘要生成失败"); }
  };
  const addTracking = async (item: ResearchItem) => {
    if (mode === "preview") { showToast("info", "预览模式不写入正式跟踪记录。"); return; }
    try {
      await createTrackingRecord({
        symbol: item.symbol, stock_name: item.stock_name || undefined, tracking_type: "watch",
        research_item_id: item.id, candidate_batch_id: item.candidate_batch_id || undefined,
        candidate_item_id: item.candidate_item_id || undefined,
        planned_entry_condition: item.added_reason || undefined,
      });
      await load();
      showToast("success", "已加入服务端跟踪");
    } catch (error) { showToast("error", error instanceof Error ? error.message : "加入跟踪失败"); }
  };
  const toggleSelected = (id: number) => setSelectedIds((current) => { const next = new Set(current); if (next.has(id)) next.delete(id); else next.add(id); return next; });
  const runBatch = async (action: "complete" | "archive") => {
    const selected = items.filter((item) => selectedIds.has(item.id));
    if (!selected.length) { showToast("info", "请先选择研究项"); return; }
    if (mode === "preview") {
      if (action === "complete") selected.forEach((item) => mutatePreviewStatus(item.id, "completed"));
      else setPreviewItems((current) => current.filter((item) => !selectedIds.has(item.id)));
      setSelectedIds(new Set());
      showToast("success", "预览选择已更新，不写入正式数据");
      return;
    }
    try {
      await Promise.all(selected.map((item) => action === "complete" ? updateResearchItem(item.id, { research_status: "completed" }) : deleteResearchItem(item.id)));
      setSelectedIds(new Set());
      await load();
      showToast("success", action === "complete" ? "所选研究项已标记完成" : "所选研究项已归档");
    } catch (error) { showToast("error", error instanceof Error ? error.message : "批量操作失败"); }
  };
  const tabCount = (key: string) => key === "all" ? stats?.total : key === "system_candidate" ? stats?.system_candidate : key === "user_added" ? stats?.user_added : key === "risk_change" ? stats?.risk_change : key === "pending_review" ? stats?.pending_review : stats?.completed;

  return <PageShell title="我的关注" subtitle="管理值得继续研究的A股公司，补充自己的观察理由，并决定是否开始持续陪伴。" onRefresh={() => void load()} refreshing={loading} searchPlaceholder="搜索A股公司、行业或代码" aShareSearchOnly>
    {mode === "preview" && <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800" data-testid="research-preview-banner">{RESEARCH_LIST_PREVIEW_NOTICE}</div>}
    <section className="flex flex-wrap items-center rounded-xl border border-slate-200 bg-white px-2 py-2 shadow-sm">
      {([
        ["研究日期", resolvedData?.research_date || "--", ClipboardList], ["数据截止", resolvedData?.data_as_of || "--", BarChart3],
        ["研究标的", `${stats?.total ?? "--"}只`, ClipboardList], ["待复盘", `${stats?.pending_review ?? "--"}只`, ListChecks],
        ["系统候选", `${stats?.system_candidate ?? "--"}只`, CheckCircle2], ["手工添加", `${stats?.user_added ?? "--"}只`, Plus],
      ] as Array<[string, string, LucideIcon]>).map(([label, value, ChartIcon]) => <div key={label} className="flex min-w-[140px] flex-1 items-center gap-2 border-r border-slate-100 px-3 py-1.5 last:border-r-0"><span className="rounded-lg bg-primary-50 p-1.5"><ChartIcon className="h-4 w-4 text-primary-600" /></span><span><span className="block text-[11px] text-slate-500">{label}</span><b className="text-sm text-slate-800">{value}</b></span></div>)}
      <button onClick={() => setDataExplanationOpen((value) => !value)} className="px-3 text-xs text-primary-600 hover:underline">查看数据说明</button>
    </section>
    {dataExplanationOpen ? <section className="rounded-lg border border-slate-200 bg-white px-4 py-3 text-xs leading-6 text-slate-600"><b className="text-slate-800">数据口径：</b>只有系统候选来源的研究项展示候选批次历史参考。手工添加仅用于个人研究，不自动开始结果跟踪，也不计入系统策略绩效。缺失结果不会以零值补齐。</section> : null}

    <section className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
      <nav className="flex max-w-full items-center gap-1 overflow-x-auto rounded-xl bg-slate-100 p-1" aria-label="研究项分类">
        {TABS.map(([key, label]) => <button key={key} onClick={() => setActiveTab(key)} className={cn("whitespace-nowrap rounded-lg px-3 py-2 text-sm transition", activeTab === key ? "bg-white font-medium text-primary-700 shadow-sm" : "text-slate-600 hover:text-slate-900")}>{label}<span className="ml-1.5 text-xs opacity-70">{tabCount(key) ?? "--"}</span></button>)}
      </nav>
      <div className="flex flex-wrap gap-2">
        <button onClick={() => setDrawerOpen(true)} className="inline-flex items-center gap-1.5 rounded-lg bg-primary-500 px-4 py-2.5 text-sm font-medium text-white shadow-sm hover:bg-primary-600"><Plus className="h-4 w-4" />添加研究标的</button>
        <button onClick={() => setBatchOpen((value) => !value)} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-sm text-slate-700 hover:border-primary-200"><ListChecks className="h-4 w-4 text-primary-600" />批量管理</button>
        <button onClick={() => setFilterOpen((value) => !value)} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-sm text-slate-700 hover:border-primary-200"><Filter className="h-4 w-4 text-primary-600" />筛选说明</button>
      </div>
    </section>
    {(batchOpen || filterOpen) && <div className="flex flex-wrap items-center gap-3 rounded-lg border border-primary-100 bg-primary-50/50 px-4 py-3 text-sm text-slate-700">{batchOpen ? <><span>已选择 {selectedIds.size} 项</span><button disabled={!selectedIds.size} onClick={() => void runBatch("complete")} className="rounded-md bg-white px-3 py-1.5 text-primary-700 disabled:opacity-40">标记完成</button><button disabled={!selectedIds.size} onClick={() => void runBatch("archive")} className="rounded-md bg-white px-3 py-1.5 text-rose-600 disabled:opacity-40">归档所选</button></> : <span>可使用上方来源与研究状态页签筛选，筛选结果不会改变服务端数据。</span>}<button onClick={() => { setBatchOpen(false); setFilterOpen(false); setSelectedIds(new Set()); }} className="ml-auto text-primary-600 hover:underline">收起</button></div>}
    {noticeVisible && <div className="flex items-center gap-2 rounded-lg border border-violet-100 bg-violet-50 px-3 py-2 text-xs text-violet-700"><Eye className="h-4 w-4 shrink-0" />手工添加的标的不提供系统候选历史统计，也不会自动开始结果跟踪。<button onClick={() => setNoticeVisible(false)} className="ml-auto" aria-label="关闭规则提示"><X className="h-4 w-4" /></button></div>}

    <GlassCard className="overflow-hidden p-0">
      {loading ? <div className="p-4"><SkeletonTable rows={6} cols={9} /></div> : mode === "failed" ? <div className="px-6 py-14 text-center"><ShieldAlert className="mx-auto h-9 w-9 text-rose-400" /><p className="mt-3 text-sm text-slate-700">研究清单加载失败，暂时无法判断是否存在研究项。</p><button onClick={() => void load()} className="mt-4 rounded-lg bg-primary-500 px-4 py-2 text-sm text-white">重新加载</button></div> : items.length === 0 ? <div className="px-6 py-14 text-center"><ClipboardList className="mx-auto h-10 w-10 text-slate-300" /><p className="mt-3 text-sm text-slate-600">当前筛选条件下没有研究标的。</p><div className="mt-4 flex justify-center gap-3"><Link href="/candidates" className="rounded-lg border border-primary-200 px-4 py-2 text-sm text-primary-700">前往今日候选</Link><button onClick={() => setDrawerOpen(true)} className="rounded-lg bg-primary-500 px-4 py-2 text-sm text-white">添加研究标的</button></div></div> : <>
        <div className="overflow-x-auto"><table className="min-w-[1120px] w-full text-sm"><thead><tr className="border-b border-slate-100 bg-slate-50/70 text-left text-[11px] font-medium text-slate-500">{batchOpen ? <th className="px-3 py-3"><input aria-label="选择全部研究项" type="checkbox" checked={items.length > 0 && items.every((item) => selectedIds.has(item.id))} onChange={(event) => setSelectedIds(event.target.checked ? new Set(items.map((item) => item.id)) : new Set())} /></th> : null}<th className="px-3 py-3">公司</th><th className="px-3 py-3">所属行业</th><th className="px-3 py-3">来源</th><th className="px-3 py-3">我的关注理由</th><th className="px-3 py-3">研究准备</th><th className="px-3 py-3">来源背景</th><th className="px-3 py-3">陪伴状态</th><th className="px-3 py-3">最近更新</th><th className="px-3 py-3 text-right">下一步</th></tr></thead><tbody>
          {items.map((item) => <tr key={item.id} className="border-b border-slate-100 align-top hover:bg-slate-50/70">{batchOpen ? <td className="px-3 py-3"><input aria-label={`选择${item.stock_name || item.symbol}`} type="checkbox" checked={selectedIds.has(item.id)} onChange={() => toggleSelected(item.id)} /></td> : null}<td className="px-3 py-3"><Link href={`/stocks/${item.symbol}`} className="font-semibold text-slate-800 hover:text-primary-600">{item.stock_name || item.symbol}</Link><div className="mt-0.5 font-mono text-xs text-slate-400">{item.symbol}</div></td><td className="px-3 py-3 text-xs text-slate-600">{itemSector(item)}</td><td className="px-3 py-3"><span className={cn("inline-flex rounded-full border px-2 py-0.5 text-[11px] font-medium", sourceColor(item))}>{sourceLabel(item)}</span></td><td className="max-w-[190px] px-3 py-3 text-xs leading-5 text-slate-600"><span title={item.added_reason || ""} className="line-clamp-2">{item.added_reason || "未填写"}</span>{reasonNeedsSupplement(item.added_reason) ? <span className="mt-1 block text-[11px] text-amber-600">观察计划待补充</span> : null}</td><td className="px-3 py-3"><span className={cn("inline-flex whitespace-nowrap rounded-full border px-2 py-0.5 text-[11px] font-medium", STATUS_COLORS[item.research_status] || STATUS_COLORS.in_progress)}>{STATUS_LABELS[item.research_status] || item.research_status}</span>{reasonNeedsSupplement(item.added_reason) ? <span className="mt-1 block whitespace-nowrap text-[11px] text-slate-400">先补充有效关注理由</span> : null}</td><td className="px-3 py-3 text-xs text-slate-500">{item.source_type === "system_candidate" ? "来自可追溯研究线索" : "用户手动关注，不提供候选统计"}</td><td className="px-3 py-3 text-xs text-slate-600">{item.tracking_status !== "not_tracking" ? "正在陪伴" : "尚未开始"}</td><td className="px-3 py-3 whitespace-nowrap text-xs text-slate-500">{itemDataDate(item)}</td><td className="px-3 py-3"><div className="flex items-center justify-end gap-1 whitespace-nowrap"><Link href={`/assistant?symbol=${item.symbol}`} className="rounded-md px-1.5 py-1 text-xs text-primary-600 hover:bg-primary-50">聊聊这只股票</Link><details className="relative"><summary className="list-none cursor-pointer rounded-md p-1 text-slate-400 hover:bg-slate-100"><MoreHorizontal className="h-4 w-4" /></summary><div className="absolute right-0 z-10 mt-1 w-36 rounded-lg border border-slate-200 bg-white py-1 shadow-lg"><Link href={`/memories?symbol=${item.symbol}`} className="block w-full px-3 py-2 text-left text-xs hover:bg-slate-50">记录观察计划</Link><button disabled={item.tracking_status !== "not_tracking"} onClick={() => void addTracking(item)} className="block w-full px-3 py-2 text-left text-xs hover:bg-slate-50 disabled:text-slate-400">{item.tracking_status !== "not_tracking" ? "已开始陪伴" : "开始陪伴"}</button>{item.research_status !== "completed" && <button onClick={() => void markComplete(item)} className="block w-full px-3 py-2 text-left text-xs hover:bg-slate-50">标记完成</button>}<button onClick={() => void archive(item)} className="block w-full px-3 py-2 text-left text-xs text-rose-600 hover:bg-rose-50">归档</button></div></details></div></td></tr>)}
        </tbody></table></div>
      </>}
    </GlassCard>

    <section className="grid gap-4 lg:grid-cols-2"><GlassCard className="p-4"><div className="mb-3 flex items-center justify-between"><h2 className="flex items-center gap-2 text-sm font-semibold text-slate-800"><BarChart3 className="h-4 w-4 text-primary-600" />最近变更</h2><button onClick={() => void load()} className="text-xs text-primary-600 hover:underline">刷新事件</button></div><div className="space-y-3">{mode === "preview" ? PREVIEW_RECENT_EVENTS.map((event) => <div key={`${event.time}-${event.stock}`} className="grid grid-cols-[42px_68px_1fr_40px] gap-2 text-xs"><span className="text-slate-400">{event.time}</span><span className="rounded bg-primary-50 px-1.5 py-0.5 text-center text-primary-700">{event.type}</span><span><b className="text-slate-700">{event.stock}</b><span className="ml-1 text-slate-500">{event.description}</span></span><span className="text-right text-slate-400">{event.actor}</span></div>) : recentEvents.slice(0, 6).map((event) => <div key={event.id} className="grid grid-cols-[72px_1fr] gap-2 text-xs"><span className="text-slate-400">{event.created_at.slice(5, 16).replace("T", " ")}</span><span><b className="text-slate-700">{event.stock_name || event.symbol}</b><span className="ml-1 text-slate-500">{event.description || "研究项状态已更新"}</span></span></div>)}{mode !== "preview" && recentEvents.length === 0 ? <p className="py-4 text-center text-xs text-slate-400">当前用户暂无研究项变更事件。</p> : null}</div></GlassCard>
      <GlassCard className="p-4"><h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-800"><FileText className="h-4 w-4 text-primary-600" />研究规则说明</h2><ul className="space-y-2 text-xs leading-5 text-slate-600"><li>• 系统候选来自用户主动加入的正式今日候选。</li><li>• 手工添加标的不提供系统候选历史统计，也不计入策略绩效。</li><li>• 系统候选历史参考沿用加入时的候选批次口径。</li><li>• 只有开始结果跟踪后，页面才展示对应的到期与回填状态。</li></ul><p className="mt-3 border-t border-slate-100 pt-3 text-xs text-slate-400">本页面仅用于研究管理，不构成投资建议。</p></GlassCard></section>
    <AddDrawer open={drawerOpen} preview={mode === "preview"} existingSymbols={new Set((resolvedData?.items || []).map((item) => item.symbol))} onClose={() => setDrawerOpen(false)} onAdded={(item) => { if (item) setPreviewItems((current) => [item, ...current]); else void load(); }} />
  </PageShell>;
}
