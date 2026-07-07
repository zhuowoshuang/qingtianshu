"use client";

import React, { useEffect, useRef, useState, useMemo, useCallback, memo, type MutableRefObject } from "react";
import {
  createChart, IChartApi, ISeriesApi, IPaneApi,
  CandlestickSeries, CandlestickData,
  HistogramSeries, HistogramData,
  LineSeries, LineData,
  LineStyle, ColorType, Time, createSeriesMarkers, SeriesMarker, SeriesMarkerShape,
} from "lightweight-charts";
import type { KLineBar } from "@/lib/technicalIndicators";
import {
  normalizeKlines, calculateBollingerBands, calculateMACD, calculateKDJ,
  findHighLowPoints, calculateVolumeMA,
} from "@/lib/technicalIndicators";
import { aggregateKlines, type KlinePeriod } from "@/lib/klineAggregation";
import { formatPrice, formatVolume } from "@/lib/formatters";

// ==================== Types ====================

interface Props { data: KLineBar[]; height?: number; hideFullscreenButton?: boolean; onFullscreen?: () => void; }

type PaneIndex = 0 | 1 | 2;

interface MAConfigItem { period: number; color: string; label: string; }
const MA_CONFIG: MAConfigItem[] = [
  { period: 5, color: "#e5e7eb", label: "MA5" },
  { period: 10, color: "#f59e0b", label: "MA10" },
  { period: 60, color: "#a78bfa", label: "MA60" },
  { period: 120, color: "#22d3ee", label: "MA120" },
];

const BOLL_COLORS = { upper: "#c4b5fd", mid: "#94a3b8", lower: "#c4b5fd" };

// ==================== Theme ====================
const DARK_BG = "#0d0d0d";
const GRID_COLOR = "#2a1515";
const TEXT_PRIMARY = "#d1d5db";
const TEXT_MUTED = "#6b7280";
const BORDER_COLOR = "#2a2525";
const UP_COLOR = "#ef4444";
const DOWN_COLOR = "#22d3ee";

// ==================== Helpers ====================

function nd(d: string): string {
  if (/^\d{8}$/.test(d)) return `${d.slice(0,4)}-${d.slice(4,6)}-${d.slice(6,8)}`;
  return d;
}

function diff(cur: number, prev: number): number {
  if (!prev || prev === 0) return 0;
  return +(((cur - prev) / prev) * 100).toFixed(2);
}

const PERIODS: { key: KlinePeriod; label: string; minBars: number }[] = [
  { key: "daily", label: "日线", minBars: 1 },
  { key: "weekly", label: "周线", minBars: 2 },
  { key: "monthly", label: "月线", minBars: 2 },
];

function barsForWidth(w: number): number {
  if (w >= 1440) return 120;
  if (w >= 1200) return 110;
  if (w >= 1024) return 90;
  if (w >= 768) return 70;
  return 50;
}

const PANE_RATIOS = [0.60, 0.17, 0.23];

// ==================== Main Component ====================

