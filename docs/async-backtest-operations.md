# 异步回测发布与回滚

## 发布顺序

1. 对数据库做平台级备份。
2. 执行 `alembic upgrade head`，确认版本为 `f8c2d3e4a5b6`。
3. 启动 Redis，要求开启 AOF，Redis 不对公网暴露端口。
4. 启动 API 和 `python -m app.commands.run_backtest_worker`。
5. 确认 Worker 已持续写入 Redis 心跳。
6. 管理员通过 `PUT /api/settings/runtime` 将 `runtime.async_backtest_enabled` 设为 `true`。
7. 确认 `/api/ready` 返回 HTTP 200 后再接入流量。

启用异步开关前，接口仍执行原有同步回测。开关开启但 Redis 或 Worker 不可用时，系统拒绝新异步任务，不回退到进程内队列。

## 状态与恢复

- 合法主状态：`pending -> running -> completed/failed/cancelled`。
- Redis 使用待处理队列和 processing 队列。任务完成后才从 processing 确认删除。
- Worker 启动和运行期间会恢复心跳过期任务；重试次数由任务的 `max_attempts` 限制。
- 用户取消 pending 任务时立即进入 `cancelled`；running 任务在计算检查点停止。

## 回滚

1. 先将 `runtime.async_backtest_enabled` 设为 `false`，停止产生新异步任务。
2. 等待 running 任务完成或调用取消接口。
3. 停止 Worker；API 保持同步兼容路径。
4. 本次数据库变更只新增可空字段和带常量默认值字段，旧应用可忽略这些字段。
5. 不建议在紧急回滚中执行 downgrade 删除字段；稳定后另行 contract。
