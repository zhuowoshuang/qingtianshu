"use client";

import Link from "next/link";
import { BookmarkCheck } from "lucide-react";

import type { DashboardCockpitResponse } from "@/types";

function safeText(value: string | null | undefined, fallback: string) {
  const text = value?.trim();
  return text ? text : fallback;
}

function ratingTone(label: string | null | undefined) {
  const value = label || "";
  if (value.includes("风险")) return "bg-orange-50 text-orange-700";
  if (value.includes("低位")) return "bg-blue-50 text-blue-700";
  return "bg-amber-50 text-amber-700";
}

export default function PriorityStocksPanel({
  data,
}: {
  data: DashboardCockpitResponse;
}) {
  const items = (data.priorityFocus || []).slice(0, 3);

  return (
    <section className="rounded-[24px] border border-slate-100 bg-white p-4 shadow-sm">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-primary-50 text-primary-600">
          <BookmarkCheck className="h-4 w-4" />
        </div>
        <h2 className="text-[20px] font-semibold tracking-[-0.02em] text-slate-900 sm:text-[24px]">
          策略观察池 / 今日优先关注
        </h2>
        <Link
          href="/stocks"
          className="ml-auto inline-flex h-9 items-center rounded-xl border border-slate-200 px-3 text-xs font-medium text-slate-600 transition hover:bg-slate-50"
        >
          全部策略观察池
        </Link>
      </div>

      {items.length > 0 ? (
        <div className="grid grid-cols-1 gap-3 xl:grid-cols-3">
          {items.map((item) => {
            const reason = safeText(
              item.observationReason || item.primary_reason,
              "当前进入样本池观察，等待估值、盈利质量与趋势侧进一步确认。"
            );
            const industry = item.industry || "待接入";
            const rating = item.signal_label || "观察";

            return (
              <Link
                key={item.symbol}
                href={item.detail_url || `/stocks/${item.symbol}`}
                className="rounded-[20px] border border-slate-200 bg-white px-4 py-4 transition hover:border-primary-200 hover:shadow-sm"
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="font-mono text-xs text-slate-500">{item.symbol}</p>
                    <p className="mt-1 text-[24px] font-semibold leading-none tracking-[-0.03em] text-slate-900 sm:text-[26px]">
                      {item.name}
                    </p>
                    <p className="mt-3 text-xs text-slate-500">行业：{industry}</p>
                  </div>
                  <div className="text-right">
                    <span
                      className={`inline-flex rounded-full px-3 py-1 text-[11px] font-medium ${ratingTone(rating)}`}
                    >
                      {rating}
                    </span>
                    <p className="mt-3 text-[28px] font-semibold leading-none tracking-[-0.04em] text-slate-900">
                      {item.score ?? "—"}
                    </p>
                    <p className="mt-1 text-[11px] text-slate-400">观察分</p>
                  </div>
                </div>

                <p className="mt-3 line-clamp-2 text-xs leading-5 text-slate-600">评分摘要：{reason}</p>
                <p className="mt-2 text-xs text-slate-400">
                  {data.researchMeta?.research_date || data.meta?.signal_date || "--"}
                </p>
              </Link>
            );
          })}
        </div>
      ) : (
        <div className="rounded-[18px] border border-slate-100 bg-slate-50 px-4 py-5 text-sm text-slate-500">
          当前暂无优先关注样本。
        </div>
      )}
    </section>
  );
}
