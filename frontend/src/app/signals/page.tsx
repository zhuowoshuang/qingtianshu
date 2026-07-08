"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";

import PageShell from "@/components/layout/PageShell";
import GlassCard from "@/components/ui/GlassCard";
import { SkeletonTable } from "@/components/ui/Skeleton";
import { showToast } from "@/components/ui/Toast";
import { getSignals } from "@/lib/api";
import { useTranslation } from "@/lib/i18n";
import { mapSignalLabel } from "@/lib/displayMappers";
import { displayTierLabel, marketLabel, signalTypeClass } from "@/lib/utils";
import type { SignalListResponse } from "@/types";

type Section = "formal" | "risk" | "demo";

function CountBadge({ label, value, tone }: { label: string; value: number; tone: string }) {
  return <span className={`rounded-full border px-3 py-1 text-xs ${tone}`}>{label} {value}</span>;
}

export default function SignalsPage() {
  const { t } = useTranslation();
  const [data, setData] = useState<SignalListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [market, setMarket] = useState("");
  const [showDemo, setShowDemo] = useState(false);
  const [section, setSection] = useState<Section>("formal");
  const [page, setPage] = useState(1);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await getSignals({
        market: market || undefined,
        section: section === "demo" ? "all" : section,
        sort: "priority",
        include_demo: showDemo || undefined,
        page,
        page_size: 20,
      });
      setData(result);
    } catch (err) {
      const message = err instanceof Error ? err.message : "数据加载失败";
      setError(message);
      // 请求失败时保留旧 data 用于显示 count，但清空 items 避免混淆
      setData(prev => prev ? { ...prev, items: [], risk_observation_items: [] } : null);
    } finally {
      setLoading(false);
    }
  }, [market, showDemo, section, page]);

  useEffect(() => {
    void load();
  }, [load]);

  // 切换分区或筛选时重置到第一页
  useEffect(() => {
    setPage(1);
  }, [section, market, showDemo]);

  const formalCount = data?.meta?.summary?.formal_signal_count || data?.items.length || 0;
  const riskCount = data?.risk_observation_count || data?.diagnostics?.risk_observation_count || 0;
  const demoCount = data?.meta?.demo_signal_count || 0;
  const riskItems = data?.risk_observation_items || [];
  const demoItems = showDemo ? data?.items || [] : [];
  // 前端不再二次排序，直接按接口返回顺序展示
  const formalItems = data?.items || [];

  const currentItems = (() => {
    if (section === "formal") return formalItems;
    if (section === "demo") return demoItems;
    return riskItems;
  })();

  return (
    <PageShell
      title="研究信号与风险观察"
      subtitle="区分正式研究信号、风险观察样本与演示信号，避免将风险侧样本误读为正向研究结论。"
    >
      <div className="flex flex-wrap gap-2">
        {[
          { key: "", label: t("common.all") },
          { key: "A_SHARE", label: t("market.aShare") },
          { key: "HK", label: t("market.hk") },
        ].map((tab) => (
          <button
            key={tab.key}
            onClick={() => setMarket(tab.key)}
            className={`rounded-xl px-4 py-2 text-sm font-medium ${market === tab.key ? "bg-primary-500 text-white" : "bg-slate-100 text-slate-700 hover:bg-slate-200"}`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      <GlassCard>
        <div className="space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold text-dark-text">{t("signals.pagePosition")}</h2>
              <p className="mt-1 text-sm text-dark-muted">{t("signals.positionDesc")}</p>
            </div>
            <div className="flex flex-wrap gap-2">
              <CountBadge label={error ? "正式研究信号（上次成功）" : "正式研究信号"} value={formalCount} tone="border-emerald-200 bg-emerald-50 text-emerald-700" />
              <CountBadge label={error ? "风险观察样本（上次成功）" : "风险观察样本"} value={riskCount} tone="border-blue-200 bg-blue-50 text-blue-700" />
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              onClick={() => setSection("formal")}
              className={`rounded-xl px-4 py-2 text-sm font-medium ${section === "formal" ? "bg-primary-500 text-white" : "bg-slate-100 text-slate-700 hover:bg-slate-200"}`}
            >
              正式研究信号
            </button>
            <button
              onClick={() => setSection("risk")}
              className={`rounded-xl px-4 py-2 text-sm font-medium ${section === "risk" ? "bg-primary-500 text-white" : "bg-slate-100 text-slate-700 hover:bg-slate-200"}`}
            >
              风险观察样本
            </button>
            <button
              onClick={() => {
                setShowDemo((value) => !value);
                setSection("demo");
              }}
              className={`rounded-xl px-4 py-2 text-sm font-medium ${section === "demo" ? "bg-slate-800 text-white" : "bg-slate-100 text-slate-700 hover:bg-slate-200"}`}
            >
              {showDemo ? "收起演示信号" : "查看演示信号"}
            </button>
          </div>
        </div>
      </GlassCard>

      {loading ? (
        <SkeletonTable />
      ) : error ? (
        <GlassCard>
          <div className="py-10 text-center">
            <p className="text-sm text-dark-text">{error}</p>
            <button onClick={() => void load()} className="btn-primary mt-4 px-4 py-2 text-sm">
              重新加载
            </button>
          </div>
        </GlassCard>
      ) : section === "formal" && formalCount === 0 ? (
        <GlassCard>
          <div className="py-6 text-center text-sm text-dark-muted">
            当前暂无正式研究信号，页面重点展示风险观察样本。
          </div>
        </GlassCard>
      ) : currentItems.length === 0 ? (
        <GlassCard>
          <div className="py-10 text-center text-sm text-dark-muted">
            {section === "risk" ? "当前暂无可展示的风险观察样本。" : "当前暂无可展示的演示信号。"}
          </div>
        </GlassCard>
      ) : (
        <GlassCard>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-white/[0.06]">
                  {["代码", "名称", "市场", "观察结论", "观察分", "样本层级", "详情"].map((header) => (
                    <th key={header} className="px-3 py-3 text-left text-xs font-medium text-dark-muted">
                      {header}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {currentItems.map((item: any) => (
                  <tr key={`${item.symbol}-${item.signal_type || item.signal_label || "row"}`} className="border-b border-white/[0.03] transition-colors hover:bg-white/[0.03]">
                    <td className="px-3 py-3 font-mono text-xs text-dark-text">{item.symbol}</td>
                    <td className="px-3 py-3 font-medium text-dark-text">{item.name}</td>
                    <td className="px-3 py-3 text-dark-muted">{marketLabel(item.market || market || "A_SHARE")}</td>
                    <td className="px-3 py-3">
                      <span className={signalTypeClass(item.signal_type || "WATCH")}>{mapSignalLabel(item.signal_label || item.signal_type)}</span>
                    </td>
                    <td className="px-3 py-3 text-dark-text">{item.score != null ? item.score : item.total_score != null ? item.total_score : "--"}</td>
                    <td className="px-3 py-3 text-dark-muted">{displayTierLabel(item.display_tier || (section === "risk" ? "real_observation" : "demo_only"))}</td>
                    <td className="px-3 py-3">
                      <Link href={`/stocks/${item.symbol}`} className="text-xs font-medium text-primary-400 transition-colors hover:text-primary-300">
                        查看详情
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </GlassCard>
      )}
    </PageShell>
  );
}
