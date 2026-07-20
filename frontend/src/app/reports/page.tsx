"use client";

import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  Archive,
  BookOpen,
  Brain,
  CalendarDays,
  CheckCircle2,
  FileText,
  Lightbulb,
  Loader2,
  Plus,
  RefreshCw,
  ShieldCheck,
  Target,
  TrendingUp,
  Trash2,
  X,
  Zap,
} from "lucide-react";

import PageShell from "@/components/layout/PageShell";
import { showToast } from "@/components/ui/Toast";
import { ReportCenterView, type ReportDetail } from "@/features/reports/ReportCenterView";
import {
  deleteMemoryReport,
  generateMemoryReport,
  getMemoryReport,
  getMemoryReports,
  getReport,
  getReports,
} from "@/lib/api";
import type { ReportItem } from "@/types";
import { useResourceAutoRefresh } from "@/lib/useResourceAutoRefresh";

type WorkspaceView = "memory" | "research";
type MemoryReportRow = Awaited<ReturnType<typeof getMemoryReports>>["items"][number];
type MemoryReportDetail = Awaited<ReturnType<typeof getMemoryReport>>;
type MemoryItem = {
  id: number;
  memory_level?: string;
  symbol?: string | null;
  stock_name?: string | null;
  occurred_on?: string | null;
  data_as_of?: string | null;
  original_text: string;
  ai_summary?: string | null;
  expectation?: string | null;
  main_concern?: string | null;
  validation_question?: string | null;
  emotional_state?: string | null;
};
type ReflectionItem = {
  id: number;
  symbol?: string | null;
  stock_name?: string | null;
  created_at?: string | null;
  data_as_of?: string | null;
  original_text: string;
  outcome_text?: string | null;
  judgment_change?: string | null;
  feeling_change?: string | null;
  user_conclusion?: string | null;
  future_reminder?: string | null;
};
type PatternItem = {
  id: number;
  symbol?: string | null;
  pattern_type?: string | null;
  original_text: string;
  ai_summary?: string | null;
  active?: boolean;
  status?: string;
};
type MemoryReportContent = {
  schema_version?: number;
  method?: string;
  generated_at?: string;
  data_as_of?: string | null;
  period?: { start?: string | null; end?: string | null };
  notice?: string;
  source_counts?: { memories?: number; reflections?: number; patterns?: number; active_patterns?: number; symbols?: number };
  executive_summary?: { scope?: string; judgment_changes?: number; unresolved_questions?: number; observation?: string };
  memories?: MemoryItem[];
  reflections?: ReflectionItem[];
  patterns?: PatternItem[];
  confirmed_patterns?: Array<{ id: number; original_text: string }>;
};

const dateText = (value?: string | null) => value?.slice(0, 10) || "未记录";

function replaceReportUrl(params: Record<string, string | null>) {
  const next = new URLSearchParams(window.location.search);
  Object.entries(params).forEach(([key, value]) => {
    if (value) next.set(key, value);
    else next.delete(key);
  });
  window.history.replaceState(null, "", `/reports${next.size ? `?${next.toString()}` : ""}`);
}

