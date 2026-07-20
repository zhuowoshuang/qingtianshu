# 清数智算公网多人上线基础设施验收（2026-07-17）

## 状态

`partially_completed`

代码、迁移、账号安全、生产构建和本地自动化验证已完成。当前 Windows 主机没有 Docker Engine、Docker Compose 和 Bash，且尚未提供真实 VPS、域名、DNS、数据授权 Token 与异机备份目标，因此不能把公网容器启动、PostgreSQL 实迁、TLS 签发、外部监控和恢复演练标记为已验证。

## 已完成的生产能力

- PostgreSQL 16 正式主库、Redis 7 密码与 AOF、双 API worker、独立回测 Worker、独立数据调度器。
- Next.js standalone 容器、非 root 前后端镜像、Caddy 自动 TLS 与唯一公网入口。
- 数据库/Redis 不映射公网端口；Caddy 增加 HSTS、安全响应头、基础 CSP 与 25MB 请求体上限。
- 生产强制 PostgreSQL、Redis、强 JWT、Secure HttpOnly Cookie；关闭调试、API 文档、fixture 和自助注册。
- Redis 原子跨实例限流；Redis 故障时生产登录/注册 fail-closed。
- 请求 ID、安全头、可信 Host、生产就绪检查、Worker/调度器心跳。
- SQLite 到 PostgreSQL 的一次性审计迁移；源库完整性与 SHA256 证据、目标非空保护、序列重置。
- 旧用户保留主键但默认全部停用；API 密钥配置表默认不迁移；一次性强密码管理员 provision。
- 管理员可创建、启停、重置多人账号；不可停用或降级最后一个有效管理员。
- 用户可验证当前密码后修改强密码；前端不再保存明文密码或 JWT，浏览器会话由 HttpOnly Cookie 恢复。
- 每日 PostgreSQL custom-format 备份、保留期、手工恢复脚本与生产发布手册。

## 数据与金融口径影响

- 未修改候选、收益、回测或报告金融公式。
- 生产 readiness 继续阻断演示评分/信号，要求当前方法版本正式评分、正式信号、数据 Worker 和流水线调度器。
- 新增至少一个有效管理员的发布门禁。
- 旧 API 密钥不会因 JWT/加密密钥变化而误解密或明文进入新库，必须在生产中重新配置经授权的数据源。

## 关键文件

- `infra/docker-compose.production.yml`
- `infra/Caddyfile`
- `infra/.env.production.example`
- `backend/Dockerfile`
- `frontend/Dockerfile`
- `backend/app/core/config.py`
- `backend/app/core/redis.py`
- `backend/app/db/session.py`
- `backend/app/main.py`
- `backend/app/api/auth.py`
- `backend/app/api/admin.py`
- `backend/app/services/production_readiness.py`
- `backend/app/commands/bootstrap_production.py`
- `backend/app/commands/provision_admin.py`
- `backend/scripts/migrate_sqlite_to_postgres.py`
- `frontend/src/lib/auth.tsx`
- `frontend/src/components/LoginPage.tsx`
- `frontend/src/app/admin/page.tsx`
- `frontend/src/app/profile/page.tsx`
- `scripts/production/preflight.sh`
- `scripts/production/deploy.sh`
- `scripts/production/generate-env.sh`
- `scripts/production/restore-backup.sh`
- `docs/production-public-deployment.md`

## 实际验证

- `python -m compileall -q app scripts/migrate_sqlite_to_postgres.py`：通过。
- 后端专项（迁移、管理员 provision、readiness）：9 passed，1 个 Pydantic 弃用 warning。
- 后端新增账号与密码专项：3 passed，70 deselected，2 warnings。
- 后端第一次全量：命令在 124 秒被执行器超时终止，无断言结果；已保留失败事实。
- 后端第二次全量（中间版本）：400 passed，2 skipped，17 warnings。
- 后端最终全量：403 passed，2 skipped，17 warnings，174.76 秒。
- 隔离 SQLite Alembic：全量 upgrade 到 `d4e5f6a7b8c9`、downgrade 一版、再次 upgrade 通过。
- 前端 typecheck：通过。
- 前端 Vitest：7 files / 22 tests 通过。
- 前端 lint：退出码 0；3 个既有 `<img>` 性能 warning。
- 前端 production build：通过；18 个路由完成构建，standalone server 存在。
- production settings 静态契约：通过。
- Compose YAML 与服务隔离静态契约：通过。
- `git diff --check`：通过；保留工作区既有 CRLF 转换提示。
- `docker --version`：失败，当前机器未安装 Docker。
- `bash -n ...`：失败，当前机器未安装 Bash/WSL。

## 未完成的外部发布门禁

1. 在 Linux VPS 上执行 Docker Compose build 和启动。
2. 使用新 PostgreSQL 实际导入 SQLite，并核对所有表数量、用户隔离和敏感表跳过证据。
3. 配置真实域名/DNS，验证 Caddyfile、ACME TLS、HTTPS Cookie、HSTS 与公网 404 文档端点。
4. 提供具备多人产品使用授权的数据供应商 Token，重新录入生产 API 配置并运行当日流水线。
5. 配置异机或对象存储备份，完成一次真实恢复演练。
6. 接入云监控/Prometheus 与外部告警，验证 5xx、延迟、磁盘、备份失败及 Worker 心跳告警。
7. 在公网环境执行多用户并发登录、权限隔离、限流、报告生成、回测排队和数据新鲜度验收。

上述任一项未完成前，`/api/ready` 或发布验收不得判定为公网正式上线完成。
