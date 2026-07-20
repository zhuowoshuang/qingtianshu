# 清数智算｜同学本地运行版

这是一份无 Git 历史、无构建缓存、无真实 API 密钥的本地运行包，只面向 A 股研究。

## 运行环境

- Windows 10/11
- Python 3.10 至 3.12
- Node.js 18 或 20
- 建议预留 3GB 磁盘空间安装依赖

## 第一次运行

1. 双击 `1-安装依赖.bat`，等待 Python 和前端依赖安装完成。
2. 双击 `2-启动清数智算.bat`。
3. 浏览器访问 <http://127.0.0.1:4101/login>。
4. 本地学习账号：`analyst`，密码：`Analyst123`。

以后再次使用，只需要运行 `2-启动清数智算.bat`。

## 服务地址

- 前端：<http://127.0.0.1:4101>
- 后端接口文档：<http://127.0.0.1:8001/docs>
- 后端健康检查：<http://127.0.0.1:8001/api/health>

## 数据说明

- `backend/stock_agent.db` 是打包时生成的 SQLite 一致性快照。
- 股票范围为 A 股，候选和评分数据主要截止到 2026-07-15。
- 部分驾驶舱行情、估值域的日期可能早于 7 月 15 日，页面会分别显示截止日期。
- 不得用默认值或手工数字补齐缺失行情；需要更新时，应配置合法数据源后运行数据同步。
- 所有结果仅供学习研究，不构成投资建议，不自动交易。

## 可选验证

后端：

```powershell
cd backend
.venv\Scripts\python -m alembic current
.venv\Scripts\python -m pytest -q
```

前端：

```powershell
cd frontend
npm run typecheck
npm test -- --run
npm run build
```

## 注意事项

- 运行包不包含 `.git`，无法查看原仓库提交历史。
- 不包含 `node_modules`、Python虚拟环境、Next.js构建目录、测试截图、日志和数据库备份。
- `backend/.env` 只包含本地开发配置，不含Tushare、iFinD等密钥。
- 本地版使用SQLite，适合单机阅读和功能体验；多人上线必须改用PostgreSQL、Redis和独立任务进程。
