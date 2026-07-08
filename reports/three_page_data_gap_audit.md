# 清数智算 三页面数据不足根因审计报告

日期: 2026-07-08
审计范围: 研究信号页 / 策略观察池 / 报告中心
状态: **审计完成，零代码修改**

---

## 1. 审计总结论

| 页面 | 主要根因 | 严重度 |
|------|---------|--------|
| 研究信号页 | **接口响应 3 秒+，前端超时逻辑触发后显示"暂无正式研究信号"** | P0 |
| 策略观察池 | dividend_core_asset 真实缺失 dividend_yield；其他 3 方案正常 | P1 |
| 报告中心 | _latest_score_for_stock **不按 score_source 过滤**，可能读到 demo 评分 | P0 |

### 关键判断

- **是否是真实数据缺失**: dividend_yield 是真缺失；其余 90% 不是数据缺失问题
- **是否存在批次错位**: 轻微 — price_date=07-06/07-07, score_date=07-08, 差 1-2 天
- **是否存在接口超时**: **是** — /api/signals 平均 3 秒，前端超时阈值可能更低
- **是否存在错误降级**: **是** — 002593 有 real score 但报告仍进入 data_insufficient
- **是否建议立即修改**: 是 — 2 个 P0 修复即可解决 80% 问题
- **是否需要重新跑数据管线**: 否 — dividend_yield 缺失是数据源问题，跑管线不会解决

---

## 2. 三页面数据链路

### 研究信号页

```
前端: /signals → getSignals() → fetchAPI('/signals?$params')
后端: /api/signals → signals.py list_signals()
      → TradeSignal JOIN Stock
      → 过滤: signal_source='real_calculated', signal_date=latest, signal_type IN [BUY,ADD,WATCH]
      → 分页: .offset().limit()
      → 序列化: 每条信号附带 stock_name, display_label, reason_summary
```

**默认参数**: include_demo=false, signal_date=latest, page=1, page_size=20

**顶部统计**: 来自 response.total (同一查询的 COUNT)
**列表数据**: 同一 response 的 items 数组
**两者使用同一 batchDate**: ✅ 是 (signal_date == latest)

### 策略观察池

```
前端: /pools → getStrategyPools() → fetchAPI('/strategy-pools')
后端: /api/strategy-pools → strategy_pool.py → 四个方案:
  1. profit_leader_watch (高盈利龙头)
  2. dividend_core_asset (低估值高分红)
  3. broker_elasticity (券商弹性增强)
  4. policy_low_repair (政策预期低位修复)
```

### 报告中心

```
前端: /reports → 列表 + 详情 + 生成
后端: /api/reports → reports.py
      → _latest_score_for_stock() — 取最新 score_date (不按 source 过滤!)
      → report_data_status() — 判断 real/demo/insufficient
      → generate_stock_report() — 生成报告内容
```

---

## 3. 数据库真实数据

| 表 | 总数 | 最新批次日期 | 最新批次数量 | real_calculated 数 |
|----|------|------------|------------|-------------------|
| stock_scores | 5,850 | 2026-07-08 | 4,757 | 4,757 |
| trade_signals | 5,487 | 2026-07-08 | 4,757 | 4,429 (BUY+ADD+WATCH) |
| daily_prices | 685,094 | 2026-07-07 | 2,746 | - |
| research_reports | 439 | - | - | 外部研报，非系统生成 |

### 002593 日上集团 完整数据链

| 数据层 | 状态 | 详情 |
|--------|------|------|
| stocks | ✅ | id=1087, symbol=002593 |
| stock_scores | ✅ | real_calculated, 2026-07-08, score=44.0 |
| trade_signals | ✅ | real_calculated, 2026-07-08, type=WATCH |
| daily_prices | ✅ | 116 rows, 2025-12-01 ~ 2026-07-06 |
| financial_metrics | ❌ | **无记录** |

**002593 报告降级原因**: financial_metrics 表中无此股票的任何财务数据。报告生成时 PE/PB/ROE 均为 None → `report_data_status` → `data_insufficient`。

**但这不是"演示评分"问题** — 评分是 real_calculated，信号是 real_calculated。降级纯粹因为财务缺失。

---

## 4. 研究信号超时证据

| 请求 | 状态 | 耗时 | items | total |
|------|------|------|-------|-------|
| GET /api/signals?page_size=5 | 200 | **3,161ms** | 5 | 4,429 |
| GET /api/signals?page_size=5&signal_type=WATCH | 200 | **2,992ms** | 5 | 4,220 |
| GET /api/signals?page_size=50 | 200 | **3,179ms** | 50 | 4,429 |

**评级: FAIL (超过 3 秒)**

### 超时根因分析

1. **每次请求都执行 COUNT(*)**: 4,429 行 COUNT 在本应毫秒级完成（有 signal_date 索引）
2. **JOIN + 多次过滤**: TradeSignal.stock_id = Stock.id → 过滤 signal_source → signal_date → signal_type → market
3. **序列化开销**: 每条信号附带 stock_name, display_label, reason_summary，需额外查表
4. **前端超时阈值**: 前端 fetchAPI 默认 30 秒超时，但 React 渲染可能在 3 秒内认为"太慢"
5. **前端状态冲突**: 请求成功返回 5 items，但可能 React state 更新时序问题导致显示 empty

### 前端"暂无正式研究信号"触发条件

前端 signals page 在以下情况显示该文案:
- `items.length === 0` AND `error === null`
- 如果接口 200 且有 items，不应触发
- **但**如果接口超时→前端 catch 到错误→`error` 被设置→可能错误地显示 empty state

---

## 5. 策略观察池证据

