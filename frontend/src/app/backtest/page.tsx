"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Loader2,
  Play,
  RefreshCw,
  Search,
  X,
} from "lucide-react";

import PageShell from "@/components/layout/PageShell";
import SimulatedDataNotice from "@/components/ui/SimulatedDataNotice";
import EmptyState from "@/components/ui/EmptyState";
import { SkeletonCard } from "@/components/ui/Skeleton";
import { showToast } from "@/components/ui/Toast";
import {
  getAvailableBacktestStocks,
  getBacktestMeta,
  getBacktestReadiness,
  getBacktestStrategies,
  getRuntimeInfo,
  isAuthExpiredError,
  runBacktest,
  searchStocks,
} from "@/lib/api";
import { formatNumber, formatPercent, marketLabel, sanitizeDisplayText } from "@/lib/utils";
import type {
  AvailableBacktestStock,
  AvailableBacktestStockResponse,
  BacktestMeta,
  BacktestReadiness,
  BacktestResult,
  RuntimeInfo,
  StockSearchResult,
} from "@/types";

// ──────────────────────────────────────────────────────────────────
// 常量与辅助
// ──────────────────────────────────────────────────────────────────

const MARKET_OPTIONS = [
  { value: "A_SHARE", label: "A股" },
  { value: "HK", label: "港股" },
];

const REBALANCE_OPTIONS = [
  { value: "monthly", label: "月度" },
  { value: "quarterly", label: "季度" },
];

// readiness originåå映射复用纯函数模块，避免重复内联
import { describeReasons, describeMissing, canRunBasicBacktest, canRunFullBacktest, canRunBacktest } from "@/lib/researchFilters";

function formatDate(input: string | null | undefined): string {
  if (!input) return "--";
  const raw = input.length >= 10 ? input.slice(0, 10) : input;
  return raw.replaceAll("-", "/");
}

function formatCapital(value: number): string {
  if (!Number.isFinite(value)) return "";
  return value.toLocaleString("en-US");
}

function parseCapitalToNumber(text: string): number {
  const cleaned = text.replace(/[,\s]/g, "");
  const num = Number(cleaned);
  return Number.isFinite(num) ? num : 0;
}

// 单一样本状态：搜索结果、已选卡、右侧可用性、回测请求都读取它
interface SelectedSample {
  symbol: string;
  name: string;
  market: string;
  industry: string;
}

interface BacktestParams {
  strategy: string;
  market: string;
  start_date: string;
  end_date: string;
  rebalance: string;
  initial_capital: number;
}

type ReadinessStatus = "READY" | "PARTIAL" | "NOT_READY";

// ──────────────────────────────────────────────────────────────────
// 页面
// ──────────────────────────────────────────────────────────────────

