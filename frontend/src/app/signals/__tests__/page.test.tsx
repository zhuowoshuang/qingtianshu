// @vitest-environment jsdom
/**
 * /signals 事故场景组件测试。
 * 优先级：请求失败时不能同时显示"暂无数据"和"请求超时"。
 */
import { describe, expect, it, vi, afterEach } from "vitest";
import { render, screen, waitFor, cleanup } from "@testing-library/react";

const getSignalsMock = vi.fn();
vi.mock("@/lib/api", () => ({
  getSignals: (...args: unknown[]) => getSignalsMock(...args),
}));
vi.mock("@/components/ui/Toast", () => ({ showToast: vi.fn() }));
vi.mock("@/lib/i18n", () => ({
  useTranslation: () => ({ t: (k: string) => k } as unknown),
}));
vi.mock("@/components/layout/PageShell", () => ({
  default: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}));
vi.mock("@/components/ui/Skeleton", () => ({
  SkeletonTable: () => <div data-testid="skeleton">加载中</div>,
}));

import SignalsPage from "@/app/signals/page";

afterEach(() => {
  vi.clearAllMocks();
  cleanup();
});

describe("/signals 事故场景", () => {
  it("请求失败时显示错误，不显示暂无正式研究信号", async () => {
    getSignalsMock.mockRejectedValueOnce(new Error("请求超时"));
    render(<SignalsPage />);
    await waitFor(() => {
      expect(screen.getByText(/请求超时|加载失败/i)).toBeTruthy();
    });
    expect(screen.queryByText(/暂无正式研究信号/)).toBeNull();
  });

  it("请求成功但空列表时显示暂无，不显示错误", async () => {
    getSignalsMock.mockResolvedValueOnce({
      items: [],
      total: 0,
      page: 1,
      page_size: 50,
      total_pages: 0,
      batch_date: "2026-07-08",
      section: "formal",
      sort: "priority",
      message: null,
      risk_observation_count: 0,
      risk_observation_summary: {},
      risk_observation_items: [],
      data_quality_limited_items: [],
      meta: { include_demo: false, summary: {} },
      diagnostics: {},
    });
    render(<SignalsPage />);
    await waitFor(() => {
      const empty = screen.queryByText(/暂无/) || screen.queryByText(/暂无符合条件的研究信号/);
      expect(empty).toBeTruthy();
    });
    expect(screen.queryByText(/请求超时|加载失败/i)).toBeNull();
  });
});
