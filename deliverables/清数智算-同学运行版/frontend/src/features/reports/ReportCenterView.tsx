"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  Archive,
  CalendarDays,
  Clipboard,
  Download,
  FileBarChart2,
  FileText,
  Loader2,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  X,
} from "lucide-react";

import { showToast } from "@/components/ui/Toast";
import {
  archiveReport,
  createCandidateBacktestReport,
  createCandidateReport,
  downloadReportPdf,
  generateReport,
  getCandidateBatch,
  restoreReport,
  searchStocks,
} from "@/lib/api";
import type { ReportItem, StockSearchResult } from "@/types";

export type ReportCategory =
  "daily_candidate" | "stock_research" | "strategy_validation";
export type ReportDetail = ReportItem & {
  content_markdown: string;
  content_json?: unknown;
};

const TABS: Array<{ key: ReportCategory; label: string }> = [
  { key: "daily_candidate", label: "每日候选报告" },
  { key: "stock_research", label: "单股研究摘要" },
  { key: "strategy_validation", label: "策略验证报告" },
];

const categoryLabel = (category?: string) =>
  TABS.find((item) => item.key === category)?.label || "研究报告";
const statusLabel = (item: ReportItem) =>
  item.generation_status === "partial" ||
  item.report_data_status === "data_quality_limited"
    ? "部分数据可用"
    : item.generation_status === "failed"
      ? "生成失败"
      : "已生成";
const statusClass = (item: ReportItem) =>
  item.generation_status === "partial" ||
  item.report_data_status === "data_quality_limited"
    ? "bg-amber-50 text-amber-700"
    : item.generation_status === "failed"
      ? "bg-rose-50 text-rose-700"
      : "bg-emerald-50 text-emerald-700";

function markdownBlocks(markdown: string) {
  return markdown
    .split(/\n{2,}/)
    .map((block) => block.trim())
    .filter((block) => block && block !== "---")
    .map((block, index) => {
      const lines = block.split("\n");
      if (lines[0].startsWith("# ")) return null;
      const presentLine = (line: string) =>
        line
          .replace(/^[-\s>]+/, "")
          .replace(/^报告类型:\s*STOCK$/i, "报告类型：单股研究摘要")
          .replace(/^报告类型:\s*DAILY_CANDIDATE$/i, "报告类型：每日候选报告")
          .replace(/^报告类型:\s*STRATEGY$/i, "报告类型：策略验证报告")
          .replace(/^生成时间:\s*/, "生成时间：")
          .replace(/^数据截至:\s*/, "数据截至：")
          .replace(/^数据来源:\s*/, "数据来源：")
          .replace(/^数据口径:\s*/, "数据口径：")
          .replace(/^实盘状态:\s*/, "实盘状态：")
          .replace(/^免责声明:\s*/, "免责声明：")
          .replace(/^报告生成时间:\s*/, "报告生成时间：");
      if (lines[0].startsWith("## "))
        return (
          <section
            key={index}
            className="border-t border-slate-200 pt-5 first:border-t-0 first:pt-0"
          >
            <h3 className="mb-3 text-[15px] font-bold tracking-[0.02em] text-slate-900">
              {lines[0].slice(3)}
            </h3>
            <div className="space-y-2 text-sm leading-7 text-slate-700">
              {lines
                .slice(1)
                .filter((line) => line !== "---")
                .map((line, lineIndex) => (
                  <p
                    key={lineIndex}
                    className="pl-3 before:-ml-3 before:mr-2 before:text-primary-500 before:content-['•']"
                  >
                    {presentLine(line)}
                  </p>
                ))}
            </div>
          </section>
        );
      return (
        <div
          key={index}
          className="space-y-2 text-[15px] leading-7 text-slate-700"
        >
          {lines
            .filter((line) => line !== "---")
            .map((line, lineIndex) => (
              <p key={lineIndex}>{presentLine(line)}</p>
            ))}
        </div>
      );
    });
}

type SnapshotScenario = {
  horizon?: string;
  sample_size?: number;
  return_p20?: number | null;
  return_p50?: number | null;
  return_p80?: number | null;
  up_ratio?: number | null;
  result_status?: string;
};
type SnapshotCandidate = {
  id?: number;
  symbol?: string;
  name?: string;
  sector?: string | null;
  rank?: number;
  role?: string | null;
  total_score?: number | null;
  positive_reasons?: string[];
  risk_reasons?: string[];
  scenarios?: SnapshotScenario[];
};

