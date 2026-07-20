/** @type {import('next').NextConfig} */
const backendUrl =
  process.env.BACKEND_URL ||
  process.env.NEXT_PUBLIC_API_BASE_URL ||
  "http://127.0.0.1:8001";

const nextConfig = {
  output: "standalone",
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
  // TypeScript remains a hard production-build gate. ESLint 9 runs through
  // the dedicated `npm run lint` command because Next 16 removed `next lint`.
  typescript: { ignoreBuildErrors: false },
  async headers() {
    return [
      {
        source: "/(.*)",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
          {
            key: "Content-Security-Policy",
            value: "frame-ancestors 'none'; base-uri 'self'; object-src 'none'; form-action 'self'",
          },
        ],
      },
    ];
  },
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
