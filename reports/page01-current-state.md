# PAGE-01 今日候选：修改前事实清单

## 路由与页面

- 正式路由：`/candidates`。
- 页面实现：`frontend/src/app/candidates/page.tsx`。
- 修改前结构：`PageShell` 标题、`DataStatusPanel` 大型技术状态卡、批次/模式/历史回放控制、候选卡片、底部风险说明。

## 真实后端链路

- 当前批次：`GET /api/candidates`、`GET /api/candidates/today`。
- 历史回放：`GET /api/candidates/replay?research_date=&portfolio_mode=`。
- 批次表：`candidate_batches`；候选表：`candidate_items`；情景表：`horizon_scenarios`；到期结果：`realized_outcomes`。
- 加入研究清单：`POST /api/research-list`，来源为 `system_candidate` 时必须传递批次和候选项。
- 加入模拟跟踪：`POST /api/tracking`，保存候选批次、候选项及 `tracking_type=simulated_position`。
- 研究摘要：`POST /api/candidates/items/{item_id}/report`。

## 可复用与缺口

- 可复用：`PageShell`、Toast、候选 API 客户端、研究清单与跟踪 API 客户端、Lucide 图标。
- 必须删除：页面内本地 `watching`/`simulated` 假状态，以及占据主视觉的大型 `DataStatusPanel`。
- 当前 API 不提供独立主线观点、搜索候选或严格“未生成”状态；页面会如实显示“未形成可验证结论”、不生成占位观点，并将无批次结果显示为 `not_generated`。
- 当前历史回放接口会按日期查询对应批次；本页不使用当前批次替代历史批次。

## 参考图

- 实际路径：`C:\Users\dazhu\Desktop\校园宣传视频\清数\今日候选.png`。
- 视觉要点：浅灰底、紧凑紫色强调、顶部六项状态栏、日期回放工具行、主线判断横卡、双列候选卡与底部风险提示。
