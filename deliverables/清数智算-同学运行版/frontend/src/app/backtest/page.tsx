"use client";

import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";

import PageShell from "@/components/layout/PageShell";
import { SkeletonCard } from "@/components/ui/Skeleton";
import { getStrategyValidationReplay, getStrategyValidationReplays, getStrategyValidationSummary } from "@/lib/api";
import { isStrategyValidationPreviewEnabled } from "@/features/strategy-validation/validation-mode";
import {
  HistoricalReplaySection,
  ReplayCandidateDrawer,
  StatisticsReadinessPanel,
  ValidationCapabilityNotice,
  ValidationErrorState,
  ValidationSummaryCards,
} from "@/features/strategy-validation/StrategyValidationView";
import {
  getStrategyValidationPreviewReplay,
  STRATEGY_VALIDATION_PREVIEW_NOTICE,
  STRATEGY_VALIDATION_PREVIEW_REPLAYS,
  STRATEGY_VALIDATION_PREVIEW_SUMMARY,
} from "@/features/strategy-validation/preview-data";
import type { StrategyValidationReplay, StrategyValidationReplayItem, StrategyValidationReplayOption, StrategyValidationSummary } from "@/types";
import { useResourceAutoRefresh } from "@/lib/useResourceAutoRefresh";

export default function BacktestPage() {
  const searchParams = useSearchParams();
  const appEnv = process.env.NEXT_PUBLIC_APP_ENV || "production";
  const previewMode = isStrategyValidationPreviewEnabled(appEnv, searchParams.get("preview"));
  const [portfolioMode, setPortfolioMode] = useState<"concentrated" | "diversified">("concentrated");
  const [summary, setSummary] = useState<StrategyValidationSummary | null>(null);
  const [replays, setReplays] = useState<StrategyValidationReplayOption[]>([]);
  const [selectedBatchId, setSelectedBatchId] = useState<number | null>(null);
  const [replay, setReplay] = useState<StrategyValidationReplay | null>(null);
  const [selectedItem, setSelectedItem] = useState<StrategyValidationReplayItem | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);

  const load = useCallback(async () => {
    setLoading(true); setError(null);
    try {
      if (previewMode) {
        const options = STRATEGY_VALIDATION_PREVIEW_REPLAYS.filter((item) => item.portfolio_mode === portfolioMode);
        const batchId = options[0]?.batch_id ?? null;
        setSummary({ ...STRATEGY_VALIDATION_PREVIEW_SUMMARY, metadata: { ...STRATEGY_VALIDATION_PREVIEW_SUMMARY.metadata, portfolio_mode: portfolioMode } });
        setReplays(options); setSelectedBatchId(batchId); setReplay(batchId ? getStrategyValidationPreviewReplay(batchId) : null);
        return;
      }
      const [nextSummary, nextReplays] = await Promise.all([getStrategyValidationSummary({ portfolio_mode: portfolioMode }), getStrategyValidationReplays(portfolioMode)]);
      const batchId = nextReplays.items[0]?.batch_id ?? null;
      setSummary(nextSummary); setReplays(nextReplays.items); setSelectedBatchId(batchId); setReplay(batchId ? await getStrategyValidationReplay(batchId) : null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "策略验证数据加载失败"); setSummary(null); setReplays([]); setReplay(null);
    } finally { setLoading(false); }
  }, [portfolioMode, previewMode]);
  useEffect(() => { void load(); }, [load]);
  useResourceAutoRefresh(() => { void load(); }, { disabled: previewMode, intervalMs: 60_000 });

  const selectBatch = async (batchId: number) => {
    setSelectedBatchId(batchId); setReplay(null);
    try { setReplay(previewMode ? getStrategyValidationPreviewReplay(batchId) : await getStrategyValidationReplay(batchId)); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "历史批次回放加载失败"); }
  };
  const strategyText = summary?.metadata.strategy_version === "open_gap_rules_v1" ? "隔夜跳空观察规则1.0" : "当前候选规则策略";
  const capability = summary?.validation_stage === "cross_batch_statistics" ? "批次回放可用｜跨批次统计可用" : "批次回放可用｜跨批次统计积累中";

  return <PageShell title="策略验证" badges={<span className="rounded-full border border-primary-200 bg-primary-50 px-2 py-1 text-xs text-primary-700">仅供研究验证，不构成投资建议</span>} subtitle="查看历史候选批次的隔夜跳空观察与T+1开盘后持有结果。" onRefresh={() => void load()} refreshing={loading} hideSearch mobileTitleOffset>
    {previewMode ? <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-sm text-amber-900" data-testid="strategy-validation-preview"><b>预览模式</b>｜{STRATEGY_VALIDATION_PREVIEW_NOTICE}</div> : null}
    <section className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 shadow-sm xl:flex-row xl:items-center xl:justify-between"><div className="flex flex-wrap gap-x-5 gap-y-2 text-xs text-slate-600"><span><b className="text-slate-800">策略：</b>{strategyText}</span><span><b className="text-slate-800">验证范围：</b>{summary?.metadata.validation_start?.slice(0, 10) || "2026-07-10"} 至最新批次</span><span><b className="text-slate-800">当前能力：</b>{capability}</span></div><div className="flex flex-wrap gap-2"><button onClick={() => setPortfolioMode("concentrated")} className={portfolioMode === "concentrated" ? "rounded-lg bg-primary-500 px-3 py-1.5 text-xs font-medium text-white" : "rounded-lg bg-slate-100 px-3 py-1.5 text-xs font-medium text-slate-600"}>主线集中</button><button onClick={() => setPortfolioMode("diversified")} className={portfolioMode === "diversified" ? "rounded-lg bg-primary-500 px-3 py-1.5 text-xs font-medium text-white" : "rounded-lg bg-slate-100 px-3 py-1.5 text-xs font-medium text-slate-600"}>组合分散</button><button onClick={() => setDrawerOpen(true)} className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-primary-700">查看数据口径</button></div></section>
    <ValidationCapabilityNotice />
    {loading ? <div className="grid gap-3 md:grid-cols-3"><SkeletonCard /><SkeletonCard /><SkeletonCard /></div> : error ? <ValidationErrorState onRetry={() => void load()} /> : summary ? <><ValidationSummaryCards summary={summary} /><HistoricalReplaySection replays={replays} replay={replay} selectedBatchId={selectedBatchId} onSelect={(id) => void selectBatch(id)} onOpen={setSelectedItem} /><StatisticsReadinessPanel summary={summary} /></> : null}
    {drawerOpen ? <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label="数据口径"><button className="absolute inset-0 cursor-default bg-slate-950/25" onClick={() => setDrawerOpen(false)} aria-label="关闭数据口径" /><aside className="relative h-full w-full max-w-md overflow-y-auto bg-white p-6 shadow-2xl"><h2 className="text-lg font-semibold text-slate-900">数据口径</h2><p className="mt-4 text-sm leading-7 text-slate-600">正式页面仅读取真实市场的已持久化 A 股合格候选批次；预览内容只用于页面结构和交互验收。</p><button onClick={() => setDrawerOpen(false)} className="mt-6 rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-700">关闭</button></aside></div> : null}
    <ReplayCandidateDrawer item={selectedItem} onClose={() => setSelectedItem(null)} />
  </PageShell>;
}
