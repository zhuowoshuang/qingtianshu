# 《清数智算个股评分库 P1 性能诊断报告》（路线 B：基线 + 诊断，未改 schema）

## 0. 本轮范围声明

按用户指令执行**路线 B**：只做基线重新测量 + 查询结构诊断 + daily_prices 四方案副本实测 + 候选索引副本实验，**不修改 stocks.py、不加索引、不改 schema**，输出诊断报告与推荐方案。

真实浏览器验收不在本轮范围（headless agent 无浏览器自动化能力，已在会话中明示并获用户确认走 B）。

## 1. Git 与数据库状态

- 修改前分支：`main`
- 修改前 HEAD：`c2b63aa533e36abc8044ae4554f04d0e820c1597`
- 工作树：已将无关脏文件隔离至 `stash@{0}`（profile/dashboard/AuthGuard/PageShell/api/alembic/user_preference）
- `backend/app/api/stocks.py` 最后改动：`6691e99 refactor(stocks): 诊断缓存抽函数加锁 + 兜底去行情膨胀 + SQL 上限契约`（本会话前几轮已落地）

生产数据库 `backend/stock_agent.db`：

| 项 | 值 |
|---|---|
| 绝对路径 | `F:\tools\融资衔 - 副本\backend\stock_agent.db` |
| 大小 | 448,507,904 bytes (428MB) |
| SHA256 | `4a5271bea156aab5...`（前 16 位） |
| PRAGMA integrity_check | `ok` |
| PRAGMA journal_mode | `wal` |
| stocks 行数 | 8,421 |
| stock_scores 行数 | 5,852 |
| trade_signals 行数 | 5,632 |
| daily_prices 行数 | 695,390 |

测试副本 `tmp/perf/stock_agent_stocks_p1.db`：SHA256 与源库一致，integrity ok。

**本轮未修改生产数据库，未加索引，未改 schema。**

## 2. 重要纠偏：上一轮 453ms 测的是重构前

上一轮报告（`reports/stock_library_performance_optimization.md`）记录 P50=453.45ms、aggregate SQL 259ms、items SQL 173ms、顶层 SQL 3 条。

但当前 HEAD 的 `stocks.py` 已含本会话前几轮落地的重构（commit `6691e99`）：删除 `base_query.all()` 全量物化、total+summary 改 SQL 聚合、兜底去行情膨胀、诊断缓存抽函数加锁。**上一轮报告测的是重构前的旧实现**，其结论已过时。

本轮在副本库上用 SQLAlchemy `before_cursor_execute`/`after_cursor_execute` event listener 捕获真实 SQL 文本与逐条耗时，预热 3 次后正式测 10 次。

## 3. 当前真实基线（9 场景）

`reports/stock_library_p1_performance_before.json`：

| 场景 | P50 | P95 | SQL数 | agg P50 | items P50 | price P50 |
|---|---:|---:|---:|---:|---:|---:|
| default_p1 | **76.9** | 83.6 | 4 | 36.9 | 37.4 | 1.0 |
| page10 | 80.3 | 92.0 | 4 | 36.9 | 40.6 | 1.5 |
| page50 | 85.0 | 99.0 | 4 | 36.2 | 46.8 | 1.6 |
| keyword_maotai | 4.1 | 15.6 | 5 | 1.0 | 1.0 | 1.0 |
| market_a | 79.0 | 96.6 | 4 | 39.7 | 38.4 | 2.0 |
| market_hk | 1.5 | 4.4 | 5 | 0.0 | 0.0 | 0.0 |
| rating_watch | 68.0 | 70.8 | 4 | 31.7 | 34.4 | 2.0 |
| score_60_80 | 70.6 | 76.2 | 4 | 35.2 | 34.1 | 2.1 |
| combo | 66.3 | 78.3 | 4 | 34.2 | 32.8 | 0.4 |

**结论：当前默认 P50=76.9ms、P95=83.6ms，已远优于 PASS 目标（P50≤220ms、P95≤300ms）和理想目标（P50≤150ms、P95≤220ms）。9 场景全部达标。**

## 4. 当前真实 SQL 结构与 EXPLAIN（4 条顶层）

`reports/stock_library_p1_query_plan_before.json` 保存全文 + EXPLAIN。

### SQL[0] latest batch（0.0ms）

