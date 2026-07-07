# 清数智算主项目现状交接报告

> 生成时间：2026-07-07 | 模式：只读，未修改任何代码或数据
> 用途：发给 ChatGPT 判断后续如何迁移 qszs-akshare-lab 的核心池真实数据

---

## 1. 项目路径与身份确认

| 检查项 | 结果 | 证据 |
|---|---|---|
| 项目名称 | **清数智算** | [backend/app/core/config.py](backend/app/core/config.py): `APP_NAME: str = "清数智算"` |
| 前端 dashboard | ✅ | [frontend/src/app/dashboard/page.tsx](frontend/src/app/dashboard/page.tsx) |
| 前端 stocks 列表 | ✅ | [frontend/src/app/stocks/page.tsx](frontend/src/app/stocks/page.tsx) |
| 前端 个股详情 | ✅ | [frontend/src/app/stocks/[symbol]/page.tsx](frontend/src/app/stocks/[symbol]/page.tsx) |
| 前端 pools | ✅ | [frontend/src/app/pools/page.tsx](frontend/src/app/pools/page.tsx) |
| 前端 signals | ✅ | [frontend/src/app/signals/page.tsx](frontend/src/app/signals/page.tsx) |
| 前端 reports | ✅ | [frontend/src/app/reports/page.tsx](frontend/src/app/reports/page.tsx) |
| 前端 backtest | ✅ | [frontend/src/app/backtest/page.tsx](frontend/src/app/backtest/page.tsx) |
| 前端 free-stocks | ✅ | [frontend/src/app/free-stocks/page.tsx](frontend/src/app/free-stocks/page.tsx) |
| 前端 admin | ✅ | [frontend/src/app/admin/page.tsx](frontend/src/app/admin/page.tsx) |
| 数据库 SQLite | ✅ | [backend/stock_agent.db](backend/stock_agent.db) (414 MB) |
| 后端 API | ✅ | FastAPI routes in [backend/app/api/](backend/app/api/) (13个路由模块) |
| 品牌 logo | ✅ | [frontend/public/brand/](frontend/public/brand/) (qingshu-*.png) |
| HTML title | ✅ | `<title>清数智算 - 智能投研工作台</title>` |

**结论：当前目录确认为清数智算主项目。**

---

## 2. Git 状态

| 项目 | 值 |
|---|---|
| 当前分支 | `main` |
| 最新 commit | `3fd72ef` |
| 最新 commit message | `M11 投资人演示版发布` |
| 未提交文件 | ~100+ 个（含新增、修改、删除） |
| 未跟踪文件 | ~20 个（docs/, backend/reports/, backend/scripts/, frontend/components/ 等） |

完整 `git status --short` 输出约 120 行，主要是前期审计和 P0 架构修复工作留下的修改。

---

## 3. 技术栈

| 层级 | 技术/框架 | 证据文件 |
|---|---|---|
| 前端框架 | Next.js 14.2.5 (App Router) + TypeScript 5 | [frontend/package.json](frontend/package.json) |
| 前端图表 | lightweight-charts 5.2, recharts 2.12 | [frontend/package.json](frontend/package.json) |
| 前端 CSS | Tailwind CSS 3.4 | [frontend/tailwind.config.ts](frontend/tailwind.config.ts) |
| 后端框架 | FastAPI (Python) | [backend/requirements.txt](backend/requirements.txt) |
| ORM | SQLAlchemy 2.0 + Alembic | [backend/app/db/](backend/app/db/) |
| 数据库 | SQLite (默认), 支持 PostgreSQL/MySQL | [backend/app/db/session.py](backend/app/db/session.py) |
| 缓存 | Redis (可选) + 内存 dict 降级 | [backend/app/core/redis.py](backend/app/core/redis.py) |
| 任务调度 | APScheduler (进程内) | [backend/app/jobs/scheduler.py](backend/app/jobs/scheduler.py) |
| AI 模型 | DeepSeek Chat API (`deepseek-chat`) | [backend/app/services/ai_service.py](backend/app/services/ai_service.py) |
| 数据源 (主力) | Tushare 代理 / iFinD MCP / BaoStock | [backend/app/services/data_provider/](backend/app/services/data_provider/) |
| 数据源 (旧层) | 东方财富 / Yahoo Finance / 雪球 (已标记 DEPRECATED) | [backend/app/data_providers/](backend/app/data_providers/) |
| 文件缓存 | JSON 文件缓存 (`stock_cache.py`) | [backend/app/services/cache/stock_cache.py](backend/app/services/cache/stock_cache.py) |
| 构建工具 | Next.js build (`next build`) | [frontend/package.json](frontend/package.json) |
| 测试工具 | pytest | [backend/requirements-dev.txt](backend/requirements-dev.txt) |
| CI | GitHub Actions | [.github/workflows/ci.yml](.github/workflows/ci.yml) |

