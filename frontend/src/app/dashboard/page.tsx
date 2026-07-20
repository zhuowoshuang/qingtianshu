"use client";

import { useEffect, useRef, useState } from "react";

import BoardComparisonPanel from "@/components/dashboard/BoardComparisonPanel";
import FourBoardHeroCards from "@/components/dashboard/FourBoardHeroCards";
import IndustrySentimentPanel from "@/components/dashboard/IndustrySentimentPanel";
import MarketBreadthPanel from "@/components/dashboard/MarketBreadthPanel";
import PriorityByBoardPanel from "@/components/dashboard/PriorityByBoardPanel";
import TodayStrategySummary from "@/components/dashboard/TodayStrategySummary";
import ValuationAndActivityPanel from "@/components/dashboard/ValuationAndActivityPanel";
import PageShell from "@/components/layout/PageShell";
import { SkeletonCard } from "@/components/ui/Skeleton";
import { getDashboardFourBoards } from "@/lib/api";
import { useResourceAutoRefresh } from "@/lib/useResourceAutoRefresh";
import type { DashboardFourBoardsResponse } from "@/types";

function LoadingState() {
  return (
    <>
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2 2xl:grid-cols-4">
        {Array.from({ length: 4 }).map((_, index) => (
          <SkeletonCard key={index} />
        ))}
      </div>
      <div className="grid grid-cols-1 gap-3 xl:grid-cols-[1.18fr_0.92fr]">
        <SkeletonCard />
        <SkeletonCard />
      </div>
      <div className="grid grid-cols-1 gap-3 xl:grid-cols-[1.05fr_0.78fr_0.95fr]">
        <SkeletonCard />
        <SkeletonCard />
        <SkeletonCard />
      </div>
      <SkeletonCard />
    </>
  );
}

