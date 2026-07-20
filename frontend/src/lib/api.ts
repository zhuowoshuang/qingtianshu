/**
 * API 请求封装
 * 所有后端接口集中管理，方便后续维护
 */
import type {
  DashboardData,
  DashboardAvailableDates,
  StockSearchResult,
  StockDetail,
  SignalListResponse,
  StockLibraryResponse,
  StockLatestScore,
  ResearchReportItem,
  BacktestResult,
  BacktestTaskResponse,
  SimulateHolding,
  SimulateResult,
  PoolResponse,
  StrategyPoolResponse,
  ReportListResponse,
  ReportItem,
  AdminStats,
  AdminTableInfo,
  AdminTableData,
  StockCount,
  ApiMessage,
  ApiConfigItem,
  UserQuotaItem,
  ApiLogResponse,
  ApiStatsResponse,
  AdminStockResponse,
  AdminScoreResponse,
  AdminSignalResponse,
  AdminUserItem,
  FetchStockResult,
  AdminTableDataResponse,
  RuntimeInfo,
  BacktestMeta,
  BacktestReadiness,
  OperationLogItem,
  AvailableBacktestStockResponse,
  ScoreDiagnosticsResponse,
  DashboardCockpitResponse,
  DashboardFourBoardsResponse,
  CandidateBatchResponse,
  CandidateBacktestSummary,
  StrategyValidationReplay,
  StrategyValidationReplayOption,
  StrategyValidationSummary,
} from "@/types";
import { safeGetItem, safeRemoveItem, safeSetItem } from "@/lib/safeStorage";

const API_BASE = "/api";
const DIRECT_API_BASE =   `${process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000"}/api`;
export const AUTH_NOTICE_KEY = "auth-notice";

export type ApiErrorCode = "AUTH_EXPIRED" | "FORBIDDEN" | "NETWORK" | "TIMEOUT" | "HTTP_ERROR";

export class ApiRequestError extends Error {
  status?: number;
  code: ApiErrorCode;

  constructor(message: string, options: { status?: number; code: ApiErrorCode }) {
    super(message);
    this.name = "ApiRequestError";
    this.status = options.status;
    this.code = options.code;
  }
}

export function setAuthNotice(notice: "expired" | "logged_out" | "unauthorized") {
  if (typeof window === "undefined") return;
  safeSetItem(window.sessionStorage, AUTH_NOTICE_KEY, notice);
}

export function getAuthNotice() {
  if (typeof window === "undefined") return null;
  return safeGetItem(window.sessionStorage, AUTH_NOTICE_KEY);
}

export function clearAuthNotice() {
  if (typeof window === "undefined") return;
  safeRemoveItem(window.sessionStorage, AUTH_NOTICE_KEY);
}

export function clearClientSession(notice: "expired" | "logged_out" | "unauthorized" = "expired") {
  if (typeof window === "undefined") return;
  safeRemoveItem(window.localStorage, "token");
  safeRemoveItem(window.localStorage, "user");
  safeRemoveItem(window.sessionStorage, "token");
  safeRemoveItem(window.sessionStorage, "user");
  setAuthNotice(notice);
  window.dispatchEvent(new Event("auth:logout"));
}

export function isApiRequestError(error: unknown): error is ApiRequestError {
  return error instanceof ApiRequestError;
}

export function isAuthExpiredError(error: unknown) {
  return isApiRequestError(error) && error.code === "AUTH_EXPIRED";
}

export function isForbiddenError(error: unknown) {
  return isApiRequestError(error) && error.code === "FORBIDDEN";
}

export function isNetworkError(error: unknown) {
  return isApiRequestError(error) && error.code === "NETWORK";
}

export function isTimeoutError(error: unknown) {
  return isApiRequestError(error) && error.code === "TIMEOUT";
}

function mapApiError(status: number, statusText: string, detail: string): string {
  if (detail) return detail;
  if (status === 400) return "请求参数无效，请检查后重试。";
  if (status === 401) return "登录已过期，请重新登录后查看真实数据。";
  if (status === 403) return "当前账号无权访问此页面。";
  if (status === 404) return "请求的内容不存在或尚未接通。";
  if (status === 408) return "请求超时，请稍后重试。";
  if (status === 429) return "请求过于频繁，请稍后再试。";
  if (status >= 500) return "后端服务暂不可用，请确认本地后端已启动。";
  return `接口请求失败（${status} ${statusText}）`;
}

function normalizeErrorDetail(body: any): string {
  const detail = body?.detail ?? body?.message ?? "";
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((item) => item?.msg || item?.message || JSON.stringify(item)).join("；");
  }
  if (detail && typeof detail === "object") return detail.msg || detail.message || JSON.stringify(detail);
  return "";
}

type FetchApiOptions = RequestInit & {
  timeoutMs?: number;
  timeoutErrorMessage?: string;
  useDirectBase?: boolean;
};

function buildApiUrl(path: string, useDirectBase?: boolean): string {
  const base = useDirectBase ? DIRECT_API_BASE : API_BASE;
  return `${base}${path}`;
}

export async function fetchAPI<T>(path: string, options?: FetchApiOptions): Promise<T> {
  const token = typeof window !== "undefined" ? safeGetItem(window.localStorage, "token") : null;
  const { timeoutMs, timeoutErrorMessage, useDirectBase, ...fetchOptions } = options || {};
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...((fetchOptions.headers as Record<string, string>) || {}),
  };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), timeoutMs || 15000);
  try {
    const res = await fetch(buildApiUrl(path, useDirectBase), {
      ...fetchOptions,
      credentials: useDirectBase ? "include" : "same-origin",
      headers,
      signal: controller.signal,
    });
    if (!res.ok) {
      let detail = "";
      try {
        const body = await res.json();
        detail = normalizeErrorDetail(body);
      } catch {
        detail = "";
      }
      const message = mapApiError(res.status, res.statusText, detail);
      if (res.status === 401) {
        clearClientSession("expired");
        throw new ApiRequestError(message, { status: 401, code: "AUTH_EXPIRED" });
      }
      if (res.status === 403) {
        throw new ApiRequestError(message, { status: 403, code: "FORBIDDEN" });
      }
      throw new ApiRequestError(message, { status: res.status, code: "HTTP_ERROR" });
    }
    const data = await res.json();
    const method = (fetchOptions.method || "GET").toUpperCase();
    if (typeof window !== "undefined" && !["GET", "HEAD", "OPTIONS"].includes(method) && typeof BroadcastChannel !== "undefined") {
      const channel = new BroadcastChannel("qs-resource-changed");
      channel.postMessage({ path, method, changedAt: new Date().toISOString() });
      channel.close();
    }
    return data as T;
  } catch (error: any) {
    if (error?.name === "AbortError") {
      throw new ApiRequestError(timeoutErrorMessage || "请求超时，请检查后端服务状态。", {
        code: "TIMEOUT",
      });
    }
    if (error instanceof ApiRequestError) throw error;
    if (error instanceof TypeError) {
      throw new ApiRequestError("后端服务暂不可用，请确认本地后端已启动。", {
        code: "NETWORK",
      });
    }
    throw error;
  } finally {
    clearTimeout(timeout);
  }
}

