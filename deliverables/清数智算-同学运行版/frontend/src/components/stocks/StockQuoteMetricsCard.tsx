"use client";

import type { KLineBar } from "@/lib/technicalIndicators";
import { calculateWeekChangePct } from "@/lib/technicalIndicators";
import type {
  FreeStockQuote,
  StockProfile,
  ValuationData,
} from "@/types/freeStock";
import {
  formatPrice,
  formatChange,
  formatChangePct,
  formatVolume,
  formatTurnover,
  formatTurnoverRate,
} from "@/lib/formatters";

interface Props {
  quote: FreeStockQuote | null;
  profile: StockProfile | null;
  valuation: ValuationData | null;
  concepts: string[];
  /** 已 normalize 的 K 线（用于 fallback 推导最新价 / 涨跌 / 近一周涨幅） */
  chartKlines: KLineBar[];
  /** 后端预计算的近一周涨幅（%），优先使用；为 null 时回退客户端计算 */
  weekChangePct?: number | null;
}

interface Metric {
  label: string;
  value: string;
  /** 涨跌颜色：up / down / neutral */
  tone?: "up" | "down" | "neutral";
}

/**
 * 基础行情指标卡片
 * - 缺失值统一 "--"，不填 0 误导
 * - 行业缺失显示弱化"行业待接入"
 * - 概念只显示真实值，本地映射标注说明
 * - 近一周涨幅按最近 5 个交易日计算（非自然周）
 */
