/**
 * 前端技术指标计算库
 * 所有函数在数据不足时返回 null，不报错，不补假数据
 */

export interface KLineBar {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  amount?: number | null;
  turnoverRate?: number | null;
}

export interface MABar { value: number | null; }
export interface BollBar { mid: number | null; upper: number | null; lower: number | null; }
export interface MACDBar { dif: number | null; dea: number | null; macd: number | null; }
export interface KDJBar { k: number | null; d: number | null; j: number | null; }
export interface HighLow { highest: { bar: KLineBar; index: number } | null; lowest: { bar: KLineBar; index: number } | null; }

/**
 * 统一 K 线数据格式
 * 过滤非法 bar，按日期升序，去重
 * 接受任意来源的原始数据（API 响应、缓存、fallback 等），输出标准 KLineBar
 */
/**
 * 统一 K 线数据格式
 * 过滤非法 bar，按日期升序，去重
 * 接受任意来源的原始数据（API 响应、缓存、fallback 等），输出标准 KLineBar
 * 参数使用 any[] 是因为不同数据源（KlineBar / PriceHistoryBar / 自由格式 JSON）
 * 字段名和类型均可能不同，函数内部自行校验和转换
 */
export function normalizeKlines(raw: readonly any[] | null | undefined): KLineBar[] {
  if (!raw || !Array.isArray(raw)) return [];
  const map = new Map<string, KLineBar>();
  for (const item of raw) {
    if (!item || typeof item !== "object") continue;
    const date = String(item.date || item.trade_date || "").slice(0, 10);
    const open = Number(item.open);
    const high = Number(item.high);
    const low = Number(item.low);
    const close = Number(item.close);
    const vol = Number(item.volume || 0);
    const amount = item.amount != null ? Number(item.amount) : undefined;
    const turnoverRate = item.turnoverRate != null ? Number(item.turnoverRate) : item.turnover_rate != null ? Number(item.turnover_rate) : undefined;
    if (!date || isNaN(open) || isNaN(high) || isNaN(low) || isNaN(close)) continue;
    if (open <= 0 || high <= 0 || low <= 0 || close <= 0) continue;
    if (high < low) continue;
    const bar: KLineBar = {
      date,
      open,
      high,
      low,
      close,
      volume: isNaN(vol) ? 0 : vol,
    };
    if (amount != null && !isNaN(amount) && amount > 0) bar.amount = amount;
    if (turnoverRate != null && !isNaN(turnoverRate) && turnoverRate > 0) bar.turnoverRate = turnoverRate;
    map.set(date, bar);
  }
  return Array.from(map.values()).sort((a, b) => a.date.localeCompare(b.date));
}

/** 简单移动平均线 */
export function calculateMA(bars: KLineBar[], period: number): (number | null)[] {
  if (!bars || bars.length < period) return bars.map(() => null);
  const result: (number | null)[] = [];
  for (let i = 0; i < bars.length; i++) {
    if (i < period - 1) {
      result.push(null);
    } else {
      let sum = 0;
      for (let j = i - period + 1; j <= i; j++) sum += bars[j].close;
      result.push(+(sum / period).toFixed(2));
    }
  }
  return result;
}

/** 布林带 Bollinger Bands (20, 2) */
export function calculateBollingerBands(
  bars: KLineBar[],
  period = 20,
  multiplier = 2
): BollBar[] {
  const result: BollBar[] = [];
  for (let i = 0; i < bars.length; i++) {
    if (i < period - 1) {
      result.push({ mid: null, upper: null, lower: null });
    } else {
      let sum = 0;
      for (let j = i - period + 1; j <= i; j++) sum += bars[j].close;
      const mid = sum / period;
      let variance = 0;
      for (let j = i - period + 1; j <= i; j++) variance += (bars[j].close - mid) ** 2;
      const std = Math.sqrt(variance / period);
      result.push({
        mid: +mid.toFixed(2),
        upper: +(mid + multiplier * std).toFixed(2),
        lower: +(mid - multiplier * std).toFixed(2),
      });
    }
  }
  return result;
}

