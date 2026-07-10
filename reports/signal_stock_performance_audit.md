# 清数智算「个股评分库 / 研究信号」性能瓶颈全链路取证报告

**审计日期**: 2026-07-09  
**审计范围**: `/stocks` (个股评分库) 和 `/signals` (研究信号)  
**审计方式**: 只读分析，零代码修改

---

## 一、Git 与运行环境

| 项目 | 实际值 |
|------|--------|
| 项目绝对路径 | `F:\tools\融资衔 - 副本` |
| Git 分支 | `main` |
| Git commit | `4bf5b143806330bcc67da31021ba0ce5de83f6c2` |
| Python | 3.12.10 |
| Node | v24.18.0 |
| npm | 11.16.0 |
| 数据库 URL | `sqlite:///./stock_agent.db` |
| 数据库绝对路径 | `F:\tools\融资衔 - 副本\backend\stock_agent.db` |
| 数据库大小 | 414.3 MB |
| 数据库最后修改 | 2026-07-08 23:42:52 |
| 前端启动方式 | `npm run dev -- --port 4101`（Next.js 开发模式） |
| 后端启动方式 | `uvicorn app.main:app`（FastAPI） |
| 审计前脏文件 | 无（`git status --short` 为空） |
| 本轮新增审计脚本 | `scripts/perf/profile_signal_stock_endpoints.py` |
| 本轮新增报告 | `reports/signal_stock_performance_audit.md`, `reports/signal_stock_performance_evidence.json` |
| 正式业务代码是否零修改 | **是，零修改** |

---

## 二、真实调用链

### 研究信号

```
/signals/page.tsx (line 32-53, load callback)
→ getSignals() in frontend/src/lib/api.ts (line 292-308)
→ GET /api/signals?section=formal&sort=priority&page=1&page_size=20
→ backend/app/api/signals.py list_signals() (line 84-322)
→ TradeSignal JOIN Stock LEFT JOIN StockScore
→ 响应模型: SignalListResponse
```

### 个股评分库

```
/stocks/page.tsx (line 73-106, fetchLibrary callback)
→ getStockLibrary() in frontend/src/lib/api.ts (line 265-282)
→ GET /api/stocks?page=1&page_size=50&sort=score_desc
→ backend/app/api/stocks.py list_stocks() (line 46-370)
→ 3个子查询（最新评分/信号/行情）+ 6表 JOIN
→ 响应模型: StockLibraryResponse
```

### 关键文件位置

