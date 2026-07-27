# 腾讯云 Lighthouse + Cloudflare 临时 HTTPS 部署 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将清数智算从共享 SQLite 的本地运行方式升级为 PostgreSQL + Redis + Web + Worker + Nginx + Cloudflare Quick Tunnel 的可恢复验收环境，并在腾讯云 Lighthouse 上完成真实 HTTPS、数据接口和异步任务链路验证。

**Architecture:** 保留现有 FastAPI、`Database` 业务方法和 Redis 队列契约，在数据库接入层增加 PostgreSQL 实现与版本化迁移，不另建第二套业务服务。PostgreSQL 是持久化事实来源，Redis 仅承担队列、租约和短期协调；Web 与 Worker 共用应用镜像，通过不同入口启动，由 Nginx 和 Cloudflare Quick Tunnel 提供公网 HTTPS。

**Tech Stack:** Python 3.11.9、FastAPI、psycopg 3、PostgreSQL 16、Redis 7.4.2、Docker Compose、Nginx、cloudflared、pytest。

## Global Constraints

- 生产模式必须使用 PostgreSQL，缺失 `DATABASE_URL` 时快速失败，禁止静默回退 SQLite。
- SQLite 只保留给明确标记的单元测试，不替代 PostgreSQL 迁移与事务集成测试。
- Web 与 Worker 使用同一固定版本应用镜像，入口命令不同，均以非 root 用户运行。
- PostgreSQL、Redis 和 Web 端口不直接暴露公网；公网入口仅为 Cloudflare Quick Tunnel。
- Redis 开启 AOF `everysec`，PostgreSQL 使用持久卷，关键镜像不使用 `latest`。
- 所有数据库变更通过版本化迁移；本轮不执行删除旧字段的 contract 迁移。
- 研究任务状态、租约、重试、取消、幂等结果和数据刷新任务必须在 PostgreSQL 重启后可恢复。
- 外部数据异常必须区分无数据、过期、上游失败、字段缺失、解析失败和预算不足。
- `.env`、Token、数据库密码、本地数据库、日志和测试缓存不得进入应用镜像或 Git。
- Quick Tunnel 地址是临时验收入口，重启后可能变化，不宣称为正式稳定域名。

---

## 文件结构与职责

- `app/config.py`：解析并校验数据库 URL、连接池和生产配置守卫。
- `app/db.py`：继续提供现有业务数据库方法，委托统一连接接口，不直接创建 SQLite 连接。
- `app/db_runtime.py`：新增 SQLite/PostgreSQL 连接工厂、参数绑定兼容和事务入口。
- `app/migrations/postgresql/*.sql`：新增 PostgreSQL 唯一迁移链，保存完整生产结构。
- `app/migrations/runner.py`：新增显式迁移执行器和唯一 head 校验。
- `scripts/import_sqlite_to_postgres.py`：新增可重复执行的 SQLite 到 PostgreSQL 批量导入与审计工具。
- `scripts/check_postgres_migrations.py`：新增空库、重复执行和 head 校验命令。
- `scripts/backup_postgres.ps1`、`scripts/restore_postgres.ps1`：新增服务器备份与恢复验收脚本。
- `app/main.py`：数据库工厂接线、readiness 迁移 head 检查和代理链路日志。
- `app/research_worker_main.py`：启动前依赖检查、数据库持久化心跳和优雅退出。
- `docker-compose.yml`：生产默认拓扑。
- `docker-compose.dev.yml`：仅本地开发的端口映射覆盖。
- `deploy/nginx.conf`：反向代理、安全头和超时。
- `deploy/cloudflared-entrypoint.sh`：Quick Tunnel 启动并输出分配 URL。
- `deploy/migrate-entrypoint.sh`：容器内迁移入口。
- `.env.example`：只记录变量名与安全默认值。
- `.dockerignore`：排除密钥、数据库、测试产物和开发缓存。
- `docs/deployment/tencent-lighthouse.md`：安装、发布、回滚、备份、恢复和人工验收手册。

---

### Task 1: PostgreSQL 配置守卫与连接适配

