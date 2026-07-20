# Round 4 Current Route Map

## Current Routes → Target Routes

| Current Route | Current Name | Current Nav Item | Target Name | Target Nav Item | Action |
|---|---|---|---|---|---|
| `/` | Home (redirect) | None | Home (redirect) | None | Keep |
| `/dashboard` | 投研驾驶舱 | ✅ #1 | 投研驾驶舱 | ✅ #1 | Enhance with candidate summary |
| `/candidates` | 今日候选 | ✅ #2 | 今日候选 | ✅ #2 | Keep, enhance with actions |
| `/signals` | 研究信号 | ✅ #3 | — | ❌ Removed | Redirect to /research-list |
| `/research-list` | — | ❌ New | 研究清单 | ✅ #3 | NEW PAGE |
| `/stocks` | 个股评分库 | ✅ #4 | 全市场研究库 | ✅ #7 | Reskin, add to research list |
| `/pools` | 策略股票池 | ✅ #5 | — | ❌ Removed | Keep route, remove from nav |
| `/reports` | 报告中心 | ✅ #6 | 研究报告 | ✅ #5 | Filter, link to candidates |
| `/backtest` | 回测中心 | ✅ #7 | 策略验证 | ✅ #4 | Reskin, focus on strategy |
| `/tracking` | — | ❌ New | 我的跟踪 | ✅ #6 | NEW PAGE |
| `/profile` | 个人中心 | ✅ #8 | 设置中心 | ✅ #8 | Keep (rename in sidebar) |
| `/settings` | 系统设置 | ❌ Hidden | — | ❌ Hidden | Keep route |
| `/free-stocks` | 数据实验台 | ❌ Hidden | — | ❌ Hidden | Keep route |
| `/admin` | 管理中心 | Admin only | 管理中心 | Admin only | Keep |
| `/login` | 登录 | None | 登录 | None | Keep |

## New Sidebar Order (Regular User)
1. 投研驾驶舱 → `/dashboard`
2. 今日候选 → `/candidates`
3. 研究清单 → `/research-list`
4. 策略验证 → `/backtest`
5. 研究报告 → `/reports`
6. 我的跟踪 → `/tracking`
7. 全市场研究库 → `/stocks`
8. 设置中心 → `/profile`

## Removed from Sidebar
- 研究信号 (`/signals`) — merged into 研究清单
- 策略股票池 (`/pools`) — admin/internal only

## API Routes Retained
- `/api/signals` — kept for /research-list backend
- `/api/pools` — kept for admin
- `/api/strategy-pools` — kept for admin
- All existing candidate, report, backtest APIs

## New API Routes
- `/api/research-list` — CRUD for research items
- `/api/tracking` — CRUD for tracking records
- `/api/outcomes/backfill` — Backfill realized outcomes
