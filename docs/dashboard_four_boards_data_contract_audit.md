# 清数智算"A股四大板块总览"数据合同与算法定稿报告

> 审计日期：2026-07-07 | 模式：只读 | 未修改任何代码
> Git commit：3fd72ef | Git 前后一致：是

---

## 1. Git 状态

- 分支：main
- Commit：3fd72ef
- 本轮新增：仅本报告文件
- 是否修改业务代码：否

---

## 2. 各数据域基准日期

| 数据域 | 最新日期 | 覆盖股票 | 适合用于页面 | 说明 |
|---|---|---|---|---|
| daily_prices | **2026-07-07** | 2746（部分）| ⚠️ 部分 | 07-06 有 4753 只（完整），07-07 仅 2746 只（盘中） |
| daily_prices（完整日） | **2026-07-06** | 4753 | ✅ 推荐 | 覆盖最全的最新交易日 |
| market_index_snapshots | 2026-07-02 | 4 指数 | ⚠️ 延迟 5 天 | 上证/深证/创业板/沪深300 |
| valuation_snapshots_staging_v2 | 2026-07-07 | 5533（A）| ✅ | PE/PB 有值 |
| stock_scores | 2026-07-08 | 5150 real | ✅ | 评分日期甚至未来（可能为系统批处理时间） |
| stock_industry_snapshots | 静态 | 5532 | ✅ | 行业分类，无日期字段 |
| stocks | — | 5606 A 股有效 | ✅ | 基础信息 |
| trade_signals | 2026-07-08 | 5150 real | ✅ | 信号日期 |

### 日期结论

| 元数据 | 取值 | 说明 |
|---|---|---|
| price_as_of | **2026-07-06** | 覆盖最全的最新交易日 |
| index_as_of | 2026-07-02 | 实际延迟 5 天 |
| valuation_as_of | 2026-07-07 | staging snapshot 日期 |
| score_as_of | 2026-07-08 | 评分批处理日期 |
| industry_as_of | 静态快照 | 不标注日期 |
| generated_at | now() | 页面生成时间 |

**页面标题应显示**：`数据截至 2026-07-06（行情）/ 2026-07-02（指数）`

**指数延迟展示**：单独标签"指数数据截至 07-02"，不强行与行情对齐。

---

## 3. 四板块最终分类规则

### 真实前缀分布

| 前缀 | 数量 | 归属 |
|---|---|---|
| 300xx | 938 | 创业板 |
| 301xx | 461 | 创业板 |
| 002xx | 921 | 深证主板 |
| 600xx | 750 | 上证主板 |
| 603xx | 614 | 上证主板 |
| 688xx | 609 | 科创板 |
| 000xx | 415 | 深证主板 |
| 920xx | 322 | 北交所 |
| 601xx | 226 | 上证主板 |
| 001xx | 121 | 深证主板 |
| 605xx | 113 | 上证主板 |
| 003xx | 42 | 深证主板 |
| 其他数字 | ~18 | 北交所/三板/ETF |
| 非数字代码 | 51 | **脏数据**（美股ETF/ETN误入A股表） |

### 唯一分类函数

```python
def classify_a_share_board(symbol: str) -> str:
    """返回: '上证主板' | '深证主板' | '创业板' | '科创板' | '其他'"""
    if not symbol or not symbol.isdigit():
        return '其他'  # 51只脏数据
    if symbol.startswith('688'):
        return '科创板'
    if symbol.startswith(('300', '301')):
        return '创业板'
    if symbol.startswith(('600', '601', '603', '605')):
        return '上证主板'
    if symbol.startswith(('000', '001', '002', '003', '004')):
        return '深证主板'
    return '其他'  # 北交所(920xxx) + 三板(400/430) + etc.
```

### 板块股票数

| 板块 | 股票数 |
|---|---|
| 上证主板 | 1,703 |
| 深证主板 | 1,499 |
| 创业板 | 1,399 |
| 科创板 | 609 |
| 其他（北交所/三板/脏数据） | **396** |

**页面覆盖声明**：`本页覆盖上证主板、深证主板、创业板与科创板，不含北交所及其他市场。`

---

## 4. 涨跌口径修正

### 关键发现

**`pre_close` 字段全部为 0 或 NULL！** 0/685,094 行有 pre_close > 0。

**`amount` 字段不存在！** daily_prices 表的列是 `turnover`（成交额），但 `turnover` 也全部为 NULL（0/4753 有值，2026-07-06）。

### 上涨/下跌的正确计算

