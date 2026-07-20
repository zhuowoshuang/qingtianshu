/**
 * 回测准备状态卡：从 backtest/page.tsx 抽离，独立可测。
 * 不拉整页依赖（AbortController/useRouter/Toast），测试可直接 import。
 */
import { AlertTriangle, CheckCircle2 } from "lucide-react";

import { describeMissing, describeReasons } from "@/lib/researchFilters";
import type { BacktestReadiness } from "@/types";

function formatDate(input: string | null | undefined): string {
  if (!input) return "--";
  const raw = input.length >= 10 ? input.slice(0, 10) : input;
  return raw.replaceAll("-", "/");
}

export function StatCell({ label, value }: { label: string; value: string | null }) {
  // value=null 表示该指标在当前回测模式下不可用（如基础模式无基准对照的超额收益/夏普/胜率）
  // 用灰字"基础模式不可用"明示，避免把占位 0 当真实指标展示
  return (
    <div className="rounded-xl border border-[var(--border-light)] bg-white p-3">
      <p className="text-xs text-[var(--text-muted)]">{label}</p>
      {value == null ? (
        <p className="mt-1 text-sm font-medium text-[var(--text-muted)]">基础模式不可用</p>
      ) : (
        <p className="mt-1 text-lg font-semibold text-[var(--text-primary)]">{value}</p>
      )}
    </div>
  );
}

export function ReadinessCard({ readiness }: { readiness: BacktestReadiness }) {
  const tone =
    readiness.status === "READY"
      ? { bg: "var(--color-success-bg)", border: "var(--color-success)", fg: "var(--color-success)" }
      : readiness.status === "PARTIAL"
        ? { bg: "var(--color-warning-bg)", border: "var(--color-warning)", fg: "var(--color-warning)" }
        : { bg: "var(--color-danger-bg)", border: "var(--color-danger)", fg: "var(--color-danger)" };

  const title =
    readiness.status === "READY"
      ? "数据准备完成"
      : readiness.status === "PARTIAL"
        ? "基础回测可用，部分扩展指标缺失"
        : "暂不满足回测条件";

  const Icon = readiness.status === "READY" ? CheckCircle2 : AlertTriangle;

  return (
    <div className={`rounded-xl border p-3`} style={{ background: tone.bg, borderColor: `${tone.border}66` }}>
      <p className="flex items-center gap-2 text-sm font-semibold" style={{ color: tone.fg }}>
        <Icon className="h-4 w-4" />
        {title}
      </p>
      <p className="mt-1 text-xs" style={{ color: tone.fg }}>{readiness.message}</p>

      <div className="mt-3 space-y-1.5 text-xs text-[var(--text-secondary)]">
        <ReadinessRow label="请求区间" value={`${formatDate(readiness.requestedRange.startDate)} — ${formatDate(readiness.requestedRange.endDate)}`} />
        <ReadinessRow
          label="可用区间"
          value={readiness.availableRange.startDate ? `${formatDate(readiness.availableRange.startDate)} — ${formatDate(readiness.availableRange.endDate)}` : "无可用区间"}
        />
        <ReadinessRow
          label="可用交易日 / 策略最低"
          value={`${readiness.availableTradingDays} / ${readiness.requiredTradingDays}`}
        />
        <ReadinessRow label="基础行情" value={readiness.priceBarsAvailable ? "可用" : "缺失"} />
        <ReadinessRow label="完整因子" value={readiness.factorDataAvailable ? "可用" : "暂不可用"} />
        <ReadinessRow label="缺失字段" value={describeMissing(readiness.missingFields)} />
        <ReadinessRow label="原因" value={describeReasons(readiness.reasonCodes) || "无"} />
      </div>

      {readiness.status === "NOT_READY" ? (
        <p className="mt-3 text-xs text-[var(--text-secondary)]">
          建议：缩短回测区间，或更换数据覆盖更完整的样本。
        </p>
      ) : null}
    </div>
  );
}

export function ReadinessRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline gap-2">
      <span className="shrink-0 text-[var(--text-muted)]">{label}</span>
      <span className="min-w-0 break-words text-[var(--text-primary)]">{value}</span>
    </div>
  );
}