---

## 4. 目录结构

```
融资衔 - 副本/                      ← 主项目根目录
├── frontend/                       ← Next.js 前端
│   └── src/
│       ├── app/                    ← 14 个页面路由
│       │   ├── dashboard/          ← 投研驾驶舱
│       │   ├── stocks/[symbol]/    ← 个股详情
│       │   ├── pools/              ← 策略观察池
│       │   ├── signals/            ← 信号中心
│       │   ├── reports/            ← 报告中心
│       │   ├── backtest/           ← 回测中心
│       │   ├── free-stocks/        ← 数据中心(调试用)
│       │   ├── admin/              ← 管理后台
│       │   ├── settings/           ← 系统设置
│       │   ├── profile/            ← 个人中心
│       │   └── login/              ← 登录
│       ├── components/             ← 35 个共享组件
│       │   ├── charts/             ← K线图组件(4个)
│       │   ├── dashboard/          ← 驾驶舱面板(7个)
│       │   ├── layout/             ← PageShell 布局
│       │   ├── stocks/             ← 股票指标卡片
│       │   └── ui/                 ← 通用UI(12个)
│       ├── lib/                    ← 工具库(api, auth, i18n, 格式化)
│       ├── services/               ← 前端数据源适配
│       └── types/                  ← TypeScript 类型定义
├── backend/                        ← FastAPI 后端
│   └── app/
│       ├── api/                    ← 13 个 API 路由模块
│       ├── models/                 ← SQLAlchemy 数据模型(17表)
│       ├── services/               ← 40+ 个业务服务
│       │   ├── data_provider/      ← [新] 结构化数据层
│       │   ├── report/             ← 报告生成
│       │   └── cache/              ← 文件缓存
│       ├── data_providers/         ← [旧/DEPRECATED] 数据源层
│       ├── core/                   ← 配置/Redis/常量
│       ├── db/                     ← 数据库会话/base
│       ├── commands/               ← CLI 运维命令
│       └── jobs/                   ← APScheduler 定时任务
├── docs/                           ← 20+ 篇设计/审计文档
├── scripts/                        ← 启动脚本
├── _notes/                         ← [本报告] 交接文档
├── infra/                          ← SQL 初始化脚本
└── third_party/                    ← 第三方迁移包
```

---

## 5. 页面与路由审计

