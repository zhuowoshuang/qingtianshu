"use client";

import { Database, Signal, Thermometer, TriangleAlert } from "lucide-react";

import type { DashboardCockpitResponse } from "@/types";

const ICON_CLASS = "h-4 w-4 text-slate-500";

function MetricCard({
  icon,
  label,
  value,
}: {
  icon: React.ReactNode;
  label: string;
  value: string | number;
}) {
  return (
    <div className="flex min-h-[72px] flex-col justify-center border-r border-slate-200 px-4 last:border-r-0">
      <div className="flex items-center gap-2 text-xs text-slate-500">
        {icon}
        <span>{label}</span>
      </div>
      <p className="mt-2 text-[30px] font-semibold leading-none tracking-[-0.03em] text-slate-900">
        {value}
      </p>
    </div>
  );
}

export default function MarketOverviewPanel({
  data,
}: {
  data: DashboardCockpitResponse;
}) {
  const marketTemperature = data.sectorSentiment?.market_temperature?.label || "待更新";
  const formalSignalCount = data.summary?.formal_signal_count ?? 0;
  const riskObservationCount = data.summary?.risk_observation_count ?? 0;
  const sampleCoverageCount =
    data.summary?.price_symbol_count || data.summary?.backtest_sample_count || 0;

  return (
    <section className="rounded-[24px] border border-slate-100 bg-white p-4 shadow-sm sm:p-5">
      <div className="mb-4 flex items-center gap-2">
        <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-primary-50 text-primary-600">
          <Database className="h-4 w-4" />
        </div>
        <h2 className="text-[20px] font-semibold tracking-[-0.02em] text-slate-900 sm:text-[24px]">
          市场概览
        </h2>
      </div>

      <div className="grid grid-cols-2 overflow-hidden rounded-[20px] bg-[#f6f4ff] md:grid-cols-4">
        <MetricCard
          icon={<Thermometer className={ICON_CLASS} />}
          label="市场温度"
          value={marketTemperature}
        />
        <MetricCard
          icon={<Signal className={ICON_CLASS} />}
          label="正式信号"
          value={formalSignalCount}
        />
        <MetricCard
          icon={<TriangleAlert className={ICON_CLASS} />}
          label="风险观察"
          value={riskObservationCount}
        />
        <MetricCard
          icon={<Database className={ICON_CLASS} />}
          label="样本池规模"
          value={sampleCoverageCount > 0 ? sampleCoverageCount : "—"}
        />
      </div>

      <p className="mt-3 text-sm leading-6 text-slate-500">
        市场指数快照待接入，当前优先展示样本池、行业情绪与短线排行。
      </p>
    </section>
  );
}
