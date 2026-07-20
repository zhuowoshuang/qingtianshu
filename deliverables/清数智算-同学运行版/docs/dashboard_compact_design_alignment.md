# 清数智算 Dashboard 紧凑化重构前精确数据对齐报告

> 审计日期：2026-07-07 | 模式：只读 | 未修改代码
> Git 前后一致：是（仅新增本报告文件）

---

## 0. 当前组件树

```
/dashboard/page.tsx (client component, 167行)
│
├── PageShell (layout wrapper, 65行)
│   ├── <TopSearch />          ← 搜索框 #1（全功能：debounce、ADATA fallback、下拉列表）
│   ├── {actions}              ← 搜索框 #2（Dashboard 自己的 form，简单跳转 /stocks?keyword=）
│   │   └── <button> 刷新       ← 手动刷新按钮
│   └── title: "今日投研驾驶舱"
│
├── TodayStrategySummary       ← 100% 前端推导模板（无 API 字段支撑）
├── MarketOverviewPanel        ← 独立 API 调用 /api/free-stocks/dashboard/market-brief，当前空态
├── TodaySignalsPanel          ← 信号卡 4 卡片网格
├── PriorityStocksPanel        ← 策略观察卡 3 卡片网格 + STRATEGY_COPY_MAP 硬编码文案
├── SectorMoodPanel            ← 三列布局，mainline/industries 均为空
├── ShortRankingPanel          ← 四榜单，涨跌幅全部为空列表
└── ObservationAndNotePanel     ← 样本观察 + 研究说明双栏
```

### 组件文件清单

| 组件 | 文件路径 | 行数 |
|------|---------|------|
| PageShell | frontend/src/components/layout/PageShell.tsx | 65 |
| TopSearch | frontend/src/components/TopSearch.tsx | 205 |
| TodayStrategySummary | frontend/src/components/dashboard/TodayStrategySummary.tsx | 95 |
| MarketOverviewPanel | frontend/src/components/dashboard/MarketOverviewPanel.tsx | 67 |
| TodaySignalsPanel | frontend/src/components/dashboard/TodaySignalsPanel.tsx | 267 |
| PriorityStocksPanel | frontend/src/components/dashboard/PriorityStocksPanel.tsx | 264 |
| SectorMoodPanel | frontend/src/components/dashboard/SectorMoodPanel.tsx | ~120 |
| ShortRankingPanel | frontend/src/components/dashboard/ShortRankingPanel.tsx | ~75 |
| ObservationAndNotePanel | frontend/src/components/dashboard/ObservationAndNotePanel.tsx | 116 |

---

## 一、两个搜索框来源（精确回答）

| 搜索框 | 位置 | 渲染组件 | 功能 |
|--------|------|---------|------|
| **搜索框 #1** | PageShell 顶部栏右侧 | `<TopSearch />` (205行完整搜索) | debounce 搜索、ADATA 补充源、下拉结果列表、点击跳转个股详情 |
| **搜索框 #2** | Dashboard page.tsx `headerActions` | 内联 `<form>` (14行简易搜索) | 仅 `router.push(/stocks?keyword=xxx)` 跳转股票库 |

**原因**：PageShell 是一个通用布局组件，所有页面都会渲染 `<TopSearch />`。Dashboard 在此基础上又在 `actions` slot 中追加了一个自定义搜索框。

**建议**：删除 Dashboard `headerActions` 中的搜索框（保留 PageShell 自带的 TopSearch），或删除 PageShell 中的 TopSearch 改为仅在需要搜索的页面自行传入。

---

## 二、每个模块当前实际数据量

### 2.1 今日策略总结

| 字段 | 来源 | 是否真实数据 |
|------|------|:---:|
| 市场观察（偏防守/偏积极/中性） | 前端 `deriveMarketView()` 根据 `formal_signal_count` vs `risk_observation_count` 计算 | ❌ 前端推导 |
| 模型观察强度（偏高/偏低/中等） | 同上，`view` 映射 | ❌ 前端推导 |
| stance 说明文字 | 固定模板三选一 | ❌ 模板 |
| 核心观察摘要 | `deriveStrategySummary()` 三选一模板 | ❌ 模板 |
| 风险提示 | 固定文本 | ❌ 模板 |
| 研究日期 | `researchMeta.research_date` | ✅ 真实 |

**结论**：整个组件是**前端从信号计数推导出的模板文案**，API 不提供 `strategySummary` 字段。

### 2.2 市场概览

