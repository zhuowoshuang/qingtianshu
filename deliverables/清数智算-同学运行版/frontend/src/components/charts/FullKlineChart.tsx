"use client";

import React, { useMemo, useState, useCallback } from "react";
import type { KLineBar } from "@/lib/technicalIndicators";
import {
  calculateMA,
  calculateBollingerBands,
  calculateMACD,
  calculateKDJ,
  findHighLowPoints,
} from "@/lib/technicalIndicators";

interface Props {
  data: KLineBar[];
  defaultRange?: number;
}

type Overlay = "ma" | "boll";
type SubChart = "macd" | "kdj";

function svgYScale(bars: KLineBar[]) {
  const highs = bars.map((b) => b.high);
  const lows = bars.map((b) => b.low);
  const maxP = Math.max(...highs);
  const minP = Math.min(...lows);
  const range = maxP - minP || 1;
  const pad = range * 0.08;
  const top = maxP + pad;
  const bottom = minP - pad;
  return (v: number) => 30 + ((top - v) / (top - bottom)) * 160;
}

function subYScale(values: (number | null)[], pad = 0.1) {
  const valid = values.filter((v): v is number => v !== null);
  if (valid.length === 0) return () => 30;
  const maxV = Math.max(...valid);
  const minV = Math.min(...valid);
  const range = maxV - minV || 1;
  const p = range * pad;
  const top = maxV + p;
  const bottom = minV - p;
  return (v: number) => 60 - ((v - bottom) / (top - bottom || 1)) * 50;
}

