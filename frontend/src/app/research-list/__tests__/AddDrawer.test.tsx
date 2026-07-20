/** @vitest-environment jsdom */
import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import ResearchListPage from "../page";
import { addResearchItem, getResearchEvents, getResearchList, searchStocks } from "@/lib/api";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), useSearchParams: () => new URLSearchParams() }));
vi.mock("@/components/layout/PageShell", () => ({ default: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock("@/lib/useResourceAutoRefresh", () => ({ useResourceAutoRefresh: vi.fn() }));
vi.mock("@/components/ui/Toast", () => ({ showToast: vi.fn() }));
vi.mock("@/lib/api", () => ({
  addResearchItem: vi.fn(),
  searchStocks: vi.fn(),
  createCandidateItemReport: vi.fn(), createTrackingRecord: vi.fn(), deleteResearchItem: vi.fn(), generateReport: vi.fn(),
  getResearchEvents: vi.fn(), getResearchList: vi.fn(), updateResearchItem: vi.fn(),
}));

describe("research-list add drawer", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(getResearchList).mockResolvedValue({
      stats: { total: 0, system_candidate: 0, user_added: 0, risk_review: 0, pending_review: 0, completed: 0 },
      items: [],
      pagination: { page: 1, page_size: 20, total: 0, total_pages: 0 },
      data_as_of: null,
    });
    vi.mocked(getResearchEvents).mockResolvedValue({ items: [] });
    vi.mocked(searchStocks).mockResolvedValue([{ symbol: "300866", name: "安克创新", industry: "消费电子" }] as never);
    vi.mocked(addResearchItem).mockResolvedValue({ id: 9, symbol: "300866", stock_name: "安克创新", source_type: "user_added", research_status: "observe", message: "已添加到研究清单", duplicate: false });
  });

  afterEach(() => cleanup());

  it("automatically selects a unique exact A-share result and persists it", async () => {
    render(<ResearchListPage />);
    fireEvent.click(await screen.findByRole("button", { name: /添加研究标的/ }));

    fireEvent.change(screen.getByPlaceholderText("股票名称或代码"), { target: { value: "安克创新" } });
    expect(await screen.findByTestId("selected-stock")).toHaveTextContent("安克创新");
    fireEvent.change(screen.getByPlaceholderText(/关注海外收入增长/), { target: { value: "关注海外收入与现金流能否同步改善" } });

    const submit = screen.getByRole("button", { name: "确认添加" });
    expect(submit).toBeEnabled();
    fireEvent.click(submit);

    await waitFor(() => expect(addResearchItem).toHaveBeenCalledWith(expect.objectContaining({ symbol: "300866", source_type: "user_added", planned_horizon: "5" })));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "添加研究标的" })).not.toBeInTheDocument());
  });

  it("keeps a visible error when the API rejects the add request", async () => {
    vi.mocked(addResearchItem).mockRejectedValue(new Error("仅支持已标准化的 A 股标的"));
    render(<ResearchListPage />);
    fireEvent.click(await screen.findByRole("button", { name: /添加研究标的/ }));
    fireEvent.change(screen.getByPlaceholderText("股票名称或代码"), { target: { value: "安克创新" } });
    await screen.findByTestId("selected-stock");
    fireEvent.change(screen.getByPlaceholderText(/关注海外收入增长/), { target: { value: "验证海外收入质量" } });
    fireEvent.click(screen.getByRole("button", { name: "确认添加" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("仅支持已标准化的 A 股标的");
  });
});
