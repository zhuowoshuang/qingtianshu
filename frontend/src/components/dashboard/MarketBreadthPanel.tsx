"use client";

import type { DashboardFourBoardsResponse } from "@/types";

export default function MarketBreadthPanel({ data }: { data: DashboardFourBoardsResponse }) {
  const breadth = data.marketBreadth;
  const total = Math.max(breadth.chartSegments.reduce((sum, segment) => sum + segment.value, 0), 1);
  const gradient = breadth.chartSegments
    .map((segment, index, array) => {
      const start = (array.slice(0, index).reduce((sum, item) => sum + item.value, 0) / total) * 100;
      const end = (array.slice(0, index + 1).reduce((sum, item) => sum + item.value, 0) / total) * 100;
      return `${segment.color} ${start}% ${end}%`;
    })
    .join(", ");

  return (
    <section className="rounded-[28px] border border-slate-200/80 bg-white p-4 shadow-[0_18px_50px_-30px_rgba(15,23,42,0.2)]">
      <div>
        <h2 className="text-[24px] font-semibold tracking-[-0.03em] text-slate-950">短线涨跌结构</h2>
        <p className="mt-1 text-sm text-slate-500">使用上涨、下跌、平盘、缺收盘四类结构，不展示涨停跌停等不可用字段。</p>
      </div>

      <div className="mt-4 flex flex-col items-center gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div className="relative grid h-44 w-44 place-items-center rounded-full" style={{ background: `conic-gradient(${gradient})` }}>
          <div className="grid h-28 w-28 place-items-center rounded-full bg-white text-center shadow-inner">
            <div>
              <p className="text-xs text-slate-500">总股票数</p>
              <p className="mt-1 text-[30px] font-semibold tracking-[-0.05em] text-slate-950">{breadth.totalCount}</p>
            </div>
          </div>
        </div>

        <div className="w-full flex-1 space-y-2.5">
          {breadth.chartSegments.map((segment) => (
            <div key={segment.key} className="flex items-center justify-between gap-3 rounded-[18px] bg-slate-50/85 px-4 py-2.5">
              <div className="flex items-center gap-3">
                <span className="h-3 w-3 rounded-full" style={{ backgroundColor: segment.color }} />
                <span className="text-sm font-medium text-slate-700">{segment.label}</span>
              </div>
              <div className="text-right">
                <p className="text-sm font-semibold text-slate-950">{segment.value}</p>
                <p className="text-xs text-slate-500">{((segment.value / total) * 100).toFixed(1)}%</p>
              </div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