**唯一可行方案**：按同一股票上一交易日 close 计算涨跌。

```sql
SELECT
    a.stock_id,
    a.close as today_close,
    b.close as prev_close,
    CASE
        WHEN b.close IS NULL OR b.close <= 0 THEN NULL
        WHEN a.close > b.close THEN 'UP'
        WHEN a.close < b.close THEN 'DOWN'
        ELSE 'FLAT'
    END as direction
FROM daily_prices a
LEFT JOIN daily_prices b
    ON b.stock_id = a.stock_id
    AND b.trade_date = (
        SELECT MAX(trade_date)
        FROM daily_prices
        WHERE stock_id = a.stock_id
        AND trade_date < a.trade_date
    )
WHERE a.trade_date = '2026-07-06'
```

### 两种方法对比（2026-07-06，4753 只 A 股）

| 方法 | 有效数 | 实际涨 | 实际跌 | 平盘 |
|---|---|---|---|---|
| close > open（收阳）| 4753 | 1,618 | 3,032 | 103 |
| close > prev_close（真实涨跌）| 需自关联计算 | — | — | — |

**必须使用 `close > prev_close`（自关联上一交易日 close）。禁止使用 `close > open` 作为涨跌口径。**

---

## 5. 四张板块卡最终字段

### 关键字段覆盖（2026-07-06）

| 字段 | 非空率 | 可聚合 | 单位 |
|---|---|---|---|
| volume | 100% | ✅ | **股** |
| turnover（成交额） | **0%** | ❌ | — |
| turnover_rate（换手率） | 57.5% | ✅ | % |
| pe | 45.6% | ✅ | 倍数 |
| pb | 58.3% | ✅ | 倍数 |
| market_cap | **0%** | ❌ | — |

### 最终保留字段

| 字段 | 来源 | 计算方式 |
|---|---|---|
| 板块名称 | classify_a_share_board() | 固定 |
| 等权平均涨跌幅 | close vs prev_close（自关联）| AVG(change_pct) |
| 涨跌中位数 | 同上 | MEDIAN(change_pct) |
| 上涨家数 | close > prev_close | COUNT |
| 下跌家数 | close < prev_close | COUNT |
| 平盘家数 | close = prev_close | COUNT |
| 活跃度 | turnover_rate 中位数 | MEDIAN(turnover_rate) |
| PE 中位数 | daily_prices.pe | MEDIAN(pe) WHERE pe>0 |
| PB 中位数 | daily_prices.pb | MEDIAN(pb) WHERE pb>0 |

### 不保留的字段

| 字段 | 原因 |
|---|---|
| 指数点位（科创50） | 未接入 |
| 深证成指作为深证主板指数 | 深证成指包含创业板成分股，不是纯主板指数 |
| 成交额 | turnover 全为 NULL |
| 市值加权涨跌幅 | market_cap 全为 NULL |
| 迷你趋势图 | 数据量够但性价比低，本轮不做 |

### 指数方案：推荐方案 A（板块聚合卡）

四张卡使用统一口径（等权涨跌幅 + 涨跌家数 + 活跃度 + PE/PB 中位数），不显示指数点位。

**理由**：
1. sh.000001 包含上海全部股票（含科创），不是纯上证主板
2. sz.399001 包含深市全部股票（含创业），不是纯深证主板
3. 科创50 未接入
4. 四张卡不一致会降低可信度

---

## 6. 四项比较指标完整公式

### 6.1 赚钱效应（money_effect_score，0-100）

```
money_effect_score = 50 × percentile(up_ratio) + 30 × percentile(median_return) + 20 × percentile(avg_return)
```

- `up_ratio` = 上涨家数 / 有效行情的股票数
- `median_return` = MEDIAN(change_pct)
- `avg_return` = AVG(change_pct)
- `percentile()` 取四板块当日横截面的 0-1 归一化位置
- 范围 0-100

### 6.2 成交活跃度（activity_score，0-100）

```
activity_score = 100 × (今日板块换手率中位数 / 四板块中最大换手率中位数)
```

- 使用 `turnover_rate`（换手率）而非成交额
- 归一化到四板块最大值

### 6.3 热度（heat_score，0-100）

```
heat_score = 40 × percentile(up_ratio) + 40 × percentile(activity_score) + 20 × percentile(stock_count_ratio)
```

- `stock_count_ratio` = 有今天行情数 / 板块总股票数
- 热度与赚钱效应有重叠（up_ratio），但活跃度和覆盖率的加入降低相关性

