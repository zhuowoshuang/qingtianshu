import type { Metadata } from "next";
import { Suspense } from "react";
import "./globals.css";
import { AuthProvider } from "@/lib/auth";
import { LanguageProvider } from "@/lib/i18n";
import { ThemeProvider } from "@/lib/theme";
import AuthGuard from "@/components/AuthGuard";
import ErrorBoundary from "@/components/ErrorBoundary";
import ToastContainer from "@/components/ui/Toast";

export const metadata: Metadata = {
  title: "清数智算 - A股决策陪伴与复盘工作台",
  description: "面向 A 股个人研究者的决策陪伴、记忆与复盘工作台",
  icons: {
    icon: "/favicon.png",
    shortcut: "/favicon.png",
  },
};

function PageFallback() {
  return (
    <main className="flex min-h-screen items-center justify-center bg-[#f4f8fb]">
      <div className="h-8 w-8 animate-spin rounded-full border-2 border-primary-600 border-t-transparent" />
    </main>
  );
}

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN" suppressHydrationWarning>
      <body className="antialiased">
        <ErrorBoundary>
          <ThemeProvider>
            <LanguageProvider>
              <AuthProvider>
                <AuthGuard>
                  <Suspense fallback={<PageFallback />}>
                    {children}
                  </Suspense>
                </AuthGuard>
                <ToastContainer />
              </AuthProvider>
            </LanguageProvider>
          </ThemeProvider>
        </ErrorBoundary>
      </body>
    </html>
  );
}
