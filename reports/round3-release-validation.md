# 清数智算 Round 3 发布验收报告

## 状态

`completed_with_failures`。核心语义和全市场台账已落地，生产构建和真实登录走查通过；但四种指定视口与 HAR 无法由当前浏览器控制面验证，且完整 pytest 套件在 124 秒内未完成，不能记为通过。

## 核心证据

- 当前 ACTIVE universe：8421。
- 最新 `real_calculated` 批次：2026-07-13，4757 条记录，4757 个去重证券。
- 首页四板块口径：5210 个可归类证券，评分覆盖 4755，已明确不与全市场 4757 混用。
- 首页实际日期：行情 2026-07-09、估值 2026-07-07、评分 2026-07-13，页面显示“跨日期数据”。
- `/stocks` 实际显示“重点研究 / 持续观察 / 风险观察 / 数据不足”，不再显示 BUY/SELL 交易标签。
- 真实浏览器注册登录后访问 `/dashboard`、`/stocks`，数据状态组件可见，`dev.logs()` 返回空数组。

## 语义与数据改造

新增只读 `GET /api/stocks/availability` 和 `data_availability.py`，按证券输出完整基本面、部分基本面、行情驱动、未评分、无行情、过期、计算失败等唯一状态，并输出批次、日期、完整度、缺失字段和失败原因。新增 `docs/research-status-contract.md`、`docs/data-readiness-contract.md`。

正式股票、信号、个股详情和报告输出使用 `research_status`、`research_status_label`、`signal_scope=research_only`；正式路径不返回交易执行字段。管理员和评分流水线仍保留历史字段，但被视为内部兼容面，并阻止管理员直接修改交易执行字段。

## 验证与剩余风险

前端 typecheck、Vitest、lint、生产构建通过；lint 保留 5 个既有 warning。后端 compileall、迁移、定向契约测试、台账、批次和语义扫描通过。此前完整 pytest 曾为 345 passed、2 skipped、1 failed，失败来自测试把 ADD 期望为 observe；修改为统一的 priority_research 后，失败用例定向通过。本轮再次运行完整 pytest，124 秒超时且未产生最终汇总，因此完整套件仍不能记为通过。

当前浏览器控制面不支持设置 1440/1024/768/390 视口，也不支持 HAR 导出；因此不宣称响应式和网络证据已完成。下一步应在具备真实 viewport/network 控制的验收环境补齐四视口截图、横向溢出检查和 HAR。

未修改数据库数据、schema 之外的迁移机制、索引、QMT、自动交易、策略商城、投资日记或预警模块；本轮只执行了已有迁移到 head，没有新增本轮数据库迁移。
