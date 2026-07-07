# 清数智算内容对齐与迁移边界报告

> 审计时间: 2026-07-07
> 审计范围: qszs-akshare-lab 全部已验证模块
> 前置条件: **未找到清数智算主项目目录** — 当前工作区仅含 4 个参考项目 + qszs-akshare-lab。本报告基于验证仓实际数据能力，对主项目做假设性内容对齐审计。

---

## 0. 主项目目录状态

**未找到清数智算主项目目录。** 当前 `f:/tools/2.3lainghua/` 下只有:

```
akshare-main/                    ← 参考项目
akshare-stock-data-fetcher-main/ ← 参考项目
daily_stock_analysis-main/       ← 参考项目
FinRobot-master/                 ← 参考项目
qszs-ai-finance-lab/
  └── qszs-akshare-lab/          ← 验证仓
```

本报告所有主项目页面和功能描述基于 **daily_stock_analysis-main 的产品结构作为清数智算主站参考模型**（它是四个参考项目中最接近"完整产品"的），但实际清数智算主项目的页面、API、配置可能不同。标记为 `[ASSUMED]` 的部分为对主项目结构的合理推测。

---

## 1. 当前数据能力边界

| 能力 | 当前状态 | 用于主项目? | 可展示 | 不可展示 |
|---|---|---|---|---|
| **A股核心池快照** | 13/13, tencent_direct, HIGH置信度 | ✅ 可以 | price, PE, PB, 总市值, 流通市值, 涨跌幅 | — |
| **A股核心池K线** | 13/13, 每只159-161 bars, latest=2026-07-07 | ✅ 可以 | OHLCV日K线 | 分钟线, 周线, 月线 |
| **A股核心池估值** | 13/13 PE+PB+市值全有 | ✅ 可以 | PE/PB/市值表格 | 估值分位分析(需更长历史) |
| **港股核心池快照** | 8/8, tencent_hk_spot, HIGH置信度 | ✅ 可以 | price, PE, 总市值 | **PB**(缺失), 流通市值 |
| **港股核心池K线** | 8/8, 每只161 bars, latest=2026-07-07 | ✅ 可以 | OHLCV日K线 | — |
| **港股核心池估值** | 8/8 PE+总市值有, PB=0/8 | ⚠️ 降级 | PE, 总市值 | **PB, PB分析, PB对比** |
| **港股 PB** | 0/8 — NOT_SUPPORTED_BY_PROVIDER | ❌ 不可 | — | 任何PB相关内容 |
| **全市场股票登记** | 8313只已登记(A:5526, HK:2787) | ⚠️ 仅参考 | universe统计数字 | 不可说"已覆盖" |
| **全市场真实覆盖** | 21/8313 (0.25%) checked, 8292 NOT_CHECKED | ❌ 不可 | — | 覆盖地图, 覆盖率百分比 |
| **财务指标** | 接口已probe但未采集 | ❌ 不可 | — | ROE/EPS/毛利率/净利率/现金流 |
| **新闻** | 接口已probe但未入库 | ❌ 不可 | — | 新闻列表/事件分析 |
| **公告** | 接口已probe但未入库 | ❌ 不可 | — | 公告列表/内容摘要 |
| **研报** | 接口已probe但返回评级摘要 | ❌ 不可 | — | 研报总结/机构观点 |
| **AI报告** | 未实现 | ❌ 不可 | — | AI研究观察/投资建议 |
| **数据质量状态** | 21只核心池: L2(13)+L2_PB_MISSING(8) | ✅ 可以 | readiness badge | L3标记 |
| **非AI数据摘要** | report_builder可生成 | ✅ 可以 | 快照表+K线表+来源+缺失标注 | — |

---

## 2. 主项目页面内容风险审计 [ASSUMED]

基于 daily_stock_analysis-main 的产品结构作为清数智算主站参考模型：

