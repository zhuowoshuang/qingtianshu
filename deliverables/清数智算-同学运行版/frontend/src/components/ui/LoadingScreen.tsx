"use client";

import { useTranslation } from "@/lib/i18n";

export default function LoadingScreen() {
  const { t } = useTranslation();

  return (
    <div className="fixed inset-0 flex items-center justify-center z-50" style={{ background: "rgba(246,248,251,0.85)", backdropFilter: "blur(2px)" }}>
      <div className="flex flex-col items-center gap-4">
        <div className="relative">
          <div className="w-10 h-10 border-2 border-primary-200 rounded-full" />
          <div className="absolute inset-0 w-10 h-10 border-2 border-transparent border-t-primary-500 rounded-full animate-spin" />
        </div>
        <span className="text-sm text-[var(--text-muted)]">{t("common.loading")}</span>
      </div>
    </div>
  );
}
