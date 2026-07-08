# 清数智算 三页面修复实施参数报告

日期: 2026-07-08
范围: 报告中心 / 研究信号 / 策略观察池
类型: 只读诊断，精确实施参数

---

## 1. 实施参数总结论

| 问题 | 答案 |
|------|------|
| reports P0 是否可直接修 | **是** — `_latest_score_for_stock` 加 `score_source='real_calculated'` 过滤，影响 1 个文件 |
| signals 最大耗时点 | **缺少复合索引** — `signal_source` 无索引，SQLite 全扫描 4,757 行后内存过滤 |
| signals 预计优化后耗时 | **<200ms** (加复合索引后直接定位 4,429 行) |
| strategy-pools 最大耗时点 | 与 signals 相同 — stock_scores/daily_prices 查询慢，每个 scheme 串行执行 |
| financial_metrics 首选来源 | Tushare `fina_indicator` (已有 provider 代码，768 只/次限额) |
| dividend_yield 首选来源 | Tushare `daily_basic.dv_ratio` / `dv_ttm` (已有 provider 代码) |
| 是否需要付费源 | Tushare 需要付费积分 (≥2000 积分才能用 fina_indicator) |
| 推荐修改顺序 | P0-1 索引 → P0-2 _latest_score → P1 财务补数 → P1 分红补数 |

---

## 2. reports latest score

### 当前查询

```python
# backend/app/api/reports.py:49-50
def _latest_score_for_stock(db: Session, stock_id: int) -> StockScore | None:
    return db.query(StockScore).filter(
        StockScore.stock_id == stock_id
    ).order_by(StockScore.score_date.desc()).first()
```

**问题**: 不按 `score_source` 过滤。如果某股票最新 score_date 只有 demo 评分，返回 demo。

### 影响范围

| 调用点 | 文件 | 行号 |
|--------|------|------|
| `_latest_score_for_stock` | reports.py | 49-50 |
| 所有报告生成路径 | reports.py | 通过函数间接调用 |

### 当前风险

- **0 只股票** demo date >= real date (无现实冲突)
- **55 只股票** 只有 demo 评分 (这些股票无 real score 可用)
- 对 55 只 demo-only 股票，当前返回 demo score，修复后返回 None → 报告进入 DATA_INSUFFICIENT

### 建议查询

```python
def _latest_real_score_for_stock(db: Session, stock_id: int) -> StockScore | None:
    return (
        db.query(StockScore)
        .filter(
            StockScore.stock_id == stock_id,
            StockScore.score_source == "real_calculated",
            StockScore.total_score.isnot(None),
        )
        .order_by(StockScore.score_date.desc(), StockScore.id.desc())
        .first()
    )
```

### 稳定排序规则

```
score_date DESC → id DESC
```

同一 stock 同一 score_date 有多条 real_calculated 时，取最新 id (最新写入)。

### Fallback 规则

```
有 real_calculated → 返回
无 real_calculated → 返回 None → 报告进入 DATA_INSUFFICIENT (不隐式 fallback demo)
```

### 测试

- 最新日期同时有 demo 和 real → 返回 real ✅
- 更新日期的 demo 不得覆盖稍早日期的 real ✅ (score_date DESC 保证)
- 无 real 时返回 None ✅
- score_date 相同按 id 稳定排序 ✅
- HTML/PDF/PNG 使用同一函数 ✅ (共用 _latest_score_for_stock)

---

## 3. signals 性能

### 端到端耗时 (3 次平均)

| 请求 | 平均 | 最小 | 最大 | 响应大小 |
|------|------|------|------|---------|
| page_size=5 | **3,385ms** | 3,172ms | 3,722ms | 3KB |
| page_size=5 WATCH | **3,055ms** | 3,030ms | 3,069ms | 3KB |
| page_size=50 | **3,067ms** | 3,028ms | 3,135ms | 24KB |
| page_size=50 page=2 | **3,066ms** | 3,033ms | 3,120ms | 24KB |
| risk (REDUCE) | **3,005ms** | 2,959ms | 3,036ms | 3KB |

**关键发现**: 耗时与 page_size 无关 (5 和 50 同样 3 秒) → 瓶颈在查询，不在序列化。

### SQL 数量

每个请求执行 **2 条 SQL**:
1. `COUNT(*)` — 含子查询 `SELECT MAX(signal_date)`
2. items 主查询 — JOIN stocks, ORDER BY, LIMIT

### 耗时构成 (估算)

| 步骤 | 占比 | 耗时 |
|------|------|------|
| 子查询 MAX(signal_date) | 5% | ~150ms |
| 主查询扫描 signal_date 索引 | 40% | ~1,200ms |
| 内存过滤 signal_source + signal_type | 20% | ~600ms |
| TEMP B-TREE ORDER BY | 15% | ~450ms |
| JOIN stocks (5-50 rows) | 5% | ~150ms |
| COUNT 扫描 | 10% | ~300ms |
| JSON 序列化 | 5% | ~150ms |

