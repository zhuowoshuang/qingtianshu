"use client";

import { useEffect, useMemo, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { AlertTriangle, CheckCircle2, HelpCircle, Info, XCircle } from "lucide-react";

import TopSearch from "@/components/TopSearch";
import DataStatusPanel from "@/components/DataStatusPanel";
import KlineFullscreenModal from "@/components/charts/KlineFullscreenModal";
import TradingViewKlineChart from "@/components/charts/TradingViewKlineChart";
import StockQuoteMetricsCard from "@/components/stocks/StockQuoteMetricsCard";
import GlassCard from "@/components/ui/GlassCard";
import { SkeletonCard } from "@/components/ui/Skeleton";
import { mapSignalLabel, mapSourceLabel } from "@/lib/displayMappers";
import { normalizeKlines } from "@/lib/technicalIndicators";
import { formatPrice, formatChangePct } from "@/lib/formatters";
import { sanitizeDisplayText } from "@/lib/utils";
import { getFreeStockDetail } from "@/services/freeStockApi";
import { getStockLatestScore } from "@/lib/api";
import type { StockLatestScore } from "@/types";
import type { StockDetailResponse } from "@/types/freeStock";

// ── 数据状态等级 ──
type DataTier = "real" | "partial" | "insufficient" | "demo";

function deriveDataTier(data: StockDetailResponse | null): DataTier {
  if (!data) return "insufficient";
  const ag = data.aggregateLineage;
  // 演示评分标记
  if (data.scoreStatus === "unavailable_due_to_mixed_source") return "demo";
  if (data.scoreConfidence === "low" && data.score === null) return "insufficient";
  // 聚合可用性
  if (ag?.usable) return "real";
  if (ag && !ag.usable) {
    // 部分可用但未完全满足
    const statuses = Object.values(ag.componentStatuses || {});
    if (statuses.some((s) => s === "tushare_live" || s === "tushare_cache" || s === "public_live")) return "partial";
  }
  if (data.quote && data.klines.length >= 5) return "partial";
  return "insufficient";
}

const dataTierConfig: Record<DataTier, { label: string; icon: typeof CheckCircle2; tone: string; desc: string }> = {
  real: { label: "真实数据", icon: CheckCircle2, tone: "bg-emerald-50 text-emerald-700 border-emerald-200", desc: "行情、估值、财务数据完整，评分基于真实数据计算" },
  partial: { label: "部分真实", icon: Info, tone: "bg-amber-50 text-amber-700 border-amber-200", desc: "部分数据可用，部分字段缺失或来自缓存，仅供研究观察" },
  insufficient: { label: "数据不足", icon: HelpCircle, tone: "bg-slate-100 text-slate-600 border-slate-200", desc: "当前数据不足以形成正式研究结论，待数据补齐" },
  demo: { label: "演示数据", icon: AlertTriangle, tone: "bg-red-50 text-red-700 border-red-200", desc: "当前评分来自演示样本，不代表真实投研结论，不构成投资建议" },
};

function DataStatusBanner({ tier, data }: { tier: DataTier; data: StockDetailResponse | null }) {
  const config = dataTierConfig[tier];
  const Icon = config.icon;

  const missingFields: string[] = [];
  if (data) {
    if (!data.valuation?.pe && !data.valuation?.pb) missingFields.push("PE/PB");
    if (!data.financial?.roe && !data.financial?.eps) missingFields.push("ROE/EPS");
    if (data.klines.length < 5) missingFields.push("K线数据");
    if (data.score === null) missingFields.push("评分");
  }

  const warnings: string[] = [];
  if (data?.scoreWarnings?.length) warnings.push(...data.scoreWarnings);
  if (data?.aggregateLineage?.reasons?.length) {
    for (const r of data.aggregateLineage.reasons) {
      if (r && !warnings.includes(r)) warnings.push(r);
    }
  }

  return (
    <div className={`rounded-xl border px-4 py-3 ${config.tone}`}>
      <div className="flex flex-wrap items-start gap-3">
        <div className="flex items-center gap-2">
          <Icon className="h-5 w-5 flex-shrink-0" />
          <span className="text-sm font-bold">{config.label}</span>
        </div>
        <span className="text-sm opacity-80">{config.desc}</span>
      </div>
      {missingFields.length > 0 && (
        <p className="mt-1.5 text-xs opacity-75">
          缺失字段：{missingFields.join("、")}
        </p>
      )}
      {data?.quote?.updatedAt && (
        <p className="mt-0.5 text-xs opacity-65">
          最新行情日期：{data.quote.updatedAt}{" "}
          {data.klines.length > 0 && data.klines[data.klines.length - 1]?.date
            ? `/ K线截至：${data.klines[data.klines.length - 1].date}`
            : ""}
        </p>
      )}
      {warnings.length > 0 && (
        <div className="mt-1.5 space-y-0.5">
          {warnings.slice(0, 3).map((w, i) => (
            <p key={i} className="text-xs opacity-70">• {w}</p>
          ))}
        </div>
      )}
    </div>
  );
}

function SourceBadge({ status }: { status: string }) {
  const text = mapSourceLabel(status);
  const tone =
    status === "stale_cache" || status === "legacy_stale_cache"
      ? "bg-amber-50 text-amber-700"
      : status === "public_live" || status === "tushare_live"
      ? "bg-emerald-50 text-emerald-700"
      : "bg-slate-100 text-slate-600";

  return <span className={`rounded-full px-1.5 py-0.5 text-[10px] font-medium ${tone}`}>{text}</span>;
}

function RatingBadge({ rating, scoreSource }: { rating: string; scoreSource?: string }) {
  // 演示评分不显示评级
  if (scoreSource === "quick_seed_demo" || scoreSource === "simplified_tushare_model") {
    return <span className="rounded-full px-2 py-0.5 text-xs font-medium bg-slate-100 text-slate-500">研究观察</span>;
  }
  const label = rating === "推荐" ? "重点观察" : mapSignalLabel(rating);
  const tone =
    label === "高关注观察" || label === "重点观察"
      ? "bg-emerald-50 text-emerald-700"
      : label === "风险升高" || label === "风险回避观察"
      ? "bg-amber-50 text-amber-700"
      : "bg-blue-50 text-blue-700";

  return <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${tone}`}>{label}</span>;
}

function ScoreDisplay({ data }: { data: StockDetailResponse }) {
  const scoreSource = data.scoreSource || "";
  const isDemo = scoreSource === "quick_seed_demo";
  const isSimplified = scoreSource === "simplified_tushare_model";

  if (isDemo) {
    return (
      <span className="flex items-center gap-1.5">
        <span className="text-sm font-medium text-slate-400 line-through">观察分 {data.score}</span>
        <span className="rounded-full bg-red-50 px-2 py-0.5 text-[10px] font-medium text-red-600">演示数据</span>
      </span>
    );
  }

  if (data.score === null || data.score === undefined) {
    return (
      <span className="text-sm text-slate-400">评分待生成</span>
    );
  }

  const confidence = data.scoreConfidence;
  const confidenceBadge = confidence === "low"
    ? { label: "低置信度", tone: "bg-amber-50 text-amber-600" }
    : confidence === "medium"
    ? { label: "中等置信度", tone: "bg-blue-50 text-blue-600" }
    : null;

  return (
    <span className="flex items-center gap-1.5">
      <span className="text-sm font-semibold text-[var(--text-primary)]">
        简化观察分 {data.score}
        {isSimplified ? <span className="ml-1 text-[10px] font-normal text-slate-400">（简化模型）</span> : null}
      </span>
      {confidenceBadge ? (
        <span className={`rounded-full px-1.5 py-0.5 text-[10px] font-medium ${confidenceBadge.tone}`}>
          {confidenceBadge.label}
        </span>
      ) : null}
      <RatingBadge rating={data.rating} scoreSource={scoreSource} />
    </span>
  );
}

// ── Main ──
export default function StockDetailPage() {
  const params = useParams();
  const router = useRouter();
  const symbol = String(params.symbol || "");
  const [data, setData] = useState<StockDetailResponse | null>(null);
  const [latestScore, setLatestScore] = useState<StockLatestScore | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [fullscreenOpen, setFullscreenOpen] = useState(false);

  useEffect(() => {
    setLoading(true);
    setError("");
    getFreeStockDetail(symbol)
      .then(setData)
      .catch((err) => {
        setData(null);
        setError(err instanceof Error ? err.message : "数据加载失败");
      })
      .finally(() => setLoading(false));
    // 与列表同一最新 real_calculated 批次的评分，确保列表与详情一致
    getStockLatestScore(symbol)
      .then(setLatestScore)
      .catch(() => setLatestScore(null));
  }, [symbol]);

  const rawKlines = useMemo(() => {
    if (data?.klines?.length) return data.klines;
    if (data?.price_history?.length) return data.price_history;
    return [];
  }, [data?.klines, data?.price_history]);

  const chartKlines = useMemo(() => normalizeKlines(rawKlines), [rawKlines]);
  const canRenderKline = chartKlines.length >= 5;
  const dataTier = deriveDataTier(data);

  if (loading) {
    return (
      <div className="mx-auto max-w-[1280px] space-y-6 p-6">
        <SkeletonCard />
        <SkeletonCard />
      </div>
    );
  }

  if (error || !data?.quote) {
    return (
      <div className="mx-auto max-w-[900px] p-6" style={{ background: "var(--bg-page)" }}>
        <TopSearch />
        <div className="card mt-6 py-12 text-center">
          <p className="mb-2 text-h3">未找到该股票数据</p>
          <p className="text-caption">{error || `股票 ${symbol} 暂无可用行情`}</p>
          <button onClick={() => router.push("/stocks")} className="btn-primary mt-4 px-5 py-2 text-sm">
            返回股票库
          </button>
        </div>
      </div>
    );
  }

  const quote = data.quote;
  const latestPrice = quote?.latestPrice ?? null;
  const changePct = quote?.changePct ?? null;
  const stockName = quote?.name || data?.displayName || symbol;
  const stockSector = data?.profile?.industry || quote?.sector || "";
  const klineSourceLabel = data?.klines?.length ? "行情缓存" : data?.price_history?.length ? "本地历史行情" : "样本不足";

  return (
    <div className="mx-auto max-w-[1320px] space-y-6 p-6" style={{ background: "var(--bg-page)" }}>
      <TopSearch />

      {/* ── 数据状态横幅 ── */}
      <DataStatusBanner tier={dataTier} data={data} />
      <DataStatusPanel
        dataStatus={latestScore?.data_status || (dataTier === "real" ? "available" : dataTier === "partial" ? "partial" : "insufficient")}
        calculationMode={latestScore?.calculation_mode || (dataTier === "real" ? "full_fundamental" : dataTier === "partial" ? "partial_fundamental" : "insufficient")}
        asOf={latestScore?.as_of || data.scoreLineage?.updatedAt || data.quoteLineage?.updatedAt}
        source="数据库"
        coverage={latestScore?.completeness_score ?? null}
        confidence={latestScore?.confidence ?? null}
        methodVersion={latestScore?.method_version || null}
        isStale={latestScore?.is_stale || false}
        missingFields={latestScore?.missing_fields || data.scoreLineage?.dataQuality?.missingFields || []}
      />

      {/* ── 最新评分卡：与列表同一最新 real_calculated 批次，不展示 demo ── */}
      <LatestScoreCard score={latestScore} />

      <GlassCard>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-3">
              <h1 className="text-2xl font-bold text-[var(--text-heading)]">{sanitizeDisplayText(stockName)}</h1>
              <span className="font-mono text-sm font-semibold text-[var(--text-secondary)]">{symbol}</span>
              {quote?.sourceStatus ? <SourceBadge status={quote.sourceStatus} /> : null}
              <ScoreDisplay data={data} />
            </div>
            <p className="text-sm text-[var(--text-secondary)]">
              {stockSector || <span className="text-slate-400">行业待接入</span>}
              {data?.profile?.exchange ? ` / ${data.profile.exchange}` : ""}
              {data?.profile?.area ? ` / ${data.profile.area}` : ""}
            </p>
            {/* 仅在非演示且数据真实时显示投资逻辑 */}
            {data?.entryLogic && dataTier !== "demo" ? (
              <p className="text-xs text-[var(--text-secondary)]">观察逻辑：{data.entryLogic}</p>
            ) : null}
            {/* 演示数据警告 */}
            {dataTier === "demo" ? (
              <p className="text-xs text-red-600 font-medium">
                ⚠️ 此评分来自演示样本，不代表正式投研结论，不构成投资建议。
              </p>
            ) : null}
            {/* 数据不足警告 */}
            {dataTier === "insufficient" ? (
              <p className="text-xs text-amber-600 font-medium">
                当前数据不足以形成正式评分结论，建议关注数据完善后再进行评估。
              </p>
            ) : null}
          </div>

          <div className="text-right">
            <p className="font-mono text-4xl font-bold text-primary-500">{formatPrice(latestPrice)}</p>
            <p className={`mt-1 text-sm font-medium ${changePct != null && changePct > 0 ? "text-red-600" : changePct != null && changePct < 0 ? "text-green-600" : "text-slate-500"}`}>
              {changePct != null ? formatChangePct(changePct) : "暂无涨跌幅"}
            </p>
            {quote?.updatedAt ? <p className="text-[10px] text-slate-400">更新 {quote.updatedAt}</p> : null}
          </div>
        </div>

        <div className="mt-3 flex flex-wrap gap-2 text-[10px] text-slate-400">
          {quote?.sourceStatus ? <span>行情来源：{mapSourceLabel(quote.sourceStatus)}</span> : null}
          <span>评分口径：研究观察展示</span>
          <span>不构成投资建议</span>
        </div>
      </GlassCard>

      <StockQuoteMetricsCard
        quote={data.quote ?? null}
        profile={data.profile ?? null}
        valuation={data.valuation ?? null}
        concepts={data.concepts ?? []}
        chartKlines={chartKlines}
        weekChangePct={data.weekChangePct ?? null}
      />

      <GlassCard
        title="K 线走势"
        action={
          <div className="flex items-center gap-2">
            <span className="text-[10px] text-slate-400">数据来源：{klineSourceLabel}</span>
          </div>
        }
      >
        {canRenderKline ? (
          <TradingViewKlineChart data={chartKlines} height={580} onFullscreen={() => setFullscreenOpen(true)} />
        ) : (
          <div className="py-12 text-center text-[var(--text-secondary)]">
            <p className="mb-1 text-base font-medium">暂无 K 线数据</p>
            <p className="text-xs">当前股票缺少可用 OHLCV 历史行情，待数据补齐后展示。</p>
          </div>
        )}
      </GlassCard>

      {/* ── AI 分析状态提示 ── */}
      {data?.aiExplanationStatus && (
        <GlassCard title="AI 研究观察">
          {data.aiExplanation ? (
            <div className="space-y-3">
              <div className="flex items-center gap-2 text-xs text-slate-400">
                <span>来源：{data.aiExplanation.source === "ifind_skill" ? "iFinD 智能解读" : "本地模板说明"}</span>
                {data.aiExplanation.generatedAt ? <span>生成时间：{data.aiExplanation.generatedAt}</span> : null}
                {data.aiExplanation.cached ? <span className="rounded bg-blue-50 px-1.5 py-0.5 text-blue-600">缓存</span> : null}
              </div>
              <div className="prose prose-sm max-w-none text-sm leading-relaxed text-[var(--text-secondary)]">
                {data.aiExplanation.type === "template" ? (
                  <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs">
                    <p className="font-medium text-amber-800">本地模板说明</p>
                    <p className="mt-1 text-amber-700">
                      iFinD 智能解读服务暂不可用，当前为基础数据说明。如需 AI 深度分析，请在管理后台配置 iFinD 鉴权密钥。
                    </p>
                    {data.aiExplanation.content ? (
                      <p className="mt-2 text-amber-700 whitespace-pre-wrap">{data.aiExplanation.content}</p>
                    ) : null}
                  </div>
                ) : (
                  <p className="whitespace-pre-wrap text-sm leading-relaxed">{data.aiExplanation.content || "暂无分析内容"}</p>
                )}
              </div>
            </div>
          ) : (
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-center">
              <HelpCircle className="mx-auto mb-1 h-5 w-5 text-slate-400" />
              <p className="text-sm text-slate-500">AI 智能解读暂未生成</p>
              <p className="mt-1 text-xs text-slate-400">
                {data.aiExplanationStatus === "not_generated"
                  ? "iFinD 智能解读服务未配置或暂不可用。如需使用 AI 深度分析，请前往管理后台配置 iFinD 鉴权密钥。"
                  : "AI 分析生成中，请稍后刷新页面。"}
              </p>
            </div>
          )}
        </GlassCard>
      )}

      <KlineFullscreenModal
        open={fullscreenOpen}
        onClose={() => setFullscreenOpen(false)}
        data={chartKlines}
        title={`${stockName} ${symbol} K线走势`}
      />
    </div>
  );
}

// ──────────────────────────────────────────────────────────────────
// 最新评分卡：与列表同一最新 real_calculated 批次，不展示 demo
// ──────────────────────────────────────────────────────────────────
function LatestScoreCard({ score }: { score: StockLatestScore | null }) {
  if (!score) {
    return (
      <div className="card p-4">
        <p className="text-sm font-medium text-slate-700">最新评分</p>
        <p className="mt-2 text-xs text-slate-400">评分数据加载中或暂不可用。</p>
      </div>
    );
  }

  if (score.unavailable) {
    return (
      <div className="card p-4">
        <div className="flex items-center justify-between gap-3">
          <p className="text-sm font-medium text-slate-700">最新评分</p>
          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] text-slate-500">暂无正式评分</span>
        </div>
        <p className="mt-2 text-xs text-slate-500">{score.message || "当前股票暂无正式评分"}</p>
        <p className="mt-1 text-[11px] text-slate-400">{score.note || "观察分用于结构化整理研究信息，不构成投资建议。"}</p>
      </div>
    );
  }

  const subScores = [
    { label: "估值分", value: score.valuation_score },
    { label: "质量分", value: score.quality_score },
    { label: "成长分", value: score.growth_score },
    { label: "趋势分", value: score.trend_score },
    { label: "风险分", value: score.risk_score },
  ];

  return (
    <div className="card p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm font-medium text-slate-700">最新评分</p>
          <p className="mt-0.5 text-xs text-slate-400">
            评分日期 {score.score_date || "--"} · 计算模式 {score.calculation_mode || "unknown"} · 数据完整度 {score.data_completeness ?? "--"}%
          </p>
        </div>
        <div className="text-right">
          <p className="font-mono text-lg font-semibold text-slate-800">{score.total_score != null ? score.total_score.toFixed(1) : "--"}</p>
          <span className="inline-block rounded-full bg-primary-50 px-2 py-0.5 text-[11px] font-medium text-primary-700">
            {score.rating_label || mapSignalLabel(score.rating || "")}
          </span>
        </div>
      </div>

      <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-5">
        {subScores.map((item) => (
          <div key={item.label} className="rounded-lg border border-slate-100 bg-slate-50 px-2 py-1.5 text-center">
            <p className="text-[11px] text-slate-400">{item.label}</p>
            <p className="mt-0.5 font-mono text-sm font-medium text-slate-700">{item.value != null ? item.value.toFixed(1) : "--"}</p>
          </div>
        ))}
      </div>

      {score.reason_summary ? (
        <p className="mt-3 text-xs leading-5 text-slate-600">{sanitizeDisplayText(score.reason_summary, "评分理由文本存在编码异常，请以结构化分项和数据状态为准。")}</p>
      ) : null}
      <p className="mt-2 text-[11px] text-slate-400">观察分用于结构化整理研究信息，不构成投资建议。</p>
    </div>
  );
}