**Files:**
- Modify: `pyproject.toml`
- Modify: `uv.lock`
- Modify: `app/config.py`
- Create: `app/db_runtime.py`
- Modify: `app/db.py`
- Modify: `tests/conftest.py`
- Create: `tests/test_database_runtime.py`
- Modify: `tests/test_runtime_configuration.py`

**Interfaces:**
- Produces: `DatabaseRuntime.from_settings(settings) -> DatabaseRuntime`
- Produces: `DatabaseRuntime.connect() -> ContextManager[ConnectionLike]`
- Produces: `DatabaseRuntime.backend: Literal["sqlite", "postgresql"]`
- Produces: `Settings.database_url: str`
- Produces: `Settings.database_pool_min_size: int`
- Produces: `Settings.database_pool_max_size: int`
- Produces: `Settings.database_connect_timeout_seconds: int`

- [ ] **Step 1: 写生产数据库配置失败测试**

```python
def test_production_requires_postgresql(monkeypatch, tmp_path):
    monkeypatch.setenv("PRODUCTION_MODE", "true")
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "true")
    monkeypatch.setenv("REDIS_URL", "redis://redis:6379/0")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValueError, match="DATABASE_URL is required"):
        Settings.from_env()


def test_production_rejects_sqlite_database_url(monkeypatch):
    monkeypatch.setenv("PRODUCTION_MODE", "true")
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "true")
    monkeypatch.setenv("REDIS_URL", "redis://redis:6379/0")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///data/qingshu.db")
    with pytest.raises(ValueError, match="PostgreSQL"):
        Settings.from_env()
```

- [ ] **Step 2: 运行配置测试并确认失败**

Run: `python -m pytest tests/test_runtime_configuration.py -q`

Expected: 新增测试因 `Settings` 尚无 `database_url` 与 PostgreSQL 守卫而失败。

- [ ] **Step 3: 增加固定范围 psycopg 依赖和配置字段**

```toml
"psycopg[binary,pool]>=3.2,<3.3",
```

```python
database_url = os.getenv("DATABASE_URL", "").strip()
if production_mode and not database_url:
    raise ValueError("DATABASE_URL is required in production")
if production_mode and not database_url.startswith(("postgresql://", "postgresql+psycopg://")):
    raise ValueError("production DATABASE_URL must use PostgreSQL")
```

开发和测试未设置 `DATABASE_URL` 时，根据 `QINGSHU_DB_PATH` 构造 SQLite 运行配置；生产模式不执行该分支。

- [ ] **Step 4: 写连接运行时测试**

```python
def test_sqlite_runtime_preserves_mapping_rows(tmp_path):
    runtime = DatabaseRuntime.sqlite(tmp_path / "app.db")
    with runtime.connect() as connection:
        connection.execute("CREATE TABLE sample (id TEXT PRIMARY KEY, value TEXT)")
        connection.execute("INSERT INTO sample(id, value) VALUES (?, ?)", ("1", "ok"))
        row = connection.execute("SELECT * FROM sample WHERE id = ?", ("1",)).fetchone()
    assert dict(row) == {"id": "1", "value": "ok"}


def test_postgres_sql_adapter_rewrites_only_placeholders():
    assert adapt_sql("SELECT '?' AS literal, id FROM t WHERE id = ?") == (
        "SELECT '?' AS literal, id FROM t WHERE id = %s"
    )
```

- [ ] **Step 5: 实现 `DatabaseRuntime` 并保持现有 `Database` 构造兼容**

`Database(path, workspace_root)` 继续创建 SQLite runtime；新增
`Database.from_settings(settings)` 创建正确 runtime。PostgreSQL 使用
`psycopg_pool.ConnectionPool`、`dict_row` 和 `connect_timeout`，SQL 参数适配只处理字符串字面量之外的 `?`，禁止简单全局替换。

事务接口统一为：

```python
with database.transaction(write=True) as connection:
    connection.execute(sql, params)
```

SQLite 的 `write=True` 执行 `BEGIN IMMEDIATE`；PostgreSQL 使用普通事务和行级锁/条件更新，不向业务层暴露方言语句。

- [ ] **Step 6: 将 Web 和 Worker 的数据库构造改为 `Database.from_settings`**

```python
database = Database.from_settings(settings)
```

保留测试中直接传路径的调用方式，避免一次性破坏现有测试。

