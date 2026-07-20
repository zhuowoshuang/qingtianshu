"use client";

import { ReactNode } from "react";
import { RefreshCw } from "lucide-react";

import TopSearch from "@/components/TopSearch";

interface PageShellProps {
  title: string;
  subtitle?: string;
  badges?: ReactNode;
  actions?: ReactNode;
  onRefresh?: () => void;
  refreshing?: boolean;
  searchPlaceholder?: string;
  aShareSearchOnly?: boolean;
  hideSearch?: boolean;
  mobileTitleOffset?: boolean;
  children: ReactNode;
}

export default function PageShell({
  title,
  subtitle,
  badges,
  actions,
  onRefresh,
  refreshing,
  searchPlaceholder,
  aShareSearchOnly,
  hideSearch = false,
  mobileTitleOffset = false,
  children,
}: PageShellProps) {
  return (
    <div
      className="mx-auto max-w-[1480px] space-y-4 px-4 py-4 sm:px-5 lg:px-6"
      style={{ background: "var(--bg-page)" }}
    >
      <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
        <div className={`flex min-w-0 items-start gap-4 ${mobileTitleOffset ? "max-lg:pl-12" : ""}`}>
          <div className="mt-1 h-8 w-1.5 rounded-full bg-primary-500" />
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-h1 leading-tight max-sm:text-[18px]">{title}</h1>
              {badges ? <div className="shrink-0">{badges}</div> : null}
            </div>
            {subtitle ? <p className="mt-1 text-caption">{subtitle}</p> : null}
          </div>
        </div>

        <div className="flex w-full items-center gap-2 lg:w-auto lg:max-w-[560px] xl:max-w-[720px]">
          {!hideSearch ? <div className="min-w-0 flex-1 lg:min-w-[280px] xl:min-w-[420px]">
            <TopSearch placeholder={searchPlaceholder} aShareOnly={aShareSearchOnly} />
          </div> : null}
          {onRefresh ? (
            <button
              type="button"
              onClick={onRefresh}
              aria-label="刷新页面数据"
              className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl border border-slate-200 bg-white text-slate-500 shadow-sm transition hover:border-primary-200 hover:text-primary-600"
              title="刷新页面数据"
            >
              <RefreshCw className={`h-4 w-4 ${refreshing ? "animate-spin" : ""}`} />
            </button>
          ) : null}
          {actions}
        </div>
      </div>

      {children}
    </div>
  );
}