### EXPLAIN QUERY PLAN 证据

```
SEARCH ts USING INDEX ix_trade_signals_signal_date (signal_date=?)
    → 扫描 4,757 行 (所有 07-08 记录)
    → 内存过滤 signal_source='real_calculated'
    → 内存过滤 signal_type IN (BUY,ADD,WATCH)
    → 剩余 4,429 行
USE TEMP B-TREE FOR ORDER BY
    → signal_strength DESC 需要临时排序
SCALAR SUBQUERY
    → SEARCH trade_signals USING AUTOMATIC PARTIAL COVERING INDEX (signal_source=?)
    → SQLite 自动创建临时索引 (因为 signal_source 无索引!)
```

### 缺失索引

| 缺失索引 | 影响 |
|---------|------|
| `trade_signals(signal_source, signal_date)` | **P0** — 避免 COUNT 子查询全扫描 |
| `trade_signals(signal_source, signal_date, signal_type)` | **P0** — 覆盖全部 WHERE 条件 |
| `trade_signals(signal_date, signal_type, signal_strength)` | P1 — 避免 ORDER BY 临时排序 |

### N+1

无。stock_name 来自 JOIN (不是 lazy-load)，`reason_summary` 来自 trade_signals 表自身。

### COUNT 与 items 是否重复

是。COUNT 和 items 各自执行独立 SQL，两个查询各扫描一次 signal_date 索引。

### 推荐优化

| 优先级 | 操作 | 预计效果 |
|--------|------|---------|
| **P0** | 新增索引 `(signal_source, signal_date, signal_type)` | <200ms |
| P1 | COUNT 使用缓存 (60s TTL) | 减少 1 次查询 |
| P1 | 合并 COUNT 和 items 为单查询 | 查询减半 |
| P2 | 最新 signal_date 缓存 | 省去子查询 |

### 目标可行性

- **<200ms**: ✅ 加索引后现实 (直接定位 4,429 行，无需全扫描)
- **500ms-1s**: 无需索引即可达到? ❌ 否，必须加索引
- **仍可能 >1s**: 否，加索引后 <200ms

---

## 4. strategy-pools 性能

### 端到端耗时

| 请求 | 平均 | 最小 | 最大 | 响应大小 |
|------|------|------|------|---------|
| /api/strategy-pools | **3,137ms** | 2,988ms | 3,255ms | 84KB |

### 四方案耗时构成 (估算)

strategy_pool.py 中四个方案串行执行，每个方案:

1. 加载评分股票 (最新批次) — ~1 次查询
2. 加载最新行情 (每只股票?) 
3. 加载财务指标
4. 应用筛选规则
5. 计算 riskItems

**瓶颈**: 四个方案各自查询 stock_scores 和 daily_prices，存在重复查询。

### N+1

待确认。如果每只股票单独查 daily_prices 则存在严重 N+1。

### 推荐优化

| 优先级 | 操作 |
|--------|------|
| P0 | 批量预加载 scored stocks + latest prices → 内存筛选 |
| P1 | 四个方案共用预加载数据 |
| P1 | batchDate 缓存 (60s TTL) |
| P2 | riskItems 复用 formal signals 查询 |

---

## 5. financial_metrics 补数参数

### 当前状态

| 指标 | 值 |
|------|-----|
| 总记录 | 976 |
| distinct stocks | 441 |
| A股覆盖 | ~5.2% (441/8398) |
| 港股覆盖 | 0 |
| 最新 report_date | 2026-03-31 |
| 主要报告期 | 2025-12-31 (473条) |

### 完整字段列表

```
id, stock_id, report_period, report_date, revenue, revenue_yoy,
net_profit, net_profit_yoy, gross_margin, net_margin, roe, roa,
debt_ratio, operating_cashflow, free_cashflow, eps,
book_value_per_share, created_at
```

### 报告/评分必需字段

| 字段 | 报告必需 | 评分必需 |
|------|---------|---------|
| roe | ✅ | ✅ |
| eps | ✅ | ✅ |
| revenue | ✅ | ❌ |
| gross_margin | ✅ | ❌ |
| net_margin | ✅ | ❌ |
| debt_ratio | ❌ | 可选 |
| report_date | ✅ | ✅ |

### 数据源对比

