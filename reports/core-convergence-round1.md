# 清数智算第一轮核心收敛改造记录

## 状态

`partially_completed`。核心语义改造、迁移、测试和构建已完成；尚未执行真实浏览器逐页验收，因此不能标记 `completed_verified`。

## 本轮修改

- 新增评分与信号可信度字段：`calculation_mode`、`completeness_score`、`missing_fields`、`batch_id`、`as_of`，信号增加 `signal_scope=research_only`。
- 新增 Alembic 迁移 `1a2b3c4d5e6f`。历史分类只依赖数据库中可验证的价格、财务、技术、估值和来源字段，不修改评分数值。
- `full_fundamental`、`partial_fundamental`、`price_driven`、`insufficient`、`demo`、`unknown` 贯通评分写入、信号写入和核心 API。
- 非完整基本面模式不生成 BUY/ADD；行情驱动结果只显示为观察，仓位和价格执行字段清零。用户展示标签统一为重点研究、持续观察、风险观察、数据不足。
- 股票列表、个股详情、信号、策略池、报告、回测页面接入 `DataStatusPanel`；演示信号按钮隐藏，正式导航继续只保留 `/stocks` 作为股票入口，旧 `/free-stocks` 路由未删除。

## 迁移与统计

迁移前 Alembic 版本：`f8c2d3e4a5b6`；迁移后：`1a2b3c4d5e6f`。已在本地 SQLite 上执行 downgrade/upgrade 回滚路径验证，数据库结构恢复成功。回滚快照位于仓库外：`F:\tools\融资衔-db-backups\stock_agent_after_credibility_migration.db`。

迁移后评分分类：`full_fundamental=793`、`partial_fundamental=261`、`price_driven=4226`、`insufficient=0`、`demo=0`、`unknown=0`。这些统计只反映当前可追溯字段，不代表策略有效性。

## 真实验证结果

- `python -m compileall -q app`：通过。
- `alembic downgrade f8c2d3e4a5b6`：通过。
- `alembic upgrade head`：通过。
- `python -m pytest -q`：`346 passed, 2 skipped, 15 warnings`。
- `npm test -- --run`：`8 passed`。
- `npm run lint`：退出码 0，5 条既存 warning（admin/backtest hook、reports/Sidebar img）。
- `npm run typecheck`：通过，本轮补充了该脚本。
- `npm run build`：通过，Next.js 14.2.5，15 routes。

## 未完成与人工验收

- 尚未使用真实登录态浏览器逐页点击、截图和记录 Network，因此不声称浏览器验收完成。
- 仍需在 `/stocks`、`/stocks/{symbol}`、`/signals`、`/pools`、`/reports`、`/backtest` 检查失败/空态/部分数据/过期状态，以及所有页面的 `as_of` 和 `batch_id` 是否一致。
- 尚未接入 QMT、自动交易、策略商城，也未新增任何绩效承诺或回测收益。
- 数据覆盖不足仍是产品事实：当前多数评分是 `price_driven`，不能向用户宣称完整基本面结论。