- [ ] **Step 7: 运行依赖、配置和数据库快速测试**

Run: `python -m pytest tests/test_database_runtime.py tests/test_runtime_configuration.py tests/test_db_migrations.py -q`

Expected: 全部通过；测试输出中明确 SQLite 用例与 PostgreSQL URL 守卫用例。

- [ ] **Step 8: 提交连接适配**

```bash
git add pyproject.toml uv.lock app/config.py app/db_runtime.py app/db.py app/main.py tests/conftest.py tests/test_database_runtime.py tests/test_runtime_configuration.py
git commit -m "feat: add production PostgreSQL runtime"
```

---

### Task 2: PostgreSQL 迁移链、事务语义与 SQLite 数据导入

**Files:**
- Create: `app/migrations/runner.py`
- Create: `app/migrations/postgresql/0001_schema_baseline.sql`
- Create: `app/migrations/postgresql/0002_user_phone_and_payment_orders.sql`
- Create: `app/migrations/postgresql/0003_ai_research_runs.sql`
- Create: `app/migrations/postgresql/0004_market_review_snapshots.sql`
- Create: `app/migrations/postgresql/0005_research_task_reliability.sql`
- Create: `app/migrations/postgresql/0006_investment_lifecycle.sql`
- Create: `app/migrations/postgresql/0007_research_task_observability.sql`
- Create: `app/migrations/postgresql/0008_public_data_refresh_tasks.sql`
- Create: `app/migrations/postgresql/0009_portfolio_ledger_contract.sql`
- Create: `app/migrations/postgresql/0010_ai_research_workflows.sql`
- Modify: `app/db.py`
- Create: `scripts/check_postgres_migrations.py`
- Create: `scripts/import_sqlite_to_postgres.py`
- Create: `tests/integration/test_postgres_migrations.py`
- Create: `tests/integration/test_postgres_task_consistency.py`
- Create: `tests/test_sqlite_postgres_import.py`

**Interfaces:**
- Consumes: `DatabaseRuntime`
- Produces: `MigrationRunner.current_head() -> str | None`
- Produces: `MigrationRunner.apply_all() -> list[str]`
- Produces: `MigrationRunner.expected_head == "0010_ai_research_workflows"`
- Produces: `import_database(source_path: Path, target_url: str, batch_size: int) -> ImportAudit`

- [ ] **Step 1: 写空库迁移、重复迁移和唯一 head 集成测试**

```python
@pytest.mark.postgres
def test_empty_postgres_reaches_unique_head(postgres_url):
    runner = MigrationRunner(postgres_url)
    assert runner.apply_all()
    assert runner.current_head() == "0010_ai_research_workflows"
    assert runner.apply_all() == []


@pytest.mark.postgres
def test_research_task_constraints_exist(postgres_connection):
    duplicate = postgres_connection.execute(
        "SELECT COUNT(*) AS count FROM pg_indexes "
        "WHERE indexdef LIKE '%idempotency_key%'"
    ).fetchone()
    assert duplicate["count"] >= 1
```

- [ ] **Step 2: 启动隔离 PostgreSQL 并确认测试失败**

Run:

```powershell
docker run --name qingshu-pg-test --rm -d `
  -e POSTGRES_PASSWORD=test-password `
  -e POSTGRES_DB=qingshu_test `
  -p 127.0.0.1:55432:5432 postgres:16.4-bookworm