| 页面/功能 | 路由 | 文件路径 | 当前展示内容 | 数据来源 | 是否涉及未验证能力 | 风险等级 |
|---|---|---|---|---|---|---|
| 投研驾驶舱 | `/dashboard` | [dashboard/page.tsx](frontend/src/app/dashboard/page.tsx) | 策略总结、信号卡、优先关注、行业情绪、短线排行、样本观察 | `/api/dashboard/cockpit` (本地DB聚合) | 策略总结100%前端模板推导；短线排行全空 | **高** |
| 股票库 | `/stocks` | [stocks/page.tsx](frontend/src/app/stocks/page.tsx) | 搜索/筛选、评分、评级、风险标签、展开详情(PE/PB/ROE/EPS) | `/api/stocks` (DB) | 评分 91% 演示；展开详情有PE/PB/ROE但市值缺失 | **高** |
| 个股详情 | `/stocks/[symbol]` | [stocks/[symbol]/page.tsx](frontend/src/app/stocks/[symbol]/page.tsx) | K线图、行情指标卡、数据状态横幅、AI分析状态 | `/api/free-stocks/stock/{code}` (新数据层) | AI分析需配置Key；演示评分可能有误导 | **高** |
| 策略观察池 | `/pools` | [pools/page.tsx](frontend/src/app/pools/page.tsx) | 4方案策略池：进攻/均衡/保守/成长，股票列表含观察分 | `/api/strategy-pools` (DB+简化评分) | 池内数据混合真实评分和公开降级源 | **中** |
| 信号中心 | `/signals` | [signals/page.tsx](frontend/src/app/signals/page.tsx) | 正式信号/风险观察/演示信号三区，市场筛选 | `/api/signals` (DB) | 正式信号67条 vs 演示337条 | **中** |
| 报告中心 | `/reports` | [reports/page.tsx](frontend/src/app/reports/page.tsx) | 搜索股票→选研报风格→生成→PDF/PNG下载 | `/api/reports/generate` (本地计算+模板) | 报告内容可能基于演示评分 | **高** |
| 回测中心 | `/backtest` | [backtest/page.tsx](frontend/src/app/backtest/page.tsx) | 选股票/策略/日期→运行回测→结果曲线 | `/api/backtest/run` (本地DB行情) | 回测引擎真实可用，但需30+条行情 | **中** |
| 数据中心 | `/free-stocks` | [free-stocks/page.tsx](frontend/src/app/free-stocks/page.tsx) | 数据源状态、自选股、周涨幅榜 | `/api/free-stocks/*` (新数据层) | 调试页面，接口稳定但覆盖面有限 | **低** |
| 管理后台 | `/admin` | [admin/page.tsx](frontend/src/app/admin/page.tsx) | 系统状态、数据覆盖、用户管理、API配置、表浏览/编辑 | `/api/admin/*` | 默认密码风险(已修复) | **中** |

**重点判断：**

| 能力 | 是否存在 | 是否有真实数据支撑 |
|---|---|---|
| AI 观点 | ⚠️ 有入口但需配置 | ❌ DeepSeek Key未配置→静默返回空 |
| 买入/卖出建议 | ❌ 已禁用 | 评级改为"高关注观察/风险升高" |
| 目标价 | ❌ 存在但隐藏 | 数据库有字段但前端不展示 |
| 仓位建议 | ❌ 存在但隐藏 | 数据库有字段但前端不展示 |
| 自动信号 | ✅ 存在 | 67条真实信号(但全为SELL/DATA_INSUFFICIENT) |
| 回测收益 | ⚠️ 引擎可用 | 真实行情数据支撑，但样本有限 |
| 财务分析 | ⚠️ 部分 | 555条财务记录(7%覆盖)，ROE双格式混存 |
| 新闻分析 | ❌ 不存在 | company_news_service无真实数据源 |
| 公告分析 | ❌ 不存在 | 未接入公告数据 |
| 研报总结 | ✅ 存在 | 310条真实机构研报(东方财富来源) |
| 港股PB分析 | ❌ 不存在 | 港股PE/PB数据基本缺失 |
| 全市场覆盖表达 | ⚠️ 存在 | 8390只股票入库但评分仅覆盖767只 |
| "实时行情"表述 | ❌ 不存在 | 日线级别，前端标注"非实时" |
| "券商级数据"表述 | ❌ 不存在 | 前端有合规免责 |

---

## 6. 后端 API 审计