function MemoryReportWorkspace() {
  const searchParams = useSearchParams();
  const requestedMemoryReportId = Number(searchParams.get("memory_report_id") || 0) || null;
  const [items, setItems] = useState<MemoryReportRow[]>([]);
  const [selected, setSelected] = useState<MemoryReportRow | null>(null);
  const [detail, setDetail] = useState<MemoryReportDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [generating, setGenerating] = useState(false);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<MemoryReportRow | null>(null);
  const [form, setForm] = useState({ title: `决策记忆报告 · ${new Date().toLocaleDateString("zh-CN")}`, period_start: "", period_end: "" });

  const load = useCallback(async (preferredId?: number) => {
    setLoading(true); setError(null);
    try {
      const response = await getMemoryReports();
      setItems(response.items);
      const nextId = preferredId || requestedMemoryReportId;
      setSelected((old) => response.items.find((item) => item.id === nextId) || response.items.find((item) => item.id === old?.id) || response.items[0] || null);
    } catch (cause) {
      const message = cause instanceof Error ? cause.message : "记忆报告加载失败";
      setError(message); setItems([]); setSelected(null);
    } finally { setLoading(false); }
  }, [requestedMemoryReportId]);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (!selected) { setDetail(null); replaceReportUrl({ memory_report_id: null }); return; }
    replaceReportUrl({ memory_report_id: String(selected.id) });
    setDetail(null);
    getMemoryReport(selected.id).then(setDetail).catch((cause) => showToast("error", cause instanceof Error ? cause.message : "报告读取失败"));
  }, [selected]);

  useResourceAutoRefresh(() => { void load(); }, { resources: ["reports", "memories"] });

  const submitGenerate = async (event: FormEvent) => {
    event.preventDefault();
    if (form.period_start && form.period_end && form.period_start > form.period_end) {
      showToast("error", "开始日期不能晚于结束日期"); return;
    }
    setGenerating(true);
    try {
      const created = await generateMemoryReport({
        title: form.title.trim() || `决策记忆报告 · ${new Date().toLocaleDateString("zh-CN")}`,
        period_start: form.period_start || undefined,
        period_end: form.period_end || undefined,
        idempotency_key: crypto.randomUUID(),
      });
      await load(created.id);
      setDialogOpen(false);
      showToast("success", created.reused ? "已打开相同请求生成的报告" : "已基于已确认内容生成记忆报告");
    } catch (cause) {
      showToast("error", cause instanceof Error ? cause.message : "生成失败");
    } finally { setGenerating(false); }
  };

  const remove = async () => {
    if (!deleteTarget) return;
    try {
      await deleteMemoryReport(deleteTarget.id);
      setDeleteTarget(null); setDetail(null); setSelected(null);
      await load();
      showToast("success", "记忆报告已移入归档状态");
    } catch (cause) { showToast("error", cause instanceof Error ? cause.message : "移除失败"); }
  };

  const content = (detail?.content || {}) as MemoryReportContent;
  const memories = content.memories || [];
  const reflections = content.reflections || [];
  const patterns = content.patterns || (content.confirmed_patterns || []).map((item) => ({ ...item, active: true }));
  const counts = { ...(content.source_counts || {}), symbols: content.source_counts?.symbols || new Set([...memories.map(m => m.symbol), ...reflections.map(r => r.symbol)].filter(Boolean)).size, memories: content.source_counts?.memories || memories.length, reflections: content.source_counts?.reflections || reflections.length, patterns: patterns.length, active_patterns: content.source_counts?.active_patterns || patterns.filter((item) => item.active !== false).length };

  return <>
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3">
      <div><p className="text-sm font-semibold text-slate-900">个人决策记忆档案</p><p className="mt-1 text-xs text-slate-500">只整理你已确认的原话、复盘与长期模式；旧报告不会被新数据改写。</p></div>
      <div className="flex items-center gap-2"><button onClick={() => void load()} aria-label="刷新记忆报告" className="grid h-9 w-9 place-items-center rounded-lg border border-slate-200 text-slate-500"><RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} /></button><button onClick={() => setDialogOpen(true)} className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-primary-600 px-3 text-xs font-semibold text-white"><Plus className="h-4 w-4" />生成阶段报告</button></div>
    </div>
    <section className="grid min-h-[620px] overflow-hidden rounded-2xl border border-slate-200 bg-white lg:grid-cols-[320px_minmax(0,1fr)]">
      <aside className="border-b border-slate-200 lg:border-b-0 lg:border-r">
        <div className="border-b border-slate-100 p-4"><p className="text-xs font-semibold tracking-[.1em] text-primary-600">记忆报告</p><h2 className="mt-1 text-lg font-semibold text-slate-900">报告目录</h2></div>
        {loading ? <Loader2 className="mx-auto mt-16 h-5 w-5 animate-spin text-primary-500" /> : error ? <div className="m-4 rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs leading-5 text-rose-700">加载失败：{error}<button onClick={() => void load()} className="mt-2 block font-semibold underline">重试</button></div> : items.length ? <div className="divide-y divide-slate-100">{items.map((item) => <button key={item.id} onClick={() => setSelected(item)} className={`w-full p-4 text-left transition ${selected?.id === item.id ? "bg-primary-50" : "hover:bg-slate-50"}`}><div className="flex items-center justify-between gap-3"><FileText className="h-5 w-5 text-primary-500" /><span className="rounded-full bg-emerald-50 px-2 py-1 text-[11px] text-emerald-700">已生成</span></div><p className="mt-3 font-semibold text-slate-900">{item.title}</p><p className="mt-1 text-xs text-slate-500">{dateText(item.created_at)}</p></button>)}</div> : <div className="p-10 text-center"><BookOpen className="mx-auto h-10 w-10 text-slate-300" /><p className="mt-3 text-sm text-slate-500">还没有记忆报告。</p><button onClick={() => setDialogOpen(true)} className="mt-3 text-xs font-semibold text-primary-700">生成第一份阶段报告</button></div>}
      </aside>
      <article className="min-w-0 bg-white p-4 sm:p-8">
        {selected ? detail ? <div className="mx-auto max-w-[860px]">
          {/* ── Cover-style header ── */}
          <header className="relative overflow-hidden rounded-2xl bg-gradient-to-br from-slate-900 via-slate-800 to-primary-950 p-6 text-white sm:p-10">
            <div className="absolute right-0 top-0 h-64 w-64 translate-x-1/3 -translate-y-1/3 rounded-full bg-primary-500/20 blur-3xl" />
            <div className="relative"><p className="text-xs font-semibold tracking-[.15em] text-primary-300 uppercase">QingShu ZhiSuan · Decision Memory Report</p>
            <h1 className="mt-4 text-2xl font-bold leading-tight sm:text-4xl">{detail.title}</h1>
            <div className="mt-4 flex flex-wrap items-center gap-3 text-sm text-slate-300">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1 text-xs"><CalendarDays className="h-3.5 w-3.5" />{detail.period_start || content.period?.start || "全部"} — {detail.period_end || content.period?.end || "生成时"}</span>
              <span className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1 text-xs"><ShieldCheck className="h-3.5 w-3.5" />市场数据截至 {content.data_as_of || "暂未确认"}</span>
              {counts.symbols ? <span className="inline-flex items-center gap-1.5 rounded-full bg-primary-500/30 px-3 py-1 text-xs"><Target className="h-3.5 w-3.5" />覆盖 {counts.symbols} 只标的</span> : null}
            </div>
            <button onClick={() => setDeleteTarget(selected)} className="absolute right-4 top-4 rounded-lg border border-white/20 p-2 text-white/60 hover:border-rose-400/60 hover:text-rose-300" aria-label="移除"><Trash2 className="h-4 w-4" /></button></div>
          </header>

          {/* ── Dashboard stats row ── */}
          <section className="-mt-6 mx-4 grid grid-cols-2 gap-3 sm:grid-cols-4 relative z-10">
            {[
              { label: "确认记忆", value: counts.memories || 0, icon: BookOpen, color: "from-blue-500 to-blue-600", bg: "bg-blue-50", text: "text-blue-700" },
              { label: "完成复盘", value: counts.reflections || 0, icon: RefreshCw, color: "from-emerald-500 to-emerald-600", bg: "bg-emerald-50", text: "text-emerald-700" },
              { label: "有效模式", value: counts.active_patterns || 0, icon: Zap, color: "from-violet-500 to-violet-600", bg: "bg-violet-50", text: "text-violet-700" },
              { label: "待验证问题", value: content.executive_summary?.unresolved_questions || 0, icon: Target, color: "from-amber-500 to-amber-600", bg: "bg-amber-50", text: "text-amber-700" },
            ].map((stat) => (
              <div key={stat.label} className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                <div className={`inline-flex h-9 w-9 items-center justify-center rounded-lg bg-gradient-to-br ${stat.color} text-white`}>
                  <stat.icon className="h-4 w-4" />
                </div>
                <p className="mt-3 text-3xl font-bold text-slate-900">{stat.value}</p>
                <p className="mt-0.5 text-xs font-medium text-slate-500">{stat.label}</p>
              </div>
            ))}
          </section>

          {/* ── Executive summary ── */}
          <section className="mx-4 mt-5 rounded-xl border border-blue-100 bg-gradient-to-r from-blue-50 to-primary-50/30 p-5">
            <div className="flex items-center gap-2 mb-3"><Lightbulb className="h-5 w-5 text-blue-600" /><h2 className="text-base font-semibold text-slate-900">本期洞察</h2></div>
            <p className="text-sm leading-6 text-slate-700">{content.executive_summary?.scope || `本期纳入 ${memories.length} 条已确认记忆、${reflections.length} 条复盘结论、${patterns.filter(p => p.active !== false).length} 个活跃决策模式。`}</p>
            {content.executive_summary?.observation ? <p className="mt-2 text-xs leading-5 text-slate-500 italic">{content.executive_summary.observation}</p> : null}
            {content.executive_summary?.judgment_changes ? <div className="mt-3 inline-flex items-center gap-1.5 rounded-full bg-blue-100 px-3 py-1 text-xs font-medium text-blue-800"><TrendingUp className="h-3 w-3" /> {content.executive_summary.judgment_changes} 处判断发生变化</div> : null}
          </section>

          {/* ── Section 1: Memories ── */}
          <section className="mx-4 mt-8">
            <div className="flex items-center gap-2 mb-5"><div className="h-8 w-1 rounded-full bg-blue-500" /><h2 className="text-xl font-bold text-slate-900">已确认记忆</h2><span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-500">{memories.length}条</span></div>
            <div className="space-y-4">
              {memories.length ? memories.map((item) => {
                const isDeep = item.memory_level === "deep";
                const emotionColors: Record<string, string> = { "谨慎乐观": "bg-amber-50 text-amber-700 border-amber-200", "冷静": "bg-blue-50 text-blue-700 border-blue-200", "中度乐观": "bg-emerald-50 text-emerald-700 border-emerald-200", "观望": "bg-slate-50 text-slate-600 border-slate-200", "关注": "bg-sky-50 text-sky-700 border-sky-200", "持有评估": "bg-purple-50 text-purple-700 border-purple-200", "研究追踪": "bg-teal-50 text-teal-700 border-teal-200" };
                const emoStyle = emotionColors[item.emotional_state || ""] || "bg-slate-50 text-slate-600 border-slate-200";
                return (
                <div key={item.id} className={`rounded-xl border p-5 transition-shadow hover:shadow-md ${isDeep ? "border-l-4 border-l-blue-500 border-slate-200" : "border-slate-200"}`}>
                  <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
                    <div className="flex items-center gap-2">
                      {item.symbol ? <span className="rounded-md bg-slate-900 px-2 py-0.5 font-mono text-xs font-bold text-white">{item.symbol}</span> : null}
                      <span className="font-semibold text-slate-900">{item.stock_name || "全局记忆"}</span>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className={`inline-block rounded-full border px-2 py-0.5 text-[10px] font-medium ${emoStyle}`}>{item.emotional_state || "记录"}</span>
                      <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${isDeep ? "bg-blue-100 text-blue-700" : "bg-slate-100 text-slate-500"}`}>{isDeep ? "深度" : "快速"}</span>
                      <span className="text-[11px] text-slate-400">{dateText(item.occurred_on)}</span>
                    </div>
                  </div>
                  <blockquote className="text-sm leading-6 text-slate-700">{item.original_text}</blockquote>
                  {item.expectation || item.main_concern || item.validation_question ? (
                    <div className="mt-4 grid gap-3 rounded-xl bg-slate-50 p-4 text-xs leading-5 sm:grid-cols-3">
                      <div><dt className="flex items-center gap-1 font-semibold text-slate-500"><Target className="h-3 w-3 text-blue-500" />当时期望</dt><dd className="mt-1.5 text-slate-700">{item.expectation || "—"}</dd></div>
                      <div><dt className="flex items-center gap-1 font-semibold text-slate-500"><ShieldCheck className="h-3 w-3 text-amber-500" />主要担忧</dt><dd className="mt-1.5 text-slate-700">{item.main_concern || "—"}</dd></div>
                      <div><dt className="flex items-center gap-1 font-semibold text-slate-500"><Zap className="h-3 w-3 text-emerald-500" />待验证问题</dt><dd className="mt-1.5 text-slate-700">{item.validation_question || "—"}</dd></div>
                    </div>
                  ) : null}
                </div>
              )}) : <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50/50 p-8 text-center"><BookOpen className="mx-auto h-8 w-8 text-slate-300" /><p className="mt-2 text-sm text-slate-500">本期没有已确认记忆。在 AI 决策陪伴中保存更多研究判断吧。</p></div>}
            </div>
          </section>

          {/* ── Section 2: Reflections ── */}
          <section className="mx-4 mt-10">
            <div className="flex items-center gap-2 mb-5"><div className="h-8 w-1 rounded-full bg-emerald-500" /><h2 className="text-xl font-bold text-slate-900">复盘结论</h2><span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-500">{reflections.length}次</span></div>
            <div className="space-y-4">
              {reflections.length ? reflections.map((item) => (
                <div key={item.id} className="overflow-hidden rounded-xl border border-slate-200">
                  <div className="border-b border-slate-100 bg-slate-50/50 px-5 py-3 flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      {item.symbol ? <span className="rounded-md bg-emerald-600 px-2 py-0.5 font-mono text-xs font-bold text-white">{item.symbol}</span> : null}
                      <span className="font-semibold text-slate-900 text-sm">{item.stock_name || "全局复盘"}</span>
                    </div>
                    <span className="text-xs text-slate-400">{dateText(item.created_at)}</span>
                  </div>
                  <div className="p-5">
                    <p className="text-sm leading-6 text-slate-800 font-medium">{item.user_conclusion || item.original_text}</p>
                    <div className="mt-4 grid gap-3 rounded-xl bg-slate-50 p-4 text-xs leading-5 sm:grid-cols-2">
                      <div><dt className="flex items-center gap-1 font-semibold text-emerald-600"><CheckCircle2 className="h-3 w-3" />事实结果</dt><dd className="mt-1 text-slate-700">{item.outcome_text || "—"}</dd></div>
                      <div><dt className="flex items-center gap-1 font-semibold text-blue-600"><TrendingUp className="h-3 w-3" />判断变化</dt><dd className="mt-1 text-slate-700">{item.judgment_change || "—"}</dd></div>
                      <div><dt className="flex items-center gap-1 font-semibold text-purple-600"><Zap className="h-3 w-3" />情绪变化</dt><dd className="mt-1 text-slate-700">{item.feeling_change || "—"}</dd></div>
                      <div><dt className="flex items-center gap-1 font-semibold text-amber-600"><CalendarDays className="h-3 w-3" />下次提醒</dt><dd className="mt-1 text-slate-700">{item.future_reminder || "—"}</dd></div>
                    </div>
                  </div>
                </div>
              )) : <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50/50 p-8 text-center"><RefreshCw className="mx-auto h-8 w-8 text-slate-300" /><p className="mt-2 text-sm text-slate-500">本期没有已确认复盘。在记忆管理中完成复盘后即可在此查看。</p></div>}
            </div>
          </section>

          {/* ── Section 3: Patterns ── */}
          <section className="mx-4 mt-10">
            <div className="flex items-center gap-2 mb-5"><div className="h-8 w-1 rounded-full bg-violet-500" /><h2 className="text-xl font-bold text-slate-900">决策模式</h2><span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-500">{patterns.filter(p => p.active !== false).length}个活跃</span></div>
            <div className="space-y-3">
              {patterns.length ? patterns.map((item) => {
                const isActive = item.active !== false;
                return (
                <div key={item.id} className={`flex items-start gap-4 rounded-xl border p-4 ${isActive ? "border-violet-200 bg-violet-50/40" : "border-slate-200 bg-slate-50"}`}>
                  <div className={`mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-lg ${isActive ? "bg-violet-600 text-white" : "bg-slate-300 text-slate-500"}`}>
                    {isActive ? <CheckCircle2 className="h-4 w-4" /> : <X className="h-4 w-4" />}
                  </div>
                  <div className="min-w-0">
                    <p className="text-sm leading-6 text-slate-800">{item.original_text}</p>
                    <div className="mt-2 flex flex-wrap items-center gap-2">
                      <span className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${isActive ? "bg-violet-100 text-violet-700" : "bg-slate-100 text-slate-500"}`}>{isActive ? "活跃 · 参与AI上下文" : "已停用"}</span>
                      {(item as any).symbol ? <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] text-slate-500">{(item as any).symbol}</span> : null}
                      {(item as any).pattern_type === "decision_habit" ? <span className="text-[10px] text-slate-400">决策习惯</span> : <span className="text-[10px] text-slate-400">行为模式</span>}
                    </div>
                  </div>
                </div>
              )}) : <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50/50 p-8 text-center"><Zap className="mx-auto h-8 w-8 text-slate-300" /><p className="mt-2 text-sm text-slate-500">暂无已确认的长期模式。随着记录积累，系统会帮助你发现重复的决策习惯。</p></div>}
            </div>
          </section>

          {/* ── Footer ── */}
          <footer className="mx-4 mt-10 mb-6 rounded-xl border border-slate-200 bg-slate-50 p-5 text-center text-xs leading-5 text-slate-500">
            <p className="font-semibold text-slate-700">{content.notice || "只汇总用户已确认内容。"}</p>
            <p className="mt-1">历史记录与 AI 整理仅用于个人研究复盘，不构成投资建议，不自动执行交易。</p>
            <p className="mt-2 text-[11px]">清数智算 · 智能投研工作台 · {content.generated_at ? new Date(content.generated_at).toLocaleDateString("zh-CN") : ""}</p>
          </footer>
        </div> : <div className="grid h-full place-items-center"><Loader2 className="h-6 w-6 animate-spin text-primary-500" /></div> : <div className="grid min-h-[460px] place-items-center text-center"><div><BookOpen className="mx-auto h-12 w-12 text-slate-300" /><h2 className="mt-4 text-lg font-semibold text-slate-900">选择一份报告开始阅读</h2><p className="mt-2 text-sm text-slate-500">报告正文只使用已确认记忆和复盘，不补写未记录的事实。</p></div></div>}
      </article>
    </section>
    {dialogOpen ? <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/40 p-4" role="dialog" aria-label="生成记忆报告"><form onSubmit={submitGenerate} className="w-full max-w-lg rounded-2xl bg-white p-5 shadow-2xl"><div className="flex items-start justify-between gap-4"><div><h2 className="text-lg font-semibold text-slate-900">生成阶段记忆报告</h2><p className="mt-1 text-xs leading-5 text-slate-500">报告只冻结当前已确认内容，不调用 AI 补写事实。</p></div><button type="button" onClick={() => setDialogOpen(false)} aria-label="关闭生成记忆报告" className="rounded-lg p-1 text-slate-400"><X className="h-5 w-5" /></button></div><label className="mt-5 block text-xs font-medium text-slate-700">报告标题<input value={form.title} onChange={(event) => setForm((old) => ({ ...old, title: event.target.value }))} maxLength={200} required className="mt-1.5 h-10 w-full rounded-lg border border-slate-200 px-3 text-sm outline-none focus:border-primary-400" /></label><div className="mt-4 grid gap-3 sm:grid-cols-2"><label className="text-xs font-medium text-slate-700">开始日期（可选）<input type="date" value={form.period_start} onChange={(event) => setForm((old) => ({ ...old, period_start: event.target.value }))} className="mt-1.5 h-10 w-full rounded-lg border border-slate-200 px-3 text-sm" /></label><label className="text-xs font-medium text-slate-700">结束日期（可选）<input type="date" value={form.period_end} onChange={(event) => setForm((old) => ({ ...old, period_end: event.target.value }))} className="mt-1.5 h-10 w-full rounded-lg border border-slate-200 px-3 text-sm" /></label></div><div className="mt-6 flex justify-end gap-2"><button type="button" onClick={() => setDialogOpen(false)} className="rounded-lg border border-slate-200 px-4 py-2 text-sm">取消</button><button disabled={generating} className="inline-flex items-center gap-2 rounded-lg bg-primary-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-60">{generating ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileText className="h-4 w-4" />}确认生成</button></div></form></div> : null}
    {deleteTarget ? <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/40 p-4" role="dialog" aria-label="确认移除记忆报告"><div className="w-full max-w-md rounded-2xl bg-white p-5 shadow-2xl"><h2 className="text-lg font-semibold text-slate-900">移除这份记忆报告？</h2><p className="mt-2 text-sm leading-6 text-slate-600">“{deleteTarget.title}”将不再出现在当前目录，原始记忆和复盘不会被删除。</p><div className="mt-6 flex justify-end gap-2"><button onClick={() => setDeleteTarget(null)} className="rounded-lg border border-slate-200 px-4 py-2 text-sm">取消</button><button onClick={() => void remove()} className="rounded-lg bg-rose-600 px-4 py-2 text-sm font-semibold text-white">确认移除</button></div></div></div> : null}
  </>;
}

function ResearchReportWorkspace() {
  const searchParams = useSearchParams();
  const requestedResearchReportId = Number(searchParams.get("report_id") || 0) || null;
  const [items, setItems] = useState<ReportItem[]>([]);
  const [selected, setSelected] = useState<ReportItem | null>(null);
  const [detail, setDetail] = useState<ReportDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [archived, setArchived] = useState(searchParams.get("archived") === "1");

  const load = useCallback(async () => {
    setLoading(true); setError(null);
    try {
      const response = await getReports({ archived, page: 1, page_size: 100 });
      setItems(response.items);
      setSelected((old) => response.items.find((item) => item.id === requestedResearchReportId) || response.items.find((item) => item.id === old?.id) || null);
    } catch (cause) { setError(cause instanceof Error ? cause.message : "研究报告加载失败"); setItems([]); setSelected(null); }
    finally { setLoading(false); }
  }, [archived, requestedResearchReportId]);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (!selected) { setDetail(null); replaceReportUrl({ report_id: null }); return; }
    replaceReportUrl({ report_id: String(selected.id) });
    setDetail(null);
    getReport(selected.id).then((value) => setDetail(value as ReportDetail)).catch((cause) => { setDetail(null); showToast("error", cause instanceof Error ? cause.message : "研究报告读取失败"); });
  }, [selected]);

  useResourceAutoRefresh(() => { void load(); }, { resources: ["reports", "market-data", "candidates", "strategy-validation"] });
  const changeArchived = (value: boolean) => { setArchived(value); setSelected(null); setDetail(null); replaceReportUrl({ archived: value ? "1" : null, report_id: null }); };
  return <ReportCenterView items={items} selected={selected} detail={detail} loading={loading} error={error} previewMode={false} archived={archived} onSelect={setSelected} onRefresh={() => void load()} onGenerate={load} onArchivedChange={changeArchived} />;
}

