"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { AlertTriangle, CheckCircle2, ClipboardList, Eye, Loader2, Plus, RefreshCw, Search, ShieldAlert, X } from "lucide-react";

import PageShell from "@/components/layout/PageShell";
import { showToast } from "@/components/ui/Toast";
import { actOnTrackingRisk, backfillOutcomes, completeTrackingRecord, createTrackingRecord, createTrackingReview, deleteTrackingRecord, getTrackingDetail, getTrackingList, getTrackingRisks, type TrackingDetailResponse, type TrackingRecord, type TrackingRisk } from "@/lib/api";
import { PREVIEW_EVENTS, PREVIEW_REVIEWS, PREVIEW_RISKS, TRACKING_PREVIEW_ITEMS, type OutcomeState, type PreviewTrackingItem } from "@/features/tracking/preview-data";
import { useResourceAutoRefresh } from "@/lib/useResourceAutoRefresh";

type TabKey = "overview" | "system" | "manual" | "simulated" | "pending-review" | "reviews" | "risks";
const TABS: Array<{ key: TabKey; label: string }> = [
  { key: "overview", label: "跟踪总览" }, { key: "system", label: "系统候选" }, { key: "manual", label: "手动关注" },
  { key: "simulated", label: "模拟持仓" }, { key: "pending-review", label: "待复盘" }, { key: "reviews", label: "复盘记录" }, { key: "risks", label: "风险提醒" },
];
const PREVIEW_ALLOWED = ["development", "test", "isolated_acceptance"];

function outcomeLabel(value: OutcomeState) {
  return value === "completed" ? "已回填" : value === "pending" ? "待回填" : value === "limited" ? "数据受限" : "尚未到期";
}
function outcomeClass(value: OutcomeState) {
  return value === "completed" ? "bg-emerald-50 text-emerald-700 border-emerald-200" : value === "pending" ? "bg-amber-50 text-amber-700 border-amber-200" : value === "limited" ? "bg-slate-100 text-slate-600 border-slate-200" : "bg-slate-50 text-slate-500 border-slate-200";
}
function sourceLabel(value: PreviewTrackingItem["source"]) { return value === "system" ? "系统候选" : "手动关注"; }
function statusClass(value: PreviewTrackingItem["status"]) {
  if (value === "风险复核") return "bg-rose-50 text-rose-700 border-rose-200";
  if (value === "待复盘") return "bg-amber-50 text-amber-700 border-amber-200";
  if (value === "已完成") return "bg-emerald-50 text-emerald-700 border-emerald-200";
  if (value === "模拟持仓") return "bg-violet-50 text-violet-700 border-violet-200";
  return "bg-blue-50 text-blue-700 border-blue-200";
}
function inferOutcome(value: string | null | undefined): OutcomeState {
  return value === "positive" || value === "negative" || value === "neutral" || value === "flat" || value === "available" ? "completed" : value === "pending" || value === "pending_backfill" ? "pending" : value === "data_unavailable" || value === "unavailable" ? "limited" : "not_due";
}
function normalise(record: TrackingRecord): PreviewTrackingItem {
  const review = record.review_status === "reviewed" ? "已保存复盘结论" : undefined;
  const status: PreviewTrackingItem["status"] = record.review_status === "pending_review" ? "待复盘" : record.lifecycle_status === "completed" || record.lifecycle_status === "archived" || record.review_status === "reviewed" ? "已完成" : record.tracking_type === "simulated_position" ? "模拟持仓" : "观察中";
  return { id: record.id, symbol: record.symbol, stockName: record.stock_name || record.symbol, sector: record.sector || "暂未提供", source: record.candidate_batch_id ? "system" : "manual", mode: record.tracking_type === "simulated_position" ? "simulated" : "watch", candidateDate: record.candidate_research_date || record.created_at?.slice(0, 10), batchId: record.candidate_batch_id || undefined, reason: record.planned_entry_condition || record.candidate_reasons?.join("；") || "加入时未记录研究理由。", status, nextOpen: inferOutcome(record.next_open_outcome_status), t3: inferOutcome(record.t3_outcome_status), t5: inferOutcome(record.t5_outcome_status), t10: inferOutcome(record.t10_outcome_status), entryPrice: record.actual_entry_price || undefined, currentPrice: record.latest_price || undefined, holdingDays: undefined, review, updatedAt: record.updated_at?.slice(0, 16) || "暂无更新", lifecycle: record.lifecycle_status };
}

