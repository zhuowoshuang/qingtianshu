"use client";

import Link from "next/link";
import { ClipboardList } from "lucide-react";

import type { DashboardCockpitResponse } from "@/types";

function Row({
  title,
  description,
  value,
  href,
  cta,
  tone = "default",
}: {
  title: string;
  description: string;
  value: number;
  href: string;
  cta: string;
  tone?: "default" | "risk";
}) {
  const wrapperClass =
    tone === "risk"
      ? "bg-orange-50 text-orange-900"
      : "bg-slate-50 text-slate-900";
  const descClass = tone === "risk" ? "text-orange-700" : "text-slate-500";
  const buttonClass =
    tone === "risk"
      ? "border-orange-200 text-orange-700 hover:bg-orange-100"
      : "border-slate-200 text-slate-600 hover:bg-slate-100";

  return (
    <div className={`flex items-center justify-between gap-4 rounded-[18px] px-4 py-3 ${wrapperClass}`}>
      <div className="min-w-0">
        <p className="text-sm font-semibold">{title}</p>
        <p className={`mt-1 text-xs leading-5 ${descClass}`}>{description}</p>
      </div>
      <div className="flex shrink-0 items-center gap-3">
        <span className="text-[28px] font-semibold leading-none tracking-[-0.03em]">
          {value}
        </span>
        <Link
          href={href}
          className={`inline-flex h-8 items-center rounded-lg border px-3 text-[11px] font-medium transition ${buttonClass}`}
        >
          {cta}
        </Link>
      </div>
    </div>
  );
}

export default function ObservationAndNotePanel({
  data,
}: {
  data: DashboardCockpitResponse;
}) {
  const sample = data.sampleObservation;
  const research = data.researchMeta;
  const demo = data.demo_entry;

  return (
    <section className="grid grid-cols-1 gap-4 xl:grid-cols-2">
      <div className="rounded-[24px] border border-slate-100 bg-white p-4 shadow-sm">
        <div className="mb-3 flex items-center gap-2">
          <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-primary-50 text-primary-600">
            <ClipboardList className="h-4 w-4" />
          </div>
          <h2 className="text-[20px] font-semibold tracking-[-0.02em] text-slate-900 sm:text-[24px]">
            样本观察
          </h2>
        </div>

        <div className="space-y-3">
          <Row
            title="完整链路样本"
            description="已具备行情、财务、技术指标、评分与信号闭环，可用于完整详情页观察。"
            value={sample?.core_ready_count ?? 0}
            href="/stocks"
            cta="查看"
          />
          <Row
            title="风险观察样本"
            description="当前更多样本仍处于风险侧观察阶段，不将其误读为正式正向信号。"
            value={sample?.risk_observation_count ?? 0}
            href="/signals?section=risk"
            cta="查看"
            tone="risk"
          />
          <Row
            title="演示样本"
            description="默认隔离，仅用于功能体验，不代表正式研究结果。"
            value={sample?.demo_count ?? 0}
            href={demo?.url || "/signals?tab=demo"}
            cta={demo?.enabled ? "查看演示" : "已隔离"}
          />
        </div>
      </div>

      <div className="rounded-[24px] border border-slate-100 bg-white p-4 shadow-sm">
        <div className="mb-3 flex items-center gap-2">
          <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-primary-50 text-primary-600">
            <ClipboardList className="h-4 w-4" />
          </div>
          <h2 className="text-[20px] font-semibold tracking-[-0.02em] text-slate-900 sm:text-[24px]">
            研究说明
          </h2>
        </div>

        <div className="rounded-[20px] border border-slate-100 bg-slate-50/80 px-4 py-4">
          <p className="text-sm leading-7 text-slate-600">
            当前页面基于多维数据与量化模型生成，结合行业趋势、估值、资金面与技术面形成观察结论。
            所有内容仅用于研究参考，不构成任何投资建议。
          </p>
        </div>

        <div className="mt-4 flex flex-col gap-2 text-xs text-slate-400 sm:flex-row sm:items-center sm:justify-between">
          <span>数据截至：{data.meta?.signal_date || research?.research_date || "--"}</span>
          <span>报告生成：{data.meta?.generated_at || research?.data_updated_at || "--"}</span>
        </div>
      </div>
    </section>
  );
}
