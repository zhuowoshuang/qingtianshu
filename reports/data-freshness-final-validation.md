# 数据新鲜度与公网准备最终验证（2026-07-19）

## 结论

状态：`partially_completed`。

本轮已完成本地真实数据库、迁移工具、资源并发契约、部署脚本、前端鉴权跳转和生产构建验证；当前机器仍不具备 PostgreSQL、Redis、Linux/Docker、真实域名和 TLS 环境，且上游行情没有返回 2026-07-16、2026-07-17 数据。因此本系统可继续本地预览，但 **不得据此直接判定为公网可发布**。

## 已验证能力

- 后端全量：`463 passed, 2 skipped, 1 warning`，耗时 186.21 秒；唯一 warning 为第三方 Starlette/httpx 弃用提示。
- 前端全量：16 个测试文件、47 项测试通过；typecheck 通过；生产 build 通过；lint 为 0 error、2 条 Sidebar 原生图片优化 warning。
- 鉴权交互：未登录访问 `/assistant?symbol=600519` 会跳转到 `/login?redirect=%2Fassistant%3Fsymbol%3D600519`，新浏览器标签 Console 为 0 条错误。
- 生产运行依赖：加入固定版本 `sharp@0.33.5`；Next.js 从存在 critical 公告的 14.2.5 升级到 14.2.35；standalone 启动日志不再出现 sharp 缺失错误。
- 图片优化运行时：真实请求 `/_next/image` 返回 HTTP 200、`image/png`、24,771 字节。
- SQLite 迁移演练：从一致性快照向隔离目标复制并逐表核对 1,888,960 行，所有表 `matched=true`；API 密钥配置表未复制，23 个导入用户默认禁用。
- 多用户资源版本：12 个并发私有版本写入最终精确得到版本 12；事件游标在过滤他人私有事件时仍可前进。
- 部署资产：正式编排只对外暴露 Caddy；备份使用临时文件、`pg_restore --list` 校验、原子改名和 SHA256；恢复默认校验摘要并暂停有写入风险的服务。
- 上游成本控制：连续 3 次空响应后熔断 15 分钟，成功响应会重置空响应计数，避免无效高频调用。

## 金融数据事实

- 市场：仅 A 股。
- 当前目标完整交易日：2026-07-17。
- 当前最新成功完整交易日：2026-07-15。
- 交易日滞后：2 个交易日。
- 2026-07-16、2026-07-17 的 Tushare 日线与交易日历受控请求均返回 0 行。
- 本轮未向正式数据库写入伪造行情、默认价格或模拟补齐数据。
- 当前 `/api/ready` 因 `market_data_not_ready` 返回 HTTP 503，旧快照只能带 `serving_stale_snapshot=true` 降级读取。

## 当前运行状态

- 前端：`http://127.0.0.1:4101`，PID 25768，生产 standalone 构建。
- 后端：`http://127.0.0.1:8001`，PID 35280，development 本地真实数据库模式。
- `/api/health`：HTTP 200，`degraded`；数据库 `ok`，Redis `unavailable`。
- `/api/ready`：HTTP 503。
- Alembic：当前与预期均为 `f7b8c9d0e1a2`。
- 可用真实结果：`current_method_scores=5521`、`real_signals=12992`、`demo_scores=0`、`demo_signals=0`。

## 公网上线阻塞

1. 本机无 Docker、PostgreSQL、Redis、Caddy/TLS 运行环境，尚未执行真实 PostgreSQL 方言迁移、Redis 跨实例事件传播、TLS、备份恢复演习和多实例故障切换。
2. Redis 不可用、异步回测未启用、持久 Worker 与数据流水线调度器没有心跳，`/api/ready` 明确返回 503。
3. 上游行情源对 2026-07-16、2026-07-17 返回空数据，数据门禁拒绝把 2026-07-15 冒充最新数据。
4. `npm audit --omit=dev` 仍报告 1 high、1 moderate（Next 14 维护线的 DoS/SSRF 等公告）；critical 已消除。彻底清零需要独立完成 Next 16/React 兼容迁移、固定评测和灰度验证。
5. 尚未在实际公网域名完成 DNS、证书续期、CORS/安全头、反向代理限流、外部备份存储和恢复时限演练。

## 实际命令与结果

- `python -m compileall -q app scripts`：通过。
- `python -m pytest -q`：463 passed、2 skipped、1 warning，退出码 0。
- `npm test -- --run`：47 passed，退出码 0。
- `npm run typecheck`：通过，退出码 0。
- `npm run lint`：0 error、2 warning，退出码 0。
- `npm run build`：Next.js 14.2.35 构建 20 个路由成功，退出码 0。
- `npm audit --omit=dev --json`：1 high、1 moderate，退出码 1（已记录为发布阻塞）。
- `scripts/start.ps1 -SkipBuild`：前后端启动成功；健康检查 200，就绪检查 503。

## 证据

- 迁移证据：`backend/tmp/postgres-rehearsal-20260719091336/migration-evidence.json`
- 浏览器/运行证据：`reports/data-freshness-e2e-results.json`
- 部署说明：`docs/production-public-deployment.md`

## 人工检查

1. 打开 `http://127.0.0.1:4101/login`。
2. 未登录直接打开 `http://127.0.0.1:4101/assistant?symbol=600519`，确认跳转到带 `redirect` 参数的登录地址。
3. 检查 `http://127.0.0.1:8001/api/health`，应显示数据库可用、Redis 不可用的降级状态。
4. 检查 `http://127.0.0.1:8001/api/ready`，当前应返回 503 和五个明确 blocker；不能把此状态当作可上线。