export default function StockQuoteMetricsCard({
  quote,
  profile,
  valuation,
  concepts,
  chartKlines,
  weekChangePct: backendWeekChangePct,
}: Props) {
  const latestKline = chartKlines.length > 0 ? chartKlines[chartKlines.length - 1] : null;
  const prevKline = chartKlines.length >= 2 ? chartKlines[chartKlines.length - 2] : null;

  // === 各字段推导 ===
  // 最新价
  const latestPrice =
    quote?.latestPrice && quote.latestPrice > 0
      ? quote.latestPrice
      : latestKline?.close && latestKline.close > 0
        ? latestKline.close
        : null;

  // 涨跌额 / 涨跌幅
  let changeAbs: number | null = null;
  let changePct: number | null = null;
  if (quote && typeof quote.change === "number" && Number.isFinite(quote.change)) {
    changeAbs = quote.change;
  } else if (latestKline && prevKline && prevKline.close > 0) {
    changeAbs = +(latestKline.close - prevKline.close).toFixed(2);
  }
  if (quote && typeof quote.changePct === "number" && Number.isFinite(quote.changePct) && quote.changePct !== 0) {
    changePct = quote.changePct;
  } else if (latestKline && prevKline && prevKline.close > 0) {
    changePct = +((latestKline.close / prevKline.close - 1) * 100).toFixed(2);
  }

  // 开 / 高 / 低 / 昨收
  const openPrice = quote?.open && quote.open > 0 ? quote.open : latestKline?.open ?? null;
  const highPrice = quote?.high && quote.high > 0 ? quote.high : latestKline?.high ?? null;
  const lowPrice = quote?.low && quote.low > 0 ? quote.low : latestKline?.low ?? null;
  const preClose = quote?.preClose && quote.preClose > 0 ? quote.preClose : prevKline?.close ?? null;

  // 成交量 / 成交额
  const volume = quote?.volume && quote.volume > 0 ? quote.volume : latestKline?.volume ?? null;
  const amount =
    quote?.amount && quote.amount > 0
      ? quote.amount
      : latestKline?.amount && latestKline.amount > 0
        ? latestKline.amount
        : null;

  // 换手率（0/null 显示 --）
  const turnoverRate = valuation?.turnover_rate ?? null;

  // 近一周涨幅（优先后端预计算，兜底客户端近 5 个交易日计算）
  const weekChangePct = backendWeekChangePct != null ? backendWeekChangePct : calculateWeekChangePct(chartKlines);

  // 行业
  const industry = profile?.industry || quote?.sector || "";
  // 概念
  const hasConcepts = concepts && concepts.length > 0;

  // === 卡片指标网格 ===
  const priceTone = changePct != null && changePct > 0 ? "up" : changePct != null && changePct < 0 ? "down" : "neutral";

  const metrics: Metric[] = [
    { label: "最新价", value: formatPrice(latestPrice), tone: priceTone },
    {
      label: "涨跌额",
      value: formatChange(changeAbs),
      tone: changeAbs != null && changeAbs > 0 ? "up" : changeAbs != null && changeAbs < 0 ? "down" : "neutral",
    },
    {
      label: "涨跌幅",
      value: formatChangePct(changePct),
      tone:
        changePct != null && changePct > 0
          ? "up"
          : changePct != null && changePct < 0
            ? "down"
            : "neutral",
    },
    { label: "开盘价", value: formatPrice(openPrice) },
    { label: "最高价", value: formatPrice(highPrice) },
    { label: "最低价", value: formatPrice(lowPrice) },
    { label: "昨收", value: formatPrice(preClose) },
    { label: "成交量", value: formatVolume(volume) },
    { label: "成交额", value: formatTurnover(amount) },
    { label: "换手率", value: formatTurnoverRate(turnoverRate) },
    {
      label: "近一周涨幅",
      value: weekChangePct != null ? formatChangePct(weekChangePct) : "样本不足",
      tone:
        weekChangePct != null && weekChangePct > 0
          ? "up"
          : weekChangePct != null && weekChangePct < 0
            ? "down"
            : "neutral",
    },
  ];

  const toneClass = (t?: "up" | "down" | "neutral") =>
    t === "up" ? "text-red-600" : t === "down" ? "text-green-600" : "text-gray-700";

  return (
    <div className="card">
      <div className="mb-3 flex items-center justify-between">
        <h3 className="text-sm font-semibold text-gray-700">基础行情指标</h3>
        <span className="text-[10px] text-gray-400">
          {quote?.updatedAt ? `行情截至 ${quote.updatedAt}` : "行情暂不可用"}
        </span>
      </div>

      {/* 数值网格 */}
      <div className="grid grid-cols-2 gap-2 md:grid-cols-3 lg:grid-cols-4">
        {metrics.map((m) => (
          <div
            key={m.label}
            className="rounded-lg border border-gray-100 bg-white px-3 py-2"
          >
            <p className="text-[11px] text-gray-500">{m.label}</p>
            <p className={`mt-1 font-mono text-sm font-semibold ${toneClass(m.tone)}`}>{m.value}</p>
          </div>
        ))}
      </div>

      {/* 行业 / 概念 */}
      <div className="mt-3 flex flex-wrap items-start gap-2">
        <div className="flex items-center gap-1.5">
          <span className="text-xs text-gray-500">行业</span>
          {industry ? (
            <span className="rounded bg-blue-50 px-2 py-0.5 text-xs text-blue-700">{industry}</span>
          ) : (
            <span className="rounded bg-gray-100 px-2 py-0.5 text-xs text-gray-400">行业待接入</span>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          <span className="text-xs text-gray-500">概念</span>
          {hasConcepts
            ? concepts.slice(0, 6).map((c) => (
                <span key={c} className="rounded bg-purple-50 px-2 py-0.5 text-xs text-purple-700">
                  {c}
                </span>
              ))
            : <span className="text-xs text-gray-400">暂无</span>}
        </div>
      </div>

      {hasConcepts && (
        <p className="mt-1.5 text-[10px] text-gray-400">本地概念映射，仅作研究归类参考</p>
      )}

      {/* 数据来源说明（不暴露开发字段） */}
      <div className="mt-2 text-[10px] text-gray-400">
        数据来源：公开市场行情数据 · 近一周涨幅按最近 5 个交易日计算
      </div>
    </div>
  );
}