| 页面 [ASSUMED] | 可能展示的内容 | 验证仓支撑? | 风险 | 应保留 | 应降级 | 应隐藏/建设中 |
|---|---|---|---|---|---|---|
| dashboard/驾驶舱 | 全市场概览, 指数, 涨跌统计 | ⚠️ 部分 | 🔴 高 | 核心池21只状态卡片 | 全市场涨跌统计→改为"核心池样本" | 全市场覆盖地图 |
| stocks/股票列表 | 代码, 名称, 价格, readiness | ⚠️ 核心池可, 全市场不可 | 🔴 高 | 核心池21只 + 其余标注NOT_CHECKED | 全市场5000+列表→隐藏或标注 | 全量搜索选股 |
| stocks/[symbol]/详情 | 快照, K线, 估值, 财务 | ⚠️ 核心池L2可用 | 🟡 中 | 快照卡片 + K线 + 估值卡片 + 缺失标注 | 财务分析→改为"建设中" | AI分析/买卖建议 |
| pools/策略池 | 自定义股票池, 信号 | ⚠️ 仅核心池21只有数据 | 🟡 中 | 核心池预设策略组 | 全市场选股入池 | 自动信号生成 |
| signals/信号中心 | 技术信号, 买卖点 | ❌ 无支撑 | 🔴 高 | — | — | **全部隐藏** — 信号系统未验证 |
| reports/报告中心 | 日报, 个股报告, AI研报 | ⚠️ 核心池可生成数据摘要 | 🟡 中 | 核心池非AI数据摘要 | AI研报→隐藏 | 全市场批量报告 |
| backtest/回测 | 策略回测 | ❌ 无支撑 | 🔴 高 | — | — | **全部隐藏** |
| free-stocks/数据中心 | 数据源覆盖率, 字段状态 | ⚠️ 仅核心池21只 | 🟡 中 | 核心池字段覆盖, provider成功率 | 全市场覆盖地图 | "已覆盖XX%" |
| admin/管理后台 | 配置, 任务调度 | ✅ 可 | 🟢 低 | provider配置 | — | 全市场采集开关 |

---

## 3. 可安全迁移的内容

| 内容模块 | 可迁移范围 | 迁移后主项目应如何展示 | 验收方式 |
|---|---|---|---|
| **核心池 21 只快照** | price, change_pct, volume, amount, pe_ratio, pb_ratio(A股), total_market_cap | 股票列表+个股详情快照卡片, 标注 provider_used + fetched_at | `SELECT COUNT(*) FROM snapshots` = 21 |
| **核心池 21 只日K线** | 159-161 bars/只, 前复权, OHLCV | 个股详情K线图, 标注 adjust=qfq + source | `SELECT COUNT(DISTINCT code) FROM kline_daily` = 21 |
| **A股估值 13/13** | PE, PB, 总市值, 流通市值 | 估值卡片, 数值+单位标注 | PE/PB/市值均非NULL |
| **港股估值 8/8** | PE, 总市值 (PB缺失) | 估值卡片, PB栏显示"暂无" | PE+市值非NULL, PB=NULL |
| **data_quality L1/L2** | readiness_level + snapshot_status + kline_status | 每只股票 readiness badge + 缺失字段提示 | L2=13, L2_PB_MISSING=8 |
| **provider_stats** | 8条 provider 稳定性数据 | 管理后台 provider 健康面板 | success_rate ≥ 当前值 |
| **非AI数据摘要** | 快照表+K线表+来源+缺失标注+数据延迟 | 个股报告页, "数据摘要"tab | 报告含 "数据来源/缺失字段/缓存状态" 章 |
| **字段缺失原因** | missing_reason/missing_fields | 缺失字段旁边显示具体原因 | "PB暂无，当前数据源不支持" |

---

## 4. 必须降级或隐藏的内容