| 状态 | 详情 |
|---|---|
| 当前数据 | 空（`leaders.length = 0`） |
| 数据来源 | 独立调用 `/api/free-stocks/dashboard/market-brief`（不是 cockpit 接口） |
| 空态展示 | 三行文字"市场指数快照待接入" |
| 可用字段（cockpit） | `meta.latest_trade_date`, `summary.price_symbol_count`, `summary.backtest_sample_count` |

**结论**：当前始终显示空态卡片，占据 1/2 行高。可以从 cockpit 的 `meta` 和 `summary` 提取市场摘要数据替代。

### 2.3 今日重点信号观察

| 指标 | 实际值 |
|---|---|
| API 返回字段路径 | cockpit 数据中通过 `data` prop 传入 TodaySignalsPanel |
| 默认展示条数 | 4 条（grid grid-cols-4） |
| 每张卡字段 | 代码、名称、观察标签、观察分、行业、观察理由、风险提醒、来源徽标、信号日期 |
| 跳转 | "查看全部信号" → `/signals` |

卡片字段占用分析：
- **可保留**：代码、名称、观察标签、观察分、行业
- **可压缩/删除**：观察理由（长文本）、风险提醒（黄色框，重复）、来源徽标+信号日期（底部信息过多）

### 2.4 今日优先关注

| 指标 | 实际值 |
|---|---|
| API `priorityFocus` | 6 条 |
| 默认展示 | 3 条（grid grid-cols-3） |
| 硬编码文案 | `STRATEGY_COPY_MAP` 对 603173/601899/601318 等有专属 fallbackReason/fallbackRisk |
| 每卡字段 | 策略标签、名称、代码、行业、概念、观察分、入池逻辑、优势字段、风险提醒、评分摘要 |
| 跳转 | 点击卡片 → 个股详情页；"全部策略观察池" → `/pools` |

**是否可压缩**：每张卡当前展示 10+ 行信息，可压缩为 4-5 行（代码+名称+标签、行业、观察分、一行摘要）。

### 2.5 行业与板块情绪

| 指标 | 实际值 |
|---|---|
| `sectorSentiment.industries` | **空列表（0 条）** |
| `sectorSentiment.main_lines` | **空列表（0 条）** |
| `sectorSentiment.market_temperature` | `{label: "中性偏冷", up_ratio: 0.33}` |
| `sectorSentiment.industry_count` | 0 |
| 当前展示 | 三列布局（主线板块 / 情绪分布 / 板块温度）——全部为空 |

**结论**：此模块**几乎完全空数据**。仅 `market_temperature` 有一个 label。

### 2.6 短线涨跌排行

| 榜单 | 数据条数 |
|---|---|
| 近3日涨幅 TOP3 | **0 条** |
| 近3日跌幅 TOP3 | **0 条** |
| 近5日涨幅 TOP3 | **0 条** |
| 近5日跌幅 TOP3 | **0 条** |
| `meta.filteredAbnormalCount` | 7190 |

**结论**：所有四个榜单**全部为空列表**。仅显示"异常样本已过滤 7190 条"的黄色警告。

### 2.7 样本观察 + 研究说明

| 指标 | 实际值 |
|---|---|
| 完整链路样本 | 10 |
| 风险观察样本 | 67 |
| 演示样本 | 700 |
| 跳转 | "查看" → `/stocks`，"/signals?section=risk"，"查看演示" |
| 研究说明 | 固定模板文段 + 日期信息 |

---

## 三、API 数据契约总表

