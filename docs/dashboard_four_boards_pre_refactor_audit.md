# 清数智算 Dashboard 改造为"A股四大板块总览页"前置审计报告

> 审计日期：2026-07-07 | 模式：只读 | 未修改任何代码
> Git commit：3fd72ef | 分支：main | Git 前后一致：是

---

## 1. Git 状态与本轮只读声明

本轮全程只读：
- ✅ 未修改任何文件
- ✅ 未写数据库
- ✅ 未新增接口
- ✅ 仅执行代码搜索、API 调用、数据库只读查询
- Git 前后一致（仅新增本报告）

---

## 2. 当前 Dashboard 组件树

```
/dashboard/page.tsx
├── PageShell (title="今日投研驾驶舱")
│   ├── <TopSearch />          ← 全局搜索
│   └── {actions}              ← 刷新按钮
├── TodayStrategySummary       ← 前端模板推导（偏防守/中性/偏积极）
├── MarketOverviewPanel        ← 独立 API /api/free-stocks/dashboard/market-brief（当前空态）
├── TodaySignalsPanel          ← 信号观察 4 卡片
├── PriorityStocksPanel        ← 今日优先关注 3 卡片 + STRATEGY_COPY_MAP 硬编码文案
├── SectorMoodPanel            ← 行业情绪（industries/main_lines 均为空）
├── ShortRankingPanel          ← 短线涨跌排行（3-4 榜单，当前有真实数据）
└── ObservationAndNotePanel     ← 样本观察 + 研究说明
```

### 当前模块复用性判断

| 当前模块 | 数据来源 | 可复用 | 复用方式 | 主要问题 |
|---|---|---|---|---|
| TodayStrategySummary | 100% 前端模板推导 | ⚠️ | 改文案，换数据源 | 无真实策略摘要，需接入 4 板块聚合数据 |
| MarketOverviewPanel | /api/free-stocks/dashboard/market-brief | ✅ | 布局直接复用 | 当前恒定空态，可改为 4 板块指数卡片 |
| TodaySignalsPanel | cockpit priorityFocus | ⚠️ | 布局可复用 | 当前是 signal 语义，需改为"今日优先关注"语义 |
| PriorityStocksPanel | cockpit priorityFocus | ✅ | 布局可复用 | 当前 3 卡不分板，需按 4 板块各取 Top3 |
| SectorMoodPanel | cockpit sectorSentiment | ⚠️ | 布局可复用 | 当前 industries/main_lines 为空，需后端补聚合 |
| ShortRankingPanel | cockpit shortRankings | ✅ | 布局直接复用 | 数据已真实可用 |
| ObservationAndNotePanel | cockpit sampleObservation | ⚠️ | 缩小为 footer | 当前两栏过大 |
| PageShell | — | ✅ | 直接复用 | 改 title 为"A股四大板块总览" |

---

## 3. 目标页 7 大模块拆解

| 模块 | 目标功能 | 当前系統是否有数据基础 |
|---|---|---|
| 1. 页面标题区 | "A股四大板块总览" + 数据截至日期 + 搜索 + 刷新 | ✅ PageShell 直接复用 |
| 2. 四大板块卡片 | 指数点位/涨跌幅/成交额/涨跌家数/情绪标签/迷你图 | ⚠️ 部分：指数有3/4，涨跌家数可聚合，迷你图不可做 |
| 3. 板块对比与市场温度 | 4维度横向对比 + 策略总结 | ❌ 需要新增后端聚合逻辑 |
| 4. 行业与主题情绪 | 行业热度+情绪值 | ⚠️ 行业可做，主题数据源不支持 |
| 5. 短线涨跌结构 | 涨/跌/平/停 结构环图 | ⚠️ 可聚合计算，无涨停跌停真实数据 |
| 6. 资金与风格观察 | 北向/两融/主力/风格/热度分 | ❌ 系统无这些数据源 |
| 7. 今日优先关注（按板块） | 4板×3只 | ⚠️ 评分有，但需后端按板分组聚合 |

---

## 4. 四大板块识别能力审计

### 识别规则：symbol 前缀

| 板块 | 识别规则 | 股票数 | 数据可信 | 备注 |
|---|---|---|---|---|
| 上证主板 | symbol LIKE '600%' OR '601%' OR '603%' OR '605%' | **1,703** | ✅ 高 | exchange=SH |
| 深证主板 | symbol LIKE '000%' OR '001%' OR '002%' OR '003%' OR '004%' | **1,499** | ✅ 高 | exchange=SZ |
| 创业板 | symbol LIKE '300%' OR '301%' | **1,399** | ✅ 高 | exchange=SZ |
| 科创板 | symbol LIKE '688%' | **609** | ✅ 高 | exchange=SH |
| 其他 | 其余 A 股 | **396** | — | 含北交所(920xxx)、689xxx、302xxx 等 |