$env:TEST_POSTGRES_URL='postgresql://postgres:test-password@127.0.0.1:55432/qingshu_test'
python -m pytest tests/integration/test_postgres_migrations.py -q
```

Expected: 因迁移执行器与 PostgreSQL SQL 尚不存在而失败。

- [ ] **Step 3: 从现有 SQLite 基线逐表转换 PostgreSQL DDL**

转换规则必须逐项落实：

```sql
CREATE TABLE schema_migrations (
    migration_id TEXT PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL
);
```

- 时间列使用 `TIMESTAMPTZ`，导入时把现有 ISO-8601 UTC 文本解析为有时区时间。
- JSON 文本列第一阶段仍保留 `TEXT`，避免同时改变业务序列化契约。
- `INSERT OR IGNORE` 改为 `ON CONFLICT DO NOTHING`。
- 所有依赖 `rowid` 的排序增加显式 `id`、`created_at` 或 `updated_at` 次级键。
- 研究和刷新任务领取使用 `SELECT ... FOR UPDATE SKIP LOCKED` 或带版本条件的原子 `UPDATE ... RETURNING`。
- 每个迁移在同一数据库事务中记录 `schema_migrations`，失败时整条迁移回滚。

- [ ] **Step 4: 将任务状态方法切换为后端无关事务**

`create_ai_research_submission`、`create_data_refresh_task`、`retry_data_refresh_task`、
`reclaim_expired_data_refresh_tasks`、`claim_research_task`、`finish_research_task`、
`retry_research_task`、`reclaim_expired_research_tasks` 和持仓 CAS 写入统一使用
`database.transaction(write=True)`。成功结果写入与 `succeeded` 状态变更在同一事务中；
`cancelled` 和终态条件进入 `WHERE` 子句，受影响行数不是 1 时返回冲突。

- [ ] **Step 5: 写重复消费、取消和租约恢复集成测试**

```python
@pytest.mark.postgres
def test_only_one_worker_claims_same_task(pg_database, queued_task):
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(
            lambda worker: pg_database.claim_research_task(worker, 60),
            ("worker-a", "worker-b"),
        ))
    assert sum(result is not None for result in results) == 1


@pytest.mark.postgres
def test_cancelled_task_cannot_be_finished(pg_database, running_task):
    pg_database.request_ai_research_cancellation(running_task["id"], running_task["user_id"])
    assert pg_database.finish_research_task(
        running_task["id"], running_task["lease_owner"], {"answer": "late"}
    ) is False
```

- [ ] **Step 6: 实现可重复 SQLite 导入与审计**

导入工具只读取源 SQLite；目标写入使用每表事务和
`ON CONFLICT DO NOTHING`。`ImportAudit` 至少包含：

```python
@dataclass(frozen=True)
class ImportAudit:
    source_sha256: str
    source_counts: dict[str, int]
    target_counts: dict[str, int]
    inserted_counts: dict[str, int]
    mismatches: list[str]
```

用户、会话、任务、研究结果、关注、持仓和交易表必须执行主键集合和关键外键核对；
`mismatches` 非空时脚本退出码为 1。

- [ ] **Step 7: 运行 PostgreSQL 迁移、事务和导入测试**

Run:

```powershell
python -m pytest tests/integration/test_postgres_migrations.py tests/integration/test_postgres_task_consistency.py tests/test_sqlite_postgres_import.py -q
python scripts/check_postgres_migrations.py --database-url $env:TEST_POSTGRES_URL
```

Expected: 测试全部通过；检查脚本输出唯一 head `0010_ai_research_workflows`，第二次执行应用迁移数为 0。

- [ ] **Step 8: 提交迁移与导入工具**

```bash
git add app/migrations app/db.py scripts/check_postgres_migrations.py scripts/import_sqlite_to_postgres.py tests/integration tests/test_sqlite_postgres_import.py
git commit -m "feat: migrate persistent data to PostgreSQL"
```

---

### Task 3: Readiness、Worker 心跳和可观测运行契约

**Files:**
- Modify: `app/main.py`
- Modify: `app/research_worker_main.py`
- Create: `app/services/worker_heartbeat.py`
- Create: `app/migrations/0011_worker_heartbeats.sql`
- Create: `app/migrations/postgresql/0011_worker_heartbeats.sql`
- Create: `tests/test_readiness.py`
- Create: `tests/test_worker_heartbeat.py`
- Modify: `tests/test_research_queue.py`
- Modify: `tests/test_data_refresh_queue.py`

**Interfaces:**
- Consumes: `MigrationRunner.expected_head`
- Produces: `MigrationRunner.expected_head == "0011_worker_heartbeats"`
- Produces: `GET /health` 仅证明进程存活
- Produces: `GET /ready` 检查 PostgreSQL、Redis 和 migration head
- Produces: `WorkerHeartbeat.record(worker_id, state, task_id=None)`
- Produces: `WorkerHeartbeat.is_fresh(worker_id, max_age_seconds) -> bool`

- [ ] **Step 1: 写 readiness 降级测试**

```python
def test_readiness_fails_when_migration_head_is_old(client, database):
    database.set_schema_head_for_test("0009_portfolio_ledger_contract")
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json()["checks"]["schema"] is False
```

- [ ] **Step 2: 将 `/ready` 改为依赖动态 expected head**

readiness 查询 `MigrationRunner.expected_head`，数据库异常只记录错误分类和 request ID，
返回布尔检查，不在响应中泄露连接地址或密码。生产模式下 Redis ping 失败必须返回 503。

- [ ] **Step 3: 写数据库 Worker 心跳测试**

```python
def test_worker_heartbeat_expires(pg_database):
    heartbeat = WorkerHeartbeat(pg_database)
    heartbeat.record("worker-a", "idle")
    assert heartbeat.is_fresh("worker-a", max_age_seconds=15)
