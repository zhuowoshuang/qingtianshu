# 数据新鲜度与交互闭环验证

验证时间：2026-07-19（Asia/Shanghai）  
状态：`partially_completed`

## 已接通链路

- 正式数据范围仅为 A 股；页面读取最近一份通过质量门禁的持久化快照。
- 行情日更流水线具有运行记录、阶段、覆盖率、重试时间和失败原因，不在请求线程同步抓取外部行情。
- 资源版本表持久化市场数据、候选、研究清单、报告、跟踪、记忆和 AI 对话的版本。
- Redis Stream 可用时通过鉴权 SSE 通知客户端；Redis 不可用时由 15 秒状态轮询恢复。
- 私有资源版本按 `user_id` 隔离。业务变更与资源版本使用同一数据库事务，避免 SQLite 双写锁和“操作成功但页面不刷新”。
- 驾驶舱保留原页面布局；主接口和旧兼容接口均只读取持久化数据，不在用户请求内调用外部行情源。
- AI 供应商已安全配置为 `https://tokendance.space/gateway/v1` / `deepseek-v4-flash`，API Key 未写入报告或日志。

## 当前真实数据状态

- 目标完整交易日：2026-07-17。
- 最近成功快照：2026-07-15。
- 落后：2 个交易日。
- 运行状态：`stale`，`serving_stale_snapshot=true`。
- 2026-07-15 活跃 A 股行情覆盖：5519 / 约 5521。
- 2026-07-16、2026-07-17：正式 Tushare 批量接口本次未返回数据；流水线状态为 `waiting_provider`，未写入零值、硬编码股票或伪造行情。

## 现场接口证据（经 4101 前端代理）

| 接口 | HTTP | 现场耗时 | 结果 |
|---|---:|---:|---|
| `/api/ai/provider-status` | 200 | 50 ms | ready / deepseek-v4-flash |
| `/api/data/status` | 200 | 104 ms | stale，沿用 2026-07-15 快照 |
| `/api/dashboard/four-boards?refresh=true` | 200 | 759 ms | 冷请求 |
| `/api/dashboard/four-boards` | 200 | 34 ms | 缓存命中 |
| `/api/dashboard?refresh=true` | 200 | 1194 ms | 旧兼容接口冷请求；修改前约 5.2 秒 |
| `/api/dashboard` | 200 | 33 ms | 缓存命中 |
| `/api/conversations/12/messages` | 200 | 8136 ms | 真实模型回复并持久化 |

AI 对话写入后再次读取会话成功，消息总数为 10。资源版本现场验证：创建对话时 `assistant` 版本 1→2，软删除时 2→3。

浏览器现场验证使用真实 Analyst 登录态打开 `/assistant`：页面显示 `deepseek-v4-flash` 和平台网关；点击发送后立即出现“AI 正在整理受控上下文并生成回复…”并锁定重复提交，随后真实中文回复回到会话且包含研究边界声明。浏览器 Console 的 error/warn 结果为空。

## 验证命令

- `python -m compileall -q app`：通过。
- `alembic current`：`f7b8c9d0e1a2 (head)`。
- `python -m pytest -q`：455 passed，2 skipped，17 warnings，0 failed，185.87 秒。
- `npm run typecheck`：通过。
- `npm test -- --run`：15 files / 45 tests passed。
- `npm run lint`：0 error；保留 Sidebar 两条 `no-img-element` 性能 warning。
- `npm run build`：通过，20 个路由完成生产构建。
- `powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start.ps1`：通过；后端 8001、前端 4101。

第一次生产构建验证在服务仍占用 `.next-prod` 时停滞，已终止该构建，停止旧前端后重跑成功。第一次前端代理现场验证返回 500，日志证明构建读取了 `.env.local` 中旧端口 8000；已统一为 8001，并新增部署契约测试。

## 当前未满足的生产条件

1. 本机未运行 Redis，健康检查为 `degraded`；同页操作可即时更新，跨标签/跨实例只能依赖 15 秒轮询。公网环境必须使用生产 Compose 中的 Redis。
2. 上游尚未提供 2026-07-16、2026-07-17 的完整 A 股批量行情，因此不能把数据状态标记为 ready。
3. 当前本机使用 SQLite。它适合单机验收，不适合作为多人公网生产数据库；生产 Compose 已规划 PostgreSQL，但本机未安装 Docker，尚未完成真实容器启动和迁移演练。
4. 浏览器登录态已过期；没有修改、重置或输出现有用户密码。接口验收使用服务端签发的短期测试令牌，浏览器人工验收仍需用户正常登录。
5. 后端仍有 17 条非阻塞 warning：Pydantic 旧 Config、Starlette/httpx 兼容、SQLAlchemy `Query.get`、报告归档 `utcnow` 和一条测试环境 HTTPS warning。

因此当前可以用于本地真实数据预览和继续人工测试，但不能标记为公网生产 `completed_verified`。