export default function TrackingPage() {
  const router = useRouter();
  const params = useSearchParams();
  const appEnv = process.env.NEXT_PUBLIC_APP_ENV || "production";
  const preview = params.get("preview") === "1" && PREVIEW_ALLOWED.includes(appEnv);
  const tab = (TABS.some((item) => item.key === params.get("tab")) ? params.get("tab") : "overview") as TabKey;
  const query = params.get("q") || "";
  const lifecycle = (["active", "completed", "archived"] as const).includes(params.get("status") as "active" | "completed" | "archived") ? params.get("status") as "active" | "completed" | "archived" : "active";
  const [formal, setFormal] = useState<PreviewTrackingItem[]>([]);
  const [previewItems, setPreviewItems] = useState(TRACKING_PREVIEW_ITEMS);
  const [loading, setLoading] = useState(!preview);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<PreviewTrackingItem | null>(null);
  const [addOpen, setAddOpen] = useState(false);
  const [reviewOpen, setReviewOpen] = useState<PreviewTrackingItem | null>(null);
  const [newSymbol, setNewSymbol] = useState("");
  const [newMode, setNewMode] = useState<"watch" | "simulated">("watch");
  const [newReason, setNewReason] = useState("");
  const [reviewText, setReviewText] = useState("");
  const [saving, setSaving] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [detail, setDetail] = useState<TrackingDetailResponse | null>(null);
  const [formalRisks, setFormalRisks] = useState<TrackingRisk[]>([]);

  const setUrl = (nextTab: TabKey, nextQuery = query) => {
    const next = new URLSearchParams(params.toString());
    next.set("tab", nextTab);
    if (nextQuery) next.set("q", nextQuery); else next.delete("q");
    router.replace("/tracking?" + next.toString());
  };

  const loadFormal = useCallback(async () => {
    if (preview) return;
    setLoading(true); setError(null);
    try { const [value, risks] = await Promise.all([getTrackingList({ status: lifecycle, page: 1, page_size: 100 }), getTrackingRisks("all")]); setFormal(value.items.map(normalise)); setFormalRisks(risks.items); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "跟踪记录加载失败"); }
    finally { setLoading(false); }
  }, [preview, lifecycle]);
  useEffect(() => { void loadFormal(); }, [loadFormal]);
  useResourceAutoRefresh(() => { void loadFormal(); }, { disabled: preview, intervalMs: 60_000 });

  const items = preview ? previewItems : formal;
  const filtered = useMemo(() => items.filter((item) => {
    const found = !query || [item.stockName, item.symbol, item.sector, item.reason].join(" ").toLowerCase().includes(query.toLowerCase());
    if (!found) return false;
    if (tab === "system") return item.source === "system";
    if (tab === "manual") return item.source === "manual";
    if (tab === "simulated") return item.mode === "simulated";
    if (tab === "pending-review") return item.status === "待复盘";
    if (tab === "reviews") return Boolean(item.review);
    if (tab === "risks") return Boolean(item.risk);
    return true;
  }), [items, query, tab]);
  const summary = useMemo(() => ({
    active: items.filter((item) => item.status !== "已完成").length,
    system: items.filter((item) => item.source === "system").length,
    manual: items.filter((item) => item.source === "manual").length,
    simulated: items.filter((item) => item.mode === "simulated").length,
    pending: items.filter((item) => item.status === "待复盘").length,
    risks: items.filter((item) => item.risk).length,
  }), [items]);
  const covered = items.filter((item) => [item.nextOpen, item.t3, item.t5, item.t10].includes("completed")).length;
  const reviewed = items.filter((item) => Boolean(item.review)).length;
  useEffect(() => {
    if (!filtered.length) { if (selected) setSelected(null); return; }
    if (!selected || !filtered.some((item) => item.id === selected.id)) setSelected(filtered[0]);
  }, [filtered, selected]);
  useEffect(() => {
    if (preview || !selected) { setDetail(null); return; }
    void getTrackingDetail(selected.id).then(setDetail).catch(() => setDetail(null));
  }, [preview, selected]);

  const syncOutcomes = async () => {
    if (preview) { setSyncing(true); window.setTimeout(() => { setSyncing(false); showToast("success", "预览结果已刷新；未写入正式跟踪数据。"); }, 500); return; }
    setSyncing(true);
    try { const result = await backfillOutcomes(); showToast("success", result.updated > 0 ? `已更新 ${result.updated} 条到期结果，其中 ${result.available} 条可用` : `结果已检查，当前没有新增到期结果（扫描 ${result.scanned} 条）`); await loadFormal(); }
    catch (cause) { showToast("error", cause instanceof Error ? cause.message : "结果同步失败"); }
    finally { setSyncing(false); }
  };
  const addTracking = async () => {
    if (!/^\d{6}$/.test(newSymbol)) { showToast("error", "请输入6位A股代码"); return; }
    setSaving(true);
    try {
      if (preview) {
        const item: PreviewTrackingItem = { id: Date.now(), symbol: newSymbol, stockName: "预览研究标的", sector: "待确认", source: "manual", mode: newMode, reason: newReason || "预览模式手动加入的研究标的。", status: newMode === "simulated" ? "模拟持仓" : "观察中", nextOpen: "not_due", t3: "not_due", t5: "not_due", t10: "not_due", updatedAt: "刚刚" };
        setPreviewItems((current) => [item, ...current]); showToast("success", "已加入预览跟踪；未写入正式数据库。");
      } else {
        await createTrackingRecord({ symbol: newSymbol, tracking_type: newMode === "simulated" ? "simulated_position" : "watch", planned_entry_condition: newReason || undefined });
        showToast("success", "已加入跟踪"); await loadFormal();
      }
      setAddOpen(false); setNewSymbol(""); setNewReason("");
    } catch (cause) { showToast("error", cause instanceof Error ? cause.message : "加入跟踪失败"); }
    finally { setSaving(false); }
  };
  const saveReview = async () => {
    if (!reviewOpen || !reviewText.trim()) { showToast("error", "请填写复盘结论"); return; }
    setSaving(true);
    try {
      if (preview) setPreviewItems((current) => current.map((item) => item.id === reviewOpen.id ? { ...item, status: "已完成", review: reviewText, updatedAt: "刚刚" } : item));
      else { const taskId = detail?.record.id === reviewOpen.id ? detail.review_tasks.find((task) => task.status === "pending")?.id : undefined; await createTrackingReview(reviewOpen.id, { task_id: taskId, conclusion: reviewText }); await loadFormal(); }
      showToast("success", "复盘结论已保存"); setReviewOpen(null); setReviewText("");
    } catch (cause) { showToast("error", cause instanceof Error ? cause.message : "保存复盘失败"); }
    finally { setSaving(false); }
  };
  const changeLifecycle = (value: "active" | "completed" | "archived") => {
    const next = new URLSearchParams(params.toString()); next.set("status", value); router.replace("/tracking?" + next.toString());
  };
  const finishTracking = async (item: PreviewTrackingItem) => {
    if (preview) { setPreviewItems((current) => current.map((row) => row.id === item.id ? { ...row, lifecycle: "completed", status: "已完成" } : row)); showToast("success", "预览跟踪已标记完成；未写入正式数据库。"); return; }
    try { await completeTrackingRecord(item.id); showToast("success", "跟踪已完成"); setSelected(null); await loadFormal(); } catch (cause) { showToast("error", cause instanceof Error ? cause.message : "完成跟踪失败"); }
  };
  const archiveTracking = async (item: PreviewTrackingItem) => {
    if (preview) { setPreviewItems((current) => current.filter((row) => row.id !== item.id)); showToast("success", "预览跟踪已归档；未写入正式数据库。"); setSelected(null); return; }
    try { await deleteTrackingRecord(item.id); showToast("success", "跟踪记录已归档"); setSelected(null); await loadFormal(); } catch (cause) { showToast("error", cause instanceof Error ? cause.message : "归档失败"); }
  };
  const handleRiskAction = async (riskId: number, action: "acknowledge" | "resolve" | "convert_to_review") => {
    if (preview) { showToast("success", "预览风险状态已更新；未写入正式数据库。"); return; }
    try { await actOnTrackingRisk(riskId, action); showToast("success", action === "convert_to_review" ? "已转为复盘任务" : action === "resolve" ? "风险已解决" : "风险已确认"); await loadFormal(); }
    catch (cause) { showToast("error", cause instanceof Error ? cause.message : "风险处理失败"); }
  };

  return <PageShell title="我的跟踪" subtitle="持续跟踪系统候选和手动关注标的，记录结果进度、风险变化与复盘结论。" hideSearch aShareSearchOnly actions={<div className="flex gap-2"><button onClick={() => setAddOpen(true)} className="btn-primary inline-flex items-center gap-1.5"><Plus className="h-4 w-4" />加入跟踪</button><button onClick={() => void syncOutcomes()} disabled={syncing} className="btn-secondary inline-flex items-center gap-1.5 disabled:opacity-60"><RefreshCw className={"h-4 w-4 " + (syncing ? "animate-spin" : "")} />{syncing ? "同步中" : "同步结果"}</button></div>}>
    {preview ? <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-2 text-xs text-amber-900"><b>预览模式</b>　当前数据仅用于页面结构与交互验收，不请求或写入正式跟踪数据。</div> : appEnv === "isolated_acceptance" ? <div className="rounded-lg border border-blue-200 bg-blue-50 px-4 py-2 text-xs text-blue-900"><b>隔离验收数据</b>　当前后端连接隔离数据库，样本名称和结果仅用于链路验收。</div> : null}
    <section className="grid grid-cols-2 divide-x divide-y divide-slate-100 overflow-hidden rounded-xl border border-slate-200 bg-white sm:grid-cols-3 lg:grid-cols-6">{[[ "跟踪标的", items.length, "去重后的活跃研究标的" ], [ "待复盘", summary.pending, "当前未完成的复盘任务" ], [ "已完成复盘", reviewed, "已保存研究结论" ], [ "结果覆盖", covered + " / " + items.length, "至少一个周期已回填" ], [ "持有5日中位数", "暂不可用", "尚无可计算样本" ], [ "持有10日中位数", "暂不可用", "尚无可计算样本" ]].map(([label, value, note]) => <div key={String(label)} className="p-3"><p className="text-xs text-slate-500">{label}</p><p className="mt-1 text-base font-bold text-slate-900">{value}</p><p className="mt-1 text-[11px] text-slate-400">{note}</p></div>)}</section>
    <div className="flex gap-1 overflow-x-auto border-b border-slate-200 pb-2">{TABS.map((item) => <button key={item.key} onClick={() => setUrl(item.key)} className={"shrink-0 rounded-lg px-3 py-2 text-sm font-semibold " + (tab === item.key ? "bg-primary-500 text-white" : "text-slate-600 hover:bg-white")}>{item.label}</button>)}</div>
    <div className="flex flex-wrap items-center justify-between gap-3"><div className="flex w-full flex-wrap gap-2 sm:w-auto"><label className="relative min-w-0 flex-1 sm:w-80"><Search className="absolute left-3 top-3 h-4 w-4 text-slate-400" /><input value={query} onChange={(event) => setUrl(tab, event.target.value)} placeholder="搜索已跟踪股票、行业或代码" className="h-10 w-full pl-9" /></label><select aria-label="跟踪生命周期" value={lifecycle} onChange={(event) => changeLifecycle(event.target.value as "active" | "completed" | "archived")} className="h-10"><option value="active">跟踪中</option><option value="completed">已完成</option><option value="archived">已归档</option></select></div>{tab === "manual" ? <p className="text-xs text-slate-500">手动关注仅用于个人研究，不计入系统候选策略统计。</p> : <p className="text-xs text-slate-500">最近同步：{preview ? "2026-07-15 10:32" : "以服务端更新时间为准"}</p>}</div>
    <p className="text-xs text-slate-500">跟踪结果基于最新可用数据逐步回填，仅用于研究记录，不构成投资建议。</p>
    {loading ? <div className="rounded-xl border border-slate-200 bg-white p-12 text-center text-sm text-slate-500"><Loader2 className="mx-auto mb-3 h-5 w-5 animate-spin" />正在读取真实跟踪记录…</div> : error ? <div className="rounded-xl border border-rose-200 bg-rose-50 p-5 text-sm text-rose-700">{error}<button onClick={() => void loadFormal()} className="ml-3 font-semibold underline">重试</button></div> : <TrackingContent tab={tab} items={filtered} allItems={items} preview={preview} formalRisks={formalRisks} onRiskAction={handleRiskAction} onSelect={setSelected} onReview={(item) => { setReviewOpen(item); setReviewText(item.review || ""); }} />}
    {selected ? <DetailDrawer item={selected} detail={detail} onComplete={() => void finishTracking(selected)} onArchive={() => void archiveTracking(selected)} onClose={() => setSelected(null)} /> : null}
    {addOpen ? <Modal title="加入跟踪" onClose={() => setAddOpen(false)}><div className="space-y-3"><label className="block text-sm">A股代码<input value={newSymbol} onChange={(event) => setNewSymbol(event.target.value.replace(/\D/g, "").slice(0, 6))} placeholder="例如 600519" className="mt-1 w-full" /></label><label className="block text-sm">跟踪方式<select value={newMode} onChange={(event) => setNewMode(event.target.value as "watch" | "simulated")} className="mt-1 w-full"><option value="watch">持续观察</option><option value="simulated">模拟持仓</option></select></label><label className="block text-sm">加入原因<textarea value={newReason} onChange={(event) => setNewReason(event.target.value)} placeholder="记录加入时的研究理由" className="mt-1 w-full" /></label><button onClick={() => void addTracking()} disabled={saving} className="btn-primary w-full">{saving ? "保存中" : "确认加入跟踪"}</button></div></Modal> : null}
    {reviewOpen ? <Modal title={"记录复盘 · " + reviewOpen.stockName} onClose={() => setReviewOpen(null)}><p className="mb-3 text-xs text-slate-500">实际结果已满足复盘条件。保存后将从待复盘移入复盘记录。</p><textarea value={reviewText} onChange={(event) => setReviewText(event.target.value)} placeholder="填写复盘结论、偏差原因与后续处理" className="w-full" rows={5} /><button onClick={() => void saveReview()} disabled={saving} className="btn-primary mt-3 w-full">{saving ? "保存中" : "保存复盘结论"}</button></Modal> : null}
  </PageShell>;
}

