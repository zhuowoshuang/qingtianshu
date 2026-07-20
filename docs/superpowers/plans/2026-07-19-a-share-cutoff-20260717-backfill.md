# A 股截至 2026-07-17 真实数据补齐 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 使用可验证的 BaoStock 公开源补齐 A 股 2026-07-16、2026-07-17 日线，并让评分、信号、候选与前端核心页面统一显示 2026-07-17 批次。

**Architecture:** 保留现有 Tushare 主链，给独立的截止日回填命令增加显式 BaoStock 模式；网络抓取与 SQLite 写入分离，写入前备份，使用 `INSERT OR IGNORE` 保持幂等。行情覆盖达到 98% 后，复用现有评分与候选生成服务，不在前端硬编码日期或价格。

**Tech Stack:** Python 3.12、BaoStock、SQLite、SQLAlchemy、FastAPI、Next.js。

## Global Constraints

- 截止日期固定为 `2026-07-17`，禁止写入更晚日期。
- 仅处理 `market=A_SHARE,status=ACTIVE` 的六位数字证券代码。
- 不使用零值填补缺失行情、估值或财务字段。
- 不删除历史批次，不混入 `quick_seed_demo`。
- 数据库写入前必须生成可恢复备份。
- 抓取失败必须保留失败计数和样本，覆盖不足 98% 时不得宣称前端数据完整。

---

### Task 1: 为截止日回填增加 BaoStock 受控回退

**Files:**
- Modify: `backend/scripts/backfill_a_share_daily_to_cutoff.py`
- Create: `backend/tests/test_backfill_a_share_daily_to_cutoff.py`

**Interfaces:**
- Consumes: BaoStock `query_history_k_data_plus` 返回的日线字段。
- Produces: `_parse_baostock_row(stock_id, raw, start, cutoff) -> tuple | None` 和 `--provider baostock` 命令模式。

- [ ] 写测试，验证 BaoStock 正常行、越界日期、非法 OHLC 和空值处理。
- [ ] 运行测试并确认因缺少 BaoStock 解析函数而失败。
- [ ] 实现最小解析函数和单次登录的顺序抓取模式，复用现有写入、备份、`pre_close` 回填和报告逻辑。
- [ ] 运行新增测试及批次入库契约测试。

### Task 2: 备份并补齐 2026-07-16 至 2026-07-17 日线

**Files:**
- Create: `backend/backups/stock_agent_before_a_share_cutoff_*.db`
- Create: `reports/a-share-cutoff-20260717.json`

**Interfaces:**
- Consumes: Task 1 的 BaoStock 模式。
- Produces: `daily_prices` 中 7 月 16、17 日真实 OHLCV、成交额、换手率和派生 `pre_close`。

- [ ] 先运行 audit-only 命令确认股票范围和截止日期。
- [ ] 使用 `--apply --backup --provider baostock` 执行增量抓取。
- [ ] 核对最大交易日、两日覆盖率、重复行、非法 OHLC 和未来日期均为预期。

### Task 3: 重新生成 2026-07-17 研究批次

**Files:**
- Modify data only: `backend/stock_agent.db`

**Interfaces:**
- Consumes: 2026-07-17 日线与现有财务/估值数据。
- Produces: `stock_scores`、`trade_signals`、`candidate_batches` 的 2026-07-17 正式研究批次。

- [ ] 运行现有评分命令的 audit-only 模式。
- [ ] 备份后按 `--as-of 2026-07-17 --markets A_SHARE` 生成正式评分和研究信号。
- [ ] 验证 5521 只活跃 A 股一股一行、无 demo、评分/信号日期一致。

### Task 4: 前端数据契约与页面验收

**Files:**
- Modify only if evidence shows a contract bug: `backend/app/api/*.py` or `frontend/src/app/*.tsx`
- Create: `reports/a-share-20260717-frontend-reconciliation.json`

**Interfaces:**
- Consumes: 最新正式数据批次。
- Produces: Dashboard、股票库、信号、个股详情、候选和报告页面统一、可解释的数据日期。

- [ ] 运行核心接口测试与构建。
- [ ] 请求 `/api/dashboard/four-boards`、`/api/stocks`、`/api/signals`、个股详情和候选接口，逐字段核对 `as_of/batch_date/source/coverage`。
- [ ] 浏览器真实打开核心页面，确认不再显示 7 月 15 日旧批次，接口失败不被显示为空数据。
- [ ] 输出覆盖率、失败项、未补齐字段和回滚备份路径。