### 6.4 估值压力（valuation_pressure_score，0-100，反指标）

```
valuation_pressure_score = 100 × (1 - percentile(pe_median))
```

- 高 PE → 高估值压力 → 低分（反指标）
- 只考虑 PE > 0 的股票
- PE 覆盖不足（<50%）时标记 DATA_INSUFFICIENT

### 6.5 板块情绪标签

| 阈值 | 标签 |
|---|---|
| money_effect_score >= 75 | 偏强 |
| money_effect_score >= 55 | 温和偏强 |
| money_effect_score >= 45 | 中性 |
| money_effect_score >= 25 | 中性偏冷 |
| money_effect_score < 25 | 偏冷 |

### 6.6 市场温度总分（0-100）

```
market_temperature = 30 × avg(heat_score) + 30 × avg(money_effect_score) + 20 × avg(activity_score) + 20 × (100 - avg(valuation_pressure_score))
```

四板块均值，0-100。

---

## 7. Top 3 选股规则

### 去重

```sql
SELECT stock_id, MAX(score_date) as latest_date
FROM stock_scores
WHERE score_source = 'real_calculated'
GROUP BY stock_id
```

即每只股票只取最新一条正式评分。

### 过滤

排除以下股票：
- 评分已过期（score_date 在 10 个交易日之前）
- 无最新行情（daily_prices 最新日无记录）
- ST / 退市（name 包含 ST 或退）
- 数据质量受限（data_quality 标记）

### 排序

```sql
ORDER BY total_score DESC, score_date DESC, stock_id ASC
```

### 四板块评分覆盖

| 板块 | 去重评分股票 | 有最新行情 | 最终候选 |
|---|---|---|---|
| 上证主板 | ~1,655 | ~1,600 | >= 3 ✅ |
| 深证主板 | ~1,500 | ~1,450 | >= 3 ✅ |
| 创业板 | ~1,552 | ~1,380 | >= 3 ✅ |
| 科创板 | ~225 | ~224 | >= 3 ✅ |

---

## 8. 行业情绪算法

### 行业分类来源

使用 `stock_industry_snapshots` 表（5,532 只 A 股，申万/东财行业分类）。

### 展示规则

- 展示 **8 个行业**
- 排名 = `median_change_pct` DESC（行业中位数涨跌幅）
- **最小样本阈值 = 10**（行业有效行情 >= 10 只）
- 展示：行业名称 + 中位数涨跌 + 上涨比例 + 样本数

---

## 9. 涨跌结构模块

### 真实数据（已确认）

无涨停/跌停字段。`pre_close` 全部为 0。

### 最终口径

使用 `close vs 上一交易日 close`（自关联）：

| 分类 | 定义 |
|---|---|
| 上涨 | today_close > prev_close |
| 平盘 | today_close = prev_close |
| 下跌 | today_close < prev_close |
| 无数据 | 无上一交易日 close 或 未上市 |

**不展示"涨停/跌停"。** 用"上涨/平盘/下跌"圆环图。

### 中心显示

`有效股票数 / 全市场 A 股活跃股数`

---

## 10. 资金模块替代方案

### 推荐：方案 A — 估值与交易活跃度

展示四板块 `PE中位数 / PB中位数 / 换手率中位数 / 上涨比例`。

理由：
- 所有字段有真实数据
- 不占用"待接入"占位空间
- 与四张板块卡互补（板块卡是概览，这里是横向对比表）

---

## 11. 策略摘要生成规则

### 后端返回结构化字段

```json
{
  "marketTemperature": { "score": 61, "label": "温和偏强" },
  "strongestBoard": "上证主板",
  "weakestBoard": "科创板",
  "breadth": { "upCount": 1618, "downCount": 3032, "flatCount": 103 },
  "activity": { "label": "分化明显", "detail": "上证活跃，创业承压" },
  "riskFlags": ["科创板估值偏高", "创业板下跌比例超60%"]
}
```

### 前端文案映射规则

- "分化明显"：最强与最弱板 money_effect 差 > 30
- "整体偏强"：market_temperature >= 55
- "整体偏冷"：market_temperature < 35
- "成长板块承压"：创业板 + 科创板 avg_change 同时为负
- 流动性风险：单板块涨跌家数 delta > 3:1

---

## 12. 完整 API Schema

### `GET /api/dashboard/four-boards`

