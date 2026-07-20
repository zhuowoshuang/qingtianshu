"use client";

import Link from "next/link";
import { useEffect } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth";
import LoginPage from "@/components/LoginPage";
import Sidebar, { useSidebarCollapsed } from "@/components/Sidebar";
import LoadingScreen from "@/components/ui/LoadingScreen";
import { Bot } from "lucide-react";
import { ResourceSyncProvider } from "@/lib/ResourceSyncProvider";

export default function AuthGuard({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth();
  const { collapsed } = useSidebarCollapsed();
  const pathname = usePathname();
  const router = useRouter();

  useEffect(() => {
    if (!loading && user && pathname === "/login") {
      const redirectTo = typeof window !== "undefined" ? new URLSearchParams(window.location.search).get("redirect") : null;
      const isSafeInternalRedirect = redirectTo?.startsWith("/") && !redirectTo.startsWith("//") && !redirectTo.startsWith("/login");
      router.replace(isSafeInternalRedirect && redirectTo ? redirectTo : "/dashboard");
    }
    if (!loading && !user && pathname !== "/login") {
      if (!pathname || pathname === "/") {
        router.replace("/login");
        return;
      }
      const requestedPath = typeof window !== "undefined"
        ? `${window.location.pathname}${window.location.search}`
        : pathname;
      router.replace(`/login?redirect=${encodeURIComponent(requestedPath)}`);
    }
  }, [loading, pathname, router, user]);

  if (loading) {
    // loading 期间 token/会话尚未校验完成，渲染 children 会短暂泄露受保护页面内容；
    // 用 LoadingScreen 占位避免登录页/受保护页闪现。
    return <LoadingScreen />;
  }

  if (!user) {
    if (pathname !== "/login") {
      return <LoadingScreen />;
    }
    return <LoginPage />;
  }

  if (pathname === "/login") {
    // 已登录用户被重定向到 /dashboard 期间，用 LoadingScreen 占位避免 LoginPage 闪现。
    return <LoadingScreen />;
  }

  if (pathname?.startsWith("/admin") && user.role !== "admin") {
    return (
      <div className="flex min-h-screen" style={{ background: "var(--bg-page)" }}>
        <Sidebar />
        <main
          className={`min-w-0 flex-1 transition-all duration-300 ${
            collapsed ? "lg:ml-16" : "lg:ml-60"
          }`}
        >
          <div className="mx-auto flex min-h-screen max-w-2xl items-center justify-center p-6">
            <div className="card w-full p-8 text-center">
              <p className="text-sm font-semibold text-primary-600">权限不足</p>
              <h1 className="mt-2 text-2xl font-bold text-[var(--text-primary)]">当前账号不能访问管理员后台</h1>
              <p className="mt-3 text-sm leading-6 text-[var(--text-secondary)]">
                管理中心、审计日志、系统状态和平台 API 配置只对管理员开放。普通用户可以继续使用今日陪伴、AI决策陪伴、复盘与记忆和个人设置。
              </p>
              <Link href="/dashboard" className="btn-primary mt-6 inline-flex px-5 py-2 text-sm">
                返回今日陪伴
              </Link>
            </div>
          </div>
        </main>
      </div>
    );
  }

  return (
    <ResourceSyncProvider>
    <div className="flex min-h-screen" style={{ background: "var(--bg-page)" }}>
      <Sidebar />
      <main
        className={`min-w-0 flex-1 transition-all duration-300 ${
          collapsed ? "lg:ml-16" : "lg:ml-60"
        }`}
      >
        {children}
        {pathname !== "/assistant" ? <Link href="/assistant" aria-label="打开AI决策陪伴" title="打开AI决策陪伴" className="fixed bottom-5 right-5 z-40 grid h-12 w-12 place-items-center rounded-full bg-primary-600 text-white shadow-lg transition hover:scale-105 hover:bg-primary-700"><Bot className="h-5 w-5" /></Link> : null}
      </main>
    </div>
    </ResourceSyncProvider>
  );
}