export default function DashboardPage() {
  const [data, setData] = useState<DashboardFourBoardsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const hasLoadedRef = useRef(false);

  const loadData = (refresh = false) => {
    setRefreshing(refresh);
    setError(null);

    getDashboardFourBoards(refresh)
      .then(setData)
      .catch((value) => {
        setError(value instanceof Error ? value.message : "首页数据加载失败");
      })
      .finally(() => {
        setLoading(false);
        setRefreshing(false);
      });
  };

  useEffect(() => {
    if (hasLoadedRef.current) return;
    hasLoadedRef.current = true;
    loadData(false);
  }, []);

  useResourceAutoRefresh(() => loadData(false), { resources: ["market-data", "dashboard"] });

  // 任务 A：移动端标题避让。Sidebar 移动端菜单按钮 fixed left-4 top-4 p-2（宽约 36px，right 约 52px），
  // Dashboard 标题起始位置在 PageShell px-4（16px）内会被按钮挤压。
  // 仅在 <640px 给标题 h1 加左侧 padding；>=640px 不生效，零全局副作用。
  // 不改 PageShell/Sidebar：选择器限定为本页 main 内 h1（dashboard 页 main 内只有 PageShell 这一个 h1）。
  useEffect(() => {
    const styleId = "dashboard-mobile-title-safe";
    if (document.getElementById(styleId)) return;
    const styleEl = document.createElement("style");
    styleEl.id = styleId;
    styleEl.textContent = "@media (max-width: 639px) { main h1 { padding-left: 44px; } }";
    document.head.appendChild(styleEl);
    return () => {
      document.getElementById(styleId)?.remove();
    };
  }, []);

  if (loading) {
    return (
      <PageShell title="A股四大板块总览" subtitle="正在加载四大板块聚合结果">
        <LoadingState />
      </PageShell>
    );
  }

  if (error) {
    return (
      <PageShell title="A股四大板块总览" subtitle="首页数据加载失败">
        <div className="rounded-[24px] border border-red-100 bg-white px-6 py-12 text-center shadow-sm">
          <p className="text-sm text-red-600">{error}</p>
          <button
            onClick={() => loadData(true)}
            className="mt-4 rounded-xl bg-slate-900 px-5 py-2 text-sm font-medium text-white transition hover:bg-slate-800"
          >
            重新加载
          </button>
        </div>
      </PageShell>
    );
  }

  if (!data) return null;

  return (
    <PageShell
      title="A股四大板块总览"
      subtitle={`行情截至 ${data.meta.priceAsOf} · 估值截至 ${data.meta.valuationAsOf ?? "--"} · 评分批次 ${data.meta.scoringAsOf ?? "--"}`}
      onRefresh={() => loadData(true)}
      refreshing={refreshing}
    >
      <section className="grid grid-cols-1 gap-3 xl:grid-cols-[1.45fr_0.95fr]">
        <div className="rounded-[20px] border border-slate-200/80 bg-white px-4 py-3 shadow-[0_14px_38px_-28px_rgba(15,23,42,0.22)]">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="rounded-full bg-slate-100 px-2.5 py-1 font-medium text-slate-600">
              行情 {data.meta.priceAsOf}
            </span>
            <span className="rounded-full bg-emerald-50 px-2.5 py-1 font-medium text-emerald-700">
              估值 {data.meta.valuationAsOf ?? "--"}
            </span>
            <span className="rounded-full bg-violet-50 px-2.5 py-1 font-medium text-violet-700">
              评分 {data.meta.scoringAsOf ?? "--"}
            </span>
            <span
              className={`rounded-full px-2.5 py-1 font-medium ${
                data.meta.dataStatus === "ready" ? "bg-sky-50 text-sky-700" : "bg-amber-50 text-amber-700"
              }`}
            >
              {data.meta.dataStatus === "ready" ? "数据就绪" : "部分字段降级"}
            </span>
          </div>
          <p className="mt-2 text-sm leading-6 text-slate-600">
            {data.dataQuality.warnings[0] || "当前页面仅覆盖四大板块，日期差异与缺失字段均按真实可用数据展示。"}
          </p>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div className="rounded-[20px] border border-slate-200/70 bg-white px-4 py-3 shadow-[0_14px_38px_-28px_rgba(15,23,42,0.18)]">
            <p className="text-[11px] text-slate-500">价格覆盖</p>
            <p className="mt-1 text-xl font-semibold tracking-[-0.04em] text-slate-950">
              {(data.dataQuality.priceCoverage * 100).toFixed(1)}%
            </p>
          </div>
          <div className="rounded-[20px] border border-slate-200/70 bg-white px-4 py-3 shadow-[0_14px_38px_-28px_rgba(15,23,42,0.18)]">
            <p className="text-[11px] text-slate-500">评分覆盖</p>
            <p className="mt-1 text-xl font-semibold tracking-[-0.04em] text-slate-950">
              {(data.dataQuality.scoreCoverage * 100).toFixed(1)}%
            </p>
          </div>
        </div>
      </section>

      <FourBoardHeroCards boards={data.boards} />

      <div className="grid grid-cols-1 gap-3 xl:grid-cols-[1.18fr_0.92fr]">
        <BoardComparisonPanel data={data} />
        <TodayStrategySummary data={data} />
      </div>

      <div className="grid grid-cols-1 gap-3 xl:grid-cols-[1.05fr_0.78fr_0.95fr]">
        <IndustrySentimentPanel data={data} />
        <MarketBreadthPanel data={data} />
        <ValuationAndActivityPanel data={data} />
      </div>

      <PriorityByBoardPanel data={data} />

      <section className="rounded-[24px] border border-slate-200/80 bg-white p-4 shadow-[0_18px_50px_-30px_rgba(15,23,42,0.18)]">
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1.15fr_0.85fr]">
          <div>
            <h2 className="text-[20px] font-semibold tracking-[-0.03em] text-slate-950">数据说明</h2>
            <div className="mt-3 space-y-1.5 text-sm leading-6 text-slate-600">
              {data.meta.notes.map((note) => (
                <p key={note}>{note}</p>
              ))}
            </div>
          </div>
          <div>
            <h2 className="text-[20px] font-semibold tracking-[-0.03em] text-slate-950">覆盖情况</h2>
            <div className="mt-3 grid grid-cols-2 gap-3">
              <div className="rounded-[18px] bg-slate-50/85 px-4 py-3">
                <p className="text-xs text-slate-500">价格覆盖</p>
                <p className="mt-1 text-lg font-semibold text-slate-900">{(data.dataQuality.priceCoverage * 100).toFixed(1)}%</p>
              </div>
              <div className="rounded-[18px] bg-slate-50/85 px-4 py-3">
                <p className="text-xs text-slate-500">估值覆盖</p>
                <p className="mt-1 text-lg font-semibold text-slate-900">{(data.dataQuality.valuationCoverage * 100).toFixed(1)}%</p>
              </div>
              <div className="rounded-[18px] bg-slate-50/85 px-4 py-3">
                <p className="text-xs text-slate-500">评分覆盖</p>
                <p className="mt-1 text-lg font-semibold text-slate-900">{(data.dataQuality.scoreCoverage * 100).toFixed(1)}%</p>
              </div>
              <div className="rounded-[18px] bg-slate-50/85 px-4 py-3">
                <p className="text-xs text-slate-500">行业覆盖</p>
                <p className="mt-1 text-lg font-semibold text-slate-900">{(data.dataQuality.industryCoverage * 100).toFixed(1)}%</p>
              </div>
            </div>
            <div className="mt-3 flex flex-wrap gap-2 text-xs text-slate-500">
              <span>行情 {data.meta.priceAsOf}</span>
              <span>估值 {data.meta.valuationAsOf ?? "--"}</span>
              <span>评分 {data.meta.scoringAsOf ?? "--"}</span>
            </div>
          </div>
        </div>
      </section>
    </PageShell>
  );
}