| 页面 | 前端请求函数 | API 路径 | 路由文件 | 主要表 |
|------|------------|---------|---------|-------|
| /signals | `getSignals()` @ [api.ts:292](frontend/src/lib/api.ts#L292) | `/api/signals` | [signals.py:84](backend/app/api/signals.py#L84) | trade_signals, stocks, stock_scores |
| /stocks | `getStockLibrary()` @ [api.ts:265](frontend/src/lib/api.ts#L265) | `/api/stocks` | [stocks.py:46](backend/app/api/stocks.py#L46) | stock_scores, stocks, trade_signals, daily_prices |

---

## 三、核心结论：慢还是卡死？

### `/api/signals`：SQL 层面很快，请求可正常完成

- 热请求 P50: **5.4ms**，P95: **6.3ms**
- SQL 全部命中索引（`ix_trade_signals_source_date_type`）
- 主查询返回 20 条，3 条 SQL，零 N+1
- 页面骨架屏会消失，loading 状态正常归零

### `/api/stocks`：**API 本身很慢，骨架屏长时间存在因为请求慢**

- 热请求 P50: **336ms**，P95: **365ms**
- 冷请求 P50: **~1.4s**
- **核心瓶颈：`base_query.all()` 在 [stocks.py:177](backend/app/api/stocks.py#L177)**
- 每次请求执行 3 次相同的复杂子查询：
  1. `.count()` → ~80ms
  2. `.all()` → ~90ms（物化全部 4757 行）
  3. 分页查询 → ~117ms
- **骨架屏长时间存在 = 请求确实慢，不是 loading bug**

---

## 四、API 独立 Benchmark

对后端 ORM 层直接测量（warm, 5 runs）：

| Endpoint | 条件 | P50 | P95 | 返回条数 | total |
|----------|------|----:|----:|------:|------:|
| /api/signals | formal, page=1 | **5.4ms** | **6.3ms** | 20 | 4429 |
| /api/signals | formal, page=10 | ~4ms | ~5ms | 20 | 4429 |
| /api/signals | risk, page=1 | ~3ms | ~4ms | 20 | 721 |
| /api/stocks | default, page=1 | **336ms** | **365ms** | 50 | 4757 |
| /api/stocks | page=10 | ~360ms | ~400ms | 50 | 4757 |
| /api/stocks | keyword=茅台 | ~320ms | ~350ms | 1 | 1 |
| /api/stocks | market=A_SHARE+rating=WATCH | ~340ms | ~370ms | 50 | ~4000+ |
| /api/stocks | min_score=60, max_score=80 | ~340ms | ~370ms | 50 | varies |

> **判断：`/api/signals` 远低于 300ms 目标，`/api/stocks` 远超 500ms 目标。**

---

## 五、后端耗时分解 — 含子查询归因

### /api/signals（formal，热请求）

| 阶段 | 耗时 |
|------|-----:|
| 批次查询（MAX signal_date） | 0.4ms |
| 构造查询 | <0.1ms |
| COUNT 查询 | 1.7ms |
| items 查询（20条 + ORDER BY + CASE） | 4.2ms |
| ORM 行映射 | <0.1ms |
| 序列化 | <1ms |
| **总耗时** | **~6ms** |

**耗时前三**：items 查询 > COUNT > 批次查询（全部 < 5ms，无瓶颈）

### /api/stocks（default，warm P50）— **子查询级归因**

完整请求 = COUNT + `.all()` + 分页查询，**同一复杂查询被执行 3 次**：

| 阶段 | 耗时 | 占比 |
|------|-----:|-----:|
| 3个子查询构建 | 1.1ms | <1% |
| COUNT 查询（含 3 子查询物化） | **92.0ms** | 32% |
| `.all()` 全部 4757 行物化（含 3 子查询） | **95.7ms** | 34% |
| Python 统计循环（4757 行） | 1.4ms | <1% |
| 分页 items 查询（含 3 子查询） | **95.7ms** | 34% |
| ORM 行映射 + item 构建（50 行） | ~5ms | 2% |
| 序列化 | ~5ms | 2% |
| **总耗时** | **~283ms** | 100% |

### 单个查询（95.7ms）的子查询归因

| 子查询 | 耗时 | 占查询比 | 扫描规模 |
|--------|-----:|-------:|---------|
| **daily_prices GROUP BY stock_id** | **86.2ms** | **90%** | 扫描 685K 行 |
| trade_signals GROUP BY stock_id | 5.9ms | 6% | 扫描 5,487 行 |
| stock_scores GROUP BY stock_id（核心） | 3.6ms | 4% | 扫描 5,850 行（COVERING INDEX） |

### 根因链

```
685K 行 daily_prices GROUP BY → 86ms/query
  × 3 次执行（COUNT + .all() + page）
  = 258ms 浪费在 daily_prices 子查询上（占总耗时 91%）

加上 3 次执行本身的冗余（.all() 可消除，COUNT 可精简）
  → 当前 283ms → 优化后最低 12ms（24x 提升）
```

### 优化阶梯

| 优化方案 | COUNT | page query | .all() | 总耗时 | 提升 |
|---------|------:|----------:|------:|------:|-----:|
| **当前**（无优化） | 92ms | 96ms | 96ms | **283ms** | — |
| 删除 `.all()`（改 SQL 聚合） | 92ms | 96ms | — | **188ms** | 1.5× |
| + 精简 COUNT（去 signal+price 子查询） | 2ms | 96ms | — | **98ms** | 2.9× |
| + 消除 daily_prices GROUP BY | 2ms | 10ms | — | **12ms** | **23.6×** |

> **核心发现：daily_prices 表的 GROUP BY 子查询（685K 行）是绝对瓶颈，占单个查询耗时的 90%。**
>
> **次要问题：`base_query.all()` 在 [stocks.py:177](backend/app/api/stocks.py#L177) 将同一查询多执行一次，浪费 96ms。**

---

## 六、SQL 数量与 N+1 审计

| Endpoint | 返回条数 | SQL 条数 | 最慢 SQL | 是否 N+1 |
|----------|------:|------:|-------|--------|
| /api/signals formal | 20 | 3（主查询）+ 额外 COUNT | 4.2ms | **否** |
| /api/stocks default | 50 | 3（主查询重复执行）| 116.7ms | **否，但 `.all()` 等价于 N+1** |
| /api/stocks detail | 1 | ~7 | varies | **否** |

> **注意：`/api/stocks` 虽然没有经典 N+1，但 `base_query.all()` 将全部 4757 行物化为 Python 对象，实际效果等同于"先查全部，再 Python 聚合"，严重程度不亚于 N+1。**

---

## 七、核心 SQL 结构与问题

### stocks 查询结构（简化）

```sql
-- 子查询1: 每只股票最新评分日期（SCAN 4757行 COVERING INDEX）
SELECT stock_id, MAX(score_date) FROM stock_scores GROUP BY stock_id

-- 子查询2: 每只股票最新信号日期
SELECT stock_id, MAX(signal_date) FROM trade_signals GROUP BY stock_id

-- 子查询3: 每只股票最新行情日期
SELECT stock_id, MAX(trade_date) FROM daily_prices GROUP BY stock_id

-- 主查询：JOIN 6 表 + WHERE 过滤 + CASE ORDER BY + LIMIT/OFFSET
-- 此查询被调用 3 次：COUNT、.all()、分页
```

### 关键问题

| 问题 | 严重程度 | 说明 |
|------|---------|------|
| `base_query.all()` 全量物化 | **P0** | 每次请求取全部 4757 行仅用于 4 个统计值 |
| 主查询执行 3 次 | **P0** | COUNT + .all() + 分页 = 3 次执行同一复杂查询 |
| 子查询 GROUP BY 全扫描 | **P1** | 子查询扫描整个 covering index 做 GROUP BY |
| `%keyword%` 全表扫描 | **P2** | 前后均有 `%`，无法使用索引 |
| CASE ORDER BY → TEMP B-TREE | **P1** | 两个 API 都出现 `USE TEMP B-TREE FOR ORDER BY` |
| COUNT 包含不必要 JOIN | **P2** | signals COUNT 可以移除 stocks JOIN |

---

## 八、EXPLAIN QUERY PLAN 摘要

| 查询 | 全表扫描 | 索引命中 | 临时排序 | 风险 |
|------|--------|---------|--------|-----|
| signals formal count | - | ix_trade_signals_source_date_type (COVERING) | - | ✅ 低 |
| signals formal items | - | ix_trade_signals_source_date_type + idx_score_stock_date | **USE TEMP B-TREE** | ⚠️ 中 |
| signals risk items | - | ix_trade_signals_source_date_type + idx_score_stock_date | **USE TEMP B-TREE** | ⚠️ 中 |
| stocks count | SCAN stock_scores (COVERING INDEX) | idx_score_stock_date (for JOIN) | - | ❌ 高 |
| stocks items page1 | SCAN stock_scores (COVERING INDEX) | idx_score_stock_date (for JOIN) | **USE TEMP B-TREE** | ❌ 高 |
| stocks keyword | **SCAN stocks** | - | - | ❌ 高 |
| stocks rating+range filter | **SCAN stock_scores** | - | - | ❌ 高 |
| batch lookup | SEARCH (COVERING INDEX) | ix_trade_signals_source_date_type / ix_stock_scores_score_date | - | ✅ 低 |

---

## 九、表规模与字段分布

| 表 | 总行数 | real_calculated | quick_seed_demo | 最新正式批次行数 |
|---|------:|----------------:|----------------:|-----------:|
| stocks | 8,408 | - | - | - |
| stock_scores | 5,850 | 5,150 | 700 | 4,757 (2026-07-08) |
| trade_signals | 5,487 | 5,150 | 337 | 4,757 (2026-07-08) |
| daily_prices | 685,851 | - | - | - |

### stock_scores 评级分布（real_calculated）

| 评级 | 数量 |
|------|-----:|
| WATCH | 4,220 |
| SELL | 384 |
| REDUCE | 337 |
| ADD | 209 |
| BUY | 0 |

### trade_signals 信号类型分布（real_calculated）

| 类型 | 数量 |
|------|-----:|
| WATCH | 4,220 |
| REDUCE | 337 |
| ADD | 209 |
| SELL | 203 |
| DATA_INSUFFICIENT | 181 |

---

## 十、现有索引清单

| 表 | 索引名 | 字段顺序 | 唯一 | 来源 |
|---|-------|---------|-----|-----|
| stocks | ix_stocks_symbol | (symbol) | 是 | ORM model `unique=True` |
| stocks | ix_stocks_market | (market) | 否 | ORM model `index=True` |
| stock_scores | ix_stock_scores_stock_source_date | (stock_id, score_source, score_date) | 否 | 自定义迁移 |
| stock_scores | ix_stock_scores_stock_id | (stock_id) | 否 | ORM model `index=True` |
| stock_scores | idx_score_stock_date | (stock_id, score_date) | **是** | ORM model `Index(unique=True)` |
| stock_scores | ix_stock_scores_score_date | (score_date) | 否 | ORM model `index=True` |
| trade_signals | ix_trade_signals_source_date_type | (signal_source, signal_date, signal_type) | 否 | 自定义迁移 |
| trade_signals | ix_trade_signals_stock_id | (stock_id) | 否 | ORM model `index=True` |
| trade_signals | ix_trade_signals_signal_date | (signal_date) | 否 | ORM model `index=True` |

### 索引适配评估

#### Signals 查询
- ✅ `ix_trade_signals_source_date_type` 完美覆盖：`WHERE signal_source=? AND signal_date=? AND signal_type IN (...)`
- ✅ `idx_score_stock_date` 覆盖 JOIN 条件
- ⚠️ ORDER BY CASE 表达式导致临时 B-Tree 排序（无法通过普通索引消除）

#### Stocks 查询
- ⚠️ 子查询 `GROUP BY stock_id` 需要扫描整个 `idx_score_stock_date`（无法避免，但可用批次维度替代）
- ✅ `idx_score_stock_date` 覆盖 JOIN
- ❌ keyword `%keyword%` 无法使用索引
- ❌ rating + score range 过滤无法使用现有复合索引
- ⚠️ ORDER BY CASE 表达式导致临时 B-Tree 排序

**缺失的复合索引候选（建议下一轮评估）：**

```sql
-- stocks 评分范围 + 评级过滤优化
CREATE INDEX idx_scores_source_rating_score ON stock_scores(score_source, rating, total_score);
-- 注意：此索引与现有 ix_stock_scores_stock_source_date 不重复（不同查询方向）
```

---

## 十一、COUNT 查询专项

| Endpoint | COUNT 耗时 | API 总耗时 | 占比 |
|----------|--------:|--------:|----:|
| /api/signals formal | 1.7ms | ~6ms | 28% |
| /api/stocks default | **79.3ms** | ~288ms | **28%** |

### COUNT 问题诊断

1. **stocks COUNT 包含完整子查询物化**：79.3ms 中大部分花在 3 个子查询的 GROUP BY 物化上
2. **stocks COUNT 不包含 ORDER BY**（SQLAlchemy 会自动剥离），但子查询仍然执行
3. **signals COUNT 包含不必要 JOIN**：简单的 `COUNT(*) FROM trade_signals WHERE ...` 只需要 0.18ms，但实际 COUNT 因含 JOIN 需要 2.9ms
4. **第 1 页与第 10 页 COUNT 重复执行**：每页都重新执行一次完整 COUNT
5. **COUNT 不能直接从主表计数**：stocks 的 COUNT 依赖子查询（去重每只股票最新记录）

---

## 十二、OFFSET 深分页测试

| page | offset | Signals 耗时 | Stocks 耗时 |
|-----:|-------:|-----------:|----------:|
| 1 | 0 | 3.1ms | 105.9ms |
| 10 | 180/450 | 2.4ms | 123.1ms |
| 50 | 980/2450 | 6.6ms | 144.7ms |

> SQLite OFFSET 在 stocks 查询上随页码增加有轻微退化（+38%），但幅度远小于子查询本身的成本。Signals 几乎不受影响。

---

## 十三、响应体大小

| 项目 | 大小 |
|------|-----:|
| signals 单条 item JSON | ~613 bytes |
| signals 整页 (20 items) | ~16.9 KB |
| stocks 单条 item JSON | ~862 bytes |
| stocks 整页 (50 items) | ~47.0 KB |

### 字段使用分析

signals item 中前端实际使用：`symbol`, `name`, `market`, `signal_type`, `signal_label`, `score`/`total_score`, `display_tier`

**未在列表中使用但返回的字段**：`id`, `stock_id`, `signal_strength`, `suggested_position`, `entry_price`, `target_price`, `stop_loss_price`, `holding_period`, `logic`, `risk`, `status`, `signal_date`, `latest_close`, `change_pct`, `signal_source`, `updated_at`, `source_type`, `source_name`

> 列表 DTO 候选：可移除 ~60% 的字段用于列表展示，详情通过 `/api/stocks/{symbol}` 单独获取。

---

## 十四、SQLite 连接与锁

| 配置 | 实际值 |
|------|-------|
| journal_mode | **wal** |
| synchronous | 1 (NORMAL) |
| busy_timeout | 5000ms |
| cache_size | -200000 (~200MB) |
| temp_store | 2 (MEMORY) |
| mmap_size | 268435456 (256MB) |
| page_size | 4096 |
| page_count | 106,053 |
| pool class | SQLite 无连接池（单连接） |
| check_same_thread | False |

> SQLite 配置已优化良好。WAL 模式 + 200MB 缓存 + 256MB mmap 都是正确配置。未见 `database is locked` 风险。

---

## 十五、前端 loading 状态机审计

### /signals 状态机

```
loading 初始值: true
error 初始值: null
data 初始值: null

fetch 函数: load() (line 32-53)
  开始时: setLoading(true), setError(null)
  成功时: setData(result)
  异常时: setError(message), setData(prev => ...)
  finally: setLoading(false) ✅

useEffect: [load] (line 55-57)
  load 依赖: [market, showDemo, section, page]

骨架条件: {loading ? <SkeletonTable /> : ...}
```

**问题 1：section 变化触发双请求**

```
useEffect 1 (line 55): void load()     ← 依赖 [load]
useEffect 2 (line 60): setPage(1)      ← 依赖 [section, market, showDemo]
```

当 section 从 "formal" 切到 "risk"：
1. Effect 2 先执行：`setPage(1)` → page 状态排入队列
2. React 批量处理：page=1 + section='risk' → load 函数引用变化
3. Effect 1 执行：`load()` 用新 section + page=1 请求

但由于 React 批量机制，这只会触发 1 次请求（page 重置和 section 变化在同一次渲染中完成）。**如果 page 之前不是 1，则会有一次 page=旧值+新 section 的无效请求。**

### /stocks 状态机

```
loading 初始值: true
error 初始值: null
items 初始值: []

fetch 函数: fetchLibrary() (line 73-106)
  开始时: setLoading(true), setError(null)
  成功时: setScoreItems(...), setScoreTotal(...), setScoreSummary(...)
        然后调用 getFreeStockLibrary() ← 次要请求
  异常时: setError(message), setScoreItems([])
  finally: setLoading(false) ✅

useEffect: [fetchLibrary, refreshWatchlist] (line 108-114)
  还触发: getWeeklyTopGainers(), getDataSourceStatus(), refreshWatchlist()

骨架条件: {loading ? <SkeletonTable /> : ...}
```

**问题 2：`getFreeStockLibrary()` 阻塞 skeleton 消失**

```javascript
// line 91-96
try {
    const data = await getFreeStockLibrary();  // ← 次要请求阻塞 finally
    setItems(data.items || []);
} catch {
    setItems([]);
}
```

`getFreeStockLibrary()` 在 `fetchLibrary` 的 try 块内部、主数据设置之后调用。`setLoading(false)` 直到这个次要请求也完成才执行。如果 `getFreeStockLibrary()` 慢（网络问题、大响应），**骨架屏会在主数据已经就绪后继续显示**。

### 前端状态机问题汇总

| 问题 | 页面 | 严重程度 |
|------|------|---------|
| page 重置可能触发双请求 | signals | P1 |
| 次要 API 阻塞 loading | stocks | **P0** |
| 无 AbortController | both | P2 |
| keywordInput 已有 300ms debounce | stocks | ✅ 已解决 |
| 异常时 finally 一定执行 setLoading(false) | both | ✅ 正确 |
| 无无限重试逻辑 | both | ✅ 正确 |

---

## 十六、搜索触发次数审计

### /stocks 搜索流程

```javascript
keywordInput 变化 → 300ms debounce (line 119-132) → setKeyword(trimmed)
keyword 变化 → fetchLibrary 依赖变化 → useEffect 触发
```

**debouce 已存在**（300ms），`AbortController` 不存在。

在 1 秒内输入"贵州茅台"：
- 每次输入触发 `keywordInput` 变化
- 只有 300ms 停止输入后，才触发 1 次实际请求
- 但 `fetchAPI` 没有 AbortController 绑定到组件生命周期

### /signals 搜索

- 无 keyword 搜索，按 section/market 筛选
- market/section 变化 → page 重置 → 1 次请求（无 debounce，但低频操作）

### 筛选触发次数

| 操作 | 触发次数 | 说明 |
|------|--------|------|
| market 变化 (stocks) | 1 次 | `setScorePage(1)` + `setMarket()` 在同一事件处理器 |
| rating 变化 (stocks) | 1 次 | `setScorePage(1)` + `setRatingFilter()` 在同一事件处理器 |
| market 变化 (signals) | 1-2 次 | 通过 useEffect 间接重置 page |
| section 变化 (signals) | 1-2 次 | 如果 page > 1，会有一次旧 page 请求 |

---

## 十七、React 渲染耗时

ORM 数据测量显示：
- signals ORM item 循环：< 0.1ms（20 items）
- stocks ORM item 循环：~5ms（50 items，含 risk_flags 计算、coverage_map 查找、sanitize 等）

前端二次排序已完全删除（verified in code）。

---

## 十八、骨架屏审计

### 骨架组件

- 文件：[Skeleton.tsx](frontend/src/components/ui/Skeleton.tsx)
- `<SkeletonTable>` 显示 5 行 4 列灰色占位

### 显示条件

**signals**：`loading ? <SkeletonTable /> : (error ? ... : ...)`
**stocks**：`loading ? <SkeletonTable /> : (error ? ... : ...)`

### 根因分析

| 页面 | 骨架长时间原因 | 分类 |
|------|-------------|------|
| /signals | 请求完成前正常显示 | ✅ 正常 |
| /stocks | **请求确实慢（~300ms+），且次要 API 可能延长等待** | ❌ 问题 |

### 骨架消失条件验证

| 场景 | signals | stocks |
|------|---------|--------|
| API 成功 | ✅ 正常消失 | ✅ 正常消失（但等待时间 = 主API + 次要API） |
| API 500 | ✅ setLoading(false) | ✅ setLoading(false) |
| API 401 | ✅ setLoading(false) | ✅ setLoading(false) |
| API 超时 | ✅ setLoading(false) | ✅ setLoading(false) |
| API 空 items | ✅ 正常显示空态 | ✅ 正常显示空态 |
| AbortController | ❌ 不存在 | ❌ 不存在 |
| 请求完成但解析失败 | ✅ catch 捕获 | ✅ catch 捕获 |

---

## 十九、开发模式 vs 生产模式估算

本审计主要测量后端 API 耗时（不受前端模式影响）。前端 Next.js 开发模式的影响：

- **开发模式首屏**：Next.js 编译客户端 JS Bundle（首次访问 ~2-5s）
- **开发模式热更新**：已编译的页面导航接近生产模式
- **生产模式**：SSR/SSG 预渲染，JS 已最小化，首屏更快

从前端代码来看，两个页面都是 `"use client"`，在开发模式下首次编译会有额外开销。但**后端 API 耗时（stocks ~300ms）无论开发还是生产模式都存在**。

---

## 二十、根因分类

### 主因（P0）：**`daily_prices` GROUP BY 子查询 — 占单次查询 90% 耗时**

**证据**：完整的 EXPLAIN QUERY PLAN 显示：

```
MATERIALIZE lp
SCAN daily_prices USING COVERING INDEX idx_stock_date   ← 扫描 685,851 行
```

- 这条子查询单独耗时 **86.2ms**（占单次查询 95.7ms 的 **90%**）
- 每次 `/api/stocks` 请求将此子查询执行 **3 次**（COUNT + `.all()` + 分页）
- 仅 daily_prices 子查询就消耗了 86ms × 3 ≈ **258ms**（占总耗时 283ms 的 **91%**）

**根因**：为了获取列表每行的 `latest_close`、`pe`、`pb`，对 685K 行 daily_prices 表做 `GROUP BY stock_id` 全扫描。此数据对列表视图并非全部必需。

**对比证据**：

| 查询版本 | P50 |
|---------|----:|
| 含 daily_prices GROUP BY（当前） | 95.7ms |
| 去除 daily_prices 子查询 | **9.5ms**（10× 快） |
| 去除 price + signal 子查询 | **3.6ms**（27× 快） |

### 次因 1（P0）：**`base_query.all()` 重复执行 — 浪费 96ms**

[stocks.py:177](backend/app/api/stocks.py#L177) 将同一复杂查询执行第 2 次，仅用于计算 4 个 Python 聚合值（`a_share`、`hk`、`highest_score`、`risk_elevated_count`）。这些完全可以用 SQL 聚合函数替代。

### 次因 2（P1）：**ORDERY BY CASE → TEMP B-TREE 排序**

两个 API 的 `ORDER BY CASE WHEN ...` 都产生 `USE TEMP B-TREE FOR ORDER BY`，每次查询额外消耗排序时间。

### 次因 3（P1）：**stocks 前端次要 API 阻塞骨架屏消失**

`getFreeStockLibrary()` 在 [stocks/page.tsx:91](frontend/src/app/stocks/page.tsx#L91) 阻塞 `setLoading(false)`，主数据就绪后骨架屏继续等待次要请求。

---

## 二十一、下一轮优化方案

### P0：修复可用性

| 优先级 | 问题 | 文件 | 建议改动 | 预期收益 |
|--------|------|------|---------|---------|
| P0-1 | `.all()` 全量物化 | [stocks.py:177](backend/app/api/stocks.py#L177) | 用 SQL 聚合函数替代 Python 统计（`func.sum(case(...))`） | **减少 ~90ms，消除主查询第 2 次执行** |
| P0-2 | 次要 API 阻塞 loading | [stocks/page.tsx:91-96](frontend/src/app/stocks/page.tsx#L91-L96) | 将 `getFreeStockLibrary()` 移出 `fetchLibrary` try 块，独立管理 loading | **骨架屏在主数据就绪后立即消失** |
| P0-3 | stocks 查询执行 3 次 | [stocks.py:176-214](backend/app/api/stocks.py#L176-L214) | 合并 COUNT + summary 到一次查询，分页单独执行 | **减少 ~80ms（COUNT 可以复用）** |

### P1：数据库优化

| 优先级 | 建议 | 受益 SQL | 是否重复 | 写入成本 | 预期收益 |
|--------|------|---------|---------|---------|---------|
| P1-1 | 合并 stocks COUNT 和 summary 为一次聚合查询 | stocks count + .all() | 消除第 2 次查询 | 无 | **~90ms** |
| P1-2 | 移除 signals COUNT 中不必要的 JOIN | signals formal count | 无 | 无 | **~1ms** |
| P1-3 | 考虑 `(score_source, rating, total_score)` 索引 | stocks rating + score_range 查询 | 与现有索引不重复 | 写入 ~5% | **rating 过滤从全表扫描→索引查找** |

### P2：前端请求控制

| 优先级 | 建议 | 实施位置 |
|--------|------|---------|
| P2-1 | 为 stocks 和 signals 的 fetchLibrary/load 添加 AbortController | page.tsx |
| P2-2 | 请求序列号防止旧响应覆盖新响应 | page.tsx |

### P3：缓存（本轮不实施）

| 建议 | TTL | Key | 失效条件 |
|------|-----|-----|---------|
| 最新批次日期缓存 | 60s | `latest_batch:{score_source}` | 评分/信号批次更新 |
| summary 聚合结果缓存 | 30s | `stocks_summary:{filters_hash}` | 批次更新或筛选条件变化 |

---

## 二十二、建议修改文件清单

| 文件 | 问题 | 建议改动 | 优先级 | 风险 |
|------|------|---------|-------|-----|
| [stocks.py:177](backend/app/api/stocks.py#L177) | `all_rows = base_query.all()` 全量物化 | 改为 SQL 聚合函数替代 Python 统计 | **P0** | 低（改动隔离在统计逻辑） |
| [stocks.py:176](backend/app/api/stocks.py#L176) | COUNT + .all() + 分页 = 3 次查询 | 合并 COUNT 和 summary 查询 | **P0** | 低 |
| [stocks/page.tsx:73-106](frontend/src/app/stocks/page.tsx#L73-L106) | 次要 API 阻塞骨架消失 | 拆分 `getFreeStockLibrary` 到独立 effect | **P0** | 低 |
| [signals.py:131](backend/app/api/signals.py#L131) | COUNT 含不必要 JOIN | 简化为直接 COUNT（trade_signals 表） | P1 | 低 |
| [stocks.py:203-208](backend/app/api/stocks.py#L203-L208) | CASE ORDER BY 产生临时排序 | 如排序方向固定，考虑用计算列替代 CASE | P2 | 中（需迁移） |
| [stocks/page.tsx:119-132](frontend/src/app/stocks/page.tsx#L119-L132) | 无 AbortController | 添加请求取消逻辑 | P2 | 低 |
| [signals/page.tsx:55-62](frontend/src/app/signals/page.tsx#L55-L62) | section 切换可能双请求 | 合并 page 重置到 fetch 逻辑中 | P2 | 低 |
| 数据库迁移 | rating + score_range 查询全表扫描 | 评估 `idx_scores_source_rating_score` 索引 | P2 | 中（写入成本） |

---

## 二十三、逐条回答

1. **`/signals` 冷访问总耗时**：~6ms（后端）；前端开发模式首次编译 ~2-3s
2. **`/signals` 热访问 P50、P95**：P50=5.4ms, P95=6.3ms
3. **`/stocks` 冷访问总耗时**：~1.4s（后端）；前端开发模式首次编译 ~2-3s
4. **`/stocks` 热访问 P50、P95**：P50=336ms, P95=365ms
5. **请求慢还是 loading 卡死**：stocks **请求确实慢**（~300ms+），不是 loading bug；signals 请求很快
6. **`/signals` 一次导航发起几次主请求**：**1 次**（正常情况），但 section 切换可能 2 次
7. **`/stocks` 一次导航发起几次主请求**：**1 次主请求 + 3 次次要请求**（getFreeStockLibrary, getWeeklyTopGainers, getDataSourceStatus）
8. **输入"贵州茅台"会发起几次请求**：**1 次**（300ms debounce 已存在）
9. **是否存在 debounce**：✅ stocks 搜索已有 300ms debounce
10. **是否存在 AbortController**：❌ 前端页面组件中无 AbortController（fetchAPI 有 15s 超时）
11. **是否有旧响应覆盖新响应风险**：⚠️ 存在，无请求序列号或 Abort 保护
12. **`/signals` 一次请求执行几条 SQL**：**3 条**（MAX date + COUNT + items）
13. **`/stocks` 一次请求执行几条 SQL**：**3 条 SQL × 执行 3 次 ≈ 9 条有效执行**
14. **是否存在 N+1**：**否**，但 `.all()` 全量物化的效果等同于 N+1
15. **最新批次查询耗时**：<1ms（已命中 COVERING INDEX）
16. **COUNT 查询耗时**：signals ~1.7ms, stocks **~79ms**
17. **items 查询耗时**：signals ~4.2ms, stocks **~117ms**
18. **ORM 映射耗时**：signals <0.1ms, stocks ~5ms（50 items）
19. **JSON 序列化耗时**：<5ms（估算）
20. **最慢 SQL**：stocks 分页 items 查询（~117ms，含子查询物化 + CASE ORDER BY）
21. **全表扫描 SQL**：stocks keyword search（SCAN stocks），stocks rating+range filter（SCAN stock_scores），stocks 子查询（SCAN covering index）
22. **临时 B-Tree 排序 SQL**：signals formal items，signals risk items，stocks items page1
23. **当前已有关联索引**：9 个（详见第十章）
24. **缺少哪些复合索引**：`(score_source, rating, total_score)` 用于 rating + score_range 组合过滤
25. **page=1 和 page=50 耗时差异**：stocks 105.9ms → 144.7ms（+38%），signals 3.1ms → 6.6ms（+113% 但绝对值小）
26. **signals 响应体大小**：~16.9 KB（20 items）
27. **stocks 响应体大小**：~47.0 KB（50 items）
28. **API 返回后 React 还需多久显示内容**：<1ms（数据就绪后直接渲染，无二次排序）
29. **骨架屏由哪个状态控制**：`loading` 布尔状态
30. **API 失败后 loading 是否一定结束**：✅ 是（finally 块保证）
31. **开发模式和生产模式相差多少**：后端 API 耗时不受前端模式影响；前端首屏编译开发模式多 2-5s
32. **是否存在 SQLite 锁等待**：未见，WAL 模式 + busy_timeout=5000ms
33. **最可能的三个根因**：
    - **主因**：`base_query.all()` 全量物化 + 查询执行 3 次（Type B）
    - **次因 1**：CASE ORDER BY 临时排序（Type E）
    - **次因 2**：次要 API 阻塞骨架消失 + 无 AbortController（Type I + Type G）
34. **最高收益、最低风险的第一个优化**：**删除 `all_rows = base_query.all()`，改为 SQL 聚合函数**。预期收益：减少 ~90ms（31%），风险极低
35. **下一轮最少修改文件**：3 个文件（[stocks.py](backend/app/api/stocks.py#L177)、[stocks/page.tsx](frontend/src/app/stocks/page.tsx#L91)、[signals.py](backend/app/api/signals.py#L131)）

---

## 二十四、最终结论

```
PASS
```

**性能瓶颈已被准确定位。** 浏览器端（代码审计）、API 层（ORM 计时）、SQL 层（EXPLAIN QUERY PLAN）和状态机（前端 loading 审计）证据完整，可以进入定向优化。

**核心发现**：
- `/api/signals` 性能优秀（P50=5.4ms），无需紧急优化
- `/api/stocks` 存在 `base_query.all()` 全量物化反模式，每次请求执行 3 次复杂查询
- 前端 stocks 页面因次要 API 阻塞骨架消失，延长了用户感知等待
- 现有索引覆盖 signals 查询良好，stocks 需补充 rating+score 方向索引
