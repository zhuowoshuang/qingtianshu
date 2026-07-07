"use client";

import type { FourBoardCard } from "@/types";

function formatPercent(value: number | null, digits = 2) {
  if (value === null || Number.isNaN(value)) return "--";
  return `${value > 0 ? "+" : ""}${value.toFixed(digits)}%`;
}

function formatNumber(value: number | null, digits = 2) {
  if (value === null || Number.isNaN(value)) return "--";
  return value.toFixed(digits);
}

function MiniSeries({ color, points }: { color: string; points: Array<{ date: string; value: number }> }) {
  if (!points.length) {
    return <div className="h-11 rounded-2xl bg-slate-50" />;
  }

  const maxAbs = Math.max(...points.map((point) => Math.abs(point.value)), 1);

  return (
    <div className="flex h-11 items-end gap-1">
      {points.map((point) => {
        const height = Math.max(10, Math.round((Math.abs(point.value) / maxAbs) * 36));
        return (
          <div
            key={`${point.date}-${point.value}`}
            className="flex-1 rounded-t-full opacity-85"
            style={{
              height,
              background: point.value >= 0 ? color : `${color}66`,
            }}
            title={`${point.date} ${formatPercent(point.value)}`}
          />
        );
      })}
    </div>
  );
}

export default function FourBoardHeroCards({ boards }: { boards: FourBoardCard[] }) {
  return (
    <section className="grid grid-cols-1 gap-3 md:grid-cols-2 2xl:grid-cols-4">
      {boards.map((board) => (
        <article
          key={board.boardKey}
          className="rounded-[26px] border border-slate-200/80 bg-white p-4 shadow-[0_18px_50px_-32px_rgba(15,23,42,0.24)]"
        >
          <div className="flex items-start justify-between gap-3">
            <div>
              <p className="text-[28px] font-semibold tracking-[-0.04em]" style={{ color: board.color }}>
                {board.boardName}
              </p>
              <p className="mt-1 text-[11px] text-slate-500">四板块内真实样本聚合结果</p>
            </div>
            <span
              className="inline-flex h-7 items-center rounded-full px-3 text-xs font-semibold"
              style={{ backgroundColor: `${board.color}18`, color: board.color }}
            >
              {board.sentimentLabel}
            </span>
          </div>

          <div className="mt-4 grid grid-cols-[1.05fr_0.95fr] gap-3">
            <div>
              <p className="text-xs text-slate-500">等权日涨跌幅</p>
              <p className="mt-1.5 text-[32px] font-semibold leading-none tracking-[-0.05em] text-slate-950">
                {formatPercent(board.equalWeightChangePct)}
              </p>
              <p className="mt-2 text-xs text-slate-500">中位涨跌幅 {formatPercent(board.medianChangePct)}</p>
            </div>

            <div className="space-y-1.5 text-sm text-slate-700">
              <div className="flex items-center justify-between">
                <span className="text-slate-500">上涨 / 下跌</span>
                <span className="font-semibold">
                  {board.upCount} / {board.downCount}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-slate-500">平盘 / 缺收盘</span>
                <span className="font-semibold">
                  {board.flatCount} / {board.noDataCount}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-slate-500">有效行情覆盖</span>
                <span className="font-semibold">
                  {board.validPriceCount} / {board.stockCount}
                </span>
              </div>
            </div>
          </div>

          <div className="mt-4 grid grid-cols-3 gap-2 rounded-[20px] bg-slate-50/90 p-3 text-sm">
            <div>
              <p className="text-[11px] text-slate-500">PE中位</p>
              <p className="mt-1 font-semibold text-slate-900">{formatNumber(board.peMedian)}</p>
            </div>
            <div>
              <p className="text-[11px] text-slate-500">PB中位</p>
              <p className="mt-1 font-semibold text-slate-900">{formatNumber(board.pbMedian)}</p>
            </div>
            <div>
              <p className="text-[11px] text-slate-500">换手率中位</p>
              <p className="mt-1 font-semibold text-slate-900">
                {board.turnoverRateMedian === null ? "--" : `${board.turnoverRateMedian.toFixed(2)}%`}
              </p>
            </div>
          </div>

          <div className="mt-3">
            <MiniSeries color={board.color} points={board.miniSeries} />
          </div>
        </article>
      ))}
    </section>
  );
}
