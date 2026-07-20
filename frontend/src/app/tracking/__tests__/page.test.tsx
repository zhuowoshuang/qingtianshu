/** @vitest-environment jsdom */
import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import TrackingPage from "../page";

vi.mock("next/link", () => ({ default: ({ children, href, ...props }: { children: React.ReactNode; href: string }) => <a href={href} {...props}>{children}</a> }));
vi.mock("@/components/layout/PageShell", () => ({ default: ({ title, children }: { title: string; children: React.ReactNode }) => <main><h1>{title}</h1>{children}</main> }));
vi.mock("@/components/ui/Toast", () => ({ showToast: vi.fn() }));
vi.mock("@/lib/api", () => ({
  getCompanionStocks: vi.fn(() => Promise.resolve({ items: [{ tracking_id: 1, research_item_id: 2, symbol: "000636", stock_name: "风华高科", status: "observing", legacy_label: "观察记录", updated_at: "2026-07-15" }] })),
  getCompanionStockContext: vi.fn(() => Promise.resolve({ latest_daily: { trade_date: "2026-07-15" }, memories: { recent_quick: [] } })),
  deleteTrackingRecord: vi.fn(),
}));

describe("companion stocks", () => {
  it("links the selected stock to the company detail and K-line page", async () => {
    render(<TrackingPage />);
    const links = await screen.findAllByRole("link", { name: /查看公司详情与K线|风华高科/ });
    expect(links.some((link) => link.getAttribute("href") === "/stocks/000636")).toBe(true);
    expect(screen.getByRole("link", { name: "查看公司详情与K线" })).toHaveAttribute("href", "/stocks/000636");
  });
});