export default function ReportsPage() {
  const searchParams = useSearchParams();
  const [view, setView] = useState<WorkspaceView>(searchParams.get("view") === "research" ? "research" : "memory");
  const switchView = (next: WorkspaceView) => {
    setView(next);
    replaceReportUrl({ view: next === "research" ? "research" : null, memory_report_id: null, report_id: null, archived: null, category: null, q: null, status: null });
  };
  const tabs = useMemo(() => [
    { key: "memory" as const, label: "记忆报告", description: "用户确认的记忆与复盘" },
    { key: "research" as const, label: "研究报告档案", description: "候选、单股与策略快照" },
  ], []);

  return <PageShell title="研究与记忆报告" subtitle="分别管理个人决策记忆和既有研究报告快照；两类档案不会互相覆盖。" hideSearch mobileTitleOffset>
    <nav className="flex flex-wrap gap-2 rounded-xl border border-slate-200 bg-white p-2" aria-label="报告工作区">{tabs.map((tab) => <button key={tab.key} onClick={() => switchView(tab.key)} className={`flex min-w-[190px] flex-1 items-center gap-3 rounded-lg px-4 py-3 text-left transition ${view === tab.key ? "bg-primary-50 text-primary-800 ring-1 ring-primary-200" : "text-slate-600 hover:bg-slate-50"}`}><span className={`grid h-9 w-9 place-items-center rounded-lg ${view === tab.key ? "bg-primary-600 text-white" : "bg-slate-100"}`}>{tab.key === "memory" ? <Brain className="h-4 w-4" /> : <Archive className="h-4 w-4" />}</span><span><b className="block text-sm">{tab.label}</b><span className="mt-0.5 block text-xs opacity-70">{tab.description}</span></span></button>)}</nav>
    {view === "memory" ? <MemoryReportWorkspace /> : <ResearchReportWorkspace />}
    <div className="rounded-xl border border-slate-200 bg-white px-4 py-3 text-xs leading-5 text-slate-500">所有报告仅供研究与复盘，不构成投资建议，不自动执行交易。需要继续整理判断时，可<Link href="/assistant" className="mx-1 font-semibold text-primary-700">打开 AI 决策陪伴</Link>。</div>
  </PageShell>;
}