| 字段路径 | 类型 | 当前值 | 可能为空 | 前端使用组件 | 是否真实计算 |
|---|---|---|---|---|---|
| `meta.generated_at` | string | 有值 | 否 | 全部 | ✅ |
| `meta.signal_date` | string | "2026-07-03" | 否 | TodayStrategySummary, ObservationAndNote | ✅ |
| `meta.data_mode` | string | "real_small_sample" | 否 | 无 | ✅ |
| `summary.real_score_count` | int | 67 | 否 | TodayStrategySummary(derive) | ✅ |
| `summary.risk_observation_count` | int | 67 | 否 | TodayStrategySummary(derive) | ✅ |
| `summary.formal_signal_count` | int | **0** | 否 | TodayStrategySummary(derive) | ✅ |
| `sectorSentiment.market_temperature` | dict | `{label, up_ratio}` | 否 | SectorMoodPanel | ✅ |
| `sectorSentiment.industries` | list | **[] 空** | 是 | SectorMoodPanel | ✅ |
| `sectorSentiment.main_lines` | list | **[] 空** | 是 | SectorMoodPanel | ✅ |
| `shortRankings.gainers3d` | list | **[] 空** | 是 | ShortRankingPanel | ✅ |
| `shortRankings.losers3d` | list | **[] 空** | 是 | ShortRankingPanel | ✅ |
| `shortRankings.gainers5d` | list | **[] 空** | 是 | ShortRankingPanel | ✅ |
| `shortRankings.losers5d` | list | **[] 空** | 是 | ShortRankingPanel | ✅ |
| `shortRankings.meta.filteredAbnormalCount` | int | 7190 | 否 | ShortRankingPanel | ✅ |
| `priorityFocus` | list | **6 条** | 否 | PriorityStocksPanel | ✅ |
| `sampleObservation.core_ready_count` | int | 10 | 否 | ObservationAndNote | ✅ |
| `sampleObservation.risk_observation_count` | int | 67 | 否 | ObservationAndNote | ✅ |
| `sampleObservation.demo_count` | int | 700 | 否 | ObservationAndNote | ✅ |
| `researchMeta.research_date` | string | 有值 | 否 | TodayStrategySummary, ObservationAndNote | ✅ |
| **`strategySummary`** | — | **字段不存在** | — | TodayStrategySummary(前端推导) | ❌ |
| **`marketOverview`** | — | **字段不存在** | — | MarketOverviewPanel(独立API) | ❌ |
| **`riskObservationSamples`** | list | **[] 空** | 是 | — | — |
| **`demo_entry`** | dict | **空** | 是 | ObservationAndNote | ❌ |

---

## 四、前端模板/推导文案清单

| 位置 | 内容 | 类型 |
|---|---|---|
| TodayStrategySummary: `deriveMarketView()` | "偏防守/中性/偏积极"判断 | 前端推导（基于 signal count 比） |
| TodayStrategySummary: `deriveStrategySummary()` | 三选一模板摘要 | 模板 |
| TodayStrategySummary: stance 文字 | "当前模型口径偏防守..." 三选一 | 模板 |
| TodayStrategySummary: 风险提示 | 固定一段文字 | 硬编码 |
| TodayStrategySummary: 免责声明 | 固定一段文字 | 硬编码 |
| PriorityStocksPanel: `STRATEGY_COPY_MAP` | 603173/601899/601318 等专属文案 | 硬编码 fallback |
| PriorityStocksPanel: `FALLBACK_STRATEGY` | 通用 fallbackReason/fallbackRisk | 硬编码 |
| MarketOverviewPanel: 空态文字 | "市场指数快照待接入" 三行 | 硬编码 |
| ObservationAndNote: 研究说明 | 固定文段 | 硬编码 |

---

## 五、当前样式体系

| 样式项 | 当前值 | 使用位置 |
|---|---|---|
| 页面 max-width | 1500px | PageShell |
| 页面 padding | py-5 px-6 (20px/24px) | PageShell |
| section gap | space-y-5 (20px) | PageShell children wrapper |
| 模块间 gap | gap-4 (16px) | page.tsx grid |
| card padding | p-5 (20px) | 所有 section |
| card radius | rounded-2xl (16px) | 所有 section |
| card border | border border-slate-100 | 所有 section |
| card shadow | shadow-sm | 所有 section |
| 标题字号 | text-base font-semibold (16px) | 所有 section h2 |
| Sidebar 宽度 | w-60 (240px) / collapsed w-16 (64px) | Sidebar |
| 左竖线装饰 | w-1 h-5 bg-primary-500 rounded-full | 所有 section 标题左侧 |
| 搜索框宽度 | max-w-xl (576px) | TopSearch |

**结论**：全站使用 Tailwind，有统一的 section card 样式（但未抽取为公共组件，每个模块手写了 className）。Sidebar 240px + 页面 1500px 主内容。

---

## 六、响应式断点

| 视口 | 当前布局 | 问题 |
|---|---|---|
| 1536px (2xl) | 全宽 1500px，正常 | 无 |
| 1440px | 正常 | 无 |
| 1280px | Sidebar 240px + 1040px 内容，4卡→2卡 | 信号卡换行 |
| 1024px (lg) | 4卡→2卡，3卡→2卡，双列→单列 | 良好 |
| 768px (md) | 侧边栏隐藏（mobile toggle） | 可用 |
| 375px | 未专门适配 | 可读性差 |

**本轮建议**：只优化桌面 1280px+。

---

## 七、交互与路由

