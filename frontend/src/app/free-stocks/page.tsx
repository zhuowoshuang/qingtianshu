"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  getWatchlist,
  getWeeklyTopGainers,
  getDataSourceStatus,
} from "@/services/freeStockApi";
import type {
  WatchStockItem,
  WeeklyTopGainerItem,
  DataSourceStatus,
} from "@/types/freeStock";

function ChangeBadge({ value }: { value: number }) {
  const color =
    value > 0 ? "text-red-600 bg-red-50" : value < 0 ? "text-green-600 bg-green-50" : "text-slate-500 bg-slate-50";
  return (
    <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ${color}`}>
      {value > 0 ? "+" : ""}{value.toFixed(2)}%
    </span>
  );
}

function SourceBadge({ status }: { status: string }) {
  const map: Record<string, { label: string; color: string }> = {
    tushare_live: { label: "Tushare", color: "bg-emerald-50 text-emerald-700" },
    public_live: { label: "BaoStock", color: "bg-blue-50 text-blue-700" },
    cache: { label: "缓存", color: "bg-slate-100 text-slate-600" },
    stale_cache: { label: "历史缓存", color: "bg-amber-50 text-amber-700" },
    unavailable: { label: "不可用", color: "bg-red-50 text-red-600" },
  };
  const m = map[status] || { label: status || "未知", color: "bg-slate-100 text-slate-600" };
  return <span className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${m.color}`}>{m.label}</span>;
}

function DataSourceBadge() {
  const [status, setStatus] = useState<DataSourceStatus | null>(null);
  useEffect(() => {
    getDataSourceStatus().then(setStatus).catch(() => {});
  }, []);

  if (!status) return null;

  return (
    <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
      <span className="rounded-full bg-blue-50 px-2 py-0.5 text-blue-700">
        模式：{status.mode}
      </span>
      <span className={`rounded-full px-2 py-0.5 ${status.tushare_available ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-500"}`}>
        Tushare：{status.tushare_available ? "已连接" : status.tushare_configured ? "连接失败" : "未配置"}
      </span>
      <span className={`rounded-full px-2 py-0.5 ${status.ifind_tools_call_available ? "bg-purple-50 text-purple-700" : status.ifind_tools_list_available ? "bg-amber-50 text-amber-700" : "bg-slate-100 text-slate-500"}`}>
        iFinD：{status.ifind_tools_call_available ? "可用" : status.ifind_tools_list_available ? "仅查询" : status.ifind_configured ? "连接受限" : "未配置"}
      </span>
      <span className={`rounded-full px-2 py-0.5 ${status.baostock_available ? "bg-blue-50 text-blue-700" : "bg-slate-100 text-slate-500"}`}>
        BaoStock：{status.baostock_available ? "可用" : "不可用"}
      </span>
      <span className="rounded-full bg-amber-50 px-2 py-0.5 text-amber-700">
        缓存：{status.cache_item_count} 条
      </span>
    </div>
  );
}

export default function FreeStocksPage() {
  const [watchlist, setWatchlist] = useState<WatchStockItem[]>([]);
  const [topGainers, setTopGainers] = useState<WeeklyTopGainerItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      getWatchlist().then((r) => setWatchlist(r.items)).catch(() => {}),
      getWeeklyTopGainers("5d", 3).then((r) => setTopGainers(r.items)).catch(() => {}),
    ])
      .catch((e) => setError(e instanceof Error ? e.message : "数据加载失败"))
      .finally(() => setLoading(false));
  }, []);

  return (
    <div className="mx-auto max-w-6xl space-y-6 p-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">数据接入实验台</h1>
          <p className="mt-1 text-sm text-slate-500">
            Tushare 结构化主源 · BaoStock 兜底 · 本地缓存 · 非实时 · 仅供研究调试
          </p>
        </div>
        <DataSourceBadge />
      </div>

      {loading && (
        <div className="py-20 text-center text-slate-400">正在加载数据...</div>
      )}

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">{error}</div>
      )}

      {/* 我的关注 */}
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <h2 className="mb-4 text-lg font-semibold text-slate-800">我的关注</h2>
        {watchlist.length === 0 ? (
          <p className="text-sm text-slate-400">暂无关注数据</p>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {watchlist.map((item) => (
              <Link
                key={item.code}
                href={`/free-stocks/${item.code}`}
                className="flex items-start justify-between rounded-lg border border-slate-100 p-3 transition hover:border-blue-200 hover:bg-blue-50/30"
              >
                <div>
                  <p className="font-medium text-slate-800">{item.name || item.code}</p>
                  <p className="font-mono text-xs text-slate-500">{item.code}</p>
                  {item.sector && <p className="mt-1 text-xs text-slate-400">{item.sector}</p>}
                  {item.concepts.length > 0 && (
                    <div className="mt-1 flex flex-wrap gap-1">
                      {item.concepts.slice(0, 2).map((c) => (
                        <span key={c} className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-500">{c}</span>
                      ))}
                    </div>
                  )}
                </div>
                <div className="text-right">
                  <p className="font-mono text-sm font-medium text-slate-800">
                    {item.latestPrice > 0 ? item.latestPrice.toFixed(2) : "-"}
                  </p>
                  <ChangeBadge value={item.changePct} />
                  <div className="mt-1"><SourceBadge status={item.sourceStatus} /></div>
                </div>
              </Link>
            ))}
          </div>
        )}
      </section>

      {/* 观察池近一周涨幅 TOP3 */}
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <h2 className="mb-1 text-lg font-semibold text-slate-800">观察池近一周涨幅 TOP3</h2>
        <p className="mb-3 text-xs text-slate-400">从观察池 {15} 只候选股票中计算，非全市场排名</p>
        {topGainers.length === 0 ? (
          <p className="text-sm text-slate-400">暂无涨幅数据</p>
        ) : (
          <div className="space-y-3">
            {topGainers.map((item) => (
              <div
                key={item.code}
                className="flex items-center justify-between rounded-lg border border-slate-100 p-3"
              >
                <div className="flex items-center gap-3">
                  <span className="flex h-7 w-7 items-center justify-center rounded-full bg-blue-50 text-sm font-bold text-blue-600">
                    {item.rank}
                  </span>
                  <div>
                    <p className="font-medium text-slate-800">{item.name || item.code}</p>
                    <p className="font-mono text-xs text-slate-500">{item.code}</p>
                    {item.sector && <p className="text-xs text-slate-400">{item.sector}</p>}
                  </div>
                </div>
                <div className="text-right">
                  <ChangeBadge value={item.changePct} />
                  {item.concepts.length > 0 && (
                    <div className="mt-1 flex flex-wrap justify-end gap-1">
                      {item.concepts.slice(0, 2).map((c) => (
                        <span key={c} className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-500">{c}</span>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      <div className="text-center text-xs text-slate-400">
        用于验证 Tushare 数据源、缓存、观察池 TOP3 与详情字段，不作为正式投研页面。
      </div>
    </div>
  );
}