export default function FullKlineChart({ data, defaultRange = 60 }: Props) {
  const [overlay, setOverlay] = useState<Overlay>("ma");
  const [subChart, setSubChart] = useState<SubChart>("macd");
  const [showFull, setShowFull] = useState(false);
  const [zoomOpen, setZoomOpen] = useState(false);

  const visible = useMemo(() => {
    if (showFull || data.length <= defaultRange) return data;
    return data.slice(-defaultRange);
  }, [data, defaultRange, showFull]);

  const maData = useMemo(() => {
    if (overlay !== "ma") return null;
    return { ma5: calculateMA(visible, 5), ma20: calculateMA(visible, 20), ma60: calculateMA(visible, 60) };
  }, [visible, overlay]);

  const bollData = useMemo(() => {
    if (overlay !== "boll") return null;
    return calculateBollingerBands(visible);
  }, [visible, overlay]);

  const macdData = useMemo(() => calculateMACD(visible), [visible]);
  const kdjData = useMemo(() => calculateKDJ(visible), [visible]);
  const hl = useMemo(() => findHighLowPoints(visible), [visible]);
  const yScale = useMemo(() => svgYScale(visible), [visible]);

  const macdSubY = useMemo(() => {
    const vals = macdData.flatMap((m) => [m.dif, m.dea, m.macd]).filter((v): v is number => v !== null);
    if (vals.length === 0) return () => 30;
    const maxV = Math.max(...vals);
    const minV = Math.min(...vals);
    const range = maxV - minV || 1;
    const pad = range * 0.12;
    const top = maxV + pad;
    const bot = minV - pad;
    return (v: number) => 60 - ((v - bot) / (top - bot || 1)) * 50;
  }, [macdData]);

  const kdjSubY = useMemo(() => {
    const vals = kdjData.flatMap((k) => [k.k, k.d, k.j]).filter((v): v is number => v !== null);
    if (vals.length === 0) return () => 30;
    const maxV = Math.max(...vals, 100);
    const minV = Math.min(...vals, 0);
    const range = maxV - minV || 1;
    const pad = range * 0.1;
    const top = maxV + pad;
    const bot = minV - pad;
    return (v: number) => 60 - ((v - bot) / (top - bot || 1)) * 50;
  }, [kdjData]);

  const hasEnoughData = data.length >= 5;

  if (!data || data.length === 0) {
    return <div className="py-8 text-center text-slate-400">暂无 K 线数据</div>;
  }

  const isUnderYear = data.length < 250;

  return (
    <>
      <div className="space-y-3">
        {/* 工具栏 */}
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex gap-1">
            {([["1月", 22], ["3月", 66], ["可用历史", 0]] as const).map(([label, range]) => (
              <button
                key={label}
                onClick={() => setShowFull(range === 0)}
                className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                  (range === 0 && showFull) || (range > 0 && !showFull && visible.length >= range - 5 && visible.length <= range + 10)
                    ? "bg-primary-500 text-white"
                    : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
          <div className="flex gap-1">
            {(["ma", "boll"] as const).map((m) => (
              <button key={m} onClick={() => setOverlay(m)}
                className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${overlay === m ? "bg-emerald-500 text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200"}`}>
                {m === "ma" ? "均线" : "布林轨"}
              </button>
            ))}
          </div>
          <div className="flex gap-1">
            {(["macd", "kdj"] as const).map((s) => (
              <button key={s} onClick={() => setSubChart(s)}
                className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${subChart === s ? "bg-blue-500 text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200"}`}>
                {s.toUpperCase()}
              </button>
            ))}
          </div>
          <button
            onClick={() => setZoomOpen(true)}
            disabled={!hasEnoughData}
            className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${hasEnoughData ? "bg-slate-100 text-slate-600 hover:bg-slate-200" : "bg-slate-50 text-slate-300 cursor-not-allowed"}`}
          >
            放大查看
          </button>
        </div>

        {isUnderYear && (
          <p className="text-xs text-slate-400">当前历史 K 线不足一年（{data.length} 条），已展示可用历史区间。</p>
        )}

        {/* K 线主图 */}
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
          <svg viewBox={`0 0 ${visible.length * 8 + 60} 220`} className="w-full min-w-[600px]" style={{ height: 220 }}>
            {visible.map((bar, i) => {
              const x = 30 + i * 8;
              const isUp = bar.close >= bar.open;
              const color = isUp ? "#ef4444" : "#22c55e";
              const yO = yScale(bar.open); const yC = yScale(bar.close);
              const yH = yScale(bar.high); const yL = yScale(bar.low);
              const bodyTop = Math.min(yO, yC);
              const bodyH = Math.max(1, Math.abs(yC - yO));

              return (
                <g key={i}>
                  <line x1={x + 3} y1={yH} x2={x + 3} y2={yL} stroke={color} strokeWidth={1} />
                  <rect x={x} y={bodyTop} width={6} height={bodyH} fill={color} />
                  {maData?.ma5?.[i] != null && <circle cx={x + 3} cy={yScale(maData.ma5[i]!)} r={1} fill="#3b82f6" />}
                  {maData?.ma20?.[i] != null && <circle cx={x + 3} cy={yScale(maData.ma20[i]!)} r={1} fill="#f59e0b" />}
                  {maData?.ma60?.[i] != null && <circle cx={x + 3} cy={yScale(maData.ma60[i]!)} r={1} fill="#a855f7" />}
                  {bollData?.[i]?.mid != null && (
                    <>
                      <circle cx={x + 3} cy={yScale(bollData[i].mid!)} r={0.8} fill="#6366f1" />
                      <circle cx={x + 3} cy={yScale(bollData[i].upper!)} r={0.6} fill="#94a3b8" />
                      <circle cx={x + 3} cy={yScale(bollData[i].lower!)} r={0.6} fill="#94a3b8" />
                    </>
                  )}
                </g>
              );
            })}
            {hl.highest && (() => {
              const x = 30 + hl.highest.index * 8; const y = yScale(hl.highest.bar.high);
              return <><line x1={x + 3} y1={y - 5} x2={x + 3} y2={y - 12} stroke="#ef4444" strokeWidth={1.5} /><text x={x - 10} y={y - 14} fontSize={8} fill="#ef4444">{hl.highest.bar.high.toFixed(2)}</text></>;
            })()}
            {hl.lowest && (() => {
              const x = 30 + hl.lowest.index * 8; const y = yScale(hl.lowest.bar.low);
              return <><line x1={x + 3} y1={y + 5} x2={x + 3} y2={y + 12} stroke="#22c55e" strokeWidth={1.5} /><text x={x - 10} y={y + 20} fontSize={8} fill="#22c55e">{hl.lowest.bar.low.toFixed(2)}</text></>;
            })()}
          </svg>
        </div>

        {/* 副图 */}
        <div className="rounded-xl border border-slate-200 bg-white p-3">
          <p className="mb-2 text-xs font-medium text-slate-500">{subChart.toUpperCase()}</p>
          {subChart === "macd" ? (
            macdData.some((m) => m.dif != null) ? (
              <svg viewBox={`0 0 ${visible.length * 8 + 60} 60`} className="w-full min-w-[600px]" style={{ height: 60 }}>
                {macdData.map((m, i) => {
                  if (m.dif == null) return null;
                  const x = 30 + i * 8;
                  const color = (m.macd || 0) >= 0 ? "#ef4444" : "#22c55e";
                  const y0 = macdSubY(0);
                  const yM = macdSubY(m.macd || 0);
                  return <rect key={i} x={x} y={Math.min(y0, yM)} width={6} height={Math.abs(yM - y0) || 1} fill={color} />;
                })}
                {macdData.map((m, i) => {
                  if (m.dif == null) return null;
                  const x = 30 + i * 8;
                  return <circle key={`d${i}`} cx={x + 3} cy={macdSubY(m.dif)} r={1} fill="#3b82f6" />;
                })}
                {macdData.map((m, i) => {
                  if (m.dea == null) return null;
                  const x = 30 + i * 8;
                  return <circle key={`e${i}`} cx={x + 3} cy={macdSubY(m.dea)} r={0.8} fill="#f59e0b" />;
                })}
              </svg>
            ) : (
              <p className="py-4 text-center text-xs text-slate-400">MACD 数据不足</p>
            )
          ) : kdjData.some((k) => k.k != null) ? (
            <svg viewBox={`0 0 ${visible.length * 8 + 60} 60`} className="w-full min-w-[600px]" style={{ height: 60 }}>
              {kdjData.map((k, i) => {
                if (k.k == null) return null;
                const x = 30 + i * 8;
                return (
                  <g key={i}>
                    <circle cx={x + 3} cy={kdjSubY(k.k)} r={1} fill="#3b82f6" />
                    {k.d != null && <circle cx={x + 3} cy={kdjSubY(k.d)} r={1} fill="#f59e0b" />}
                    {k.j != null && <circle cx={x + 3} cy={kdjSubY(k.j)} r={0.8} fill="#a855f7" />}
                  </g>
                );
              })}
            </svg>
          ) : (
            <p className="py-4 text-center text-xs text-slate-400">KDJ 数据不足</p>
          )}
          <div className="mt-1 flex gap-3 text-[10px] text-slate-400">
            {subChart === "macd" ? (
              <><span><span className="inline-block h-2 w-2 rounded-full bg-blue-500" /> DIF</span><span><span className="inline-block h-2 w-2 rounded-full bg-yellow-500" /> DEA</span><span><span className="inline-block h-2 w-2 rounded-full bg-red-500" /> MACD柱</span></>
            ) : (
              <><span><span className="inline-block h-2 w-2 rounded-full bg-blue-500" /> K</span><span><span className="inline-block h-2 w-2 rounded-full bg-yellow-500" /> D</span><span><span className="inline-block h-2 w-2 rounded-full bg-purple-500" /> J</span></>
            )}
          </div>
        </div>
      </div>

      {/* 放大查看 Modal */}
      {zoomOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" onClick={() => setZoomOpen(false)}>
          <div className="w-full max-w-5xl max-h-[90vh] overflow-auto rounded-2xl bg-white p-6 shadow-2xl" onClick={(e) => e.stopPropagation()}>
            <div className="mb-4 flex items-center justify-between">
              <h3 className="text-lg font-semibold text-slate-800">K 线放大查看</h3>
              <button onClick={() => setZoomOpen(false)} className="rounded-lg p-2 text-slate-400 hover:bg-slate-100">✕</button>
            </div>
            <div className="mb-3 flex gap-2">
              {(["ma", "boll"] as const).map((m) => (
                <button key={m} onClick={() => setOverlay(m)}
                  className={`rounded-lg px-3 py-1 text-xs font-medium transition ${overlay === m ? "bg-emerald-500 text-white" : "bg-slate-100 text-slate-600"}`}>
                  {m === "ma" ? "均线" : "布林轨"}
                </button>
              ))}
              {(["macd", "kdj"] as const).map((s) => (
                <button key={s} onClick={() => setSubChart(s)}
                  className={`rounded-lg px-3 py-1 text-xs font-medium transition ${subChart === s ? "bg-blue-500 text-white" : "bg-slate-100 text-slate-600"}`}>
                  {s.toUpperCase()}
                </button>
              ))}
              {([["1月", 22], ["3月", 66], ["可用历史", 0]] as const).map(([label, range]) => (
                <button key={label} onClick={() => setShowFull(range === 0)}
                  className={`rounded-lg px-3 py-1 text-xs font-medium transition ${
                    (range === 0 && showFull) || (range > 0 && !showFull && visible.length >= range - 5 && visible.length <= range + 10)
                      ? "bg-primary-500 text-white" : "bg-slate-100 text-slate-600"}`}>
                  {label}
                </button>
              ))}
            </div>
            <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
              <svg viewBox={`0 0 ${visible.length * 10 + 60} 400`} className="w-full min-w-[800px]" style={{ height: 400 }}>
                {visible.map((bar, i) => {
                  const x = 30 + i * 10;
                  const isUp = bar.close >= bar.open;
                  const color = isUp ? "#ef4444" : "#22c55e";
                  const yO = yScale(bar.open); const yC = yScale(bar.close);
                  const yH = yScale(bar.high); const yL = yScale(bar.low);
                  const bodyTop = Math.min(yO, yC);
                  const bodyH = Math.max(1, Math.abs(yC - yO));
                  return (
                    <g key={i}>
                      <line x1={x + 4} y1={yH} x2={x + 4} y2={yL} stroke={color} strokeWidth={1} />
                      <rect x={x} y={bodyTop} width={8} height={bodyH} fill={color} />
                      {maData?.ma5?.[i] != null && <circle cx={x + 4} cy={yScale(maData.ma5[i]!)} r={1.2} fill="#3b82f6" />}
                      {maData?.ma20?.[i] != null && <circle cx={x + 4} cy={yScale(maData.ma20[i]!)} r={1.2} fill="#f59e0b" />}
                      {maData?.ma60?.[i] != null && <circle cx={x + 4} cy={yScale(maData.ma60[i]!)} r={1.2} fill="#a855f7" />}
                    </g>
                  );
                })}
                {hl.highest && (() => {
                  const x = 30 + hl.highest.index * 10; const y = yScale(hl.highest.bar.high);
                  return <><line x1={x + 4} y1={y - 5} x2={x + 4} y2={y - 14} stroke="#ef4444" strokeWidth={2} /><text x={x - 10} y={y - 16} fontSize={10} fill="#ef4444">H {hl.highest.bar.high.toFixed(2)}</text></>;
                })()}
                {hl.lowest && (() => {
                  const x = 30 + hl.lowest.index * 10; const y = yScale(hl.lowest.bar.low);
                  return <><line x1={x + 4} y1={y + 5} x2={x + 4} y2={y + 14} stroke="#22c55e" strokeWidth={2} /><text x={x - 10} y={y + 22} fontSize={10} fill="#22c55e">L {hl.lowest.bar.low.toFixed(2)}</text></>;
                })()}
              </svg>
            </div>
            {isUnderYear && <p className="mt-2 text-xs text-slate-400">当前历史 K 线不足一年（{data.length} 条），已展示可用历史区间。</p>}
          </div>
        </div>
      )}
    </>
  );
}