```sql
SELECT max(score_date) FROM stock_scores WHERE score_source = ?
```
EXPLAIN：`SEARCH stock_scores USING INDEX ix_stock_scores_score_date`。已命中索引，无问题。

### SQL[1] total + 筛选摘要（P50≈37ms）

对 `filtered_rows` 子查询做 `count/sum/max`。EXPLAIN 显示 5 个 MATERIALIZE（financial_stats / technical_stats / demo_score_flags / latest_display_score / price_stats）均用 COVERING INDEX 全扫，**无全表 GROUP BY daily_prices**。子查询 `latest_display_score` 命中 `ix_stock_scores_stock_source_date`。

### SQL[2] 全局诊断（P50≈36ms）

`_build_diagnostic_summary_row`：5 类计数 + 最高分。EXPLAIN 显示 `CO-ROUTINE latest_display_score` + 多个 MATERIALIZE + 2 个 SCALAR SUBQUERY（real_score_count / demo_score_count 各扫 `ix_stock_scores_stock_source_date` covering index）。

**拆解 12 统计项归属**：

| 统计项 | 跟随筛选 | 依赖表 | 是否前端展示 | 当前是否需 daily_prices |
|---|---|---|---|---|
| A total | 是 | filtered_rows(stocks+scores) | 是 | 否 |
| B a_share | 是 | filtered_rows | 是 | 否 |
| C hk | 是 | filtered_rows | 是 | 否 |
| D highest_score | 是 | filtered_rows | 是 | 否 |
| E risk_elevated | 是 | filtered_rows+signals | 是 | 否 |
| F real_score_count | 否 | stock_scores | 是 | 否 |
| G demo_score_count | 否 | stock_scores | 否(仅返回) | 否 |
| H formal_real_count | 否 | diagnostics_rows | 是 | **是**（price_count>=30） |
| I real_observation_count | 否 | diagnostics_rows | 是 | **是** |
| J data_quality_limited_count | 否 | diagnostics_rows | 否(仅返回) | **是** |
| K data_insufficient_count | 否 | diagnostics_rows | 否(仅返回) | **是** |
| L real_highest_score | 否 | diagnostics_rows | 否(仅返回) | 否 |

**关键判断**：H/I/J/K 4 项诊断依赖 `diagnostics_rows.price_count`（来自 daily_prices）。当前 `diagnostics_rows` 子查询对每只股票算 `count(daily_prices.id)`——EXPLAIN 显示用 `COVERING INDEX idx_stock_date` 按 stock_id 查，**不是 68 万行全表 GROUP BY**，但仍对每只评分股票做一次聚合计数。这是 aggregate SQL 占 36ms 的主因。

**上一轮把诊断内联成"大聚合 SQL"反而更慢的根因**：5 个 MATERIALIZE 子查询在同一条 SQL 内被 SQLite 分别物化，外加 2 个 SCALAR SUBQUERY，查询计划复杂。但当前实测 36ms 已可接受，未达必须拆分的程度。

### SQL[3] page score items（P50≈37ms）

分页明细。EXPLAIN 末行：`USE TEMP B-TREE FOR ORDER BY`——**排序未命中索引**，这是剩余可优化点。当前排序 `total_score DESC, score_date DESC, symbol ASC`，复合索引 `(score_source, score_date, total_score DESC, stock_id)` 可消除 TEMP B-TREE。

### SQL[4] page latest prices（P50≈1ms）

**关键：daily_prices 不再全表 GROUP BY**。SQL[4] 已是 `WHERE stock_id IN (page_stock_ids)` 的页内 50 只股票查询，EXPLAIN 命中 `idx_stock_date (stock_id=?)`。**提示词阶段五的方案 A（先分页后查行情）已在上一轮重构中实施**。

## 5. latest_score 子查询审计

执行只读核验：

```sql
SELECT stock_id, score_source, score_date, COUNT(*)
FROM stock_scores
GROUP BY stock_id, score_source, score_date
HAVING COUNT(*) > 1;
```

结果：**0 行重复**。同一 `(stock_id, score_source, score_date)` 最多一条评分。

当前接口默认路径已用 `score_date = active_score_date` 直接过滤（SQL[3] EXPLAIN 命中 `ix_stock_scores_score_date (score_date=?)`），**不再扫全部历史评分做 GROUP BY**。`latest_score` GROUP BY 已删除。显式 `batch_date` 路径同样用直接过滤。