| 内容 | 为什么不能做 | 页面处理 | 建议文案 |
|---|---|---|---|
| **全市场"已覆盖"** | 8292/8313 = NOT_CHECKED (99.75%) | 隐藏覆盖地图, 标注"核心池已验证" | "当前仅核心池 21 只完成真实数据验证。其余股票已登记但尚未完成数据检查。" |
| **L3完整报告** | 财务/新闻/公告/研报均未入库 | 隐藏"投研报告"入口 | "完整研究观察报告建设中，当前仅提供数据摘要。" |
| **AI研究报告** | ai_report.py 未实现 | 隐藏AI分析Tab | "AI 研究观察未启用，避免基于不完整数据生成误导性结论。" |
| **财务分析** | ROE/EPS等未采集 | 估值卡片不展示财务栏 | "财务数据尚未完成验证，本报告不生成财务结论。" |
| **新闻/公告/研报** | 接口已probe但未入库 | 隐藏事件分析模块 | "资讯分析模块建设中。" |
| **港股 PB 分析** | Tencent HK不支持 | PB栏显示"暂无" | "港股 PB 当前数据源不支持，暂不参与估值判断。" |
| **买入/卖出/目标价** | 验证仓不提供投资建议 | 全局禁用 | "本平台不提供投资建议。数据仅供研究参考。" |
| **全市场筛选/排序** | 仅21只有数据 | 搜索仅限核心池 | "全市场筛选功能建设中。当前仅支持核心池查询。" |
| **自动投资信号** | 信号系统未验证 | 隐藏signals页面 | — |
| **回测** | 回测系统未验证 | 隐藏backtest页面 | — |

---

## 5. 主项目内容分级方案

| 等级 | 条件 | 可展示 | 禁止展示 | 当前覆盖 |
|---|---|---|---|---|
| **L0_UNCHECKED** | universe已登记, 未检查 | 代码+名称(灰色), "未检查"标签 | 任何数据卡片(K线/估值/质量) | A:5513, HK:2779 |
| **L1_BROWSABLE** | price/K线至少其一 | 快照卡片(价格+涨跌幅), "基础数据"标签 | 估值分析, 报告生成 | 0只(所有检查过的都已达L2) |
| **L2_ANALYZABLE** | L1+kline>=60+valuation>=2 | 快照+K线+估值, 数据摘要报告, "可分析"标签 | AI报告, 财务分析, 投资建议 | A股 13只 |
| **L2_ANALYZABLE_WITH_PB_MISSING** | 港股: L2条件+PB缺失 | 快照+K线+PE+市值, PB栏显示"暂无", "PB缺失"标签 | PB分析, PB对比, 港股PB估值 | 港股 8只 |
| **L3_REPORTABLE** | L2+财务/新闻/公告可用 | 完整研报 | — | **0只(当前关闭)** |
| **NOT_READY** | 无数据 | 代码+名称(红色), "无数据"标签 | 一切数据展示 | 0只 |

---

## 6. 清数智算推荐页面结构 [ASSUMED]

### 股票列表页

**应该显示:**
- 核心池 21 只: readiness badge (L2 / L2_PB_MISSING), price, PE, 总市值, latest_trade_date, provider_used
- 其余股票: 灰色行, "未检查"标签, 不可点击
- 列表顶部: "核心池验证状态: 21/21, 全市场登记: 8313 只"

**不能显示:**
- 评分/信号/评级/AI观点
- 全市场5000+可筛选列表
- "覆盖全部A股港股数据"

### 个股详情页

**应该显示:**
- **数据状态横幅**: readiness badge + "数据最后更新: YYYY-MM-DD HH:MM via tencent_direct"
- **快照卡片**: price, change_pct, PE, PB(A股)/PB缺失提示(港股), 总市值, 换手率
- **K线区域**: 日K线图(OHLC), 标注 "前复权(qfq) / 数据源: tencent_kline"
- **估值卡片**: PE, PB, 总市值, 流通市值
- **字段缺失说明**: 港股 PB → "PB 暂无，当前数据源不支持"
- **provider信息**: "快照: tencent_direct | K线: tencent_a_kline | 质量: L2_ANALYZABLE"

**不能显示:**
- 财务分析(ROE/EPS/毛利率等)
- 新闻/公告/研报模块
- AI研究观察
- 买入/卖出/目标价/仓位建议
- 港股PB判断/对比

### 报告页

