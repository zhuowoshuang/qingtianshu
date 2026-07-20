"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Check, ChevronDown, ChevronUp, Search, Star, X } from "lucide-react";

import PageShell from "@/components/layout/PageShell";
import DataStatusPanel from "@/components/DataStatusPanel";
import EmptyState from "@/components/ui/EmptyState";
import { SkeletonTable } from "@/components/ui/Skeleton";
import { showToast } from "@/components/ui/Toast";
import { mapDataStatus, mapSignalLabel, mapSourceLabel } from "@/lib/displayMappers";
import { getDataSourceStatus, getWeeklyTopGainers } from "@/services/freeStockApi";
import { addResearchItem, createMyWatchlistItem, deleteMyWatchlistItem, getMyWatchlist, getResearchList, getStockLibrary, getStockPresets } from "@/lib/api";
import type { StockLibraryItem, StockLibraryResponse } from "@/types";
import type { DataSourceStatus as FreeDataSourceStatus, WeeklyTopGainerItem } from "@/types/freeStock";

type ServerWatchItem = {
  id: number;
  stock_code: string;
  stock_name: string;
  created_at?: string | null;
  snapshot?: { price?: number | null; change_pct?: number | null; data_status?: string | null } | null;
};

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
  if (rating === "priority_research") return "bg-sky-50 text-sky-700";
  if (rating === "risk_review") return "bg-amber-50 text-amber-700";
  if (rating === "data_limited") return "bg-slate-100 text-slate-600";
  return "bg-slate-100 text-slate-600";
}

