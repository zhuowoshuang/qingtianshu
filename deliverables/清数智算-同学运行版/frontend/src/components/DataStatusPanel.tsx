"use client";

type Props = {
  dataStatus?: string | null;
  calculationMode?: string | null;
  asOf?: string | null;
  source?: string | null;
  coverage?: number | null;
  coverageNumerator?: number | null;
  coverageDenominator?: number | null;
  coverageAsOf?: string | null;
  missingFields?: string[];
  isStale?: boolean;
  methodVersion?: string | null;
  confidence?: number | null;
  batchId?: string | null;
};

const modeLabel: Record<string, string> = {
  full_fundamental: "完整基本面",
  partial_fundamental: "部分基本面",
  price_driven: "行情驱动降级",
  mixed: "混合数据状态",
  insufficient: "数据不足",
  demo: "演示数据",
  unknown: "来源未确认",
};

const statusLabel: Record<string, string> = {
  available: "可用",
  partial: "部分可用",
  insufficient: "数据不足",
  stale: "数据已过期",
  failed: "接口失败",
  not_ready: "尚未准备",
};

const missingFieldLabel: Record<string, string> = {
  "financial.roe": "ROE",
  "financial.operating_cashflow": "经营现金流",
  "financial.gross_margin": "毛利率",
  "financial.debt_ratio": "资产负债率",
  "financial.revenue_yoy": "营收增长",
  "financial.net_profit_yoy": "净利润增长",
  pe: "PE",
  pb: "PB",
  price: "行情",
  financial: "财务数据",
  technical: "技术指标",
};

export default function DataStatusPanel({
  dataStatus = "not_ready",
  calculationMode = "unknown",
  asOf,
  source = "database",
  coverage,
  coverageNumerator,
  coverageDenominator,
  coverageAsOf,
  missingFields = [],
  isStale = false,
  methodVersion,
  confidence,
  batchId,
}: Props) {
  const status = isStale ? "stale" : dataStatus || "not_ready";
  const mode = calculationMode || "unknown";
  const coverageText = coverageNumerator != null && coverageDenominator != null
    ? `${coverageNumerator}/${coverageDenominator}（${coverageDenominator ? Math.round((coverageNumerator / coverageDenominator) * 100) : 0}%）`
    : coverage == null ? "未确认" : `${Math.round(coverage * 100)}%`;
  const userConclusion = mode === "full_fundamental" && status === "available" ? "可形成研究结论" : "仅供研究参考";

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4 text-sm shadow-sm" aria-label="数据可信度">
      <div className="flex flex-wrap items-center gap-2">
        <strong>数据状态：{statusLabel[status] || status}</strong>
        <span className={`rounded-full px-2 py-1 text-xs ${mode === "full_fundamental" ? "bg-emerald-50 text-emerald-700" : "bg-amber-50 text-amber-700"}`}>
          计算模式：{modeLabel[mode] || mode}
        </span>
        <span className="text-xs text-slate-500">{userConclusion}</span>
      </div>
      <div className="mt-2 grid gap-1 text-xs text-slate-500 sm:grid-cols-2 lg:grid-cols-4">
        <span>数据日期：{asOf || "未确认"}</span>
        <span>来源：{source || "未确认"}</span>
        <span>覆盖度：{coverageText}{coverageAsOf ? `，截至 ${coverageAsOf}` : ""}</span>
        <span>方法版本：{methodVersion || "未确认"}</span>
      </div>
      {mode === "price_driven" && <p className="mt-2 text-xs text-amber-700">该结果主要由行情数据驱动，仅用于研究观察，不代表完整基本面结论。</p>}
      {mode === "full_fundamental" && <p className="mt-2 text-xs text-emerald-700">基本面、行情和技术输入满足当前方法的计算条件。</p>}
      {confidence != null && <p className="mt-1 text-xs text-slate-400">可信度：{Math.round(confidence * 100)}%</p>}
      <details className="mt-2 border-t border-slate-100 pt-2 text-xs text-slate-500">
        <summary className="cursor-pointer select-none">查看技术明细</summary>
        <div className="mt-2 space-y-1">
          <div>批次：{batchId || "未确认"}</div>
          <div>缺失字段：{missingFields.length ? missingFields.map((field) => missingFieldLabel[field] || field).join("、") : "无"}</div>
          <div>过期标记：{isStale ? "是" : "否"}</div>
        </div>
      </details>
    </section>
  );
}