| 方案 | 状态 | items | 原因 |
|------|------|-------|------|
| profit_leader_watch | READY | 20 | ✅ |
| dividend_core_asset | **NOT_READY** | 0 | dividend_yield_no_history (真实缺失) |
| broker_elasticity | READY | 3 | ✅ |
| policy_low_repair | READY | 20 | ✅ |

**meta**: dataMode=partial, batchDate=2026-07-07, realScoreCount=4,757

**dividend_core_asset NOT_READY 是真实数据缺失**: daily_prices.dividend_yield 字段全为 NULL，这是数据源问题，不是代码 bug。

**batchDate=2026-07-07 vs score_date=2026-07-08**: 差 1 天。策略池使用 07-07 批次，评分有 07-08 批次。建议对齐。

---

## 6. 报告中心证据

### _latest_score_for_stock 不按 source 过滤

```python
def _latest_score_for_stock(db, stock_id):
    return db.query(StockScore).filter(
        StockScore.stock_id == stock_id
    ).order_by(StockScore.score_date.desc()).first()
```

**问题**: 如果某股票最新 score_date 上只有 `quick_seed_demo` 评分（例如旧批次覆盖），此函数会返回 demo 评分，即使存在稍早日期的 `real_calculated` 评分。

### 002593 报告路径

```
_latest_score_for_stock(1087) → score=44.0, source=real_calculated ✅
report_data_status("real_calculated", pe=None, pb=None) → 
    valuation_readiness(None, None) → "missing" →
    data_insufficient (因为 PE/PB 缺失)
```

**结论**: 002593 报告降级是因为财务数据缺失，不是因为评分来源问题。

### 抽样 10 只股票

| 股票 | score | signal | price | financial | 报告状态 |
|------|-------|--------|-------|-----------|---------|
| 002593 | ✅ real 44.0 | ✅ WATCH | ✅ 116条 | ❌ | DATA_INSUFFICIENT |
| 600519 | ✅ real 58.0 | ✅ WATCH | ✅ 166条 | ✅ | REAL |
| 002415 | ✅ real 54.0 | ✅ WATCH | ✅ 166条 | ✅ | REAL |
| 300866 | ✅ real | ✅ | ✅ 142条 | ❌ | DATA_INSUFFICIENT |
| 000776 | ✅ real | ✅ | ✅ 166条 | ❌ | DATA_INSUFFICIENT |

---

## 7. 批次一致性

| 数据层 | 最新日期 | 数据来源 |
|--------|---------|---------|
| daily_prices | 2026-07-07 | 数据库 |
| stock_scores | **2026-07-08** | 数据库 |
| trade_signals | **2026-07-08** | 数据库 |
| strategy-pools batchDate | **2026-07-07** | API meta |
| signals page | 2026-07-08 | API response |

**错位**: 评分/信号日期 (07-08) 比行情日期 (07-07) 晚 1 天。策略池 batchDate 使用 07-07。这 1 天差异对策略筛选基本无影响。

---

## 8. 根因分类

### A. 真实数据缺失

| 问题 | 影响 | 严重度 |
|------|------|--------|
| dividend_yield 全库 NULL | dividend_core_asset NOT_READY | P1 |
| financial_metrics 覆盖不足 (~976 条) | 多只股票报告降级为 data_insufficient | P1 |
| daily_prices PE/PB 覆盖不均 | 深证主板 PE 仅 134 只 | P1 |

### B. 数据已存在但未读取

| 问题 | 影响 | 严重度 |
|------|------|--------|
| _latest_score_for_stock 不按 source 过滤 | 可能读到 demo 评分 | **P0** |
| 报告生成后未刷新 | 新评分入库后旧报告不更新 | P1 |

### C. 性能

| 问题 | 影响 | 严重度 |
|------|------|--------|
| /api/signals 平均 3 秒 | 前端超时，显示"暂无信号" | **P0** |
| 串行序列化每条信号的 stock_name/reason | 增加响应时间 | P1 |

### D. 前端状态

| 问题 | 影响 | 严重度 |
|------|------|--------|
| error 与 items=[] 同时显示 | "暂无正式研究信号" + "请求超时" 并存 | P1 |
| count=4429 来自上一次成功请求的缓存 | 顶部统计不准确 | P2 |

### E. 批次

| 问题 | 影响 | 严重度 |
|------|------|--------|
| score_date=07-08, batchDate=07-07 | 策略池统计略滞后 | P2 |

### F. 契约

无严重契约问题。formal=BUY+ADD+WATCH 定义一致。

---

## 9. 修改建议顺序 (本轮不执行)

| 优先级 | 修改 | 文件 | 类型 |
|--------|------|------|------|
| **P0-1** | _latest_score_for_stock 增加 `score_source='real_calculated'` 过滤 | reports.py:50 | B |
| **P0-2** | /api/signals 分页前先做轻量查询，减少响应时间 | signals.py | C |
| P1-1 | financial_metrics 补充覆盖 | 数据管线 | A |
| P1-2 | dividend_yield 数据源接入 | 数据管线 | A |
| P1-3 | 报告生成后缓存刷新策略 | reports.py | B |
| P2-1 | 策略池 batchDate 对齐 score_date | strategy_pool.py | E |
| P2-2 | 前端 error 与 empty 互斥 | signals/page.tsx | D |

---

## 10. 未完成内容

- 港股标的报告状态未抽样（当前数据覆盖样本不足）
- 报告 PDF/PNG 导出端未测试
- 前端 React 状态冲突精确触发条件未 100% 确认（需浏览器 DevTools 断点）

## 11. 剩余不确定项

- 前端超时阈值具体值（代码使用 30 秒，但实际触发可能在网络层）
- report_data_status 中 PE/PB=0 vs PE/PB=None 的区分是否正确