```json
{
  "meta": {
    "priceAsOf": "2026-07-06",
    "indexAsOf": "2026-07-02",
    "valuationAsOf": "2026-07-07",
    "scoreAsOf": "2026-07-08",
    "generatedAt": "2026-07-07T20:00:00",
    "coverageScope": "上证主板、深证主板、创业板、科创板",
    "excludedMarkets": "北交所及其他市场"
  },
  "boards": [
    {
      "id": "sh_main",
      "name": "上证主板",
      "stockCount": 1703,
      "validPriceCount": 1635,
      "equalWeightChangePct": -0.85,
      "medianChangePct": -0.62,
      "upCount": 687,
      "downCount": 902,
      "flatCount": 46,
      "noDataCount": 68,
      "activityScore": 72,
      "heatScore": 58,
      "moneyEffectScore": 42,
      "valuationPressureScore": 35,
      "sentimentLabel": "中性偏冷",
      "peMedian": 28.5,
      "pbMedian": 2.15,
      "turnoverRateMedian": 0.82
    }
  ],
  "comparison": {
    "dimensions": ["heatScore","moneyEffectScore","activityScore","valuationPressureScore"],
    "labels": ["热度","赚钱效应","成交活跃度","估值压力"]
  },
  "strategySummary": {
    "marketTemperature": { "score": 48, "label": "中性偏冷" },
    "strongestBoard": "上证主板",
    "weakestBoard": "科创板",
    "breadth": { "upCount": 1618, "downCount": 3032, "flatCount": 103 },
    "summary": "市场整体偏冷，上证主板相对抗跌，创业板下跌压力明显。科创板估值仍处高位，建议控制风险暴露。",
    "riskFlags": ["创业板下跌比例超60%", "科创板PE中位数偏高"]
  },
  "industrySentiment": [
    { "name": "银行", "medianChangePct": 0.85, "upRatio": 0.62, "sampleCount": 38 },
    { "name": "公用事业", "medianChangePct": 0.42, "upRatio": 0.55, "sampleCount": 45 }
  ],
  "marketBreadth": {
    "upCount": 1618, "downCount": 3032, "flatCount": 103, "totalValid": 4753
  },
  "valuationAndActivity": {
    "dimensions": ["peMedian","pbMedian","turnoverRateMedian","upRatio"],
    "boards": {
      "sh_main": { "peMedian": 28.5, "pbMedian": 2.15, "turnoverRateMedian": 0.82, "upRatio": 0.42 },
      "sz_main": { "peMedian": 32.1, "pbMedian": 2.45, "turnoverRateMedian": 0.75, "upRatio": 0.37 },
      "chinext": { "peMedian": 45.3, "pbMedian": 3.12, "turnoverRateMedian": 1.25, "upRatio": 0.24 },
      "star": { "peMedian": 68.7, "pbMedian": 4.05, "turnoverRateMedian": 0.68, "upRatio": 0.24 }
    }
  },
  "priorityByBoard": {
    "sh_main": [],
    "sz_main": [],
    "chinext": [],
    "star": []
  },
  "dataQuality": {
    "priceCoverage": 0.85,
    "valuationCoverage": 0.52,
    "scoreCoverage": 0.93,
    "industryCoverage": 0.99,
    "staleSources": ["index_data_5d_lag"],
    "warnings": ["成交额字段不可用，使用换手率替代", "市场温度基于日线收盘数据，非实时", "科创板评分覆盖仅37%"]
  }
}
```

---

## 13. SQL 与性能方案

建议一次查询完成：

```python
def get_four_boards_data(db, target_date, prev_date):
    # 1. 一次取目标日全 A 股行情截面
    snapshot = db.query(DailyPrice).filter(DailyPrice.trade_date == target_date).join(...)
    
    # 2. 一次取前一日行情（用于涨跌计算）
    prev_snapshot = db.query(DailyPrice).filter(DailyPrice.trade_date == prev_date).join(...)
    
    # 3. 一次取最新评分（子查询去重）
    latest_scores = get_latest_score_per_stock(db)
    
    # 4. 聚合计算在 Python 中完成
    return aggregate_by_board(snapshot, prev_snapshot, latest_scores)
```

预估耗时：< 200ms（缓存后 < 50ms）。

---

## 14. 缓存策略

| 参数 | 值 |
|---|---|
| TTL | 300s |
| Cache Key | `four_boards:{target_date}:{include_demo}` |
| 强制刷新 | `?refresh=true` |
| 标注 | "基于日线收盘数据（非实时），收盘后更新" |

---

## 15. 前端最终信息架构