const horizonLabel = (value?: string) =>
  ({
    NEXT_OPEN: "隔夜跳空表现",
    "T+3": "持有 3 日",
    "T+5": "持有 5 日",
    "T+10": "持有 10 日",
  })[value || ""] || "观察周期";
const percent = (value?: number | null) =>
  value == null || !Number.isFinite(value)
    ? "--"
    : `${value >= 0 ? "+" : ""}${(value * 100).toFixed(2)}%`;

function StructuredDailyCandidateReport({
  content,
}: {
  content: Record<string, unknown>;
}) {
  const candidates = Array.isArray(content.items)
    ? (content.items as SnapshotCandidate[])
    : [];
  if (!candidates.length) return null;
  return (
    <div className="space-y-6" data-testid="structured-daily-candidate-report">
      <section className="rounded-xl border border-primary-100 bg-primary-50/40 p-4">
        <h3 className="text-sm font-bold text-slate-900">报告摘要</h3>
        <dl className="mt-3 grid gap-3 text-xs text-slate-600 sm:grid-cols-3">
          <div>
            <dt className="text-slate-400">候选批次</dt>
            <dd className="mt-1 font-semibold text-slate-800">
              #{String(content.batch_id || "--")}
            </dd>
          </div>
          <div>
            <dt className="text-slate-400">策略版本</dt>
            <dd className="mt-1 font-semibold text-slate-800">
              {String(content.strategy_version || "--")}
            </dd>
          </div>
          <div>
            <dt className="text-slate-400">数据截止</dt>
            <dd className="mt-1 font-semibold text-slate-800">
              {String(content.data_as_of || "--")}
            </dd>
          </div>
        </dl>
      </section>
      <section>
        <div className="flex items-end justify-between gap-3">
          <div>
            <p className="text-xs font-semibold text-primary-700">
              候选研究快照
            </p>
            <h3 className="mt-1 text-lg font-bold text-slate-950">
              本批次共 {candidates.length} 只候选
            </h3>
          </div>
          <span className="text-xs text-slate-400">生成后数据不改写</span>
        </div>
        <div className="mt-4 space-y-4">
          {candidates.map((candidate, index) => (
            <article
              key={candidate.id || candidate.symbol || index}
              className="rounded-xl border border-slate-200 p-4"
            >
              <header className="flex flex-wrap items-start justify-between gap-3">
                <div className="flex items-start gap-3">
                  <span className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-primary-500 text-xs font-bold text-white">
                    {candidate.rank || index + 1}
                  </span>
                  <div>
                    <h4 className="font-bold text-slate-900">
                      {candidate.name || "名称待补"}{" "}
                      <span className="font-mono text-sm font-normal text-slate-400">
                        {candidate.symbol || "--"}
                      </span>
                    </h4>
                    <p className="mt-1 text-xs text-slate-500">
                      {candidate.sector || "板块待补"} ·{" "}
                      {candidate.role || "候选角色待补"}
                    </p>
                  </div>
                </div>
                <div className="text-right">
                  <p className="text-[11px] text-slate-400">规则综合分</p>
                  <p className="text-xl font-bold text-primary-600">
                    {candidate.total_score == null
                      ? "--"
                      : candidate.total_score.toFixed(1)}
                  </p>
                </div>
              </header>
              <div className="mt-4 grid gap-4 lg:grid-cols-[minmax(0,.9fr)_minmax(0,1.4fr)]">
                <div>
                  <h5 className="text-xs font-bold text-slate-700">
                    核心入选依据
                  </h5>
                  <ul className="mt-2 space-y-1.5 text-sm leading-6 text-slate-600">
                    {(candidate.positive_reasons || [])
                      .slice(0, 3)
                      .map((reason) => (
                        <li key={reason} className="flex gap-2">
                          <span className="text-primary-500">•</span>
                          <span>{reason}</span>
                        </li>
                      ))}
                  </ul>
                  {candidate.risk_reasons?.length ? (
                    <div className="mt-3 rounded-lg bg-amber-50 p-2.5 text-xs leading-5 text-amber-800">
                      <b>主要风险：</b>
                      {candidate.risk_reasons.join("；")}
                    </div>
                  ) : null}
                </div>
                <div>
                  <h5 className="text-xs font-bold text-slate-700">
                    历史相同条件收益分布
                  </h5>
                  <div className="mt-2 grid gap-2 sm:grid-cols-2">
                    {(candidate.scenarios || []).map((scenario) => (
                      <div
                        key={scenario.horizon}
                        className="rounded-lg border border-slate-100 bg-slate-50/70 p-3"
                      >
                        <div className="flex items-center justify-between">
                          <b className="text-xs text-slate-800">
                            {horizonLabel(scenario.horizon)}
                          </b>
                          <span className="text-[10px] text-slate-400">
                            样本 {scenario.sample_size ?? 0}
                          </span>
                        </div>
                        {scenario.result_status === "available" &&
                        (scenario.sample_size || 0) >= 30 ? (
                          <>
                            <p className="mt-2 font-mono text-sm font-semibold text-slate-800">
                              {percent(scenario.return_p20)} ～{" "}
                              {percent(scenario.return_p80)}
                            </p>
                            <p className="mt-1 text-[11px] text-slate-500">
                              中位数 {percent(scenario.return_p50)} · 正收益占比{" "}
                              {scenario.up_ratio == null
                                ? "--"
                                : `${(scenario.up_ratio * 100).toFixed(1)}%`}
                            </p>
                          </>
                        ) : (
                          <p className="mt-2 text-xs text-amber-700">
                            {scenario.result_status === "sample_insufficient"
                              ? "历史样本不足"
                              : "暂不可用"}
                          </p>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </article>
          ))}
        </div>
      </section>
      <section className="rounded-xl border border-amber-100 bg-amber-50/60 p-4 text-xs leading-6 text-amber-900">
        <b>风险声明：</b>
        历史相同条件收益分布不代表未来表现。本报告仅用于研究辅助，不构成投资建议，也不会自动执行交易。
      </section>
    </div>
  );
}

function ReportBody({ detail }: { detail: ReportDetail }) {
  const content = detail.content_json;
  if (
    content &&
    typeof content === "object" &&
    !Array.isArray(content) &&
    Array.isArray((content as Record<string, unknown>).items)
  )
    return (
      <StructuredDailyCandidateReport
        content={content as Record<string, unknown>}
      />
    );
  return (
    <div className="space-y-5">{markdownBlocks(detail.content_markdown)}</div>
  );
}

export function ReportCenterView({
  items,
  selected,
  detail,
  loading,
  error,
  previewMode,
  archived,
  onSelect,
  onRefresh,
  onGenerate,
  onArchivedChange,
}: {
  items: ReportItem[];
  selected: ReportItem | null;
  detail: ReportDetail | null;
  loading: boolean;
  error: string | null;
  previewMode: boolean;
  archived: boolean;
  onSelect: (item: ReportItem | null) => void;
  onRefresh: () => void;
  onGenerate: () => Promise<void>;
  onArchivedChange: (value: boolean) => void;
}) {
  const [category, setCategory] = useState<ReportCategory>("daily_candidate");
  const [keyword, setKeyword] = useState("");
  const [status, setStatus] = useState("all");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [reportKind, setReportKind] =
    useState<ReportCategory>("daily_candidate");
  const [stockSymbol, setStockSymbol] = useState("");
  const [stockQuery, setStockQuery] = useState("");
  const [stockResults, setStockResults] = useState<StockSearchResult[]>([]);
  const [stockSearching, setStockSearching] = useState(false);
  const [generationError, setGenerationError] = useState<string | null>(null);
  const [generating, setGenerating] = useState(false);
  const [archiving, setArchiving] = useState(false);
  const [archiveConfirmOpen, setArchiveConfirmOpen] = useState(false);
  const drawerWasOpen = useRef(false);
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const initialCategory = params.get("category");
    if (
      initialCategory === "daily_candidate" ||
      initialCategory === "stock_research" ||
      initialCategory === "strategy_validation"
    )
      setCategory(initialCategory);
    setKeyword(params.get("q") || "");
    setStatus(params.get("status") || "all");
  }, []);
  useEffect(() => {
    if (drawerOpen && !drawerWasOpen.current) {
      setReportKind(category);
      setStockSymbol("");
      setStockQuery("");
      setStockResults([]);
      setGenerationError(null);
    }
    drawerWasOpen.current = drawerOpen;
  }, [category, drawerOpen]);
  useEffect(() => {
    if (
      !drawerOpen ||
      reportKind !== "stock_research" ||
      stockSymbol ||
      !stockQuery.trim()
    ) {
      setStockResults([]);
      setStockSearching(false);
      return;
    }
    let cancelled = false;
    const timer = window.setTimeout(() => {
      setStockSearching(true);
      searchStocks(stockQuery.trim())
        .then((results) => {
          if (!cancelled) setStockResults(results.slice(0, 8));
        })
        .catch(() => {
          if (!cancelled) setStockResults([]);
        })
        .finally(() => {
          if (!cancelled) setStockSearching(false);
        });
    }, 250);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [drawerOpen, reportKind, stockQuery, stockSymbol]);
  const syncUrl = (key: string, value: string, defaultValue = "") => {
    if (typeof window === "undefined") return;
    const next = new URLSearchParams(window.location.search);
    if (!value || value === defaultValue) next.delete(key);
    else next.set(key, value);
    window.history.replaceState(
      null,
      "",
      "/reports" + (next.size ? "?" + next.toString() : ""),
    );
  };
  const hasActiveFilter = Boolean(keyword || status !== "all");
  const filtered = useMemo(
    () =>
      items.filter(
        (item) =>
          (item.category || "stock_research") === category &&
          (!keyword ||
            (
              item.title +
              " " +
              (item.stock_code || "") +
              " " +
              (item.stock_name || "")
            )
              .toLowerCase()
              .includes(keyword.toLowerCase())) &&
          (status === "all" || statusLabel(item) === status),
      ),
    [items, category, keyword, status],
  );
  useEffect(() => {
    if (filtered.length === 0) {
      if (selected) onSelect(null);
      return;
    }
    if (!selected || !filtered.some((item) => item.id === selected.id))
      onSelect(filtered[0]);
  }, [filtered, onSelect, selected]);
  const clearFilters = () => {
    setKeyword("");
    setStatus("all");
    syncUrl("q", "");
    syncUrl("status", "", "all");
  };

  const copyLink = async () => {
    if (!selected || typeof window === "undefined") return;
    await navigator.clipboard.writeText(
      window.location.origin + "/reports/" + selected.id,
    );
    showToast("success", "报告链接已复制。");
  };
  const exportPdf = async () => {
    if (!selected || previewMode) return;
    try {
      await downloadReportPdf(
        selected.id,
        (selected.title || "研究报告") + ".pdf",
      );
      showToast("success", "PDF 报告下载已开始。");
    } catch (cause) {
      showToast(
        "error",
        cause instanceof Error ? cause.message : "PDF 导出失败。",
      );
    }
  };
  const archiveSelected = async () => {
    if (!selected || previewMode || archived) return;
    setArchiving(true);
    try {
      await archiveReport(selected.id);
      showToast("success", "报告已归档，可在“已归档”中查看。");
      setArchiveConfirmOpen(false);
      onSelect(null);
      onRefresh();
    } catch (cause) {
      showToast(
        "error",
        cause instanceof Error ? cause.message : "报告归档失败。",
      );
    } finally {
      setArchiving(false);
    }
  };
  const restoreSelected = async () => {
    if (!selected || previewMode || !archived) return;
    setArchiving(true);
    try {
      await restoreReport(selected.id);
      showToast("success", "报告已恢复到当前报告目录。");
      onSelect(null);
      onArchivedChange(false);
    } catch (cause) {
      showToast(
        "error",
        cause instanceof Error ? cause.message : "报告恢复失败。",
      );
    } finally {
      setArchiving(false);
    }
  };
  const submitGenerate = async () => {
    if (previewMode) return;
    setGenerationError(null);
    setGenerating(true);
    try {
      if (reportKind === "daily_candidate") {
        const batch = await getCandidateBatch({
          portfolio_mode: "concentrated",
        });
        if (!batch.id || !["ready", "partial"].includes(batch.status))
          throw new Error("当前没有可生成报告的已持久化候选批次。");
        await createCandidateReport(batch.id);
      } else if (reportKind === "stock_research") {
        if (!/^\d{6}$/.test(stockSymbol))
          throw new Error("请输入 6 位 A 股代码。");
        await generateReport({
          report_type: "STOCK",
          stock_symbol: stockSymbol,
          style: "research_summary",
        });
      } else {
        await createCandidateBacktestReport();
      }
      showToast("success", "报告已生成并保存为不可改写的快照。");
      setKeyword("");
      setStatus("all");
      syncUrl("q", "");
      syncUrl("status", "", "all");
      setDrawerOpen(false);
      await onGenerate();
      setCategory(reportKind);
      syncUrl("category", reportKind, "daily_candidate");
      setStockSymbol("");
      setStockQuery("");
      setStockResults([]);
    } catch (cause) {
      const message = cause instanceof Error ? cause.message : "报告生成失败。";
      setGenerationError(message);
      showToast("error", message);
    } finally {
      setGenerating(false);
    }
  };

  return (
    <>
      <section className="border-y border-slate-200 bg-white px-4 py-3">
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-xs text-slate-600">
          <span>
            <b className="text-slate-800">研究范围：</b>
            <em className="not-italic text-primary-700">A股</em>
          </span>
          <span className="hidden text-slate-200 sm:inline">|</span>
          <span>
            <b className="text-slate-800">数据截止：</b>
            {selected?.data_as_of || items[0]?.data_as_of || "暂未确认"}
          </span>
          <span className="hidden text-slate-200 sm:inline">|</span>
          <span>
            <b className="text-slate-800">报告数量：</b>
            {items.length} 份
          </span>
          <span className="hidden text-slate-200 sm:inline">|</span>
          <span>
            <b className="text-slate-800">报告口径：</b>生成时快照
          </span>
        </div>
      </section>
      <section className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
        <div
          className="flex max-w-full overflow-x-auto"
          role="tablist"
          aria-label="报告类型"
        >
          {TABS.map((tab) => (
            <button
              key={tab.key}
              role="tab"
              aria-selected={category === tab.key}
              onClick={() => {
                setCategory(tab.key);
                syncUrl("category", tab.key, "daily_candidate");
              }}
              className={
                "whitespace-nowrap rounded-lg px-3 py-2 text-xs font-semibold transition " +
                (category === tab.key
                  ? "bg-primary-500 text-white shadow-sm"
                  : "text-slate-600 hover:bg-white")
              }
            >
              {tab.label}
            </button>
          ))}
        </div>
        <button
          onClick={() => {
            setGenerationError(null);
            setDrawerOpen(true);
          }}
          className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-primary-500 px-3 text-xs font-semibold text-white shadow-sm hover:bg-primary-600"
        >
          <Plus className="h-4 w-4" />
          生成报告
        </button>
      </section>
      <section className="report-workspace min-h-[620px]">
        <aside
          className={
            "report-catalogue border border-slate-200 bg-white " +
            (selected ? "max-lg:hidden" : "")
          }
          aria-label="报告列表"
        >
          <div className="report-catalogue-heading">
            <div>
              <p className="text-[11px] font-semibold tracking-[0.12em] text-primary-700">
                研究报告
              </p>
              <h2>报告目录</h2>
            </div>
            <span>{archived ? "已归档" : "当前"}</span>
          </div>
          <div className="space-y-2">
            <label className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
              <input
                value={keyword}
                onChange={(event) => {
                  setKeyword(event.target.value);
                  syncUrl("q", event.target.value);
                }}
                placeholder="搜索报告、股票代码"
                className="h-9 w-full rounded-lg border border-slate-200 pl-8 pr-2 text-xs outline-none focus:border-primary-400"
              />
            </label>
            <div className="grid grid-cols-[1fr_auto] gap-2">
              <select
                value={status}
                onChange={(event) => {
                  setStatus(event.target.value);
                  syncUrl("status", event.target.value, "all");
                }}
                className="h-9 min-w-0 rounded-lg border border-slate-200 bg-white px-2 text-xs text-slate-600"
              >
                <option value="all">全部状态</option>
                <option value="已生成">已生成</option>
                <option value="部分数据可用">部分数据可用</option>
                <option value="生成失败">生成失败</option>
              </select>
              <button
                onClick={onRefresh}
                title="刷新报告列表"
                className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-slate-200 text-slate-500 hover:text-primary-600"
              >
                <RefreshCw
                  className={"h-4 w-4 " + (loading ? "animate-spin" : "")}
                />
              </button>
            </div>
            {!previewMode ? (
              <button
                onClick={() => onArchivedChange(!archived)}
                className={
                  "w-full rounded-lg border px-3 py-2 text-left text-xs font-medium " +
                  (archived
                    ? "border-primary-300 bg-primary-50 text-primary-700"
                    : "border-slate-200 text-slate-600 hover:border-primary-200")
                }
              >
                {archived ? "查看未归档报告" : "查看已归档报告"}
              </button>
            ) : null}
          </div>
          <div className="mt-3 space-y-2">
            {hasActiveFilter ? (
              <div className="flex items-center justify-between px-1 py-1 text-[11px] text-slate-500">
                <span>
                  已筛选 {filtered.length} / {items.length} 份
                  {keyword ? ` · “${keyword}”` : ""}
                </span>
                <button
                  onClick={clearFilters}
                  className="font-medium text-primary-700 hover:underline"
                >
                  清除
                </button>
              </div>
            ) : null}
            {loading ? (
              <p className="px-2 py-8 text-center text-sm text-slate-500">
                正在读取已生成报告…
              </p>
            ) : error ? (
              <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs leading-5 text-rose-700">
                报告列表加载失败：{error}
                <button
                  onClick={onRefresh}
                  className="mt-2 block font-semibold underline"
                >
                  重试
                </button>
              </div>
            ) : filtered.length === 0 ? (
              <div className="px-2 py-10 text-center text-sm text-slate-500">
                {archived
                  ? "暂无已归档报告。"
                  : "暂无" + categoryLabel(category) + "。"}
                <span className="mt-1 block text-xs">
                  正式页面仅展示服务端已持久化的报告快照，不会用预览数据补齐。
                </span>
              </div>
            ) : (
              filtered.map((item) => (
                <button
                  key={item.id}
                  onClick={() => onSelect(item)}
                  className={
                    "w-full rounded-xl border p-3 text-left transition " +
                    (selected?.id === item.id
                      ? "border-primary-300 bg-primary-50/70"
                      : "border-slate-100 hover:border-primary-200 hover:bg-slate-50")
                  }
                >
                  <div className="flex items-start justify-between gap-2">
                    <span className="text-sm font-semibold text-slate-800">
                      {item.title}
                    </span>
                    <span
                      className={
                        "shrink-0 rounded-full px-2 py-0.5 text-[10px] font-semibold " +
                        statusClass(item)
                      }
                    >
                      {statusLabel(item)}
                    </span>
                  </div>
                  <p className="mt-1 line-clamp-2 text-xs leading-5 text-slate-500">
                    {item.summary}
                  </p>
                  <p className="mt-2 text-[11px] text-slate-400">
                    {item.report_date} · {categoryLabel(item.category)}
                    {item.source_batch_id
                      ? " · 批次 #" + item.source_batch_id
                      : ""}
                  </p>
                </button>
              ))
            )}
          </div>
        </aside>
        <article
          className={
            "report-reader border border-slate-200 bg-white " +
            (selected ? "block" : "max-lg:hidden")
          }
          aria-label="报告阅读器"
        >
          {!selected ? (
            <div className="flex h-full min-h-[420px] flex-col items-center justify-center px-6 text-center">
              <FileText className="h-10 w-10 text-primary-200" />
              <h2 className="mt-4 text-base font-semibold text-slate-800">
                选择一份报告开始阅读
              </h2>
              <p className="mt-2 max-w-sm text-sm leading-6 text-slate-500">
                报告详情固定读取该报告生成时保存的快照；正式环境无数据时不会回退到预览样本。
              </p>
            </div>
          ) : (
            <>
              <header className="border-b border-slate-100 px-5 py-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <button
                      onClick={() => onSelect(null)}
                      className="mb-2 inline-flex items-center gap-1 text-xs text-primary-700 lg:hidden"
                    >
                      返回列表
                    </button>
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-lg font-bold text-slate-900">
                        {selected.title}
                      </h2>
                      <span
                        className={
                          "rounded-full px-2 py-0.5 text-[10px] font-semibold " +
                          statusClass(selected)
                        }
                      >
                        {statusLabel(selected)}
                      </span>
                    </div>
                    <p className="mt-1 text-xs text-slate-500">
                      报告类型：{categoryLabel(selected.category)} · 研究日期：
                      {selected.report_date} · 数据截止：
                      {selected.data_as_of || "暂未确认"}
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <button
                      onClick={() => setDrawerOpen(true)}
                      className="inline-flex h-8 items-center gap-1 rounded-lg bg-primary-500 px-2.5 text-xs font-semibold text-white"
                    >
                      <FileText className="h-3.5 w-3.5" />
                      生成新报告
                    </button>
                    <button
                      onClick={() => void copyLink()}
                      className="inline-flex h-8 items-center gap-1 rounded-lg border border-slate-200 px-2.5 text-xs text-slate-600"
                    >
                      <Clipboard className="h-3.5 w-3.5" />
                      复制链接
                    </button>
                    <Link
                      href={"/reports/" + selected.id}
                      className="inline-flex h-8 items-center gap-1 rounded-lg border border-slate-200 px-2.5 text-xs text-slate-600"
                    >
                      <FileBarChart2 className="h-3.5 w-3.5" />
                      独立阅读
                    </Link>
                    {!previewMode && !archived ? (
                      <button
                        disabled={archiving}
                        onClick={() => setArchiveConfirmOpen(true)}
                        className="inline-flex h-8 items-center gap-1 rounded-lg border border-amber-200 px-2.5 text-xs text-amber-700 disabled:opacity-60"
                      >
                        <Archive className="h-3.5 w-3.5" />
                        归档
                      </button>
                    ) : null}
                    {!previewMode && archived ? (
                      <button
                        disabled={archiving}
                        onClick={() => void restoreSelected()}
                        className="inline-flex h-8 items-center gap-1 rounded-lg border border-primary-200 px-2.5 text-xs text-primary-700 disabled:opacity-60"
                      >
                        <RotateCcw className="h-3.5 w-3.5" />
                        {archiving ? "恢复中" : "取消归档"}
                      </button>
                    ) : null}
                    {!previewMode ? (
                      <button
                        onClick={() => void exportPdf()}
                        className="inline-flex h-8 items-center gap-1 rounded-lg border border-slate-200 px-2.5 text-xs text-slate-600"
                      >
                        <Download className="h-3.5 w-3.5" />
                        导出PDF
                      </button>
                    ) : null}
                  </div>
                </div>
              </header>
              <div className="max-h-[680px] overflow-y-auto px-5 py-5">
                <div className="mb-5 rounded-lg bg-slate-50 p-3 text-xs leading-5 text-slate-600">
                  <b className="text-slate-800">快照说明：</b>
                  报告关联的候选批次、策略版本和数据截止时间在生成时固定保存。历史表现不代表未来，不自动交易。
                </div>
                {detail ? (
                  <ReportBody detail={detail} />
                ) : (
                  <div className="py-16 text-center text-sm text-slate-500">
                    <Loader2 className="mx-auto mb-3 h-5 w-5 animate-spin text-primary-500" />
                    正在加载报告快照…
                  </div>
                )}
              </div>
            </>
          )}
        </article>
      </section>
      {archiveConfirmOpen && selected ? (
        <div
          className="fixed inset-0 z-[90] flex items-center justify-center bg-slate-950/30 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="确认归档报告"
        >
          <section className="w-full max-w-sm rounded-xl bg-white p-5 shadow-2xl">
            <h2 className="text-base font-bold text-slate-900">确认归档这份报告？</h2>
            <p className="mt-2 text-sm leading-6 text-slate-600">
              “{selected.title}”将从当前目录移到已归档报告，报告快照不会删除，可随时恢复。
            </p>
            <footer className="mt-5 flex justify-end gap-2">
              <button disabled={archiving} onClick={() => setArchiveConfirmOpen(false)} className="rounded-lg border border-slate-200 px-3 py-2 text-xs text-slate-600">取消</button>
              <button disabled={archiving} onClick={() => void archiveSelected()} className="inline-flex items-center gap-1 rounded-lg bg-amber-500 px-3 py-2 text-xs font-semibold text-white disabled:opacity-60">
                {archiving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Archive className="h-4 w-4" />}
                {archiving ? "归档中" : "确认归档"}
              </button>
            </footer>
          </section>
        </div>
      ) : null}
      {drawerOpen ? (
        <div
          className="fixed inset-0 z-[80] flex items-center justify-center bg-slate-950/30 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="生成报告"
        >
          <section className="w-full max-w-md rounded-xl bg-white p-5 shadow-2xl">
            <header className="flex items-start justify-between gap-3">
              <div>
                <h2 className="text-base font-bold text-slate-900">
                  生成研究报告
                </h2>
                <p className="mt-1 text-xs leading-5 text-slate-500">
                  生成后固定保存来源批次和数据截止快照，不覆盖历史报告。
                </p>
              </div>
              <button
                onClick={() => setDrawerOpen(false)}
                className="rounded-lg p-1 text-slate-500"
                aria-label="关闭生成报告"
              >
                <X className="h-4 w-4" />
              </button>
            </header>
            <div className="mt-4 space-y-3">
              <select
                value={reportKind}
                onChange={(event) => {
                  setReportKind(event.target.value as ReportCategory);
                  setGenerationError(null);
                  setStockSymbol("");
                  setStockQuery("");
                }}
                className="w-full"
              >
                <option value="daily_candidate">每日候选报告</option>
                <option value="stock_research">单股研究摘要</option>
                <option value="strategy_validation">策略验证报告</option>
              </select>
              {reportKind === "stock_research" ? (
                <div className="space-y-2">
                  <label className="block text-xs font-medium text-slate-700">
                    选择A股股票
                    <input
                      aria-label="选择A股股票"
                      value={stockQuery}
                      onChange={(event) => {
                        const value = event.target.value;
                        setStockQuery(value);
                        setStockSymbol(
                          /^\d{6}$/.test(value.trim()) ? value.trim() : "",
                        );
                        setGenerationError(null);
                      }}
                      placeholder="输入股票名称或6位代码"
                      className="mt-1.5 w-full rounded-lg border border-slate-200 px-3 py-2.5 text-sm outline-none focus:border-primary-400"
                    />
                  </label>
                  {stockSearching ? (
                    <p className="text-xs text-slate-500">正在搜索A股股票…</p>
                  ) : null}
                  {stockResults.length ? (
                    <div className="max-h-44 overflow-y-auto rounded-lg border border-slate-200">
                      {stockResults.map((stock) => (
                        <button
                          key={stock.symbol}
                          type="button"
                          onClick={() => {
                            setStockSymbol(stock.symbol);
                            setStockQuery(`${stock.name} ${stock.symbol}`);
                            setStockResults([]);
                          }}
                          className="flex w-full items-center justify-between border-b border-slate-100 px-3 py-2.5 text-left text-sm last:border-0 hover:bg-primary-50"
                        >
                          <span>
                            <b>{stock.name}</b>
                            <span className="ml-2 font-mono text-slate-500">
                              {stock.symbol}
                            </span>
                          </span>
                          <span className="text-xs text-slate-400">
                            {stock.industry || "行业待补"}
                          </span>
                        </button>
                      ))}
                    </div>
                  ) : null}
                  {stockSymbol ? (
                    <p className="text-xs font-medium text-emerald-700">
                      已选择A股代码：{stockSymbol}
                    </p>
                  ) : stockQuery.trim() &&
                    !stockSearching &&
                    !stockResults.length ? (
                    <p className="text-xs text-amber-700">
                      请输入6位代码，或从搜索结果中选择股票。
                    </p>
                  ) : null}
                </div>
              ) : null}
              <p className="text-xs leading-5 text-slate-500">
                {reportKind === "daily_candidate"
                  ? "使用当前已持久化的集中候选批次。"
                  : reportKind === "stock_research"
                    ? "使用所选股票当前可用且可追溯的研究快照。"
                    : "使用当前策略验证真实汇总生成。"}
              </p>
              {generationError ? (
                <p
                  role="alert"
                  className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs leading-5 text-rose-700"
                >
                  {generationError}
                </p>
              ) : null}
            </div>
            <footer className="mt-5 flex justify-end gap-2">
              <button
                onClick={() => setDrawerOpen(false)}
                className="rounded-lg border border-slate-200 px-3 py-2 text-xs text-slate-600"
              >
                取消
              </button>
              <button
                disabled={
                  generating ||
                  (reportKind === "stock_research" &&
                    !/^\d{6}$/.test(stockSymbol))
                }
                onClick={() => void submitGenerate()}
                className="inline-flex items-center gap-1 rounded-lg bg-primary-500 px-3 py-2 text-xs font-semibold text-white disabled:cursor-not-allowed disabled:opacity-50"
              >
                {generating ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <CalendarDays className="h-4 w-4" />
                )}
                {generating ? "生成中" : "确认生成"}
              </button>
            </footer>
          </section>
        </div>
      ) : null}
    </>
  );
}
