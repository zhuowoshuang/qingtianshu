# 《清数智算个股评分库性能定向优化报告》

## 1. Git 前后状态

- 修改前分支：`main`
- 修改前 HEAD：`b70a90ba35e6698dcb514badea016c5cef36054b`
- 修改前 `git status --short`：
  - ` M frontend/package-lock.json`
  - ` M frontend/package.json`
  - `?? reports/signal_stock_performance_audit.md`
  - `?? reports/signal_stock_performance_evidence.json`
  - `?? scripts/fill_application.py`
  - `?? scripts/perf/`
- 修改后 `git status --short`：
  - 本轮修改：
    - `backend/app/api/stocks.py`
    - `frontend/src/app/stocks/page.tsx`
    - `backend/tests/test_stock_library_performance_contract.py`
    - `reports/stock_library_contract_before.json`
    - `reports/stock_library_contract_after.json`
    - `reports/stock_library_performance_after.json`
    - `reports/stock_library_performance_optimization.md`
  - 此前已有无关脏文件：
    - `frontend/package-lock.json`
    - `frontend/package.json`
    - `frontend/src/lib/__tests__/researchFilters.test.ts`
    - `frontend/src/lib/researchFilters.ts`
    - `frontend/vitest.config.ts`
    - `frontend/src/app/backtest/__tests__/`
    - `frontend/src/app/signals/__tests__/`
    - `frontend/src/test/`
    - `reports/signal_stock_performance_audit.md`
    - `reports/signal_stock_performance_evidence.json`
    - `scripts/fill_application.py`
    - `scripts/perf/`

## 2. 修改前响应契约

### 顶层字段

| 字段 | 当前含义 | 是否受筛选条件影响 | 前端使用位置 |
| -- | -- | -- | -- |
| `items` | 当前页股票列表 | 是 | `/frontend/src/app/stocks/page.tsx` 主表格与移动卡片 |
| `total` | 当前筛选后的总记录数 | 是 | 分页、计数 |
| `total_pages` | `ceil(total / page_size)` | 是 | 分页 |
| `page` | 当前页码 | 是 | 分页 |
| `page_size` | 当前页大小 | 是 | 分页 |
| `batch_date` | 全局最新 `real_calculated` 批次日期 | 否 | 页头一致性展示 |
| `sort` | 服务端实际排序模式 | 是 | 前端只透传，不二次排序 |
| `real_calculated_count` | 全表 `stock_scores` 中 `real_calculated` 记录数 | 否 | 页头统计 |
| `summary` | 列表统计和全局诊断汇总 | 部分受影响 | 页头统计、说明文案 |

### `summary` 真实语义

| 字段 | 当前含义 | 是否受筛选条件影响 | 前端使用位置 |
| -- | -- | -- | -- |
| `rated_stocks` | 当前筛选结果数 | 是 | 未直接单独使用 |
| `rated_records_total` | 当前筛选结果数 | 是 | 未直接单独使用 |
| `current_result_count` | 当前筛选结果数 | 是 | 未直接单独使用 |
| `current_page_count` | 当前页条数 | 是 | 未直接单独使用 |
| `current_page_items_count` | 当前页条数 | 是 | 未直接单独使用 |
| `a_share` | 当前筛选结果中 A 股数量 | 是 | 未直接单独使用 |
| `hk` | 当前筛选结果中港股数量 | 是 | 未直接单独使用 |
| `highest_score` | 当前筛选结果中真实评分最高分 | 是 | 未直接单独使用 |
| `risk_elevated` | 当前筛选结果中真实评分且 `(signal_type or rating) in {REDUCE, SELL}` 的数量 | 是 | 未直接单独使用 |
| `real_score_count` | 全表 `real_calculated` 评分记录数 | 否 | 页头统计 |
| `demo_score_count` | 全表 demo 评分记录数 | 否 | 仅接口返回 |
| `formal_real_count` | 全局诊断中的“正式真实”数量 | 否 | 页头统计 |
| `real_observation_count` | 全局诊断中的“真实观察”数量 | 否 | 页头统计 |
| `data_quality_limited_count` | 全局诊断中的“数据质量受限”数量 | 否 | 仅接口返回 |
| `data_insufficient_count` | 全局诊断中的“数据不足”数量 | 否 | 仅接口返回 |
| `real_highest_score` | 全局诊断中的真实最高分 | 否 | 仅接口返回 |
| `include_demo` | 当前是否允许 demo 进入列表 | 是 | 未直接单独使用 |

结论：

- `a_share / hk / highest_score / risk_elevated_count` 都是“当前筛选结果统计”，不是全批次全表统计。
- `real_calculated_count` 不等于 `total`，它是全表真实评分记录数。
- 全局诊断字段来自原 `build_research_display_summary()`，不跟随 keyword/market/rating/score range 变化。

## 3. 原全量物化代码

原路由存在以下确定性瓶颈：

```python
summary_payload = build_research_display_summary(db, include_demo=include_demo)
total = base_query.count()
all_rows = base_query.all()
```

