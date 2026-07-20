/** @vitest-environment jsdom */
import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import MemoriesPage from "../page";

const replace = vi.fn();
const push = vi.fn();
let currentSearch = new URLSearchParams();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace, push }),
  useSearchParams: () => currentSearch,
}));
vi.mock("next/link", () => ({ default: ({ children, href, ...props }: { children: React.ReactNode; href: string }) => <a href={href} {...props}>{children}</a> }));
vi.mock("@/components/layout/PageShell", () => ({ default: ({ title, subtitle, actions, children }: { title: string; subtitle: string; actions: React.ReactNode; children: React.ReactNode }) => <main><h1>{title}</h1><p>{subtitle}</p>{actions}{children}</main> }));
vi.mock("@/components/ui/Toast", () => ({ showToast: vi.fn() }));

const memory = { id: 1, memory_level: "deep", status: "confirmed", symbol: "600000", stock_name: "浦发银行", source_type: "user_input", original_text: "等待新的经营证据", ai_summary: "整理后的待验证假设", ai_observation: "价格变化是否影响了判断", user_confirmed: true, occurred_on: "2026-07-15", emotional_state: "担心继续下跌", self_reported_position: null, expectation: "等待季度数据", main_concern: "价格影响判断", validation_question: "是否出现新证据", next_review_date: "2026-07-18", data_as_of: "2026-07-15", confirmed_at: "2026-07-15", created_at: "2026-07-15" };
const overview = { counts: { total_memories: 1, pending_reviews: 0, completed_reflections: 0, pending_patterns: 0, week_new: 1 }, due_tasks: [], recent_memories: [memory], pending_patterns: [], weekly_summary_preview: { method_version: "v1", period_start: "2026-07-12", period_end: "2026-07-18", counts: { new_memories: 1, completed_reflections: 0, judgment_changes: 0, focus_stocks: 1, unresolved_questions: 1 }, focus_stocks: [], recurring_emotions: [], unresolved_questions: ["是否出现新证据"], observation_status: "insufficient", observation: null, notice: "本周记录较少，暂不总结重复模式。" }, data_as_of: "2026-07-15", data_status: "stale", message: "数据更新滞后，当前使用最近一次可用快照。" };

vi.mock("@/lib/api", () => ({
  getMemoryReviewOverview: vi.fn(() => Promise.resolve(overview)),
  getMemories: vi.fn(() => Promise.resolve({ items: [memory], total: 1, pagination: { page: 1, page_size: 100, total: 1, total_pages: 1 } })),
  getReviewTasks: vi.fn(() => Promise.resolve({ items: [], pagination: { page: 1, page_size: 100, total: 0, total_pages: 0 }, data_as_of: "2026-07-15", data_status: "stale", message: "滞后" })),
  getReflections: vi.fn(() => Promise.resolve({ items: [] })),
  getConfirmedPatterns: vi.fn(() => Promise.resolve({ items: [] })),
  getWeeklyReflections: vi.fn(() => Promise.resolve({ items: [], data_as_of: "2026-07-15", data_status: "stale", message: "滞后" })),
  completeReviewTask: vi.fn(), confirmMemory: vi.fn(), confirmPattern: vi.fn(), confirmReflection: vi.fn(), confirmWeeklyReflection: vi.fn(), createMemoryDraft: vi.fn(), createPatternDraft: vi.fn(), createReflectionDraft: vi.fn(), createReviewTask: vi.fn(), deleteConfirmedPattern: vi.fn(), deleteMemory: vi.fn(), deleteReflection: vi.fn(), disablePattern: vi.fn(), dismissReviewTask: vi.fn(), enablePattern: vi.fn(), generateWeeklyReflection: vi.fn(), startReviewTask: vi.fn(), updateMemory: vi.fn(), updateReflection: vi.fn(), updateWeeklyReflection: vi.fn(),
}));

beforeEach(() => { vi.stubEnv("NEXT_PUBLIC_APP_ENV", "test"); window.history.replaceState(null, "", "/memories"); currentSearch = new URLSearchParams(); replace.mockClear(); push.mockClear(); });
afterEach(() => { cleanup(); vi.unstubAllEnvs(); });

describe("MEMORY-REVIEW-01 workbench", () => {
  it("defaults to overview and exposes six URL-backed tabs", async () => {
    render(<MemoriesPage />);
    expect(await screen.findByText("今日待回看")).toBeInTheDocument();
    ["复盘首页", "记忆时间线", "待复盘", "已完成复盘", "长期模式", "周度回顾"].forEach((label) => expect(screen.getByRole("button", { name: label })).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "记忆时间线" }));
    expect(replace).toHaveBeenCalledWith("/memories?tab=timeline", { scroll: false });
  });

  it("shows honest data cutoff and zero counts without fabricated growth", async () => {
    render(<MemoriesPage />);
    expect((await screen.findAllByText("2026-07-15")).length).toBeGreaterThan(0);
    expect(screen.getAllByText("当前为0").length).toBeGreaterThan(0);
    expect(screen.queryByText(/胜率|心理得分|夏普|最大回撤/)).not.toBeInTheDocument();
  });

  it("keeps user quote, AI summary and pending observation visually separate", async () => {
    window.history.replaceState(null, "", "/memories?tab=timeline");
    currentSearch = new URLSearchParams("tab=timeline");
    render(<MemoriesPage />);
    expect(await screen.findByText("你的原话")).toBeInTheDocument();
    expect(screen.getByText("经你确认的AI整理")).toBeInTheDocument();
    expect(screen.getByText("待核实观察")).toBeInTheDocument();
    expect(screen.getByText(/等待新的经营证据/)).toBeInTheDocument();
  });

  it("renders compact pending and weekly empty states with a next action", async () => {
    window.history.replaceState(null, "", "/memories?tab=pending");
    currentSearch = new URLSearchParams("tab=pending");
    const { unmount } = render(<MemoriesPage />);
    expect(await screen.findByText("当前没有需要复盘的记录")).toBeInTheDocument();
    expect(screen.getByText("查看记忆时间线")).toBeInTheDocument();
    unmount();
    window.history.replaceState(null, "", "/memories?tab=weekly");
    currentSearch = new URLSearchParams("tab=weekly");
    render(<MemoriesPage />);
    expect(await screen.findByText("还没有周度回顾")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "生成周度事实草稿" })).toBeInTheDocument();
  });

  it("restores the requested tab from URL", async () => {
    window.history.replaceState(null, "", "/memories?tab=patterns");
    currentSearch = new URLSearchParams("tab=patterns");
    render(<MemoriesPage />);
    expect(await screen.findByText("还没有确认过长期模式")).toBeInTheDocument();
    expect(screen.getByText(/AI观察不会自动给你贴标签/)).toBeInTheDocument();
  });

  it("loads the isolated ten-day preview without calling formal APIs", async () => {
    window.history.replaceState(null, "", "/memories?tab=overview&preview=1");
    currentSearch = new URLSearchParams("tab=overview&preview=1");
    render(<MemoriesPage />);
    expect(await screen.findByTestId("memory-preview-banner")).toHaveTextContent("10日模拟预览数据");
    expect(screen.getByText("10")).toBeInTheDocument();
    expect(screen.getByText("返回正式记录")).toHaveAttribute("href", "/memories?tab=overview");
  });
});