| 按钮/交互 | 文字 | 目标 | 是否正常 |
|---|---|---|---|
| 搜索框 #1 (TopSearch) | placeholder（搜索股票…） | 弹出下拉 → 点击跳转 `/stocks/{symbol}` | ✅ |
| 搜索框 #2 (headerActions) | "搜索股票代码 / 名称" | 跳转 `/stocks?keyword=xxx` | ✅（但冗余） |
| 刷新 | 图标按钮 | 重新调用 `getDashboardCockpit()` | ✅ |
| 查看全部信号 | "查看全部信号" | `/signals` | ✅ |
| 全部策略观察池 | "全部策略观察池" | `/pools` | ✅ |
| 信号卡点击 | — | 无（卡不可点击） | — |
| 策略卡点击 | 整张卡 | `router.push(item.detailUrl)` | ✅ |
| 样本观察"查看"按钮 | "查看" | `/stocks`, `/signals?section=risk` | ✅ |

---

## 八、构建状态

- `npm run build`：✅ 通过
- `npm run lint`：未运行（无 typecheck script）
- Console：未在浏览器检查（后端未启动完整验证）

---

## 九、组件压缩判断表

| 组件 | 是否可直接压缩 | 建议 |
|---|---|---|
| PageShell 重复搜索框 | ✅ 删除 Dashboard 端 | 删除 page.tsx:75-88 的 `headerActions` 搜索 form |
| TodayStrategySummary | ⚠️ 可压缩但需重写 | 当前 4 个 section 每段都有标题+正文+免责，可压缩为三列摘要 + 一行风险提示 |
| MarketOverviewPanel | ✅ 可直接压缩 | 当前固定显示空态占半行，改为从 cockpit meta 提取摘要 |
| TodaySignalsPanel | ⚠️ 可压缩布局 | 减少每卡字段数：去理由长文本、合并风险提醒、去底部来源行 |
| PriorityStocksPanel | ⚠️ 可压缩布局 | 3 卡→减少字段：代码+名称+标签+行业+观察分+一行摘要 |
| SectorMoodPanel | ❌ 数据全空 | 数据不足，不能压缩——应该缩小为一行温度摘要 |
| ShortRankingPanel | ❌ 数据全空 | 四榜全为 0 条，应缩小为一行状态说明，不占大卡片 |
| ObservationAndNote | ✅ 可直接压缩 | 当前已较紧凑，可微调空间小 |

---

## 十、下一轮修改文件清单

| 文件 | 改动 | 是否需要后端 |
|---|---|---|
| `frontend/src/app/dashboard/page.tsx` | 删除 headerActions 搜索框、调整模块顺序 | ❌ 不需要 |
| `frontend/src/components/dashboard/TodayStrategySummary.tsx` | 压缩为三列摘要 + 一行风险提示 | ❌ 不需要 |
| `frontend/src/components/dashboard/MarketOverviewPanel.tsx` | 改为从 cockpit 摘要/不显示空态或改为紧凑状态卡 | ❌ 不需要 |
| `frontend/src/components/dashboard/TodaySignalsPanel.tsx` | 压缩卡片字段（去理由、合并风险） | ❌ 不需要 |
| `frontend/src/components/dashboard/PriorityStocksPanel.tsx` | 3卡→紧凑卡（5行） | ❌ 不需要 |
| `frontend/src/components/dashboard/SectorMoodPanel.tsx` | 空数据时缩小为一行摘要 | ❌ 不需要 |
| `frontend/src/components/dashboard/ShortRankingPanel.tsx` | 空数据时缩小为一行状态 | ❌ 不需要 |
| `frontend/src/components/dashboard/ObservationAndNotePanel.tsx` | 微调间距 | ❌ 不需要 |

---

## 十一、最终结论

```text
PASS：数据和组件结构足够，下一轮可直接按目标图重构。
```

**理由**：
1. 所有 API 字段结构清晰，前端数据绑定明确
2. 需要调整的组件皆为纯前端 JSX/CSS 修改
3. **不需要任何后端变更**
4. 当前空态组件（SectorMoodPanel/ShortRankingPanel/MarketOverviewPanel）可直接缩小为紧凑状态卡，不依赖后端补数据
5. 唯一需要处理的是两个搜索框去重——删除 Dashboard 端的简易搜索即可

### 重构风险

| 风险 | 等级 | 说明 |
|---|---|---|
| 策略摘要丢失 | 低 | TodayStrategySummary 99% 模板推导，压缩不影响真实性 |
| 信号卡片信息丢失 | 低 | 只删除理由长文本（用户可在详情页查看） |
| 空数据模块消失 | 无 | 空态模块缩小而非删除 |
| 构建失败 | 低 | 纯 CSS/JSX 改动，类型安全 |

---

*本报告只读审计，未修改代码。所有数据来源于 2026-07-07 的 `/api/dashboard/cockpit` 实际响应。*