**结论：当前可稳定识别四大板块。** 使用 symbol 前缀即可，不需要额外字段。396 只"其他"应单独归类为"北交所/其他"。

### Scoring 覆盖

| 板块 | 股票数 | 有真实评分 | 覆盖率 | 平均分 |
|---|---|---|---|---|
| 上证主板 | 1,703 | 1,655 | 97% | 47.1 |
| 深证主板 | 1,499 | 1,700 | 113%* | 42.6 |
| 创业板 | 1,399 | 1,568 | 112%* | 41.9 |
| 科创板 | 609 | 225 | **37%** | 41.8 |

*深证主板和创业板评分数 > 股票数，说明存在多期评分记录。

**关键风险：科创板仅 37% 评分覆盖，优先关注 Top3 可能样本不足。**

---

## 5. 四大板块卡片字段可得性

| 目标字段 | 当前存在 | 来源 | 需新增聚合 | 风险 |
|---|---|---|---|---|
| 指数点位（上证） | ✅ | market_index_snapshots, sh.000001 | 否 | 最新日期 07-02（延迟 5 天） |
| 指数点位（深证） | ✅ | market_index_snapshots, sz.399001 | 否 | 同上 |
| 指数点位（创业板） | ✅ | market_index_snapshots, sz.399006 | 否 | 同上 |
| 指数点位（科创50） | ❌ | **不存在** | 需新增数据源 | sh.000688 未接入 |
| 日涨跌幅 | ✅ | market_index_snapshots.change_pct | 否 | 同上 |
| 成交额 | ✅ | 从 daily_prices.turnover 按板聚合 | **需后端聚合** | turnover 字段多数为 NULL |
| 上涨家数 | ✅ | 按板聚合 daily_prices（close>open） | **需后端聚合** | 已证明可行（2026-07-06 数据验证通过） |
| 下跌家数 | ✅ | 同上（close<open） | **需后端聚合** | 同上 |
| 板块情绪标签 | ⚠️ | 可基于 up_ratio + avg_change 推导 | **需后端聚合** | 当前 market_temperature 仅全市场级 |
| 微型趋势图 | ❌ | **不建议本轮做** | — | 无真实 sparkline 组件，数据量够但性价比低 |

**已证明可聚合的板块数据（2026-07-06）**：

| 板块 | 有行情股票 | 上涨 | 下跌 |
|---|---|---|---|
| 上证主板 | 1,635 | 687 | 902 |
| 深证主板 | 1,494 | 546 | 902 |
| 创业板 | 1,398 | 332 | 1,057 |
| 科创板 | 224 | 53 | 171 |

---

## 6. 板块对比与市场温度可得性

| 指标 | 可计算 | 候选口径 | 所需字段 | 风险 |
|---|---|---|---|---|
| 热度 | ✅ | up_ratio + (成交量/近N日平均成交量) | daily_prices daily | 需后端聚合按板计算 |
| 赚钱效应 | ✅ | avg_change_pct + profit_stock_ratio | daily_prices.close | 同上 |
| 成交活跃度 | ✅ | 当日成交股数 / 近N日平均成交股数 | daily_prices.volume | volume 有值，可靠 |
| 估值压力 | ✅ | avg(PE)/avg(PB) per board | daily_prices.pe/pb | PE覆盖约93%（A股） |

---

## 7. 行业与主题情绪可得性

| 字段 | 存在 | 来源 | 说明 |
|---|---|---|---|
| 行业字段 | ✅ | stocks.industry + stock_industry_snapshots | 5,532 只股票有申万/东财行业 |
| 概念/主题 | ⚠️ | concept_mapping.json（本地静态映射） | 非真实动态概念数据 |
| 行业平均涨跌幅 | ✅ | 按 industry 聚合 daily_prices | 需后端聚合 |
| 行业热度/情绪 | ⚠️ | 可基于 up_ratio 推导 | 算法可行 |
| 主题热度 | ❌ | **不支持** | 无真实主题数据源 |

**建议**：下一轮先只做行业，不做主题。将"行业与主题情绪"改名为"行业与板块情绪"。

---

## 8. 短线涨跌结构可得性