async function readDownloadError(res: Response, fallback: string): Promise<string> {
  const contentType = res.headers.get("content-type") || "";
  try {
    if (contentType.includes("application/json")) {
      const body = await res.json();
      const detail = normalizeErrorDetail(body);
      return detail || fallback;
    }
    const text = await res.text();
    return text || fallback;
  } catch {
    return fallback;
  }
}

export const getDashboard = (date?: string, includeDemo?: boolean, refresh?: boolean) => {
  const searchParams = new URLSearchParams();
  if (date) searchParams.set("date", date);
  if (includeDemo) searchParams.set("include_demo", "true");
  if (refresh) searchParams.set("refresh", "true");
  const suffix = searchParams.toString() ? `?${searchParams.toString()}` : "";
  return fetchAPI<DashboardData>(`/dashboard${suffix}`, { timeoutMs: 60000 });
};

export const getDashboardAvailableDates = (includeDemo?: boolean) =>
  fetchAPI<DashboardAvailableDates>(`/dashboard/available-dates${includeDemo ? "?include_demo=true" : ""}`);

export const getDashboardCockpit = () =>
  fetchAPI<DashboardCockpitResponse>("/dashboard/cockpit", { timeoutMs: 30000 });

export const getDashboardFourBoards = (refresh?: boolean) =>
  fetchAPI<DashboardFourBoardsResponse>(`/dashboard/four-boards${refresh ? "?refresh=true" : ""}`, {
    timeoutMs: 30000,
  });

// ==================== 股票 ====================

export const searchStocks = async (keyword: string, market?: string) => {
  const searchParams = new URLSearchParams();
  searchParams.set("keyword", keyword);
  if (market) searchParams.set("market", market);
  const items = await fetchAPI<StockSearchResult[]>(`/stocks/search?${searchParams.toString()}`);
  return items.map((item) => ({
    ...item,
    source: item.source || "database",
    dataStatus: item.dataStatus || "OK",
    networkStatus: item.networkStatus || "READY",
    mode: item.mode || "live",
    missingFields: item.missingFields || [],
    errorMessage: item.errorMessage || null,
  }));
};

export const syncStocks = (market: string = "ALL") =>
  fetchAPI<{ status: string; message: string; added: number; updated: number; total: number }>(`/stocks/sync?market=${market}`, {
    method: "POST",
  });

export const getStockCount = () =>
  fetchAPI<StockCount>("/stocks/count");

export const getStockDetail = (symbol: string) =>
  fetchAPI<StockDetail>(`/stocks/${symbol}`);

export const getAvailableBacktestStocks = (market: string = "A_SHARE", limit: number = 12) =>
  fetchAPI<AvailableBacktestStockResponse>(`/stocks/available-for-backtest?market=${encodeURIComponent(market)}&limit=${limit}`);

/** 快速预设：返回前10只评分最高的股票，仅数据库查询，秒级响应 */
export const getStockPresets = () =>
  fetchAPI<StockLibraryResponse>("/stocks/presets");

export const getStockLibrary = (params: {
  market?: string;
  rating?: string;
  keyword?: string;
  min_score?: number;
  max_score?: number;
  sort?: string;
  batch_date?: string;
  include_demo?: boolean;
  page?: number;
  page_size?: number;
} = {}) => {
  const searchParams = new URLSearchParams();
  Object.entries(params).forEach(([key, val]) => {
    if (val !== undefined && val !== null && val !== "") searchParams.set(key, String(val));
  });
  return fetchAPI<StockLibraryResponse>(`/stocks?${searchParams.toString()}`);
};

export const getStockLatestScore = (symbol: string) =>
  fetchAPI<StockLatestScore>(`/stocks/${encodeURIComponent(symbol)}/latest-score`);

export const getScoreDiagnostics = (scoreDate?: string) =>
  fetchAPI<ScoreDiagnosticsResponse>(`/stocks/diagnostics${scoreDate ? `?score_date=${encodeURIComponent(scoreDate)}` : ""}`);

// ==================== 信号 ====================

export const getSignals = (params: {
  market?: string;
  signal_type?: string;
  min_score?: number;
  signal_date?: string;
  section?: string;
  sort?: string;
  include_demo?: boolean;
  page?: number;
  page_size?: number;
} = {}) => {
  const searchParams = new URLSearchParams();
  Object.entries(params).forEach(([key, val]) => {
    if (val !== undefined && val !== null && val !== "") searchParams.set(key, String(val));
  });
  return fetchAPI<SignalListResponse>(`/signals?${searchParams.toString()}`);
};

// ==================== 股票池 ====================

export const getStockPool = (type: string, includeDemo?: boolean) =>
  fetchAPI<PoolResponse>(`/pools?type=${encodeURIComponent(type)}${includeDemo ? "&include_demo=true" : ""}`);

// ==================== 策略股票池（真实接口驱动）====================

export const getStrategyPools = (schemeLimit?: number) =>
  fetchAPI<StrategyPoolResponse>(
    `/strategy-pools${schemeLimit ? `?scheme_limit=${schemeLimit}` : ""}`,
  );

// ==================== 报告 ====================

export const getReports = (params: {
  report_type?: string;
  category?: "daily_candidate" | "stock_research" | "strategy_validation";
  status?: string;
  keyword?: string;
  start_date?: string;
  end_date?: string;
  archived?: boolean;
  page?: number;
  page_size?: number;
} = {}) => {
  const searchParams = new URLSearchParams();
  Object.entries(params).forEach(([key, val]) => {
    if (val !== undefined && val !== null) searchParams.set(key, String(val));
  });
  return fetchAPI<ReportListResponse>(`/reports?${searchParams.toString()}`);
};

export const getReport = (id: number) => fetchAPI<ReportItem & { content_markdown: string; content_json: unknown }>(`/reports/${id}`);
export const archiveReport = (id: number) => fetchAPI<{ id: number; status: "archived"; archived_at: string | null }>(`/reports/${id}`, { method: "DELETE" });
export const restoreReport = (id: number) => fetchAPI<{ id: number; status: "active"; archived_at: null; duplicate: boolean }>(`/reports/${id}/restore`, { method: "POST" });

export const getResearchReports = (params: { symbol?: string; page?: number; page_size?: number; refresh?: boolean } = {}) => {
  const searchParams = new URLSearchParams();
  Object.entries(params).forEach(([key, val]) => {
    if (val !== undefined && val !== null) searchParams.set(key, String(val));
  });
  return fetchAPI<{ total: number; reports: ResearchReportItem[] }>(`/reports/research?${searchParams.toString()}`);
};

export const generateReport = (params: { report_type: string; stock_symbol?: string; style?: string }) =>
  fetchAPI<ApiMessage>(`/reports/generate?report_type=${params.report_type}${params.stock_symbol ? `&stock_symbol=${params.stock_symbol}` : ""}${params.style ? `&style=${params.style}` : ""}`, {
    method: "POST",
    timeoutMs: 120000,
    timeoutErrorMessage: "报告生成超时，请检查后端服务状态后重试。",
  });

