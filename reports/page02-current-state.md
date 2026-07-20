# PAGE-02 当前事实清单

- 路由：`/research-list`，使用 `PageShell` 和服务端 `GET /api/research-list`。
- 已有持久化：`research_items` 含用户、股票、来源、候选批次、候选项、原因、状态、计划周期和备注。
- 已有权限：查询、修改和删除均按 `user_id` 过滤；系统候选引用会校验候选项与股票一致。
- 已有页面：基础来源页签、添加抽屉、分页和单项状态修改；当前仍使用六张大统计卡，缺少来源历史、事件、批量操作、进度与最近变更。
- 已有接口缺口：无来源事件、状态事件、批量操作、服务端关键词/行业/周期筛选、候选快照和跟踪状态汇总。
- 可复用组件：`PageShell`、`TopSearch`、`TabSwitch`、`GlassCard`、Toast、研究/跟踪 API 客户端。
- 参考图：`C:/Users/dazhu/AppData/Local/Temp/codex-clipboard-ab62fa0b-53e2-4305-8e74-79b2f6a410d4.png`。
- 范围：仅 PAGE-02 垂直链路；不修改候选、策略验证、报告、跟踪或驾驶舱主体。
