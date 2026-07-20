# 清数智算公网生产部署

## 部署拓扑

- Caddy：唯一公网入口，自动申请和续期 TLS，转发前端与 `/api/*`。
- Next.js：生产 standalone 构建，只暴露在容器私网。
- FastAPI：2 个 API worker，只暴露在容器私网。
- PostgreSQL 16：正式多人数据库，不映射公网端口。
- Redis 7：密码认证与 AOF，用于跨实例限流、缓存和任务协调。
- Backtest Worker：独立消费持久化回测任务。
- Data Pipeline Scheduler：工作日 15:20–19:00（Asia/Shanghai）每 5 分钟检查一次；幂等键、防并发和数据源熔断共同限制重复调用。
- PostgreSQL Backup：每天生成 custom-format 备份，先执行目录校验，再原子落盘并生成 SHA-256，默认保留 7 天。

## 外部前置条件

1. Linux VPS（建议至少 4 vCPU、8 GB RAM、80 GB SSD）并安装 Docker Engine 与 Compose v2。
2. 域名 A/AAAA 记录已指向 VPS；安全组只开放 TCP 22/80/443 和 UDP 443。
3. 数据供应商明确授权服务器端使用与多人产品展示。
4. 备份目录另行同步到另一主机或对象存储；同机备份不能替代灾难恢复。

## 首次部署并导入现有 SQLite

生产导入会保留用户主键和业务归属，但默认停用所有历史账号；`api_configs` 与 `user_api_configs` 不迁移。导入完成后只重新启用显式指定的初始管理员，防止开发账号和旧密钥直接进入公网。

```bash
sh scripts/production/generate-env.sh research.example.com ops@example.com
# 编辑 infra/.env.production，填入有授权的数据源配置

export IMPORT_SQLITE=1
export INITIAL_ADMIN_USER_ID='your-admin-id'
export INITIAL_ADMIN_PHONE='13800138000'
export INITIAL_ADMIN_PASSWORD='replace-with-a-unique-strong-password'
export INITIAL_ADMIN_DISPLAY_NAME='系统管理员'
sh scripts/production/deploy.sh
unset INITIAL_ADMIN_PASSWORD
```

迁移证据写入 `infra/migration-evidence/sqlite-postgres-migration.json`。该流程会清空目标业务表，只允许对新建 PostgreSQL 数据库执行，禁止在已有正式库上重复导入。

## 不导入旧库的新部署

```bash
export PROVISION_INITIAL_ADMIN=1
export INITIAL_ADMIN_USER_ID='your-admin-id'
export INITIAL_ADMIN_PHONE='13800138000'
export INITIAL_ADMIN_PASSWORD='replace-with-a-unique-strong-password'
sh scripts/production/deploy.sh
unset INITIAL_ADMIN_PASSWORD
```

初始密码只通过当前 shell 临时传入，禁止写入 `.env.production`、命令历史、仓库或日志。自助注册默认关闭；在接入真实短信验证或受控邀请机制前，由管理员创建和停用用户。

## 上线门禁

- `/api/health` 返回 200。
- `/api/ready` 返回 200 且 `ready=true`。
- schema 位于当前 Alembic head。
- Redis、回测 Worker、数据流水线调度器全部在线。
- 至少存在一个 active 管理员。
- 正式评分和信号存在，演示评分与信号为 0。
- `/docs`、`/redoc`、`/openapi.json` 在公网返回 404。
- HTTPS、HSTS、HttpOnly Secure 会话 Cookie 正常；PostgreSQL 和 Redis 无公网端口。
- 完成一次备份恢复演练，并把备份异机保存。

## 发布与恢复

发布前先生成并校验数据库备份，再执行 `scripts/production/deploy.sh`。迁移必须向前兼容；无法安全降级的数据库变更使用前向修复，不盲目执行 downgrade。

```bash
sh scripts/production/backup-now.sh

CONFIRM_RESTORE=RESTORE sh scripts/production/restore-backup.sh infra/backups/qingshu_YYYYMMDD_HHMMSS.dump
```

恢复默认要求同名 `.sha256` 文件通过校验。仅恢复尚未生成校验文件的历史备份时，才可显式设置 `ALLOW_UNHASHED_BACKUP=1`；这不应成为日常流程。恢复期间 Caddy、API、Worker、调度器和备份进程都会停止，迁移与 `/api/ready` 检查通过后再恢复公网流量。

## 仍需在公网环境完成