| 方法 | API路径 | 文件路径 | 当前职责 | 数据来源 | mock/demo风险 |
|---|---|---|---|---|---|
| GET | `/api/dashboard/cockpit` | [dashboard.py](backend/app/api/dashboard.py) | 驾驶舱聚合数据 | 本地DB(评分/信号/行情) | ⚠️ 信号67条真实+337条demo |
| GET | `/api/stocks` | [stocks.py](backend/app/api/stocks.py) | 股票库列表(分页/筛选) | 本地DB(JOIN评分+信号+行情) | ⚠️ 700条demo评分 |
| GET | `/api/stocks/{symbol}` | [stocks.py](backend/app/api/stocks.py) | 个股详情(行情+财务+评分+信号+研报) | 本地DB 5表JOIN | ⚠️ 评分可能是demo |
| GET | `/api/stocks/search` | [stocks.py](backend/app/api/stocks.py) | 股票搜索(DB→预置池→东方财富API) | 三级降级搜索 | ⚠️ 东方财富API可能不可用 |
| GET | `/api/signals` | [signals.py](backend/app/api/signals.py) | 信号列表(含demo筛选) | 本地DB(trade_signals) | ⚠️ 337条demo信号 |
| GET | `/api/pools` | [pools.py](backend/app/api/pools.py) | 8类股票池(质量/低估/趋势/风险/稳健/进取/保守/波动) | 本地DB(评分筛选+排序) | ⚠️ 池内可能有demo评分 |
| GET | `/api/strategy-pools` | [strategy_pool.py](backend/app/api/strategy_pool.py) | 4方案策略池 | DB真实评分+公开降级源混合 | ⚠️ 混合来源 |
| POST | `/api/reports/generate` | [reports.py](backend/app/api/reports.py) | 生成个股/日度/风格报告 | 本地DB+AI(DeepSeek可选) | ⚠️ 报告可能基于demo评分 |
| POST | `/api/backtest/run` | [backtest.py](backend/app/api/backtest.py) | 运行回测 | 本地DB历史行情 | ✅ 仅依赖真实行情 |
| GET | `/api/free-stocks/stock/{code}` | [free_stocks.py](backend/app/api/free_stocks.py) | 数据中心个股详情(新数据层) | provider_router(Tushare→iFinD→BaoStock) | ⚠️ 评分是simplified_score(快照分) |
| GET | `/api/free-stocks/data-source/status` | [free_stocks.py](backend/app/api/free_stocks.py) | 数据源健康状态 | provider_router | ✅ 真实连接检测 |
| GET | `/api/free-stocks/library` | [free_stocks.py](backend/app/api/free_stocks.py) | 候选池股票库 | 预置15只候选股 | ⚠️ 仅15只，非全市场 |
| GET | `/api/admin/stats` | [admin.py](backend/app/api/admin.py) | 系统统计(表行数/评分分布/数据模式) | 本地DB COUNT | ✅ 真实统计 |
| GET | `/api/health` | [main.py](backend/app/main.py) | 健康检查(DB+Redis) | DB+Redis连通性 | ✅ 真实检测 |

---

## 7. 数据库表结构与行数

| 表名 | 行数 | 主键 | 关键字段 | demo/mock风险 | 说明 |
|---|---|---|---|---|---|
| `stocks` | 8,390 | id | symbol, name, market, exchange, industry, sector | 无 | 真实股票列表(东财同步) |
| `daily_prices` | 231,486 | id | stock_id, trade_date, open/high/low/close, volume, turnover, pe, pb, market_cap, dividend_yield, turnover_rate | 无(行情) | ⚠️ market_cap/dividend_yield全为NULL |
| `financial_metrics` | 555 | id | stock_id, report_period, revenue, net_profit, roe, eps, gross_margin, debt_ratio | ⚠️ 双格式混存 | ROE单位不一致(中文%/Q格式小数) |
| `stock_scores` | 767 | id | stock_id, score_date, total_score, quality/valuation/growth/trend/risk_score, rating, score_source | **700条demo** | 仅67条real_calculated |
| `trade_signals` | 404 | id | stock_id, signal_date, signal_type, signal_strength, suggested_position, entry_price, target_price, stop_loss, signal_source | **337条demo** | 仅67条real_calculated |
| `technical_indicators` | 522 | id | stock_id, trade_date, ma20/ma60/ma120, macd, rsi14 | 无 | 真实技术指标计算 |
| `valuation_snapshots` | 1,863 | id | symbol, trade_date, pe_ttm, pb_mrq, ps_ttm, market_cap, source, provider, confidence | ⚠️ market_cap NULL | 主要来自baostock(置信度0.8) |
| `research_reports` | 310 | id | info_code, title, stock_code, stock_name, org_name, rating, publish_date, researcher | 无 | 真实机构研报(东财来源) |
| `stock_industry_snapshots` | 5,532 | id | symbol, industry, industry_code, source, provider | 无 | 申万/东财行业快照 |
| `reports` | 12 | id | report_date, report_type, title, summary, content_markdown, content_json | ⚠️ 可能基于demo | 用户生成的研究报告 |
| `backtest_tasks` | 34 | id | user_id, stock_code, market, strategy, start_date, end_date, result_json | 无 | 用户回测历史 |
| `market_index_snapshots` | 84 | id | index_code, index_name, trade_date, close, open, change_pct | 无 | 指数行情快照 |
| `api_configs` | 3 | id | provider, display_name, api_key(加密), base_url | 无 | DeepSeek/Tushare/iFinD API配置 |
| `users` | 19 | id | username, password_hash, display_name, role | 无 | 用户账户 |
| `operation_logs` | 709 | id | user_id, action, target_type, status | 无 | 操作审计日志 |
| `api_call_logs` | 231 | id | user_id, provider, endpoint, status_code, duration_ms | 无 | API调用日志 |
| `market_breadth_snapshots` | 0 | id | — | — | 空表(涨跌家数快照) |
| `shareholder_structures` | 0 | id | — | — | 空表(股东结构) |
| `stock_status_history` | 0 | id | — | — | 空表(股票状态变更) |
| `portfolio_positions` | 0 | id | — | — | 空表(组合持仓) |
| `portfolios` | 0 | id | — | — | 空表(投资组合) |