| 结构项 | 可得性 | 计算方式 | 风险 |
|---|---|---|---|
| 上涨家数 | ✅ | daily_prices close>open | 直接可得 |
| 下跌家数 | ✅ | daily_prices close<open | 直接可得 |
| 平盘家数 | ✅ | daily_prices close=open | 直接可得 |
| 涨停家数 | ❌ | **无真实涨停数据** | 不能用 pct_chg 近似（不同板块/ST 阈值不同） |
| 跌停家数 | ❌ | **无真实跌停数据** | 同上 |
| 总家数 | ✅ | active stocks count | 直接可得 |
| 圆环图 | ⚠️ | recharts PieChart 可复用 | 前端已有 recharts 能力 |

**注意**：涨停/跌停是精准证券规则概念（10%/20% 等不同板块不同阈值），不可用涨跌幅近似。建议本轮只展示"涨/跌/平"三项结构，不标"涨停/跌停"。

---

## 9. 资金与风格观察可得性

| 字段 | 存在 | 能推导 | 建议 |
|---|---|---|---|
| 北向资金净流入 | ❌ | ❌ | **暂不展示**，标注"待接入" |
| 两融余额 | ❌ | ❌ | **暂不展示** |
| 主力资金净流入 | ❌ | ❌ | **暂不展示** |
| 市场风格（成长/价值） | ❌ | ❌ | **暂不展示** |
| 大盘风格 | ❌ | ❌ | **暂不展示** |
| 市场热度分值 | ⚠️ | 可自定义计分 | 基于涨跌比+成交量+板块情绪综合分 |

**建议**：此模块本轮完全移除。当前系统无任何资金流向数据表。不要伪造。

---

## 10. 今日优先关注按板块分组可行性

**当前 priorityFocus 数据**：API 返回 6 只，全部 A 股，score 68-69。

**按四大板块各取 Top3 的可行性**：

| 板块 | 已评分股票 | 可直接取 Top3 | 数据风险 |
|---|---|---|---|
| 上证主板 | 1,655 | ✅ | 样本充足 |
| 深证主板 | 1,700 | ✅ | 样本充足 |
| 创业板 | 1,568 | ✅ | 样本充足 |
| 科创板 | 225 | ⚠️ 样本偏少但可行 | 可能评分质量不如主板 |

**需要新增后端聚合**：当前 priorityFocus 是全市场 Top N，没有按板分组。需要新增"按四大板块各取 Top 3"的聚合查询。

---

## 11. 真实 API 清单

| API | 方法 | 作用 | 被哪个前端组件使用 |
|---|---|---|---|
| /api/dashboard/cockpit | GET | 驾驶舱聚合（meta/summary/sectorSentiment/shortRankings/priorityFocus/sampleObservation） | 全部 dashboard 组件 |
| /api/dashboard/cockpit?include_demo=true | GET | 同上+演示样本 | — |
| /api/free-stocks/dashboard/market-brief | GET | 市场概览（观察池摘要） | MarketOverviewPanel |
| /api/stocks | GET | 股票库列表（含评分） | — |
| /api/signals | GET | 信号列表 | TodaySignalsPanel(间接) |
| /api/free-stocks/data-source/status | GET | 数据源状态 | — |

---

## 12. 数据库覆盖情况

| 表 | 总行数 | 覆盖股票 | 最新日期 | 备注 |
|---|---|---|---|---|
| stocks | 8,390 | 8,390 | — | A股 5601 只有效 |
| daily_prices | 685,094 | 4,757 | 2026-07-07 | 部分日有 4753 只 |
| stock_scores | 5,150 (real) | — | — | A股 5150 条真实评分 |
| stock_industry_snapshots | 5,532 | 5,532 | — | 申万行业分类 |
| market_index_snapshots | 84 | 4 指数 | 2026-07-02 | 上证/深证/创业板/沪深300 |
| market_breadth_snapshots | **0** | 0 | — | 空表 |
| valuation_snapshots_staging_v2 | 5,533 | 5,533 | — | PE/PB/市值 |

---

## 13. 三分类判断

### A. 纯前端可完成

- 布局改版（PageShell 复用）
- 4 板块卡片重排
- 现有组件布局复用（StrategySummary、MarketOverview、ShortRanking）
- 页面标题和数据日期展示

### B. 需要后端新增聚合，但不需要新抓数据

