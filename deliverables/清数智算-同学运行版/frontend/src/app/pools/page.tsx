"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { AlertTriangle, ChevronDown, ChevronRight, Search } from "lucide-react";

import PageShell from "@/components/layout/PageShell";
import DataStatusPanel from "@/components/DataStatusPanel";
import DataStatusBadge from "@/components/ui/DataStatusBadge";
import EmptyState from "@/components/ui/EmptyState";
import { SkeletonTable } from "@/components/ui/Skeleton";
import { showToast } from "@/components/ui/Toast";
import { getStrategyPools } from "@/lib/api";
import {
  mapDataStatus,
  mapMissingFields,
  mapReadinessLabel,
  mapSignalLabel,
  mapSourceLabel,
  mapSourceScope,
} from "@/lib/displayMappers";
import type { StrategyPoolItem, StrategyPoolResponse, StrategyScheme, StrategyPoolSourceStatus } from "@/types";

function sourceTone(source: string): "live" | "database" | "warning" | "pending" {
  if (source === "stale_cache" || source === "unavailable") return "warning";
  if (source === "real_calculated" || source === "database" || source === "cache" || source === "public_live") return "database";
  return "pending";
}

function SourceStatusBadges({ status }: { status: StrategyPoolSourceStatus }) {
  const missing = mapMissingFields(status.missingFields);
  return (
    <div className="flex flex-wrap gap-1.5">
      <DataStatusBadge label={`来源：${mapSourceLabel(status.source)}`} tone={sourceTone(status.source)} />
      <DataStatusBadge label={`范围：${mapSourceScope(status.scope)}`} tone="database" />
      <DataStatusBadge label={`状态：${mapReadinessLabel(status.source === "unavailable" ? "NOT_READY" : "READY")}`} tone="pending" />
      {status.updatedAt ? <DataStatusBadge label={`更新：${status.updatedAt}`} tone="database" /> : null}
      {missing.length > 0 ? <DataStatusBadge label={`缺失字段：${missing.join("、")}`} tone="warning" /> : null}
    </div>
  );
}

function ItemCard({ item }: { item: StrategyPoolItem }) {
  const router = useRouter();
  return (
    <div className="card-inner">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <button onClick={() => router.push(item.detailUrl)} className="text-[var(--text-primary)] hover:text-primary-600 hover:underline">
            {item.name}
          </button>
          <span className="ml-2 font-mono text-sm text-primary-600">{item.symbol}</span>
        </div>
        <DataStatusBadge label={mapSignalLabel(item.rating)} tone="database" />
      </div>

      <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-[var(--text-secondary)]">
        <span>观察分：{item.score !== null ? item.score : "观察分待生成"}</span>
        <span>观察结论：{mapSignalLabel(item.rating)}</span>
        <span>{item.industry ? `行业：${item.industry}` : "行业：待接入"}</span>
      </div>

      <div className="mt-2 space-y-1.5 text-sm">
        <p className="text-caption font-semibold">入池逻辑</p>
        <p className="text-body">{item.poolLogic || "入池逻辑待生成"}</p>
        <p className="text-caption font-semibold text-[var(--color-warning)]">风险提示</p>
        <p className="text-[var(--color-warning)]">{item.riskReminder || "风险提示待生成"}</p>
      </div>

      <div className="mt-3">
        <SourceStatusBadges status={item.sourceStatus} />
      </div>
    </div>
  );
}

function SchemeCard({
  scheme,
  expanded,
  onToggle,
}: {
  scheme: StrategyScheme;
  expanded: boolean;
  onToggle: () => void;
}) {
  const missing = mapMissingFields(scheme.missingFields);
  return (
    <div className="card">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <h3 className="text-h3">{scheme.schemeName}</h3>
            <DataStatusBadge label={mapReadinessLabel(scheme.status)} tone={scheme.status === "NOT_READY" ? "warning" : scheme.status === "PARTIAL" ? "pending" : "live"} />
          </div>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">{scheme.schemeDescription}</p>
          <div className="mt-2 text-xs text-[var(--text-muted)]">候选标的：{scheme.items.length} 只</div>
        </div>
        <button onClick={onToggle} className="btn-ghost !px-3 !py-1.5 text-xs">
          {expanded ? "收起" : "查看方案"}
          {expanded ? <ChevronDown className="ml-1 inline h-3 w-3" /> : <ChevronRight className="ml-1 inline h-3 w-3" />}
        </button>
      </div>

      <div className="mt-3">
        <SourceStatusBadges status={scheme.sourceStatus} />
      </div>

      {missing.length > 0 ? <div className="mt-2 text-xs text-[var(--color-warning)]">方案缺失字段：{missing.join("、")}</div> : null}

      {expanded ? (
        <div className="mt-4 border-t border-[var(--border-light)] pt-4">
          {scheme.items.length === 0 ? (
            <EmptyState message="该方案暂无真实入池标的" description="当前仅保留真实样本，不展示预设或演示股票。" />
          ) : (
            <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
              {scheme.items.map((item) => (
                <ItemCard key={`${scheme.schemeId}-${item.symbol}`} item={item} />
              ))}
            </div>
          )}
        </div>
      ) : null}
    </div>
  );
}

