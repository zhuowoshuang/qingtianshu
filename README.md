# 清数智算 — A股与港股智能投研工作台

面向券商、私募和资管投研团队，帮助研究团队从大量股票中快速识别值得优先研究的对象，并形成可解释、可追踪的研究报告。

---

## 产品截图

| 投研驾驶舱 | 研究信号 |
|:---:|:---:|
| ![投研驾驶舱](docs/screenshots/投研驾驶舱.png) | ![研究信号](docs/screenshots/研究信号.png) |

| 个股评分库 | 个股K线详情 |
|:---:|:---:|
| ![个股评分库总页面](docs/screenshots/个股评分库总页面.png) | ![个股评分库K线页面](docs/screenshots/个股评分库K线页面.png) |

| 个股评分详情 | 策略股票池 |
|:---:|:---:|
| ![个股评分库股票页面](docs/screenshots/个股评分库股票页面.png) | ![策略股票池页面](docs/screenshots/策略股票池页面.png) |

---

## 技术架构

```
┌─────────────────────────────────────┐
│            Next.js 14                │
│     React + TypeScript + Tailwind    │
│     通达信终端风格 K线 · 多面板      │
├─────────────────────────────────────┤
│            FastAPI                    │
│     SQLAlchemy + JWT + Scheduler     │
│     五维评分 · 策略匹配 · 回测引擎    │
├─────────────────────────────────────┤
│         SQLite / PostgreSQL           │
│     Tushare / iFinD / BaoStock       │
└─────────────────────────────────────┘
```

## 功能模块

| 模块 | 功能 |
|------|------|
| **投研驾驶舱** | 市场全景、评分分布、信号概览一体化看板 |
| **个股评分库** | 五维评分（质量/估值/成长/趋势−风险），搜索/排序/分页 |
| **K线分析** | 通达信黑底终端风格，MA/BOLL/MACD/KDJ，周/月/年周期，全屏模式 |
| **研究信号** | 正式信号 / 风险观察 / 演示信号分区，数据库层优先级排序 |
| **策略股票池** | 成长/价值/质量策略分类，稳健/激进/保守偏好过滤 |
| **回测系统** | 因子回测引擎，收益率与超额收益计算 |
| **研究报告** | 数据质量报告 + 个股评分报告，可解释可追溯 |
| **双市场** | A 股 + 港股统一管理 |

## 快速开始

### 环境要求

- Python 3.10+
- Node.js 18+
- npm 9+

### 1. 克隆仓库

```bash
git clone https://github.com/zhuowoshuang/rongxian.git
cd rongxian
```

### 2. 后端

```bash
cd backend

# 创建虚拟环境
python -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate

# 安装依赖
pip install -r requirements.txt

# 配置环境变量
cp .env.example .env
# 编辑 .env，填入 Tushare Token 等密钥

# 初始化索引（可选但推荐）
python scripts/ensure_query_indexes.py --apply

# 启动
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 3. 前端

```bash
cd frontend

# 安装依赖
npm install

# 启动开发服务器
npm run dev -- --port 4101
```

访问 http://localhost:4101 即可使用。

### 4. 数据准备

系统支持多种数据源（Tushare / iFinD / BaoStock / AKShare），配置好 `.env` 中的 API Token 后：

```bash
cd backend

# 同步股票基础信息
python -m app.jobs.sync_stocks

# 拉取日K线数据
python -m app.jobs.sync_klines

# 运行评分计算
python -m app.batch_score
```

---

## 项目结构

```
rongxian/
├── backend/                  # Python FastAPI 后端
│   ├── app/
│   │   ├── api/              # API 路由（signals, stocks, reports, backtest...）
│   │   ├── models/           # SQLAlchemy 数据模型
│   │   ├── services/         # 业务逻辑（评分、数据源、缓存、合规）
│   │   ├── strategies/       # 投资策略定义
│   │   └── jobs/             # 定时任务
│   ├── scripts/              # 运维脚本（索引维护等）
│   └── requirements.txt
├── frontend/                 # Next.js 14 前端
│   ├── src/
│   │   ├── app/              # App Router 页面（dashboard, stocks, signals, pools...）
│   │   ├── components/       # 组件（K线图表、指标卡片、登录等）
│   │   └── lib/              # 工具库（API客户端、技术指标、格式化）
│   └── package.json
├── docs/                     # 文档与截图
│   └── screenshots/
├── scripts/                  # 辅助脚本
├── reports/                  # 数据分析审计报告
└── product-showcase/         # 产品展示页面
```

---

## 数据源

| 数据源 | 用途 | 配置 |
|--------|------|------|
| Tushare | A 股行情、财务数据 | `.env` 中 `TUSHARE_TOKEN` |
| iFinD | 港股行情、机构研报 | `.env` 中 `IFIND_TOKEN` |
| BaoStock | A 股免费行情（备用） | 无需 Token |
| AKShare | 公开金融数据 | 无需 Token |

数据提供者遵循 **缓存优先 → 本地数据库 → 外部 API** 的回退链路。

---

## License

本项目仅限学习研究使用。商业使用请联系作者。

---

🤖 由 Claude Code 辅助开发