---

## 8. 字段口径审计

| 数据对象 | 主项目字段 | 类型 | 示例值 | 说明 |
|---|---|---|---|---|
| A股代码 | `stocks.symbol` | VARCHAR | `600519` | **6位数字，无前缀无后缀** |
| 港股代码 | `stocks.symbol` | VARCHAR | `00700` | **5位数字，无前缀无后缀** |
| 市场 | `stocks.market` | VARCHAR | `A_SHARE` / `HK` | A_SHARE和HK两个值 |
| 交易所 | `stocks.exchange` | VARCHAR | `SH` / `SZ` / `HK` | 上交所/深交所/港交所 |
| 股票名称 | `stocks.name` | VARCHAR | `贵州茅台` | ⚠️ 数据库console显示乱码(GBK/UTF-8问题)，ORM正常 |
| 收盘价 | `daily_prices.close` | FLOAT | `1194.45` | 元 |
| 开盘价 | `daily_prices.open` | FLOAT | `1205.24` | 元 |
| 最高价 | `daily_prices.high` | FLOAT | — | 元 |
| 最低价 | `daily_prices.low` | FLOAT | — | 元 |
| 交易日期 | `daily_prices.trade_date` | DATE | `2026-07-03` | ISO格式 |
| 市盈率 | `daily_prices.pe` | FLOAT | `18.05` | **倍数**（如18.05倍PE） |
| 市净率 | `daily_prices.pb` | FLOAT | `5.51` | **倍数**（如5.51倍PB） |
| 总市值 | `daily_prices.market_cap` | FLOAT | **NULL** | ⚠️ 全为NULL |
| 股息率 | `daily_prices.dividend_yield` | FLOAT | **NULL** | ⚠️ 全为NULL |
| 成交量 | `daily_prices.volume` | FLOAT | `3426755.0` | **股**（3,426,755股≈3.4万手） |
| 成交额 | `daily_prices.turnover` | FLOAT | **NULL** | ⚠️ 全为NULL |
| 换手率 | `daily_prices.turnover_rate` | FLOAT | `0.2741` | **百分比**（0.27%） |
| ROE | `financial_metrics.roe` | FLOAT | `10.57` 或 `0.105687` | ⚠️ **双格式：百分比 vs 小数** |
| EPS | `financial_metrics.eps` | FLOAT | `21.76` | 元/股 |
| 营收 | `financial_metrics.revenue` | FLOAT | `547.03` | **亿**（元？）UNIT_UNCONFIRMED |
| 净利润 | `financial_metrics.net_profit` | FLOAT | `272.43` | **亿**（元？）UNIT_UNCONFIRMED |
| 报告期 | `financial_metrics.report_period` | VARCHAR | `2026一季报` / `2026Q1` | ⚠️ 双格式混存 |
| 评分 | `stock_scores.total_score` | FLOAT | `42.0` | 0-100分 |
| 评级 | `stock_scores.rating` | VARCHAR | `SELL` / `BUY` / `WATCH` | ⚠️ 所有真实评分显示SELL(阈值设置问题) |
| 评分来源 | `stock_scores.score_source` | VARCHAR | `real_calculated` / `quick_seed_demo` | 区分真实/演示 |
| 信号类型 | `trade_signals.signal_type` | VARCHAR | `SELL` / `DATA_INSUFFICIENT` | ⚠️ 大部分SELL |
| 信号来源 | `trade_signals.signal_source` | VARCHAR | `real_calculated` / `quick_seed_demo` | 67真/337演示 |
| PE(TTM) | `valuation_snapshots.pe_ttm` | FLOAT | `7.17` | 倍数 |
| PB(MRQ) | `valuation_snapshots.pb_mrq` | FLOAT | `0.98` | 倍数 |

