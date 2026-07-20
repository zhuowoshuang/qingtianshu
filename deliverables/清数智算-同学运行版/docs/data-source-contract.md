# 清数智算数据源契约

## 数据源优先级

```
Tushare (TUSHARE_TOKEN)
  ↓ 未配置或失败
公开源 BaoStock → AKShare
  ↓ 失败
本地缓存 (data_cache/structured/)
  ↓ 无缓存
返回 null / unavailable
```

iFinD：预留，当前未接入。  
Skill：仅用于解释型内容，不参与数据选择。

## sourceStatus 枚举

| source | 含义 |
|--------|------|
| `tushare` | Tushare 实时数据 |
| `public_live` | AKShare / BaoStock 公开源 |
| `cache` | 本地缓存（未过期） |
| `stale_cache` | 本地缓存（已过期） |
| `unavailable` | 所有源均不可用 |
| `ifind_reserved` | iFinD 预留/未配置 |
| `skill_explanation` | AI 解释层 |

## scope 枚举

| scope | 含义 |
|-------|------|
| `full_market` | 全市场扫描 |
| `candidate_pool` | 候选池（非全市场） |
| `watchlist` | 用户关注列表 |
| `single_stock` | 单只股票 |
| `sector` | 板块/行业 |
| `concept` | 概念板块 |
| `demo_sample` | 演示样本 |
| `unavailable` | 不可用 |

## 接口契约

| 接口 | scope | 说明 |
|------|-------|------|
| `/api/free-stocks/watchlist` | watchlist | 固定 5 只关注股票 |
| `/api/free-stocks/top-gainers` | candidate_pool | **非全市场涨幅榜**，必须标注 |
| `/api/free-stocks/stock/{code}` | single_stock | 单只股票详情 |
| `/api/free-stocks/market/sectors` | sector | 板块排行（AKShare 失败则 unavailable） |
| `/api/free-stocks/dashboard/market-brief` | — | 首页数据准备接口 |
| `/api/free-stocks/data-source/status` | — | 数据源状态 |

## Skill 使用边界

| 允许 | 禁止 |
|------|------|
| `generate_stock_reason()` 解释型内容 | 批量调用 Skill 加载页面表格 |
| `generate_daily_market_summary()` 市场摘要 | 用 Skill 生成行情价格 |
| `explain_risk_tags()` 风险解释 | Skill 失败导致页面崩溃 |

## iFinD 状态

当前：`reserved / not_configured`  
需要：`IFIND_API_KEY` 环境变量  
接入时：实现 `ifind_provider.py` 并加入 `provider_router.py` 优先级链

## 板块数据降级

当 `/api/free-stocks/market/sectors` 返回 `count=0` 时：
- `sourceStatus.source = "unavailable"`
- `canUseForDashboard = false`
- `missingFields = ["sectors"]`
- 前端应显示"板块数据暂不可用"，不显示假数据

## 免责声明

所有数据仅供研究辅助，不构成投资建议。数据非实时，存在延迟。
