"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";

import PageShell from "@/components/layout/PageShell";
import { ReportCenterView, type ReportDetail } from "@/features/reports/ReportCenterView";
import { getPreviewReportContent, REPORTS_PREVIEW_ITEMS, REPORTS_PREVIEW_NOTICE } from "@/features/reports/preview-data";
import { getReport, getReports } from "@/lib/api";
import type { ReportItem } from "@/types";
import { useResourceAutoRefresh } from "@/lib/useResourceAutoRefresh";

const previewAllowed = (appEnv: string, requested: string | null) => requested === "1" && ["development", "test", "isolated_acceptance"].includes(appEnv);

export default function ReportsPage() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const previewMode = previewAllowed(process.env.NEXT_PUBLIC_APP_ENV || "production", searchParams.get("preview"));
  const archived = !previewMode && searchParams.get("archived") === "1";
  const [items, setItems] = useState<ReportItem[]>([]);
  const [selected, setSelected] = useState<ReportItem | null>(null);
  const [detail, setDetail] = useState<ReportDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true); setError(null);
    try {
      if (previewMode) { setItems(REPORTS_PREVIEW_ITEMS); setSelected(REPORTS_PREVIEW_ITEMS[0]); setDetail(getPreviewReportContent(REPORTS_PREVIEW_ITEMS[0])); return; }
      const response = await getReports({ page: 1, page_size: 100, archived });
      setItems(response.items || []);
      // Keep a still-visible selection, otherwise let ReportCenterView select
      // the first item in the active category.  Selecting the unfiltered first
      // row here can start a detail request for the wrong report type.
      setSelected((current) => response.items.find((item) => item.id === current?.id) || null);
    } catch (cause) { setItems([]); setSelected(null); setDetail(null); setError(cause instanceof Error ? cause.message : "报告列表加载失败"); }
    finally { setLoading(false); }
  }, [archived, previewMode]);

  useEffect(() => { void load(); }, [load]);
  useResourceAutoRefresh(() => { void load(); }, { disabled: previewMode, intervalMs: 60_000 });
  useEffect(() => {
    if (!selected) { setDetail(null); return; }
    if (previewMode) { setDetail(getPreviewReportContent(selected)); return; }
    let cancelled = false;
    setDetail(null);
    getReport(selected.id)
      .then((value) => { if (!cancelled) setDetail(value as ReportDetail); })
      .catch((cause) => { if (!cancelled) setError(cause instanceof Error ? cause.message : "报告详情加载失败"); });
    return () => { cancelled = true; };
  }, [previewMode, selected]);

  const setArchived = (nextArchived: boolean) => {
    const next = new URLSearchParams(searchParams.toString());
    if (nextArchived) next.set("archived", "1"); else next.delete("archived");
    router.replace(`/reports${next.size ? `?${next.toString()}` : ""}`);
  };

  const titleBadge = useMemo(() => <span className="rounded-full border border-orange-200 bg-orange-50 px-2 py-1 text-xs text-orange-700">仅供研究参考，不构成投资建议</span>, []);
  return <PageShell title="研究报告" badges={titleBadge} subtitle="围绕候选批次、单股研究与策略验证快照，输出可回溯的研究记录。" onRefresh={() => void load()} refreshing={loading} aShareSearchOnly mobileTitleOffset>
    {previewMode ? <div data-testid="reports-preview" className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm leading-6 text-amber-900"><b>预览模式</b>｜{REPORTS_PREVIEW_NOTICE}</div> : null}
    <ReportCenterView items={items} selected={selected} detail={detail} loading={loading} error={error} previewMode={previewMode} archived={archived} onSelect={setSelected} onRefresh={() => void load()} onGenerate={load} onArchivedChange={setArchived} />
  </PageShell>;
}
