# 《清数智算“A股四大板块总览”真实可视验收与视觉收口报告》

## 1. Git 前后状态
- 开始前分支：`main`
- 开始前提交：`3fd72efec1796a8769906e011c398bff2ab00bd0`
- 工作区在本轮开始前已存在大量无关脏改动，本轮未清理、未回退。
- 本轮实际修改文件：
  - `frontend/src/app/dashboard/page.tsx`
  - `frontend/src/components/dashboard/FourBoardHeroCards.tsx`
  - `frontend/src/components/dashboard/BoardComparisonPanel.tsx`
  - `frontend/src/components/dashboard/TodayStrategySummary.tsx`
  - `frontend/src/components/dashboard/IndustrySentimentPanel.tsx`
  - `frontend/src/components/dashboard/MarketBreadthPanel.tsx`
  - `frontend/src/components/dashboard/ValuationAndActivityPanel.tsx`
  - `frontend/src/components/dashboard/PriorityByBoardPanel.tsx`
  - `backend/app/services/dashboard_four_boards.py`

## 2. 登录方式
- 使用真实本地账号登录，不绕过 `AuthGuard`，不注入 mock token。
- 验收账号：`accept493268 / Accept1234`
- 登录后 `/dashboard` 正常进入，侧边栏为普通用户视图。

## 3. 基线截图
- 已存在并复用本轮前的真实登录态基线截图：
  - `docs/screenshots/four-boards-baseline-1536-viewport.png`
  - `docs/screenshots/four-boards-baseline-1536-full.png`
  - `docs/screenshots/four-boards-baseline-1440-viewport.png`
  - `docs/screenshots/four-boards-baseline-1280-viewport.png`
  - `docs/screenshots/four-boards-baseline-1024-viewport.png`
  - `docs/screenshots/four-boards-baseline-390-viewport.png`

## 4. 参考图差异清单
| 模块 | 参考图目标 | 当前基线问题 | 处理 |
| -- | -- | -- | -- |
| 标题区 | 首屏紧凑、信息诚实 | 独立 warning banner 过高；日期口径混在一起 | 改为紧凑标签行，拆分行情/估值/评分日期 |
| 四张板块卡 | 一行四列、卡片紧凑 | 卡片过高、留白偏大、字段描述偏松 | 压缩 padding、字号和间距，保留核心层级 |
| 策略总结 | 三条短摘要 | 存在“全市场上涨/下跌”错误范围文案 | 改为“四板块范围内上涨/下跌” |
| 请求层 | 仅 four-boards | 开发态首屏存在重复拉取风险 | 增加首屏加载 guard，避免 StrictMode 重复初始化 |
| 登录态 | 普通用户左侧导航 | 基线是 admin 侧边栏 | 改为真实普通用户验收 |

## 5. 本轮修改文件
- 同第 1 节所列 9 个文件。

## 6. 标题区
- 主标题保留为“A股四大板块总览”。
- 副标题明确拆分为：
  - 行情截至 `2026-07-06`
  - 估值截至 `2026-07-07`
  - 评分批次 `2026-07-08`
- 顶部提示不再伪装为统一“数据截至”，避免把 `scoringAsOf` 误解成行情日期。

## 7. 四板块卡
- `1536/1440` 为一行四列。
- `1024` 自动降为两列。
- `390` 为单列。
- 卡片高度已收紧并保持同高。
- `turnoverRateMedian = null` 时显示 `--`，未被错误转成 `0`。

## 8. 板块对比
- 保留四项横向相对分：热度、赚钱效应、交易活跃度、估值压力。
- 文案明确“横向相对分”，并说明估值压力分越高代表相对压力越高。
- 视觉上压缩为紧凑表格，首屏可直接看到完整对比区。

## 9. 策略摘要
- 三段结构保留：市场观察、核心摘要、风险提示。
- 后端真实结构化文案已修正范围描述：
  - 从“全市场上涨 2313 只，下跌 2374 只”
  - 改为“四板块范围内上涨 2313 只，下跌 2374 只”

## 10. 行业情绪
- 标题为“行业与主题情绪”。
- 展示行业名、样本数、等权涨跌幅、上涨占比。
- 不新增主题/概念假数据。

## 11. 涨跌结构
- 标题为“短线涨跌结构”。
- 使用上涨、下跌、平盘、无前收四段。
- 页面未出现“全市场涨跌结构”“涨停/跌停”等假字段。

## 12. 估值与活跃度
- 标题为“估值与活跃度观察”。
- 未回到北向资金、两融、主力资金等不可用字段。
- 市场温度显示为 `46.0 / 100`，未过度保留小数。

## 13. 四板块 Top3
- 标题为“今日优先关注（按板块汇总）”。
- 每板最多 3 只。
- 页面未出现 BUY/SELL/ADD/REDUCE 原始标签。
- 本轮抽查未见 demo、ST、重复股票。

## 14. 数据说明
- 底部说明区压缩为紧凑卡片。
- 继续保留真实口径说明，不扩写无关研究文本。

## 15. 文案范围修复
- 已修复错误范围文案“全市场上涨/下跌”。
- 本轮未发现 `/dashboard` 页面继续使用“全市场”“A股全市场”描述四板块统计。

