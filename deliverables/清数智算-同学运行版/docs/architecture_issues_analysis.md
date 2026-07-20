# 清数智算架构问题分析报告

> 分析日期：2026-07-07 | 模式：只读 | 未修改代码
>
> 本报告只分析**架构设计**层面的不合理之处，不涉及 UI 细节、数据准确性、功能缺失。

---

## 一、前端架构问题

### 1.1 Auth 模块是单体巨石

**文件**: [frontend/src/lib/auth.tsx](frontend/src/lib/auth.tsx) (231行)

**问题**: AuthProvider 在一个文件里承担了 4 种职责：

| 职责 | 代码位置 |
|------|---------|
| React Context 状态管理 | `useState<User>`, `useState<token>` |
| localStorage 持久化 | `persistAuth()`, `safeGetItem/safeSetItem` |
| API 调用（登录/注册/验证） | `fetch("/api/auth/login")`, `fetch("/api/auth/me")` |
| 错误消息映射 | `mapValidationMessage()`, `normalizeApiError()` |

**为什么不合理**:
- 修改任何一个职责都需要修改这个文件，违反单一职责原则
- `normalizeApiError()` 函数 40 行纯逻辑嵌在 auth 模块里，应该是独立的 API 错误处理层
- 登录成功后用 `window.location.href = target` 做全页跳转（line 185），**破坏了 Next.js 的 SPA 导航**，导致整页重新加载
- token 验证在 `useEffect` 里通过调用 `/api/auth/me` 完成，8 秒超时后静默失败，用户可能看到一闪而过的登录页再被踢出

**影响**: 任何 auth 相关改动都是高危操作；无法单独测试 token 刷新逻辑。

---

### 1.2 无共享状态管理，页面间数据不互通

**文件**: 每个页面独立 fetch

**模式**:
```tsx
// dashboard/page.tsx
const [data, setData] = useState<DashboardCockpitResponse | null>(null);
useEffect(() => { getDashboardCockpit().then(setData).catch(setError); }, []);

// stocks/page.tsx  
const [data, setData] = useState<StockLibraryResponse | null>(null);
useEffect(() => { getStockLibrary(params).then(...); }, [market, rating]);
```

**为什么不合理**:
- 驾驶舱和股票库需要相同的底层数据（评分、信号、行情），但各自独立请求，**数据重复加载**
- 没有数据缓存层——从股票详情页回到列表页，重新请求一次
- 页面间无法共享"这只股票我刚看过"的信息
- React Context 只用于 Auth 和 i18n，**业务数据没有任何共享机制**

**影响**: 用户在页面间导航时重复等待；同一天的数据被多次从后端拉取。

---

### 1.3 AuthGuard 承担了布局路由的职责

**文件**: [frontend/src/components/AuthGuard.tsx](frontend/src/components/AuthGuard.tsx) (70行)

**问题**: AuthGuard 不仅做鉴权，还渲染了 `<Sidebar />` + `<main>` 布局外壳。这意味着：
- 未登录时，LoginPage **不经过** Sidebar 布局——这是对的
- 但已登录时，**所有页面**渲染都经过 AuthGuard 的布局代码（line 61-68）
- 管理后台权限校验（line 39-58）也写在 AuthGuard 里

