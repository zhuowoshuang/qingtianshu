"use client";

import Link from "next/link";
import { Radio } from "lucide-react";

import type { DashboardCockpitResponse } from "@/types";

function mapSignalLabel(label: string | null | undefined) {
  const value = label || "";
  if (value.includes("风险")) return "风险回落";
  if (value.includes("低位")) return "低位观察";
  if (value.includes("回避")) return "回避观察";
  return "信号观察";
}

function signalTone(label: string) {
  if (label === "风险回落") return "bg-orange-50 text-orange-700";
  if (label === "低位观察") return "bg-blue-50 text-blue-700";
  if (label === "回避观察") return "bg-emerald-50 text-emerald-700";
  return "bg-amber-50 text-amber-700";
}

function compactText(value: string | null | undefined, fallback: string) {
  const text = value?.trim();
  return text ? text : fallback;
}

export default function TodaySignalsPanel({
  data,
}: {
  data: DashboardCockpitResponse;
}) {
  const items = (data.sampleObservation?.risk_observation_samples || []).slice(0, 4);

  return (
    <section className="rounded-[24px] border border-slate-100 bg-white p-4 shadow-sm">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-primary-50 text-primary-600">
          <Radio className="h-4 w-4" />
        </div>
        <h2 className="text-[20px] font-semibold tracking-[-0.02em] text-slate-900 sm:text-[24px]">
          今日重点信号观察
        </h2>
        <Link
          href="/signals"
          className="ml-auto inline-flex h-9 items-center rounded-xl border border-slate-200 px-3 text-xs font-medium text-slate-600 transition hover:bg-slate-50"
        >
          查看全部信号
        </Link>
      </div>

      {items.length > 0 ? (
        <div className="grid grid-cols-1 gap-3 xl:grid-cols-4">
          {items.map((item) => {
            const label = mapSignalLabel(item.signal_label);
            const reason = compactText(
              item.observationReason,
              "结合样本波动、资金变化与风险标签，进入今日重点观察。"
            );
            const risk = compactText(
              item.riskReminder,
              "仍需等待价格与成交结构进一步确认。"
            );

            return (
              <Link
                key={item.symbol}
                href={`/stocks/${item.symbol}`}
                className="rounded-[20px] border border-slate-200 bg-white px-4 py-4 transition hover:border-primary-200 hover:shadow-sm"
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="font-mono text-xs text-slate-500">{item.symbol}</p>
                    <p className="mt-1 text-[24px] font-semibold leading-none tracking-[-0.03em] text-slate-900 sm:text-[26px]">
                      {item.name}
                    </p>
                  </div>
                  <div className="text-right">
                    <span
                      className={`inline-flex rounded-full px-3 py-1 text-[11px] font-medium ${signalTone(label)}`}
                    >
                      {label}
                    </span>
                    <p className="mt-3 text-[28px] font-semibold leading-none tracking-[-0.04em] text-slate-900">
                      {item.score ?? "—"}
                    </p>
                    <p className="mt-1 text-[11px] text-slate-400">观察分</p>
                  </div>
                </div>

                <p className="mt-3 line-clamp-2 text-xs leading-5 text-slate-600">
                  观察理由：{reason}
                </p>
                <p className="mt-2 line-clamp-2 text-xs leading-5 text-orange-600">
                  风险：{risk}
                </p>
              </Link>
            );
          })}
        </div>
      ) : (
        <div className="rounded-[18px] border border-slate-100 bg-slate-50 px-4 py-5 text-sm text-slate-500">
          当前暂无重点信号观察样本。
        </div>
      )}
    </section>
  );
}