export const generateStyleReport = (style: string) =>
  fetchAPI<ApiMessage>(`/reports/generate-style?style=${style}`, {
    method: "POST",
    timeoutMs: 120000,
    timeoutErrorMessage: "风格研究报告生成超时，请稍后重试。",
  });

export const downloadReportPdf = async (reportId: number, filename: string) => {
  const token = typeof window !== "undefined" ? safeGetItem(window.localStorage, "token") : null;
  const headers: Record<string, string> = {};
  if (token) headers["Authorization"] = `Bearer ${token}`;

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 120000);  // 2 分钟超时
  try {
    const res = await fetch(`/api/reports/${reportId}/pdf`, { headers, signal: controller.signal });
    if (!res.ok) {
      if (res.status === 401) {
        clearClientSession("expired");
        throw new ApiRequestError("登录已过期，请重新登录后下载 PDF 报告。", { status: 401, code: "AUTH_EXPIRED" });
      }
      throw new Error(await readDownloadError(res, `PDF 下载失败（HTTP ${res.status}），请稍后重试`));
    }

    const blob = await res.blob();
    if (blob.size < 100) {
      throw new Error("PDF 内容为空");
    }
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    window.URL.revokeObjectURL(url);
    document.body.removeChild(a);
  } catch (e: any) {
    if (e.name === "AbortError") throw new Error("PDF生成超时，请稍后重试");
    throw e;
  } finally {
    clearTimeout(timeout);
  }
};

export const downloadReportPng = async (reportId: number, filename: string) => {
  const token = typeof window !== "undefined" ? safeGetItem(window.localStorage, "token") : null;
  const headers: Record<string, string> = {};
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const res = await fetch(`/api/reports/${reportId}/png`, { headers });
  if (!res.ok) {
    if (res.status === 401) {
      clearClientSession("expired");
      throw new ApiRequestError("登录已过期，请重新登录后下载 PNG 摘要图。", { status: 401, code: "AUTH_EXPIRED" });
    }
    throw new Error(await readDownloadError(res, "PNG 摘要图生成失败，请稍后重试"));
  }
  const blob = await res.blob();
  if (blob.size < 100) throw new Error("PNG 摘要图内容为空");
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  window.URL.revokeObjectURL(url);
  document.body.removeChild(a);
};

// ==================== 回测 ====================

export const runBacktest = (params: {
  strategy?: string;
  strategy_id?: string;
  stock_symbol?: string;
  stock_code?: string;
  stock_name?: string;
  market?: string;
  start_date?: string;
  end_date?: string;
  rebalance?: string;
  rebalance_frequency?: string;
  initial_capital?: number;
}) =>
  fetchAPI<BacktestResult | BacktestTaskResponse>("/backtest/run", {
    method: "POST",
    body: JSON.stringify(params),
    timeoutMs: 120000,
    timeoutErrorMessage: "回测请求超时，请检查后端服务状态后重试。",
  });

export const getBacktestTask = (taskId: string) =>
  fetchAPI<BacktestTaskResponse>(`/backtest/tasks/${encodeURIComponent(taskId)}`, { timeoutMs: 10000 });

export const cancelBacktestTask = (taskId: string) =>
  fetchAPI<BacktestTaskResponse>(`/backtest/tasks/${encodeURIComponent(taskId)}/cancel`, {
    method: "POST",
    timeoutMs: 10000,
  });

export async function waitForBacktestTask(taskId: string, maxWaitMs: number = 600000): Promise<BacktestResult> {
  const started = Date.now();
  while (Date.now() - started < maxWaitMs) {
    const task = await getBacktestTask(taskId);
    if (task.status === "completed" && task.result) return task.result;
    if (task.status === "failed") throw new Error(task.error || "回测任务执行失败");
    if (task.status === "cancelled") throw new Error("回测任务已取消");
    if (task.status === "expired") throw new Error("回测任务已过期，请重新提交");
    await new Promise((resolve) => window.setTimeout(resolve, 1500));
  }
  throw new Error("回测任务等待超时，任务仍可能在后台运行，请稍后在历史记录中查看");
}

export const simulatePortfolio = (holdings: SimulateHolding[]) =>
  fetchAPI<SimulateResult>("/backtest/simulate", {
    method: "POST",
    body: JSON.stringify({ holdings }),
    timeoutMs: 120000,
    timeoutErrorMessage: "组合模拟请求超时，请检查后端服务状态后重试。",
  });

export const getBacktestMeta = (market: string = "A_SHARE") =>
  fetchAPI<BacktestMeta>(`/backtest/meta?market=${market}`, {
    timeoutMs: 10000,
  });

// ==================== 设置 ====================

export const getSettings = () => fetchAPI<Record<string, { value: string; description: string }>>("/settings");

export const getNotificationConfig = () => fetchAPI<Record<string, string>>("/settings/notification");

export const getRuntimeInfo = () => fetchAPI<RuntimeInfo>("/settings/runtime-info");

export const updateNotificationConfig = (config: {
  email_smtp_host?: string;
  email_smtp_port?: string;
  email_sender?: string;
  email_password?: string;
  email_recipient?: string;
  feishu_webhook?: string;
  feishu_enabled?: string;
}) =>
  fetchAPI<{ status: string; message: string }>("/settings/notification", {
    method: "POST",
    body: JSON.stringify(config),
  });

export const testNotification = (type: "email" | "feishu") =>
  fetchAPI<{ status: string; message: string }>(`/settings/test-notification?type=${type}`, {
    method: "POST",
  });

export const saveSetting = (key: string, value: string) =>
  fetchAPI<{ status: string }>("/settings/save", {
    method: "POST",
    body: JSON.stringify({ key, value }),
  });

export const changeMyPassword = (currentPassword: string, newPassword: string) =>
  fetchAPI<{ status: string; message: string }>("/auth/change-password", {
    method: "POST",
    body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
  });

// ==================== 管理 ====================

export const getAdminStats = () =>
  fetchAPI<AdminStats>("/admin/stats");

export const getAdminSystemStatus = () =>
  fetchAPI<RuntimeInfo>("/admin/system-status");

export const getAdminScoreDiagnostics = (scoreDate?: string) =>
  fetchAPI<ScoreDiagnosticsResponse>(`/admin/score-diagnostics${scoreDate ? `?score_date=${encodeURIComponent(scoreDate)}` : ""}`);

export const getAdminUsers = () =>
  fetchAPI<AdminUserItem[]>("/admin/users");

export const createAdminUser = (data: { user_id: string; phone: string; password: string; display_name?: string; role?: string }) =>
  fetchAPI<{ id: number; user_id: string; phone: string; display_name: string; role: string; status: string }>("/admin/users", {
    method: "POST",
    body: JSON.stringify(data),
  });

