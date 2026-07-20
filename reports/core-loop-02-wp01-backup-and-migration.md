# WP-01 备份与迁移证据

- 正式数据库：`F:\tools\融资衔 - 副本\backend\stock_agent.db`
- 迁移前在线一致性备份：`backend/backups/stock_agent_before_wp01_consistent_20260716_150944.db`
- 技术指标回填后在线一致性备份：`backend/backups/stock_agent_post_technical_20260716_153704.db`
- 隔离迁移副本：`tmp/wp01/wp01-migration-retest.db`
- 迁移版本：`c3d4e5f6a7b8`，上一个版本：`b2c3d4e5f6a7`

## 验证结果

1. 正式库执行 `upgrade head` 后为 `c3d4e5f6a7b8 (head)`。
2. 首次在已有 V2 数据的隔离副本执行 downgrade，发现旧唯一索引与 V2 并存行冲突；正式库未降级、未受影响。
3. 回滚逻辑修复为：删除仅由 WP-01 生成且可重算的 `return_protocol_version='v2'` 派生情景和结果，然后恢复旧唯一索引。旧协议数据及报告快照不删除。
4. 使用正式库在线备份生成全新隔离副本，`c3d4e5f6a7b8 -> b2c3d4e5f6a7 -> c3d4e5f6a7b8` 全部成功。
5. 正式库仍有 V2 情景 75 条、V2 结果 75 条、合资格股票池 5,521 条。

## 回滚方式

- 应用回滚：在隔离验证相同版本后执行 `alembic downgrade b2c3d4e5f6a7`；V2 派生行会删除，可在重新升级后用 `backend/scripts/wp01_recompute_v2.py` 重算。
- 灾难恢复：停止后端写入，使用一致性备份替换数据库并校验 Alembic revision。不得使用普通文件复制产生的非一致 WAL 备份。