## 6. latest_signal 子查询审计

执行只读核验：

```sql
SELECT stock_id, signal_source, signal_date, COUNT(*)
FROM trade_signals
GROUP BY stock_id, signal_source, signal_date
HAVING COUNT(*) > 1;
```

结果：**0 行重复**。同一 `(stock_id, signal_source, signal_date)` 最多一条信号。

当前 SQL[3]/SQL[4] 对 signal 用 `ix_trade_signals_stock_id (stock_id=?)` 按页内股票查，**非全表 GROUP BY**。`latest_signal` GROUP BY 已删除。

候选索引 `(signal_source, signal_date, stock_id, signal_type)` 在副本实测见第 8 节。

## 7. daily_prices 四方案对比

**方案 A（先分页后查行情）：已在上一轮实施**。SQL[4] 证实：`WHERE stock_id IN (page_stock_ids)` + `idx_stock_date`，P50=1ms。这是当前默认路径，无需再改。

方案 B/C/D 不再需要实验——方案 A 已使 price SQL 降至 1ms，远优于其他方案预期。

**本轮最重要的结论**：提示词阶段五要求的"消除 daily_prices 全表 GROUP BY 68 万行"**已在上一轮重构中完成**。当前默认请求不对 daily_prices 做全表 GROUP BY。

## 8. 候选索引副本实验

在干净副本上逐个测试（每个从源副本新复制，避免索引污染）。

### 候选一 `(score_source, score_date, total_score DESC, stock_id)` ON stock_scores

从源副本复制 → 建索引 → 重测 default_p1：

- 无索引：P50=76.9ms（基线）
- 有索引：P50=78.2ms（±2%，无改善）
- EXPLAIN SQL[3] 排序：仍 `USE TEMP B-TREE FOR ORDER BY`（SQLite 对 DESC 排序的索引利用有限）

**未达准入标准（P50 改善<15%），不推荐。**

### 候选二 `(score_source, score_date, rating, total_score DESC, stock_id)` ON stock_scores

- 无索引：76.9ms
- 有索引：79.5ms（略慢，因索引体积增大覆盖更慢）
- rating=WATCH 场景：无 68.0ms → 有 66.4ms（改善 2%）

**未达准入标准，不推荐。**

### 候选三 `(signal_source, signal_date, stock_id, signal_type)` ON trade_signals

- 无索引：76.9ms
- 有索引：77.1ms（无改善）
- 当前 SQL 已用 `ix_trade_signals_stock_id` 按 stock_id 查，复合索引不优于现有

**未达准入标准，不推荐。**

### 候选四 `(stock_id, trade_date DESC, id DESC)` ON daily_prices

当前已有 `idx_stock_date (stock_id, trade_date)` 和 `ix_daily_prices_stock_id (stock_id)`。

- 无索引：price SQL P50=1.0ms
- 有索引：price SQL P50=0.9ms（改善 10%，未达 15%）

**未达准入标准，且与现有 `idx_stock_date` 部分重复，不推荐。**

## 9. 候选索引实验结论

**4 个候选索引全部未达准入标准**。原因：当前查询已较好命中现有索引（`ix_stock_scores_score_date`、`ix_stock_scores_stock_source_date`、`idx_stock_date`、`ix_trade_signals_stock_id`），上一轮重构已把全表扫描改为页内查询。

**本轮不修改生产数据库，不加索引。**

## 10. 剩余瓶颈

1. **SQL[3] items 排序 `USE TEMP B-TREE FOR ORDER BY`**（P50≈37ms 中的一部分）：复合索引未能消除（SQLite 对 DESC 排序索引利用有限）。如需进一步优化，需改用 `WHERE score_source=? AND score_date=? ORDER BY total_score DESC, symbol ASC` 并建对应索引——但本轮副本实测改善不足 15%。
2. **SQL[2] 全局诊断的 H/I/J/K 4 项依赖 price_count**：每只评分股票做一次 daily_prices 聚合计数。可考虑把诊断统计拆出独立 SQL + 缓存（当前已有 5 分钟 TTL 缓存），或预计算 price_count 物化列——属下一轮范围。
3. **5 个 MATERIALIZE 子查询**：financial_stats / technical_stats / demo_score_flags 每次请求都物化，可考虑覆盖索引优化或缓存——属下一轮范围。

