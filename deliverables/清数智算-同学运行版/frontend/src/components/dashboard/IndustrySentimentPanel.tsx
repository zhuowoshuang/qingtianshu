"use client";

import type { DashboardFourBoardsResponse } from "@/types";

function formatPercent(value: number | null, digits = 2) {
  if (value === null || Number.isNaN(value)) return "--";
  return `${value > 0 ? "+" : ""}${value.toFixed(digits)}%`;
}

export default function IndustrySentimentPanel({ data }: { data: DashboardFourBoardsResponse }) {
  const items = data.industrySentiment;
  const maxHeat = Math.max(...items.map((item) => item.heatScore), 1);

  return (
    <section className="rounded-[28px] border border-slate-200/80 bg-white p-4 shadow-[0_18px_50px_-30px_rgba(15,23,42,0.2)]">
      <div>
        <h2 className="text-[24px] font-semibold tracking-[-0.03em] text-slate-950">行业与主题情绪</h2>
        <p className="mt-1 text-sm text-slate-500">基于真实行业分类与当日涨跌结构，仅展示样本数不少于 10 的行业。</p>
      </div>

      <div className="mt-4 space-y-2.5">
        {items.map((item, index) => {
          const hue = 8 + index * 26;
          const barWidth = Math.max(18, (item.heatScore / maxHeat) * 100);
          return (
            <div key={item.industryName} className="grid grid-cols-[1fr_90px] gap-3">
              <div className="min-w-0">
                <div className="flex items-center justify-between gap-3">
                  <p className="truncate text-sm font-semibold text-slate-900">{item.industryName}</p>
                  <span className="shrink-0 rounded-full bg-slate-50 px-2 py-1 text-[11px] font-medium text-slate-500">
                    样本 {item.sampleCount}
                  </span>
                </div>
                <div className="mt-2 h-2.5 overflow-hidden rounded-full bg-slate-100">
                  <div
                    className="h-full rounded-full"
                    style={{
                      width: `${barWidth}%`,
                      background: `linear-gradient(90deg, hsl(${hue} 84% 63%), hsl(${Math.min(hue + 22, 160)} 74% 56%))`,
                    }}
                  />
                </div>
              </div>
              <div className="text-right">
                <p className="text-sm font-semibold text-slate-900">{formatPercent(item.equalWeightChangePct)}</p>
                <p className="mt-1 text-xs text-slate-500">上涨占比 {(item.upRatio * 100).toFixed(0)}%</p>
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