export const exportAdminUsersExcel = async () => {
  const token = typeof window !== "undefined" ? safeGetItem(window.localStorage, "token") : null;
  const headers: Record<string, string> = {};
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const res = await fetch("/api/admin/users/export", { headers });
  if (!res.ok) throw new Error("Excel 导出失败，请稍后重试。");
  const blob = await res.blob();
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "用户运营统计.xlsx";
  document.body.appendChild(a);
  a.click();
  window.URL.revokeObjectURL(url);
  document.body.removeChild(a);
};

export const resetAdminUserPassword = (id: number, password: string) =>
  fetchAPI<{ status: string; message: string }>(`/admin/users/${id}/reset-password`, {
    method: "POST",
    body: JSON.stringify({ password }),
  });

export const updateAdminUser = (id: number, data: { role?: string; is_active?: boolean }) =>
  fetchAPI<{ status: string; message: string }>(`/admin/users/${id}`, {
    method: "PUT",
    body: JSON.stringify(data),
  });

export const disableAdminUser = (id: number) =>
  fetchAPI<{ status: string; message: string }>(`/admin/users/${id}`, {
    method: "DELETE",
  });

export const getAdminTables = () =>
  fetchAPI<AdminTableInfo[]>("/admin/tables");

export const getAdminTableData = (tableName: string, page: number = 1, pageSize: number = 50) =>
  fetchAPI<AdminTableDataResponse>(`/admin/tables/${tableName}?page=${page}&page_size=${pageSize}`);

// ==================== API管理 ====================

export const getApiConfigs = () =>
  fetchAPI<ApiConfigItem[]>("/admin/api-configs");

export const saveApiConfig = (config: Partial<ApiConfigItem>) =>
  fetchAPI<{ status: string; message: string; id: number }>("/admin/api-configs", { method: "POST", body: JSON.stringify(config) });

export const deleteApiConfig = (id: number) =>
  fetchAPI<{ status: string; message: string }>(`/admin/api-configs/${id}`, { method: "DELETE" });

export const testApiConfig = (id: number) =>
  fetchAPI<{ status: string; message: string }>(`/admin/api-configs/${id}/check`, { method: "POST" });

export const getUserQuotas = () =>
  fetchAPI<UserQuotaItem[]>("/admin/user-quotas");

export const updateUserQuota = (userId: number, quota: Partial<UserQuotaItem>) =>
  fetchAPI<{ status: string; message: string }>(`/admin/user-quotas/${userId}`, { method: "PUT", body: JSON.stringify(quota) });

export const getApiLogs = (params: { page?: number; page_size?: number; user_id?: number; provider?: string } = {}) => {
  const searchParams = new URLSearchParams();
  Object.entries(params).forEach(([key, val]) => {
    if (val !== undefined && val !== null) searchParams.set(key, String(val));
  });
  return fetchAPI<ApiLogResponse>(`/admin/api-logs?${searchParams.toString()}`);
};

export const getApiStats = () =>
  fetchAPI<ApiStatsResponse>("/admin/api-stats");

export const getOperationLogs = (limit: number = 30) =>
  fetchAPI<{ items: OperationLogItem[] }>(`/admin/operation-logs?limit=${limit}`);

export const getOperationLogSummary = () =>
  fetchAPI<Record<string, any>>("/admin/operation-logs/summary");

export const getAdminUsageRankings = () =>
  fetchAPI<Record<string, any[]>>("/admin/usage-rankings");

export const getAuditLogs = (params: { range?: string; user_keyword?: string; action?: string; status?: string; start_date?: string; end_date?: string; page?: number; page_size?: number } = {}) => {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([key, val]) => { if (val !== undefined && val !== null && val !== "") sp.set(key, String(val)); });
  return fetchAPI<{ total: number; page: number; page_size: number; items: any[] }>(`/admin/audit-logs?${sp.toString()}`);
};

export const exportAuditLogsExcel = async (params: { range?: string; user_keyword?: string; action?: string; status?: string; start_date?: string; end_date?: string } = {}) => {
  const token = typeof window !== "undefined" ? safeGetItem(window.localStorage, "token") : null;
  const headers: Record<string, string> = {};
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([key, val]) => { if (val !== undefined && val !== null && val !== "") sp.set(key, String(val)); });
  const res = await fetch(`/api/admin/audit-logs/export?${sp.toString()}`, { headers });
  if (!res.ok) throw new Error("审计日志 Excel 导出失败，请稍后重试。");
  const blob = await res.blob();
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "审计日志.xlsx";
  document.body.appendChild(a);
  a.click();
  window.URL.revokeObjectURL(url);
  document.body.removeChild(a);
};

export const getProfile = () => fetchAPI<Record<string, any>>("/profile");
export const getMyUsage = () => fetchAPI<Record<string, any>>("/profile/usage");
export const getMyApiConfigs = () => fetchAPI<any[]>("/profile/api-configs");
export const createMyApiConfig = (data: Record<string, any>) => fetchAPI<any>("/profile/api-configs", { method: "POST", body: JSON.stringify(data) });
export const updateMyApiConfig = (id: number, data: Record<string, any>) => fetchAPI<any>(`/profile/api-configs/${id}`, { method: "PUT", body: JSON.stringify(data) });
export const deleteMyApiConfig = (id: number) => fetchAPI<{ status: string }>(`/profile/api-configs/${id}`, { method: "DELETE" });
export const testMyApiConfig = (id: number) => fetchAPI<{ status: string; message: string }>(`/profile/api-configs/${id}/test`, { method: "POST" });
export const getMyReports = () => fetchAPI<any[]>("/profile/reports");
export const getMyBacktests = () => fetchAPI<any[]>("/profile/backtests");
export const getMyWatchlist = () => fetchAPI<any[]>("/profile/watchlist");
export const createMyWatchlistItem = (data: Record<string, any>) => fetchAPI<any>("/profile/watchlist", { method: "POST", body: JSON.stringify(data) });
export const refreshMyWatchlistItem = (id: number) => fetchAPI<any>(`/profile/watchlist/${id}/refresh`, { method: "POST" });
export const getMyWatchlistSnapshot = (id: number) => fetchAPI<any>(`/profile/watchlist/${id}/snapshot`);
export const deleteMyWatchlistItem = (id: number) => fetchAPI<{ status: string; message: string }>(`/profile/watchlist/${id}`, { method: "DELETE" });
export const getBacktestStrategies = () => fetchAPI<{ items: any[] }>("/backtest/strategies");

export const getBacktestReadiness = (params: {
  stock_code: string;
  market?: string;
  strategy?: string;
  start_date: string;
  end_date: string;
}) => {
  const searchParams = new URLSearchParams();
  searchParams.set("stock_code", params.stock_code);
  if (params.market) searchParams.set("market", params.market);
  if (params.strategy) searchParams.set("strategy", params.strategy);
  searchParams.set("start_date", params.start_date);
  searchParams.set("end_date", params.end_date);
  return fetchAPI<BacktestReadiness>(`/backtest/readiness?${searchParams.toString()}`, {
    timeoutMs: 10000,
  });
};

