# 版本化生产发布与回退验证

## 状态

`partially_completed`

代码、脚本、静态安全契约、全量测试、前端生产构建和本地真实数据预览均已验证；当前Windows主机没有Docker，因此没有执行Linux容器构建、PostgreSQL生产备份、故障注入和自动回退演练，不能标记为公网发布已完成。

## 已实现

- 后端与前端应用镜像按唯一`RELEASE_VERSION`标记，拒绝`latest/current/stable`。
- 后端API、迁移、回测Worker和数据调度器共享同一后端镜像发布号。
- 发布前生成custom-format PostgreSQL备份、目录校验和SHA-256；首次发布必须显式`INITIAL_RELEASE=1`。
- 发布状态JSON和`current-release`原子写入，单主机原子锁阻止并发发布/回退。
- 发布失败时保留原失败退出码，并在存在上一版本时切回上一应用镜像。
- 人工回退要求`CONFIRM_ROLLBACK=ROLLBACK`和显式发布号。
- 回退只切换应用镜像，不执行Alembic downgrade或自动恢复数据库。
- 修复`BACKUP_DIR=./backups`在Compose与即时备份脚本中解析到不同目录的既有缺陷，统一相对`infra/.env.production`所在目录解析。
- 发布账本不保存数据库密码、JWT、Redis密码、数据源Token或AI Key。

## 真实验证结果

- 初始TDD：9 passed、5 failed，缺口与预期一致。
- 部署专项最终：15 passed。
- POSIX shell：7个生产脚本通过`sh -n`。
- 发布账本：真实写入并解析一条隔离契约样本，JSON有效、当前版本原子文件有效、密钥字段0。
- 后端全量：469 passed、2 skipped、2 warnings，191.24秒。
- 前端：17个测试文件、53项测试通过；typecheck通过；lint 0错误0警告；Next 16.2.10生产构建通过。
- 首次构建尝试失败：运行中的4101 standalone锁住`.next-prod/standalone`，报`EBUSY`；确认PID后停止旧前端、重新构建成功，并通过现有启动脚本重启。
- 依赖审计：641个依赖，漏洞总数0。
- 本地浏览器：`/login`标题与正文正常，Console错误0。

## 当前运行状态

- 前端：`http://127.0.0.1:4101`，PID 28052，登录页HTTP 200。
- 后端：`http://127.0.0.1:8001`，PID 14004。
- `/api/health`：200但`degraded`。
- `/api/ready`：503，未通过公网门禁。
- 明确阻塞：Redis不可用、异步回测未启用、持久Worker缺失、数据调度器缺失、A股数据未达到目标交易日。
- A股最新完整成功交易日：2026-07-15；目标交易日：2026-07-17。没有用默认值或模拟行情补齐。

## 兼容与回滚

本轮没有数据库迁移和业务数据写入。生产环境新增必填配置`RELEASE_VERSION`、`QINGSHU_BACKEND_IMAGE`和`QINGSHU_FRONTEND_IMAGE`；旧`.env.production`必须按文档补齐后才能通过预检。数据库迁移必须保持上一应用版本兼容，无法满足时只能前向修复，不能依赖自动数据库降级。

## 未执行与风险

- 本机无Docker，Compose变量解析、镜像构建、真实容器健康和自动回退尚未在Linux验证。
- 应用回退依赖上一发布镜像仍在本机或可从镜像仓库拉取。
- 单机本地备份不能替代异机/对象存储灾备。
- 当前真实行情滞后两个交易日；就绪门禁正确阻断，但公网用户仍不能接受该新鲜度。
- 两个保留warning：Starlette TestClient弃用；既有HTTPS测试对127.0.0.1关闭证书校验。