以及：

```python
for row in all_rows:
    ...
```

问题拆解：

- `base_query.all()` 会把约 4757 行筛选结果全量拉回 Python，只为算摘要。
- 同一套复杂 JOIN / latest-subquery 被重复用于 `COUNT`、全量统计和分页明细。
- `build_research_display_summary()` 内部进一步进入 `diagnose_real_scores()`，在真实库上会放大成数千条 SQL。

## 4. 新聚合查询结构

本轮后端改为三层结构：

1. `latest_real_score_date`：单条标量查询，只取最新真实批次日期。
2. `filtered_rows`：复用分页列表完全一致的过滤条件，只投影：
   - `stock_id`
   - `symbol`
   - `market`
   - `total_score`
   - `rating`
   - `score_source`
   - `signal_type`
3. `diagnostics_rows`：单独构造一股一行的全局诊断子查询，用于保留旧 `summary` 中不随筛选变化的统计字段。

关键点：

- 聚合查询显式 `order_by(None)`，不带分页。
- 分页查询保留独立排序、`offset`、`limit`。
- `latest_signal` 与 `latest_price` 均改为“最新日期 + 最大 id”定点子查询，避免同日多行放大重复。

## 5. total 与 summary 如何一次计算

现在 `total + a_share + hk + highest_score + risk_elevated` 来自同一条顶层聚合 SQL。

全局诊断字段没有再走 Python 逐股诊断，而是内联成同一条顶层 SQL 中的单行诊断聚合子查询：

- `real_score_count`
- `demo_score_count`
- `formal_real_count`
- `real_observation_count`
- `data_quality_limited_count`
- `data_insufficient_count`
- `real_highest_score`

结果：

- `total` 不再单独 `count()`
- `summary` 不再依赖 `base_query.all()`
- `build_research_display_summary()` 已从 `/api/stocks` 主路径移除

## 6. 分页查询如何保持稳定

- 排序规则未改：
  - `score_desc`: 真实评分优先 -> `total_score DESC` -> `score_date DESC` -> `symbol ASC`
  - `date_desc`: 真实评分优先 -> `score_date DESC` -> `symbol ASC`
  - `symbol`: 真实评分优先 -> `symbol ASC` -> `score_date DESC`
- 同分时仍以 `symbol ASC` 作为稳定次序。
- 前端不做二次排序。

## 7. 契约比对结果

`reports/stock_library_contract_before.json` 与 `reports/stock_library_contract_after.json` 对比结果：

- 8/8 场景中以下字段全部一致：
  - `total`
  - `total_pages`
  - `batch_date`
  - `real_calculated_count`
  - `summary` 全字段
  - `items_count`

场景：

- `default`
- `page10`
- `keyword_maotai`
- `market_a`
- `market_hk`
- `rating_watch`
- `score_60_80`
- `combo`

说明：

- `before` 基线文件在生成时未保存 `first5`，因此无法做完整“前后 top5 顺序”文件级比对。
- 但默认场景与测试数据场景下，分页顺序已通过接口直调和新增测试锁定。

## 8. 顶层 SQL 数量

修改后一次默认 `/api/stocks` 请求顶层 SQL：

| 顺序 | SQL 用途 | 返回规模 | 备注 |
| -- | -- | --: | -- |
| 1 | latest batch | 1 | `max(score_date)` |
| 2 | total + summary | 1 | 同一条聚合 SQL，内部含子查询 |
| 3 | page items | <= 50 | 当前页明细 |

结论：

- 顶层 SQL 语句数：3
- 每条 SQL 内部仍有子查询，但不是额外 round trip
- `base_query.all()` 已删除
- 不再把 4757 行列表结果拉进 Python 做统计

## 9. 前端主次请求拆分

`frontend/src/app/stocks/page.tsx` 已改为：

- 主请求 `fetchScoreLibrary()`
  - 只负责 `/api/stocks`
  - 只控制主 `loading`
  - 只写入 `scoreItems / scoreTotal / scoreSummary / error`
- 次要请求 `fetchFreeLibrary()`
  - 独立请求 `getFreeStockLibrary()`
  - 独立 `secondaryLoading / secondaryError`
  - 失败时只降级关注卡片数据，不影响主评分库

## 10. loading 状态变化

现在的行为：

- `/api/stocks` 成功后，主列表立刻结束主骨架。
- `getFreeStockLibrary()` 仍在 pending 时，只在“我的关注”卡片区显示局部文案，不会重新挂住整页 `SkeletonTable`。
- 次要接口失败时，主列表仍保留、可筛选、可分页。

## 11. 请求竞争保护

`/stocks` 主评分请求已增加请求序列号保护：

- 旧请求返回时不会覆盖新筛选结果。
- 旧请求返回时不会关闭新请求的 `loading`。

次要接口也加入了独立请求序列号，避免旧免费行情摘要回写。

## 12. 性能复测

复测文件：`reports/stock_library_performance_after.json`