function TradingViewKlineChartInner({ data, height = 580, hideFullscreenButton = false, onFullscreen }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const panesRef = useRef<IPaneApi<Time>[]>([]);
  const candleRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const volRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const volMA5Ref = useRef<ISeriesApi<"Line"> | null>(null);
  const volMA10Ref = useRef<ISeriesApi<"Line"> | null>(null);
  const macdHistRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const difRef = useRef<ISeriesApi<"Line"> | null>(null);
  const deaRef = useRef<ISeriesApi<"Line"> | null>(null);
  const kdjRefs = useRef<ISeriesApi<"Line">[]>([]);
  const maRefs = useRef<ISeriesApi<"Line">[]>([]);
  const bollRefs = useRef<ISeriesApi<"Line">[]>([]);
  const markersRef = useRef<{ setMarkers(m: SeriesMarker<Time>[]): void } | null>(null);
  const visibleRangeRef = useRef<{ from: number; to: number } | null>(null) as MutableRefObject<{ from: number; to: number } | null>;
  const isDisposingRef = useRef(false);

  const [period, setPeriod] = useState<KlinePeriod>("daily");
  const [mainOverlay, setMainOverlay] = useState<"ma" | "boll">("ma");
  const [lowerInd, setLowerInd] = useState<"macd" | "kdj">("macd");
  const [ohlc, setOhlc] = useState<{
    date: string; open: number; high: number; low: number; close: number;
    change: number; changePct: number; vol: number;
    ma5?: number; ma10?: number; ma60?: number; ma120?: number;
    bollU?: number; bollM?: number; bollL?: number;
    dif?: number; dea?: number; macdV?: number; k?: number; d?: number; j?: number;
    volMA5?: number; volMA10?: number;
  } | null>(null);
  const [hints, setHints] = useState<string[]>([]);

  const cleanData = useMemo(() => normalizeKlines(data || []), [data]);
  const periodData = useMemo(() => aggregateKlines(cleanData, period), [cleanData, period]);
  const visibleBars = barsForWidth(typeof window !== "undefined" ? window.innerWidth : 1440);

  // ---- yearly check ----
  const yearlyOk = useMemo(() => {
    if (!cleanData.length) return false;
    const years = new Set(cleanData.map(b => b.date.slice(0, 4)));
    return years.size >= 2;
  }, [cleanData]);

  // ==================== Effect A: Create Chart (once) ====================
  useEffect(() => {
    if (!containerRef.current || periodData.length === 0) return;

    const container = containerRef.current;
    const totalH = height;
    const paneH = PANE_RATIOS.map(r => Math.round((totalH - 56) * r));

    // Cleanup previous
    if (chartRef.current) {
      isDisposingRef.current = true;
      chartRef.current.remove();
      chartRef.current = null;
      panesRef.current = [];
      isDisposingRef.current = false;
    }

    const chart = createChart(container, {
      width: container.clientWidth,
      height: totalH,
      layout: {
        background: { type: ColorType.Solid, color: DARK_BG },
        textColor: TEXT_MUTED,
        fontSize: 11,
        fontFamily: "'JetBrains Mono', 'Inter', 'PingFang SC', 'Microsoft YaHei', monospace",
      },
      grid: {
        vertLines: { color: "rgba(42,21,21,0.4)" },
        horzLines: { color: GRID_COLOR, style: 1 },
      },
      crosshair: {
        mode: 0,
        vertLine: { width: 1, color: "#475569", style: 2, labelBackgroundColor: "#1e293b" },
        horzLine: { width: 1, color: "#475569", style: 2, labelBackgroundColor: "#1e293b" },
      },
      rightPriceScale: {
        borderColor: BORDER_COLOR,
        scaleMargins: { top: 0.06, bottom: 0.06 },
        borderVisible: true,
      },
      timeScale: {
        borderColor: BORDER_COLOR,
        timeVisible: false,
        secondsVisible: false,
        barSpacing: Math.max(6, Math.floor((container.clientWidth - 70) / visibleBars)),
        minBarSpacing: 3,
        rightOffset: 3,
      },
      addDefaultPane: false,
    });

    chartRef.current = chart;

    // Create 3 panes
    const p0 = chart.addPane(); // pane 0: price
    const p1 = chart.addPane(); // pane 1: volume
    const p2 = chart.addPane(); // pane 2: MACD/KDJ
    p0.setHeight(paneH[0]);
    p1.setHeight(paneH[1]);
    p2.setHeight(paneH[2]);
    panesRef.current = [p0, p1, p2];

    // --- Pane 0: Candles ---
    const candleSeries = chart.addSeries(CandlestickSeries, {
      upColor: UP_COLOR, downColor: DOWN_COLOR,
      borderUpColor: UP_COLOR, borderDownColor: DOWN_COLOR,
      wickUpColor: UP_COLOR, wickDownColor: DOWN_COLOR,
    }, 0);
    candleRef.current = candleSeries;
    const markersPlugin = createSeriesMarkers(candleSeries, []);
    markersRef.current = markersPlugin as unknown as typeof markersRef.current;

    // --- Pane 1: Volume ---
    const volSeries = chart.addSeries(HistogramSeries, {
      priceFormat: { type: "volume" },
      priceScaleId: "vol",
    }, 1);
    chart.priceScale("vol", 1).applyOptions({
      borderColor: BORDER_COLOR,
    });
    volRef.current = volSeries;

    const volMA5 = chart.addSeries(LineSeries, {
      color: "#f59e0b", lineWidth: 1, priceScaleId: "vol", lastValueVisible: false, priceLineVisible: false,
    }, 1);
    volMA5Ref.current = volMA5;
    const volMA10 = chart.addSeries(LineSeries, {
      color: "#a78bfa", lineWidth: 1, priceScaleId: "vol", lastValueVisible: false, priceLineVisible: false,
    }, 1);
    volMA10Ref.current = volMA10;

    // --- Pane 2: MACD (default) ---
    const macdHist = chart.addSeries(HistogramSeries, {
      priceScaleId: "lower",
    }, 2);
    macdHistRef.current = macdHist;
    const difS = chart.addSeries(LineSeries, {
      color: "#e5e7eb", lineWidth: 1, priceScaleId: "lower", lastValueVisible: false, priceLineVisible: false,
    }, 2);
    difRef.current = difS;
    const deaS = chart.addSeries(LineSeries, {
      color: "#f59e0b", lineWidth: 1, priceScaleId: "lower", lastValueVisible: false, priceLineVisible: false,
    }, 2);
    deaRef.current = deaS;
    chart.priceScale("lower", 2).applyOptions({
      borderColor: BORDER_COLOR,
    });

    // ---- Update data ----
    updateChartData(chart, candleRef, volRef, volMA5Ref, volMA10Ref,
      macdHistRef, difRef, deaRef, kdjRefs, maRefs, bollRefs,
      periodData, "ma", "macd", visibleBars, setHints);
    saveVisibleRange(chart, visibleRangeRef);

    // ---- Crosshair ----
    chart.subscribeCrosshairMove((param) => {
      if (isDisposingRef.current) return;
      if (!param.time || !param.point) { setOhlc(null); return; }
      const cd = param.seriesData.get(candleSeries) as CandlestickData | undefined;
      if (!cd) { setOhlc(null); return; }
      const idx = periodData.findIndex(b => nd(b.date) === param.time);
      const bar = idx >= 0 ? periodData[idx] : null;
      const prevBar = idx > 0 ? periodData[idx - 1] : null;
      const chgPct = prevBar ? diff(cd.close, prevBar.close) : 0;
      const chg = prevBar ? +(cd.close - prevBar.close).toFixed(2) : 0;

      // MA values
      const maVals: Record<string, number> = {};
      for (const ma of MA_CONFIG) {
        if (idx >= ma.period - 1) {
          let sum = 0;
          for (let j = idx - ma.period + 1; j <= idx; j++) sum += periodData[j].close;
          maVals[ma.label] = +(sum / ma.period).toFixed(2);
        }
      }
      // BOLL
      let bollVals: { u?: number; m?: number; l?: number } = {};
      if (idx >= 19) {
        const sl = periodData.slice(idx - 19, idx + 1);
        const b = calculateBollingerBands(sl, 20, 2);
        const last = b[b.length - 1];
        if (last) bollVals = { u: last.upper ?? undefined, m: last.mid ?? undefined, l: last.lower ?? undefined };
      }
      // MACD/KDJ
      let subVals: Record<string, number> = {};
      if (lowerInd === "macd" && idx >= 25) {
        const m = calculateMACD(periodData)[idx];
        if (m) {
          if (m.dif != null) subVals.dif = m.dif;
          if (m.dea != null) subVals.dea = m.dea;
          if (m.macd != null) subVals.macdV = m.macd;
        }
      } else if (lowerInd === "kdj" && idx >= 8) {
        const k = calculateKDJ(periodData)[idx];
        if (k) {
          if (k.k != null) subVals.k = k.k;
          if (k.d != null) subVals.d = k.d;
          if (k.j != null) subVals.j = k.j;
        }
      }
      // vol MA
      let vma5: number | undefined, vma10: number | undefined;
      if (idx >= 4) {
        let s5 = 0, s10 = 0;
        for (let j = idx - 4; j <= idx; j++) s5 += periodData[j].volume || 0;
        vma5 = Math.round(s5 / 5);
        if (idx >= 9) {
          for (let j = idx - 9; j <= idx; j++) s10 += periodData[j].volume || 0;
          vma10 = Math.round(s10 / 10);
        }
      }

      setOhlc({
        date: String(param.time), open: cd.open, high: cd.high, low: cd.low, close: cd.close,
        change: chg, changePct: chgPct, vol: bar?.volume || 0,
        ma5: maVals["MA5"], ma10: maVals["MA10"], ma60: maVals["MA60"], ma120: maVals["MA120"],
        bollU: bollVals.u, bollM: bollVals.m, bollL: bollVals.l,
        dif: subVals.dif, dea: subVals.dea, macdV: subVals.macdV,
        k: subVals.k, d: subVals.d, j: subVals.j,
        volMA5: vma5, volMA10: vma10,
      });
    });

    // ---- Resize ----
    const onResize = () => {
      if (chartRef.current && container) {
        chartRef.current.applyOptions({ width: container.clientWidth, height: totalH });
      }
    };
    window.addEventListener("resize", onResize);

    // ---- Cleanup ----
    return () => {
      window.removeEventListener("resize", onResize);
      isDisposingRef.current = true;
      if (chartRef.current) { chartRef.current.remove(); chartRef.current = null; }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cleanData.length > 0]); // Only re-create if data fundamentally changes (e.g. different stock)

  // ==================== Effect B: Update data (period change) ====================
  useEffect(() => {
    if (!chartRef.current || periodData.length === 0) return;
    const chart = chartRef.current;
    saveVisibleRange(chart, visibleRangeRef);
    updateChartData(chart, candleRef, volRef, volMA5Ref, volMA10Ref,
      macdHistRef, difRef, deaRef, kdjRefs, maRefs, bollRefs,
      periodData, mainOverlay, lowerInd, visibleBars, setHints);
    restoreVisibleRange(chart, visibleRangeRef, periodData.length, visibleBars);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [periodData]);

  // ==================== Effect C: Switch MA/BOLL ====================
  useEffect(() => {
    if (!chartRef.current || periodData.length === 0) return;
    clearOverlaySeries(chartRef.current, maRefs, bollRefs);
    if (mainOverlay === "ma") {
      addMASeries(chartRef.current, periodData, maRefs);
    } else {
      addBOLLSeries(chartRef.current, periodData, bollRefs);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mainOverlay]);

  // ==================== Effect D: Switch MACD/KDJ ====================
  useEffect(() => {
    if (!chartRef.current || periodData.length === 0) return;
    clearLowerSeries(chartRef.current, macdHistRef, difRef, deaRef, kdjRefs);
    if (lowerInd === "macd") {
      addMACDSeries(chartRef.current, periodData, macdHistRef, difRef, deaRef);
    } else {
      addKDJSeries(chartRef.current, periodData, kdjRefs);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lowerInd, periodData]);

  // ==================== Empty / Error states ====================
  if (!cleanData || cleanData.length === 0) {
    return <KlineShell hideFullscreen={hideFullscreenButton} onFullscreen={onFullscreen}
      period={period} setPeriod={setPeriod}
      mainOverlay={mainOverlay} setMainOverlay={setMainOverlay}
      lowerInd={lowerInd} setLowerInd={setLowerInd}
      yearlyOk={yearlyOk}>
      <div className="flex items-center justify-center h-48 text-gray-400 text-sm">
        <p className="text-base font-medium text-gray-500">暂无 K 线数据</p>
      </div>
    </KlineShell>;
  }

  return (
    <KlineShell hideFullscreen={hideFullscreenButton} onFullscreen={onFullscreen}
      period={period} setPeriod={setPeriod}
      mainOverlay={mainOverlay} setMainOverlay={setMainOverlay}
      lowerInd={lowerInd} setLowerInd={setLowerInd}
      yearlyOk={yearlyOk}>
      {/* OHLC Info Bar */}
      <OhlcBar data={ohlc} mainOverlay={mainOverlay} lowerInd={lowerInd} bar={periodData[periodData.length - 1] ?? null} />

      {/* Hints */}
      {hints.length > 0 && (
        <div className="px-3 py-1 bg-amber-900/30 border-b border-amber-800/30 text-xs text-amber-400">
          {hints.join(" · ")}
        </div>
      )}

      {/* Chart */}
      <div ref={containerRef} />

      {/* Pane Legends */}
      <div className="flex text-[10px] text-gray-500 border-t border-[#2a2525] px-3 py-1.5 gap-4 flex-wrap"
        style={{ background: DARK_BG }}>
        {ohlc && (
          <>
            <span>VOL(5,10)</span>
            <span className="text-gray-300">VOLUME: {formatVolume(ohlc.vol)}</span>
            {ohlc.volMA5 != null && <span style={{ color: "#f59e0b" }}>MA5: {formatVolume(ohlc.volMA5)}</span>}
            {ohlc.volMA10 != null && <span style={{ color: "#a78bfa" }}>MA10: {formatVolume(ohlc.volMA10)}</span>}
            <span className="mx-2 text-gray-700">|</span>
            {lowerInd === "macd" ? (
              <>
                <span>MACD(12,26,9)</span>
                {ohlc.dif != null && <span style={{ color: "#e5e7eb" }}>DIF: {ohlc.dif.toFixed(2)}</span>}
                {ohlc.dea != null && <span style={{ color: "#f59e0b" }}>DEA: {ohlc.dea.toFixed(2)}</span>}
                {ohlc.macdV != null && (
                  <span style={{ color: ohlc.macdV >= 0 ? UP_COLOR : DOWN_COLOR }}>MACD: {ohlc.macdV.toFixed(2)}</span>
                )}
              </>
            ) : (
              <>
                <span>KDJ(9,3,3)</span>
                {ohlc.k != null && <span style={{ color: "#3b82f6" }}>K: {ohlc.k.toFixed(2)}</span>}
                {ohlc.d != null && <span style={{ color: "#f59e0b" }}>D: {ohlc.d.toFixed(2)}</span>}
                {ohlc.j != null && <span style={{ color: "#a78bfa" }}>J: {ohlc.j.toFixed(2)}</span>}
              </>
            )}
          </>
        )}
        <span className="ml-auto text-gray-600">滚轮缩放 · 拖拽平移 · 十字光标</span>
      </div>
    </KlineShell>
  );
}

export default memo(TradingViewKlineChartInner);

// ==================== Chart Data Update ====================

function updateChartData(
  chart: IChartApi,
  candleRef: React.RefObject<ISeriesApi<"Candlestick"> | null>,
  volRef: MutableRefObject<ISeriesApi<"Histogram"> | null>,
  volMA5Ref: MutableRefObject<ISeriesApi<"Line"> | null>,
  volMA10Ref: MutableRefObject<ISeriesApi<"Line"> | null>,
  macdHistRef: MutableRefObject<ISeriesApi<"Histogram"> | null>,
  difRef: MutableRefObject<ISeriesApi<"Line"> | null>,
  deaRef: MutableRefObject<ISeriesApi<"Line"> | null>,
  kdjRefs: MutableRefObject<ISeriesApi<"Line">[]>,
  maRefs: MutableRefObject<ISeriesApi<"Line">[]>,
  bollRefs: MutableRefObject<ISeriesApi<"Line">[]>,
  bars: KLineBar[],
  mainOverlay: "ma" | "boll",
  lowerInd: "macd" | "kdj",
  visibleBars: number,
  setHints: (v: string[]) => void,
) {
  const hints: string[] = [];
  if (bars.length === 0) { setHints(hints); return; }

  // Candles
  const candleData: CandlestickData<Time>[] = bars.map(b => ({
    time: nd(b.date) as Time, open: b.open, high: b.high, low: b.low, close: b.close,
  }));
  candleRef.current?.setData(candleData);

  // Volume
  const volData: HistogramData<Time>[] = bars.map(b => ({
    time: nd(b.date) as Time,
    value: b.volume || 0,
    color: b.close >= b.open ? "rgba(239,68,68,0.6)" : "rgba(34,211,238,0.6)",
  }));
  volRef.current?.setData(volData);

  // Volume MA
  const vma5 = calculateVolumeMA(bars, 5);
  const vma10 = calculateVolumeMA(bars, 10);
  volMA5Ref.current?.setData(vma5.map(v => ({ time: nd(v.time) as Time, value: v.value })));
  volMA10Ref.current?.setData(vma10.map(v => ({ time: nd(v.time) as Time, value: v.value })));

  // MA
  clearOverlaySeries(chart, maRefs, bollRefs);
  if (mainOverlay === "ma") addMASeries(chart, bars, maRefs);
  else addBOLLSeries(chart, bars, bollRefs);

  // Lower
  clearLowerSeries(chart, macdHistRef, difRef, deaRef, kdjRefs);
  if (lowerInd === "macd") addMACDSeries(chart, bars, macdHistRef, difRef, deaRef);
  else addKDJSeries(chart, bars, kdjRefs);

  // Visible range
  const total = bars.length;
  if (total > visibleBars) {
    chart.timeScale().setVisibleLogicalRange({ from: total - visibleBars, to: total - 1 });
  }

  setHints(hints);
}

function addMASeries(chart: IChartApi, bars: KLineBar[], maRefs: MutableRefObject<ISeriesApi<"Line">[]>) {
  const refs: ISeriesApi<"Line">[] = [];
  for (const ma of MA_CONFIG) {
    if (bars.length >= ma.period) {
      const maData = calcMA(bars, ma.period);
      if (maData.length === 0) continue;
      const series = chart.addSeries(LineSeries, {
        color: ma.color, lineWidth: 1, priceLineVisible: false, lastValueVisible: false,
      }, 0);
      series.setData(maData);
      refs.push(series);
    }
  }
  maRefs.current = refs;
}

function addBOLLSeries(chart: IChartApi, bars: KLineBar[], bollRefs: MutableRefObject<ISeriesApi<"Line">[]>) {
  if (bars.length < 20) return;
  const bolls = calculateBollingerBands(bars, 20, 2);
  const upperData: LineData<Time>[] = [];
  const midData: LineData<Time>[] = [];
  const lowerData: LineData<Time>[] = [];
  bolls.forEach((b, i) => {
    const t = nd(bars[i].date) as Time;
    if (b.upper != null) upperData.push({ time: t, value: b.upper });
    if (b.mid != null) midData.push({ time: t, value: b.mid });
    if (b.lower != null) lowerData.push({ time: t, value: b.lower });
  });
  const refs: ISeriesApi<"Line">[] = [];
  const u = chart.addSeries(LineSeries, { color: BOLL_COLORS.upper, lineWidth: 1, lineStyle: LineStyle.Dotted, priceLineVisible: false, lastValueVisible: false }, 0);
  u.setData(upperData); refs.push(u);
  const m = chart.addSeries(LineSeries, { color: BOLL_COLORS.mid, lineWidth: 1, lineStyle: LineStyle.Dashed, priceLineVisible: false, lastValueVisible: false }, 0);
  m.setData(midData); refs.push(m);
  const l = chart.addSeries(LineSeries, { color: BOLL_COLORS.lower, lineWidth: 1, lineStyle: LineStyle.Dotted, priceLineVisible: false, lastValueVisible: false }, 0);
  l.setData(lowerData); refs.push(l);
  bollRefs.current = refs;
}

function addMACDSeries(
  chart: IChartApi, bars: KLineBar[],
  macdHistRef: MutableRefObject<ISeriesApi<"Histogram"> | null>,
  difRef: MutableRefObject<ISeriesApi<"Line"> | null>,
  deaRef: MutableRefObject<ISeriesApi<"Line"> | null>,
) {
  if (bars.length < 26) return;
  const macdArr = calculateMACD(bars);
  const histData: HistogramData<Time>[] = [];
  const difData: LineData<Time>[] = [];
  const deaData: LineData<Time>[] = [];
  macdArr.forEach((m, i) => {
    const t = nd(bars[i].date) as Time;
    if (m.dif != null) difData.push({ time: t, value: m.dif });
    if (m.dea != null) deaData.push({ time: t, value: m.dea });
    if (m.macd != null) histData.push({ time: t, value: m.macd, color: m.macd >= 0 ? "rgba(239,68,68,0.6)" : "rgba(34,211,238,0.6)" });
  });
  macdHistRef.current?.setData(histData);
  difRef.current?.setData(difData);
  deaRef.current?.setData(deaData);
}

function addKDJSeries(chart: IChartApi, bars: KLineBar[], kdjRefs: MutableRefObject<ISeriesApi<"Line">[]>) {
  if (bars.length < 9) return;
  const kdjArr = calculateKDJ(bars);
  const kData: LineData<Time>[] = [];
  const dData: LineData<Time>[] = [];
  const jData: LineData<Time>[] = [];
  kdjArr.forEach((kv, i) => {
    const t = nd(bars[i].date) as Time;
    if (kv.k != null) kData.push({ time: t, value: kv.k });
    if (kv.d != null) dData.push({ time: t, value: kv.d });
    if (kv.j != null) jData.push({ time: t, value: kv.j });
  });
  const ks = chart.addSeries(LineSeries, { color: "#3b82f6", lineWidth: 1, priceScaleId: "lower", lastValueVisible: false, priceLineVisible: false }, 2);
  ks.setData(kData);
  const ds = chart.addSeries(LineSeries, { color: "#f59e0b", lineWidth: 1, priceScaleId: "lower", lastValueVisible: false, priceLineVisible: false }, 2);
  ds.setData(dData);
  const js = chart.addSeries(LineSeries, { color: "#a78bfa", lineWidth: 1, priceScaleId: "lower", lastValueVisible: false, priceLineVisible: false }, 2);
  js.setData(jData);
  kdjRefs.current = [ks, ds, js];
}

function clearOverlaySeries(chart: IChartApi, maRefs: MutableRefObject<ISeriesApi<"Line">[]>, bollRefs: MutableRefObject<ISeriesApi<"Line">[]>) {
  [...(maRefs.current || []), ...(bollRefs.current || [])].forEach(s => {
    try { chart.removeSeries(s); } catch (_) { /* already removed */ }
  });
  maRefs.current = [];
  bollRefs.current = [];
}

function clearLowerSeries(
  chart: IChartApi,
  macdHistRef: MutableRefObject<ISeriesApi<"Histogram"> | null>,
  difRef: MutableRefObject<ISeriesApi<"Line"> | null>,
  deaRef: MutableRefObject<ISeriesApi<"Line"> | null>,
  kdjRefs: MutableRefObject<ISeriesApi<"Line">[]>,
) {
  [macdHistRef.current, difRef.current, deaRef.current, ...(kdjRefs.current || [])].forEach(s => {
    if (s) try { chart.removeSeries(s); } catch (_) { /* already removed */ }
  });
  kdjRefs.current = [];
}

function saveVisibleRange(chart: IChartApi, ref: MutableRefObject<{ from: number; to: number } | null>) {
  const range = chart.timeScale().getVisibleLogicalRange();
  if (range && typeof range.from === "number" && typeof range.to === "number") {
    ref.current = { from: range.from, to: range.to };
  }
}

function restoreVisibleRange(chart: IChartApi, ref: MutableRefObject<{ from: number; to: number } | null>, total: number, visibleBars: number) {
  if (ref.current && ref.current.to > 0 && ref.current.to < total) {
    chart.timeScale().setVisibleLogicalRange(ref.current);
  } else if (total > visibleBars) {
    chart.timeScale().setVisibleLogicalRange({ from: total - visibleBars, to: total - 1 });
  }
}

function calcMA(bars: KLineBar[], period: number): LineData<Time>[] {
  const result: LineData<Time>[] = [];
  for (let i = period - 1; i < bars.length; i++) {
    let sum = 0;
    for (let j = 0; j < period; j++) sum += bars[i - j].close;
    result.push({ time: nd(bars[i].date) as Time, value: +(sum / period).toFixed(2) });
  }
  return result;
}

// ==================== OHLC Bar ====================

function OhlcBar({ data, mainOverlay, lowerInd, bar }: {
  data: ReturnType<typeof TradingViewKlineChartInner> extends React.ComponentType<infer P> ? never : {
    date: string; open: number; high: number; low: number; close: number;
    change: number; changePct: number; vol: number;
    ma5?: number; ma10?: number; ma60?: number; ma120?: number;
    bollU?: number; bollM?: number; bollL?: number;
    dif?: number; dea?: number; macdV?: number; k?: number; d?: number; j?: number;
    volMA5?: number; volMA10?: number;
  } | null;
  mainOverlay: "ma" | "boll";
  lowerInd: "macd" | "kdj";
  bar: KLineBar | null;
}) {
  // Use latest bar if no crosshair
  const latestBar = bar;
  const d = data;
  if (!d && !latestBar) return null;

  const isUp = (d?.change ?? 0) >= 0;
  const c = isUp ? UP_COLOR : DOWN_COLOR;

  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 px-3 py-1.5 text-[11px] border-b border-[#2a2525] overflow-x-auto"
      style={{ background: DARK_BG, minHeight: 28 }}>
      <span className="text-gray-400 font-mono">{d?.date ?? latestBar?.date ?? ""}</span>
      <span className="text-gray-500">开 <span className="text-gray-200 font-mono">{d ? formatPrice(d.open) : (latestBar ? formatPrice(latestBar.open) : "--")}</span></span>
      <span className="text-gray-500">高 <span className="text-gray-200 font-mono">{d ? formatPrice(d.high) : (latestBar ? formatPrice(latestBar.high) : "--")}</span></span>
      <span className="text-gray-500">低 <span className="text-gray-200 font-mono">{d ? formatPrice(d.low) : (latestBar ? formatPrice(latestBar.low) : "--")}</span></span>
      <span className="text-gray-500">收 <span className="text-gray-200 font-mono">{d ? formatPrice(d.close) : (latestBar ? formatPrice(latestBar.close) : "--")}</span></span>
      {d && <span className="font-mono font-semibold" style={{ color: c }}>{d.change >= 0 ? "+" : ""}{d.change.toFixed(2)} ({d.changePct >= 0 ? "+" : ""}{d.changePct.toFixed(2)}%)</span>}
      <span className="text-gray-500">量 <span className="text-gray-300 font-mono">{d ? formatVolume(d.vol) : (latestBar ? formatVolume(latestBar.volume) : "--")}</span></span>

      {mainOverlay === "ma" && (
        <>
          {d?.ma5 != null && <span style={{ color: MA_CONFIG[0].color }}>MA5 {formatPrice(d.ma5)}</span>}
          {d?.ma10 != null && <span style={{ color: MA_CONFIG[1].color }}>MA10 {formatPrice(d.ma10)}</span>}
          {d?.ma60 != null && <span style={{ color: MA_CONFIG[2].color }}>MA60 {formatPrice(d.ma60)}</span>}
          {d?.ma120 != null && <span style={{ color: MA_CONFIG[3].color }}>MA120 {formatPrice(d.ma120)}</span>}
        </>
      )}
      {mainOverlay === "boll" && (
        <>
          {d?.bollU != null && <span style={{ color: BOLL_COLORS.upper }}>BOLL上 {formatPrice(d.bollU)}</span>}
          {d?.bollM != null && <span style={{ color: BOLL_COLORS.mid }}>BOLL中 {formatPrice(d.bollM)}</span>}
          {d?.bollL != null && <span style={{ color: BOLL_COLORS.lower }}>BOLL下 {formatPrice(d.bollL)}</span>}
        </>
      )}
    </div>
  );
}

// ==================== Shell / Toolbar ====================

function KlineShell({
  children, hideFullscreen, onFullscreen,
  period, setPeriod, mainOverlay, setMainOverlay, lowerInd, setLowerInd, yearlyOk,
}: {
  children: React.ReactNode; hideFullscreen?: boolean; onFullscreen?: () => void;
  period: KlinePeriod; setPeriod: (p: KlinePeriod) => void;
  mainOverlay: "ma" | "boll"; setMainOverlay: (v: "ma" | "boll") => void;
  lowerInd: "macd" | "kdj"; setLowerInd: (v: "macd" | "kdj") => void;
  yearlyOk: boolean;
}) {
  const periods = yearlyOk ? [...PERIODS, { key: "yearly" as KlinePeriod, label: "年线", minBars: 2 }] : PERIODS;
  return (
    <div className="rounded-lg border border-gray-300 overflow-hidden shadow-sm">
      {/* Toolbar */}
      <div className="flex items-center gap-1 px-2 py-1 border-b border-gray-200 flex-wrap"
        style={{ background: DARK_BG, borderColor: BORDER_COLOR }}>
        {periods.map(p => (
          <button key={p.key} onClick={() => setPeriod(p.key)}
            className={`px-2.5 py-1 rounded text-xs font-medium transition-all ${
              period === p.key
                ? "bg-red-900/30 text-red-400 border border-red-800/50"
                : "text-gray-500 hover:text-gray-300 hover:bg-gray-800 border border-transparent"
            }`}>
            {p.label}
          </button>
        ))}
        <span className="mx-1 text-gray-700">|</span>
        {(["ma", "boll"] as const).map(k => (
          <button key={k} onClick={() => setMainOverlay(k)}
            className={`px-2.5 py-1 rounded text-xs font-medium transition-all ${
              mainOverlay === k
                ? "bg-purple-900/30 text-purple-400 border border-purple-800/50"
                : "text-gray-500 hover:text-gray-300 hover:bg-gray-800 border border-transparent"
            }`}>
            {k === "ma" ? "MA" : "BOLL"}
          </button>
        ))}
        <span className="mx-1 text-gray-700">|</span>
        {(["macd", "kdj"] as const).map(k => (
          <button key={k} onClick={() => setLowerInd(k)}
            className={`px-2.5 py-1 rounded text-xs font-medium transition-all ${
              lowerInd === k
                ? "bg-purple-900/30 text-purple-400 border border-purple-800/50"
                : "text-gray-500 hover:text-gray-300 hover:bg-gray-800 border border-transparent"
            }`}>
            {k === "macd" ? "MACD" : "KDJ"}
          </button>
        ))}
        {!hideFullscreen && onFullscreen && (
          <button className="ml-auto px-2 py-1 rounded text-xs text-gray-500 hover:text-gray-300 hover:bg-gray-800 border border-transparent"
            title="放大查看" onClick={onFullscreen}>
            ⛶
          </button>
        )}
      </div>

      {children}
    </div>
  );
}