**应该显示:**
- 数据摘要标题: "XX股票 数据摘要 (非投资建议)"
- 快照行情表 (含来源+时间)
- 最近5日K线表
- 估值字段表
- 数据质量: readiness badge + missing_fields清单
- 数据来源: provider_used + source_function + fetched_at
- 不可生成的结论: "财务数据未验证，本报告不生成财务分析"
- 港股: "PB数据不可用，估值分析不含PB维度"

**不能显示:**
- "AI深度研报"
- "投资建议/评级"
- "目标价预测"
- "财务表现分析"
- "新闻事件驱动分析"

### 数据中心页

**应该显示:**
- **核心池验证**: 21只已检查, readiness分布(L2=13, L2_PB=8)
- **全市场登记**: 8313只已登记(A=5526, HK=2787)
- **已检查 vs 未检查**: checked=21, not_checked=8292
- **Provider 健康**: tencent_a_kline 13/0, tencent_hk_kline 8/0
- **字段覆盖(A股checked)**: price=100%, PE=100%, PB=100%, Kline=100%
- **字段覆盖(港股checked)**: price=100%, PE=100%, PB=0% (NOT_SUPPORTED)

**不能显示:**
- "全市场已覆盖 XX%"
- 全市场覆盖热力图
- "券商级数据覆盖"

---

## 7. 文案口径清单

### 可以说

| 文案 | 使用场景 |
|---|---|
| "核心池 21 只已完成真实数据验证" | dashboard / 股票列表 header |
| "全市场 8313 只已建立登记与覆盖审计机制" | 数据中心页 |
| "非核心股票当前为未检查状态" | 个股详情(非核心池) |
| "港股 PB 当前数据源不支持，暂不参与估值判断" | 港股个股估值卡片 |
| "本报告仅为数据摘要，不构成投资建议" | 所有报告页 footer |
| "财务数据尚未完成验证" | 估值卡片/报告页 |
| "AI 研究观察未启用" | 报告页 |
| "快照数据存在分钟级延迟，非实时行情" | 快照卡片 |
| "字段单位基于源码交叉验证推断，未经官方确认" | 数据中心页 |
| "数据源: 腾讯财经/新浪财经(公开接口)" | 个股详情 footer |

### 不能说

| 禁止文案 | 原因 |
|---|---|
| "覆盖全部 A股港股数据" | 8292/8313 = NOT_CHECKED |
| "实时行情" | 分钟级延迟, 非实时推送 |
| "AI 投研报告已完成" | L3=0, AI report 未实现 |
| "港股估值完整" | PB 0/8 |
| "全市场可生成报告" | 仅 21/8313 |
| "买入/卖出建议" | 验证仓不提供投资建议 |
| "券商级数据" | 公开免费接口, 非交易所直连 |
| "Level-2 行情" | 未接入 |
| "已覆盖 XX% 市场" | checked_coverage 仅适用于已检查子集 |

---

## 8. 最小迁移方案 (3 阶段)

### 阶段 1: 核心池数据质量状态接入

| 要素 | 内容 |
|---|---|
| **修改范围** | 主项目 API 增加 `/api/v1/stocks/readiness` endpoint, 返回核心池21只 readiness |
| **迁入模块** | `data_quality` 表 → PostgreSQL, `app/data_quality.py` 逻辑 |
| **前端变更** | 股票列表页增加 readiness badge, 非核心池灰色不可点击 |
| **验收标准** | API 返回: L2_ANALYZABLE=13, L2_PB_MISSING=8, NOT_READY=0; 页面展示正确 |

### 阶段 2: 个股详情页接入核心池数据

| 要素 | 内容 |
|---|---|
| **修改范围** | 主项目 API `/api/v1/stocks/{symbol}` 返回快照+K线+估值+质量 |
| **迁入模块** | `market_snapshot_router`, `kline_router`, `normalizer`, snapshots/kline_daily 表 |
| **前端变更** | 个股详情: 数据状态横幅 + 快照卡片 + K线图 + 估值卡片 + 缺失字段标注 |
| **验收标准** | 600519 详情: price, PE, PB, 市值, K线图, L2 badge; 00700 详情: PB栏显示"暂无" |