export default function BacktestPage() {
  const router = useRouter();

  // 元数据与样本池
  const [runtime, setRuntime] = useState<RuntimeInfo | null>(null);
  const [meta, setMeta] = useState<BacktestMeta | null>(null);
  const [strategies, setStrategies] = useState<Array<{ key: string; name?: string; description?: string; horizon?: string }>>([]);
  const [availableData, setAvailableData] = useState<AvailableBacktestStockResponse | null>(null);

  // 单一当前样本
  const [selectedSample, setSelectedSample] = useState<SelectedSample | null>(null);

  // 搜索
  const [keyword, setKeyword] = useState("");
  const [searchResults, setSearchResults] = useState<StockSearchResult[]>([]);
  const [searchNotice, setSearchNotice] = useState<string | null>(null);
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchLoading, setSearchLoading] = useState(false);
  const [activeResultIndex, setActiveResultIndex] = useState(-1);

  // readiness（带竞态保护）
  const [readiness, setReadiness] = useState<BacktestReadiness | null>(null);
  const [readinessLoading, setReadinessLoading] = useState(false);
  const [readinessError, setReadinessError] = useState<string | null>(null);
  const readinessRequestIdRef = useRef(0);
  const readinessAbortRef = useRef<AbortController | null>(null);

  // 回测
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<BacktestResult | null>(null);
  const [resultSnapshot, setResultSnapshot] = useState<{ symbol: string; start: string; end: string; strategy: string } | null>(null);

  // 页面加载
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // 高级设置折叠
  const [advancedOpen, setAdvancedOpen] = useState(false);
  // 数据说明折叠
  const [noticeOpen, setNoticeOpen] = useState(false);

  // 参数
  const [params, setParams] = useState<BacktestParams>({
    strategy: "qingshu_1_short",
    market: "A_SHARE",
    start_date: "",
    end_date: "",
    rebalance: "monthly",
    initial_capital: 1000000,
  });
  const [capitalDisplay, setCapitalDisplay] = useState<string>(formatCapital(1000000));

  // ── 元数据加载（市场变化时重跑）──
  useEffect(() => {
    const load = async () => {
      setLoading(true);
      setError(null);
      const redirectTo = encodeURIComponent("/backtest");
      const handleAuthError = (err: unknown) => {
        if (isAuthExpiredError(err)) {
          router.replace(`/login?redirect=${redirectTo}`);
          return true;
        }
        return false;
      };
      try {
        const settled = await Promise.allSettled([
          getRuntimeInfo(),
          getBacktestMeta(params.market),
          getAvailableBacktestStocks(params.market, 24),
          getBacktestStrategies(),
        ]);
        for (const item of settled) {
          if (item.status === "rejected" && handleAuthError(item.reason)) return;
        }
        const runtimeValue = settled[0].status === "fulfilled" ? settled[0].value : null;
        const metaValue = settled[1].status === "fulfilled" ? (settled[1].value as BacktestMeta) : null;
        const availableValue = settled[2].status === "fulfilled" ? (settled[2].value as AvailableBacktestStockResponse) : null;
        const strategyValue = settled[3].status === "fulfilled" ? (settled[3].value as { items: Array<{ key: string; name?: string; description?: string; horizon?: string }> }) : { items: [] };
        setRuntime(runtimeValue);
        setMeta(metaValue);
        setAvailableData(availableValue);
        setStrategies(strategyValue.items || []);
        if (metaValue) {
          setParams((current) => ({
            ...current,
            start_date: current.start_date || metaValue.earliest_date || "",
            end_date: current.end_date || metaValue.latest_date || "",
          }));
        }
        const firstFailure = settled.find((item) => item.status === "rejected");
        if (firstFailure && firstFailure.status === "rejected") {
          const reason = firstFailure.reason;
          setError(reason instanceof Error ? reason.message : "回测数据加载失败，请稍后重试。");
        }
      } catch (err) {
        if (handleAuthError(err)) return;
        setError(err instanceof Error ? err.message : "回测数据加载失败，请稍后重试。");
      } finally {
        setLoading(false);
      }
    };
    void load();
  }, [params.market, router]);

  // ── 搜索（防抖 + 自动打开）──
  useEffect(() => {
    const trimmed = keyword.trim();
    if (!trimmed) {
      setSearchResults([]);
      setSearchNotice(null);
      setSearchOpen(false);
      setActiveResultIndex(-1);
      return;
    }
    let cancelled = false;
    setSearchLoading(true);
    setSearchOpen(true);
    const timer = window.setTimeout(() => {
      searchStocks(trimmed, params.market)
        .then((items) => {
          if (cancelled) return;
          setSearchResults(items || []);
          setActiveResultIndex((items || []).length ? 0 : -1);
          setSearchNotice((items || []).length ? null : "未找到匹配股票");
        })
        .catch((err) => {
          if (cancelled) return;
          if (isAuthExpiredError(err)) {
            router.replace(`/login?redirect=${encodeURIComponent("/backtest")}`);
            return;
          }
          setSearchResults([]);
          setActiveResultIndex(-1);
          setSearchNotice(err instanceof Error ? err.message : "股票搜索暂时不可用。");
        })
        .finally(() => {
          if (!cancelled) setSearchLoading(false);
        });
    }, 250);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [keyword, params.market, router]);

  // 样本池支撑信息映射（用于显示候选样本的可用交易日等真实数据）
  const stockSupportMap = useMemo(() => {
    const map = new Map<string, AvailableBacktestStock>();
    for (const item of availableData?.items || []) map.set(item.stock_code, item);
    for (const item of availableData?.unavailable_examples || []) {
      if (!map.has(item.stock_code)) map.set(item.stock_code, item);
    }
    return map;
  }, [availableData]);

  // 候选样本：搜索为空时展示真实可回测样本，不写死
  const candidateItems = useMemo(() => {
    return (availableData?.items || []).slice(0, 6);
  }, [availableData]);

  // ── readiness：任何参数或样本变化都要重新检查；带竞态保护 ──
  const triggerReadiness = useCallback(
    (sample: SelectedSample | null, currentParams: BacktestParams) => {
      // 立即清空旧 readiness，进入“正在检查”态
      setReadiness(null);
      setReadinessError(null);

      if (!sample || !currentParams.start_date || !currentParams.end_date) {
        setReadinessLoading(false);
        readinessRequestIdRef.current += 1;
        readinessAbortRef.current?.abort();
        readinessAbortRef.current = null;
        return;
      }

      // 取消上一笔请求，自增 requestId，旧请求即使后返也会被丢弃
      readinessAbortRef.current?.abort();
      const controller = new AbortController();
      readinessAbortRef.current = controller;
      const requestId = readinessRequestIdRef.current + 1;
      readinessRequestIdRef.current = requestId;

      setReadinessLoading(true);
      getBacktestReadiness({
        stock_code: sample.symbol,
        market: currentParams.market,
        strategy: currentParams.strategy,
        start_date: currentParams.start_date,
        end_date: currentParams.end_date,
      })
        .then((data) => {
          if (controller.signal.aborted) return;
          // 只接受最后一笔请求；旧请求返回则丢弃
          if (requestId !== readinessRequestIdRef.current) return;
          // symbol 必须与当前选中一致，避免竞态覆盖
          if (data.symbol !== sample.symbol) return;
          setReadiness(data);
        })
        .catch((err) => {
          if (controller.signal.aborted) return;
          if (requestId !== readinessRequestIdRef.current) return;
          if (isAuthExpiredError(err)) {
            router.replace(`/login?redirect=${encodeURIComponent("/backtest")}`);
            return;
          }
          setReadinessError(err instanceof Error ? err.message : "数据可用性检查失败，请稍后重试。");
        })
        .finally(() => {
          if (requestId === readinessRequestIdRef.current) setReadinessLoading(false);
        });
    },
    [router],
  );

  useEffect(() => {
    triggerReadiness(selectedSample, params);
    // readiness 必须随以下任一变化而重算
  }, [selectedSample, params.strategy, params.start_date, params.end_date, params.market, triggerReadiness]);

  // 当前 readiness 状态（带 loading 占位）
  const currentStatus: ReadinessStatus | "LOADING" | "IDLE" = readinessLoading
    ? "LOADING"
    : readiness
      ? readiness.status
      : selectedSample
        ? "LOADING"
        : "IDLE";

  // 复用纯函数模块的状态聚合，避免内联重复
  const readinessInput = readiness ? {
    status: readiness.status,
    priceBarsAvailable: readiness.priceBarsAvailable,
    factorDataAvailable: readiness.factorDataAvailable,
    availableTradingDays: readiness.availableTradingDays,
    requiredTradingDays: readiness.requiredTradingDays,
  } : null;
  const basicReady = canRunBasicBacktest(readinessInput);
  const factorReady = canRunFullBacktest(readinessInput);
  const canRun = canRunBacktest(readinessInput);

  // ── 选样本 ──
  const pickSample = (stock: StockSearchResult | AvailableBacktestStock) => {
    const symbol = "symbol" in stock ? stock.symbol : stock.stock_code;
    const name = "name" in stock ? stock.name : stock.stock_name || symbol;
    const market = stock.market || params.market;
    const industry = stock.industry || "";
    const sample: SelectedSample = { symbol, name, market, industry };
    setSelectedSample(sample);
    setKeyword("");
    setSearchResults([]);
    setSearchNotice(null);
    setSearchOpen(false);
    setActiveResultIndex(-1);
    setResult(null);
    setResultSnapshot(null);
    setError(null);
  };

  const clearSample = () => {
    setSelectedSample(null);
    setReadiness(null);
    setReadinessError(null);
    setResult(null);
    setResultSnapshot(null);
  };

  // ── 键盘导航 ──
  const onSearchKeyDown = (event: React.KeyboardEvent<HTMLInputElement>) => {
    if (!searchOpen || !searchResults.length) {
      if (event.key === "Escape") {
        setSearchOpen(false);
      }
      return;
    }
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActiveResultIndex((idx) => Math.min(idx + 1, searchResults.length - 1));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActiveResultIndex((idx) => Math.max(idx - 1, 0));
    } else if (event.key === "Enter") {
      event.preventDefault();
      const target = searchResults[activeResultIndex] || searchResults[0];
      if (target) pickSample(target);
    } else if (event.key === "Escape") {
      setSearchOpen(false);
    }
  };

  // ── 参数变更 ──
  const updateParam = <K extends keyof BacktestParams>(key: K, value: BacktestParams[K]) => {
    setParams((current) => ({ ...current, [key]: value }));
    // 参数变化即作废旧结果快照，避免展示与当前参数不一致的旧回测
    setResult(null);
    setResultSnapshot(null);
  };

  const onCapitalChange = (event: React.ChangeEvent<HTMLInputElement>) => {
    const raw = event.target.value;
    const num = parseCapitalToNumber(raw);
    updateParam("initial_capital", num);
    setCapitalDisplay(num > 0 ? formatCapital(num) : "");
  };

  // ── 日期校验 ──
  const dateError = useMemo(() => {
    if (!params.start_date || !params.end_date) return null;
    if (params.start_date > params.end_date) return "开始日期不能晚于结束日期。";
    if (meta?.latest_date && params.end_date > meta.latest_date) {
      return `结束日期不能晚于数据最新日期 ${formatDate(meta.latest_date)}。`;
    }
    return null;
  }, [params.start_date, params.end_date, meta]);

  // 当前策略说明（读取真实策略定义，不编造）
  const currentStrategy = useMemo(() => {
    return strategies.find((item) => item.key === params.strategy) || null;
  }, [strategies, params.strategy]);

  // ── 运行回测 ──
  const runSelectedBacktest = async () => {
    if (!selectedSample) {
      setError("请先选择回测样本。");
      return;
    }
    if (dateError) {
      setError(dateError);
      return;
    }
    if (!canRun) {
      setError(readiness?.message || "当前样本暂不满足回测条件，请参考右侧准备状态。");
      return;
    }
    setRunning(true);
    setError(null);
    setResult(null);
    // 参数快照锁定：运行期间 UI 展示与请求都以此为准
    const snapshot = {
      symbol: selectedSample.symbol,
      start: params.start_date,
      end: params.end_date,
      strategy: params.strategy,
    };
    setResultSnapshot(snapshot);
    try {
      const data = await runBacktest({
        strategy: params.strategy,
        market: params.market,
        stock_symbol: selectedSample.symbol,
        stock_name: selectedSample.name,
        start_date: params.start_date,
        end_date: params.end_date,
        rebalance: params.rebalance,
        initial_capital: params.initial_capital,
      });
      if (data.error) {
        setError(data.error);
        setResult(null);
        setResultSnapshot(null);
        showToast("error", data.error);
        return;
      }
      // 校验返回结果对应的样本必须与当前选中一致，否则丢弃
      if (data.stock_code && data.stock_code !== selectedSample.symbol) {
        setError("返回结果与当前样本不一致，已丢弃，请重试。");
        setResult(null);
        setResultSnapshot(null);
        return;
      }
      setResult(data);
      showToast("success", data.mode === "basic" ? "已完成基础行情回测" : "已完成完整因子回测");
    } catch (err) {
      if (isAuthExpiredError(err)) {
        router.replace(`/login?redirect=${encodeURIComponent("/backtest")}`);
        return;
      }
      const message = err instanceof Error ? err.message : "回测执行失败，请稍后重试。";
      setError(message);
      showToast("error", message);
      setResult(null);
      setResultSnapshot(null);
    } finally {
      setRunning(false);
    }
  };

  // 一键使用可用日期
  const useAvailableRange = () => {
    if (!readiness?.availableRange.startDate || !readiness?.availableRange.endDate) return;
    updateParam("start_date", readiness.availableRange.startDate);
    updateParam("end_date", readiness.availableRange.endDate);
  };

  // 数据覆盖栏数字（全部来自接口，不写死）
  const coverageStats = useMemo(() => {
    return [
      { label: "样本池", value: availableData?.supported_count != null ? `${formatNumber(availableData.supported_count, 0)} 只` : "--" },
      { label: "最新交易日", value: meta?.latest_date ? formatDate(meta.latest_date) : "--" },
      { label: "行情记录", value: meta?.price_count != null ? `${formatNumber(meta.price_count, 0)} 条` : "--" },
      { label: "默认能力", value: "基础行情回测" },
    ];
  }, [availableData, meta]);

  const updatedTime = runtime?.latest_updates?.prices || runtime?.latest_updates?.scores || null;

  // ──────────────────────────────────────────────────────────────────
  // 渲染
  // ──────────────────────────────────────────────────────────────────
  return (
    <PageShell
      title="回测中心"
      subtitle="基于真实历史行情验证研究策略在指定样本和时间区间内的表现。"
      badges={
        <span className="inline-flex items-center rounded-full border border-[var(--border-default)] bg-white px-3 py-1 text-xs font-medium text-[var(--text-secondary)]">
          研究测算，不构成投资建议
        </span>
      }
    >
      {/* A. 标题区 + 数据与口径说明折叠 */}
      <section className="rounded-2xl border border-[var(--border-default)] bg-white p-4 sm:p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-sm text-[var(--text-body)]">
              区分基础行情回测与完整因子回测，数据不足时说明真实缺失字段与解决方法，不伪装成行情异常。
            </p>
            <button
              type="button"
              onClick={() => setNoticeOpen((open) => !open)}
              aria-expanded={noticeOpen}
              className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-primary-600 hover:text-primary-700"
            >
              {noticeOpen ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
              数据与口径说明
            </button>
          </div>
        </div>
        {noticeOpen ? (
          <div className="mt-3 rounded-xl border border-[var(--border-light)] bg-[var(--bg-surface)] p-4 text-xs leading-5 text-[var(--text-secondary)] space-y-1">
            <p>· 帺础行情回测只要求所选日期范围内有足够价格样本。</p>
            <p>· 完整因子回测还需要财务、技术指标与评分链路支撑。</p>
            <p>· {sanitizeDisplayText(runtime?.warning, "本页结果属于研究测算 / 非实盘 / 不代表未来收益。")}</p>
            <p>· 市场范围：{marketLabel(params.market)}；样本池：{formatNumber(availableData?.supported_count || 0, 0)} 只。</p>
          </div>
        ) : null}
      </section>

      {/* B + C. 三步式设置 + 准备状态 */}
      <div className="grid gap-4 lg:grid-cols-[1.85fr_1fr]">
        {/* 左：主操作区，约 65% */}
        <div className="space-y-4">
          {/* 第一步：样本选择器 */}
          <section aria-labelledby="step-1-title" className="rounded-2xl border border-[var(--border-default)] bg-white p-4 sm:p-5">
            <div className="flex items-center gap-2">
              <span className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-primary-600 text-xs font-semibold text-white">1</span>
              <h2 id="step-1-title" className="text-h3">选择回测样本</h2>
            </div>

            {/* 已选样本卡（单一状态来源） */}
            {selectedSample ? (
              <div className="mt-4 rounded-xl border border-[var(--border-default)] bg-white p-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-base font-semibold text-[var(--text-primary)]">{selectedSample.name}</p>
                    <p className="mt-0.5 text-xs text-[var(--text-secondary)]">
                      <span className="font-mono">{selectedSample.symbol}</span>
                      · {marketLabel(selectedSample.market)}
                      {selectedSample.industry ? ` · ${selectedSample.industry}` : ""}
                    </p>
                    <p className="mt-1 text-xs text-[var(--text-muted)]">
                      数据覆盖：{readiness?.availableTradingDays ?? stockSupportMap.get(selectedSample.symbol)?.price_count ?? 0} 个交易日
                      · 状态：{readinessLoading ? "正在检查" : readiness ? (readiness.status === "READY" ? "数据准备完成" : readiness.status === "PARTIAL" ? "基础行情可用" : "暂不满足回测条件") : "正在检查"}
                    </p>
                  </div>
                  <button type="button" onClick={clearSample} className="btn-ghost inline-flex items-center gap-1 text-xs">
                    <X className="h-3.5 w-3.5" /> 更换样本
                  </button>
                </div>
              </div>
            ) : (
              <div className="mt-4">
                <label htmlFor="backtest-stock-search" className="sr-only">搜索样本</label>
                <div className="relative">
                  <div className="flex items-center gap-2 rounded-xl border border-[var(--border-default)] bg-white px-3">
                    <Search className="h-4 w-4 text-[var(--text-secondary)]" />
                    <input
                      id="backtest-stock-search"
                      type="text"
                      value={keyword}
                      onChange={(event) => setKeyword(event.target.value)}
                      onKeyDown={onSearchKeyDown}
                      onBlur={() => window.setTimeout(() => setSearchOpen(false), 120)}
                      onFocus={() => keyword.trim() && setSearchOpen(true)}
                      placeholder="输入股票代码或中文名称，支持键盘上下选择与 Enter 确定"
                      autoComplete="off"
                      className="h-11 w-full bg-transparent text-sm outline-none"
                    />
                    {searchLoading ? <Loader2 className="h-4 w-4 animate-spin text-[var(--text-muted)]" /> : null}
                  </div>

                  {/* 搜索结果浮层（不溢出） */}
                  {searchOpen && (searchResults.length || searchNotice) ? (
                    <div
                      role="listbox"
                      aria-label="搜索结果"
                      className="absolute left-0 right-0 z-20 mt-1 max-h-72 overflow-y-auto rounded-xl border border-[var(--border-default)] bg-white p-2 shadow-lg"
                    >
                      {searchNotice ? (
                        <p className="px-3 py-2 text-xs text-[var(--color-warning)]">{searchNotice}</p>
                      ) : null}
                      {searchResults.map((item, index) => (
                        <button
                          key={item.symbol}
                          type="button"
                          role="option"
                          aria-selected={index === activeResultIndex}
                          onMouseDown={(event) => event.preventDefault()}
                          onClick={() => pickSample(item)}
                          className={`flex w-full items-center justify-between rounded-lg px-3 py-2.5 text-left transition ${
                            index === activeResultIndex ? "bg-[var(--color-info-bg)]" : "hover:bg-[var(--bg-surface)]"
                          }`}
                        >
                          <div className="min-w-0">
                            <p className="font-medium text-[var(--text-primary)]">
                              {item.name} <span className="font-mono text-[var(--text-secondary)]">{item.symbol}</span>
                            </p>
                            <p className="text-xs text-[var(--text-secondary)]">
                              {marketLabel(item.market)}
                              {item.industry ? ` · ${item.industry}` : ""}
                              {stockSupportMap.get(item.symbol)?.price_count ? ` · ${stockSupportMap.get(item.symbol)?.price_count} 个交易日` : ""}
                            </p>
                          </div>
                          <span className="shrink-0 text-xs text-primary-600">选择</span>
                        </button>
                      ))}
                    </div>
                  ) : null}
                </div>

                {/* 吜索为空时展示真实候选样本 */}
                {!keyword.trim() && candidateItems.length ? (
                  <div className="mt-4">
                    <p className="text-xs font-medium text-[var(--text-secondary)]">可回测样本（来自样本池接口）</p>
                    <div className="mt-2 grid gap-2 sm:grid-cols-2">
                      {candidateItems.map((item) => (
                        <button
                          key={item.stock_code}
                          type="button"
                          onClick={() => pickSample(item)}
                          className="rounded-xl border border-[var(--border-default)] bg-white px-3 py-2.5 text-left hover:border-primary-300"
                        >
                          <p className="text-sm font-medium text-[var(--text-primary)]">
                            {item.stock_name} <span className="font-mono text-xs text-[var(--text-secondary)]">{item.stock_code}</span>
                          </p>
                          <p className="mt-0.5 text-xs text-[var(--text-muted)]">
                            {item.price_count} 个交易日 · {item.support_level}
                          </p>
                        </button>
                      ))}
                    </div>
                  </div>
                ) : null}

                {loading && !candidateItems.length ? (
                  <div className="mt-4 space-y-2">
                    <SkeletonCard className="h-12" />
                    <SkeletonCard className="h-12" />
                  </div>
                ) : null}
              </div>
            )}
          </section>

          {/* 第二步：策略与区间 */}
          <section aria-labelledby="step-2-title" className="rounded-2xl border border-[var(--border-default)] bg-white p-4 sm:p-5">
            <div className="flex items-center gap-2">
              <span className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-primary-600 text-xs font-semibold text-white">2</span>
              <h2 id="step-2-title" className="text-h3">设置策略与区间</h2>
            </div>

            <div className="mt-4 grid gap-4 sm:grid-cols-2">
              {/* 左列 */}
              <div className="space-y-3">
                <label className="block space-y-1.5">
                  <span className="text-xs font-medium text-[var(--text-secondary)]">市场</span>
                  <select
                    value={params.market}
                    onChange={(event) => updateParam("market", event.target.value)}
                    className="input h-11"
                  >
                    {MARKET_OPTIONS.map((item) => (
                      <option key={item.value} value={item.value}>{item.label}</option>
                    ))}
                  </select>
                </label>

                <label className="block space-y-1.5">
                  <span className="text-xs font-medium text-[var(--text-secondary)]">研究策略</span>
                  <select
                    value={params.strategy}
                    onChange={(event) => updateParam("strategy", event.target.value)}
                    className="input h-11"
                  >
                    {strategies.length ? (
                      strategies.map((item) => (
                        <option key={item.key} value={item.key}>{item.name || item.key}</option>
                      ))
                    ) : (
                      <option value={params.strategy}>{params.strategy}</option>
                    )}
                  </select>
                </label>
                {currentStrategy?.description ? (
                  <p className="text-xs leading-5 text-[var(--text-muted)]">
                    {currentStrategy.name || currentStrategy.key}
                    {currentStrategy.horizon ? ` · ${currentStrategy.horizon}` : ""}
                    ：{sanitizeDisplayText(currentStrategy.description, "以价格趋势与基础行情为核心的研究测算策略。")}
                  </p>
                ) : null}

                <label className="block space-y-1.5">
                  <span className="text-xs font-medium text-[var(--text-secondary)]">调仓频率</span>
                  <select
                    value={params.rebalance}
                    onChange={(event) => updateParam("rebalance", event.target.value)}
                    className="input h-11"
                  >
                    {REBALANCE_OPTIONS.map((item) => (
                      <option key={item.value} value={item.value}>{item.label}</option>
                    ))}
                  </select>
                </label>
              </div>

              {/* 右列 */}
              <div className="space-y-3">
                <label className="block space-y-1.5">
                  <span className="text-xs font-medium text-[var(--text-secondary)]">开始日期</span>
                  <input
                    type="date"
                    value={params.start_date}
                    max={params.end_date || undefined}
                    onChange={(event) => updateParam("start_date", event.target.value)}
                    className="input h-11"
                  />
                </label>

                <label className="block space-y-1.5">
                  <span className="text-xs font-medium text-[var(--text-secondary)]">结束日期</span>
                  <input
                    type="date"
                    value={params.end_date}
                    min={params.start_date || undefined}
                    max={meta?.latest_date || undefined}
                    onChange={(event) => updateParam("end_date", event.target.value)}
                    className="input h-11"
                  />
                </label>

                <label className="block space-y-1.5">
                  <span className="text-xs font-medium text-[var(--text-secondary)]">初始资金</span>
                  <div className="flex items-center gap-2">
                    <input
                      type="text"
                      inputMode="numeric"
                      value={capitalDisplay}
                      onChange={onCapitalChange}
                      placeholder="1,000,000"
                      className="input h-11 flex-1"
                    />
                    <span className="text-xs text-[var(--text-muted)]">元</span>
                  </div>
                </label>
              </div>
            </div>

            {dateError ? (
              <p role="alert" className="mt-3 rounded-xl border border-[var(--color-danger)]/30 bg-[var(--color-danger-bg)] px-3 py-2 text-xs text-[var(--color-danger)]">
                {dateError}
              </p>
            ) : null}

            {/* 高级设置：仅展示后端 meta 真实支持的费率与基准，不创建假参数 */}
            <div className="mt-4">
              <button
                type="button"
                onClick={() => setAdvancedOpen((open) => !open)}
                aria-expanded={advancedOpen}
                className="inline-flex items-center gap-1 text-xs font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              >
                {advancedOpen ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                高级设置（费率与基准）
              </button>
              {advancedOpen ? (
                <div className="mt-2 grid gap-2 rounded-xl border border-[var(--border-light)] bg-[var(--bg-surface)] p-3 text-xs text-[var(--text-secondary)] sm:grid-cols-2">
                  {meta?.fees ? (
                    <>
                      <p>佣金费率：{meta.fees.commission_rate * 1000}‰（最低 {meta.fees.min_commission} 元）</p>
                      <p>印花税率：{meta.fees.stamp_duty_rate * 1000}‰</p>
                      <p>过户费率：{meta.fees.transfer_fee_rate * 10000}‱</p>
                      <p>滑点率：{meta.fees.slippage_rate * 1000}‰</p>
                    </>
                  ) : <p>费率信息暂不可用。</p>}
                  <p className="sm:col-span-2">基准：{sanitizeDisplayText(meta?.assumptions?.benchmark, "选定样本买入持有")}</p>
                </div>
              ) : null}
            </div>
          </section>
        </div>

        {/* 右：准备状态卡，约 35% */}
        <section aria-labelledby="readiness-title" className="lg:sticky lg:top-4 self-start rounded-2xl border border-[var(--border-default)] bg-white p-4 sm:p-5">
          <div className="flex items-center gap-2">
            <span className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-primary-600 text-xs font-semibold text-white">3</span>
            <h2 id="readiness-title" className="text-h3">确认数据状态并运行</h2>
          </div>

          {/* 当前股票必须与左侧一致 */}
          <div className="mt-3 rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-3">
            {selectedSample ? (
              <>
                <p className="text-sm font-semibold text-[var(--text-primary)]">{selectedSample.name}</p>
                <p className="mt-0.5 text-xs text-[var(--text-secondary)]">
                  <span className="font-mono">{selectedSample.symbol}</span> · {marketLabel(selectedSample.market)}
                </p>
              </>
            ) : (
              <p className="text-sm text-[var(--text-secondary)]">尚未选择样本</p>
            )}
          </div>

          {/* 状态展示 */}
          <div className="mt-3" aria-live="polite">
            {readinessLoading || currentStatus === "LOADING" ? (
              <div className="rounded-xl border border-[var(--border-light)] bg-[var(--bg-surface)] p-3">
                <p className="text-sm text-[var(--text-secondary)]">
                  <Loader2 className="inline h-4 w-4 animate-spin align-middle" /> 正在检查数据可用性…
                </p>
              </div>
            ) : readinessError ? (
              <div className="rounded-xl border border-[var(--color-danger)]/30 bg-[var(--color-danger-bg)] p-3">
                <p className="text-sm font-medium text-[var(--color-danger)]">可用性检查失败</p>
                <p className="mt-1 text-xs text-[var(--color-danger)]">{readinessError}</p>
                <button type="button" onClick={() => triggerReadiness(selectedSample, params)} className="btn-ghost mt-2 inline-flex items-center gap-1 text-xs">
                  <RefreshCw className="h-3.5 w-3.5" /> 重试
                </button>
              </div>
            ) : !selectedSample ? (
              <EmptyState message="请先选择样本" description="先在左侧第一步选择回测样本，再查看数据准备状态。" />
            ) : readiness ? (
              <ReadinessCard readiness={readiness} />
            ) : (
              <EmptyState message="暂无准备状态" description="选择样本与区间后将自动检查数据准备状态。" />
            )}
          </div>

          {/* 运行按钮规则 */}
          <div className="mt-4">
            <button
              type="button"
              onClick={() => void runSelectedBacktest()}
              disabled={running || !canRun || !selectedSample || !!dateError}
              aria-describedby={canRun ? undefined : "run-reason"}
              className="btn-primary inline-flex w-full items-center justify-center gap-2"
            >
              {running ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
              {running ? "正在执行回测…" : readiness?.status === "READY" ? "运行回测" : readiness?.status === "PARTIAL" ? "运行基础行情回测" : "暂不满足回测条件"}
            </button>

            {/* 禁用态必须给出具体原因与下一步 */}
            {!selectedSample ? (
              <p id="run-reason" className="mt-2 text-xs text-[var(--text-muted)]">请先在第一步选择回测样本。</p>
            ) : dateError ? (
              <p id="run-reason" className="mt-2 text-xs text-[var(--color-warning)]">{dateError}</p>
            ) : readiness?.status === "NOT_READY" ? (
              <p id="run-reason" className="mt-2 text-xs text-[var(--color-warning)]">
                {readiness.message || "暂不满足回测条件。"}
                {readiness.availableRange.startDate && readiness.availableRange.endDate ? (
                  <button type="button" onClick={useAvailableRange} className="ml-2 inline-flex items-center gap-1 text-primary-600 hover:underline">
                    使用可用日期
                  </button>
                ) : null}
              </p>
            ) : readiness?.status === "PARTIAL" ? (
              <p className="mt-2 text-xs text-[var(--text-muted)]">部分扩展因子暂不可用，本次仅使用基础行情字段。</p>
            ) : readiness?.status === "READY" ? (
              <p className="mt-2 text-xs text-[var(--text-muted)]">数据准备完成，可运行完整因子回测。</p>
            ) : null}

            {/* 一键操作 */}
            {readiness?.status === "NOT_READY" && readiness.availableRange.startDate ? (
              <button type="button" onClick={clearSample} className="btn-ghost mt-2 inline-flex w-full items-center justify-center gap-1 text-xs">
                更换样本
              </button>
            ) : null}
          </div>
        </section>
      </div>

      {/* D. 数据覆盖摘要（紧凑栏，不重复顶部） */}
      <section className="rounded-2xl border border-[var(--border-default)] bg-white p-3 sm:p-4">
        <div className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
          {coverageStats.map((item) => (
            <div key={item.label} className="min-w-0">
              <p className="text-[var(--text-muted)]">{item.label}</p>
              <p className="mt-0.5 font-semibold text-[var(--text-primary)]">{item.value}</p>
            </div>
          ))}
        </div>
        {updatedTime ? (
          <p className="mt-2 text-[11px] text-[var(--text-muted)]">数据批次更新时间：{formatDate(updatedTime)}</p>
        ) : null}
      </section>

      {/* 错误提示 */}
      {error ? (
        <div role="alert" className="rounded-2xl border border-[var(--color-danger)]/30 bg-[var(--color-danger-bg)] p-4 text-sm text-[var(--color-danger)]">
          {error}
        </div>
      ) : null}

      {/* 回测结果：所有数值来自真实接口 */}
      {result && resultSnapshot ? (
        <section className="rounded-2xl border border-[var(--border-default)] bg-white p-4 sm:p-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <h2 className="text-h2">
                {result.stock_name || selectedSample?.name} {result.stock_code ? `(${result.stock_code})` : ""}
              </h2>
              <p className="mt-1 text-xs text-[var(--text-secondary)]">
                区间 {formatDate(resultSnapshot.start)} — {formatDate(resultSnapshot.end)} · 策略 {resultSnapshot.strategy}
              </p>
              <p className="mt-1 text-sm text-[var(--text-secondary)]">
                {sanitizeDisplayText(result.user_visible_message, "研究测算 / 非实盘 / 不代表未来收益。")}
              </p>
            </div>
            <span className="rounded-full border border-[var(--border-default)] bg-[var(--bg-surface)] px-3 py-1 text-xs font-medium text-[var(--text-primary)]">
              {result.mode === "basic" ? "基础行情回测" : "完整因子回测"}
            </span>
          </div>

          <div className="mt-4 grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
            <StatCell label="总收益率" value={formatPercent(result.total_return / 100)} />
            <StatCell label="年化收益率" value={formatPercent(result.annual_return / 100)} />
            <StatCell label="超额收益" value={result.excess_return == null ? null : formatPercent(result.excess_return / 100)} />
            <StatCell label="最大回撤" value={formatPercent((result.max_drawdown || 0) / 100)} />
            <StatCell label="夏普比率" value={result.sharpe_ratio == null ? null : String(result.sharpe_ratio)} />
            <StatCell label="交易次数" value={String(result.total_trades)} />
          </div>

          {result.mode === "basic" ? (
            <div className="mt-4">
              <SimulatedDataNotice
                title="基础行情回测"
                lines={[
                  "仅基于价格买入持有，未运行因子评分调仓，无市场等权基准对照。",
                  "超额收益 / 夏普比率 / 胜率在此模式下无意义，已标记为不可用。",
                  "如需完整因子回测，请选择具备财务或技术指标支撑的样本（如 002415 / 600519）。",
                ]}
                badges={[
                  { label: "买入持有", tone: "simulated" },
                  { label: "无基准对照", tone: "warning" },
                ]}
              />
            </div>
          ) : null}

          {result.support ? (
            <div className="mt-4 grid gap-3 sm:grid-cols-2">
              <div className="rounded-xl border border-[var(--border-light)] bg-[var(--bg-surface)] p-3 text-xs">
                <p className="font-semibold text-[var(--text-primary)]">基础行情回测状态</p>
                <p className="mt-1 text-[var(--text-secondary)]">{result.support.basic_available ? "已满足" : "未满足"}</p>
                <p className="mt-1 text-[var(--text-muted)]">{sanitizeDisplayText(result.support.basic_reason, "当前日期范围内价格样本可用。")}</p>
              </div>
              <div className="rounded-xl border border-[var(--border-light)] bg-[var(--bg-surface)] p-3 text-xs">
                <p className="font-semibold text-[var(--text-primary)]">完整因子回测状态</p>
                <p className="mt-1 text-[var(--text-secondary)]">{result.support.factor_available ? "已满足" : "未满足"}</p>
                <p className="mt-1 text-[var(--text-muted)]">{sanitizeDisplayText(result.support.factor_reason, "已具备财务、技术指标与评分支撑。")}</p>
              </div>
            </div>
          ) : null}

          {/* 净值曲线：策略 vs 基准（基础模式下 benchmark=equity，曲线重合） */}
          {result.equity_curve && result.equity_curve.length > 0 ? (
            <div className="mt-4 rounded-xl border border-[var(--border-light)] bg-white p-3">
              <p className="text-xs font-semibold text-[var(--text-primary)]">净值曲线</p>
              <p className="mt-0.5 text-xs text-[var(--text-muted)]">
                {result.mode === "basic" ? "基础模式无基准对照，策略与基准曲线重合。" : "策略净值 vs 市场等权基准。"}
              </p>
              <EquitySparkline curve={result.equity_curve} mode={result.mode} />
            </div>
          ) : null}

          {/* 月度回报：策略 / 基准 / 超额（基础模式下基准与超额为 null） */}
          {result.monthly_returns && result.monthly_returns.length > 0 ? (
            <div className="mt-4 rounded-xl border border-[var(--border-light)] bg-white p-3">
              <p className="text-xs font-semibold text-[var(--text-primary)]">月度回报</p>
              <div className="mt-2 overflow-x-auto">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="text-left text-[var(--text-muted)]">
                      <th className="pb-1 pr-3 font-medium">月份</th>
                      <th className="pb-1 pr-3 font-medium">策略 (%)</th>
                      <th className="pb-1 pr-3 font-medium">基准 (%)</th>
                      <th className="pb-1 font-medium">超额 (%)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.monthly_returns.map((m) => (
                      <tr key={m.month} className="border-t border-[var(--border-light)]">
                        <td className="py-1 pr-3 text-[var(--text-secondary)]">{m.month}</td>
                        <td className="py-1 pr-3 text-[var(--text-primary)]">{formatPercent((m.strategy_return || 0) / 100)}</td>
                        <td className="py-1 pr-3 text-[var(--text-muted)]">{m.benchmark_return == null ? "—" : formatPercent(m.benchmark_return / 100)}</td>
                        <td className="py-1 text-[var(--text-muted)]">{m.excess_return == null ? "—" : formatPercent(m.excess_return / 100)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}

          {/* 交易明细 */}
          {result.trade_log && result.trade_log.length > 0 ? (
            <div className="mt-4 rounded-xl border border-[var(--border-light)] bg-white p-3">
              <p className="text-xs font-semibold text-[var(--text-primary)]">交易明细</p>
              <div className="mt-2 overflow-x-auto">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="text-left text-[var(--text-muted)]">
                      <th className="pb-1 pr-3 font-medium">日期</th>
                      <th className="pb-1 pr-3 font-medium">操作</th>
                      <th className="pb-1 pr-3 font-medium">代码</th>
                      <th className="pb-1 pr-3 font-medium">价格</th>
                      <th className="pb-1 font-medium">数量</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.trade_log.map((t, i) => (
                      <tr key={i} className="border-t border-[var(--border-light)]">
                        <td className="py-1 pr-3 text-[var(--text-secondary)]">{formatDate(t.date)}</td>
                        <td className="py-1 pr-3 text-[var(--text-primary)]">{sanitizeDisplayText(t.action, "—")}</td>
                        <td className="py-1 pr-3 text-[var(--text-secondary)]">{sanitizeDisplayText(t.symbol, "—")}</td>
                        <td className="py-1 pr-3 text-[var(--text-primary)]">{t.price != null ? formatNumber(t.price) : "—"}</td>
                        <td className="py-1 text-[var(--text-secondary)]">{t.shares != null ? formatNumber(t.shares) : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}
        </section>
      ) : null}
    </PageShell>
  );
}

// ──────────────────────────────────────────────────────────────────
// 子组件
// ──────────────────────────────────────────────────────────────────

function StatCell({ label, value }: { label: string; value: string | null }) {
  // value=null 表示该指标在当前回测模式下不可用（如基础模式无基准对照的超额收益/夏普/胜率）
  // 用灰字"基础模式不可用"明示，避免把占位 0 当真实指标展示
  return (
    <div className="rounded-xl border border-[var(--border-light)] bg-white p-3">
      <p className="text-xs text-[var(--text-muted)]">{label}</p>
      {value == null ? (
        <p className="mt-1 text-sm font-medium text-[var(--text-muted)]">基础模式不可用</p>
      ) : (
        <p className="mt-1 text-lg font-semibold text-[var(--text-primary)]">{value}</p>
      )}
    </div>
  );
}

function ReadinessCard({ readiness }: { readiness: BacktestReadiness }) {
  const tone =
    readiness.status === "READY"
      ? { bg: "var(--color-success-bg)", border: "var(--color-success)", fg: "var(--color-success)" }
      : readiness.status === "PARTIAL"
        ? { bg: "var(--color-warning-bg)", border: "var(--color-warning)", fg: "var(--color-warning)" }
        : { bg: "var(--color-danger-bg)", border: "var(--color-danger)", fg: "var(--color-danger)" };

  const title =
    readiness.status === "READY"
      ? "数据准备完成"
      : readiness.status === "PARTIAL"
        ? "基础回测可用，部分扩展指标缺失"
        : "暂不满足回测条件";

  const Icon = readiness.status === "READY" ? CheckCircle2 : AlertTriangle;

  return (
    <div className={`rounded-xl border p-3`} style={{ background: tone.bg, borderColor: `${tone.border}66` }}>
      <p className="flex items-center gap-2 text-sm font-semibold" style={{ color: tone.fg }}>
        <Icon className="h-4 w-4" />
        {title}
      </p>
      <p className="mt-1 text-xs" style={{ color: tone.fg }}>{readiness.message}</p>

      <div className="mt-3 space-y-1.5 text-xs text-[var(--text-secondary)]">
        <ReadinessRow label="请求区间" value={`${formatDate(readiness.requestedRange.startDate)} — ${formatDate(readiness.requestedRange.endDate)}`} />
        <ReadinessRow
          label="可用区间"
          value={readiness.availableRange.startDate ? `${formatDate(readiness.availableRange.startDate)} — ${formatDate(readiness.availableRange.endDate)}` : "无可用区间"}
        />
        <ReadinessRow
          label="可用交易日 / 策略最低"
          value={`${readiness.availableTradingDays} / ${readiness.requiredTradingDays}`}
        />
        <ReadinessRow label="基础行情" value={readiness.priceBarsAvailable ? "可用" : "缺失"} />
        <ReadinessRow label="完整因子" value={readiness.factorDataAvailable ? "可用" : "暂不可用"} />
        <ReadinessRow label="缺失字段" value={describeMissing(readiness.missingFields)} />
        <ReadinessRow label="原因" value={describeReasons(readiness.reasonCodes) || "无"} />
      </div>

      {readiness.status === "NOT_READY" ? (
        <p className="mt-3 text-xs text-[var(--text-secondary)]">
          建议：缩短回测区间，或更换数据覆盖更完整的样本。
        </p>
      ) : null}
    </div>
  );
}

function ReadinessRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline gap-2">
      <span className="shrink-0 text-[var(--text-muted)]">{label}</span>
      <span className="min-w-0 break-words text-[var(--text-primary)]">{value}</span>
    </div>
  );
}

// 净值曲线 SVG sparkline：策略蓝线 + 基准灰线（基础模式重合）
function EquitySparkline({
  curve,
  mode,
}: {
  curve: Array<{ date: string; equity: number; benchmark: number }>;
  mode?: string;
}) {
  if (curve.length < 2) {
    return <p className="mt-2 text-xs text-[var(--text-muted)]">数据点不足，无法绘制曲线。</p>;
  }
  const width = 600;
  const height = 160;
  const padding = 8;
  const vals = curve.flatMap((p) => [p.equity, p.benchmark]);
  const min = Math.min(...vals);
  const max = Math.max(...vals);
  const range = max - min || 1;
  const xStep = (width - padding * 2) / (curve.length - 1);
  const toY = (v: number) => padding + (height - padding * 2) * (1 - (v - min) / range);
  const toX = (i: number) => padding + i * xStep;
  const strategyPath = curve.map((p, i) => `${i === 0 ? "M" : "L"}${toX(i)},${toY(p.equity)}`).join(" ");
  const benchmarkPath = curve.map((p, i) => `${i === 0 ? "M" : "L"}${toX(i)},${toY(p.benchmark)}`).join(" ");
  const basic = mode === "basic";
  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      className="mt-2 w-full"
      role="img"
      aria-label="净值曲线"
    >
      {/* 基准线：基础模式下与策略重合，用浅灰虚线提示 */}
      <path d={benchmarkPath} fill="none" stroke="#9ca3af" strokeWidth={1.5} strokeDasharray={basic ? "4 2" : "none"} />
      {/* 策略线 */}
      <path d={strategyPath} fill="none" stroke="#2563eb" strokeWidth={2} />
      {/* 起点/终点标记 */}
      <circle cx={toX(0)} cy={toY(curve[0].equity)} r={3} fill="#2563eb" />
      <circle cx={toX(curve.length - 1)} cy={toY(curve[curve.length - 1].equity)} r={3} fill="#2563eb" />
      {/* 图例 */}
      <g transform={`translate(${padding}, ${height - padding + 4})`}>
        <line x1={0} y1={0} x2={16} y2={0} stroke="#2563eb" strokeWidth={2} />
        <text x={20} y={3} fontSize={10} fill="#374151">策略</text>
        {!basic ? (
          <>
            <line x1={60} y1={0} x2={76} y2={0} stroke="#9ca3af" strokeWidth={1.5} />
            <text x={80} y={3} fontSize={10} fill="#6b7280">基准</text>
          </>
        ) : null}
      </g>
    </svg>
  );
}
