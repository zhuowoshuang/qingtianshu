# 腾讯云 Lighthouse + Cloudflare 临时 HTTPS 部署设计

## 1. 目标与边界

本设计把“清数智算”部署到现有腾讯云轻量应用服务器，形成可通过公网 HTTPS 访问、可运行前端页面、业务 API、异步研究任务和真实数据接口的完整验收环境。

已确认服务器资源：

- 地域：广州
- 操作系统：Ubuntu
- CPU：4 核
- 内存：4GB
- 系统盘：40GB
- 公网 IPv4：`119.91.57.57`
- 当前没有腾讯云轻量数据库实例

由于没有已备案域名，本轮使用 Cloudflare Quick Tunnel 提供临时 `trycloudflare.com` HTTPS 地址。该地址可能在 tunnel 重启后变化，因此本环境是完整功能验收环境，不宣称为稳定正式生产域名。

本轮不购买域名、不办理备案、不接入支付或券商交易接口，不把未开放能力伪装为已上线。

## 2. 推荐拓扑

服务器使用单机 Docker Compose，运行以下独立服务：

```text
用户浏览器
    |
    | HTTPS
    v
Cloudflare Quick Tunnel
    |
    | HTTP，仅 Docker 内部网络
    v
Nginx
    |
    +--> Web / FastAPI
    |       |
    |       +--> PostgreSQL
    |       +--> Redis
    |       +--> 外部金融数据与模型 API
    |
    +--> 静态页面与健康检查

Redis --> Worker --> PostgreSQL / 外部数据与模型 API
```

服务职责：

- `nginx`：反向代理、请求体限制、安全响应头、超时设置和健康入口。
- `web`：前端页面、认证、业务 API、任务提交和状态查询，不同步执行长研究任务。
- `worker`：消费 Redis 队列，执行研究和公共数据刷新，维护租约、重试、取消和任务结果。
- `postgres`：业务事实来源，保存用户、会话、任务、研究结果、关注、持仓、交易和缓存元数据。
- `redis`：队列、短期协调、租约和限流，不作为业务任务唯一事实来源。
- `cloudflared`：从服务器主动建立出站隧道，不要求开放 80/443 公网入站端口。

Web 与 Worker 使用同一个应用镜像，仅入口命令不同。PostgreSQL 和 Redis 不映射公网端口。

## 3. PostgreSQL 适配

当前 `app/db.py` 直接依赖 `sqlite3`，包含 SQLite 占位符、`PRAGMA`、`BEGIN IMMEDIATE`、`INSERT OR IGNORE`、部分 `rowid` 语义和启动时迁移逻辑。Web 与 Worker 共享 SQLite 文件不满足多进程生产一致性要求，因此服务器部署前必须完成 PostgreSQL 适配。

适配原则：

1. 保留现有 `Database` 业务方法契约，避免路由和业务服务直接感知数据库方言。
2. 引入 PostgreSQL 驱动与可配置连接池，生产环境只接受 `DATABASE_URL=postgresql://...`。
3. 生产配置缺少 PostgreSQL 地址时快速失败，禁止回退 SQLite。
4. SQLite 仅保留给明确标记的快速单元测试。
5. PostgreSQL 使用独立版本化迁移链，从空库可以迁移到唯一最新 head。
6. 将 SQLite 专属 SQL 改为可移植 SQL 或明确的 PostgreSQL 实现：
   - `?` 参数替换为驱动支持的参数绑定。
   - `INSERT OR IGNORE` 改为 `ON CONFLICT DO NOTHING`。
   - `BEGIN IMMEDIATE` 改为事务与行级锁或条件更新。
   - `rowid` 排序改为显式创建时间和主键排序。
   - `PRAGMA` 仅留在 SQLite 测试实现。
7. 任务领取、状态迁移、幂等键和结果写入必须在事务中完成，并使用 PostgreSQL 条件更新防止两个 Worker 重复执行。
8. 所有时间字段继续使用带时区 UTC 时间，展示层再转换为 Asia/Shanghai。

现有本地 SQLite 数据迁移采用一次性、可重复执行的导入工具：

- 导入前备份 SQLite 文件。
- 按外键依赖顺序分批导入。
- 对用户、会话、任务、研究结果和投资生命周期表执行行数与关键字段核对。
- 导入过程中不覆盖已有 PostgreSQL 行。
- 导入完成后生成审计报告；验证失败时清空新建 PostgreSQL 验收库并重新导入，不修改原 SQLite 文件。

## 4. 容器与资源配置

关键镜像必须固定版本，不使用 `latest`：

- Python：沿用项目固定的 `python:3.11.9-slim-bookworm`
- PostgreSQL：固定 PostgreSQL 16 小版本
- Redis：沿用 `redis:7.4.2-alpine`
- Nginx：固定稳定小版本
- cloudflared：固定已验证版本

应用容器继续使用非 root 用户。镜像不得复制 `.env`、本地数据库、日志、测试缓存、Git 元数据或密钥。

4GB 内存下的初始资源策略：

- Web：1 个进程，避免当前后台调度器重复运行；HTTP 并发由异步请求处理。
- Worker：初始并发 2，单用户研究并发上限 2。
- PostgreSQL：保守连接池和内存配置，Web 与 Worker 分别设置连接池上限。
- Redis：启用 AOF `everysec`，设置合理最大内存和淘汰策略，仅保存可重建数据。
- 所有长任务设置总超时、最大尝试次数和指数退避。

资源不足时先降低 Worker 并发，不通过关闭数据库持久化或错误处理来换取运行。

## 5. 网络、HTTPS 与会话