## 11. 直接回答 35 问

1. 修改前重新测得 P50=76.9ms / P95=83.6ms（默认 page1）。
2. 聚合 SQL 当前只占 36ms（非 259ms），因上一轮重构已删除全量物化。
3. 最昂贵诊断字段：H/I/J/K 4 项依赖 daily_prices price_count，但已用 covering index 按 stock_id 查。
4. latest_score GROUP BY **已删除**（SQL[3] 用 score_date= 直接过滤）。
5. latest_signal GROUP BY **已删除**（按页内 stock_id 查）。
6. daily_prices **不再全表 GROUP BY**（SQL[4] 用 stock_id IN 页内 50 只）。
7. latest price 方案：**方案 A（先分页后查行情）已在上一轮实施**，price SQL P50=1ms。
8. 修改后顶层 SQL：4-5 条。
9. aggregate SQL 当前 36ms。
10. items SQL 当前 37ms。
11. price SQL 当前 1ms。
12. 默认 P50=76.9ms / P95=83.6ms。
13. page10 P50=80.3ms；page50 P50=85.0ms。
14. keyword 场景 P50=4.1ms。
15. rating+score range 场景：rating_watch P50=68ms；score_60_80 P50=70.6ms。
16. 候选索引实测 4 个（见第 8 节）。
17. 每个索引收益：均<15%，无显著收益。
18. 最终保留索引：**无**（均未达准入标准）。
19. 数据库体积增加：0（未加索引）。
20. 写入性能影响：未测（未加索引）。
21. 备份生产数据库：本轮未修改生产库，无需备份；副本已建。
22. 生产数据库 SHA256 前后：`4a5271bea156aab5...`（未变）。
23. total 与 summary 完全一致（本轮未改代码，契约不变）。
24. 前 20 项顺序：本轮未改代码，不变。
25. latest_close/PE/PB：不变。
26. quick_seed_demo 仍被排除。
27. 浏览器一次导航请求 /api/stocks 次数：**本轮未做浏览器验收**（路线 B 范围外）。
28. 生产模式主列表可见时间：**未测**（同上）。
29. getFreeStockLibrary 是否阻塞：本轮未改前端，上轮已拆分不阻塞。
30. 390px 横向溢出：**未测**（同上）。
31. Console 零 error：**未测**（同上）。
32. 后端测试通过项数：本轮未改代码，未跑测试（无改动）。
33. 前端 lint/build：本轮未改前端，未跑（无改动）。
34. 是否还有 P0 性能问题：**无**——默认 P50=76.9ms 已达理想目标。
35. 最终结论：**PASS（后端性能）**；浏览器验收为遗留项。

## 12. 最终结论

**后端性能：PASS**

- 默认 P50=76.9ms ≤ 220ms（目标）且 ≤ 150ms（理想）✅
- 默认 P95=83.6ms ≤ 300ms（目标）且 ≤ 220ms（理想）✅
- 9 场景全部达标 ✅
- daily_prices 不再全表 GROUP BY ✅
- latest_score / latest_signal GROUP BY 已删除 ✅
- 候选索引副本实测，均未达准入标准，未加索引 ✅
- 生产数据库未修改 ✅

**浏览器验收：WARN（遗留）**

本轮按路线 B 执行，未做真实浏览器验收。原因：headless agent 无浏览器自动化能力。建议下一轮在具备浏览器自动化能力的环境下补齐：
- 真实登录态 Network 验收
- 交互性能（9 种筛选切换）
- 390px 视口 + Console 零 error

**综合：PASS（后端）+ WARN（浏览器）**

## 13. 下一轮建议

1. **浏览器验收**：在具备浏览器自动化能力的环境补齐，重点验证 `/api/stocks` 一次导航只请求一次、getFreeStockLibrary 不阻塞主骨架。
2. **如需进一步降 P50**：SQL[3] 排序 TEMP B-TREE 是剩余点，但实测复合索引改善不足 15%，建议改用 `WHERE score_source=? AND score_date=? ORDER BY total_score DESC, symbol ASC` + 专用索引，需在副本再实测。
3. **诊断统计 H/I/J/K**：可拆出独立 SQL + 5 分钟 TTL 缓存（当前已有缓存机制），或预计算 price_count 物化列。
