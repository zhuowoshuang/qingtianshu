"use client";

import type { DashboardFourBoardsResponse } from "@/types";

const summaryCards = [
  { key: "lowestPEBoard", label: "PE 最低" },
  { key: "highestPEBoard", label: "PE 最高" },
  { key: "highestTurnoverBoard", label: "最活跃板块" },
  { key: "mostRisingBoard", label: "上涨占比最高" },
  { key: "mostFallingPressureBoard", label: "估值压力最高" },
] as const;

export default function ValuationAndActivityPanel({ data }: { data: DashboardFourBoardsResponse }) {
  const panel = data.valuationAndActivity;

  return (
    <section className="rounded-[28px] border border-slate-200/80 bg-white p-4 shadow-[0_18px_50px_-30px_rgba(15,23,42,0.2)]">
      <div>
        <h2 className="text-[24px] font-semibold tracking-[-0.03em] text-slate-950">估值与活跃度观察</h2>
        <p className="mt-1 text-sm text-slate-500">用真实可得的估值、换手率与上涨占比替代北向资金、两融、主力净流入等不可用字段。</p>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-2.5 sm:grid-cols-2">
        {summaryCards.map((card) => (
          <div key={card.key} className="rounded-[20px] border border-slate-100 bg-slate-50/75 px-4 py-3">
            <p className="text-xs text-slate-500">{card.label}</p>
            <p className="mt-2 text-lg font-semibold tracking-[-0.03em] text-slate-950">{panel[card.key]}</p>
          </div>
        ))}
      </div>

      <div className="mt-3 rounded-[22px] border border-slate-100 bg-white p-4">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm font-medium text-slate-600">市场温度</span>
          <span className="rounded-full bg-orange-50 px-3 py-1 text-sm font-semibold text-orange-700">
            {panel.marketTemperatureScore.toFixed(1)} / 100
          </span>
          <span className="rounded-full bg-slate-100 px-3 py-1 text-sm font-semibold text-slate-700">
            {panel.marketTemperatureLabel}
          </span>
        </div>
        <p className="mt-3 text-sm leading-6 text-slate-600">{panel.shortNote}</p>
      </div>
    </section>
  );
}
