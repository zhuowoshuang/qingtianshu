# reports/ 报告索引

本目录保存各次审计、性能评估与数据修复的产出文件。每份文件应在提交时补充一行索引。

## 索引

| 文件 | 类型 | 产生命令 | 用途 |
|---|---|---|---|
| `signal_score_data_integrity.md` | 数据完整性审计 | `pytest tests/test_signal_score_integrity.py -v` | 信号与评分数据一致性校验结果 |
| `signal_stock_performance_audit.md` | 性能审计 | `python scripts/perf/profile_signal_stock_endpoints.py` | /signals 与 /api/stocks 端点性能画像 |
| `signal_stock_performance_evidence.json` | 性能证据 | 同上 | 原始耗时与 SQL 计数样本 |
| `stock_library_contract_before.json` | �契约对比 | `pytest tests/test_stock_library_performance_contract.py -v` | 优化前个股库契约抓样 |
| `stock_library_contract_after.json` | �契约对比 | 同上 | 优化后个股库契约抓样 |
| `stock_library_performance_after.json` | 性能评估 | 同上 | 优化后 SQL 数与时耗 |
| `stock_library_performance_optimization.md` | 优化记录 | 手工整理 | 本次 SQL 子查询重构的决策与收益 |
| `three_page_data_gap_audit.md` | 数据缺口审计 | `python scripts/_check_coverage.py` | 三页（signals/stocks/dashboard）数据覆盖缺口 |
| `three_page_data_gap_evidence.json` | 数据证据 | 同上 | 缺口原始样本 |
| `three_page_fix_parameters.md` | 修复参数 | 手工整理 | 数据补齐所需的参数与脚本入口 |
| `full_market_v2/` | 全市场重建 | `python scripts/_bulk_kline_fill.py` | 全市场 K 线与估值补齐后的抓样 |

## 规则

- 报告文件不进版本控制长期维护，只作为一次性证据；`*.md` 与 `*.json` 可被 `.gitignore` 收纳。
- 命名约定：`<主题>_<性质>.<ext>`，性质含 `audit/evidence/after/before/optimization/fix_parameters`。
- 新增报告时同步追加一行本索引。
