"use client";

import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { AlertCircle, Bot, Database, Loader2, MessageSquarePlus, Send, Settings2, ShieldCheck, Sparkles, Trash2 } from "lucide-react";

import PageShell from "@/components/layout/PageShell";
import { createConversation, createMemoryDraft, deleteConversation, getAiProviderStatus, getConversation, getConversationContextAudit, getConversations, getReviewTask, sendConversationMessage, type AiProviderStatus, type ConversationContextAuditItem, type ConversationContextCounts, type ConversationItem, type ConversationMessageItem, type ReviewTaskItem } from "@/lib/api";
import { showToast } from "@/components/ui/Toast";
import { useResourceAutoRefresh } from "@/lib/useResourceAutoRefresh";

const COMPANION_STARTERS = [
  "帮我整理我现在最担心的是什么",
  "把我的判断拆成事实和假设",
  "对比我之前的判断发生了什么变化",
  "列出下一次复盘需要验证的问题",
];

const FALLBACK_REASON_COPY: Record<string, string> = {
  not_configured: "未配置模型，已使用本地受控事实整理",
  config_incomplete: "模型配置不完整，已使用本地受控事实整理",
  key_unreadable: "模型凭据不可用，已使用本地受控事实整理",
  timeout: "模型响应超时，已使用本地受控事实整理",
  empty_content: "模型未返回有效内容，已使用本地受控事实整理",
  unsafe_output: "模型输出不符合安全要求，已使用本地受控事实整理",
  invalid_structure: "模型输出不符合陪伴结构，已使用本地受控事实整理",
  provider_unavailable: "模型服务调用未完成，已使用本地受控事实整理",
};

const FALLBACK_SOURCE_COPY: Record<string, string> = {
  not_configured: "事实与复盘提纲（未调用模型）",
  config_incomplete: "事实与复盘提纲（未调用模型）",
  key_unreadable: "事实与复盘提纲（未调用模型）",
  timeout: "事实与复盘提纲（模型调用未完成）",
  empty_content: "事实与复盘提纲（模型输出未采用）",
  unsafe_output: "事实与复盘提纲（模型输出未采用）",
  invalid_structure: "事实与复盘提纲（模型输出未采用）",
  provider_unavailable: "事实与复盘提纲（模型调用未完成）",
};

function fallbackSourceLabel(fallbackReason?: string | null, providerAttempted?: boolean | null) {
  return FALLBACK_SOURCE_COPY[fallbackReason || ""]
    || (providerAttempted === true ? "事实与复盘提纲（模型调用未完成）" : null)
    || (providerAttempted === false ? "事实与复盘提纲（未调用模型）" : null)
    || "历史事实提纲（调用状态未记录）";
}

function fallbackReasonLabel(fallbackReason?: string | null) {
  return FALLBACK_REASON_COPY[fallbackReason || ""] || "降级原因未记录";
}

function fallbackAuditLabel(fallbackReason?: string | null) {
  return `deterministic fallback · ${fallbackReason || "降级原因未记录"}`;
}

function contextSummary(counts?: ConversationContextCounts, contextIds?: Record<string, unknown>) {
  const count = (...keys: string[]) => keys.reduce<number>((total, key) => total + (typeof counts?.[key] === "number" ? counts[key] : 0), 0);
  const idListSize = (key: string) => Array.isArray(contextIds?.[key]) ? contextIds[key].length : 0;
  const memoryCount = count("confirmed_memories", "memories") || idListSize("memory_ids");
  const reflectionCount = count("reflections", "confirmed_reflections") || (contextIds?.reflection_id ? 1 : 0);
  const scoreCount = count("formal_scores", "formal_score", "scores") || (contextIds?.formal_score_id ? 1 : 0);
  const entries: Array<[string, number]> = [["记忆", memoryCount], ["复盘", reflectionCount], ["评分", scoreCount]];
  const citedEntries = entries.filter(([, value]) => value > 0);
  return citedEntries.length ? `已引用：${citedEntries.map(([label, value]) => `${label} ${value}`).join(" · ")}` : null;
}