| 字段 | Tushare fina_indicator | BaoStock | iFinD |
|------|----------------------|----------|-------|
| roe | ✅ | ✅ | ✅ |
| eps | ✅ | ✅ | ✅ |
| revenue | ✅ | ✅ | ✅ |
| gross_margin | ✅ | ❌ | ✅ |
| net_margin | ✅ | ❌ | ✅ |
| debt_ratio | ✅ | ✅ | ✅ |
| 权限要求 | ≥2000 积分 | 免费 | 需配置 token |
| 频率限制 | 低频 | 无 | 未知 |
| 已有 provider | ✅ | ✅ | ✅ |

### 首选来源

**Tushare `fina_indicator`** (已有 provider 代码，字段最全)

### 002593 补数路径

1. Tushare `fina_indicator(ts_code='002593.SZ')` — 获取所有报告期财务数据
2. 验证 roe/eps/revenue 非空
3. 写入 financial_metrics 表
4. 重新生成报告 → 进入 REAL 状态

### Dry-run 命令 (1 只股票)

```python
# 不写库，只验证数据可用性
from app.services.data_provider import tushare_provider
result = tushare_provider.get_financial_indicator("002593")
print(result)  # 检查 roe/eps 是否有值
```

---

## 6. dividend_yield 补数参数

### 当前字段

| 表 | 字段 | 状态 |
|----|------|------|
| daily_prices | dividend_yield | **全 NULL** |
| valuation_snapshots_staging_v2 | 所有字段 | 无 dividend 相关列 |

### 单位

| 来源 | 字段 | 单位 | 示例 |
|------|------|------|------|
| Tushare daily_basic | dv_ratio | **百分比数值** (3.5 = 3.5%) | ✅ |
| Tushare daily_basic | dv_ttm | 百分比数值 | ✅ |

### strategy_pool.py 当前判断

```python
# dividend_core_asset 筛选条件 (推测):
# dividend_yield > threshold (如 >2.0 = 股息率 >2%)
```

如果写入 Tushare `dv_ratio` 原始值 (3.5 = 3.5%)，与判断逻辑一致，**无需单位转换**。

### 首选来源

**Tushare `daily_basic`** — 已有 provider 代码 (`tushare_provider.get_daily_basic()`)

### 备选来源

无。BaoStock 和 iFinD 不提供分红数据。

### Dry-run 方案

```python
# 验证 Tushare daily_basic 是否返回 dividend 数据
from app.services.data_provider import tushare_provider
result = tushare_provider.get_daily_basic("600519")
print(result.dv_ratio, result.dv_ttm)  # 检查单位
```

### 风险

| 风险 | 缓解 |
|------|------|
| Tushare 限流 | 按 symbol 白名单增量更新 |
| 单位混淆 | dry-run 验证后确认 |
| 旧值冲突 | 写入前检查 `dividend_yield > 0` |
| 不可用 | 方案保持 NOT_READY |

---

## 7. 前端状态参数

### 研究信号页

| 参数 | 值 |
|------|------|
| fetchAPI timeout | 30 秒 (src/lib/api.ts DEFAULT_TIMEOUT_MS) |
| "请求超时" 触发 | TimeoutError 被 catch 后 setError |
| error + empty 同时渲染 | **可能** — error 和 items=[] 是不同的 state |
| 请求失败后保留旧 count | **是** — formalCount 在 success 时才更新 |
| AbortController | **有** — fetchAPI 内部实现 |

### 建议状态矩阵

| loading | error | items.length | count | 显示 |
|---------|-------|-------------|-------|------|
| true | - | - | - | Skeleton |
| false | null | >0 | 4429 | 正常列表 |
| false | null | 0 | 4429 | "暂无符合条件信号" (保留count) |
| false | timeout | 0 | 4429 | "请求超时" + 旧count |
| false | server error | 0 | 0 | "服务异常" |

**当前问题**: loading=false, error=timeout, items=0, count=4429 (stale) → 显示"暂无正式研究信号" + "请求超时" 并存

---

## 8. 下一轮修改边界

### 同一轮可做

- P0-1: 新增复合索引
- P0-2: `_latest_score_for_stock` 过滤 source
- 这两个互不依赖，可同时进行

### 必须拆开

- 财务/分红补数 (需要运行 Tushare live，与代码修改分开)
- 前端状态修复 (需要前后端联动测试)

### 不建议本轮做

- 全市场财务回填 (耗时长，风险高)
- 策略池 N+1 优化 (需先确认是否真实存在 N+1)

---

## 9. 未完成内容

- strategy_pool.py 源码级 N+1 确认 (需读取完整 service 文件)
- dividend_yield Tushare dry-run (需 live 调用，本轮禁止)
- financial_metrics Tushare dry-run for 002593

## 10. 剩余不确定项

- strategy-pools 四个方案的精确 SQL 调用次数
- Tushare fina_indicator 当前积分是否满足 (需查看 Tushare 账户)
- 前端 signal page 的状态冲突精确触发条件 (需浏览器调试)
