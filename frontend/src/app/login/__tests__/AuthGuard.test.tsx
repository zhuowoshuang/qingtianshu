/** @vitest-environment jsdom */
import React from "react";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import AuthGuard from "@/components/AuthGuard";
import { useAuth } from "@/lib/auth";

const replace = vi.fn();
let pathname = "/assistant";

vi.mock("next/navigation", () => ({
  usePathname: () => pathname,
  useRouter: () => ({ replace }),
}));
vi.mock("next/link", () => ({
  default: ({ children, href }: { children: React.ReactNode; href: string }) => <a href={href}>{children}</a>,
}));
vi.mock("@/lib/auth", () => ({ useAuth: vi.fn() }));
vi.mock("@/components/LoginPage", () => ({ default: () => <div>LOGIN_FORM</div> }));
vi.mock("@/components/Sidebar", () => ({
  default: () => <aside>SIDEBAR</aside>,
  useSidebarCollapsed: () => ({ collapsed: false }),
}));
vi.mock("@/components/ui/LoadingScreen", () => ({ default: () => <div>AUTH_LOADING</div> }));
vi.mock("@/lib/ResourceSyncProvider", () => ({
  ResourceSyncProvider: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}));

beforeEach(() => {
  pathname = "/assistant";
  replace.mockReset();
  window.history.replaceState(null, "", "/assistant?symbol=600519");
  vi.mocked(useAuth).mockReturnValue({ user: null, loading: false } as ReturnType<typeof useAuth>);
});

afterEach(() => cleanup());

describe("AuthGuard protected route redirects", () => {
  it("redirects an unauthenticated protected route and preserves its query string", async () => {
    render(<AuthGuard><div>PRIVATE_CONTENT</div></AuthGuard>);

    await waitFor(() => expect(replace).toHaveBeenCalledWith("/login?redirect=%2Fassistant%3Fsymbol%3D600519"));
    expect(screen.getByText("AUTH_LOADING")).toBeInTheDocument();
    expect(screen.queryByText("LOGIN_FORM")).not.toBeInTheDocument();
    expect(screen.queryByText("PRIVATE_CONTENT")).not.toBeInTheDocument();
  });

  it("renders the login form only on the login route", () => {
    pathname = "/login";
    window.history.replaceState(null, "", "/login?redirect=%2Fassistant");

    render(<AuthGuard><div>PRIVATE_CONTENT</div></AuthGuard>);

    expect(screen.getByText("LOGIN_FORM")).toBeInTheDocument();
    expect(replace).not.toHaveBeenCalled();
  });
});
