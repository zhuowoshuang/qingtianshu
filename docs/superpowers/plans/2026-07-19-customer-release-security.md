# Customer Release Security Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将清数智算前端迁移到 Next.js 16.2.10 的可发布安全基线，不改变金融业务和页面布局。

**Architecture:** Caddy继续承担TLS与边缘HSTS，Next提供同源页面、API重写和直接访问安全头，FastAPI继续承担认证授权与业务数据。升级只改变前端运行时和构建契约，不改变API或数据库。

**Tech Stack:** Next.js 16.2.10、React 18.3.1、ESLint 9.39.5、Vitest、TypeScript、Node 20.19/24、Caddy、FastAPI。

## Global Constraints

- 不修改金融计算、行情数据、数据库结构、投研驾驶舱业务布局。
- 不升级React 18.3.1。
- `NEXT_DIST_DIR=.next-prod` 与 standalone 输出必须保留。
- 生产依赖审计不得存在 high 或 critical。
- 所有改动按失败测试、最小实现、通过测试顺序执行。

---

### Task 1: 固化发布安全契约

**Files:**
- Create: `frontend/src/lib/__tests__/frontendReleaseContract.test.ts`
- Test: `frontend/src/lib/__tests__/frontendReleaseContract.test.ts`

**Interfaces:**
- Consumes: `frontend/package.json`、`frontend/next.config.js`、`frontend/Dockerfile`、`frontend/src/app/reports/[id]/page.tsx`
- Produces: 版本、构建、响应头、Node下限和异步动态参数的静态发布契约

- [ ] **Step 1: 写失败测试**

```ts
expect(pkg.dependencies.next).toBe("16.2.10");
expect(pkg.scripts.lint).toBe("eslint .");
expect(nextConfig).toContain("X-Content-Type-Options");
expect(dockerfile).toContain("node:20.19-alpine");
expect(reportRedirect).toContain("params: Promise<{ id: string }>");
```

- [ ] **Step 2: 验证测试失败**

Run: `npm test -- --run src/lib/__tests__/frontendReleaseContract.test.ts`
Expected: FAIL，Next版本、lint命令、Docker Node和异步params尚未满足。

- [ ] **Step 3: 保留失败输出并进入最小实现**

Expected: 不删除或放宽上述断言。

### Task 2: 迁移Next、ESLint与动态路由

**Files:**
- Modify: `frontend/package.json`
- Modify: `frontend/package-lock.json`
- Create: `frontend/eslint.config.mjs`
- Delete: `frontend/.eslintrc.json`
- Modify: `frontend/next.config.js`
- Modify: `frontend/Dockerfile`
- Modify: `frontend/src/app/reports/[id]/page.tsx`

**Interfaces:**
- Consumes: Task 1静态契约
- Produces: Next 16.2.10 standalone应用与ESLint 9 flat config

- [ ] **Step 1: 安装固定依赖**

Run: `npm install --save-exact next@16.2.10 && npm install --save-dev --save-exact eslint@9.39.5 eslint-config-next@16.2.10`
Expected: package-lock更新，无浮动版本。

- [ ] **Step 2: 改为ESLint flat config和直接CLI**

```js
import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
export default defineConfig([
  ...nextVitals,
  globalIgnores([".next/**", ".next-prod/**", "out/**", "build/**", "next-env.d.ts"]),
]);
```

- [ ] **Step 3: 迁移服务器动态参数**

```tsx
export default async function LegacyReportDetailRedirect({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  redirect(`/reports?view=research&report_id=${encodeURIComponent(id)}`);
}
```

- [ ] **Step 4: 升级Docker Node并验证契约**

Run: `npm test -- --run src/lib/__tests__/frontendReleaseContract.test.ts`
Expected: PASS。

### Task 3: 防御性安全头与品牌图片运行时

**Files:**
- Modify: `frontend/next.config.js`
- Modify: `frontend/src/components/Sidebar.tsx`
- Test: `frontend/src/lib/__tests__/frontendReleaseContract.test.ts`

**Interfaces:**
- Consumes: Caddy已有HSTS和CSP边界
- Produces: Next直接访问安全头以及无lint warning的品牌图

- [ ] **Step 1: 在Next增加非HSTS安全头**

```js
async headers() {
  return [{ source: "/(.*)", headers: [
    { key: "X-Content-Type-Options", value: "nosniff" },
    { key: "X-Frame-Options", value: "DENY" },
    { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
    { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
    { key: "Content-Security-Policy", value: "frame-ancestors 'none'; base-uri 'self'; object-src 'none'; form-action 'self'" },
  ] }];
}
```

- [ ] **Step 2: 将Sidebar两个原生品牌img替换为next/image**

Expected: 宽高仍为40和32，不改变布局。

- [ ] **Step 3: 运行专项测试和lint**

Run: `npm test -- --run src/lib/__tests__/frontendReleaseContract.test.ts && npm run lint`
Expected: PASS，0 error、0 warning。

### Task 4: 发布级回归、运行和回滚证据

**Files:**
- Modify: `docs/production-public-deployment.md`
- Create: `reports/customer-release-security-validation.md`
- Create: `reports/customer-release-security-e2e.json`

**Interfaces:**
- Consumes: Tasks 1-3的产物与现有启动脚本
- Produces: 可复核的安全审计、构建、运行、浏览器和回滚记录

- [ ] **Step 1: 执行生产依赖审计**

Run: `npm audit --omit=dev --json`
Expected: high=0、critical=0。

- [ ] **Step 2: 执行完整前端验证**

Run: `npm test -- --run; npm run typecheck; npm run lint; npm run build`
Expected: 所有命令退出码0。

- [ ] **Step 3: 重启并验证运行时**

Run: `scripts/start.ps1 -SkipBuild`
Expected: `/login`与`/_next/image`为200，启动日志无sharp或Next配置错误。

- [ ] **Step 4: 浏览器验证鉴权**

Expected: `/assistant?symbol=600519`跳到安全登录URL，新标签Console错误为0。

- [ ] **Step 5: 记录回滚**

Expected: 报告列出依赖、文件、测试、残余阻塞和恢复Next 14文件集合；数据库无需回滚。

