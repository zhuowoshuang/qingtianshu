# 清数智算 C 端公网框架安全发布设计

## 目标

在不改变投研驾驶舱及金融业务页面职责的前提下，将前端运行时迁移到不命中当前生产依赖安全公告的 Next.js 版本，并形成可回滚、可测试、可由 Caddy 统一接入的正式发布基线。

## 边界

- 本次只处理前端框架、构建工具、共享鉴权、浏览器安全头、容器 Node 版本和发布验证。
- 不修改候选算法、收益口径、行情数据、数据库结构、Agent Prompt 或页面业务布局。
- 不把 2026-07-15 之后缺失的行情数据补成默认值。
- 保留现有 Next 14.2.35 lockfile 作为人工回滚依据；数据库无迁移、无需回滚。

## 方案选择

采用 Next.js 16.2.10 + React 18.3.1 的最小迁移方案。Next 16 的 peer contract 支持 React 18.2 以上，因此本次不同时升级 React，减少组件行为变化。ESLint 同步升级至 9.39.5，并使用 eslint-config-next 16.2.10 的 flat config；`next lint` 改为直接运行 `eslint .`。

不采用以下方案：

- 继续停留 Next 14：生产依赖审计仍有 high 与 moderate，不能作为公网完成态。
- 同时升级 React 19：扩大 hydration、测试库和第三方组件回归范围，不符合本次最小安全改动。
- 仅通过反向代理隐藏漏洞：只能缓解流量，不能修复框架本身的请求解析和服务端组件风险。

## 组件与数据流

1. 浏览器只访问 Caddy；Caddy负责TLS、HSTS、压缩、请求体上限和边缘安全头。
2. Next前端提供同源页面与 `/api/*` 反向代理，并在直接访问时补充非HSTS安全头。
3. FastAPI继续负责HttpOnly会话、资源权限、金融数据与API安全头。
4. 未登录访问受保护页面时，AuthGuard只渲染加载态并跳到带安全相对路径的 `/login?redirect=...`。
5. 前端升级不改变任何API JSON契约或数据库读写。

## 兼容改动

- 将唯一使用同步服务器动态参数的 `/reports/[id]` 改为异步 `params`。
- 移除Next 16已删除的 `nextConfig.eslint` 配置。
- 保留已有 `.next-prod` 隔离构建目录与standalone输出。
- Docker Node基础镜像提升为 `node:20.19-alpine`，满足 Next 16 的 Node >=20.9 要求。
- Sidebar品牌图改用 `next/image`，视觉尺寸不变并消除正式lint warning。

## 错误与回滚

- 任一单测、typecheck、lint、build、standalone启动、图片优化或浏览器鉴权验收失败，均停止发布并恢复 package.json/package-lock.json、Next配置、ESLint配置、Dockerfile和动态路由文件。
- 此次不包含数据库迁移，不影响现有SQLite或未来PostgreSQL数据。
- 依赖升级后仍存在生产级high/critical时，本轮只能标记部分完成。

## 验收

- `npm audit --omit=dev` 为0个high/critical。
- 47项以上前端测试通过，typecheck、lint、build退出码均为0。
- standalone前端在4101启动，登录页与图片优化接口HTTP 200。
- 未登录访问 `/assistant?symbol=600519` 正确跳转且新浏览器标签Console无业务错误。
- 后端全量结果保持463 passed、2 skipped，健康/就绪语义不因前端迁移改变。