## 16. 数据单位复核
| 字段 | API 值 | 页面文字 | 结果 |
| -- | --: | -- | -- |
| `equalWeightChangePct` | `-0.5` | `-0.50%` | 正确 |
| `medianChangePct` | `-0.33` | `-0.33%` | 正确 |
| `priceCoverage` | `0.9119...` | `91.2%` | 正确 |
| `scoreCoverage` | `0.913...` | `91.3%` | 正确 |
| `turnoverRateMedian` | `1.58` | `1.58%` | 正确 |
| `turnoverRateMedian=null` | `null` | `--` | 正确 |
| `score` | `66.67` 量级 | 页面圆整显示 | 正确 |

## 17. API 数字勾稽
- 实时接口核对：
  - `boards = 4`
  - `industrySentiment = 6`
  - 每板 `priorityByBoard = 3`
- 页面文本与接口一致：
  - `marketBreadth.upCount = 2313`
  - `marketBreadth.downCount = 2374`
- 页面未发现 `null -> 0` 的错误展示。

## 18. Network
| 请求 | 次数 | HTTP | 是否必要 |
| -- | -: | ---: | -- |
| `/api/auth/me` | 2 | 200 | 必要，登录态校验 |
| `/api/dashboard/four-boards` | 1 | 200 | 必要 |
| `/api/dashboard/four-boards?refresh=true` | 1 | 200 | 必要，刷新按钮 |
| `/api/dashboard/cockpit` | 0 | - | 不应请求 |

- 首屏 `four-boards` 已收敛到单次初始化请求。
- 刷新按钮会额外触发一次 `?refresh=true`。

## 19. Console
- in-app browser `error/warn` 日志为空。
- 未观察到 hydration error、React key warning、NaN、undefined/null 可见输出。

## 20. 响应式
- 最终截图尺寸结果：
  - `1536`: `scrollWidth=1536`
  - `1440`: `scrollWidth=1440`
  - `1280`: `scrollWidth=1280`
  - `1024`: `scrollWidth=1024`
  - `390`: `scrollWidth=390`
- `390` 无页面级横向溢出。
- 残留问题：移动端左上角菜单按钮会轻微挤压标题起始字符，但不影响布局与滚动。

## 21. 最终截图
- `docs/screenshots/four-boards-final-1536-viewport.png`
- `docs/screenshots/four-boards-final-1536-full.png`
- `docs/screenshots/four-boards-final-1440-viewport.png`
- `docs/screenshots/four-boards-final-1280-viewport.png`
- `docs/screenshots/four-boards-final-1024-viewport.png`
- `docs/screenshots/four-boards-final-390-viewport.png`

## 22. 全局回归
- 通过真实登录态烟雾回归：
  - `/dashboard`
  - `/stocks`
  - `/stocks/600519`
  - `/signals`
  - `/pools`
  - `/backtest`
  - `/reports`
- 上述页面均未出现 `Server Error`，`1280` 下未出现页面级横向溢出。

## 23. 后端测试
- `python -m compileall backend/app`：通过
- `python -m pytest backend/tests/test_four_boards_api.py`：失败
- 失败原因：测试使用的本地 DB 缺少 `daily_prices` 表，属于当前测试环境前置条件缺失，不是本轮页面改动引入的新运行时错误。

## 24. 前端 lint/build
- `npm run lint`：通过，存在仓库既有 warning
- `npm run clean`：通过
- `npm run build`：通过

## 25. 剩余问题
- `390px` 标题区首字符被侧边栏按钮轻微遮挡；因 `PageShell/Sidebar` 不在允许修改范围，本轮未继续动全局布局。
- `backend/tests/test_four_boards_api.py` 仍依赖完整本地测试库，当前环境下未绿。

## 26. 最终结论
- `WARN`
- 原因：真实登录态截图、视觉收口、范围文案修复、数据展示一致性、Network/Console/Build 已完成；但仍存在一个受限于允许改动范围的移动端标题轻微遮挡，以及一个当前环境前置数据不完整导致的后端测试失败。

## 27. 直接回答
1. 当前 Dashboard 是否只请求 four-boards API？
是。页面主数据请求只命中 `/api/dashboard/four-boards`，刷新时命中 `/api/dashboard/four-boards?refresh=true`，未见 cockpit。
2. 1536 首屏能看到哪些完整模块？
标题区、完整四板块卡、完整板块对比、完整今日策略总结，以及第三行模块的上半部分。
3. 四张板块卡是否同高？
是。
4. 是否还出现指数点位或成交额？
否。
5. 深证主板 `turnoverRateMedian=null` 时页面显示什么？
显示 `--`。
6. `activityScore` 的 `null` 和 `0` 是否严格区分？
本轮页面未把 `null` 渲染成 `0`；当前真实数据里对比表展示的是有效分值，未观察到错误混淆。
7. “全市场”文案是否全部改为“四板块范围”？
本页相关统计文案已改为“四板块范围内…”，未再看到“全市场上涨/下跌”。
8. `priceAsOf`、`valuationAsOf`、`scoringAsOf` 如何分别展示？
标题副标题直接拆分为“行情截至 / 估值截至 / 评分批次”，顶部标签和底部说明也同步拆分。
9. `marketBreadth` 是否与四板数据完全勾稽？
是，页面展示的上涨 2313、下跌 2374 与 API 一致。
10. Top3 是否存在重复、demo 或 ST 股票？
本轮抽查未发现。
11. 所有百分比单位是否正确？
是。
12. `390px` 是否无横向溢出？
是，`scrollWidth = innerWidth = 390`。
13. Network 是否还有 cockpit 请求？
没有。
14. 最终截图路径是什么？
见第 21 节六张截图路径。
15. 最终结论是 PASS、WARN 还是 FAIL？
`WARN`。
