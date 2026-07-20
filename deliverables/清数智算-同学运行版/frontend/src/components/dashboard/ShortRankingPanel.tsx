"use client";

import { ArrowUpDown } from "lucide-react";

import { formatPercent } from "@/lib/utils";
import type { DashboardCockpitResponse } from "@/types";

const RANKING_CONFIG = [
  { key: "gainers3d", label: "近 3 个交易日涨幅 TOP3", isGain: true },
  { key: "losers3d", label: "近 3 个交易日跌幅 TOP3", isGain: false },
  { key: "gainers5d", label: "近 5 个交易日涨幅 TOP3", isGain: true },
  { key: "losers5d", label: "近 5 个交易日跌幅 TOP3", isGain: false },
] as const;

type RankingKey = (typeof RANKING_CONFIG)[number]["key"];

export default function ShortRankingPanel({
  data,
}: {
  data: DashboardCockpitResponse;
}) {
  const rankings = data.shortRankings;
  const meta = rankings?.meta;
  const allEmpty = RANKING_CONFIG.every(
    ({ key }) => !((rankings?.[key as RankingKey] || []).length > 0)
  );

  return (
    <section className="rounded-[24px] border border-slate-100 bg-white p-4 shadow-sm">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-primary-50 text-primary-600">
          <ArrowUpDown className="h-4 w-4" />
        </div>
        <h2 className="text-[20px] font-semibold tracking-[-0.02em] text-slate-900 sm:text-[24px]">
          短线涨跌排行观察
        </h2>
        {meta?.filteredAbnormalCount ? (
          <span className="inline-flex rounded-full border border-amber-200 bg-amber-50 px-3 py-1 text-[11px] font-medium text-amber-700">
            异常样本已过滤 {meta.filteredAbnormalCount} 条
          </span>
        ) : null}
      </div>

      {allEmpty ? (
        <div className="rounded-[18px] border border-slate-100 bg-slate-50 px-4 py-5">
          <p className="text-sm font-medium text-slate-600">暂无符合条件样本</p>
          <p className="mt-1 text-xs text-slate-400">
            已过滤价格断裂、低价异常或极端波动样本。
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-3 xl:grid-cols-4">
          {RANKING_CONFIG.map(({ key, label, isGain }) => {
            const items = rankings?.[key as RankingKey] || [];

            return (
              <div
                key={key}
                className="rounded-[20px] border border-slate-100 bg-white px-4 py-4"
              >
                <div className="flex items-center justify-between gap-2">
                  <p className="text-base font-semibold text-slate-800">{label}</p>
                  <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] text-slate-500">
                    交易日窗口
                  </span>
                </div>

                {items.length > 0 ? (
                  <div className="mt-4 space-y-3">
                    {items.map((item) => (
                      <div
                        key={`${item.symbol}-${item.rank}`}
                        className="grid grid-cols-[20px_1fr_auto] items-center gap-3"
                      >
                        <span className="text-sm font-semibold text-slate-500">
                          {item.rank}
                        </span>
                        <div className="min-w-0">
                          <p className="font-mono text-xs text-slate-500">{item.symbol}</p>
                          <p className="truncate text-sm font-medium text-slate-800">
                            {item.name}
                          </p>
                        </div>
                        <span
                          className={`text-sm font-semibold tabular-nums ${isGain ? "text-rose-600" : "text-emerald-600"}`}
                        >
                          {formatPercent(item.changePct)}
                        </span>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="mt-4 text-sm text-slate-400">暂无符合条件样本</p>
                )}
              </div>
            );
          })}
        </div>
      )}

      <p className="mt-3 text-xs text-slate-400">
        已过滤价格断裂、低价异常或极端波动样本。
      </p>
    </section>
  );
}