**为什么不合理**:
- 布局逻辑和鉴权逻辑耦合，无法独立修改
- Next.js 推荐用 [Route Groups + Layouts](https://nextjs.org/docs/app/building-your-application/routing/route-groups) 区分认证布局和非认证布局，这里完全没用
- 权限判断硬编码为 `user.role !== "admin"`，如果未来有"分析师""观察员"等更多角色，需要修改这个文件

**正确的做法**:
```
app/
  (auth)/           ← Route Group: 需要登录的页面
    layout.tsx      ← 含 Sidebar 的布局
    dashboard/
    stocks/
    ...
  login/
    layout.tsx      ← 不含 Sidebar 的布局
```

---

### 1.4 API 客户端是 659 行的单文件

**文件**: [frontend/src/lib/api.ts](frontend/src/lib/api.ts) (659行)

**问题**: 所有后端 API 调用（60+ 个函数）堆在一个文件里。没有按业务域拆分。

**为什么不合理**:
- 修改股票相关 API 时，需要在一个包含 admin/auth/reports/backtest 所有接口的文件里找
- 无法 tree-shake——任何一个页面 import 这个文件，都会引入全部 60+ 个函数定义
- 没有请求去重——两个组件同时调 `getDashboardCockpit()` 会发两个请求

**应该拆成**:
```
lib/api/
  client.ts         ← fetchAPI 基础封装
  dashboard.ts      ← getDashboard, getDashboardCockpit
  stocks.ts         ← getStockLibrary, getStockDetail, searchStocks
  signals.ts
  reports.ts
  backtest.ts
  admin.ts
  auth.ts
  index.ts          ← 统一 re-export
```

---

### 1.5 类型定义在一个文件里膨胀

**文件**: [frontend/src/types/index.ts](frontend/src/types/index.ts) (970+行)

**问题**: 80+ 个 interface/type 全部在一个文件。包含 DashboardData, StockDetail, BacktestResult, AdminStats, ApiConfigItem, UserQuotaItem... 所有领域的类型。

**为什么不合理**:
- 前端开发者无法快速找到"股票详情页的类型定义在哪"
- 改一个 DashboardCockpitResponse 的类型，要在一个 970 行文件中定位
- 类型之间有隐式依赖但无法表达——`DashboardData.top_signals` 里的 `TopSignal` 类型和 `SignalListResponse` 里的信号类型是否一致？看不出来

---

### 1.6 i18n 是扁平键值对，不可扩展

**文件**: [frontend/src/lib/translations/zh.ts](frontend/src/lib/translations/zh.ts) (395行)

**问题**:
- 395 个顶层平键，命名规则 `admin.stocks.title` 通过字符串模拟嵌套，实际是一个大字典
- `t()` 函数的参数插值用 `String.replace(regex)` 实现，不支持复数、性别、格式化数字/日期
- 如果未来需要支持"xx分钟前""xx天前"的动态文本，当前架构无法优雅处理
- 中英文切换时重新渲染整个组件树（因为 LanguageProvider 的 `language` state 变化触发所有消费者的 `useTranslation` 重渲染）

**影响**: 当翻译超过 500 条时会变得不可维护。应该迁移到 `next-intl` 或 `react-i18next`。

---

### 1.7 侧边栏状态用 CustomEvent + localStorage 实现

**文件**: [frontend/src/components/Sidebar.tsx](frontend/src/components/Sidebar.tsx) (line 31-51)

**问题**:
```tsx
const handler = (event: Event) => setCollapsed((event as CustomEvent).detail);
window.addEventListener("sidebar-toggle", handler);
```

手写了一个 CustomEvent 系统来同步多组件间的 sidebar collapsed 状态。而 React 本身就有 Context 可以解决这个问题。

**为什么不合理**: 在 React 应用中使用原生 DOM 事件做状态同步是反模式。用 Context 更简单，类型安全，且不需要 `as CustomEvent` 的类型断言。

---

## 二、后端架构问题

### 2.1 双重数据提供层并存

**旧层**: `app/data_providers/` — CompositeProvider → [EastMoney/Yahoo/Xueqiu] + MockProvider
**新层**: `app/services/data_provider/` — provider_router → [Tushare/iFinD/BaoStock]

**证据**:
- [data_providers/__init__.py](backend/app/data_providers/__init__.py) — 单例工厂函数
- [data_providers/composite_provider.py:1-6](backend/app/data_providers/composite_provider.py#L1) — 标注 `[DEPRECATED]`
- [services/data_provider/__init__.py](backend/app/services/data_provider/__init__.py) — `# 清数智算结构化数据层`

**为什么不合理**:
- 两个模块做同一件事（获取股票数据），但接口不同、数据类型不同、返回格式不同
- `real_pipeline.py` 和 `seed.py` 仍在使用旧层的 `get_provider()` 函数
- `free_data_source.py` 使用新层的 `provider_router`
- 新接入的开发者不知道应该用哪个
- 旧层的 MockProvider 有 15 只股票的硬编码假数据，新层完全不知道这些假数据的存在

**影响**: 维护成本翻倍；测试需要针对两层分别写；数据一致性风险。

---

### 2.2 两套评分系统并存

**旧**: `services/scoring.py` — 五维评分引擎（quality/valuation/growth/trend/risk，100 分制）
**新**: `services/data_provider/simplified_score.py` — 简化评分，直接用 provider 数据计算

**为什么不合理**:
- `stocks.py` API 用旧评分系统（`scoring.py`）
- `free_stocks.py` API 用新评分系统（`simplified_score.py`）
- 同一只股票的"评分"在不同页面**展示不同数值**
- 两套评分权重、因子、计算公式完全不同，无法比较

**影响**: 用户看到股票库里的评分是 45 分（旧系统），到个股详情页看到的是 62 分（新系统）——数据不一致。

---

### 2.3 数据库迁移靠 lifespan 里的 ALTER TABLE

**文件**: [main.py:72-121](backend/app/main.py#L72)

**问题**:
```python
# 启动时动态 ALTER TABLE
conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {ddl}"))
```

FastAPI 应用启动时跑一堆原始 SQL 的 `ALTER TABLE ADD COLUMN`。Alembic 被配置了（`alembic/env.py` 存在）但没人用。

**为什么不合理**:
- 启动时改数据库结构——如果生产环境多实例部署，多个进程同时执行 ALTER TABLE 会冲突
- 没有版本控制——不知道当前数据库是哪个 schema 版本
- 没有回滚——如果 ALTER TABLE 失败了，应用是继续启动还是报错？当前是继续启动
- SQLite 的 `PRAGMA table_info` 检查字段是否存在，但对 PostgreSQL/MySQL 没有等效处理

---

### 2.4 数据库会话管理混乱

**三种会话获取方式并存**:

| 方式 | 使用位置 | 问题 |
|------|---------|------|
| `Depends(get_db)` | API 路由（FastAPI 依赖注入） | ✅ 正确 |
| `SessionLocal()` 直接创建 | `main.py` lifespan, `scheduler.py`, `seed.py` | ⚠️ 手动管理 |
| `request.app.dependency_overrides.get(get_db)` | `main.py` audit middleware (line 294) | ❌ 访问私有 API |

**为什么不合理**:
- `get_db()` 设计为 FastAPI 依赖注入（请求级生命周期，自动 commit/rollback/close）
- 但 `main.py` lifespan 直接创建 `SessionLocal()` 并手动 close，不走依赖注入
- `scheduler.py` 定时任务也直接创建会话——如果定时任务运行很久，会话可能超时断开
- `dependency_overrides` 是 FastAPI 测试替换的机制，在业务代码里直接访问是误用

---

### 2.5 全局可变状态散落各处

| 全局状态 | 文件 | 问题 |
|---------|------|------|
| `_provider` 单例 | [data_providers/__init__.py:8](backend/app/data_providers/__init__.py#L8) | 进程级全局，MockProvider 一旦初始化就无法切换 |
| `_status_cache`, `_status_cache_ts` | [provider_router.py:37-40](backend/app/services/data_provider/provider_router.py#L37) | 模块级变量，300s TTL |
| `_dashboard_summary_cache` | [dashboard.py:22](backend/app/api/dashboard.py#L22) | API 路由文件中的模块级 dict |
| `_cockpit_cache` | [dashboard.py:210](backend/app/api/dashboard.py#L210) | 同上 |
| `_CONCEPT_MAP` | [provider_router.py:29](backend/app/services/data_provider/provider_router.py#L29) | 模块导入时读 JSON 文件 |

**为什么不合理**:
- 无过期清理——缓存的 dict 持续增长
- 无失效通知——当一个模块修改数据后，其他模块的缓存不知道
- 多进程部署时每个进程有各自的全局状态，不一致
- 无法做单元测试——测试之间缓存会互相污染

---

### 2.6 评分/信号的数据溯源靠手动标记

**文件**: [services/data_credibility.py](backend/app/services/data_credibility.py)

**逻辑**:
```python
REAL_SCORE_SOURCE = "real_calculated"
DEMO_SCORE_SOURCE = "quick_seed_demo"
UNKNOWN_SCORE_SOURCE = "unknown_legacy"
```

**问题**:
- 评分来源是一个字符串字段，靠"约定"区分真伪
- `mark_existing_scores_as_demo()` 在启动时批量把 `NULL` 或 `unknown_legacy` 的评分标记为 demo
- 如果有人在生产环境直接 INSERT 了一条评分但忘了设 `score_source`，下次重启就会被标记为 demo
- 没有数据签名、没有审计日志、没有来源链

**为什么不合理**: 这是用"相信大家都会正确标记"代替了"系统保证数据来源可追溯"。金融系统应该自动记录每个数据点的来源、时间戳、原始值、转换过程。

---

### 2.7 合规过滤是脆弱的字符串替换

**文件**: [services/compliance.py](backend/app/services/compliance.py)

**模式**: 在输出文本中搜索敏感词并替换。

**为什么不合理**:
- 新增敏感词需要改代码重新部署
- 无法处理变体（如 "买 入""買入""BUY" 等绕过）
- 应该在**输出给用户之前**的统一层过滤，而不是分散在各个 `sanitize_*()` 调用中
- 没有白名单机制——如果一只股票名字就叫"买入"（不可能，但是概念上）

---

### 2.8 定时任务内嵌在 FastAPI 进程

**文件**: [jobs/scheduler.py](backend/app/jobs/scheduler.py)

**问题**: APScheduler 的 BackgroundScheduler 跑在 FastAPI 进程内部。如果部署 3 个 worker 进程，定时任务会跑 3 次。

**为什么不合理**:
- 没有分布式锁——多进程同时刷新数据会写入冲突
- 定时任务失败没有重试机制
- 定时任务错误只是 logger.error，没有告警
- 进程重启后 timer 重置，如果重启发生在 15:29，今天的 15:30 刷新可能被跳过

---

### 2.9 模型层是贫血模型

**文件**: 所有 `app/models/*.py`

**问题**: 每个模型文件只定义了 Column 列表和索引。没有任何业务方法。例如：
- `StockScore` 有 total_score, quality_score 等字段，但没有 `is_real()` 方法
- `TradeSignal` 有 signal_type 字段，但没有 `is_active()` 方法
- `DailyPrice` 有 open/high/low/close，但没有 `change_pct()` 方法

所有业务逻辑都在 service 层。`score_source == REAL_SCORE_SOURCE` 的判断散落在 15+ 个文件中。

**为什么不合理**: 数据和行为分离导致：
- 同样的判断逻辑在多处重复（如判断评分是否真实）
- 修改数据模型时不知道哪些地方依赖了字段的具体值
- ORM 对象的优势（封装）完全没被利用

---

### 2.10 API 层没有统一错误格式

**当前情况**:
- 有的路由抛出 `HTTPException(status_code=404, detail="...")`
- 有的路由返回 `{"status": "error", "message": "..."}`
- 有的路由返回 `{"detail": "..."}`
- 有的路由通过 middleware 捕获 400+ 状态码并记录审计日志

**为什么不合理**: 前端需要针对不同路由写不同的错误解析逻辑。`normalizeErrorDetail()` 函数（api.ts:119-126）专门处理这种不一致。

---

### 2.11 MOCK_DATA 控制流散布在全系统

`MOCK_DATA` 环境变量在 **5 个不同文件**中被检查：

| 文件 | 作用 |
|------|------|
| [main.py:141](backend/app/main.py#L141) | 控制启动同步 + 调度器 |
| [data_providers/__init__.py:16](backend/app/data_providers/__init__.py#L16) | 控制数据源选择 |
| [system_status.py:116](backend/app/services/system_status.py#L116) | 控制状态展示 |
| [scripts/start.ps1:50](scripts/start.ps1#L50) | 启动脚本默认值 |
| [.github/workflows/ci.yml](.github/workflows/ci.yml) | CI 测试 |

**为什么不合理**: 这是典型的**功能开关反模式**——一个环境变量控制了数据源选择、调度器启动、前端状态展示、CI 行为。应该用依赖注入：`get_provider(mode: DataMode)` 在入口处决定模式，然后注入到所有需要的地方。

---

## 三、数据架构问题

### 3.1 daily_prices 表承担了过多的字段职责

**文件**: [models/daily_price.py](backend/app/models/daily_price.py)

一条 daily_prices 记录混合了：
- 行情数据：open, high, low, close, volume, turnover
- 估值数据：pe, pb, market_cap, dividend_yield
- 流动性数据：turnover_rate

**为什么不合理**:
- PE/PB 每天变化是因为价格变化，但 market_cap 和 dividend_yield 的更新频率不同
- 如果 PE 缺失（如亏损股），该字段为 NULL——但无法区分"PE 不存在"和"PE 尚未获取"
- 估值字段没有单独的来源标注——pe 来自 Tushare 还是 AKShare？无法追溯

**应该**: 行情表只存储行情数据。估值数据（PE/PB/市值/股息率）独立成表，有自己的数据来源和更新时间。

---

### 3.2 financial_metrics 表存在双数据源格式冲突

**文件**: [models/financial_metric.py](backend/app/models/financial_metric.py)

**事实**（上一轮审计已验证）:
- Tushare 写入的期次格式：`"2026一季报"`, `"2025年报"`
- 另一数据源写入的格式：`"2026Q1"`, `"2025Q4"`  
- ROE 值：中文格式为百分比(10.57)，Q1 格式为小数(0.105687)

**为什么不合理**:
- 同一个字段 `report_period` 有**两种完全不同的编码方式**
- 同一个字段 `roe` 有**两种不同的数值单位**（百分比 vs 小数）
- 没有 ETL 层做标准化——原始数据直接入库
- 前端读取时随机拿到两种格式之一

---

### 3.3 股票评分不区分日期维度

**表**: `stock_scores`，字段: `score_date`

**问题**: 同一个 stock_id 在同一个 score_date 只能有一条评分。但如果同一只股票在同一天跑了旧评分引擎和新评分引擎，后者会覆盖前者（因为有 unique index `idx_score_stock_date`）。

**为什么不合理**: 无法追踪"同一只股票在 2026-07-03 由旧引擎评了 45 分，新引擎评了 62 分"——后者静默覆盖前者。

---

## 四、架构问题优先级汇总

### P0 — 影响数据正确性（本周必修）

| # | 问题 | 影响 |
|---|------|------|
| 1 | financial_metrics 双格式同库 | ROE 展示 0.11% vs 10.57% |
| 2 | 两套评分系统并存 | 同一只股票不同页面显示不同评分 |
| 3 | 双重数据提供层并存 | 维护成本翻倍，数据来源混乱 |

### P1 — 影响可维护性（本月应修）

| # | 问题 | 影响 |
|---|------|------|
| 4 | 全局可变状态散落 | 缓存不一致，测试困难 |
| 5 | 数据库迁移靠 ALTER TABLE | 无法多实例部署 |
| 6 | DB 会话管理混乱 | 事务一致性风险 |
| 7 | API 客户端 659 行单文件 | 新增接口维护困难 |
| 8 | 类型定义单文件 970 行 | 类型查找效率低 |

### P2 — 影响可扩展性（下季度可修）

| # | 问题 | 影响 |
|---|------|------|
| 9 | Auth 模块单体巨石 | 鉴权逻辑无法独立迭代 |
| 10 | 无共享状态管理 | 页面间数据重复加载 |
| 11 | AuthGuard 承担布局职责 | 布局和鉴权耦合 |
| 12 | i18n 扁平键值对 | 翻译超过 500 条后不可维护 |
| 13 | MOCK_DATA 散布全系统 | 功能开关无法集中管理 |
| 14 | 合规字符串替换 | 新敏感词需改代码部署 |
| 15 | 模型层贫血 | 业务逻辑分散在 service 层 |
| 16 | API 无统一错误格式 | 前端需手写错误解析 |
| 17 | 侧边栏 CustomEvent | React 反模式 |
| 18 | 定时任务无分布式锁 | 多进程重复执行 |

---

## 五、架构演进建议（不立即实施）

### 5.1 前端：从 SPA 模式向 Next.js 混合模式迁移

当前整个前端实质是一个 SPA（所有页面 `"use client"`），完全没有利用 Next.js 的 SSR/SSG。

**建议目标架构**:
```
app/
  (auth)/
    layout.tsx              ← SSR 渲染的侧边栏布局
    dashboard/
      page.tsx              ← SSR 首屏，hydration 后客户端接管
      DashboardClient.tsx   ← 客户端交互部分
    stocks/
      [symbol]/
        page.tsx            ← SSR 生成 meta + 首屏数据
```

### 5.2 后端：统一数据层

**目标**: 删除 `app/data_providers/`，全部迁移到 `app/services/data_provider/`。

**迁移路径**:
1. 将 `real_pipeline.py` 的 `get_provider()` 调用改为 `provider_router`
2. 将 `seed.py` 的数据获取改为 `provider_router`
3. 删除旧层

### 5.3 后端：引入 ETL 标准化层

**当前**: 原始数据直接入库（Tushare 的 "2026一季报" 和备用源的 "2026Q1" 共存）

**目标**: 在数据入库前统一标准化：
- `report_period` → 统一为 `YYYYQN` 格式
- `roe` → 统一为百分比（自动检测小数格式并 ×100）
- 记录 `source_provider` 和 `raw_value` 用于审计

---

*本报告仅做架构分析，不实施任何修改。*