```

- [ ] **Step 4: 实现持久化心跳与优雅停止**

新增 `worker_heartbeats` 迁移表，字段为 `worker_id`、`state`、`task_id`、
`last_loop_at`、`last_success_at`、`updated_at`。Worker 每 5 秒更新心跳；
收到 SIGTERM 后停止领取新任务，当前安全检查点结束后释放或保留可过期租约，再退出。
容器 healthcheck 查询该心跳，不再只检查本地临时文件。

- [ ] **Step 5: 验证队列异常路径**

Run:

```powershell
python -m pytest tests/test_readiness.py tests/test_worker_heartbeat.py tests/test_research_queue.py tests/test_data_refresh_queue.py -q
```

Expected: readiness、重复消息、有限重试、取消、租约过期和心跳测试全部通过。

- [ ] **Step 6: 提交运行契约**

```bash
git add app/main.py app/research_worker_main.py app/services/worker_heartbeat.py app/migrations/postgresql tests
git commit -m "feat: expose durable service readiness"
```

---

### Task 4: 固定版本容器拓扑与安全公网入口

**Files:**
- Modify: `Dockerfile`
- Modify: `.dockerignore`
- Modify: `docker-compose.yml`
- Create: `docker-compose.dev.yml`
- Create: `deploy/nginx.conf`
- Create: `deploy/cloudflared-entrypoint.sh`
- Create: `deploy/migrate-entrypoint.sh`
- Create: `.env.example`
- Create: `tests/test_deployment_configuration.py`

**Interfaces:**
- Consumes: `python -m app.migrations.runner`
- Produces: Compose services `postgres`, `redis`, `migrate`, `web`, `worker`, `nginx`, `cloudflared`
- Produces: internal networks `backend` and `egress`
- Produces: volumes `postgres-data`, `redis-data`, `qingshu-data`, `qingshu-backups`

- [ ] **Step 1: 写 Compose 静态契约测试**

```python
def test_production_compose_has_no_database_public_ports(compose):
    assert set(compose["services"]) >= {
        "postgres", "redis", "migrate", "web", "worker", "nginx", "cloudflared"
    }
    assert "ports" not in compose["services"]["postgres"]
    assert "ports" not in compose["services"]["redis"]
    assert "ports" not in compose["services"]["web"]
    assert compose["services"]["redis"]["command"][-2:] == ["--appendfsync", "everysec"]
```

- [ ] **Step 2: 运行测试并确认现有 Compose 不满足契约**

Run: `python -m pytest tests/test_deployment_configuration.py -q`

Expected: 因缺少 PostgreSQL、Nginx、cloudflared 和生产网络约束而失败。

- [ ] **Step 3: 构建固定版本生产 Compose**

固定镜像：

```yaml
postgres:
  image: postgres:16.4-bookworm
redis:
  image: redis:7.4.2-alpine
nginx:
  image: nginx:1.27.3-alpine
cloudflared:
  image: cloudflare/cloudflared:2025.2.1
