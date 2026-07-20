"use client";

import React, { useEffect, useRef, useState, useMemo, memo } from "react";
import {
  createChart, IChartApi, ISeriesApi,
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

// ==================== Theme (通达信风格, 逐项对齐) ====================
const DARK_BG       = "#000000";
const GRID_COLOR    = "#0a0a0a";
const TEXT_MUTED    = "#808080";
const TEXT_PRIMARY  = "#c0c0c0";
const BORDER_COLOR  = "#151515";
const UP_COLOR      = "#e83949";
const DOWN_COLOR    = "#1ebeb4";
const MA_COLORS = { ma5:"#fafafa", ma10:"#ffaa00", ma60:"#32cd32", ma120:"#4488ff" };
const BOLL_UP   = "#bb88dd";
const BOLL_MID  = "#888888";
const BOLL_LOW  = "#bb88dd";
const MACD_DIF  = "#fafafa";
const MACD_DEA  = "#ffaa00";
const KDJ_K     = "#fafafa";
const KDJ_D     = "#ffaa00";
const KDJ_J     = "#cc66ff";
const VOL_MA5   = "#fafafa";
const VOL_MA10  = "#ffaa00";

// ==================== Types ====================

interface Props {
  data: KLineBar[];
  height?: number;
  hideFullscreenButton?: boolean;
  onFullscreen?: () => void;
}

interface MAConfigItem { period: number; color: string; label: string; }
const MA_CONFIG: MAConfigItem[] = [
  { period: 5, color: MA_COLORS.ma5, label: "MA5" },
  { period: 10, color: MA_COLORS.ma10, label: "MA10" },
  { period: 60, color: MA_COLORS.ma60, label: "MA60" },
  { period: 120, color: MA_COLORS.ma120, label: "MA120" },
];

// ==================== Helpers ====================

function nd(d: string): string {
  if (/^\d{8}$/.test(d)) return `${d.slice(0, 4)}-${d.slice(4, 6)}-${d.slice(6, 8)}`;
  return d;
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

const PERIODS: { key: KlinePeriod; label: string }[] = [
  { key: "daily", label: "日线" },
  { key: "weekly", label: "周线" },
  { key: "monthly", label: "月线" },
];

// ==================== Main Component ====================

function TradingViewKlineChartInner({ data, height = 580, hideFullscreenButton = false, onFullscreen }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);

  // Track which series we've created so we can update vs recreate
  const candleSeriesRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const volSeriesRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const macdHistRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const overlayLineRefs = useRef<ISeriesApi<"Line">[]>([]);
  const lowerLineRefs = useRef<ISeriesApi<"Line" | "Histogram">[]>([]);
  const markersRef = useRef<{ setMarkers(m: SeriesMarker<Time>[]): void } | null>(null);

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

  // yearly check
  const yearlyOk = useMemo(() => {
    const years = new Set(cleanData.map(b => b.date.slice(0, 4)));
    return years.size >= 2;
  }, [cleanData]);

  // ── Initialize chart ONCE ──
  useEffect(() => {
    if (!containerRef.current || periodData.length === 0) return;
    const container = containerRef.current;
    const totalH = height;

    // Clean previous
    if (chartRef.current) {
      chartRef.current.remove();
      chartRef.current = null;
    }

    const chart = createChart(container, {
      width: container.clientWidth || 800,
      height: totalH,
      layout: {
        background: { type: ColorType.Solid, color: DARK_BG },
        textColor: TEXT_MUTED,
        fontSize: 10,
        fontFamily: "Arial,'PingFang SC','Microsoft YaHei',sans-serif",
      },
      grid: {
        vertLines: { visible: false },
        horzLines: { color: "rgba(255,255,255,0.04)", style: 1 },
      },
      crosshair: {
        mode: 1,
        vertLine: { width: 1, color: "rgba(255,255,255,0.18)", style: 2, labelBackgroundColor: "#181818" },
        horzLine: { width: 1, color: "rgba(255,255,255,0.18)", style: 2, labelBackgroundColor: "#181818" },
      },
      rightPriceScale: {
        borderColor: "#181818",
        borderVisible: true,
        scaleMargins: { top: 0.08, bottom: 0.08 },
        autoScale: true,
        entireTextOnly: true,
      },
      timeScale: {
        borderColor: "#181818",
        timeVisible: true,
        secondsVisible: false,
        barSpacing: 6,
        minBarSpacing: 2,
        rightOffset: 2,
        fixLeftEdge: true,
        fixRightEdge: true,
      },
      handleScroll: { vertTouchDrag: false },
    });

    chartRef.current = chart;

    // --- Pane 0: Main Price (空心阳线=透明底+红框, 实心阴线=青底) ---
    const candleSeries = chart.addSeries(CandlestickSeries, {
      upColor: "rgba(0,0,0,0)",      // 真正空心: 全透明
      downColor: DOWN_COLOR,          // 实心青色
      borderUpColor: UP_COLOR,        // 红色边框
      borderDownColor: DOWN_COLOR,    // 青色边框
      wickUpColor: UP_COLOR,          // 红色影线
      wickDownColor: DOWN_COLOR,      // 青色影线
      borderVisible: true,
    }, 0);
    candleSeriesRef.current = candleSeries;
    markersRef.current = createSeriesMarkers(candleSeries, []) as unknown as typeof markersRef.current;

    // --- Pane 1: Volume (占 18%) ---
    const volPane = chart.addPane();
    volPane.setHeight(Math.round(totalH * 0.18));

    const volSeries = chart.addSeries(HistogramSeries, {
      priceFormat: { type: "volume" },
    }, 1);
    volSeriesRef.current = volSeries;

    // Volume MA lines
    const volMA5 = chart.addSeries(LineSeries, {
      color: VOL_MA5, lineWidth: 1,
      lastValueVisible: false, priceLineVisible: false,
    }, 1);
    const volMA10 = chart.addSeries(LineSeries, {
      color: VOL_MA10, lineWidth: 1,
      lastValueVisible: false, priceLineVisible: false,
    }, 1);
    const volMARefs = { ma5: volMA5, ma10: volMA10 };

    // --- Pane 2: MACD/KDJ ---
    const lowerPane = chart.addPane();
    lowerPane.setHeight(Math.round(totalH * 0.18));

    const macdHist = chart.addSeries(HistogramSeries, { priceScaleId: "lower" }, 2);
    macdHistRef.current = macdHist;
    const difS = chart.addSeries(LineSeries, {
      color: MACD_DIF, lineWidth: 1, priceScaleId: "lower",
      lastValueVisible: false, priceLineVisible: false,
    }, 2);
    const deaS = chart.addSeries(LineSeries, {
      color: MACD_DEA, lineWidth: 1, priceScaleId: "lower",
      lastValueVisible: false, priceLineVisible: false,
    }, 2);
    chart.priceScale("lower", 2).applyOptions({ borderColor: "#222222" });
    lowerLineRefs.current = [macdHist, difS, deaS];

    // ---- Set Initial Data ----
    renderAllData(chart, candleSeries, volSeries, volMARefs,
      macdHistRef, overlayLineRefs, lowerLineRefs, markersRef,
      periodData, mainOverlay, lowerInd, setHints);

    // ---- Crosshair ----
    chart.subscribeCrosshairMove((param) => {
      if (!param.time || !param.point) { setOhlc(null); return; }
      const cd = param.seriesData.get(candleSeries) as CandlestickData | undefined;
      if (!cd) { setOhlc(null); return; }
      const idx = periodData.findIndex(b => nd(b.date) === param.time);
      const bar = idx >= 0 ? periodData[idx] : null;
      const prevBar = idx > 0 ? periodData[idx - 1] : null;
      const chgPct = prevBar && prevBar.close > 0 ? +(((cd.close - prevBar.close) / prevBar.close) * 100).toFixed(2) : 0;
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
      // Lower indicator
      let subVals: Record<string, number> = {};
      if (lowerInd === "macd" && idx >= 25) {
        const m = calculateMACD(periodData)[idx];
        if (m) { if (m.dif != null) subVals.dif = m.dif; if (m.dea != null) subVals.dea = m.dea; if (m.macd != null) subVals.macdV = m.macd; }
      } else if (lowerInd === "kdj" && idx >= 8) {
        const k = calculateKDJ(periodData)[idx];
        if (k) { if (k.k != null) subVals.k = k.k; if (k.d != null) subVals.d = k.d; if (k.j != null) subVals.j = k.j; }
      }
      // Volume MA
      let vma5: number | undefined, vma10: number | undefined;
      if (idx >= 4) {
        let s5 = 0;
        for (let j = idx - 4; j <= idx; j++) s5 += periodData[j].volume || 0;
        vma5 = Math.round(s5 / 5);
        if (idx >= 9) {
          let s10 = 0;
          for (let j = idx - 9; j <= idx; j++) s10 += periodData[j].volume || 0;
          vma10 = Math.round(s10 / 10);
        }
      }

      setOhlc({
        date: String(param.time), open: cd.open, high: cd.high, low: cd.low, close: cd.close,
        change: chg, changePct: chgPct, vol: bar?.volume || 0,
        ma5: maVals["MA5"], ma10: maVals["MA10"], ma60: maVals["MA60"], ma120: maVals["MA120"],
        bollU: bollVals.u, bollM: bollVals.m, bollL: bollVals.l,
        ...subVals, volMA5: vma5, volMA10: vma10,
      });
    });

    // ---- Resize ----
    const onResize = () => {
      if (chartRef.current && container) {
        chartRef.current.applyOptions({ width: container.clientWidth, height: totalH });
      }
    };
    window.addEventListener("resize", onResize);

    return () => {
      window.removeEventListener("resize", onResize);
      chart.remove();
      chartRef.current = null;
      candleSeriesRef.current = null;
      volSeriesRef.current = null;
      macdHistRef.current = null;
      lowerLineRefs.current = [];
      markersRef.current = null;
    };
    // Re-create only when stock symbol changes (tracked by data reference)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data]);

  // ── Update data when period/overlay/lowerInd changes ──
  useEffect(() => {
    if (!chartRef.current || !candleSeriesRef.current || periodData.length === 0) return;
    const chart = chartRef.current;

    renderAllData(chart, candleSeriesRef.current, volSeriesRef.current,
      null, macdHistRef, overlayLineRefs, lowerLineRefs, markersRef,
      periodData, mainOverlay, lowerInd, setHints);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [periodData, mainOverlay, lowerInd]);

  // ==================== Empty State ====================
  if (!cleanData || cleanData.length === 0) {
    return (
      <KlineShell hideFullscreen={hideFullscreenButton} onFullscreen={onFullscreen}
        period={period} setPeriod={setPeriod}
        mainOverlay={mainOverlay} setMainOverlay={setMainOverlay}
        lowerInd={lowerInd} setLowerInd={setLowerInd} yearlyOk={yearlyOk}>
        <div className="flex items-center justify-center h-48 text-gray-400 text-sm" style={{ background: DARK_BG }}>
          <div className="text-center">
            <p className="text-base font-medium text-gray-500 mb-1">暂无 K 线数据</p>
            <p className="text-xs text-gray-600">当前股票缺少可用 OHLCV 历史行情，待数据补齐后展示。</p>
          </div>
        </div>
      </KlineShell>
    );
  }

  return (
    <KlineShell hideFullscreen={hideFullscreenButton} onFullscreen={onFullscreen}
      period={period} setPeriod={setPeriod}
      mainOverlay={mainOverlay} setMainOverlay={setMainOverlay}
      lowerInd={lowerInd} setLowerInd={setLowerInd} yearlyOk={yearlyOk}>
      {/* OHLC Info Bar */}
      <OhlcBar ohlc={ohlc} mainOverlay={mainOverlay} lowerInd={lowerInd} latestBar={periodData[periodData.length - 1] ?? null} />

      {/* Hints */}
      {hints.length > 0 && (
        <div className="px-3 py-1 text-xs" style={{ background: "#1a1400", color: "#d97706", borderBottom: "1px solid #2a2000" }}>
          {hints.join(" · ")}
        </div>
      )}

      {/* Chart Container */}
      <div ref={containerRef} style={{ width: "100%", background: DARK_BG }} />

      {/* Bottom Legend */}
      <div className="flex text-[10px] gap-3 px-3 py-1.5 flex-wrap items-center"
        style={{ background: DARK_BG, color: TEXT_MUTED, borderTop: `1px solid ${BORDER_COLOR}` }}>
        {ohlc && (
          <>
            <span>VOL(5,10)</span>
            <span style={{ color: TEXT_PRIMARY }}>VOLUME: {formatVolume(ohlc.vol)}</span>
            {ohlc.volMA5 != null && <span style={{ color: VOL_MA5 }}>MA5: {formatVolume(ohlc.volMA5)}</span>}
            {ohlc.volMA10 != null && <span style={{ color: VOL_MA10 }}>MA10: {formatVolume(ohlc.volMA10)}</span>}
            <span style={{ color: "#444444" }}>|</span>
            {lowerInd === "macd" ? (
              <>
                <span>MACD(12,26,9)</span>
                {ohlc.dif != null && <span style={{ color: MACD_DIF }}>DIF: {ohlc.dif.toFixed(2)}</span>}
                {ohlc.dea != null && <span style={{ color: MACD_DEA }}>DEA: {ohlc.dea.toFixed(2)}</span>}
                {ohlc.macdV != null && (
                  <span style={{ color: ohlc.macdV >= 0 ? UP_COLOR : DOWN_COLOR }}>MACD: {ohlc.macdV.toFixed(2)}</span>
                )}
              </>
            ) : (
              <>
                <span>KDJ(9,3,3)</span>
                {ohlc.k != null && <span style={{ color: KDJ_K }}>K: {ohlc.k.toFixed(2)}</span>}
                {ohlc.d != null && <span style={{ color: KDJ_D }}>D: {ohlc.d.toFixed(2)}</span>}
                {ohlc.j != null && <span style={{ color: KDJ_J }}>J: {ohlc.j.toFixed(2)}</span>}
              </>
            )}
          </>
        )}
        <span className="ml-auto" style={{ color: "#4b5563" }}>滚轮缩放 · 拖拽平移 · 十字光标</span>
      </div>
    </KlineShell>
  );
}

export default memo(TradingViewKlineChartInner);

// ==================== renderAllData ====================

function renderAllData(
  chart: IChartApi,
  candleSeries: ISeriesApi<"Candlestick">,
  volSeries: ISeriesApi<"Histogram"> | null,
  volMARefs: { ma5: ISeriesApi<"Line">; ma10: ISeriesApi<"Line"> } | null,
  macdHistRef: React.MutableRefObject<ISeriesApi<"Histogram"> | null>,
  overlayLineRefs: React.MutableRefObject<ISeriesApi<"Line">[]>,
  lowerLineRefs: React.MutableRefObject<ISeriesApi<"Line" | "Histogram">[]>,
  markersRef: React.MutableRefObject<{ setMarkers(m: SeriesMarker<Time>[]): void } | null>,
  bars: KLineBar[],
  mainOverlay: "ma" | "boll",
  lowerInd: "macd" | "kdj",
  setHints: (v: string[]) => void,
) {
  const hints: string[] = [];
  if (bars.length === 0) { setHints(hints); return; }

  // ── Candles ──
  const candleData: CandlestickData<Time>[] = [];
  for (const b of bars) {
    candleData.push({ time: nd(b.date) as Time, open: b.open, high: b.high, low: b.low, close: b.close });
  }
  candleSeries.setData(candleData);

  // ── High/Low Markers ──
  if (markersRef.current && bars.length >= 2) {
    const { highest, lowest } = findHighLowPoints(bars);
    const markers: SeriesMarker<Time>[] = [];
    if (highest) {
      markers.push({ time: nd(highest.bar.date) as Time, position: "aboveBar", shape: "arrowDown" as SeriesMarkerShape, color: UP_COLOR, text: `最高 ${highest.bar.high.toFixed(2)}` });
    }
    if (lowest) {
      markers.push({ time: nd(lowest.bar.date) as Time, position: "belowBar", shape: "arrowUp" as SeriesMarkerShape, color: DOWN_COLOR, text: `最低 ${lowest.bar.low.toFixed(2)}` });
    }
    markersRef.current.setMarkers(markers);
  }

  // ── Volume ──
  if (volSeries) {
    const volData: HistogramData<Time>[] = bars.map(b => ({
      time: nd(b.date) as Time,
      value: b.volume || 0,
      color: b.close >= b.open ? "rgba(232,57,73,0.65)" : "rgba(30,190,180,0.65)",
    }));
    volSeries.setData(volData);

    // Volume MA
    if (volMARefs) {
      const vma5 = calculateVolumeMA(bars, 5);
      const vma10 = calculateVolumeMA(bars, 10);
      volMARefs.ma5.setData(vma5.map(v => ({ time: nd(v.time) as Time, value: v.value })));
      volMARefs.ma10.setData(vma10.map(v => ({ time: nd(v.time) as Time, value: v.value })));
    }
  }

  // ── Remove existing overlay lines (MA/BOLL) from pane 0 via ref tracking ──
  for (const s of overlayLineRefs.current) {
    try { chart.removeSeries(s); } catch (_) { /* ignore */ }
  }
  overlayLineRefs.current = [];

  // ── Add MA or BOLL ──
  if (mainOverlay === "ma") {
    for (const ma of MA_CONFIG) {
      if (bars.length >= ma.period) {
        const maData = calcMA(bars, ma.period);
        if (maData.length > 0) {
          const series = chart.addSeries(LineSeries, {
            color: ma.color, lineWidth: 1, priceLineVisible: false, lastValueVisible: false,
          }, 0);
          series.setData(maData);
          overlayLineRefs.current.push(series);
        }
      }
    }
  } else {
    if (bars.length >= 20) {
      const bolls = calculateBollingerBands(bars, 20, 2);
      const upper: LineData<Time>[] = [], mid: LineData<Time>[] = [], lower: LineData<Time>[] = [];
      bolls.forEach((b, i) => {
        const t = nd(bars[i].date) as Time;
        if (b.upper != null) upper.push({ time: t, value: b.upper });
        if (b.mid != null) mid.push({ time: t, value: b.mid });
        if (b.lower != null) lower.push({ time: t, value: b.lower });
      });
      if (upper.length > 0) {
        const u = chart.addSeries(LineSeries, { color: BOLL_UP, lineWidth: 1, lineStyle: LineStyle.Dotted, priceLineVisible: false, lastValueVisible: false }, 0); u.setData(upper); overlayLineRefs.current.push(u);
        const m = chart.addSeries(LineSeries, { color: BOLL_MID, lineWidth: 1, lineStyle: LineStyle.Dashed, priceLineVisible: false, lastValueVisible: false }, 0); m.setData(mid); overlayLineRefs.current.push(m);
        const l = chart.addSeries(LineSeries, { color: BOLL_LOW, lineWidth: 1, lineStyle: LineStyle.Dotted, priceLineVisible: false, lastValueVisible: false }, 0); l.setData(lower); overlayLineRefs.current.push(l);
      } else {
        hints.push("BOLL 当前周期样本不足 20 根");
      }
    } else {
      hints.push("BOLL 当前周期样本不足 20 根");
    }
  }

  // ── Remove existing lower indicator lines from pane 2 via ref tracking ──
  for (const s of lowerLineRefs.current) {
    try { chart.removeSeries(s); } catch (_) { /* ignore */ }
  }
  lowerLineRefs.current = [];

  // ── Add MACD or KDJ ──
  if (lowerInd === "macd") {
    if (bars.length >= 26) {
      const macdArr = calculateMACD(bars);
      const histData: HistogramData<Time>[] = [];
      const difData: LineData<Time>[] = [];
      const deaData: LineData<Time>[] = [];
      macdArr.forEach((m, i) => {
        const t = nd(bars[i].date) as Time;
        if (m.dif != null) difData.push({ time: t, value: m.dif });
        if (m.dea != null) deaData.push({ time: t, value: m.dea });
        if (m.macd != null) histData.push({ time: t, value: m.macd, color: m.macd >= 0 ? "rgba(232,57,73,0.6)" : "rgba(30,190,180,0.6)" });
      });
      const h = chart.addSeries(HistogramSeries, { priceScaleId: "lower" }, 2);
      h.setData(histData);
      const d1 = chart.addSeries(LineSeries, { color: MACD_DIF, lineWidth: 1, priceScaleId: "lower", lastValueVisible: false, priceLineVisible: false }, 2);
      d1.setData(difData);
      const d2 = chart.addSeries(LineSeries, { color: MACD_DEA, lineWidth: 1, priceScaleId: "lower", lastValueVisible: false, priceLineVisible: false }, 2);
      d2.setData(deaData);
      lowerLineRefs.current = [h, d1, d2];
      macdHistRef.current = h;
    } else {
      hints.push("MACD 指标样本不足（需 ≥ 26 根）");
    }
  } else {
    if (bars.length >= 9) {
      const kdjArr = calculateKDJ(bars);
      const kData: LineData<Time>[] = [], dData: LineData<Time>[] = [], jData: LineData<Time>[] = [];
      kdjArr.forEach((kv, i) => {
        const t = nd(bars[i].date) as Time;
        if (kv.k != null) kData.push({ time: t, value: kv.k });
        if (kv.d != null) dData.push({ time: t, value: kv.d });
        if (kv.j != null) jData.push({ time: t, value: kv.j });
      });
      const ks = chart.addSeries(LineSeries, { color: KDJ_K, lineWidth: 1, priceScaleId: "lower", lastValueVisible: false, priceLineVisible: false }, 2);
      ks.setData(kData);
      const ds = chart.addSeries(LineSeries, { color: KDJ_D, lineWidth: 1, priceScaleId: "lower", lastValueVisible: false, priceLineVisible: false }, 2);
      ds.setData(dData);
      const js = chart.addSeries(LineSeries, { color: KDJ_J, lineWidth: 1, priceScaleId: "lower", lastValueVisible: false, priceLineVisible: false }, 2);
      js.setData(jData);
      lowerLineRefs.current = [ks, ds, js];
    } else {
      hints.push("KDJ 指标样本不足（需 ≥ 9 根）");
    }
  }

  // ── Fit content: show all available data, user can zoom freely ──
  chart.timeScale().fitContent();

  setHints(hints);
}

// ==================== OHLC Bar ====================

interface OhlcData {
  date: string; open: number; high: number; low: number; close: number;
  change: number; changePct: number; vol: number;
  ma5?: number; ma10?: number; ma60?: number; ma120?: number;
  bollU?: number; bollM?: number; bollL?: number;
  dif?: number; dea?: number; macdV?: number; k?: number; d?: number; j?: number;
  volMA5?: number; volMA10?: number;
}

function OhlcBar({ ohlc, mainOverlay, lowerInd, latestBar }: {
  ohlc: OhlcData | null;
  mainOverlay: "ma" | "boll";
  lowerInd: "macd" | "kdj";
  latestBar: KLineBar | null;
}) {
  const d = ohlc;
  if (!d && !latestBar) return null;

  const isUp = (d?.change ?? 0) >= 0;
  const c = isUp ? UP_COLOR : DOWN_COLOR;

  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 px-3 py-1.5 text-[11px] overflow-x-auto"
      style={{ background: DARK_BG, minHeight: 28, borderBottom: `1px solid ${BORDER_COLOR}` }}>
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
          {d?.bollU != null && <span style={{ color: "#c4b5fd" }}>BOLL上 {formatPrice(d.bollU)}</span>}
          {d?.bollM != null && <span style={{ color: "#94a3b8" }}>BOLL中 {formatPrice(d.bollM)}</span>}
          {d?.bollL != null && <span style={{ color: "#c4b5fd" }}>BOLL下 {formatPrice(d.bollL)}</span>}
        </>
      )}
    </div>
  );
}

// ==================== Shell / Toolbar ====================

function KlineShell({ children, hideFullscreen, onFullscreen, period, setPeriod, mainOverlay, setMainOverlay, lowerInd, setLowerInd, yearlyOk }: {
  children: React.ReactNode; hideFullscreen?: boolean; onFullscreen?: () => void;
  period: KlinePeriod; setPeriod: (p: KlinePeriod) => void;
  mainOverlay: "ma" | "boll"; setMainOverlay: (v: "ma" | "boll") => void;
  lowerInd: "macd" | "kdj"; setLowerInd: (v: "macd" | "kdj") => void;
  yearlyOk: boolean;
}) {
  const periods = yearlyOk ? [...PERIODS, { key: "yearly" as KlinePeriod, label: "年线" }] : PERIODS;
  return (
    <div className="rounded-lg overflow-hidden shadow-xl border" style={{ borderColor: BORDER_COLOR }}>
      {/* Toolbar */}
      <div className="flex items-center gap-1 px-2 py-1.5 flex-wrap"
        style={{ background: "#141414", borderBottom: `1px solid ${BORDER_COLOR}` }}>
        {periods.map(p => (
          <button key={p.key} onClick={() => setPeriod(p.key)}
            className={`px-2.5 py-1 rounded text-xs font-medium transition-all ${
              period === p.key
                ? "bg-red-900/30 text-red-400 border border-red-800/50"
                : "text-gray-500 hover:text-gray-300 hover:bg-gray-800/50 border border-transparent"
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
                : "text-gray-500 hover:text-gray-300 hover:bg-gray-800/50 border border-transparent"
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
                : "text-gray-500 hover:text-gray-300 hover:bg-gray-800/50 border border-transparent"
            }`}>
            {k === "macd" ? "MACD" : "KDJ"}
          </button>
        ))}
        {!hideFullscreen && onFullscreen && (
          <button className="ml-auto px-2 py-1 rounded text-xs text-gray-500 hover:text-gray-300 hover:bg-gray-800/50 border border-transparent"
            title="放大查看" onClick={onFullscreen}>
            ⛶ 放大
          </button>
        )}
      </div>
      {children}
    </div>
  );
}
