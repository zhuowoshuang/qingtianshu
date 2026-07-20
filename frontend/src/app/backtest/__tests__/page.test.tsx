// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";

const redirectMock = vi.fn();
vi.mock("next/navigation", () => ({ redirect: (...args: unknown[]) => redirectMock(...args) }));

import LegacyBacktestRedirect from "@/app/backtest/page";

describe("/backtest 兼容路由", () => {
  it("从旧策略验证入口重定向到复盘与记忆洞察", () => {
    LegacyBacktestRedirect();
    expect(redirectMock).toHaveBeenCalledWith("/memories?tab=insights");
  });
});
