// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";

const redirectMock = vi.fn();
vi.mock("next/navigation", () => ({ redirect: (...args: unknown[]) => redirectMock(...args) }));

import SignalsRedirect from "@/app/signals/page";

describe("/signals 兼容路由", () => {
  it("重定向至唯一的研究清单入口", () => {
    SignalsRedirect();
    expect(redirectMock).toHaveBeenCalledWith("/research-list");
  });
});