```

实施时必须先通过 `docker pull` 验证上述固定镜像可拉取；镜像仓库不可达属于部署阻塞，
不得把固定版本改为 `latest` 绕过验证。

`migrate` 成功后 Web/Worker 才能启动；Web/Worker 同用 `${APP_IMAGE}`。
PostgreSQL、Redis 和 Web 不定义 `ports`；开发映射只放在
`docker-compose.dev.yml` 且绑定 `127.0.0.1`。

- [ ] **Step 4: 配置 Nginx 和可信代理**

`deploy/nginx.conf`：

```nginx
location / {
    proxy_pass http://web:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto https;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Request-ID $request_id;
    proxy_connect_timeout 5s;
    proxy_read_timeout 180s;
    client_max_body_size 10m;
}
```

增加 `X-Content-Type-Options`、`Referrer-Policy`、`X-Frame-Options` 和合理 CSP；
SSE 路径关闭代理缓冲。Uvicorn 只信任 Docker 内部 Nginx 代理网段。

- [ ] **Step 5: 加固镜像与密钥边界**

Dockerfile 复制运行所需的 `app`、`scripts` 和 skill 资源，先复制锁文件并安装依赖以复用缓存；
最终阶段使用非 root `qingshu`。`.dockerignore` 明确排除：

```text
.env
.env.*
!.env.example
*.db
*.sqlite*
*.log
.git
.venv
.pytest_cache
tests
docs
*.zip
```

- [ ] **Step 6: 运行 Compose 解析、镜像构建和容器健康验证**

Run:

```powershell
docker compose config --quiet
docker compose build --pull web
docker compose up -d postgres redis
docker compose run --rm migrate
docker compose up -d web worker nginx cloudflared
docker compose ps
```

Expected: 所有服务最终为 healthy/completed；PostgreSQL、Redis、Web 无宿主机端口；
cloudflared 日志出现一个 `https://*.trycloudflare.com` 地址。

- [ ] **Step 7: 运行容器内冒烟测试**

Run:

```powershell
docker compose exec web python -m compileall -q app
docker compose exec web python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/ready').status)"
docker compose exec worker python -c "from app.config import Settings; print(Settings.from_env().production_mode)"
```

Expected: compileall 退出码 0，readiness 为 200，Worker 输出 `True`。

- [ ] **Step 8: 提交容器拓扑**

```bash
git add Dockerfile .dockerignore docker-compose.yml docker-compose.dev.yml deploy .env.example tests/test_deployment_configuration.py
git commit -m "feat: add production deployment topology"
```

---

### Task 5: 腾讯云发布、数据导入、备份恢复和外网验收

**Files:**
- Create: `scripts/backup_postgres.ps1`
- Create: `scripts/restore_postgres.ps1`
- Create: `scripts/deploy_lighthouse.ps1`
- Create: `scripts/production_smoke.py`
- Create: `docs/deployment/tencent-lighthouse.md`
- Modify: `VERIFICATION.md`

**Interfaces:**
- Consumes: 完整 Compose 拓扑和 SQLite 导入工具
- Produces: `/opt/qingshu/releases/<git-sha>` 不可变发布目录
- Produces: `/opt/qingshu/current` 当前版本链接
- Produces: `/opt/qingshu/.env` 权限 600
- Produces: `/opt/qingshu/backups/*.dump`
- Produces: `scripts/production_smoke.py --base-url <https-url>`

- [ ] **Step 1: 编写幂等服务器准备与发布脚本**

发布脚本只执行以下白名单动作：

1. 通过 SSH 检查 Ubuntu、磁盘和内存。
2. 安装或验证 Docker Engine 与 Compose plugin。
3. 创建 `/opt/qingshu/releases`、`/opt/qingshu/backups` 和受限 `.env`。
4. 上传 `git archive` 生成的当前提交源包，不上传工作区未提交文件。
5. 在新 release 目录构建镜像并执行迁移。
6. 导入 SQLite 前复制源文件到带 SHA-256 的备份名。
7. 验证通过后原子切换 `/opt/qingshu/current`。
8. 启动服务并输出 Quick Tunnel URL。

脚本遇到迁移、导入或 readiness 失败必须停止，不切换 current。

- [ ] **Step 2: 编写备份和实际恢复脚本**

备份使用：

```powershell
docker compose exec -T postgres pg_dump -Fc -U $env:POSTGRES_USER $env:POSTGRES_DB
```

恢复验收必须创建临时数据库 `qingshu_restore_check`，执行 `pg_restore`，
校验 migration head、核心表行数和外键后删除该临时数据库；不得覆盖当前生产库。