export default function PoolsPage() {
  const router = useRouter();
  const [data, setData] = useState<StrategyPoolResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [expandedScheme, setExpandedScheme] = useState<string | null>(null);
  const [filterText, setFilterText] = useState("");
  const [debouncedFilter, setDebouncedFilter] = useState("");
  // 客户端分页：allItems 全量返回，超 pageSize 时只渲染当前页，避免大列表 DOM 膨胀卡顿
  const [page, setPage] = useState(1);
  const [pageSize] = useState(50);

  // 防抖：逐字输入时延迟 250ms 才触发 useMemo 重算，避免大列表卡顿
  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedFilter(filterText.trim()), 250);
    return () => window.clearTimeout(timer);
  }, [filterText]);

  // 筛选变化时回到第 1 页，避免停留在空页
  useEffect(() => { setPage(1); }, [debouncedFilter]);

  const fetchData = async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await getStrategyPools();
      setData(result);
      setExpandedScheme(result.schemes[0]?.schemeId || null);
    } catch (err) {
      const message = err instanceof Error ? err.message : "策略观察池加载失败";
      setError(message);
      showToast("error", message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void fetchData();
  }, []);

  const filteredItems = useMemo(() => {
    if (!data?.allItems) return [];
    if (!debouncedFilter) return data.allItems;
    const query = debouncedFilter.toLowerCase();
    return data.allItems.filter(
      (item) =>
        item.symbol.toLowerCase().includes(query) ||
        item.name.toLowerCase().includes(query) ||
        (item.industry || "").toLowerCase().includes(query) ||
        (item.schemeName || "").toLowerCase().includes(query),
    );
  }, [data?.allItems, debouncedFilter]);

  // 客户端分页：只渲染当前页切片，避免超 200 行时 DOM 膨胀
  const totalItems = filteredItems.length;
  const totalPages = Math.max(1, Math.ceil(totalItems / pageSize));
  const safePage = Math.min(page, totalPages);
  const pagedItems = useMemo(
    () => filteredItems.slice((safePage - 1) * pageSize, safePage * pageSize),
    [filteredItems, safePage, pageSize],
  );

  return (
    <PageShell
      title="策略观察池"
      subtitle="按研究规则整理候选样本、风险观察样本与方案状态，页面仅展示中文化后的观察口径。"
      onRefresh={() => void fetchData()}
      refreshing={loading}
    >
      <DataStatusPanel
        dataStatus={data?.meta?.dataMode === "real_calculated" ? "available" : data?.meta?.dataMode === "partial" ? "partial" : "insufficient"}
        calculationMode={data?.meta?.dataMode}
        asOf={data?.meta?.batchDate}
        source={data?.sourceStatus?.source}
        missingFields={data?.sourceStatus?.missingFields || []}
      />
      <div className="card-info flex flex-wrap items-center gap-3">
        <DataStatusBadge label={`数据状态：${mapDataStatus(data?.meta?.dataMode)}`} tone={data?.meta?.dataMode === "partial" ? "pending" : "database"} />
        <DataStatusBadge label="样本范围：候选样本池" tone="database" />
        {data?.meta?.batchDate ? <DataStatusBadge label={`数据批次：${data.meta.batchDate}`} tone="database" /> : null}
        {typeof data?.meta?.realScoreCount === "number" ? <DataStatusBadge label={`真实评分样本：${data.meta.realScoreCount}`} tone="database" /> : null}
      </div>

      {data?.sourceStatus ? (
        <div className="card-info">
          <p className="mb-2 text-caption font-semibold">数据来源状态</p>
          <SourceStatusBadges status={data.sourceStatus} />
          {data.meta?.message ? <p className="mt-2 text-sm text-[var(--text-secondary)]">{data.meta.message}</p> : null}
        </div>
      ) : null}

      {loading ? (
        <SkeletonTable rows={8} cols={8} />
      ) : error ? (
        <div className="card p-8 text-center">
          <p className="text-body">{error}</p>
          <button onClick={() => void fetchData()} className="btn-primary mt-4 px-4 py-2 text-sm">
            重新加载
          </button>
        </div>
      ) : !data || data.schemes.length === 0 ? (
        <div className="card">
          <EmptyState message="策略观察池暂无线索" description="后端尚未返回方案结构结果。" />
        </div>
      ) : (
        <>
          <div className="space-y-4">
            <h2 className="text-h2">方案概览</h2>
            {data.schemes.map((scheme) => (
              <SchemeCard
                key={scheme.schemeId}
                scheme={scheme}
                expanded={expandedScheme === scheme.schemeId}
                onToggle={() => setExpandedScheme((prev) => (prev === scheme.schemeId ? null : scheme.schemeId))}
              />
            ))}
          </div>

          <div className="space-y-3">
            <h2 className="text-h2">风险观察样本</h2>
            {data.riskItems.length === 0 ? (
              <div className="card">
                <EmptyState message="风险观察样本暂未生成" description="当前无风险观察样本输出。" />
              </div>
            ) : (
              <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
                {data.riskItems.map((item) => (
                  <ItemCard key={item.symbol} item={item} />
                ))}
              </div>
            )}
          </div>

          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-h2">全部策略观察列表</h2>
              <div className="relative max-w-sm">
                <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--text-muted)]" />
                <input
                  type="text"
                  value={filterText}
                  onChange={(event) => setFilterText(event.target.value)}
                  placeholder="按代码、名称、行业或方案搜索"
                  className="w-full search-input"
                />
              </div>
            </div>

            {filteredItems.length === 0 ? (
              <div className="card">
                <EmptyState message={debouncedFilter ? "没有匹配的股票" : "暂无可展示样本"} description={debouncedFilter ? "请尝试其他关键词。" : "当前暂无进入策略观察池的真实样本。"} />
              </div>
            ) : (
              <div className="card !p-0 overflow-hidden">
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr>
                        <th>股票</th>
                        <th>方案</th>
                        <th className="text-right">观察分</th>
                        <th>观察结论</th>
                        <th>入池逻辑</th>
                        <th>风险提示</th>
                        <th>数据来源</th>
                        <th>更新时间</th>
                        <th>操作</th>
                      </tr>
                    </thead>
                    <tbody>
                      {pagedItems.map((item) => (
                        <tr key={`${item.schemeId}-${item.symbol}`} className="cursor-pointer transition-colors hover:bg-[var(--bg-surface)]" onClick={() => router.push(item.detailUrl)}>
                          <td>
                            <div className="font-semibold text-[var(--text-primary)]">{item.name}</div>
                            <div className="font-mono text-xs text-primary-600">{item.symbol}</div>
                          </td>
                          <td className="text-[var(--text-secondary)]">{item.schemeName || "--"}</td>
                          <td className="text-right font-mono font-bold">{item.score !== null ? item.score : "观察分待生成"}</td>
                          <td>{mapSignalLabel(item.rating)}</td>
                          <td className="max-w-[200px]"><span className="line-clamp-2 text-caption">{item.poolLogic || "入池逻辑待生成"}</span></td>
                          <td className="max-w-[200px]"><span className="line-clamp-2 text-caption text-[var(--color-warning)]">{item.riskReminder || "风险提示待生成"}</span></td>
                          <td>
                            <DataStatusBadge label={mapSourceLabel(item.sourceStatus.source)} tone={sourceTone(item.sourceStatus.source)} />
                            <div className="mt-1 text-[11px] text-[var(--text-muted)]">{mapSourceScope(item.sourceStatus.scope)}</div>
                          </td>
                          <td className="text-[var(--text-secondary)]">{item.sourceStatus.updatedAt || "待接入"}</td>
                          <td>
                            <button
                              onClick={() => router.push(item.detailUrl)}
                              className="btn-ghost !px-3 !py-1.5 text-xs"
                            >
                              查看详情
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* 全部策略观察列表分页：超 pageSize 才显示，避免大列表 DOM 膨胀 */}
            {totalItems > pageSize ? (
              <div className="card flex items-center justify-between">
                <span className="text-xs text-slate-500">
                  第 {safePage} 页 / 共 {totalPages} 页（{totalItems} 只）
                </span>
                <div className="flex gap-2">
                  <button
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                    disabled={safePage <= 1}
                    className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-slate-600 disabled:opacity-40 hover:bg-slate-50"
                  >
                    上一页
                  </button>
                  <button
                    onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                    disabled={safePage >= totalPages}
                    className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-slate-600 disabled:opacity-40 hover:bg-slate-50"
                  >
                    下一页
                  </button>
                </div>
              </div>
            ) : null}
          </div>

          <div className="card">
            <div className="flex items-start gap-2">
              <AlertTriangle className="mt-0.5 h-5 w-5 text-[var(--color-warning)]" />
              <div>
                <h3 className="text-h3">研究观察说明</h3>
                <p className="mt-1 text-sm text-body">
                  页面已将来源、范围、缺失字段、观察结论统一做中文化处理，不再直接暴露工程字段或英文枚举。
                </p>
              </div>
            </div>
          </div>
        </>
      )}
    </PageShell>
  );
}