/** MACD (12, 26, 9) */
export function calculateMACD(
  bars: KLineBar[],
  fast = 12,
  slow = 26,
  signalPeriod = 9
): MACDBar[] {
  if (!bars || bars.length < slow) return bars.map(() => ({ dif: null, dea: null, macd: null }));

  const closes = bars.map((b) => b.close);
  const ema = (data: number[], period: number): number[] => {
    const k = 2 / (period + 1);
    const result = [data[0]];
    for (let i = 1; i < data.length; i++) result.push(data[i] * k + result[i - 1] * (1 - k));
    return result;
  };

  const emaFast = ema(closes, fast);
  const emaSlow = ema(closes, slow);
  const dif = emaFast.map((v, i) => +(v - emaSlow[i]).toFixed(4));
  const dea = ema(dif, signalPeriod).map((v) => +v.toFixed(4));

  return dif.map((d, i) => ({
    dif: d,
    dea: dea[i],
    macd: +((d - dea[i]) * 2).toFixed(4),
  }));
}

/** KDJ (9) */
export function calculateKDJ(bars: KLineBar[], period = 9): KDJBar[] {
  const result: KDJBar[] = [];
  let prevK = 50;
  let prevD = 50;

  for (let i = 0; i < bars.length; i++) {
    if (i < period - 1) {
      result.push({ k: null, d: null, j: null });
      continue;
    }
    let highMax = -Infinity;
    let lowMin = Infinity;
    for (let j = i - period + 1; j <= i; j++) {
      highMax = Math.max(highMax, bars[j].high);
      lowMin = Math.min(lowMin, bars[j].low);
    }
    const rsv = highMax === lowMin ? 50 : ((bars[i].close - lowMin) / (highMax - lowMin)) * 100;
    const k = +(prevK * 2 / 3 + rsv / 3).toFixed(2);
    const d = +(prevD * 2 / 3 + k / 3).toFixed(2);
    const j = +(3 * k - 2 * d).toFixed(2);
    prevK = k;
    prevD = d;
    result.push({ k, d, j });
  }
  return result;
}

/** 最高点 / 最低点（基于传入切片，调用方负责切片对应可视区） */
export function findHighLowPoints(bars: KLineBar[]): HighLow {
  if (!bars || bars.length === 0) return { highest: null, lowest: null };
  let hiIdx = 0, loIdx = 0;
  for (let i = 1; i < bars.length; i++) {
    if (bars[i].high > bars[hiIdx].high) hiIdx = i;
    if (bars[i].low < bars[loIdx].low) loIdx = i;
  }
  return {
    highest: { bar: bars[hiIdx], index: hiIdx },
    lowest: { bar: bars[loIdx], index: loIdx },
  };
}

/**
 * 近一周涨幅（近 5 个交易日 close 涨跌幅）
 * - 输入已 normalize 的日线数据（按日期升序）
 * - 取最后一根 close 与倒数第 6 根 close
 * - 不足 6 根或前值 <= 0 返回 null
 * - 这是近 5 个交易日涨幅，不是自然周涨幅
 */
export function calculateWeekChangePct(klines: KLineBar[]): number | null {
  if (!klines || klines.length < 6) return null;
  const sorted = [...klines].sort((a, b) => a.date.localeCompare(b.date));
  const latestClose = sorted[sorted.length - 1].close;
  const previousClose = sorted[sorted.length - 6].close;
  if (!latestClose || !previousClose || previousClose <= 0) return null;
  return +((latestClose / previousClose - 1) * 100).toFixed(2);
}

/**
 * 成交量移动平均线
 * 使用简单移动平均（SMA），period 支持 5 和 10。
 * - volume 为 null/undefined 时不参与计算
 * - 窗口内存在缺失 volume 时该点不输出
 * - 0 是真实值，参与计算
 * - 不足 period 根有效数据时返回空数组
 */
export function calculateVolumeMA(
  bars: KLineBar[],
  period: number,
): Array<{ time: string; value: number }> {
  if (!bars || bars.length < period || period <= 0) return [];
  const result: Array<{ time: string; value: number }> = [];
  for (let i = period - 1; i < bars.length; i++) {
    let sum = 0;
    let validCount = 0;
    let hasNull = false;
    for (let j = i - period + 1; j <= i; j++) {
      const v = bars[j]?.volume;
      if (v == null || isNaN(v)) {
        hasNull = true;
        break;
      }
      sum += v;
      validCount++;
    }
    if (hasNull || validCount < period) continue;
    result.push({
      time: bars[i].date,
      value: Math.round(sum / validCount),
    });
  }
  return result;
}