- [ ] **Step 3: 准备服务器密钥文件**

从本地 `.env` 只抽取设计文档中的允许变量名，生成服务器端 `/opt/qingshu/.env`，
设置 `chmod 600`。命令输出只显示变量名，不显示值。部署前确认：

```text
PRODUCTION_MODE=true
SESSION_COOKIE_SECURE=true
DATABASE_URL=postgresql://...
REDIS_URL=redis://redis:6379/0
BACKGROUND_JOBS_ENABLED=true
LOCAL_DATA_REFRESH_ENABLED=false
RESEARCH_WORKER_CONCURRENCY=2
RESEARCH_MAX_CONCURRENT_PER_USER=2
```

- [ ] **Step 4: 发布到 `119.91.57.57`**

Run:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/deploy_lighthouse.ps1 `
  -HostName 119.91.57.57 `
  -ReleaseSha (git rev-parse HEAD)
```

Expected: 脚本打印 release SHA、全部服务状态、migration head、数据导入审计结果和
`https://*.trycloudflare.com`，不打印任何密钥。

- [ ] **Step 5: 执行 HTTPS 和业务链路冒烟**

Run:

```powershell
python scripts/production_smoke.py --base-url $env:QINGSHU_PUBLIC_URL
```

脚本依次验证：

- `/health` 200、`/ready` 200。
- `/demo` 200，无 HTTP 混合内容资源。
- 登录/会话 Cookie 含 `Secure`、`HttpOnly` 和预期 `SameSite`。
- A 股搜索、个股评分、今日观察、关注、复盘和研究工作台接口返回有效契约。
- 提交研究任务的 HTTP 响应在 2 秒内返回持久化任务 ID。
- Worker 完成任务，重启 Web 后仍可查询相同结果。
- queued 取消、running 协作式取消、可重试错误有限退避和旧消息不重复执行。
- 响应包含 request ID；数据响应包含供应商、市场时间、抓取时间和数据截止时间。

- [ ] **Step 6: 执行备份恢复和端口检查**

Run:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/backup_postgres.ps1 -HostName 119.91.57.57
powershell -ExecutionPolicy Bypass -File scripts/restore_postgres.ps1 -HostName 119.91.57.57 -VerifyOnly
ssh 119.91.57.57 "sudo ss -lntup"
```

Expected: 备份文件非空；临时恢复库审计通过；公网监听列表不包含 5432、6379 和 8000。

- [ ] **Step 7: 运行发布前完整验证**

Run:

```powershell
python -m pip install -e ".[dev]"
python -m compileall -q app scripts
python -m pytest -q
docker compose config --quiet
docker compose build web
git diff --check
```

Expected: 所有命令退出码 0。任何失败都必须保留真实输出、定位并修复，禁止跳过。

- [ ] **Step 8: 更新验证记录并提交部署工具**

`VERIFICATION.md` 记录命令、UTC/北京时间、退出码、Quick Tunnel URL、
迁移 head、备份恢复结果、失败和警告；不记录密钥。

```bash
git add scripts/backup_postgres.ps1 scripts/restore_postgres.ps1 scripts/deploy_lighthouse.ps1 scripts/production_smoke.py docs/deployment/tencent-lighthouse.md VERIFICATION.md
git commit -m "ops: deploy qingshu to Tencent Lighthouse"
```

---

## 最终人工验收

- 在无登录、已登录和会话过期状态分别打开 HTTPS 地址。
- 在 1440×900 和 390×844 检查首页、个股评分、今日观察、我的关注、复盘中心和 AI 工作台。
- 搜索至少三只不同交易所 A 股，确认停牌/非交易日读取最近已发布快照且时间标识一致。
- 提交两个不同股票研究任务并并发运行，确认 Web 不被长任务阻塞。
- 重启 Web、Worker、Redis 后分别检查任务、结果、租约恢复和页面数据。
- 检查容器日志能用 request ID 串联 Web、任务、供应商和 Worker，不包含 Token、密码或完整 Cookie。
- 记录 Quick Tunnel URL 变化属于已知限制；正式域名与备案完成前不对外宣称稳定生产入口。
