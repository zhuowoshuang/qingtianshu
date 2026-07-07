"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { Check, ChevronDown, ChevronUp, Search, Star, X } from "lucide-react";

import PageShell from "@/components/layout/PageShell";
import EmptyState from "@/components/ui/EmptyState";
import { SkeletonTable } from "@/components/ui/Skeleton";
import { showToast } from "@/components/ui/Toast";
import { mapDataStatus, mapSignalLabel, mapSourceLabel } from "@/lib/displayMappers";
import {
  getLocalWatchlist,
  isWatched,
  subscribeWatchlist,
  toggleLocalWatch,
  type LocalWatchItem,
} from "@/lib/watchlist";
import { getDataSourceStatus, getFreeStockLibrary, getWeeklyTopGainers } from "@/services/freeStockApi";
import type { DataSourceStatus as FreeDataSourceStatus, LibraryItem, WeeklyTopGainerItem } from "@/types/freeStock";

function sourceBadge(status: string): { text: string; cls: string } {
  const text = mapDataStatus(status);
  if (status === "stale_cache") return { text, cls: "bg-amber-50 text-amber-600" };
  if (status === "public_live") return { text, cls: "bg-emerald-50 text-emerald-700" };
  if (status === "unavailable") return { text, cls: "bg-slate-100 text-slate-500" };
  return { text, cls: "bg-slate-100 text-slate-600" };
}

function SourceBadge({ status }: { status: string }) {
  const badge = sourceBadge(status);
  return <span className={`inline-block rounded px-1.5 py-0.5 text-[10px] ${badge.cls}`}>{badge.text}</span>;
}

function ratingTone(rating: string): string {
  if (rating === "BUY" || rating === "ADD") return "bg-rose-50 text-rose-700";
  if (rating === "REDUCE" || rating === "SELL") return "bg-amber-50 text-amber-700";
  return "bg-slate-100 text-slate-600";
}