**关键判断**：
- `market_cap` 和 `dividend_yield` 在 `daily_prices` 表和 `valuation_snapshots` 中**全部为 NULL**
- `turnover`（成交额）在 `daily_prices` 中**全部为 NULL**
- `volume` 单位是**股**（不是手），3,426,755 股 = 34,267 手
- 市值/净利润/revenue 的**单位未确认**（可能是亿、万元或元）

---

## 9. Demo / Mock 污染审计

| 关键词 | 文件/表 | 位置 | 是否生产路径 | 风险 | 说明 |
|---|---|---|---|---|---|
| `quick_seed_demo` | `stock_scores` 表 | score_source 字段 | ✅ 生产DB | **高** | 700条演示评分，占总评分的91% |
| `quick_seed_demo` | `trade_signals` 表 | signal_source 字段 | ✅ 生产DB | **高** | 337条演示信号，占83% |
| `MockProvider` | [data_providers/mock_provider.py](backend/app/data_providers/mock_provider.py) | 类定义 | ✅ 生产代码 | **中** | 15只股票假数据，MOCK_DATA=true时启用 |
| `MOCK_DATA` | [main.py](backend/app/main.py#L141) | 环境变量检查 | ✅ 启动路径 | **中** | 默认false(已修复)，但仍可通过环境变量启用 |
| `DEMO_SCORE_SOURCE` | [data_credibility.py](backend/app/services/data_credibility.py) | 常量定义 | ✅ 生产代码 | **低** | 用于标记和过滤演示数据(正常功能) |
| `quick_seed_scores.py` | [quick_seed_scores.py](backend/quick_seed_scores.py) | 脚本 | ⚠️ 运维工具 | **高** | 可批量写入演示评分，有`--demo`显式确认 |
| `STRATEGY_COPY_MAP` | [PriorityStocksPanel.tsx](frontend/src/components/dashboard/PriorityStocksPanel.tsx) | 前端硬编码文案 | ✅ 生产UI | **中** | 603173/601899等指定股票有写死的观察理由 |
| `deriveMarketView` | [TodayStrategySummary.tsx](frontend/src/components/dashboard/TodayStrategySummary.tsx) | 前端模板推导 | ✅ 生产UI | **中** | 策略总结100%前端推导，非AI生成 |
| `衍生文案` | [TodaySignalsPanel.tsx](frontend/src/components/dashboard/TodaySignalsPanel.tsx) | SIGNAL_COPY_MAP | ✅ 生产UI | **低** | 信号观察理由fallback文案(标注为fallback) |

---

## 10. 当前可承接迁移内容

| 迁移内容 | 主项目是否已有承接位置 | 是否需要新表 | 是否需要API Adapter | 风险 |
|---|---|---|---|---|
| readiness badge | ✅ `data_readiness` / `readiness_label` (stocks API) | 否 | 否 | 低 |
| snapshot | ✅ `valuation_snapshots` 表(已有1863条) | 否 | 否 | 低 |
| kline | ✅ `daily_prices` 表(已有231K条) | 否 | 否 | 极低 |
| valuation (PE/PB/PS) | ✅ `daily_prices.pe/pb` + `valuation_snapshots.pe_ttm/pb_mrq` | 否 | 否 | ⚠️ market_cap字段全NULL |
| data_quality | ✅ `data_coverage.py` 已有coverage分析 | 否 | 否 | 低 |
| provider_stats | ✅ `data_source_runs` 表(已有9条) | 否 | 否 | 低 |
| 非AI数据摘要报告 | ✅ `reports` 表(已有12条) | 否 | 否 | ⚠️ 需确认不混入demo评分 |
| missing_fields | ✅ stocks API已返回`missing_fields`列表 | 否 | 否 | 低 |
| missing_reasons | ✅ stocks API已返回`blocking_reasons` | 否 | 否 | 低 |
| **市值字段(market_cap)** | ❌ `daily_prices.market_cap` 全NULL | 可能需补 | 可能需Adapter | **高** |
| **股息率(dividend_yield)** | ❌ `daily_prices.dividend_yield` 全NULL | 可能需补 | 可能需Adapter | **高** |
| **成交额(turnover)** | ❌ `daily_prices.turnover` 全NULL | 可能需补 | 可能需Adapter | **高** |
| 行业/概念标签 | ✅ `stock_industry_snapshots`(已有5532条) | 否 | 否 | 低 |

---

## 11. 当前必须降级或隐藏的内容

| 内容/页面 | 当前是否存在 | 是否有真实数据支撑 | 建议处理 | 建议文案 |
|---|---|---|---|---|
| AI报告(未配置Key时) | ✅ 存在按钮 | ❌ 静默返回空 | **降级**：置灰按钮+提示"AI分析未配置" | "AI分析暂不可用，请在管理后台配置DeepSeek密钥" |
| 自动信号(SELL/DATA_INSUFFICIENT) | ✅ 存在 | ⚠️ 67条真实但全为SELL | **标注**：显示为"风险观察信号"而非"交易信号" | "基于当前评分口径，多数样本处于风险观察区" |
| 回测 | ✅ 可用 | ✅ 真实行情支撑 | **保留但标注** | "回测基于历史数据，不代表未来表现" |
| 财务分析(ROE/毛利率) | ✅ 存在 | ⚠️ 555条，双格式 | **修复**：标准化ROE单位后再展示 | 不需改文案，先修数据 |
| 新闻分析 | ❌ 不存在 | ❌ | 不新增 | — |
| 公告分析 | ❌ 不存在 | ❌ | 不新增 | — |
| 研报总结 | ✅ 存在 | ✅ 310条真实研报 | **保留** | 已有合规标注 |
| 港股PB分析 | ❌ 不存在 | ❌ 港股PE/PB缺失 | 不新增 | — |
| 全市场覆盖 | ⚠️ 8390只股票 | ❌ 仅767条评分(9%) | **降级**：首页标注覆盖范围 | "当前覆盖767只股票的评分(核心池67只真实评分)" |
| "实时行情" | ❌ 无此表述 | — | 保持 | — |

---

## 12. 主要风险

1. **评分数据91%是演示数据** — 700/767条stock_scores标记为`quick_seed_demo`
2. **ROE双格式混存** — 同一字段两种单位(百分比 vs 小数)，前端可能展示0.11%而非10.57%
3. **market_cap/dividend_yield/turnover全部为NULL** — 核心估值字段缺失
4. **真实信号全为SELL/DATA_INSUFFICIENT** — 五维评分引擎阈值过于保守，没有生成BUY/ADD信号
5. **两套评分系统并存** — stocks API用旧评分，free-stocks用新评分，同一只股票不同页面分值不同
6. **双重数据提供层** — 旧层(DEPRECATED)和新层共存，real_pipeline仍引用旧层
7. **AI分析静默失败** — DeepSeek Key未配置时返回空字符串，用户无感知

---

## 13. 给 ChatGPT 的关键问题

1. **qszs-akshare-lab 能否一次性补齐 market_cap、dividend_yield、turnover 三个全部为 NULL 的字段？** 这三个字段在 `daily_prices` 231,486条记录中全为NULL，在 `valuation_snapshots` 1,863条中也基本为NULL。需要确认 AKShare 的 `stock_zh_a_spot_em()` 是否稳定返回这些字段。

2. **迁移数据时的 symbol 格式是否对齐？** 主项目A股用纯6位数字(600519)，港股用纯5位数字(00700)。需要确认 lab 侧是否使用相同格式，还是需要转换(SH600519→600519)。

3. **valuation_snapshots 表是否需要迁移到 daily_prices？** 主项目有两个估值存储位置：`daily_prices` 表(231K行，pe/pb有值但market_cap为NULL)和 `valuation_snapshots` 表(1,863行，有pe_ttm/pb_mrq但market_cap也为NULL)。迁移时应写入哪个表？

4. **如何处理现有的700条demo评分？** lab 侧如果生成真实评分，是直接UPDATE覆盖现有记录，还是INSERT新记录+标记新的score_source？

5. **迁移后评分口径如何统一？** 主项目当前有两套评分引擎(`scoring.py`正式五维 vs `simplified_score.py`快照分)，lab迁移后应使用哪个评分口径写入 `stock_scores` 表？

---

*本报告只读审计，未修改任何代码或数据。所有数据来源于 2026-07-07 的数据库实际查询。*