export const getCandidateBatch = (params: { research_date?: string; portfolio_mode?: "concentrated" | "diversified" } = {}) => {
  const sp = new URLSearchParams();
  if (params.research_date) sp.set("research_date", params.research_date);
  if (params.portfolio_mode) sp.set("portfolio_mode", params.portfolio_mode);
  return fetchAPI<CandidateBatchResponse>(`/candidates/today?${sp.toString()}`, { timeoutMs: 60000 });
};

export const getCandidateReplay = (researchDate: string, portfolioMode: "concentrated" | "diversified" = "concentrated") =>
  fetchAPI<CandidateBatchResponse>(`/candidates/replay?research_date=${encodeURIComponent(researchDate)}&portfolio_mode=${portfolioMode}`, { timeoutMs: 60000 });

export const createCandidateReport = (batchId: number) =>
  fetchAPI<{ report_id: number; title: string; report_type: string; data_status: string }>(`/candidates/${batchId}/report`, { method: "POST" });

export const createCandidateItemReport = (itemId: number) =>
  fetchAPI<{ report_id: number; title: string; report_type: string; data_status: string }>(`/candidates/items/${itemId}/report`, { method: "POST" });

export const getCandidateBacktestSummary = () =>
  fetchAPI<CandidateBacktestSummary>("/candidates/backtest-summary", { timeoutMs: 30000 });

export const createCandidateBacktestReport = () =>
  fetchAPI<{ report_id: number; title: string; report_type: string; data_status: string }>("/candidates/backtest-summary/report", { method: "POST" });

export const getStrategyValidationSummary = (params: { portfolio_mode?: "concentrated" | "diversified"; start_date?: string; end_date?: string } = {}) => {
  const search = new URLSearchParams();
  if (params.portfolio_mode) search.set("portfolio_mode", params.portfolio_mode);
  if (params.start_date) search.set("start_date", params.start_date);
  if (params.end_date) search.set("end_date", params.end_date);
  return fetchAPI<StrategyValidationSummary>(`/strategy-validation/summary?${search.toString()}`, { timeoutMs: 30000 });
};

export const getStrategyValidationReplays = (portfolioMode: "concentrated" | "diversified") =>
  fetchAPI<{ items: StrategyValidationReplayOption[] }>(`/strategy-validation/replays?portfolio_mode=${portfolioMode}`, { timeoutMs: 30000 });

export const getStrategyValidationReplay = (batchId: number) =>
  fetchAPI<StrategyValidationReplay>(`/strategy-validation/replays/${batchId}`, { timeoutMs: 30000 });
export const getAdminWatchlistStats = () => fetchAPI<Record<string, any>>("/admin/watchlist-stats");

// ==================== 管理-股票管理 ====================

export const getAdminStocks = (params: { keyword?: string; market?: string; status?: string; page?: number; page_size?: number } = {}) => {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== "") sp.set(k, String(v)); });
  return fetchAPI<AdminStockResponse>(`/admin/stocks?${sp.toString()}`);
};

export const updateAdminStock = (id: number, data: { name?: string; industry?: string; sector?: string; status?: string }) =>
  fetchAPI<{ status: string; message: string }>(`/admin/stocks/${id}`, { method: "PUT", body: JSON.stringify(data) });

export const deleteAdminStock = (id: number) =>
  fetchAPI<{ status: string; message: string }>(`/admin/stocks/${id}`, { method: "DELETE" });

export const adminSyncStocks = (market: string = "ALL") =>
  fetchAPI<{ status: string; message: string; added: number; updated: number; total: number }>(`/admin/stocks/sync?market=${market}`, { method: "POST" });

export const adminFetchStock = (symbol: string) =>
  fetchAPI<FetchStockResult>(`/admin/stocks/fetch?symbol=${encodeURIComponent(symbol)}`, { method: "POST" });

// ==================== 管理-评分管理 ====================

export const getAdminScores = (params: { keyword?: string; rating?: string; page?: number; page_size?: number } = {}) => {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== "") sp.set(k, String(v)); });
  return fetchAPI<AdminScoreResponse>(`/admin/scores?${sp.toString()}`);
};

export const updateAdminScore = (id: number, data: { quality_score?: number; valuation_score?: number; growth_score?: number; trend_score?: number; risk_score?: number; rating?: string; reason_summary?: string }) =>
  fetchAPI<{ status: string; message: string; total_score: number }>(`/admin/scores/${id}`, { method: "PUT", body: JSON.stringify(data) });

// ==================== 管理-信号管理 ====================

export const getAdminSignals = (params: { keyword?: string; signal_type?: string; status?: string; page?: number; page_size?: number } = {}) => {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== "") sp.set(k, String(v)); });
  return fetchAPI<AdminSignalResponse>(`/admin/signals?${sp.toString()}`);
};

export const updateAdminSignal = (id: number, data: { signal_type?: string; signal_strength?: number; suggested_position?: number; entry_price?: number; target_price?: number; stop_loss_price?: number; holding_period?: string; status?: string }) =>
  fetchAPI<{ status: string; message: string }>(`/admin/signals/${id}`, { method: "PUT", body: JSON.stringify(data) });

export const deleteAdminSignal = (id: number) =>
  fetchAPI<{ status: string; message: string }>(`/admin/signals/${id}`, { method: "DELETE" });

// ==================== 管理-通用表操作 ====================

export const addTableRow = (tableName: string, data: Record<string, unknown>) =>
  fetchAPI<{ status: string; id: number }>(`/admin/tables/${tableName}`, { method: "POST", body: JSON.stringify(data) });

export const updateTableRow = (tableName: string, rowId: number, data: Record<string, unknown>) =>
  fetchAPI<{ status: string }>(`/admin/tables/${tableName}/${rowId}`, { method: "PUT", body: JSON.stringify(data) });

export const deleteTableRow = (tableName: string, rowId: number) =>
  fetchAPI<{ status: string }>(`/admin/tables/${tableName}/${rowId}`, { method: "DELETE" });

// ==================== 研究清单 ====================

export type ResearchListResponse = {
  total: number; page: number; page_size: number; total_pages: number;
  research_date: string | null; data_as_of: string | null;
  stats: { total: number; system_candidate: number; user_added: number; risk_change: number; pending_review: number; completed: number };
  items: ResearchItem[];
};

export type ResearchItem = {
  id: number; user_id: number; symbol: string; stock_name: string | null;
  sector?: string | null;
  source_type: string; candidate_batch_id: number | null; candidate_item_id: number | null;
  added_reason: string | null; research_status: string; planned_horizon: string | null;
  user_note: string | null; added_at: string | null; updated_at: string | null;
  source_history?: string[]; strategy_version?: string | null; signal_date?: string | null;
  scenario_snapshot?: { sample_size: number; p20: number | null; p50: number | null; p80: number | null; positive_ratio: number | null } | null;
  outcome_progress?: Array<{ horizon: string; status: string; actual_return: number | null }>;
  tracking_status?: string; tracking_record_id?: number | null;
};

export const getResearchEvents = () => fetchAPI<{ items: Array<{ id: number; event_type: string; symbol: string; stock_name: string | null; description: string | null; created_at: string; actor_type: string }> }>("/research-list/events");