export default function StocksPage() {
  const [items, setItems] = useState<LibraryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [topGainers, setTopGainers] = useState<WeeklyTopGainerItem[]>([]);
  const [dsStatus, setDsStatus] = useState<FreeDataSourceStatus | null>(null);
  const [keywordInput, setKeywordInput] = useState("");
  const [keyword, setKeyword] = useState("");
  const [expandedSymbol, setExpandedSymbol] = useState<string | null>(null);
  const [watchlist, setWatchlist] = useState<LocalWatchItem[]>([]);
  const [onlyWatched, setOnlyWatched] = useState(false);

  const refreshWatchlist = useCallback(() => {
    setWatchlist(getLocalWatchlist());
  }, []);

  const fetchLibrary = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await getFreeStockLibrary();
      setItems(data.items || []);
    } catch (err) {
      const message = err instanceof Error ? err.message : "个股观察库加载失败";
      setError(message);
      setItems([]);
      showToast("error", message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void fetchLibrary();
    getWeeklyTopGainers("5d", 3).then((result) => setTopGainers(result.items || [])).catch(() => undefined);
    getDataSourceStatus().then(setDsStatus).catch(() => undefined);
    refreshWatchlist();
    return subscribeWatchlist(refreshWatchlist);
  }, [refreshWatchlist]);

  const watchedSymbols = useMemo(() => new Set(watchlist.map((item) => item.symbol)), [watchlist]);

  const filteredItems = useMemo(() => {
    let next = items;
    if (keyword) {
      next = next.filter((item) => item.code.includes(keyword) || (item.displayName || "").includes(keyword));
    }
    if (onlyWatched) {
      next = next.filter((item) => watchedSymbols.has(item.code));
    }
    return next;
  }, [items, keyword, onlyWatched, watchedSymbols]);

  const watchCards = useMemo(
    () =>
      watchlist.slice(0, 5).map((watch) => {
        const matched = items.find((item) => item.code === watch.symbol);
        return {
          ...watch,
          latestPrice: matched?.latestPrice ?? 0,
          changePct: matched?.changePct ?? 0,
          sourceStatus: matched?.sourceStatus ?? "",
        };
      }),
    [watchlist, items],
  );

  const handleToggleWatch = (symbol: string, name: string) => {
    const added = toggleLocalWatch(symbol, name);
    refreshWatchlist();
    showToast(added ? "success" : "info", added ? `已加入关注：${name}` : `已取消关注：${name}`);
  };

  return (
    <PageShell
      title="个股观察库"
      subtitle="搜索、筛选并持续跟踪样本。页面中的观察分和观察结论仅用于研究参考。"
    >
      {dsStatus ? (
        <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-slate-600">股票数 {items.length}</span>
          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-slate-600">
            数据源 {dsStatus.tushare_available ? "已连接" : "待连接"}
          </span>
          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-slate-500">不构成投资建议</span>
        </div>
      ) : null}

      {topGainers.length > 0 ? (
        <div className="card">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-base font-semibold text-slate-800">近期重点观察</h2>
            <span className="text-[11px] text-slate-400">仅展示样本池涨幅摘要</span>
          </div>
          <div className="grid gap-2 sm:grid-cols-3">
            {topGainers.map((item) => (
              <div key={item.code} className="rounded-lg border border-slate-100 p-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <p className="truncate text-sm font-semibold text-slate-800">{item.name}</p>
                    <p className="font-mono text-[11px] text-slate-500">{item.code}</p>
                  </div>
                  <span className="text-sm font-semibold text-red-600">+{Number(item.changePct || 0).toFixed(2)}%</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      ) : null}

      <div className="card">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-base font-semibold text-slate-800">我的关注</h2>
          <span className="text-[11px] text-slate-400">仅保存在当前浏览器</span>
        </div>
        {watchCards.length === 0 ? (
          <p className="text-sm text-slate-500">暂无关注股票。可以从下方列表加入关注，方便后续继续跟踪。</p>
        ) : (
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-5">
            {watchCards.map((item) => (
              <div key={item.symbol} className="rounded-lg border border-slate-100 p-2.5">
                <div className="flex items-start justify-between gap-2">
                  <Link href={`/stocks/${item.symbol}`} className="truncate text-sm font-semibold text-slate-800 hover:text-primary-600">
                    {item.name}
                  </Link>
                  <button onClick={() => handleToggleWatch(item.symbol, item.name)} className="text-slate-400 hover:text-rose-500" title="取消关注">
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
                <p className="font-mono text-[11px] text-slate-500">{item.symbol}</p>
                <div className="mt-1 flex items-center justify-between">
                  <span className="font-mono text-xs text-slate-700">{item.latestPrice > 0 ? item.latestPrice.toFixed(2) : "--"}</span>
                  <span className={`text-xs font-medium ${item.changePct > 0 ? "text-red-600" : item.changePct < 0 ? "text-green-600" : "text-slate-500"}`}>
                    {item.changePct > 0 ? "+" : ""}
                    {item.changePct.toFixed(2)}%
                  </span>
                </div>
                <div className="mt-1">
                  <SourceBadge status={item.sourceStatus} />
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="card flex flex-col gap-3 lg:flex-row lg:items-end">
        <div className="flex-1">
          <label className="text-xs font-medium text-slate-500">搜索代码或名称</label>
          <div className="mt-1 flex gap-2">
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                value={keywordInput}
                onChange={(event) => setKeywordInput(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter") setKeyword(keywordInput.trim());
                }}
                placeholder="输入股票代码或中文名称"
                className="w-full rounded-xl border border-slate-200 bg-white py-2 pl-9 pr-3 text-sm text-slate-700 focus:border-primary-300 focus:outline-none"
              />
            </div>
            <button onClick={() => setKeyword(keywordInput.trim())} className="btn-primary px-4 py-2 text-sm">
              查询
            </button>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => setOnlyWatched((value) => !value)}
            className={`rounded-lg border px-3 py-2 text-xs font-medium ${onlyWatched ? "border-primary-300 bg-primary-50 text-primary-700" : "border-slate-200 text-slate-600 hover:bg-slate-50"}`}
          >
            {onlyWatched ? "只看关注" : "全部股票"}
          </button>
          <span className="text-xs text-slate-400">
            {onlyWatched ? `关注 ${watchedSymbols.size} 只` : `共 ${items.length} 只`}
          </span>
        </div>
      </div>

      {loading ? (
        <SkeletonTable />
      ) : error ? (
        <div className="card py-12 text-center">
          <EmptyState message="个股观察库暂不可用" description={error} />
          <button onClick={() => void fetchLibrary()} className="btn-primary mt-4 px-5 py-2 text-sm">
            重新加载
          </button>
        </div>
      ) : filteredItems.length === 0 ? (
        <div className="card py-12">
          <EmptyState
            message={keyword ? "没有找到匹配股票" : "暂无可展示数据"}
            description={keyword ? `关键词：${keyword}` : onlyWatched ? "当前没有关注股票，可以切回全部股票查看。" : "请稍后重试。"}
          />
        </div>
      ) : (
        <>
          <div className="space-y-3 md:hidden">
            {filteredItems.map((item) => {
              const expanded = expandedSymbol === item.code;
              const watched = isWatched(item.code);
              return (
                <div key={item.code} className="card space-y-3">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <Link href={`/stocks/${item.code}`} className="truncate font-semibold text-slate-800 hover:text-primary-600">
                        {item.displayName}
                      </Link>
                      <p className="mt-0.5 font-mono text-xs text-slate-500">{item.code}</p>
                      <p className={`text-[11px] ${item.sector ? "text-slate-500" : "text-slate-400"}`}>{item.sector || "行业待接入"}</p>
                    </div>
                    <div className="text-right">
                      <p className="font-mono text-sm font-semibold">{item.latestPrice > 0 ? item.latestPrice.toFixed(2) : "--"}</p>
                      <span className={`text-xs font-medium ${item.changePct > 0 ? "text-red-600" : item.changePct < 0 ? "text-green-600" : "text-slate-500"}`}>
                        {item.changePct > 0 ? "+" : ""}
                        {item.changePct.toFixed(2)}%
                      </span>
                      <div className="mt-0.5">
                        <SourceBadge status={item.sourceStatus} />
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center justify-between text-xs">
                    <span className="text-slate-500">
                      观察分 <span className="font-mono font-medium text-slate-700">{item.score ?? "观察分待生成"}</span>
                    </span>
                    <span className={`inline-block rounded-full px-2 py-0.5 text-[11px] ${ratingTone(item.rating)}`}>
                      {mapSignalLabel(item.rating)}
                    </span>
                  </div>

                  <div className="flex gap-2">
                    <button
                      onClick={() => handleToggleWatch(item.code, item.displayName)}
                      className={`flex-1 rounded-lg border px-3 py-2 text-center text-sm ${watched ? "border-amber-200 bg-amber-50 text-amber-700" : "border-slate-200 text-slate-600 hover:bg-slate-50"}`}
                    >
                      {watched ? "已关注" : "加入关注"}
                    </button>
                    <Link href={`/stocks/${item.code}`} className="flex-1 rounded-lg border border-primary-200 bg-primary-50 px-3 py-2 text-center text-sm text-primary-700 hover:bg-primary-100">
                      查看详情
                    </Link>
                    <button onClick={() => setExpandedSymbol(expanded ? null : item.code)} className="rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-500">
                      {expanded ? "收起" : "展开"}
                    </button>
                  </div>

                  {expanded ? (
                    <div className="rounded-xl border border-slate-100 bg-slate-50 p-3 text-xs text-slate-500">
                      <div className="grid grid-cols-2 gap-1.5">
                        <div>PE {item.pe != null ? item.pe.toFixed(1) : "--"}</div>
                        <div>PB {item.pb != null ? item.pb.toFixed(2) : "--"}</div>
                        <div>ROE {item.roe != null ? `${item.roe.toFixed(1)}%` : "--"}</div>
                        <div>EPS {item.eps != null ? item.eps.toFixed(2) : "--"}</div>
                      </div>
                      <p className="mt-2">观察逻辑：{item.entryLogic || "待分析"}</p>
                    </div>
                  ) : null}
                </div>
              );
            })}
          </div>

          <div className="card hidden overflow-x-auto md:block">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-slate-200">
                  {["关注", "股票", "最新价", "涨跌幅", "观察分", "观察结论", "行业", "数据状态", "操作"].map((header) => (
                    <th key={header} className="px-3 py-3 text-left text-xs font-semibold text-slate-500">
                      {header}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {filteredItems.map((item) => {
                  const expanded = expandedSymbol === item.code;
                  const watched = isWatched(item.code);
                  return (
                    <>
                      <tr key={item.code} className="border-b border-slate-100 align-middle hover:bg-slate-50">
                        <td className="px-3 py-3">
                          <button
                            onClick={() => handleToggleWatch(item.code, item.displayName)}
                            title={watched ? "取消关注" : "加入关注"}
                            className={`rounded p-1 ${watched ? "text-amber-500" : "text-slate-300 hover:text-amber-400"}`}
                          >
                            {watched ? <Check className="h-4 w-4" /> : <Star className="h-4 w-4" />}
                          </button>
                        </td>
                        <td className="px-3 py-3">
                          <Link href={`/stocks/${item.code}`} className="font-semibold hover:text-primary-600">
                            {item.displayName}
                          </Link>
                          <p className="font-mono text-[11px] text-slate-500">{item.code}</p>
                        </td>
                        <td className="px-3 py-3 font-mono text-xs">{item.latestPrice > 0 ? item.latestPrice.toFixed(2) : "--"}</td>
                        <td className={`px-3 py-3 font-mono text-xs font-medium ${item.changePct > 0 ? "text-red-600" : item.changePct < 0 ? "text-green-600" : "text-slate-500"}`}>
                          {item.changePct > 0 ? "+" : ""}
                          {item.changePct.toFixed(2)}%
                        </td>
                        <td className="px-3 py-3 font-mono text-xs text-slate-600">{item.score ?? "观察分待生成"}</td>
                        <td className="px-3 py-3">
                          <span className={`inline-block rounded-full px-2 py-0.5 text-[11px] ${ratingTone(item.rating)}`}>
                            {mapSignalLabel(item.rating)}
                          </span>
                        </td>
                        <td className={`px-3 py-3 text-xs ${item.sector ? "text-slate-500" : "text-slate-400"}`}>{item.sector || "行业待接入"}</td>
                        <td className="px-3 py-3">
                          <SourceBadge status={item.sourceStatus} />
                        </td>
                        <td className="px-3 py-3">
                          <div className="flex items-center gap-2">
                            <Link href={`/stocks/${item.code}`} className="text-xs font-medium text-primary-600 hover:text-primary-700">
                              查看详情
                            </Link>
                            <button onClick={() => setExpandedSymbol(expanded ? null : item.code)} className="text-slate-400 hover:text-slate-600">
                              {expanded ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                            </button>
                          </div>
                        </td>
                      </tr>
                      {expanded ? (
                        <tr className="border-b border-slate-100 bg-slate-50">
                          <td colSpan={9} className="px-4 py-3">
                            <div className="grid gap-4 text-xs lg:grid-cols-2">
                              <div>
                                <p className="mb-1 font-semibold text-slate-600">基础指标</p>
                                <div className="grid grid-cols-2 gap-1.5 text-slate-500">
                                  <div>PE {item.pe != null ? item.pe.toFixed(1) : "--"}</div>
                                  <div>PB {item.pb != null ? item.pb.toFixed(2) : "--"}</div>
                                  <div>ROE {item.roe != null ? `${item.roe.toFixed(1)}%` : "--"}</div>
                                  <div>EPS {item.eps != null ? item.eps.toFixed(2) : "--"}</div>
                                </div>
                              </div>
                              <div>
                                <p className="mb-1 font-semibold text-slate-600">观察逻辑</p>
                                <p className="text-slate-500">{item.entryLogic || "待分析"}</p>
                                <p className="mb-1 mt-2 font-semibold text-slate-600">来源说明</p>
                                <p className="text-slate-500">{mapSourceLabel(item.sourceStatus)}</p>
                              </div>
                            </div>
                          </td>
                        </tr>
                      ) : null}
                    </>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}

      <div className="text-center text-xs text-slate-400">
        页面保留搜索、筛选、关注与详情跳转功能；历史缓存与待接入字段已按展示口径弱化处理。
      </div>
    </PageShell>
  );
}
