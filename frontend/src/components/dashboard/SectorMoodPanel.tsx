"use client";

import { BarChart3 } from "lucide-react";

import type { DashboardCockpitResponse } from "@/types";

function sentimentTone(label: string) {
  if (label === "强势") return "bg-rose-50 text-rose-700";
  if (label === "偏强" || label === "偏暖") return "bg-orange-50 text-orange-700";
  if (label === "中性" || label === "中性偏暖") return "bg-amber-50 text-amber-700";
  if (label === "偏弱" || label === "偏冷" || label === "中性偏冷") {
    return "bg-emerald-50 text-emerald-700";
  }
  return "bg-slate-100 text-slate-600";
}

export default function SectorMoodPanel({
  data,
}: {
  data: DashboardCockpitResponse;
}) {
  const sentiment = data.sectorSentiment;
  const mainline = (sentiment?.mainline_sectors || []).slice(0, 3);
  const distribution = sentiment?.industry_distribution || [];
  const temperature = sentiment?.market_temperature;

  return (
    <section className="rounded-[24px] border border-slate-100 bg-white p-4 shadow-sm">
      <div className="mb-3 flex items-center gap-2">
        <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-primary-50 text-primary-600">
          <BarChart3 className="h-4 w-4" />
        </div>
        <h2 className="text-[20px] font-semibold tracking-[-0.02em] text-slate-900 sm:text-[24px]">
          行业与板块情绪
        </h2>
      </div>

      <div className="grid grid-cols-1 gap-3 xl:grid-cols-[1.1fr_1.1fr_0.9fr]">
        <div className="rounded-[20px] border border-slate-100 px-4 py-4">
          <div className="mb-3 flex items-center gap-2">
            <p className="text-sm font-semibold text-slate-900">主线板块</p>
            <span className="text-xs text-slate-400">样本权重</span>
          </div>

          {mainline.length > 0 ? (
            <div className="space-y-3">
              {mainline.map((item) => {
                const positive = item.avg_5d_return >= 0;
                const width = `${Math.max(Math.min(item.up_ratio * 100, 100), 10)}%`;

                return (
                  <div key={item.industry} className="grid grid-cols-[1fr_88px] items-center gap-3">
                    <div className="min-w-0">
                      <p className="truncate text-sm text-slate-700">{item.industry}</p>
                      <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-slate-100">
                        <div
                          className={`h-full rounded-full ${positive ? "bg-rose-500" : "bg-emerald-500"}`}
                          style={{ width }}
                        />
                      </div>
                    </div>
                    <p
                      className={`text-right text-sm font-semibold tabular-nums ${positive ? "text-rose-600" : "text-emerald-600"}`}
                    >
                      {positive ? "+" : ""}
                      {item.avg_5d_return.toFixed(2)}%
                    </p>
                  </div>
                );
              })}
            </div>
          ) : (
            <p className="text-sm text-slate-400">当前暂无可展示的行业样本。</p>
          )}
        </div>

        <div className="rounded-[20px] border border-slate-100 px-4 py-4">
          <p className="mb-3 text-sm font-semibold text-slate-900">情绪分布</p>
          {distribution.length > 0 ? (
            <div className="grid grid-cols-2 gap-3">
              {distribution.map((item) => (
                <div
                  key={item.label}
                  className="rounded-2xl border border-slate-100 bg-slate-50 px-3 py-3"
                >
                  <span
                    className={`inline-flex rounded-full px-3 py-1 text-xs font-medium ${sentimentTone(item.label)}`}
                  >
                    {item.label}
                  </span>
                  <p className="mt-3 text-sm text-slate-500">{item.count} 个行业</p>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-sm text-slate-400">当前暂无情绪分布样本。</p>
          )}
        </div>

        <div className="rounded-[20px] border border-slate-100 px-4 py-4">
          <p className="mb-3 text-sm font-semibold text-slate-900">板块情绪温度</p>
          <div className="flex h-[156px] flex-col items-center justify-center rounded-[18px] bg-slate-50 text-center">
            <p className="text-[34px] font-semibold leading-none tracking-[-0.04em] text-slate-900 sm:text-[42px]">
              {temperature?.label || "待更新"}
            </p>
            <p className="mt-3 text-sm text-slate-500">
              上涨比例 {((temperature?.up_ratio || 0) * 100).toFixed(0)}%
            </p>
          </div>
        </div>
      </div>
    </section>
  );
}
