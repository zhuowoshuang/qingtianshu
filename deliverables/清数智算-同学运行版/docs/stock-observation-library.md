# 个股观察库（/stocks）

> 原"个股评分库"，本轮改为"个股观察库"，强调用户观察工作台而非系统股票列表。

## 1. 页面定位
- 路由：`/stocks` → `frontend/src/app/stocks/page.tsx`
- 标题：个股观察库
- 副标题：搜索、关注并跟踪你关心的股票。观察分仅用于研究参考，不代表正式投资建议。
- 数据来源：`getFreeStockLibrary()`（真实接口，不预设股票）

## 2. 观察分口径
- "评分"统一改为"观察分"
- "评级"改为"观察状态"（中文：高关注/增强关注/观察/风险升高/回避观察/数据受限）
- "入池逻辑"改为"观察逻辑"
- "详情"改为"查看分析"
- 缺失时显示"待生成"，不显示 0
- stale_cache 时不高亮分数

## 3. 我的关注功能
- 存储：localStorage（key `qs_watchlist_symbols`），明确标注"本地关注，仅保存在当前浏览器"
- 后端 `/api/profile/watchlist` 需登录鉴权，当前未强制登录故用 localStorage 兜底
- helper：`frontend/src/lib/watchlist.ts`
- 操作：加入关注 / 已关注 / 取消关注 / 只看关注筛选
- 顶部"我的关注"快捷区显示前 5 只（名称/代码/价格/涨跌/取消关注/查看分析）
- 跨组件同步：`subscribeWatchlist` + `qs-watchlist-changed` 自定义事件

## 4. sourceStatus 显示规则
| source | 显示 |
|---|---|
| public_live | 公开源 |
| database / real_calculated | 数据库 |
| cache | 缓存数据 |
| stale_cache | 过期缓存 |
| unavailable | 数据暂不可用 |
| 缺失 | 来源待确认 |

过期缓存不展示为实时数据。

## 5. 数据缺失处理
- PE/PB/ROE/EPS 不占主表格大列，折进展开区"基础指标"
- 行业缺失显示"待接入"（小字，不占主视觉）
- 价格缺失显示"-"
- 不大面积展示"待补"，收进展开区或弱提示

## 6. 表格字段（重排后）
关注 / 股票 / 最新价 / 涨跌幅 / 观察分 / 观察状态 / 行业 / 数据状态 / 操作

## 7. 不构成投资建议
- 副标题、底部 footer 均标注"不构成投资建议"
- 无买入/卖出/目标价/止损/投资建议/强烈推荐等词
- 观察分不称"正式评分"

## 8. 后续接真实用户关注 API 建议
- 后端 `/api/profile/watchlist` 已存在（需登录）
- 用户登录后可迁移 localStorage 关注到云端
- 建议新增 `/api/watchlist` 公开接口（GET/POST/DELETE）支持未登录本地+登录云端双写
