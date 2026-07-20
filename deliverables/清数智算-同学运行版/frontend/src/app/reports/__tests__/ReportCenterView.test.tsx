/** @vitest-environment jsdom */
import React from "react";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ReportCenterView, type ReportDetail } from "@/features/reports/ReportCenterView";
import { archiveReport, generateReport, restoreReport } from "@/lib/api";
import type { ReportItem } from "@/types";

vi.mock("next/link", () => ({ default: ({ children, href }: { children: React.ReactNode; href: string }) => <a href={href}>{children}</a> }));
vi.mock("@/lib/api", () => ({
  archiveReport: vi.fn(), createCandidateBacktestReport: vi.fn(), createCandidateReport: vi.fn(),
  downloadReportPdf: vi.fn(), generateReport: vi.fn(), getCandidateBatch: vi.fn(), restoreReport: vi.fn(), searchStocks: vi.fn().mockResolvedValue([]),
}));

afterEach(() => cleanup());

const item = {
  id: 2, report_date: "2026-07-14", report_type: "DAILY_CANDIDATE", category: "daily_candidate",
  title: "每日候选研究摘要", summary: "候选批次快照", data_as_of: "2026-07-14",
  generation_status: "completed", report_data_status: "real_observation", source_batch_id: 2,
} as ReportItem;

describe("ReportCenterView structured snapshot", () => {
  it("automatically opens the first report in the active category", async () => {
    const onSelect = vi.fn();
    render(<ReportCenterView items={[item]} selected={null} detail={null} loading={false} error={null} previewMode={false} archived={false} onSelect={onSelect} onRefresh={vi.fn()} onGenerate={vi.fn(async () => undefined)} onArchivedChange={vi.fn()} />);
    await waitFor(() => expect(onSelect).toHaveBeenCalledWith(item));
  });

  it("renders Chinese labels and formatted percentages instead of raw markdown/enums", () => {
    const detail = {
      ...item,
      content_markdown: "## 1\nNEXT_OPEN：0.000891 available",
      content_json: {
        batch_id: 2, strategy_version: "open_gap_rules_v1", data_as_of: "2026-07-14",
        items: [{ id: 6, rank: 1, symbol: "600000", name: "样本股票", sector: "电子", role: "主线候选", total_score: 80.58, positive_reasons: ["近三个完整交易日收盘价连续走高。"], risk_reasons: ["基本面输入不完整。"], scenarios: [{ horizon: "NEXT_OPEN", sample_size: 204, return_p20: 0.0008, return_p50: 0.000891, return_p80: 0.0012, up_ratio: 0.61, result_status: "available" }] }],
      },
    } as ReportDetail;
    render(<ReportCenterView items={[item]} selected={item} detail={detail} loading={false} error={null} previewMode={false} archived={false} onSelect={vi.fn()} onRefresh={vi.fn()} onGenerate={vi.fn(async () => undefined)} onArchivedChange={vi.fn()} />);
    expect(screen.getByTestId("structured-daily-candidate-report")).toBeInTheDocument();
    expect(screen.getByText("隔夜跳空表现")).toBeInTheDocument();
    expect(screen.getByText(/中位数 \+0\.09%/)).toBeInTheDocument();
    expect(screen.queryByText(/NEXT_OPEN/)).not.toBeInTheDocument();
    expect(screen.queryByText(/available/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "生成新报告" }));
    expect(screen.getByRole("dialog", { name: "生成报告" })).toBeInTheDocument();
  });

  it("switches to the generated report category and clears stale filters", async () => {
    window.history.replaceState(null, "", "/reports?q=旧筛选&status=已生成");
    vi.mocked(generateReport).mockResolvedValue({ id: 9 } as never);
    const onGenerate = vi.fn(async () => undefined);
    render(<ReportCenterView items={[item]} selected={item} detail={null} loading={false} error={null} previewMode={false} archived={false} onSelect={vi.fn()} onRefresh={vi.fn()} onGenerate={onGenerate} onArchivedChange={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "生成报告" }));
    const dialog = screen.getByRole("dialog", { name: "生成报告" });
    fireEvent.change(dialog.querySelector("select")!, { target: { value: "stock_research" } });
    fireEvent.change(screen.getByPlaceholderText("输入股票名称或6位代码"), { target: { value: "600002" } });
    fireEvent.click(screen.getByRole("button", { name: "确认生成" }));
    await waitFor(() => expect(onGenerate).toHaveBeenCalledTimes(1));
    expect(window.location.search).toBe("?category=stock_research");
  });

  it("requires a real stock selection and clears stale input when reopened", () => {
    window.history.replaceState(null, "", "/reports?category=stock_research");
    render(<ReportCenterView items={[]} selected={null} detail={null} loading={false} error={null} previewMode={false} archived={false} onSelect={vi.fn()} onRefresh={vi.fn()} onGenerate={vi.fn(async () => undefined)} onArchivedChange={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: "生成报告" }));
    const stockInput = screen.getByRole("textbox", { name: "选择A股股票" });
    fireEvent.change(stockInput, { target: { value: "安克创新" } });
    expect(screen.getByRole("button", { name: "确认生成" })).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: "关闭生成报告" }));
    fireEvent.click(screen.getByRole("button", { name: "生成报告" }));
    expect(screen.getByRole("textbox", { name: "选择A股股票" })).toHaveValue("");
  });

  it("confirms archive before mutation", async () => {
    vi.mocked(archiveReport).mockResolvedValue({ id: item.id, status: "archived", archived_at: "2026-07-17" });
    const onRefresh = vi.fn();
    render(<ReportCenterView items={[item]} selected={item} detail={null} loading={false} error={null} previewMode={false} archived={false} onSelect={vi.fn()} onRefresh={onRefresh} onGenerate={vi.fn(async () => undefined)} onArchivedChange={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "归档" }));
    expect(archiveReport).not.toHaveBeenCalled();
    const dialog = screen.getByRole("dialog", { name: "确认归档报告" });
    fireEvent.click(within(dialog).getByRole("button", { name: "确认归档" }));
    await waitFor(() => expect(archiveReport).toHaveBeenCalledWith(item.id));
    expect(onRefresh).toHaveBeenCalled();
  });

  it("restores an archived report", async () => {
    vi.mocked(restoreReport).mockResolvedValue({ id: item.id, status: "active", archived_at: null, duplicate: false });
    const onArchivedChange = vi.fn();
    render(<ReportCenterView items={[item]} selected={item} detail={null} loading={false} error={null} previewMode={false} archived={true} onSelect={vi.fn()} onRefresh={vi.fn()} onGenerate={vi.fn(async () => undefined)} onArchivedChange={onArchivedChange} />);
    fireEvent.click(screen.getByRole("button", { name: "取消归档" }));
    await waitFor(() => expect(restoreReport).toHaveBeenCalledWith(item.id));
    expect(onArchivedChange).toHaveBeenCalledWith(false);
  });
});
