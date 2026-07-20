/** @type {import('next').NextConfig} */
const backendUrl =
  process.env.BACKEND_URL ||
  process.env.NEXT_PUBLIC_API_BASE_URL ||
  "http://127.0.0.1:8001";

const nextConfig = {
  distDir: process.env.NEXT_DIST_DIR || ".next",
  // This is intentionally build-time public metadata only. It gates UI-only
  // acceptance fixtures; production builds resolve to "production" and cannot
  // enable preview data through a URL parameter.
  env: {
    NEXT_PUBLIC_APP_ENV: process.env.APP_ENV || process.env.NEXT_PUBLIC_APP_ENV || "production",
  },
  // 开发模式加速
  poweredByHeader: false,
  reactStrictMode: true,
  // 编译优化
  experimental: {
    optimizePackageImports: ["lucide-react", "lightweight-charts"],
  },
  // TypeScript 与 ESLint 只在 CI 严格检查，开发时交给 IDE
  typescript: { ignoreBuildErrors: false },
  eslint: { ignoreDuringBuilds: false },
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${backendUrl}/api/:path*`,
      },
    ];
  },
};

module.exports = nextConfig;