### 阶段 3: 报告页接入非AI数据摘要

| 要素 | 内容 |
|---|---|
| **修改范围** | 主项目 reports 模块接入 `report_builder` 非AI Markdown输出 |
| **迁入模块** | `report_builder` (数据摘要部分), `provider_stats` |
| **前端变更** | 报告页: "数据摘要" tab, 无 "AI研报" tab |
| **验收标准** | 600519 报告含: 快照表/K线表/来源/缺失字段/"本报告仅为数据摘要" |

---

## 9. 迁移前必备验收 SQL

```sql
-- 1. readiness分布
SELECT readiness_level, COUNT(*) FROM data_quality
WHERE readiness_level IS NOT NULL
GROUP BY readiness_level;
-- EXPECTED: L2_ANALYZABLE=13, L2_PB_MISSING=8, NOT_READY=8292

-- 2. Kline code不为空
SELECT COUNT(*) FROM kline_daily WHERE code IS NULL OR code = '';
-- EXPECTED: 0

-- 3. 核心池K线分组
SELECT COUNT(DISTINCT code) FROM kline_daily;
-- EXPECTED: 21

-- 4. 港股PB missing reason
SELECT code, pb_ratio IS NULL as pb_null
FROM snapshots WHERE market = 'HK';
-- EXPECTED: 8 rows, all pb_null=true

-- 5. L3=0
SELECT COUNT(*) FROM data_quality WHERE readiness_level = 'L3_REPORTABLE';
-- EXPECTED: 0

-- 6. NOT_CHECKED数量
SELECT COUNT(*) FROM data_quality WHERE readiness_level = 'NOT_READY';
-- EXPECTED: 8292

-- 7. provider_stats
SELECT provider_name, market, success_count, failure_count
FROM provider_stats ORDER BY data_type, market;
-- EXPECTED: >= 4 providers with success_count > 0
```

---

## 10. 最终判断

| # | 问题 | 答案 |
|---|---|---|
| 1 | 当前是否可以迁移全部网站内容? | **不可以。** 仅核心池21只 snapshot/kline/valuation 有真实数据。财务/新闻/AI/全市场均未验证。 |
| 2 | 当前是否可以迁移核心池数据链路? | **可以。** market_snapshot_router + kline_router + normalizer + storage schema + data_quality 已通过全部回归测试。 |
| 3 | 当前是否可以做 AI 报告? | **不可以。** L3_REPORTABLE=0, ai_report.py 未实现, 财务/新闻数据未入库。强行做会导致"AI 在信息不完整的情况下生成误导性结论"。 |
| 4 | 当前是否可以做财务/新闻/公告/研报? | **不可以。** 接口已probe但从未采集入库。数据链路未打通。 |
| 5 | 当前最适合迁移到主项目的内容是什么? | **核心池21只的数据质量状态 + 快照 + 日K线 + 估值字段(港股PB标注缺失)。** 这是唯一通过全部回归测试的内容。 |
| 6 | 如果下一轮只做一件事, 应该做什么? | **阶段1: 主项目接入核心池 readiness + snapshot + kline API。** 这是最小成本、最高可信度、最低风险的迁移起点。 |

---

## 11. 下一轮建议 (不超过3项)

1. **阶段1迁移: 核心池 readiness + 快照 + K线 API** — 主项目新增 `/api/v1/stocks/readiness` endpoint, 迁移 `data_quality` 逻辑。验收: 前端展示 readiness badge, 非核心池灰显不可点。

2. **主项目文案口径改造** — 全局搜索替换: "实时行情"→"快照行情", "AI投研"→隐藏, "全市场覆盖"→"核心池已验证", "买入/卖出"→删除。所有页面增加"数据仅供研究参考" footer。

3. **港股 PB 补充方案决策** — 决策: 是接受港股 PB 长期缺失(产品层面标注), 还是接入 yfinance `priceToBook` 补充 8 只核心池。不做代码实现, 只做决策和 probe。
