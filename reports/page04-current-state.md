# PAGE-04｜研究报告当前事实清单

审计时间：2026-07-15（修改前）

## 路由与参考

- 正式列表路由：`/reports`，当前为单页的“个股报告生成三步骤 + 报告列表 + 券商研报索引”布局。
- 正式详情路由：`/reports/{report_id}`，当前为独立 Markdown 报告阅读页。
- 目标图：`C:\Users\dazhu\AppData\Local\Temp\codex-clipboard-b2a6907d-eb4c-4c8a-9fdf-7f12fcbf0ffa.png`。
- 仓库内参考图：`清数/研究报告.png`；该文件为 PNG，供本轮视觉结构核对。

## 已存在的真实后端能力

- `GET /api/reports`：按已登录用户过滤（管理员例外），支持 `report_type`、分页，返回 `items`。
- `GET /api/reports/{id}`：按用户隔离读取，并记录 HTML 查看事件。
- `POST /api/reports/generate`：可生成 `DAILY` 或 `STOCK` 报告；现有请求参数尚未覆盖候选批次和策略验证来源。
- 候选模块另有 `POST /api/candidates/{batch_id}/report`、`POST /api/candidates/items/{item_id}/report`、`POST /api/candidates/backtest-summary/report`，生成时已保存候选批次/候选项快照字段至 `content_json`。
- PDF、PNG 导出接口已经存在，且会记录下载事件；因此本轮不应把 PDF 伪装为“尚未接通”。

## 当前数据模型与接口边界

- `reports` 表已有：用户、股票、报告日期、类型、风格、标题、摘要、Markdown、JSON 快照和创建时间。
- 现有 `report_type` 仍混用 `DAILY`、`STOCK`、`STYLE`、候选端生成的 `DAILY_CANDIDATE`/`STRATEGY`；没有统一的前端正式枚举映射。
- `content_json` 是保存候选批次、候选项、研究日期、策略版本、数据截止和数据状态的已有快照容器；本轮优先复用，避免无必要迁移。
- 列表接口尚不支持状态、日期范围、关键词筛选，也没有统一 `pagination.total_pages` / `data_as_of` 契约。

## 前端现状与可复用部分

- `frontend/src/app/reports/page.tsx` 已有真实列表、真实股票搜索、报告生成、PNG/PDF 下载调用，但页面将生成流程永久占据主布局，且把系统报告与第三方券商资料混为同一入口。
- `frontend/src/app/reports/[id]/page.tsx` 已有真实详情读取和下载动作，但阅读器与列表页视觉、信息层级不一致。
- 可复用：`PageShell`、`TopSearch`、`showToast`、`getReports`/`getReport`/候选报告生成 API、全局侧栏与现有紫色设计令牌。

## 当前关键缺陷

1. 正式报告类型、来源批次、状态和数据截止时间未在列表中形成稳定中文契约。
2. 候选、策略验证报告虽然可由相邻模块生成，但报告中心未按三类正式报告聚合与阅读。
3. 详情页没有从报告列表中的选择状态自然进入，桌面端也没有参考图中的“列表 + 阅读器”并列结构。
4. 当前页面没有预览数据环境隔离规则；不能用前端样本补足正式列表。
5. 旧“券商研报索引”是第三方资料，和本轮三种系统研究报告的定位不一致，需移出正式主视图。

## 本轮保留、删除与不实现

- 保留：用户隔离、报告快照、真实详情读取、真实 PNG/PDF 导出、候选模块报告生成接口。
- 删除（报告中心主视图）：永久三步生成表单、第三方券商研报作为一级页签、技术诊断大卡。
- 不实现：自动交易、报告改写历史快照、虚假行情/收益填充、连续组合净值指标、未有后端任务能力的伪异步进度。
- 若前端预览存在，仅可在 `isolated_acceptance` / `development` / `test` 且 URL 显式带 `preview=1` 时使用，并须显示醒目预览标识；正式路径不得回退预览数据。