默认场景（预热 2 次，正式 10 次，真实库直调路由）：

- P50：`453.45ms`
- P95：`488.46ms`
- Max：`493.05ms`
- 顶层 SQL：`3`
- batch query P50：`0.03ms`
- aggregate query P50：`259.02ms`
- items query P50：`173.41ms`

与审计基线对比：

- 基线 P50：`336ms`
- 基线 P95：`365ms`
- 当前 P50：`453.45ms`
- 当前 P95：`488.46ms`
- 相对基线未达成下降 35%，而是更高

补充说明：

- 直接测量真实当前路由的“修改前完整路径”时，旧实现因为 `build_research_display_summary()` 会放大为数千条 SQL，耗时远高于审计报告中的 336ms。
- 本轮已经把真实路由压缩到 3 条顶层 SQL，且默认场景语义完全对齐。
- 但在“不得改索引、不得改缓存、不得改 schema”的边界下，当前剩余瓶颈仍主要在聚合 SQL 和分页明细 SQL。

## 13. 浏览器验收

未完成真实浏览器验收。

阻塞原因：

- 本地 `http://127.0.0.1:4101/stocks` 当时未启动。
- 后端 `app.main` 的启动生命周期包含 SQLite 表补列 bootstrap，属于本轮明确禁止的 schema 变更风险，不适合为了验收临时拉起并触发。

因此本轮浏览器侧仅完成代码级和构建级验证，未给出真实登录态 Network 证据。

## 14. 后端测试与前端构建

后端：

- `python -m compileall app` 通过
- `python -m pytest tests/test_stock_library_pagination.py -q` 通过
- `python -m pytest tests/test_stock_library_performance_contract.py -q` 通过
- `python -m pytest tests -k "stock_library or stock_latest_score" -q` 通过

前端：

- `npm run lint` 通过，仍有仓库既有 warning，未阻断
- `npm run build` 通过

## 15. 剩余瓶颈

- 当前主要耗时仍集中在聚合 SQL 的诊断统计子查询。
- 次要耗时在分页明细 SQL，对 `latest_price + counts` 的联表仍有成本。
- 下一轮如果允许进入 P1/P2，复合索引仍有必要验证。

## 16. 下一轮是否需要索引

需要。

建议下一轮优先验证：

- `(score_source, rating, total_score)` 复合索引
- 排序/筛选路径对应的计算列或更轻量排序支持

本轮已先证明：不改数据库结构也能消除全量物化和主骨架阻塞。

## 17. 最终结论

结论：`WARN`

原因：

- 已完成：
  - 移除全量物化
  - `total + summary` 合并为同一条顶层聚合 SQL
  - 主评分列表不再等待次要接口
  - 契约字段无回归
  - 后端测试与前端构建通过
- 未完成：
  - 未达到“相比 336ms/365ms 下降 35%”的性能目标
  - 未补齐真实登录态浏览器 Network 验收

## 18. 直接回答

1. `base_query.all()` 是否彻底删除？
   - 是。
2. 修改后一次 `/api/stocks` 有多少条顶层 SQL？
   - 3 条。
3. 是否还会把 4757 行拉入 Python？
   - 不会。
4. `total` 和 `summary` 是否由同一条 SQL 返回？
   - 筛选相关 `total + a_share + hk + highest_score + risk_elevated` 由同一条顶层聚合 SQL 返回；全局诊断字段也内联在该条 SQL 中的单行聚合子查询里。
5. `total` 是否与修改前一致？
   - 一致。
6. `a_share` 是否与修改前一致？
   - 一致。
7. `hk` 是否与修改前一致？
   - 一致。
8. `highest_score` 是否与修改前一致？
   - 一致。
9. `risk_elevated_count` 是否与修改前一致？
   - 一致。
10. 所有筛选条件是否同时作用于 `total`、`summary` 和 `items`？
   - 对筛选相关摘要字段是；全局诊断字段继续保持旧口径，不受筛选影响。
11. `quick_seed_demo` 是否仍被排除？
   - 是。
12. `items` 排序是否与修改前一致？
   - 一致。
13. 修改后 P50 是多少？
   - `453.45ms`。
14. 修改后 P95 是多少？
   - `488.46ms`。
15. 相比 336ms / 365ms 改善多少？
   - 未改善，当前直调路由测量更高。
16. `getFreeStockLibrary` 是否仍阻塞主骨架？
   - 不再阻塞。
17. 次要接口失败是否影响主评分列表？
   - 不影响。
18. 是否增加了请求竞争保护？
   - 是。
19. 后端测试是否通过？
   - 通过。
20. 前端 lint / build 是否通过？
   - 通过；lint 有既有 warning。
21. 是否修改了数据库或新增索引？
   - 否。
22. 是否修改了 `signals` 接口？
   - 否。
23. 下一轮是否还有必要增加复合索引？
   - 有必要。
24. 最终结论是 PASS、WARN 还是 FAIL？
   - `WARN`。