export default function AssistantPage() {
  const [provider, setProvider] = useState<AiProviderStatus | null>(null);
  const [conversations, setConversations] = useState<ConversationItem[]>([]);
  const [active, setActive] = useState<ConversationItem | null>(null);
  const [messages, setMessages] = useState<ConversationMessageItem[]>([]);
  const [audit, setAudit] = useState<ConversationContextAuditItem[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [loading, setLoading] = useState(true);
  const [conversationLoading, setConversationLoading] = useState(false);
  const [reviewTask, setReviewTask] = useState<ReviewTaskItem | null>(null);
  const [sendError, setSendError] = useState<string | null>(null);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const searchParams = useSearchParams();
  const requestedSymbol = searchParams.get("symbol")?.trim() || null;
  const requestedReviewTaskId = Number(searchParams.get("review_task_id") || 0) || null;
  const reviewMode = searchParams.get("mode") === "review" && requestedReviewTaskId !== null;
  const mountedRef = useRef(false);
  const listRequestRef = useRef(0);
  const conversationRequestRef = useRef(0);
  const sendLockRef = useRef(false);

  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  const loadList = useCallback(async () => {
    const requestId = ++listRequestRef.current;
    const [p, c, task] = await Promise.all([getAiProviderStatus(), getConversations(), requestedReviewTaskId ? getReviewTask(requestedReviewTaskId) : Promise.resolve(null)]);
    if (!mountedRef.current || requestId !== listRequestRef.current) return;
    setReviewTask(task);
    setProvider(p); setConversations(c.items);
    if (!active) {
      const matching = requestedReviewTaskId ? c.items.find((item) => item.review_task_id === requestedReviewTaskId) : requestedSymbol ? c.items.find((item) => item.symbol === requestedSymbol) : null;
      if (matching) setActive(matching);
      else if (requestedSymbol || task) {
        const symbol = task?.symbol || requestedSymbol || undefined;
        const created = await createConversation({ title: task ? `${task.stock_name || task.symbol || "决策"} 复盘` : `${requestedSymbol} 研究对话`, symbol, stock_name: task?.stock_name || undefined, review_task_id: task?.id });
        setConversations((old) => [created, ...old]); setActive(created);
      } else if (c.items[0]) setActive(c.items[0]);
    }
  }, [active, requestedReviewTaskId, requestedSymbol]);

  useEffect(() => {
    let cancelled = false;
    void loadList()
      .catch((e) => { if (!cancelled && mountedRef.current) showToast("error", e instanceof Error ? e.message : "AI陪伴数据加载失败"); })
      .finally(() => { if (!cancelled && mountedRef.current) setLoading(false); });
    return () => { cancelled = true; };
  }, [loadList]);
  useResourceAutoRefresh(() => { void loadList(); }, { resources: ["market-data", "assistant", "memories", "tracking"] });
  useEffect(() => {
    const requestId = ++conversationRequestRef.current;
    let cancelled = false;
    const canUpdate = () => mountedRef.current && !cancelled && requestId === conversationRequestRef.current;
    if (!active) {
      if (canUpdate()) { setMessages([]); setAudit([]); setSendError(null); setConversationLoading(false); }
      return () => { cancelled = true; };
    }
    setMessages([]); setAudit([]); setSendError(null); setConversationLoading(true);
    Promise.all([getConversation(active.id), getConversationContextAudit(active.id)])
      .then(([c, a]) => { if (canUpdate()) { setMessages(c.messages); setAudit(a.items); } })
      .catch((e) => { if (canUpdate()) showToast("error", e instanceof Error ? e.message : "对话加载失败"); })
      .finally(() => { if (canUpdate()) setConversationLoading(false); });
    return () => { cancelled = true; };
  }, [active]);

  const start = async () => {
    const created = await createConversation(reviewMode ? {
      title: `${reviewTask?.stock_name || reviewTask?.symbol || "决策"} 复盘`,
      symbol: reviewTask?.symbol || requestedSymbol || undefined,
      stock_name: reviewTask?.stock_name || undefined,
      review_task_id: requestedReviewTaskId || undefined,
    } : { title: "新的研究对话" });
    setConversations((old) => [created, ...old]); setActive(created); setMessages([]); setAudit([]);
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const content = input.trim();
    if (!content || sendLockRef.current) return;
    sendLockRef.current = true;
    const idempotencyKey = crypto.randomUUID();
    let conversation = active;
    setInput(""); setSending(true); setSendError(null);
    setMessages((old) => [...old, { id: -Date.now(), role: "user", content, status: "completed", created_at: new Date().toISOString() }]);
    try {
      if (!conversation) {
        conversation = await createConversation({ title: content.slice(0, 24) });
        setConversations((old) => [conversation!, ...old]); setActive(conversation);
      }
      await sendConversationMessage(conversation.id, content, idempotencyKey);
      const [updated, context] = await Promise.all([getConversation(conversation.id), getConversationContextAudit(conversation.id)]);
      setMessages(updated.messages); setAudit(context.items);
    } catch (e) {
      const message = e instanceof Error ? e.message : "AI回复失败";
      setSendError(message);
      setInput((current) => current || content);
      if (conversation) {
        try {
          const [updated, context] = await Promise.all([getConversation(conversation.id), getConversationContextAudit(conversation.id)]);
          setMessages(updated.messages); setAudit(context.items);
        } catch {
          setMessages((old) => old.filter((item) => item.id > 0));
        }
      } else {
        setMessages((old) => old.filter((item) => item.id > 0));
      }
      showToast("error", message);
    }
    finally { sendLockRef.current = false; setSending(false); }
  };

  const remember = async (message: ConversationMessageItem) => {
    if (message.role !== "user") return;
    try { await createMemoryDraft("quick", { original_text: message.content, symbol: active?.symbol || undefined, stock_name: active?.stock_name || undefined, conversation_id: active?.id, occurred_on: new Date().toISOString().slice(0, 10), request_ai_draft: false }); showToast("success", "已保存为快速记忆草稿，请到复盘与记忆中确认"); }
    catch (e) { showToast("error", e instanceof Error ? e.message : "保存失败"); }
  };

  const removeActive = async () => {
    if (!active) return;
    try {
      await deleteConversation(active.id);
      const response = await getConversations();
      setConversations(response.items); setActive(response.items[0] || null);
      setMessages([]); setAudit([]); setDeleteOpen(false);
      showToast("success", "对话已移除，已确认记忆和复盘不受影响");
    } catch (e) { showToast("error", e instanceof Error ? e.message : "删除对话失败"); }
  };

  return <PageShell title={reviewMode ? "AI复盘陪伴" : "AI决策陪伴"} subtitle={reviewMode ? "带回当时的原话和固定截止日事实，帮助你形成由自己确认的复盘结论。" : "围绕你的关注、记忆与复盘澄清事实和待验证问题；不预测必然涨跌，不提供交易指令。"} hideSearch mobileTitleOffset>
    {reviewMode ? <div className="rounded-xl border border-primary-200 bg-primary-50 px-4 py-3 text-sm text-primary-900"><div className="flex flex-wrap items-start justify-between gap-3"><div><b>正在复盘：{reviewTask?.stock_name || reviewTask?.symbol || `任务 #${requestedReviewTaskId}`}</b><p className="mt-1 text-xs leading-5">{reviewTask?.trigger_reason || "正在加载复盘任务"}</p></div><Link href="/memories?tab=pending" className="text-xs font-semibold text-primary-700">返回待复盘</Link></div>{reviewTask?.source_memory ? <blockquote className="mt-3 rounded-lg border-l-4 border-primary-400 bg-white/70 p-3 text-xs leading-5 text-slate-700"><b>你的原话</b><p>“{reviewTask.source_memory.original_text}”</p></blockquote> : null}<p className="mt-2 text-xs">客观数据截至 {reviewTask?.current_facts?.data_as_of || "暂无"}；价格变化不会被解释为基本面变化。</p></div> : null}
    <div className={`rounded-xl border px-4 py-3 text-sm ${provider?.available ? "border-emerald-200 bg-emerald-50 text-emerald-800" : "border-amber-200 bg-amber-50 text-amber-900"}`}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-2">
          <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0" />
          <div>
            <p className="font-medium">{provider?.available ? `AI服务已连接 · ${provider.model}` : provider?.message || "正在检查AI服务"}</p>
            {provider?.available ? <p className="mt-1 text-xs opacity-80">{provider.source_label} · {provider.base_url_host}</p> : <p className="mt-1 text-xs opacity-80">模型不可用时，仍可生成基于受控上下文的事实与复盘提纲。</p>}
          </div>
        </div>
        <div className="flex items-center gap-3"><span className="text-xs">仅供研究整理，不自动交易</span>{provider && !provider.available ? <Link href="/profile" className="inline-flex items-center gap-1 rounded-lg border border-amber-300 bg-white/70 px-2.5 py-1.5 text-xs font-semibold"><Settings2 className="h-3.5 w-3.5" />配置模型</Link> : null}</div>
      </div>
    </div>
    <section className="grid min-h-[650px] overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm lg:grid-cols-[260px_minmax(0,1fr)_300px]">
      <aside className="border-b border-slate-200 bg-slate-50/70 p-3 lg:border-b-0 lg:border-r">
        <button disabled={sending} onClick={() => void start()} className="flex w-full items-center justify-center gap-2 rounded-xl bg-primary-600 px-3 py-2.5 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-50"><MessageSquarePlus className="h-4 w-4" />新建对话</button>
        {active ? <button disabled={sending} onClick={() => setDeleteOpen(true)} className="mt-2 flex w-full items-center justify-center gap-2 rounded-xl border border-slate-200 px-3 py-2 text-xs text-slate-500 hover:border-rose-200 hover:text-rose-600 disabled:cursor-not-allowed disabled:opacity-50"><Trash2 className="h-3.5 w-3.5" />删除当前对话</button> : null}
        <div className="mt-3 space-y-1">{loading ? <Loader2 className="mx-auto mt-8 h-5 w-5 animate-spin text-primary-500" /> : conversations.length ? conversations.map((item) => <button key={item.id} disabled={sending} onClick={() => setActive(item)} className={`w-full rounded-xl px-3 py-3 text-left text-sm disabled:cursor-not-allowed disabled:opacity-60 ${active?.id === item.id ? "bg-primary-100 text-primary-800" : "hover:bg-white"}`}><b className="block truncate">{item.title}</b><span className="mt-1 block truncate text-xs text-slate-500">{item.stock_name ? `${item.stock_name} ${item.symbol}` : "全局研究对话"}</span></button>) : <p className="px-2 py-8 text-center text-xs leading-5 text-slate-500">还没有对话。你可以从一个正在犹豫的问题开始。</p>}</div>
      </aside>
      <div className="flex min-w-0 flex-col">
        <div className="flex-1 space-y-4 overflow-y-auto p-4 sm:p-6">{conversationLoading ? <div className="flex justify-start" role="status"><div className="flex max-w-[86%] items-center gap-2 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-600"><Loader2 className="h-4 w-4 animate-spin" /><span>正在加载当前对话与引用记录…</span></div></div> : null}{messages.length ? <>{messages.map((message) => {
          const fallback = message.response_mode === "deterministic_fallback" || message.status === "fallback_completed";
          const historical = message.role === "assistant" && !fallback && message.response_mode !== "model";
          const evidence = contextSummary(message.context_counts, message.context_ids);
          return <div key={message.id} className={`flex ${message.role === "user" ? "justify-end" : "justify-start"}`}><div className={`max-w-[86%] rounded-2xl px-4 py-3 text-sm leading-6 ${message.role === "user" ? "bg-primary-600 text-white" : fallback ? "border border-amber-200 bg-amber-50 text-slate-700" : historical ? "border border-slate-200 bg-white text-slate-700" : "border border-primary-100 bg-slate-50 text-slate-700"}`}>
            {message.role === "assistant" ? <div className="mb-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs font-semibold"><span className={fallback ? "text-amber-800" : historical ? "text-slate-600" : "text-primary-700"}>{fallback ? fallbackSourceLabel(message.fallback_reason, message.provider_attempted) : historical ? "来源未记录/历史回复" : "AI 陪伴"}</span>{message.data_as_of ? <span className="font-normal text-slate-500">数据截至 {message.data_as_of}</span> : null}</div> : null}
            <p className="whitespace-pre-wrap break-words">{message.content}</p>
            {message.role === "assistant" && fallback ? <p className="mt-2 text-xs text-amber-800">{fallbackReasonLabel(message.fallback_reason)}</p> : null}
            {message.role === "assistant" && evidence ? <p className="mt-2 text-xs text-slate-500">{evidence}</p> : null}
            {message.role === "user" && message.id > 0 ? <button onClick={() => void remember(message)} className="mt-2 text-xs text-primary-100 underline">保存为记忆草稿</button> : null}
          </div></div>;
        })}<div className="mx-auto grid max-w-xl gap-2 pt-2 text-left sm:grid-cols-2">{COMPANION_STARTERS.map((starter) => <button key={starter} type="button" disabled={sending} onClick={() => setInput(starter)} className="rounded-xl border border-primary-100 bg-primary-50 px-3 py-2 text-left text-xs leading-5 text-primary-800 hover:border-primary-300 hover:bg-primary-100 disabled:cursor-not-allowed disabled:opacity-60">{starter}</button>)}</div></> : <div className="grid h-full place-items-center text-center"><div><Bot className="mx-auto h-12 w-12 text-primary-400" /><h2 className="mt-4 text-lg font-semibold text-slate-900">把正在权衡的事情说出来</h2><p className="mt-2 max-w-md text-sm leading-6 text-slate-500">从复盘判断、梳理担忧或待验证问题开始。系统会明确区分事实、你的判断与待验证问题，不提供买卖、仓位、目标价或收益承诺。</p><div className="mx-auto mt-4 grid max-w-xl gap-2 text-left sm:grid-cols-2">{COMPANION_STARTERS.map((starter) => <button key={starter} type="button" disabled={sending} onClick={() => setInput(starter)} className="rounded-xl border border-primary-100 bg-primary-50 px-3 py-2 text-left text-xs leading-5 text-primary-800 hover:border-primary-300 hover:bg-primary-100 disabled:cursor-not-allowed disabled:opacity-60">{starter}</button>)}</div></div></div>}{sending ? <div className="flex justify-start" role="status"><div className="flex max-w-[86%] items-center gap-2 rounded-2xl border border-primary-100 bg-primary-50 px-4 py-3 text-sm text-primary-800"><Loader2 className="h-4 w-4 animate-spin" /><span>AI 正在整理受控上下文并生成回复…</span><span className="text-xs">模型不可用时会返回事实与复盘提纲。</span></div></div> : null}</div>
        <form onSubmit={submit} className="border-t border-slate-200 p-3 sm:p-4">{sendError ? <div role="alert" className="mb-2 flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs leading-5 text-rose-700"><AlertCircle className="mt-0.5 h-4 w-4 shrink-0" /><span>本次回复未生成：{sendError}。原问题已保留，可直接重试。</span></div> : null}<div className="flex items-end gap-2 rounded-2xl border border-slate-200 bg-white p-2 shadow-sm focus-within:border-primary-300"><textarea value={input} onChange={(e) => { setInput(e.target.value); if (sendError) setSendError(null); }} placeholder={provider?.available ? "说说你对某只股票的判断、担忧或变化…" : "模型未配置时，仍可使用事实与复盘提纲梳理你的担忧和待验证问题…"} disabled={sending} rows={2} className="min-h-[52px] flex-1 resize-none border-0 px-2 py-1 text-sm outline-none disabled:bg-white" /><button aria-label="发送消息" disabled={!input.trim() || sending} className="grid h-10 w-10 place-items-center rounded-xl bg-primary-600 text-white disabled:opacity-40">{sending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}</button></div>{reviewMode && requestedReviewTaskId && messages.some((message) => message.role === "assistant") ? <div className="mt-2 text-right"><Link href={`/memories?tab=pending&review_task_id=${requestedReviewTaskId}`} className="text-xs font-semibold text-primary-700 hover:underline">回到复盘任务，整理并确认你的结论 →</Link></div> : null}</form>
      </div>
      <aside className="border-t border-slate-200 p-4 lg:border-l lg:border-t-0"><h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900"><Database className="h-4 w-4 text-primary-600" />本轮上下文</h2>{audit[0] ? <div className="mt-3 space-y-3 text-xs leading-5 text-slate-600"><div className="rounded-xl bg-slate-50 p-3"><b>数据边界</b><p>数据截至 {audit[0].data_as_of || "当前没有可引用的完整交易日数据"}</p></div>{contextSummary(audit[0].context_counts, audit[0].context_ids) ? <div className="rounded-xl bg-slate-50 p-3"><b>引用摘要</b><p>{contextSummary(audit[0].context_counts, audit[0].context_ids)}</p></div> : null}<div className="rounded-xl bg-slate-50 p-3"><b>回复与来源</b><p>{audit[0].response_mode === "deterministic_fallback" ? fallbackSourceLabel(audit[0].fallback_reason, audit[0].provider_attempted) : audit[0].response_mode === "model" ? `AI 陪伴${audit[0].model ? ` · ${audit[0].model}` : ""}` : "来源未记录/历史回复"}</p>{audit[0].response_mode === "deterministic_fallback" ? <p>{fallbackAuditLabel(audit[0].fallback_reason)}</p> : null}<p>{audit[0].tool_calls.join("、") || "无"}</p></div><details className="rounded-xl border border-slate-200 p-3"><summary className="cursor-pointer font-medium">查看引用记录 ID</summary><pre className="mt-2 overflow-auto whitespace-pre-wrap break-all">{JSON.stringify(audit[0].context_ids, null, 2)}</pre></details></div> : <p className="mt-3 text-xs leading-5 text-slate-500">发送消息后，这里会展示实际引用的数据、记忆和时间边界。</p>}<div className="mt-5 rounded-xl border border-primary-100 bg-primary-50 p-3 text-xs leading-5 text-primary-800"><Sparkles className="mb-2 h-4 w-4" />AI整理不会自动成为正式记忆。请在<Link href="/memories" className="mx-1 underline">复盘与记忆</Link>中确认。</div></aside>
    </section>
    {deleteOpen && active ? <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/40 p-4" role="dialog" aria-label="确认删除对话"><div className="w-full max-w-md rounded-2xl bg-white p-5 shadow-2xl"><h2 className="text-lg font-semibold text-slate-900">删除当前对话？</h2><p className="mt-2 text-sm leading-6 text-slate-600">“{active.title}”将从对话列表移除。已经确认的记忆、复盘和报告不会被删除。</p><div className="mt-6 flex justify-end gap-2"><button onClick={() => setDeleteOpen(false)} className="rounded-lg border border-slate-200 px-4 py-2 text-sm">取消</button><button onClick={() => void removeActive()} className="rounded-lg bg-rose-600 px-4 py-2 text-sm font-semibold text-white">确认删除</button></div></div></div> : null}
  </PageShell>;
}