export const getResearchList = (params: { source_type?: string; research_status?: string; page?: number; page_size?: number } = {}) => {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== "") sp.set(k, String(v)); });
  return fetchAPI<ResearchListResponse>(`/research-list?${sp.toString()}`);
};

export const addResearchItem = (data: { symbol: string; stock_name?: string; source_type?: string; candidate_batch_id?: number; candidate_item_id?: number; added_reason?: string; planned_horizon?: string; user_note?: string }) =>
  fetchAPI<{ id: number; symbol: string; stock_name: string | null; source_type: string; research_status: string; message: string; duplicate: boolean }>("/research-list", { method: "POST", body: JSON.stringify(data) });

export const updateResearchItem = (id: number, data: { research_status?: string; planned_horizon?: string; user_note?: string; added_reason?: string }) =>
  fetchAPI<{ id: number; symbol: string; research_status: string; message: string }>(`/research-list/${id}`, { method: "PATCH", body: JSON.stringify(data) });

export const deleteResearchItem = (id: number) =>
  fetchAPI<{ id: number; message: string }>(`/research-list/${id}`, { method: "DELETE" });

// ==================== 我的跟踪 ====================

export type TrackingListResponse = {
  total: number; page: number; page_size: number; total_pages: number;
  items: TrackingRecord[];
};

export type TrackingRecord = {
  id: number; symbol: string; stock_name: string | null; tracking_type: string;
  research_item_id: number | null; candidate_batch_id: number | null; candidate_item_id: number | null;
  planned_entry_condition: string | null; actual_entry_price: number | null; actual_entry_date: string | null;
  simulated_quantity: number | null; planned_exit_condition: string | null;
  review_status: string; review_conclusion: string | null;
  t3_outcome_status: string | null; t5_outcome_status: string | null; t10_outcome_status: string | null;
  next_open_outcome_status?: string | null; next_open_actual_return?: number | null;
  lifecycle_status: "active" | "completed" | "archived"; is_archived: boolean;
  completed_at: string | null; archived_at: string | null;
  candidate_research_date?: string | null; sector?: string | null; candidate_reasons?: string[];
  latest_price: number | null; created_at: string | null; updated_at: string | null;
};

export type TrackingEvent = { id: number; tracking_id: number; event_type: string; event_time: string | null; title: string; description: string | null; metadata: Record<string, unknown> };
export type TrackingRisk = { id: number; tracking_id: number; symbol: string | null; stock_name: string | null; risk_type: string; severity: string; status: string; triggered_at: string | null; description: string; trigger_value: number | null; threshold_value: number | null };
export type TrackingDetailResponse = { record: TrackingRecord; events: TrackingEvent[]; risks: TrackingRisk[]; review_tasks: Array<{ id: number; horizon: number; status: string; due_at: string | null; completed_at: string | null }>; reviews: Array<{ id: number; task_id: number | null; conclusion: string; outcome_assessment: string | null; lessons: string | null; created_at: string | null }> };

export const getTrackingList = (params: { tracking_type?: string; review_status?: string; status?: "active" | "completed" | "archived" | "all"; page?: number; page_size?: number } = {}) => {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== "") sp.set(k, String(v)); });
  return fetchAPI<TrackingListResponse>(`/tracking?${sp.toString()}`);
};

export const createTrackingRecord = (data: { symbol: string; stock_name?: string; tracking_type?: string; research_item_id?: number; candidate_batch_id?: number; candidate_item_id?: number; planned_entry_condition?: string; actual_entry_price?: number; actual_entry_date?: string; simulated_quantity?: number; planned_exit_condition?: string }) =>
  fetchAPI<{ id: number; symbol: string; message: string; duplicate?: boolean }>("/tracking", { method: "POST", body: JSON.stringify(data) });

export const updateTrackingRecord = (id: number, data: { tracking_type?: string; actual_entry_price?: number; actual_entry_date?: string; simulated_quantity?: number; planned_exit_condition?: string; review_status?: string; review_conclusion?: string }) =>
  fetchAPI<{ id: number; message: string }>(`/tracking/${id}`, { method: "PATCH", body: JSON.stringify(data) });

export const deleteTrackingRecord = (id: number) =>
  fetchAPI<{ id: number; status: string; duplicate: boolean; message: string }>(`/tracking/${id}`, { method: "DELETE" });

export const completeTrackingRecord = (id: number) =>
  fetchAPI<{ id: number; status: string; duplicate: boolean }>(`/tracking/${id}/complete`, { method: "POST" });

export const getTrackingDetail = (id: number) => fetchAPI<TrackingDetailResponse>(`/tracking/${id}/detail`);
export const getTrackingRisks = (status: "open" | "acknowledged" | "resolved" | "all" = "open") => fetchAPI<{ items: TrackingRisk[] }>(`/tracking/risks?status=${status}`);
export const actOnTrackingRisk = (id: number, action: "acknowledge" | "resolve" | "convert_to_review") => fetchAPI<{ id: number; status: string; action: string }>(`/tracking/risks/${id}`, { method: "PATCH", body: JSON.stringify({ action }) });
export const createTrackingReview = (id: number, data: { task_id?: number; conclusion: string; outcome_assessment?: string; lessons?: string }) => fetchAPI<{ id: number; tracking_id: number; message: string }>(`/tracking/${id}/reviews`, { method: "POST", body: JSON.stringify(data) });

export const backfillOutcomes = () =>
  fetchAPI<{ status: string; data_as_of: string | null; scanned: number; updated: number; available: number; tracking_updates: number; backfilled: number }>("/tracking/outcomes/backfill", { method: "POST" });

// ==================== AI 决策陪伴与双层记忆 ====================