function TrackingContent({ tab, items, allItems, preview, formalRisks, onRiskAction, onSelect, onReview }: { tab: TabKey; items: PreviewTrackingItem[]; allItems: PreviewTrackingItem[]; preview: boolean; formalRisks: TrackingRisk[]; onRiskAction: (riskId: number, action: "acknowledge" | "resolve" | "convert_to_review") => void; onSelect: (item: PreviewTrackingItem) => void; onReview: (item: PreviewTrackingItem) => void }) {
  if (tab === "overview") return <div className="space-y-4"><TrackingList items={items} onSelect={onSelect} onReview={onReview} /><div className="flex flex-wrap items-center gap-3 rounded-lg border border-slate-200 bg-white px-4 py-3 text-sm"><b>待处理：</b>{items.filter((item) => item.status === "待复盘" || item.status === "风险复核").length ? items.filter((item) => item.status === "待复盘" || item.status === "风险复核").slice(0, 3).map((item) => <button key={item.id} onClick={() => item.status === "待复盘" ? onReview(item) : onSelect(item)} className="text-primary-700 hover:underline">{item.stockName} · {item.status}</button>) : <span className="text-slate-500">当前筛选结果没有待处理事项</span>}</div></div>;
  if (tab === "reviews") return <ReviewList items={preview ? PREVIEW_REVIEWS : allItems.filter((item) => item.review).map((item) => ({ item, reviewDate: item.updatedAt, horizon: "已完成", actual: "以服务端结果为准", conclusion: item.review || "" }))} />;
  if (tab === "risks") return <RiskList items={preview ? PREVIEW_RISKS : formalRisks.flatMap((risk) => { const item = allItems.find((row) => row.id === risk.tracking_id); return item ? [{ ...item, risk: risk.description, riskId: risk.id }] : []; })} onAction={onRiskAction} onSelect={onSelect} />;
  if (tab === "pending-review") return <TaskList items={items} onReview={onReview} />;
  return <TrackingList items={items} onSelect={onSelect} onReview={onReview} />;
}
function Panel({ title, icon, children }: { title: string; icon: React.ReactNode; children: React.ReactNode }) { return <section className="rounded-xl border border-slate-200 bg-white p-4"><h2 className="mb-2 flex items-center gap-2 text-sm font-bold text-slate-900">{icon}{title}</h2>{children}</section>; }
function TrackingList({ items, onSelect, onReview }: { items: PreviewTrackingItem[]; onSelect: (item: PreviewTrackingItem) => void; onReview: (item: PreviewTrackingItem) => void }) {
  if (!items.length) return <div className="rounded-xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-500">当前页签暂无记录。可从今日候选或研究清单加入跟踪。</div>;
  return <section className="overflow-hidden rounded-xl border border-slate-200 bg-white"><div className="hidden overflow-x-auto md:block"><table><thead><tr><th>股票</th><th>来源</th><th>跟踪方式</th><th>当前状态</th><th>次日开盘</th><th>T+3</th><th>T+5</th><th>T+10</th><th>最近变化</th><th>操作</th></tr></thead><tbody>{items.map((item) => <tr key={item.id}><td><b>{item.stockName}</b><small className="ml-2 text-slate-400">{item.symbol}</small></td><td>{sourceLabel(item.source)}</td><td>{item.mode === "simulated" ? "模拟持仓" : "持续观察"}</td><td><span className={"rounded-full border px-2 py-1 text-xs " + statusClass(item.status)}>{item.status}</span></td>{(["nextOpen", "t3", "t5", "t10"] as const).map((key) => <td key={key}><span className={"rounded-full border px-2 py-1 text-xs " + outcomeClass(item[key])}>{outcomeLabel(item[key])}</span></td>)}<td>{item.updatedAt}</td><td><button onClick={() => onSelect(item)} className="text-primary-700 hover:underline">详情</button>{item.status === "待复盘" ? <button onClick={() => onReview(item)} className="ml-3 text-primary-700 hover:underline">复盘</button> : null}</td></tr>)}</tbody></table></div><div className="space-y-3 p-3 md:hidden">{items.map((item) => <article key={item.id} className="rounded-lg border border-slate-200 p-3"><div className="flex items-start justify-between"><div><b>{item.stockName}</b><span className="ml-2 text-xs text-slate-500">{item.symbol}</span><p className="mt-1 text-xs text-slate-500">{sourceLabel(item.source)} · {item.mode === "simulated" ? "模拟持仓" : "持续观察"}</p></div><span className={"rounded-full border px-2 py-1 text-xs " + statusClass(item.status)}>{item.status}</span></div><div className="mt-3 grid grid-cols-4 gap-1">{(["nextOpen", "t3", "t5", "t10"] as const).map((key) => <span key={key} className="text-center text-[11px] text-slate-500">{key === "nextOpen" ? "开盘" : key.toUpperCase()}<b className="mt-1 block font-normal">{outcomeLabel(item[key])}</b></span>)}</div><button onClick={() => onSelect(item)} className="mt-3 text-sm text-primary-700">查看详情</button></article>)}</div></section>;
}
function TaskList({ items, onReview }: { items: PreviewTrackingItem[]; onReview: (item: PreviewTrackingItem) => void }) { return <section className="rounded-xl border border-slate-200 bg-white"><header className="border-b border-slate-200 px-4 py-3"><h2 className="font-bold">待复盘任务</h2><p className="mt-1 text-xs text-slate-500">结果到期或风险触发后，在此记录研究结论。</p></header>{items.length ? items.map((item) => <div key={item.id} className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-4 py-4 last:border-0"><div><b>{item.stockName}</b><p className="mt-1 text-sm text-slate-600">{item.risk || "相关持有周期已到期，等待复盘结论。"}</p></div><button onClick={() => onReview(item)} className="btn-secondary text-sm">记录复盘</button></div>) : <p className="p-8 text-center text-sm text-slate-500">当前没有待复盘任务。</p>}</section>; }
function ReviewList({ items }: { items: Array<{ item: PreviewTrackingItem; reviewDate: string; horizon: string; actual: string; conclusion: string }> }) { return <section className="rounded-xl border border-slate-200 bg-white">{items.length ? items.map((row) => <article key={row.item.id} className="border-b border-slate-100 p-4 last:border-0"><div className="flex justify-between"><b>{row.item.stockName} <small className="font-normal text-slate-400">{row.item.symbol}</small></b><span className="text-xs text-slate-500">{row.reviewDate}</span></div><div className="mt-3 grid gap-2 text-sm sm:grid-cols-3"><p><span className="text-slate-500">复盘周期：</span>{row.horizon}</p><p><span className="text-slate-500">实际结果：</span>{row.actual}</p><p><span className="text-slate-500">后续状态：</span>已完成</p></div><p className="mt-3 rounded bg-slate-50 p-3 text-sm text-slate-700"><b>用户结论：</b>{row.conclusion}</p></article>) : <p className="p-8 text-center text-sm text-slate-500">暂无复盘记录。</p>}</section>; }
function RiskList({ items, onAction, onSelect }: { items: PreviewTrackingItem[]; onAction: (riskId: number, action: "acknowledge" | "resolve" | "convert_to_review") => void; onSelect: (item: PreviewTrackingItem) => void }) { return <section className="rounded-xl border border-slate-200 bg-white">{items.length ? items.map((item) => <article key={item.id} className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 p-4 last:border-0"><div><p className="font-semibold">{item.stockName} <small className="font-normal text-slate-400">{item.symbol}</small></p><p className="mt-1 text-sm text-slate-600">{item.risk}</p><p className="mt-1 text-xs text-slate-500">来源：规则触发 · 仅提示研究风险，不包含交易指令。</p></div><div className="flex flex-wrap gap-2"><button onClick={() => onSelect(item)} className="btn-secondary text-sm">查看详情</button>{item.riskId ? <><button onClick={() => onAction(item.riskId!, "acknowledge")} className="btn-secondary text-sm">确认</button><button onClick={() => onAction(item.riskId!, "convert_to_review")} className="btn-secondary text-sm">转为复盘</button><button onClick={() => onAction(item.riskId!, "resolve")} className="btn-secondary text-sm">解决</button></> : null}</div></article>) : <p className="p-8 text-center text-sm text-slate-500">当前没有风险提醒。</p>}</section>; }
function DetailDrawer({ item, detail, onComplete, onArchive, onClose }: { item: PreviewTrackingItem; detail: TrackingDetailResponse | null; onComplete: () => void; onArchive: () => void; onClose: () => void }) { return <section className="rounded-xl border border-slate-200 bg-white p-5" aria-label="跟踪详情"><div className="flex flex-wrap justify-between gap-3"><div><p className="text-xs text-primary-700">{sourceLabel(item.source)} · {item.mode === "simulated" ? "模拟持仓" : "持续观察"}</p><h2 className="mt-1 text-xl font-bold">{item.stockName} <small className="font-normal text-slate-500">{item.symbol}</small></h2></div><div className="flex flex-wrap items-center gap-2">{item.lifecycle !== "completed" && item.lifecycle !== "archived" ? <button onClick={onComplete} className="btn-secondary text-sm">完成跟踪</button> : null}{item.lifecycle !== "archived" ? <button onClick={onArchive} className="rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-600 hover:bg-slate-50">归档</button> : null}<button aria-label="关闭详情" onClick={onClose}><X className="h-5 w-5" /></button></div></div><div className="mt-5 grid gap-5 text-sm lg:grid-cols-[1.1fr_.9fr]"><div className="space-y-4"><section><h3 className="font-bold">加入时研究快照</h3><p className="mt-2 text-slate-600">候选日期：{item.candidateDate || "手动加入"}　{item.batchId ? "候选批次 #" + item.batchId : ""}</p><p className="mt-2 text-slate-700">{item.reason}</p></section><section><h3 className="font-bold">基本数据快照</h3><p className="mt-2 text-slate-500">估值、财务与流动性快照：数据缺失（加入时未保存，不能以最新数据补写）。</p></section><section><h3 className="font-bold">事件记录</h3>{detail?.events.length ? <ul className="mt-2 space-y-2">{detail.events.slice(0, 6).map((event) => <li key={event.id} className="rounded bg-slate-50 p-2"><b>{event.title}</b><p className="text-slate-500">{event.description || "无补充说明"}</p></li>)}</ul> : <p className="mt-2 text-slate-500">{detail ? "暂无服务端事件。" : "正在读取服务端事件…"}</p>}</section></div><div><h3 className="font-bold">结果回填时间线</h3><div className="mt-3 space-y-3 border-l border-slate-200 pl-4">{(["nextOpen", "t3", "t5", "t10"] as const).map((key) => <div key={key}><b>{key === "nextOpen" ? "次日开盘" : key === "t3" ? "持有3日" : key === "t5" ? "持有5日" : "持有10日"}</b><p className="text-slate-600">{outcomeLabel(item[key])} · {item[key] === "pending" ? "数据尚未同步" : item[key] === "not_due" ? "预计到期后回填" : item[key] === "limited" ? "当前数据受限" : "结果已写入研究记录"}</p></div>)}</div>{detail?.risks.length ? <section className="mt-5"><h3 className="font-bold">风险提醒</h3>{detail.risks.map((risk) => <p key={risk.id} className="mt-2 rounded bg-amber-50 p-3 text-amber-900">{risk.description}</p>)}</section> : null}{item.review ? <section className="mt-5"><h3 className="font-bold">最近复盘结论</h3><p className="mt-2 rounded bg-slate-50 p-3 text-slate-700">{item.review}</p></section> : null}</div></div></section>; }
function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) { return <div className="fixed inset-0 z-[80] flex items-center justify-center bg-slate-950/30 p-4" role="dialog" aria-modal="true"><section className="w-full max-w-md rounded-xl bg-white p-5 shadow-2xl"><div className="mb-4 flex items-center justify-between"><h2 className="font-bold">{title}</h2><button onClick={onClose}><X className="h-5 w-5" /></button></div>{children}</section></div>; }
