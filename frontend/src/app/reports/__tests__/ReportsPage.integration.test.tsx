/** @vitest-environment jsdom */
import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import ReportsPage from "@/app/reports/page";
import { generateMemoryReport, getMemoryReport, getMemoryReports, getReports } from "@/lib/api";

vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams(window.location.search) }));
vi.mock("next/link", () => ({ default: ({ children, href }: { children: React.ReactNode; href: string }) => <a href={href}>{children}</a> }));
vi.mock("@/components/layout/PageShell", () => ({ default: ({ title, children }: { title: string; children: React.ReactNode }) => <main><h1>{title}</h1>{children}</main> }));
vi.mock("@/components/ui/Toast", () => ({ showToast: vi.fn() }));
vi.mock("@/features/reports/ReportCenterView", () => ({ ReportCenterView: ({ items }: { items: Array<{ title: string }> }) => <section aria-label="旧版研究报告工作台">{items.map((item) => <p key={item.title}>{item.title}</p>)}</section> }));
vi.mock("@/lib/api", () => ({
  deleteMemoryReport: vi.fn(),
  generateMemoryReport: vi.fn(),
  getMemoryReport: vi.fn(),
  getMemoryReports: vi.fn(),
  getReport: vi.fn(),
  getReports: vi.fn(),
}));

const memoryRow = { id: 7, title: "七月决策记忆报告", status: "completed", period_start: null, period_end: null, created_at: "2026-07-18T10:00:00" };

beforeEach(() => {
  window.history.replaceState(null, "", "/reports");
  vi.mocked(getMemoryReports).mockResolvedValue({ items: [memoryRow] });
  vi.mocked(getMemoryReport).mockResolvedValue({
    ...memoryRow,
    content: {
      schema_version: 2,
      data_as_of: "2026-07-15",
      source_counts: { memories: 1, reflections: 1, patterns: 1, active_patterns: 1, symbols: 1 },
      executive_summary: { scope: "本期纳入 1 条已确认记忆、1 条已确认复盘，覆盖 1 只股票。", unresolved_questions: 1, observation: "只比较事实与判断变化。" },
      memories: [{ id: 1, symbol: "600519", stock_name: "贵州茅台", original_text: "等待新的经营证据", validation_question: "收入假设是否得到验证" }],
      reflections: [{ id: 2, symbol: "600519", stock_name: "贵州茅台", original_text: "回看原判断", user_conclusion: "事实不足，不改变判断", future_reminder: "先核验经营数据" }],
      patterns: [{ id: 3, original_text: "价格变化时先核验事实", active: true }],
    },
  });
  vi.mocked(getReports).mockResolvedValue({ items: [{ id: 9, title: "2026-07-15 每日候选报告", summary: "批次快照", report_date: "2026-07-15", report_type: "DAILY_CANDIDATE", created_at: "2026-07-15", category: "daily_candidate" }], total: 1 });
  vi.mocked(generateMemoryReport).mockResolvedValue({ id: 7, reused: false });
});

afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe("研究与记忆报告入口", () => {
  it("renders the structured memory snapshot without raw enums or markdown", async () => {
    render(<ReportsPage />);
    expect((await screen.findAllByText("七月决策记忆报告")).length).toBeGreaterThanOrEqual(1);
    expect(await screen.findByText("事实不足，不改变判断")).toBeInTheDocument();
    expect(screen.getByText("价格变化时先核验事实")).toBeInTheDocument();
    expect(screen.getByText(/市场数据截至 2026-07-15/)).toBeInTheDocument();
    expect(screen.queryByText(/confirmed_user_memory_compilation/)).not.toBeInTheDocument();
  });

  it("keeps the previous research report workspace available", async () => {
    render(<ReportsPage />);
    fireEvent.click(screen.getByRole("button", { name: /研究报告档案/ }));
    expect(await screen.findByRole("region", { name: "旧版研究报告工作台" })).toBeInTheDocument();
    expect(screen.getByText("2026-07-15 每日候选报告")).toBeInTheDocument();
    expect(getReports).toHaveBeenCalledWith({ archived: false, page: 1, page_size: 100 });
  });

  it("submits a controlled memory report period", async () => {
    render(<ReportsPage />);
    fireEvent.click(await screen.findByRole("button", { name: "生成阶段报告" }));
    const dialog = screen.getByRole("dialog", { name: "生成记忆报告" });
    const dates = dialog.querySelectorAll('input[type="date"]');
    fireEvent.change(dates[0], { target: { value: "2026-07-01" } });
    fireEvent.change(dates[1], { target: { value: "2026-07-15" } });
    fireEvent.click(screen.getByRole("button", { name: "确认生成" }));
    await waitFor(() => expect(generateMemoryReport).toHaveBeenCalledTimes(1));
    expect(vi.mocked(generateMemoryReport).mock.calls[0][0]).toMatchObject({ period_start: "2026-07-01", period_end: "2026-07-15" });
  });
});
