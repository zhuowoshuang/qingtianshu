import type {
  WatchStockItem,
  WeeklyTopGainerItem,
  SectorRankItem,
  DataSourceStatus,
  StockDetailResponse,
  MarketBriefResponse,
  ExplainResponse,
  SourceStatus,
  LibraryItem,
} from "@/types/freeStock";
import { safeGetItem } from "@/lib/safeStorage";

const BASE = "/api/free-stocks";
const DEFAULT_TIMEOUT_MS = 30000;

/** 超时错误（区别于网络错误） */
class TimeoutError extends Error {
  constructor(message = "请求超时，请稍后重试") {
    super(message);
    this.name = "TimeoutError";
  }
}

/**
 * 通用 fetch 封装：
 * - 默认 30s 超时（AbortController）
 * - 超时抛 TimeoutError，message 为中文“请求超时，请稍后重试”
 * - 非 2xx 抛 Error
 */
async function fetchJson<T>(
  url: string,
  options: { method?: "GET" | "POST"; body?: unknown; timeoutMs?: number } = {}
): Promise<T> {
  const { method = "GET", body, timeoutMs = DEFAULT_TIMEOUT_MS } = options;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const token = typeof window !== "undefined" ? safeGetItem(window.localStorage, "token") : null;
    const init: RequestInit = {
      method,
      signal: controller.signal,
      headers: {
        ...(method === "POST" ? { "Content-Type": "application/json" } : {}),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
    };
    if (body !== undefined) {
      init.body = JSON.stringify(body);
    }
    const res = await fetch(url, init);
    if (!res.ok) {
      throw new Error(`请求失败: ${res.status}`);
    }
    return (await res.json()) as T;
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") {
      throw new TimeoutError();
    }
    // AbortController 超时后 fetch 抛 AbortError（非 DOMException 时也归为超时）
    if (e instanceof Error && e.name === "AbortError") {
      throw new TimeoutError();
    }
    throw e;
  } finally {
    clearTimeout(timer);
  }
}

export function getWatchlist() {
  return fetchJson<{ items: WatchStockItem[]; count: number; sourceStatus: SourceStatus }>(
    `${BASE}/watchlist`
  );
}

export function getWeeklyTopGainers(window = "5d", limit = 3) {
  return fetchJson<{
    items: WeeklyTopGainerItem[];
    window: string;
    scope: string;
    sourceStatus: SourceStatus;
  }>(`${BASE}/top-gainers?window=${window}&limit=${limit}`);
}

export function getFreeStockDetail(code: string) {
  return fetchJson<StockDetailResponse>(`${BASE}/stock/${code}`);
}

export function getSectorRank() {
  return fetchJson<{ items: SectorRankItem[]; count: number; sourceStatus: SourceStatus }>(
    `${BASE}/market/sectors`
  );
}

export function getDataSourceStatus(forceCheck = false) {
  return fetchJson<DataSourceStatus>(`${BASE}/data-source/status${forceCheck ? "?forceCheck=true" : ""}`);
}

export function getFreeStockLibrary() {
  return fetchJson<{
    items: LibraryItem[];
    source: string;
    universeType: string;
    candidateCount: number;
    updatedAt: string;
    errors: Array<{ code: string; error: string }> | null;
    disclaimer: string;
    generatedFromCache: boolean;
    liveFetchCount: number;
    cacheHitCount: number;
  }>(`${BASE}/library`);
}

export function getMarketBrief() {
  return fetchJson<MarketBriefResponse>(`${BASE}/dashboard/market-brief`);
}

/** POST /stock/{code}/explain — 后端为 POST，前端必须用 POST，否则 405 */
export function explainStock(code: string) {
  return fetchJson<ExplainResponse>(`${BASE}/stock/${code}/explain`, {
    method: "POST",
    body: {},
  });
}
