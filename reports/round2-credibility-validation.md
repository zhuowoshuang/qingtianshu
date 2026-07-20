# 清数智算第二轮可信度验真与真实运行验收报告

## 1. 状态

结论：**completed_with_failures**。核心可信度分类、非完整信号隔离、详情页登录态和前端状态显示已修复并通过自动化与真实浏览器采样；但 390px 横向溢出未完成工具级验证，外部 Statsig telemetry 曾超时，故不标记 completed_verified。

## 2. 范围与隔离

本轮使用 `F:\tools\融资衔-e2e\stock_agent_e2e.db`，由现有 `backend/stock_agent.db` 复制，未修改原生产数据库。迁移验证在隔离库完成，当前 revision 为 `4d5e6f708192`。未接入 QMT、未新增策略商城、未制造收益或 demo 数据。

原工作树在本轮开始前已存在大量脏文件。本轮新增或直接修改的可信度相关文件包括：`backend/app/api/stocks.py`、`backend/app/services/signal.py`、`backend/app/services/dashboard.py`、`backend/app/services/strategy_pool.py`、`backend/app/services/data_credibility.py`、`frontend/src/app/stocks/[symbol]/page.tsx`、`frontend/src/services/freeStockApi.ts`、`frontend/src/types/index.ts`、`backend/alembic/versions/4d5e6f708192_normalize_non_full_signals.py` 及相关契约测试。其余工作树文件均视为此前已有或同一项目轮次的无关脏文件，未回退。

## 3. 分类审计

审计严格要求 PIT 财务日期不晚于评分日期，并要求 ROE、经营现金流、毛利率、负债率、营收增长、净利润增长和 PE/PB 等评分必要证据；股息率不是当前评分必要字段。

| 模式 | 评分记录 | 唯一股票 |
|---|---:|---:|
| full_fundamental | 21 | 19 |
| partial_fundamental | 1002 | 545 |
| price_driven | 4257 | 4242 |
| insufficient | 0 | 0 |

总评分记录 5280，财务覆盖股票 545，分类不一致 0，重复股票记录 0。`insufficient=0` 是当前事实：所有评分记录均有价格证据；没有为了展示而凭空添加 insufficient 记录。

## 4. 核心修复

非 `full_fundamental` 评分现在统一只能进入研究观察/数据质量路径；信号服务返回 `DATA_INSUFFICIENT`，迁移同时清空非完整信号的仓位、入场价、目标价、止损价和持有期。dashboard 与 strategy pool 只查询完整基本面样本，dashboard 不再输出数值建议仓位。

详情接口补充并返回 `calculation_mode`、`completeness_score`、`data_status`、`as_of`、`batch_id`、`missing_fields`、`method_version`、`confidence` 和 `signal_scope`。详情页旧 `/free-stocks` 封装现在携带当前会话 token；详情状态面板使用评分记录的真实完整度，不再用五个子评分是否存在来冒充 100%。

## 5. 真实浏览器走查

真实注册并登录普通用户 `round2audit` 后依次访问 dashboard、stocks、signals、pools、reports、backtest、000063、000001、002108 和 admin。

- dashboard 正常显示批次和覆盖状态。
- stocks 正常显示带 `calculation_mode`、`batch_id`、`as_of` 的列表。
- signals 显示“数据不足”，没有正式方向性信号。
- pools 显示真实样本未达到正式筛选条件，不展示预设股票。
- reports 和 backtest 对未准备状态有明确提示，不将失败伪装成空数据。
- 000063、000001、002108 详情不再出现 401；详情显示 `partial_fundamental`、50% 和缺失字段（当前最新评分批次均为部分基本面口径）。分类审计中的 price-driven 样本为历史评分记录，不强行改写为当前最新详情批次。
- admin 对普通用户显示权限不足。

证据：`reports/round2-e2e/dashboard.png`、`reports/round2-e2e/stocks.png`、`reports/round2-e2e/console-final.json`。浏览器最终控制台未见本地业务 error；之前走查中出现过外部 Statsig 请求超时，已登记为外部 telemetry 风险。

## 6. 验证结果

- `python -m compileall app`: 通过。
- `python -m pytest -q`: 通过，346 passed，2 skipped，15 warnings。
- `npm run lint`: 通过，5 个既有 hook/img 警告。
- `npm run typecheck`: 通过。
- `npm test -- --run`: 通过，2 个测试文件、8 个测试。
- `npm run build`: 通过，保留既有 lint warnings。
- API 一致性采样：通过，详见 `reports/round2-api-consistency.csv` 与 `.json`。
- 390px 横向溢出：未验证，不能宣称通过。

## 7. 剩余风险

当前最新批次只有部分基本面证据，不能把 `real_calculated` 解释为完整可信评分；没有正式可执行交易信号，也没有策略有效性或实盘能力证明。外部 telemetry 超时、Next.js dev/build 共用 `.next` 的运行方式、详情页旧 free-stocks 数据源与评分库数据日期差异仍应在发布流程中处理。下一轮是否增加复合索引不属于本轮结论，需基于新的数据库性能证据单独评估。

## 8. 最终回答

1. 分类模式已写入数据库并通过隔离迁移验证。
2. 非完整评分不再产生正式方向性信号。
3. demo/quick_seed_demo 未进入本轮正式 API 样本。
4. 详情页登录态问题已修复，失败与数据不足已分开显示。
5. 后端全量测试和前端 lint/typecheck/test/build 均通过。
6. 真实浏览器已执行；390px 视口仍待人工补验。
7. 未接入 QMT、未新增策略商城、未宣称策略有效或可实盘。