export default function StocksPage() {
  // 评分库真实数据（来自 /api/stocks，含真实评分/信号/观察结论）
  const [scoreItems, setScoreItems] = useState<StockLibraryItem[]>([]);
  const [scoreTotal, setScoreTotal] = useState(0);
  const [scoreSummary, setScoreSummary] = useState<StockLibraryResponse["summary"] | null>(null);
  // 评分库筛选
  const [ratingFilter, setRatingFilter] = useState("");
  const [scorePage, setScorePage] = useState(1);
  const [scorePageSize] = useState(50);
  const [market, setMarket] = useState("A_SHARE");

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [scoreMeta, setScoreMeta] = useState<StockLibraryResponse | null>(null);
  const [topGainers, setTopGainers] = useState<WeeklyTopGainerItem[]>([]);
  const [dsStatus, setDsStatus] = useState<FreeDataSourceStatus | null>(null);
  const [keywordInput, setKeywordInput] = useState("");
  const [keyword, setKeyword] = useState("");
  const [expandedSymbol, setExpandedSymbol] = useState<string | null>(null);
  const [watchlist, setWatchlist] = useState<ServerWatchItem[]>([]);
  const [watchlistLoading, setWatchlistLoading] = useState(true);
  const [watchlistError, setWatchlistError] = useState<string | null>(null);
  const [busyWatchSymbol, setBusyWatchSymbol] = useState<string | null>(null);
  const [busyResearchSymbol, setBusyResearchSymbol] = useState<string | null>(null);
  const [researchedSymbols, setResearchedSymbols] = useState<Set<string>>(new Set());
  const [onlyWatched, setOnlyWatched] = useState(false);

  const router = useRouter();
  const searchParams = useSearchParams();
  const requestIdRef = useRef(0);

  const refreshWatchlist = useCallback(async () => {
    setWatchlistLoading(true);
    setWatchlistError(null);
    try {
      setWatchlist(await getMyWatchlist());
    } catch (cause) {
      setWatchlistError(cause instanceof Error ? cause.message : "关注列表加载失败");
    } finally {
      setWatchlistLoading(false);
    }
  }, []);

  const refreshResearchState = useCallback(async () => {
    try {
      const result = await getResearchList({ page: 1, page_size: 100 });
      setResearchedSymbols(new Set(result.items.map((item) => item.symbol)));
    } catch {
      // Research-state recovery is supplementary; stock-library data and
      // watchlist interactions remain available when this endpoint fails.
      setResearchedSymbols(new Set());
    }
  }, []);

  const fetchScoreLibrary = useCallback(async () => {
    const requestId = ++requestIdRef.current;
    setLoading(true);
    setError(null);
    try {
      // 第一步：预设接口，极速返回前10只（纯SQL，无外部API调用）
      if (!ratingFilter && !keyword && scorePage === 1) {
        try {
          const presetsData = await getStockPresets();
          if (requestId === requestIdRef.current && presetsData.items?.length) {
            setScoreItems(presetsData.items);
            setScoreTotal((presetsData as any).total_scored || presetsData.items.length);
          }
        } catch {
          // 预设加载失败不阻塞，继续主接口
        }
      }
      // 第二步：主数据源：评分库接口（真实评分/信号/观察结论），排序与分页全部在后端完成
      const scoreData = await getStockLibrary({
        market: "A_SHARE",
        rating: ratingFilter || undefined,
        keyword: keyword || undefined,
        sort: "score_desc",
        page: scorePage,
        page_size: scorePageSize,
      });
      if (requestId !== requestIdRef.current) return;
      setScoreItems(scoreData.items || []);
      setScoreMeta(scoreData);
      setScoreTotal(scoreData.total || 0);
      setScoreSummary(scoreData.summary || null);

    } catch (err) {
      if (requestId !== requestIdRef.current) return;
      const message = err instanceof Error ? err.message : "个股评分库加载失败";
      setError(message);
      setScoreItems([]);
      setScoreTotal(0);
      setScoreSummary(null);
      showToast("error", message);
    } finally {
      if (requestId === requestIdRef.current) {
        setLoading(false);
      }
    }
  }, [ratingFilter, keyword, scorePage, scorePageSize]);

  useEffect(() => {
    void fetchScoreLibrary();
  }, [fetchScoreLibrary]);

  useEffect(() => {
    // 非关键数据延迟加载，不阻塞首屏
    const timer = window.setTimeout(() => {
      getWeeklyTopGainers("5d", 3).then((result) => setTopGainers(result.items || [])).catch(() => undefined);
      getDataSourceStatus().then(setDsStatus).catch(() => undefined);
      void refreshWatchlist();
      void refreshResearchState();
    }, 500);
    return () => window.clearTimeout(timer);
  }, [refreshResearchState, refreshWatchlist]);

  // 显式 debounce：keywordInput 变化后 300ms 才触发 keyword 状态更新，避免逐字请求
  // 首屏从 URL query 恢复时跳过 debounce，直接同步 keyword，避免首屏 300ms 延迟
  const isFirstMountRef = useRef(true);
  useEffect(() => {
    if (isFirstMountRef.current) {
      isFirstMountRef.current = false;
      return;
    }
    const timer = window.setTimeout(() => {
      const trimmed = keywordInput.trim();
      if (trimmed !== keyword) {
        setScorePage(1);
        setKeyword(trimmed);
      }
    }, 300);
    return () => window.clearTimeout(timer);
  }, [keywordInput, keyword]);

  // URL query 持久化：筛选/分页变化同步到 URL，刷新可恢复
  useEffect(() => {
    const params = new URLSearchParams();
    if (keyword) params.set("keyword", keyword);
    if (market) params.set("market", market);
    if (ratingFilter) params.set("rating", ratingFilter);
    if (scorePage > 1) params.set("page", String(scorePage));
    const qs = params.toString();
    router.replace(qs ? `/stocks?${qs}` : "/stocks", { scroll: false });
  }, [keyword, market, ratingFilter, scorePage, router]);

  // 首次挂载从 URL query 恢复筛选状态，直接同步 keyword（跳过 debounce，避免首屏延迟）
  useEffect(() => {
    const q = searchParams.get("keyword");
    const m = searchParams.get("market");
    const r = searchParams.get("rating");
    const p = searchParams.get("page");
    if (q) {
      setKeywordInput(q);
      setKeyword(q); // 首屏直接同步，跳过 debounce
    }
    if (m === "A_SHARE") setMarket("A_SHARE");
    if (r) setRatingFilter(r);
    if (p) {
      const n = Number(p);
      if (Number.isFinite(n) && n >= 1) setScorePage(n);
    }
    // 仅首次挂载执行一次
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const watchedSymbols = useMemo(() => new Set(watchlist.map((item) => item.stock_code)), [watchlist]);
  const visibleScoreItems = useMemo(() => onlyWatched ? scoreItems.filter((item) => watchedSymbols.has(item.symbol)) : scoreItems, [onlyWatched, scoreItems, watchedSymbols]);

  const watchCards = useMemo(
    () =>
      watchlist.slice(0, 5).map((watch) => ({
        id: watch.id,
        symbol: watch.stock_code,
        name: watch.stock_name || watch.stock_code,
        latestPrice: watch.snapshot?.price ?? null,
        changePct: watch.snapshot?.change_pct ?? null,
        sourceStatus: watch.snapshot ? "database" : "unavailable",
      })),
    [watchlist],
  );

  const handleToggleWatch = async (symbol: string, name: string) => {
    if (busyWatchSymbol) return;
    setBusyWatchSymbol(symbol);
    try {
      const existing = watchlist.find((item) => item.stock_code === symbol);
      if (existing) {
        await deleteMyWatchlistItem(existing.id);
        showToast("info", `已取消关注：${name}`);
      } else {
        await createMyWatchlistItem({ stock_code: symbol, stock_name: name, market: "A_SHARE" });
        showToast("success", `已加入关注：${name}`);
      }
      await refreshWatchlist();
    } catch (cause) {
      showToast("error", cause instanceof Error ? cause.message : "关注操作失败");
    } finally {
      setBusyWatchSymbol(null);
    }
  };

  const handleAddResearch = async (symbol: string, name: string) => {
    if (busyResearchSymbol) return;
    setBusyResearchSymbol(symbol);
    try {
      const result = await addResearchItem({ symbol, stock_name: name, source_type: "user_added", added_reason: "从公司研究库加入关注", planned_horizon: "5" });
      setResearchedSymbols((current) => new Set(current).add(symbol));
      showToast(result.duplicate ? "info" : "success", result.message || (result.duplicate ? "该股票已在研究清单中" : "已加入研究清单"));
    } catch (cause) {
      showToast("error", cause instanceof Error ? cause.message : "加入研究清单失败");
    } finally {
      setBusyResearchSymbol(null);
    }
  };

  return (
    <PageShell
      title="公司研究库"
      subtitle="展示真实评分库中已抓取评分的样本，含观察分、观察结论与评分结构。仅研究参考，不构成投资建议。"
      aShareSearchOnly
    >
      <DataStatusPanel
        dataStatus={scoreMeta?.data_status}
        calculationMode={scoreMeta?.calculation_mode}
        asOf={scoreMeta?.as_of || scoreMeta?.batch_date}
        source={scoreMeta?.source}
        coverage={scoreMeta?.coverage}
        missingFields={scoreMeta?.missing_fields}
        isStale={scoreMeta?.is_stale}
        methodVersion={scoreMeta?.method_version}
        confidence={scoreMeta?.confidence}
      />
      {dsStatus ? (
        <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-slate-600">评分库 {scoreTotal} 只</span>
          {scoreSummary ? (
            <>
              <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-emerald-700">真实评分 {scoreSummary.real_score_count ?? 0}</span>
              <span className="rounded-full bg-slate-100 px-2 py-0.5 text-slate-600">正式真实 {scoreSummary.formal_real_count ?? 0}</span>
              <span className="rounded-full bg-amber-50 px-2 py-0.5 text-amber-700">风险观察 {scoreSummary.real_observation_count ?? 0}</span>
            </>
          ) : null}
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
          <span className="text-[11px] text-slate-400">已按当前登录用户保存到服务端</span>
        </div>
        {watchlistLoading ? <p className="mb-3 text-xs text-slate-400">正在读取服务端关注列表...</p> : null}
        {!watchlistLoading && watchlistError ? (
          <p className="mb-3 text-xs text-amber-600">关注列表加载失败：{watchlistError}</p>
        ) : null}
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
                  <button disabled={busyWatchSymbol === item.symbol} onClick={() => void handleToggleWatch(item.symbol, item.name)} className="text-slate-400 hover:text-rose-500 disabled:opacity-40" title="取消关注">
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
                <p className="font-mono text-[11px] text-slate-500">{item.symbol}</p>
                <div className="mt-1 flex items-center justify-between">
                  <span className="font-mono text-xs text-slate-700">{item.latestPrice != null ? item.latestPrice.toFixed(2) : "--"}</span>
                  <span className={`text-xs font-medium ${item.changePct != null && item.changePct > 0 ? "text-red-600" : item.changePct != null && item.changePct < 0 ? "text-green-600" : "text-slate-500"}`}>
                    {item.changePct == null ? "--" : `${item.changePct > 0 ? "+" : ""}${item.changePct.toFixed(2)}%`}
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
                  if (event.key === "Enter") {
                    setScorePage(1);
                    setKeyword(keywordInput.trim());
                  }
                }}
                placeholder="输入股票代码或中文名称"
                className="w-full rounded-xl border border-slate-200 bg-white py-2 pl-9 pr-3 text-sm text-slate-700 focus:border-primary-300 focus:outline-none"
              />
            </div>
            <button
              onClick={() => {
                setScorePage(1);
                setKeyword(keywordInput.trim());
              }}
              className="btn-primary px-4 py-2 text-sm"
            >
              查询
            </button>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="text-xs font-medium text-slate-500">市场</label>
          <select
            value={market}
            onChange={(event) => {
              setScorePage(1);
              setMarket(event.target.value);
            }}
            className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-700"
          >
            <option value="A_SHARE">A股</option>
          </select>
          <label className="text-xs font-medium text-slate-500">评级</label>
          <select
            value={ratingFilter}
            onChange={(event) => {
              setScorePage(1);
              setRatingFilter(event.target.value);
            }}
            className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-700"
          >
            <option value="">全部</option>
            <option value="priority_research">重点研究</option>
            <option value="observe">持续观察</option>
            <option value="risk_review">风险观察</option>
            <option value="data_limited">数据不足</option>
          </select>
          <button
            onClick={() => setOnlyWatched((value) => !value)}
            className={`rounded-lg border px-3 py-2 text-xs font-medium ${onlyWatched ? "border-primary-300 bg-primary-50 text-primary-700" : "border-slate-200 text-slate-600 hover:bg-slate-50"}`}
          >
            {onlyWatched ? "只看关注" : "全部股票"}
          </button>
          <span className="text-xs text-slate-400">
            {onlyWatched ? `关注 ${watchedSymbols.size} 只` : `共 ${scoreTotal} 只`}
          </span>
        </div>
      </div>

      {loading && scoreItems.length === 0 ? (
        <SkeletonTable />
      ) : loading ? (
        // 翻页/切筛选时保留旧表，半透明遮罩避免全屏闪烁
        <div className="relative">
          <div className="absolute inset-0 z-10 flex items-center justify-center bg-white/60 text-xs text-slate-500">
            加载中...
          </div>
          <div className="pointer-events-none opacity-60">
            {/* 移动端卡片 */}
            <div className="space-y-3 md:hidden">
              {scoreItems.map((item) => (
                <div key={`m-${item.symbol}`} className="card space-y-3">
                  <div className="h-20" />
                </div>
              ))}
            </div>
            {/* 桌面端表格 */}
            <div className="card hidden overflow-x-auto md:block">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-slate-200">
                    {["关注", "股票", "最新价", "涨跌幅", "观察分", "观察结论", "行业", "评分日期", "操作"].map((header) => (
                      <th key={header} className="px-3 py-3 text-left text-xs font-semibold text-slate-500">{header}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {scoreItems.map((item) => (
                    <tr key={`d-${item.symbol}`} className="border-b border-slate-100">
                      <td className="px-3 py-3" colSpan={9}><div className="h-8" /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      ) : error ? (
        <div className="card py-12 text-center">
          <EmptyState message="个股评分库暂不可用" description={error} />
          <button onClick={() => void fetchScoreLibrary()} className="btn-primary mt-4 px-5 py-2 text-sm">
            重新加载
          </button>
        </div>
      ) : visibleScoreItems.length === 0 ? (
        <div className="card py-12">
          <EmptyState
            message={onlyWatched ? "关注列表为空" : keyword ? "没有找到匹配评分记录" : "暂无可展示评分"}
            description={onlyWatched ? "你还未关注任何股票，或关注的股票暂无评分。关闭「仅看关注」可查看全部评分库。" : keyword ? `关键词：${keyword}` : "请稍后重试或调整筛选条件。"}
          />
        </div>
      ) : (
        <>
          {/* 移动端卡片 */}
          <div className="space-y-3 md:hidden">
            {visibleScoreItems.map((item) => {
              const watched = watchedSymbols.has(item.symbol);
              return (
                <div key={item.symbol} className="card space-y-3">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <Link href={`/stocks/${item.symbol}`} className="truncate font-semibold text-slate-800 hover:text-primary-600">
                        {item.name}
                      </Link>
                      <p className="mt-0.5 font-mono text-xs text-slate-500">{item.symbol}</p>
                      <p className={`text-[11px] ${item.industry ? "text-slate-500" : "text-slate-400"}`}>{item.industry || "行业待补"}</p>
                    </div>
                    <div className="text-right">
                      <p className="font-mono text-sm font-semibold">{item.latest_close != null ? item.latest_close.toFixed(2) : "--"}</p>
                      <span className={`text-xs font-medium ${item.change_pct != null && item.change_pct > 0 ? "text-red-600" : item.change_pct != null && item.change_pct < 0 ? "text-green-600" : "text-slate-500"}`}>
                        {item.change_pct != null ? `${item.change_pct > 0 ? "+" : ""}${item.change_pct.toFixed(2)}%` : "--"}
                      </span>
                    </div>
                  </div>
                  <div className="flex items-center justify-between text-xs">
                    <span className="text-slate-500">
                      观察分 <span className="font-mono font-medium text-slate-700">{item.total_score != null ? item.total_score.toFixed(1) : "观察分待生成"}</span>
                    </span>
                    <span className={`inline-block rounded-full px-2 py-0.5 text-[11px] ${ratingTone(item.research_status || "")}`}>
                      {item.research_status_label || "暂不可用"}
                    </span>
                  </div>
                  <div className="flex gap-2">
                    <button
                      disabled={busyWatchSymbol === item.symbol}
                      onClick={() => void handleToggleWatch(item.symbol, item.name)}
                      className={`flex-1 rounded-lg border px-3 py-2 text-center text-sm ${watched ? "border-amber-200 bg-amber-50 text-amber-700" : "border-slate-200 text-slate-600 hover:bg-slate-50"}`}
                    >
                      {watched ? "已关注" : "加入关注"}
                    </button>
                    <Link href={`/stocks/${item.symbol}`} className="flex-1 rounded-lg border border-primary-200 bg-primary-50 px-3 py-2 text-center text-sm text-primary-700 hover:bg-primary-100">
                      查看详情
                    </Link>
                  </div>
                  <button
                    disabled={busyResearchSymbol === item.symbol || researchedSymbols.has(item.symbol)}
                    onClick={() => void handleAddResearch(item.symbol, item.name)}
                    className="w-full rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-center text-sm text-emerald-700 hover:bg-emerald-100 disabled:opacity-50"
                  >
                    {researchedSymbols.has(item.symbol) ? "已加入我的关注" : "添加到我的关注"}
                  </button>
                  <Link href={`/assistant?symbol=${item.symbol}`} className="w-full rounded-lg bg-primary-600 px-3 py-2 text-center text-sm font-semibold text-white hover:bg-primary-700">与AI聊聊这家公司</Link>
                </div>
              );
            })}
          </div>

          {/* 桌面端评分库表格 */}
          <div className="card hidden overflow-x-auto md:block">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-slate-200">
                  {["关注", "股票", "最新价", "涨跌幅", "观察分", "观察结论", "行业", "评分日期", "操作"].map((header) => (
                    <th key={header} className="px-3 py-3 text-left text-xs font-semibold text-slate-500">
                      {header}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {visibleScoreItems.map((item) => {
                  const watched = watchedSymbols.has(item.symbol);
                  return (
                    <tr key={item.symbol} className="border-b border-slate-100 transition-colors hover:bg-slate-50">
                      <td className="px-3 py-3">
                        <button
                          disabled={busyWatchSymbol === item.symbol}
                          onClick={() => void handleToggleWatch(item.symbol, item.name)}
                          className={`inline-flex h-7 w-7 items-center justify-center rounded-lg ${watched ? "bg-amber-50 text-amber-500" : "text-slate-400 hover:bg-slate-100 hover:text-amber-500"}`}
                          title={watched ? "取消关注" : "加入关注"}
                        >
                          <Star className={`h-4 w-4 ${watched ? "fill-amber-400" : ""}`} />
                        </button>
                      </td>
                      <td className="px-3 py-3">
                        <Link href={`/stocks/${item.symbol}`} className="font-medium text-slate-800 hover:text-primary-600">
                          {item.name}
                        </Link>
                        <p className="font-mono text-xs text-slate-500">{item.symbol}</p>
                      </td>
                      <td className="px-3 py-3 font-mono">{item.latest_close != null ? item.latest_close.toFixed(2) : "--"}</td>
                      <td className={`px-3 py-3 font-mono text-xs ${item.change_pct != null && item.change_pct > 0 ? "text-red-600" : item.change_pct != null && item.change_pct < 0 ? "text-green-600" : "text-slate-500"}`}>
                        {item.change_pct != null ? `${item.change_pct > 0 ? "+" : ""}${item.change_pct.toFixed(2)}%` : "--"}
                      </td>
                      <td className="px-3 py-3 font-mono font-medium">{item.total_score != null ? item.total_score.toFixed(1) : "--"}</td>
                      <td className="px-3 py-3">
                        <span className={`inline-block rounded-full px-2 py-0.5 text-[11px] ${ratingTone(item.research_status || "")}`}>
                          {item.research_status_label || "暂不可用"}
                        </span>
                      </td>
                      <td className="px-3 py-3 text-xs text-slate-500">{item.industry || "--"}</td>
                      <td className="px-3 py-3 text-xs text-slate-400">{item.score_date || "--"}</td>
                      <td className="px-3 py-3">
                        <div className="flex items-center gap-2">
                          <Link href={`/stocks/${item.symbol}`} className="text-xs font-medium text-primary-600 hover:text-primary-700">
                            查看详情
                          </Link>
                          <Link href={`/assistant?symbol=${item.symbol}`} className="text-xs font-medium text-violet-600 hover:text-violet-700">AI对话</Link>
                          <button
                            disabled={busyResearchSymbol === item.symbol || researchedSymbols.has(item.symbol)}
                            onClick={() => void handleAddResearch(item.symbol, item.name)}
                            className="rounded border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-xs font-medium text-emerald-700 hover:bg-emerald-100 disabled:opacity-50"
                          >
                            {researchedSymbols.has(item.symbol) ? "已关注" : "加入关注"}
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* 评分库分页 */}
          {scoreTotal > scorePageSize ? (
            <div className="card flex items-center justify-between">
              <span className="text-xs text-slate-500">
                第 {scorePage} 页 / 共 {Math.max(1, Math.ceil(scoreTotal / scorePageSize))} 页（{scoreTotal} 只）
              </span>
              <div className="flex gap-2">
                <button
                  onClick={() => setScorePage((p) => Math.max(1, p - 1))}
                  disabled={scorePage <= 1}
                  className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-slate-600 disabled:opacity-40 hover:bg-slate-50"
                >
                  上一页
                </button>
                <button
                  onClick={() => setScorePage((p) => p + 1)}
                  disabled={scorePage * scorePageSize >= scoreTotal}
                  className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-slate-600 disabled:opacity-40 hover:bg-slate-50"
                >
                  下一页
                </button>
              </div>
            </div>
          ) : null}
        </>
      )}

      <div className="text-center text-xs text-slate-400">
        页面保留搜索、筛选、关注与详情跳转功能；评分库数据来自真实接口，仅研究参考，不构成投资建议。
      </div>
    </PageShell>
  );
}