- 真实域名、DNS、VPS、防火墙与 TLS 签发无法由本地代码替代。
- 数据 Token 必须来自具备相应授权的账号，不得把个人 Token 放入仓库或便携包。
- 应接入云监控或 Prometheus，覆盖 5xx、延迟、磁盘、数据库、备份失败及 Worker 心跳。
- 上线前必须在 VPS 上实际执行 Compose 构建、PostgreSQL 导入、并发登录隔离和恢复演练。

## 前端安全发布基线（2026-07-19）

- Next.js 固定为 `16.2.10`，React 保持 `18.3.1`，避免在同一发布中叠加 React 19 行为变化。
- Node 容器固定到 `20.19-alpine`，满足 Next 16 的 Node `>=20.9.0` 要求。
- ESLint 使用 `9.39.5` flat config；React Compiler 未启用，因此只关闭对应的五条Compiler诊断，`rules-of-hooks` 和 `exhaustive-deps` 继续启用。
- PostCSS 固定为 `8.5.16` 并通过 npm override 统一 Next 内部版本；`npm audit`（含开发依赖）必须为0漏洞。
- Sharp 固定为 `0.34.5`，与 Next 依赖去重；生产镜像内 `/_next/image` 必须真实返回200。
- Next直接访问与Caddy边缘都返回nosniff、DENY frame、Referrer、Permissions和CSP；HSTS只由HTTPS边缘设置，禁止在本地HTTP写入HSTS。

发布前执行：

```bash
cd frontend
npm ci
npm audit --json
npm test -- --run
npm run typecheck
npm run lint
npm run build
```

回滚必须恢复上一版完整前端镜像，而不是只降级 `next` 单个包。前端镜像应按发布号和内容摘要保留，回滚集合至少包括：`package.json`、`package-lock.json`、`next.config.js`、`eslint.config.mjs`、`tsconfig.json`、`next-env.d.ts`、`Dockerfile`、动态路由和全局CSS。此次升级不修改数据库，前端回滚不需要数据库降级。

## 版本化发布与应用回退

生产应用镜像不再使用 `latest`。每次发布必须使用唯一的 `RELEASE_VERSION`，后端迁移、API、回测 Worker 和数据调度器共享同一个后端镜像发布号，前端使用同一发布号的前端镜像。

首次生成环境文件：

```bash
sh scripts/production/generate-env.sh research.example.com ops@example.com 2026.07.19.1
```

随后必须编辑 `infra/.env.production`，把以下两项改为真实且有权限推拉的镜像仓库；示例域名会被预检拒绝：

```text
QINGSHU_BACKEND_IMAGE=registry.company.cn/qingshu/backend
QINGSHU_FRONTEND_IMAGE=registry.company.cn/qingshu/frontend
```

首次发布没有旧数据库可备份，也没有上一应用版本可回退，必须显式确认：

```bash
INITIAL_RELEASE=1 sh scripts/production/deploy.sh
```

后续发布使用新的唯一发布号。脚本先构建带标签镜像，再生成并校验 PostgreSQL 备份，然后迁移、启动和检查 API/前端就绪状态：

```bash
export RELEASE_VERSION=2026.07.19.2
sh scripts/production/deploy.sh
unset RELEASE_VERSION
```

发布记录位于 `infra/releases/history/`，当前成功版本位于 `infra/releases/current-release`。记录只包含发布号、上一发布号、状态、时间、备份文件名、Compose 摘要和 Git commit，不包含数据库密码、JWT、数据源 Token 或 AI Key。

若备份完成后的迁移、启动或就绪检查失败，部署脚本会尝试切回 `current-release` 指向的上一应用镜像，并保持原始失败退出码。数据库只允许向前迁移，自动回退不会执行 Alembic downgrade，也不会自动恢复备份；所以每个数据库迁移都必须保持上一应用版本可读取。无法保证兼容时，应禁用新入口并采用 expand-migrate-contract 或前向修复。

人工回退应用镜像：

```bash
CONFIRM_ROLLBACK=ROLLBACK sh scripts/production/rollback-release.sh 2026.07.19.1
```

回退脚本只重建 API、Worker、数据调度器、前端和 Caddy，不启动旧迁移容器。若目标镜像在本机不存在，会从配置的镜像仓库拉取。发布与回退使用同一原子锁，拒绝并发操作。

上线服务器必须实际演练以下失败路径后才可开放公网：

1. 正常发布并确认 `current-release` 只在就绪后更新；
2. 人为使新 API 就绪失败，确认上一应用镜像恢复且部署命令仍返回失败；
3. 验证失败发布关联的 `.dump` 与 `.sha256` 可用；
4. 验证上一应用在最新 schema 上可读写必要兼容字段；
5. 执行一次独立备份恢复演练，恢复完成后重新通过 `/api/ready`。
