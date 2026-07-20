# C端公网框架安全发布验证

生成时间：2026-07-19T10:44:04+08:00

## 状态

- 本次前端安全切片：`completed_verified`
- 整体公网产品：`partially_completed`

前端框架、安全头、构建、鉴权和浏览器链路已验证；整体产品仍因Redis、持久Worker、数据调度器、行情新鲜度和真实Linux公网环境缺失而未达到可发布门禁。

## 实现

- Next.js：14.2.35 → 16.2.10。
- React：保持18.3.1，不叠加React 19迁移。
- ESLint：8 → 9.39.5，切换flat config与 `eslint .`。
- PostCSS：统一8.5.16，修复生产审计中的嵌套依赖公告。
- Sharp：0.33.5 → 0.34.5，与Next去重。
- Docker Node：20-alpine → 20.19-alpine。
- `/reports/[id]`：迁移至Next 16异步动态参数。
- Next直接响应新增nosniff、frame deny、referrer、permissions与CSP安全头；HSTS继续只在Caddy TLS边缘设置。
- Sidebar品牌图片使用Next Image，视觉尺寸不变。
- 字体导入移到Tailwind指令之前，符合Turbopack严格CSS顺序。

## TDD与失败证据

1. 新增发布契约测试首次运行4/4失败，分别捕获旧Next版本、旧Node镜像、缺少安全头和同步动态参数。
2. ESLint 9首次发现49个React Compiler诊断；确认项目未启用Compiler后，仅关闭五条Compiler规则，核心Hooks规则继续启用，最终0 error、0 warning。
3. Next 16首次生产构建因字体导入位于Tailwind之后失败；新增CSS顺序测试先失败，再移动导入，最终构建通过。
4. 一次完整构建因正在运行的4101进程锁定 `.next-prod/standalone` 失败；验证路径和PID后停止旧前端，重新构建通过。

## 最终验证

- `npm audit --omit=dev --json`：0漏洞，退出码0。
- `npm audit --json`：0漏洞，退出码0。
- `npm test -- --run`：17文件、53测试通过。
- `npm run typecheck`：通过。
- `npm run lint`：0 error、0 warning。
- `npm run build`：Next 16.2.10 Turbopack构建成功，19个静态页面批次和3个动态路由。
- 后端受影响回归：87 passed、1条第三方Starlette/httpx warning。
- 前序同一代码基线后端全量：463 passed、2 skipped、1 warning。
- standalone登录页：HTTP 200。
- Next图片优化：HTTP 200、`image/png`。
- 新浏览器标签：受保护AI页面跳至安全登录URL，Console 0条页面错误。

## 当前运行

- 前端：`http://127.0.0.1:4101`，PID 19692，Next 16生产standalone。
- 后端：`http://127.0.0.1:8001`，PID 29444。
- `/api/health`：200、degraded；database=ok、redis=unavailable。
- `/api/ready`：503。
- readiness blockers：redis_unavailable、async_backtest_disabled、durable_worker_missing、data_pipeline_scheduler_missing、market_data_not_ready。
- A股最新成功完整交易日仍为2026-07-15，未伪造补齐2026-07-16或2026-07-17。

## 兼容、成本与回滚

- API与数据库：无契约变更、无迁移、无数据写入。
- 构建：Turbopack本机正式编译约3.4秒。
- 镜像：Sharp版本去重减少重复原生依赖；Node运行时固定到满足版本下限的20.19。
- 回滚：必须整体恢复上一版前端镜像及锁文件，不能只降级Next；数据库无需回滚。

## 剩余公网阻塞

1. 在真实Linux主机完成Docker Compose、PostgreSQL、Redis、Caddy和TLS验证。
2. 启用持久Worker、数据流水线调度器和异步回测设置，使 `/api/ready` 返回200。
3. 解决有授权行情源对2026-07-16、2026-07-17返回空数据的问题。
4. 建立按发布号与摘要保留的前后端镜像仓库，完成一次上一镜像回滚演练。
5. 完成公网限流、并发登录隔离、备份恢复、容量和告警演练。