export type AiProviderStatus = {
  available: boolean;
  status: "ready" | "not_configured" | "config_incomplete" | "key_unreadable";
  model: string | null;
  provider: string | null;
  source: "environment" | "user_default" | "platform" | null;
  source_label: string | null;
  base_url_host: string | null;
  stream_enabled: boolean;
  message: string | null;
};
export type ConversationItem = { id: number; title: string; symbol: string | null; stock_name: string | null; review_task_id?: number | null; status: string; last_message_at?: string | null; updated_at?: string | null };
export type ConversationResponseMode = "model" | "deterministic_fallback";
export type ConversationContextCounts = Record<string, number>;
export type ConversationMessageItem = {
  id: number;
  role: "user" | "assistant";
  content: string;
  status: string;
  response_mode?: ConversationResponseMode | null;
  fallback_reason?: string | null;
  provider?: string | null;
  provider_attempted?: boolean | null;
  model?: string | null;
  prompt_version?: string | null;
  context_ids?: Record<string, unknown>;
  tool_calls?: string[];
  data_as_of?: string | null;
  context_counts?: ConversationContextCounts;
  created_at: string | null;
};
export type ConversationContextAuditItem = {
  message_id: number;
  response_mode: ConversationResponseMode | null;
  fallback_reason: string | null;
  provider: string | null;
  provider_attempted?: boolean | null;
  model: string | null;
  prompt_version: string | null;
  context_ids: Record<string, unknown>;
  tool_calls: string[];
  data_as_of: string | null;
  context_counts: ConversationContextCounts;
  truncated: boolean;
  request_id: string | null;
};
export type SendConversationMessageResponse = {
  message_id: number;
  status: string;
  content: string;
  reused: boolean;
  response_mode: ConversationResponseMode | null;
  fallback_reason: string | null;
  provider: string | null;
  provider_attempted?: boolean | null;
  model: string | null;
  prompt_version: string | null;
  context_ids: Record<string, unknown>;
  tool_calls: string[];
  data_as_of: string | null;
  context_summary: ConversationContextCounts;
};
export type MemoryEntryItem = { id: number; memory_level: "quick" | "deep"; status: string; symbol: string | null; stock_name: string | null; source_type: string; original_text: string; ai_summary: string | null; ai_observation: string | null; user_confirmed: boolean; occurred_on: string | null; emotional_state: string | null; self_reported_position: string | null; expectation: string | null; main_concern: string | null; validation_question: string | null; next_review_date: string | null; data_as_of: string | null; confirmed_at: string | null; created_at: string | null; updated_at?: string | null };
export type ReflectionItem = { id: number; status: string; symbol: string | null; stock_name: string | null; source_memory_id: number | null; review_task_id: number | null; original_text: string; decision_context: string | null; outcome_text: string | null; ai_summary: string | null; ai_observation: string | null; market_snapshot: StockFactSnapshot | null; data_as_of: string | null; judgment_change: string | null; feeling_change: string | null; user_conclusion: string | null; future_reminder: string | null; user_confirmed: boolean; planned_review_date: string | null; confirmed_at?: string | null; created_at: string | null };
export type ConfirmedPatternItem = { id: number; status: string; symbol: string | null; pattern_type: string; original_text: string; ai_summary: string | null; user_confirmed: boolean; evidence_memory_ids: number[]; evidence_reflection_ids: number[]; use_in_future_context: boolean; disabled_at: string | null; confirmed_at: string | null; created_at: string | null };
export type StockFactSnapshot = { available: boolean; symbol: string | null; stock_name?: string; data_as_of: string | null; data_status: "ready" | "stale" | "unavailable"; message: string; latest_close: number | null; price_change_5d: number | null; latest_trade_date?: string; turnover?: number | null; turnover_rate?: number | null };
export type ReviewTaskItem = { id: number; symbol: string | null; stock_name: string | null; source_memory_id: number | null; source_reflection_id: number | null; task_type: string; due_at: string | null; trigger_reason: string; ai_suggested: boolean; status: string; started_at: string | null; completed_at: string | null; created_at: string | null; source_memory: MemoryEntryItem | null; current_facts: StockFactSnapshot | null; reused?: boolean };
export type WeeklyFacts = { method_version: string; period_start: string; period_end: string; counts: { new_memories: number; completed_reflections: number; judgment_changes: number; focus_stocks: number; unresolved_questions: number }; focus_stocks: Array<{ symbol: string; stock_name: string | null; memory_count: number }>; recurring_emotions: Array<{ label: string; count: number }>; unresolved_questions: string[]; observation_status: string; observation: string | null; notice: string };
export type WeeklyReflectionItem = { id: number; period_start: string; period_end: string; data_as_of: string | null; status: string; user_confirmed: boolean; content: WeeklyFacts; source_memory_ids: number[]; source_reflection_ids: number[]; generated_at: string | null; confirmed_at: string | null; reused?: boolean };
export type MemoryReviewOverview = { counts: { total_memories: number; pending_reviews: number; completed_reflections: number; pending_patterns: number; week_new: number }; due_tasks: ReviewTaskItem[]; recent_memories: MemoryEntryItem[]; pending_patterns: Array<{ id: number; original_text: string; ai_summary: string | null; evidence_count: number }>; weekly_summary_preview: WeeklyFacts; data_as_of: string | null; data_status: string; message: string };

export const getAiProviderStatus = () => fetchAPI<AiProviderStatus>("/ai/provider-status");
export const getConversations = () => fetchAPI<{ items: ConversationItem[] }>("/conversations");
export const createConversation = (data: { title?: string; symbol?: string; stock_name?: string; review_task_id?: number }) => fetchAPI<ConversationItem>("/conversations", { method: "POST", body: JSON.stringify(data) });
export const getConversation = (id: number) => fetchAPI<ConversationItem & { messages: ConversationMessageItem[] }>(`/conversations/${id}`);
export const deleteConversation = (id: number) => fetchAPI<{ deleted: boolean }>(`/conversations/${id}`, { method: "DELETE" });
export const sendConversationMessage = (id: number, content: string, idempotencyKey: string) => fetchAPI<SendConversationMessageResponse>(`/conversations/${id}/messages`, { method: "POST", timeoutMs: 60_000, body: JSON.stringify({ content, idempotency_key: idempotencyKey }) });
export const getConversationContextAudit = (id: number) => fetchAPI<{ items: ConversationContextAuditItem[] }>(`/conversations/${id}/context-audit`);

export const getMemories = (params: { level?: "quick" | "deep"; memory_type?: "quick" | "deep"; symbol?: string; status?: string; q?: string; emotional_state?: string; source_type?: string; confirmed?: boolean; date_from?: string; date_to?: string; page?: number; page_size?: number } = {}) => {
  const sp = new URLSearchParams(); Object.entries(params).forEach(([k, v]) => v !== undefined && v !== null && v !== "" && sp.set(k, String(v)));
  return fetchAPI<{ items: MemoryEntryItem[]; total: number; pagination: { page: number; page_size: number; total: number; total_pages: number } }>(`/memories?${sp.toString()}`);
};
export const createMemoryDraft = (level: "quick" | "deep", data: { original_text: string; symbol?: string; stock_name?: string; research_item_id?: number; conversation_id?: number; occurred_on?: string; emotional_state?: string; self_reported_position?: string; expectation?: string; main_concern?: string; validation_question?: string; next_review_date?: string; request_ai_draft?: boolean }) => fetchAPI<MemoryEntryItem>(`/memories/${level}-draft`, { method: "POST", timeoutMs: 60_000, body: JSON.stringify(data) });
export const updateMemory = (id: number, data: Partial<Pick<MemoryEntryItem, "original_text" | "ai_summary" | "ai_observation" | "occurred_on" | "emotional_state" | "self_reported_position" | "expectation" | "main_concern" | "validation_question" | "next_review_date">>) => fetchAPI<MemoryEntryItem>(`/memories/${id}`, { method: "PATCH", body: JSON.stringify(data) });
export const confirmMemory = (id: number) => fetchAPI<MemoryEntryItem>(`/memories/${id}/confirm`, { method: "POST" });
export const deleteMemory = (id: number) => fetchAPI<{ deleted: boolean }>(`/memories/${id}`, { method: "DELETE" });