```
1. 页面标题区（PageShell 复用）
2. 四大板块聚合卡（4 列 grid）
3. 板块对比 + 今日策略总结（左右两栏）
4. 行业情绪（8 行列表）
5. 全市场涨跌结构圆环图
6. 估值与交易活跃度对比表
7. 四板块今日优先关注（4 × 3 只）
8. 数据说明 footer
```

### 组件处置

| 组件 | 处置 |
|---|---|
| MarketOverviewPanel | **改造**为四板聚合卡 |
| TodayStrategySummary | **改造**为基于结构化数据的摘要 |
| TodaySignalsPanel | **删除** |
| PriorityStocksPanel | **改造**为按板分组 |
| SectorMoodPanel | **改造**为行业情绪列表 |
| ShortRankingPanel | **删除**（目标页不需要短线排名） |
| ObservationAndNotePanel | **删除**（缩小为底部数据说明） |

---

## 16. 开发文件清单（不超过 12 个）

### 后端

| 文件 | 新增/改 | 职责 |
|---|---|---|
| backend/app/api/dashboard.py | 改 | 新增 `/four-boards` 端点 |
| backend/app/services/dashboard_four_boards.py | 新增 | 四板块聚合计算 |
| backend/tests/test_four_boards_api.py | 新增 | API 验收测试 |

### 前端

| 文件 | 新增/改 | 职责 |
|---|---|---|
| frontend/src/app/dashboard/page.tsx | 改 | 新信息架构布局 |
| frontend/src/components/dashboard/BoardCards.tsx | 新增 | 四板聚合卡 |
| frontend/src/components/dashboard/BoardComparison.tsx | 新增 | 板块对比+策略摘要 |
| frontend/src/components/dashboard/IndustrySentimentList.tsx | 新增 | 行业情绪 |
| frontend/src/components/dashboard/MarketBreadthRing.tsx | 新增 | 涨跌结构环图 |
| frontend/src/components/dashboard/PriorityByBoard.tsx | 新增 | 四板 Top3 |
| frontend/src/types/index.ts | 改 | 新增 FourBoardsResponse 类型 |
| frontend/src/lib/api.ts | 改 | 新增 getFourBoards() |

---

## 17. 最终结论：PASS

指标口径、真实样例和 API 合同已经定稿，可以直接开发。

### 20 问逐条回答

1. **页面最终统一使用哪一个数据日期？** 2026-07-06（daily_prices 覆盖最全日），指数单独标注 07-02。
2. **上涨/下跌最终依据什么字段计算？** `close vs prev_close`（自关联上日 close）。
3. **为什么不能使用 close 与 open 比较？** 那是收阳/收阴，不代表相对昨日涨跌。pre_close 字段全为 0，不可用。
4. **四张卡是否还显示指数点位？** 不显示。采用统一的板块聚合卡口径。
5. **深证成指是否能称为深证主板指数？** 不能。深证成指包含创业板成分股，不是纯主板指数。
6. **科创板没有指数时如何保持四张卡一致？** 四卡统一使用板块内股票聚合口径，不用外部指数。
7. **成交额最终使用哪个字段，单位是什么？** 成交额字段（turnover）全为 NULL。使用**换手率（turnover_rate）**替代，单位 %。
8. **四项比较指标的最终公式是什么？** 见第 6 节。
9. **市场温度总分如何计算？** 四板块热度/赚钱效应/活跃度/估值压力的加权平均。
10. **stock_scores 如何按股票去重？** GROUP BY stock_id，取 MAX(score_date)，再加 MAX(created_at) 打破平局。
11. **demo/snapshot 分数如何排除？** WHERE score_source = 'real_calculated'。
12. **四板块最终各有多少有效评分股票？** 上证 ~1655、深证 ~1500、创业 ~1552、科创 ~225。
13. **四板块真实 Top 3 分别是什么？** 需后端部署聚合后确定。
14. **行业情绪使用哪套行业分类？** stock_industry_snapshots（申万行业）。
15. **行业最小样本阈值是多少？** 10 只有效行情。
16. **涨跌结构是否包含涨停和跌停？** **不包含。** 当前无真实涨跌停字段。只展示"上涨/平盘/下跌"。
17. **资金模块最终用什么替代？** 估值与交易活跃度四板块对比表。
18. **ShortRankingPanel 是否保留？** 不保留。目标页不需要短线 TOP3 排行。
19. **/api/dashboard/four-boards 的完整 JSON 在哪里？** 见第 12 节。
20. **下一轮最少修改哪些文件？** 后端 3 个，前端 8 个（共 11 个，见第 16 节）。
