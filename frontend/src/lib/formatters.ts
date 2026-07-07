/**
 * 前端通用格式化函数
 * - 缺失值统一显示 "--"
 * - 不暴露 undefined / null / NaN / Infinity
 * - 复用 utils.ts 已有 formatPercent / formatAmount / formatNumber / formatMarketCap
 */
import { formatPercent, formatAmount, formatNumber, formatMarketCap } from "./utils";

/** 任意可能缺失的值 → 统一占位 */
export function formatNullable(value: number | null | undefined, fallback = "--"): string {
  if (value === null || value === undefined || Number.isNaN(value) || !Number.isFinite(value)) return fallback;
  return String(value);
}

/** 价格（保留 2 位小数） */
export function formatPrice(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value) || !Number.isFinite(value)) return "--";
  return value.toFixed(2);
}

/** 成交量（适配 A 股手/股，转 万 / 亿） */
export function formatVolume(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value) || !Number.isFinite(value) || value <= 0) return "--";
  if (value >= 1e8) return `${(value / 1e8).toFixed(2)}亿`;
  if (value >= 1e4) return `${(value / 1e4).toFixed(2)}万`;
  return value.toFixed(0);
}

/** 成交额（适配 元 → 万 / 亿） */
export function formatTurnover(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value) || !Number.isFinite(value) || value <= 0) return "--";
  return formatAmount(value);
}

/** 涨跌幅（自带 + 号，A 股涨红跌绿由调用方决定颜色） */
export function formatChangePct(value: number | null | undefined): string {
  return formatPercent(value, 2);
}

/** 涨跌额（保留 2 位小数，带正号） */
export function formatChange(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value) || !Number.isFinite(value)) return "--";
  const sign = value > 0 ? "+" : "";
  return `${sign}${value.toFixed(2)}`;
}

/** 换手率（百分比，0/null/缺失显示 "--" 而非 0.00% 误导） */
export function formatTurnoverRate(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value) || !Number.isFinite(value) || value <= 0) return "--";
  return `${value.toFixed(2)}%`;
}

/** 市值（复用 formatMarketCap） */
export function formatMarketValue(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value) || !Number.isFinite(value) || value <= 0) return "--";
  return formatMarketCap(value);
}

/** 一般数值（复用 formatNumber） */
export function formatGeneral(value: number | null | undefined, decimals = 2): string {
  return formatNumber(value, decimals);
}
