export const RESOURCE_EVENT_NAME = "qs:resource-changed";
export const RESOURCE_CHANNEL_NAME = "qs-resource-changed";

export type ResourceName =
  | "market-data"
  | "dashboard"
  | "candidates"
  | "strategy-validation"
  | "research-list"
  | "reports"
  | "tracking"
  | "memories"
  | "assistant";

export type ResourceVersion = { version: number; data_as_of?: string | null; updated_at?: string | null };

export type DataRuntimeStatus = {
  state: "ready" | "syncing" | "waiting_provider" | "quality_blocked" | "failed" | "stale" | "calendar_unavailable";
  market: "A_SHARE";
  target_session: string | null;
  latest_successful_session: string | null;
  lag_sessions: number | null;
  serving_stale_snapshot: boolean;
  current_stage: string | null;
  progress: number | null;
  coverage: Record<string, unknown>;
  pipeline_run_id: number | null;
  next_retry_at: string | null;
  latest_success_at: string | null;
  resource_versions: Record<string, ResourceVersion>;
};

export type ResourceChangeDetail = { resource?: string; version?: number; path?: string; method?: string; changedAt?: string };

const PATH_RESOURCE: Array<[string, ResourceName]> = [
  ["/research-list", "research-list"], ["/tracking", "tracking"], ["/reports", "reports"],
  ["/candidates", "candidates"], ["/backtest", "strategy-validation"], ["/memory-review", "memories"],
  ["/memories", "memories"], ["/reflections", "memories"], ["/patterns", "memories"],
  ["/memory-reports", "memories"], ["/conversations", "assistant"],
  ["/ai/memories", "memories"], ["/ai/reflections", "memories"], ["/ai/patterns", "memories"],
  ["/ai/memory-reports", "memories"], ["/ai/conversations", "assistant"],
];

export function resourceFromPath(path?: string): ResourceName | undefined {
  if (!path) return undefined;
  const normalized = path.startsWith("/api/") ? path.slice(4) : path;
  return PATH_RESOURCE.find(([prefix]) => normalized.startsWith(prefix))?.[1];
}

export function matchesResourceEvent(detail: ResourceChangeDetail, resources: readonly ResourceName[]): boolean {
  const resource = (detail.resource as ResourceName | undefined) || resourceFromPath(detail.path);
  return Boolean(resource && resources.includes(resource));
}

export function diffResourceVersions(previous: Record<string, ResourceVersion>, current: Record<string, ResourceVersion>): string[] {
  return Object.entries(current)
    .filter(([resource, value]) => (previous[resource]?.version || 0) < (value.version || 0))
    .map(([resource]) => resource)
    .sort();
}

export function runtimeStatusLabel(state?: DataRuntimeStatus["state"]): string {
  const labels: Record<string, string> = {
    ready: "数据已就绪",
    syncing: "盘后数据同步中",
    waiting_provider: "数据源暂未返回，系统自动重试中",
    quality_blocked: "数据覆盖不足，沿用上一完整快照",
    failed: "数据更新失败，沿用上一完整快照",
    stale: "数据待更新，当前展示上一完整快照",
    calendar_unavailable: "交易日历暂不可用",
  };
  return labels[state || ""] || "正在核对数据状态";
}
