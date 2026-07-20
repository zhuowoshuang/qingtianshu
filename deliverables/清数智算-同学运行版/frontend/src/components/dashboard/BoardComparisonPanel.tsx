"use client";

import type { DashboardFourBoardsResponse } from "@/types";

function MetricBar({ color, value }: { color: string; value: number }) {
  return (
    <div className="flex items-center gap-3">
      <div className="h-2.5 flex-1 overflow-hidden rounded-full bg-slate-100">
        <div className="h-full rounded-full" style={{ width: `${value}%`, backgroundColor: color }} />
      </div>
      <span className="w-12 text-right text-sm font-semibold text-slate-700">{Math.round(value)}</span>
    </div>
  );
}

export default function BoardComparisonPanel({ data }: { data: DashboardFourBoardsResponse }) {
  const boards = data.comparison.boards;
  const dimensions = data.comparison.dimensions;

  return (
    <section className="rounded-[28px] border border-slate-200/80 bg-white p-4 shadow-[0_18px_50px_-30px_rgba(15,23,42,0.22)]">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-[24px] font-semibold tracking-[-0.03em] text-slate-950">板块对比与市场温度</h2>
          <p className="mt-1 text-sm text-slate-500">
            数值为四大板块横向相对分，估值压力分越高代表相对压力越高。
          </p>
        </div>
        <div className="rounded-full bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-600">
          更新日期 {data.meta.generatedAt.slice(0, 10)}
        </div>
      </div>

      <div className="mt-4 overflow-hidden rounded-[22px] border border-slate-100">
        <div className="grid grid-cols-[120px_repeat(4,minmax(0,1fr))] gap-3 border-b border-slate-100 bg-slate-50/85 px-4 py-3 text-sm font-semibold text-slate-700">
          <div>指标</div>
          {boards.map((board) => (
            <div key={board.boardKey} className="text-center" style={{ color: board.color }}>
              {board.boardName}
            </div>
          ))}
        </div>

        <div className="divide-y divide-slate-100">
          {dimensions.map((dimension) => (
            <div key={dimension.key} className="grid grid-cols-1 gap-3 px-4 py-3 md:grid-cols-[120px_repeat(4,minmax(0,1fr))]">
              <div className="text-sm font-medium text-slate-700">{dimension.label}</div>
              {boards.map((board) => (
                <MetricBar key={`${dimension.key}-${board.boardKey}`} color={board.color} value={board[dimension.key]} />
              ))}
            </div>
          ))}
        </div>
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-3 rounded-[22px] bg-slate-50/85 px-4 py-3 text-sm">
        <span className="font-medium text-slate-600">市场温度</span>
        <span className="rounded-full bg-white px-3 py-1 font-semibold text-slate-900">
          {data.comparison.marketTemperature.marketTemperatureScore.toFixed(1)} / 100
        </span>
        <span className="rounded-full bg-blue-50 px-3 py-1 font-semibold text-blue-700">
          {data.comparison.marketTemperature.marketTemperatureLabel}
        </span>
      </div>
    </section>
  );
}
