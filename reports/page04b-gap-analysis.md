# PAGE-04B 差距分析

## 代码与 API 事实

- `/reports` 使用列表加阅读器；详情为稳定路由 `/reports/{report_id}`。
- 左侧导航的 href 是 `/reports`。
- `GET /api/reports` 已按用户过滤，新增 `archived` 查询条件；`DELETE /api/reports/{id}` 仅写入 `is_archived` 与 `archived_at`，不删除快照和事件。
- 详情继续从 `reports.content_markdown` 与 `content_json` 返回生成时持久化内容；重新生成沿用新建 `Report` 记录的既有行为。

## 数据库事实

- 原 reports 表没有归档字段。
- 本轮迁移 `a1b2c3d4e5f6` 增加 `is_archived`、`archived_at`、`updated_at` 及索引；已在隔离 SQLite 升级、回退、再升级。

## 浏览器事实与根因

- 独立 Playwright Chromium 在真实普通用户会话中：`/backtest` 左侧链接 href 为 `/reports`，点击后的 URL 是 `http://127.0.0.1:4101/reports`。
- 因此上一轮“无法跳转”不是产品路由或鉴权问题，而是应用内自动化标签的控制限制。
- 新生产前端和后端已重启后再验收。

## 本轮未扩展

- 未修改其他页面主体；未增加报告类型；未物理删除报告。
- 页面归档筛选 UI 尚未完成，后端 `archived=true` 契约与专项测试已具备。