Cloudflare Quick Tunnel 终止公网 HTTPS，再把请求转发到 Docker 内部 Nginx。Nginx 将可信的代理头传给 Uvicorn，应用只信任内部代理地址。

验收环境启用：

- `PRODUCTION_MODE=true`
- `SESSION_COOKIE_SECURE=true`
- `HttpOnly` 会话 Cookie
- 明确的 `SameSite` 策略
- 请求 ID / trace ID
- 登录和高成本接口限流
- 上传大小限制
- 安全响应头

Quick Tunnel URL 改变后，浏览器会把它视为新站点，旧 Cookie 不会自动迁移；这是临时域名的已知限制。

服务器防火墙仅保留 SSH 管理入口。PostgreSQL、Redis、Web 容器端口均不直接暴露公网。若 Nginx 只供 cloudflared 使用，也不开放 80/443 公网入站。

## 6. 密钥与配置

服务器配置文件放在 `/opt/qingshu/.env`，权限为 `600`，不提交 Git。至少包含：

- PostgreSQL 用户名、密码和 `DATABASE_URL`
- Redis URL
- 会话安全配置
- Tushare Token
- Tavily API Key
- LLM Gateway Key、地址和模型
- 任务并发、超时、预算和数据缓存参数

部署日志不得输出数据库密码、Token 或完整用户敏感数据。Compose 文件只引用变量名，不保存真实密钥。

现有本地 `.env` 不直接上传；部署脚本只传递经过明确白名单筛选的生产配置项。

## 7. 数据与 API 链路

验收链路必须覆盖：

1. 用户通过 HTTPS 打开页面。
2. Web 完成会话创建或登录。
3. 股票搜索只接受 A 股标准化证券标识。
4. 行情和财务 API 优先读取 PostgreSQL 已发布快照。
5. 缓存缺失时 Web 创建持久化刷新任务并快速返回。
6. Redis 通知 Worker。
7. Worker 获取 PostgreSQL 租约，调用 Tushare、Tencent、Eastmoney、Tavily 或 LLM Gateway。
8. Worker 持久化数据版本、来源、市场时间、抓取时间、任务状态、错误和成本信息。
9. 页面轮询任务或数据状态，完成后展示真实结果。
10. Web 或 Worker 重启后，任务状态和结果仍可查询。

外部数据异常必须区分无数据、过期、上游失败、字段缺失、解析失败和预算不足，不统一返回空数组或零值。

## 8. 健康检查与可观测性

健康检查分层：

- `/health`：Web 进程存活。
- `/ready`：应用启动、PostgreSQL 可查询、Redis 可 ping、迁移 head 正确。
- Worker：心跳文件或持久化心跳，包含最后循环时间和最后成功任务时间。
- PostgreSQL：`pg_isready`。
- Redis：`redis-cli ping`。
- Nginx：内部健康路径。
- cloudflared：容器状态与 tunnel 日志中的已分配公网 URL。

日志至少包含 request ID、trace ID、用户 ID 的脱敏标识、接口耗时、任务 ID、供应商调用、重试原因和模型成本。容器日志设置大小和文件数量上限，防止占满 40GB 系统盘。

## 9. 备份、发布与回滚

PostgreSQL 数据卷、Redis AOF 和应用工作区使用独立持久卷。

备份策略：

- 首次数据导入前保存 SQLite 原文件。
- 部署后每日 `pg_dump` 到服务器受限目录。
- 保留最近 7 份日备份；正式域名上线前再接入异地对象存储。
- 定期执行实际恢复演练，不只验证备份命令退出码。

发布顺序：

1. 构建固定版本应用镜像。
2. 启动 PostgreSQL 和 Redis。
3. 执行迁移。
4. 执行 SQLite 数据导入和核对。
5. 启动 Worker。
6. 启动 Web 与 Nginx。
7. 启动 cloudflared 并读取 HTTPS URL。
8. 执行外网冒烟与异步任务验证。

回滚：

- 应用回滚到上一镜像版本。
- 数据库迁移优先采用向前修复；任何删除字段的 contract 迁移不与本轮一起发布。
- 若 PostgreSQL 导入失败，停止 Web/Worker，重建验收库并从原 SQLite 重新导入。
- cloudflared 故障不影响数据库数据，只影响公网入口。

## 10. 验收标准

必须提供真实结果：

- Docker 镜像构建成功。
- PostgreSQL 空库迁移成功，重复迁移安全，迁移 head 唯一。
- SQLite 数据导入审计通过。
- Web、Worker、PostgreSQL、Redis、Nginx、cloudflared 全部健康。
- HTTPS 页面可打开且无混合内容。
- 登录和 Secure Cookie 正常。
- 股票搜索、评分、行情、今日观察、关注、复盘和研究工作台可访问。
- 研究请求快速入队，Worker 完成任务，结果在重启后仍可查询。
- 取消、有限重试、租约恢复和重复提交测试通过。
- 关键数据接口返回真实来源、报告期、交易时间和数据截止时间。
- PostgreSQL 与 Redis 无公网端口暴露。
- 备份和恢复至少完成一次验收演练。
- 记录所有失败、警告和未执行项，不用静态结果伪装真实链路。

## 11. 已知限制

- Quick Tunnel URL 不稳定，重启后可能变化。
- `trycloudflare.com` 不替代中国大陆网站备案和正式域名。
- 4 核 4GB 仅适合当前验收和早期小规模使用，不能据此承诺几千用户容量。
- 正式上线前仍需域名、备案、稳定证书入口、容量压测、监控告警和异地备份。
