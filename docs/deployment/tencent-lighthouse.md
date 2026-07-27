# 腾讯云 Lighthouse 部署与恢复手册

适用拓扑：PostgreSQL 16.4、Redis 7.4、Web、Worker、Nginx、Cloudflare
Quick Tunnel。PostgreSQL、Redis、Web 和 Nginx 均不发布主机端口；公网只通过
Cloudflare 临时 HTTPS 地址进入。

## 发布前提

- 服务器为 Ubuntu，具备 Docker Engine 与 Compose plugin。
- 本机 SSH 公钥已以最小权限加入服务器账号。
- 本机 `.env` 至少包含有效的 `TUSHARE_TOKEN`；研究模型和搜索能力按需配置
  `LLM_GATEWAY_API_KEY`、`TAVILY_API_KEY`。
- `.env` 不进入 Git、镜像或发布归档。
- 工作区改动必须先提交。部署脚本只发布指定 commit 的 `git archive`。

## 发布

```powershell
$sha = (git rev-parse HEAD).Trim()
powershell -ExecutionPolicy Bypass -File scripts/deploy_lighthouse.ps1 `
  -HostName 119.91.57.57 `
  -SshUser ubuntu `
  -ReleaseSha $sha
```

脚本执行以下受限动作：

1. 检查 Ubuntu、磁盘、内存、Docker 与 Compose。
2. 创建 `/opt/qingshu/releases/<sha>`、`backups` 和权限为 600 的 `.env`。
3. 上传 commit 归档与只读 SQLite 数据源。
4. 构建以短 SHA 标记的应用镜像。
5. 启动 PostgreSQL/Redis、执行迁移、幂等导入 SQLite。
6. 启动 Web/Worker/Nginx/cloudflared，等待 `/ready`。
7. 仅在 readiness 通过后原子切换 `/opt/qingshu/current`。

部署失败时不会切换 `current`。新 release 可以保留用于排错，不能直接覆盖上一
release。

## 验收

从 cloudflared 日志取得临时 HTTPS 地址后：

```powershell
python scripts/production_smoke.py --base-url https://example.trycloudflare.com
```

该脚本只读检查 `/health`、`/ready`、`/demo`、A 股搜索、宁德时代评分卡和今日
观察数据日期。它不会创建用户、研究任务或交易记录。

服务器侧：

```bash
cd /opt/qingshu/current
docker compose ps
docker compose exec -T web python -m compileall -q app
docker compose exec -T worker python -c \
  "from app.config import Settings; print(Settings.from_env().production_mode)"
sudo ss -lntup
```

监听端口中不得出现公网 `5432`、`6379`、`8000` 或 `8080`。Quick Tunnel 地址
可能在 cloudflared 重启后变化，不能视为稳定正式域名。

## 备份与恢复演练

```powershell
powershell -ExecutionPolicy Bypass -File scripts/backup_postgres.ps1 `
  -HostName 119.91.57.57

powershell -ExecutionPolicy Bypass -File scripts/restore_postgres.ps1 `
  -HostName 119.91.57.57 `
  -VerifyOnly
```

备份生成 PostgreSQL custom-format dump 和 SHA-256 文件。恢复脚本只创建
`qingshu_restore_check_<UTC>` 临时库，验证迁移 head 和核心表行数后删除临时
库；绝不覆盖生产库。

## 回滚

1. 找到上一条已验证 release：
   `ls -1 /opt/qingshu/releases`。
2. 确认上一 release 的 Compose 文件仍兼容当前数据库迁移。
3. 将 `/opt/qingshu/current` 链接切回上一 release。
4. 在该目录执行 `docker compose up -d web worker nginx cloudflared`。
5. 重新执行 `/ready` 和 `production_smoke.py`。

数据库迁移采用前向兼容扩展，本轮没有删除字段。若未来出现不可逆迁移，应优先
前向修复，不得直接用旧 dump 覆盖在线数据库。

## 密钥与日志

- `/opt/qingshu/.env` 权限固定为 600，命令输出不得打印变量值。
- 日志中不得记录数据库密码、API key、session cookie 或完整持仓。
- Quick Tunnel 仅适合当前无域名阶段的验收。正式开放前应迁移到命名 tunnel、
  固定域名、访问策略和腾讯云安全组白名单。