export const getReflections = () => fetchAPI<{ items: ReflectionItem[] }>("/reflections");
export const createReflectionDraft = (data: { original_text: string; symbol?: string; stock_name?: string; source_memory_id?: number; review_task_id?: number; decision_context?: string; outcome_text?: string; planned_review_date?: string; judgment_change?: string; feeling_change?: string; user_conclusion?: string; future_reminder?: string; request_ai_draft?: boolean }) => fetchAPI<ReflectionItem>("/reflections/draft", { method: "POST", timeoutMs: 60_000, body: JSON.stringify(data) });
export const updateReflection = (id: number, data: Partial<Pick<ReflectionItem, "original_text" | "decision_context" | "outcome_text" | "ai_summary" | "ai_observation" | "planned_review_date" | "judgment_change" | "feeling_change" | "user_conclusion" | "future_reminder">>) => fetchAPI<ReflectionItem>(`/reflections/${id}`, { method: "PATCH", body: JSON.stringify(data) });
export const confirmReflection = (id: number) => fetchAPI<ReflectionItem>(`/reflections/${id}/confirm`, { method: "POST" });
export const deleteReflection = (id: number) => fetchAPI<{ deleted: boolean }>(`/reflections/${id}`, { method: "DELETE" });
export const getConfirmedPatterns = () => fetchAPI<{ items: ConfirmedPatternItem[] }>("/confirmed-patterns");
export const confirmPatternDraft = (data: { original_text: string; ai_summary?: string; symbol?: string; pattern_type?: string; evidence_memory_ids?: number[] }) => fetchAPI<ConfirmedPatternItem>("/confirmed-patterns/confirm-draft", { method: "POST", body: JSON.stringify(data) });
export const deleteConfirmedPattern = (id: number) => fetchAPI<{ deleted: boolean }>(`/confirmed-patterns/${id}`, { method: "DELETE" });
export const createPatternDraft = (data: { original_text: string; ai_summary?: string; symbol?: string; pattern_type?: string; evidence_memory_ids?: number[]; evidence_reflection_ids?: number[] }) => fetchAPI<{ id: number; status: string; user_confirmed: boolean }>("/confirmed-patterns/drafts", { method: "POST", body: JSON.stringify(data) });
export const updateConfirmedPattern = (id: number, data: { original_text?: string; ai_summary?: string; pattern_type?: string }) => fetchAPI<ConfirmedPatternItem>(`/confirmed-patterns/${id}`, { method: "PATCH", body: JSON.stringify(data) });
export const confirmPattern = (id: number) => fetchAPI<{ id: number; status: string; user_confirmed: boolean; use_in_future_context: boolean }>(`/confirmed-patterns/${id}/confirm`, { method: "POST" });
export const enablePattern = (id: number) => fetchAPI<{ id: number; status: string; use_in_future_context: boolean }>(`/confirmed-patterns/${id}/enable`, { method: "POST" });
export const disablePattern = (id: number) => fetchAPI<{ id: number; status: string; use_in_future_context: boolean }>(`/confirmed-patterns/${id}/disable`, { method: "POST" });

export const getMemoryReviewOverview = () => fetchAPI<MemoryReviewOverview>("/memory-review/overview");
export const getReviewTasks = (params: { status?: string; task_type?: string; sort?: string; page?: number; page_size?: number } = {}) => { const sp = new URLSearchParams(); Object.entries(params).forEach(([k, v]) => v !== undefined && v !== "" && sp.set(k, String(v))); return fetchAPI<{ items: ReviewTaskItem[]; pagination: { page: number; page_size: number; total: number; total_pages: number }; data_as_of: string | null; data_status: string; message: string }>(`/memory-review/tasks?${sp.toString()}`); };
export const getReviewTask = (id: number) => fetchAPI<ReviewTaskItem>(`/memory-review/tasks/${id}`);
export const createReviewTask = (data: { symbol?: string; stock_name?: string; source_memory_id?: number; source_reflection_id?: number; task_type: string; due_at?: string; trigger_reason: string; ai_suggested?: boolean }) => fetchAPI<ReviewTaskItem>("/memory-review/tasks", { method: "POST", body: JSON.stringify(data) });
export const startReviewTask = (id: number) => fetchAPI<ReviewTaskItem>(`/memory-review/tasks/${id}/start`, { method: "POST" });
export const dismissReviewTask = (id: number) => fetchAPI<ReviewTaskItem>(`/memory-review/tasks/${id}/dismiss`, { method: "POST" });
export const completeReviewTask = (id: number, reflectionId: number) => fetchAPI<ReviewTaskItem>(`/memory-review/tasks/${id}/complete`, { method: "POST", body: JSON.stringify({ reflection_id: reflectionId }) });

export const getWeeklyReflections = () => fetchAPI<{ items: WeeklyReflectionItem[]; data_as_of: string | null; data_status: string; message: string }>("/weekly-reflections");
export const generateWeeklyReflection = (periodStart: string, periodEnd: string) => fetchAPI<WeeklyReflectionItem>("/weekly-reflections/generate", { method: "POST", body: JSON.stringify({ period_start: periodStart, period_end: periodEnd }) });
export const updateWeeklyReflection = (id: number, content: WeeklyFacts) => fetchAPI<WeeklyReflectionItem>(`/weekly-reflections/${id}`, { method: "PATCH", body: JSON.stringify({ content }) });
export const confirmWeeklyReflection = (id: number) => fetchAPI<WeeklyReflectionItem>(`/weekly-reflections/${id}/confirm`, { method: "POST" });
export const deleteWeeklyReflection = (id: number) => fetchAPI<{ deleted: boolean }>(`/weekly-reflections/${id}`, { method: "DELETE" });

export const getCompanionToday = () => fetchAPI<{ market: string; as_of: string | null; watch_count: number; companion_stock_count: number; memory_draft_count: number; reflection_due_count: number; disclaimer: string }>("/companion/today");
export const getCompanionStocks = () => fetchAPI<{ items: Array<{ tracking_id: number; research_item_id: number | null; symbol: string; stock_name: string | null; status: string; legacy_label: string | null; updated_at: string | null }> }>("/companion/stocks");
export const getCompanionStockContext = (symbol: string) => fetchAPI<Record<string, unknown>>(`/companion/stocks/${encodeURIComponent(symbol)}`);

export const getMemoryReports = () => fetchAPI<{ items: Array<{ id: number; title: string; status: string; period_start: string | null; period_end: string | null; created_at: string | null }> }>("/memory-reports");
export const getMemoryReport = (id: number) => fetchAPI<{ id: number; title: string; status: string; period_start: string | null; period_end: string | null; content: Record<string, unknown> }>(`/memory-reports/${id}`);
export const generateMemoryReport = (data: { title: string; period_start?: string; period_end?: string; idempotency_key: string }) => fetchAPI<{ id: number; reused: boolean }>("/memory-reports/generate", { method: "POST", body: JSON.stringify(data) });
export const deleteMemoryReport = (id: number) => fetchAPI<{ deleted: boolean }>(`/memory-reports/${id}`, { method: "DELETE" });