- **4 板块级别聚合**：上涨/下跌家数、平均涨跌幅、成交额、热度分
- **按板分组的今日优先关注 Top 3**
- **行业情绪聚合**：按 industry 分组计算涨跌幅/情绪
- **涨跌结构聚合**：全市场涨/跌/平统计
- **市场热度分值**：基于涨跌比+成交量综合计算
- **板块情绪标签**：基于 up_ratio 分层映射

### C. 需要新增数据源或暂时无法实现

- 科创板指数（科创50 sh.000688 未接入）
- 北向资金净流入/流出
- 两融余额
- 主力资金
- 涨停/跌停真实数据
- 真实概念/主题热度
- 市场风格（成长/价值/大盘/小盘）

---

## 14. 下一轮最少需要改哪些文件

### 后端（新增聚合 API）

| 文件 | 改动 |
|---|---|
| backend/app/api/dashboard.py | 新增 /api/dashboard/four-boards 端点 |
| backend/app/services/dashboard_cockpit.py | 新增 4 板块聚合函数 |

### 前端（改造现有 Dashboard）

| 文件 | 改动 |
|---|---|
| frontend/src/app/dashboard/page.tsx | 新增 4 板块卡片区、替换模块顺序 |
| frontend/src/components/dashboard/MarketOverviewPanel.tsx | 改为 4 板块指数卡片 |
| frontend/src/components/dashboard/TodayStrategySummary.tsx | 改为基于真实板块数据 |
| frontend/src/components/dashboard/PriorityStocksPanel.tsx | 按 4 板分组展示 Top3 |
| frontend/src/components/dashboard/ObservationAndNotePanel.tsx | 缩小为底部说明 |

**不需要改动的文件**：PageShell、TopSearch、Sidebar、ShortRankingPanel（可复用）、SectorMoodPanel（可复用）

---

## 15. 15 个关键问题逐条回答

1. **能稳定识别四大板块吗？** ✅ 能。用 symbol 前缀即可：600/601/603/605→上证主板，000-004→深证主板，300/301→创业板，688→科创板。

2. **每板块分别多少股票？** 上证 1,703、深证 1,499、创业板 1,399、科创板 609、其他（北交所等）396。

3. **指数点位/涨跌幅/成交额/涨跌家数哪些有？** 上证/深证/创业板指数有且真实；科创50缺失；涨跌家数可聚合；成交额大部分为 NULL。

4. **哪些只能做股票聚合近似？** 板块成交额（不是真实指数成交额，而是板块内个股成交额之和）。**这是近似值，不得标注为"指数成交额"。**

5. **板块情绪标签有算法基础吗？** ⚠️ 有全市场 market_temperature 但 industries 为空。可以基于 up_ratio + avg_change 自建板块级情绪分层。

6. **热度/赚钱效应/成交活跃度/估值压力哪些能做？** 四个都能做：热度=up_ratio+量比，赚钱效应=avg_change+pct_positive，成交活跃度=当日量/近N日均量，估值压力=avg PE/PB per board。

7. **行业与主题情绪能做吗？** 行业能做（5532 只有行业分类+日线数据），主题不能做（无真实动态主题数据）。

8. **涨跌平结构能算吗？** 能算上涨/下跌/平盘。**涨停/跌停不能算**（无真实数据，不同板块阈值不同）。

9. **北向资金/两融/主力/风格/热度分哪些有？** **全部没有。** 市场热度分可自定义算法，其余零数据。

10. **优先关注能按四板取 Top3 吗？** 能。上证/深证/创业板均有 1500+ 评分样本，科创板仅 225 只但也可取 Top3。

11. **哪些组件可只改布局复用？** PageShell、ShortRankingPanel、SectorMoodPanel（改语义）、ObservationAndNotePanel（缩小）。

12. **哪些必须新增后端聚合？** 板块级别涨跌家数/成交额/平均涨跌幅/PE、按板分组 Top3 优先关注、行业情绪。

13. **哪些必须新增数据源？** 科创50指数、北向资金、两融、主力资金、涨停/跌停、真实主题数据。

14. **最少改哪些文件？** 后端 2 个（新增 api + service 聚合），前端 4-5 个（dashboard page + 4 个组件）。

15. **最终结论：WARN**

> 可以改，但必须先补少量后端聚合逻辑（板块级涨跌统计、按板分组 Top3）。资金与风格观察模块应整块移除，改为诚实标注"待接入"。科创板仅 225 只评分样本，优先关注 Top3 可做但需标注样本覆盖有限。

---

*本报告只读审计，未修改任何代码。所有数据来自 2026-07-07 的实时 API 和数据库查询。*
