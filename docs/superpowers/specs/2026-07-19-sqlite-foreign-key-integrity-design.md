# SQLite 外键完整性与孤儿复盘前向修复设计

## 目标与边界

本工作包修复本地 SQLite 数据库允许写入无效外键的问题，并在 SQLite 导入 PostgreSQL 前建立失败关闭的数据完整性门禁。

本轮只处理外键完整性，不修改金融计算、评分和信号口径、API 返回契约、前端页面或用户权限模型。现有 3 条孤儿复盘记录必须保留正文和业务状态，不得删除，也不得补造不存在的记忆记录。

## 已确认问题

- 当前 SQLite 连接的 `PRAGMA foreign_keys` 为 `0`。
- `reflection_sessions.source_memory_id` 存在 3 条指向不存在 `memory_entries.id` 的记录。
- `PRAGMA integrity_check` 返回 `ok`，说明数据库文件结构完整，但不能证明引用完整。
- SQLite 到 PostgreSQL 的迁移工具只执行 `integrity_check`，没有执行 `foreign_key_check`。
- 生产 PostgreSQL 会强制执行外键，本地与生产行为因此不一致。

## 方案选择

采用“保留业务记录、解除无效来源引用、随后强制外键”的前向修复方案：

1. 对父记录不存在的 `reflection_sessions.source_memory_id` 设置为 `NULL`。
2. 保留复盘正文、用户归属、状态、结论、提醒和所有其他字段。
3. 不创建占位记忆，避免制造虚假数据来源。
4. 不删除复盘，避免用户内容丢失。
5. 修复完成后为所有应用 SQLite 连接启用 `PRAGMA foreign_keys=ON`。

## 数据库迁移

新增一个位于当前 Alembic head `f7b8c9d0e1a2` 之后的版本化迁移。

升级逻辑必须：

- 仅更新 `source_memory_id IS NOT NULL` 且父表中不存在对应 `memory_entries.id` 的记录。
- 使用集合 SQL 完成修复，不读取或输出用户正文。
- 重复执行时不产生额外变化。
- 在修复后再次检查孤儿数量；非零时迁移失败。
- 不删除表、列、索引或约束。

降级逻辑不恢复无效外键。不存在可安全恢复的父记录，伪造旧值会重新制造损坏，因此 downgrade 只保留已经解除的引用，并明确记录这是不可逆的数据清理。发布回滚依赖旧应用继续兼容 nullable `source_memory_id`，而不是 Alembic 数据回滚。

## SQLite 连接契约

`app.db.session` 的 SQLite connect listener 在连接建立时执行 `PRAGMA foreign_keys=ON`。设置后立即读取 `PRAGMA foreign_keys`；如果结果不是 `1`，连接初始化失败。

测试数据库不能绕过该契约。测试公共 fixture 和自行创建 SQLite engine 的测试辅助函数应复用一个小型连接配置函数，避免生产连接启用外键而内存测试仍处于关闭状态。

该改动只影响 SQLite。PostgreSQL/MySQL 连接池配置保持不变。

## 导入前门禁

`scripts/migrate_sqlite_to_postgres.py` 在任何目标库写入前依次执行：

1. `PRAGMA integrity_check`，结果必须为 `ok`。
2. `PRAGMA foreign_key_check`，结果必须为空。

发现外键错误时，异常只包含子表名、rowid、父表名和外键编号；不得打印整行数据或用户正文。迁移必须在打开目标数据库事务和执行删除、替换、插入之前失败。

## 错误处理与可观测性

- Alembic 迁移记录修复行数，但不记录用户文本、证券结论或记忆内容。
- 应用连接无法启用外键时立即失败，不降级为关闭外键继续运行。
- 导入工具以非零退出码终止，并给出可用于定位的结构化摘要。
- 对已存在的外键错误不自动猜测父记录，不进行跨用户匹配。

## 测试策略

遵循 TDD，至少覆盖以下行为：

1. 构造孤儿复盘后运行迁移，复盘仍存在且 `source_memory_id` 变为 `NULL`。
2. 正常父子引用经过迁移后保持不变。
3. 迁移重复执行结果稳定。
4. 应用 SQLite 连接返回 `PRAGMA foreign_keys=1`。
5. 启用外键后，新插入的孤儿引用被数据库拒绝。
6. 导入工具遇到 `foreign_key_check` 错误时，在接触目标 PostgreSQL 前失败。
7. 导入工具对引用完整的 SQLite 数据库继续通过预检。

受影响测试通过后，运行完整后端测试、Alembic heads/current、SQLite `integrity_check` 与 `foreign_key_check`。涉及生产数据库兼容，最终还需在 Docker/Linux 环境执行 PostgreSQL 迁移演练；本机没有 Docker 时只能标记为本地已验证、生产演练待执行。

## 兼容性与发布顺序

1. 备份现有 SQLite 数据库并验证备份可读。
2. 部署并执行前向修复迁移。
3. 验证 `foreign_key_check` 为空。
4. 部署启用 SQLite 外键的应用版本。
5. 运行 SQLite 到 PostgreSQL 的只读预检与正式迁移演练。

旧应用可以读取 `source_memory_id=NULL`，因此本迁移是向后兼容的。若应用发布需要回滚，数据库保持清理后的状态，不恢复无效引用。

## 完成标准

- 当前 3 条复盘记录内容仍在，孤儿外键数量归零。
- 新 SQLite 连接强制启用外键。
- 新孤儿写入会失败并回滚。
- 导入工具在外键不完整时失败关闭。
- 相关测试和完整后端回归通过。
- 未修改金融口径、API 契约和前端行为。
