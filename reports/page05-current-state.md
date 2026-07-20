# PAGE-05 当前状态审计

审计时间：2026-07-15
路由：/tracking

| 项目 | 当前事实 | 结论 |
|---|---|---|
| 页面组件 | frontend/src/app/tracking/page.tsx，单文件页面 | 需要拆分展示层 |
| 真实数据 | GET /api/tracking，按当前登录用户过滤 | 已接通、数据可能为空 |
| 数据模型 | tracking_records：用户、候选批次/候选项、跟踪方式、模拟字段、复盘状态与结论 | 不含独立风险/复盘事件表 |
| 写入接口 | POST/PATCH/DELETE /api/tracking | 创建、修改和删除已接通；删除当前为物理删除 |
| 结果回填 | POST /api/tracking/outcomes/backfill | 可回填已到期结果；返回数量 |
| 用户隔离 | 后端查询和更新均以 user_id 条件约束 | 已有后端边界 |
| 七个页签 | 仅以客户端过滤同一列表；风险页按负结果模拟 | 业务层表达不足 |
| 空状态 | 全部使用同一空状态组件 | 无法体现工作流 |
| 搜索 | 页面无跟踪列表内搜索和 URL 同步 | 缺失 |
| 预览 | 当前不存在受控预览数据 | 缺失 |
| 跟踪删除 | 页面垃圾桶调用 DELETE | 不符合软归档要求 |

## 当前真实字段

TrackingRecord 提供 tracking_type、候选批次关联、模拟入场字段、review_status、review_conclusion 与 T+3/T+5/T+10 结果状态；当前列表不提供独立风险事件、复盘事件或逐周期数值。

## 本轮实施边界

修改：/tracking 页面、其新增 features/tracking 展示与预览模块、跟踪 API 客户端类型（如需）。
不修改：今日候选、研究清单、策略验证、研究报告、全市场研究库和设置中心页面主体。

## 预览边界

仅在 development、test、isolated_acceptance 环境接受 ?preview=1。预览数据存在于前端内存，不请求或写入正式跟踪接口，不计入正式统计。
