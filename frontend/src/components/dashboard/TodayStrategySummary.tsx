"use client";

import { AlertTriangle, BookText, Eye } from "lucide-react";

import type { DashboardFourBoardsResponse } from "@/types";

const ITEMS = [
  { key: "marketView", title: "市场观察", icon: Eye, tone: "bg-blue-50 text-blue-700" },
  { key: "coreSummary", title: "核心摘要", icon: BookText, tone: "bg-violet-50 text-violet-700" },
  { key: "riskHint", title: "风险提示", icon: AlertTriangle, tone: "bg-amber-50 text-amber-700" },
] as const;

export default function TodayStrategySummary({ data }: { data: DashboardFourBoardsResponse }) {
  const summary = data.strategySummary;

  return (
    <section className="rounded-[28px] border border-slate-200/80 bg-white p-4 shadow-[0_18px_50px_-30px_rgba(15,23,42,0.22)]">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-[24px] font-semibold tracking-[-0.03em] text-slate-950">今日策略总结</h2>
          <p className="mt-1 text-sm text-slate-500">
            最强板块 {summary.strongestBoard}，最弱板块 {summary.weakestBoard}，市场温度 {summary.marketTemperatureLabel}
          </p>
        </div>
        <div className="rounded-full bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-600">
          中性板块 {summary.neutralBoardsCount} 个
        </div>
      </div>

      <div className="mt-4 space-y-2.5">
        {ITEMS.map((item) => {
          const Icon = item.icon;
          return (
            <div key={item.key} className="flex gap-3 rounded-[20px] border border-slate-100 bg-slate-50/75 px-4 py-3">
              <div className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl ${item.tone}`}>
                <Icon className="h-4.5 w-4.5" />
              </div>
              <div className="min-w-0">
                <p className="text-sm font-semibold text-slate-900">{item.title}</p>
                <p className="mt-1 text-sm leading-6 text-slate-600">{summary[item.key]}</p>
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
