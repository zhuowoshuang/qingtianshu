# 数据源升级评估：解决 turnover_rate / dividend_yield 全库缺失

> 2026-07-06 · 仅评估，不执行回填，不 apply

## 1. 现状

| 字段 | DB 覆盖 | 影响 | notReadyReason |
|---|---|---|---|
| `daily_prices.turnover_rate` | 231154 行，`>0` = **0**（全为 0.0） | 方案3 broker_elasticity NOT_READY | `turnover_rate_no_history` |
| `daily_prices.dividend_yield` | 231154 行，`>0` = **0**（全 NULL） | 方案2 dividend_core_asset NOT_READY | `dividend_yield_no_history` |
| `daily_prices.pe` | 231154 行，`>0` = 90 | 仅 0.04% 覆盖 | 估值链路也薄 |
| `daily_prices.pb` | 231154 行，`>0` = 103 | 仅 0.04% 覆盖 | 同上 |
| `financial_metrics.roe` | 555 行，`>0` = 469 | 84% 覆盖（但样本基数小） | 方案1 部分受限 |
| `stocks.industry` | 8366 行，非空 = 5396 | 64% 覆盖 | 方案3/4 行业识别受限 |

历史 0 值根因已修（`real_pipeline.py` / `eastmoney_provider.py` / `yahoo_provider.py` 缺失写 None），但 DB 现存 0 值不回填、不删除，策略层用 `<=0 视为缺失` 兜底。

## 2. 候选数据源评估

### 2.1 Tushare daily_basic（当前主选，已集成）

- **字段覆盖**：turnover_rate ✓ / dv_ratio ✓ / dv_ttm ✓ / pe_ttm ✓ / pb ✓ / total_mv ✓ / circ_mv ✓ — 完美匹配缺口
- **频次**：免费档 **1次/分钟**，触发后升级到 1次/小时，全库 23 万行补全 = 23 万分钟 ≈ 160 天，**不可行**
- **proxy**：`https://tu.brze.top/api/pro` 已 HTTP 404，代理失效
- **结论**：字段完美匹配，但免费档频次硬上限使其无法批量补全；需升级到 Tushare 付费档（积分 2000+ 解锁 500次/分钟）或仅用于增量更新

### 2.2 BaoStock（已集成，`backend/scripts/enrich_with_baostock.py`）

实测 `baostock_provider.py` + `enrich_with_baostock.py`：
- **industry** ✓（已用，5396/8366 覆盖）
- **pe_ttm / pb_mrq** ✓（写入 `valuation_snapshots`，但未回填 `daily_prices.pe/pb`）
- **roe / gross_margin / net_margin / debt_ratio** ✓（写入 `financial_metrics`，555 行）
- **turnover_rate** ✗ — BaoStock `query_history_k_data_plus` 不返回换手率字段
- **dividend_yield / dv_ratio / dv_ttm** ✗ — BaoStock 无股息率接口
- **concepts** ✗ — BaoStock 无概念板块接口
- **频次**：无限制（本地 SDK，不走 HTTP API）
- **结论**：可补 industry/pe/pb/roe，**无法补 turnover_rate/dividend_yield**，方案2/3 仍 NOT_READY

### 2.3 同花顺 iFinD

- **字段覆盖**：turnover_rate ✓ / dividend_yield ✓ / 全字段 — 匹配
- **频次**：需商业授权，频次充足
- **现状**：`.env` 中 `IFIND_AUTH_TOKEN` 已配置但本轮未验证可达
- **结论**：技术上可行，但需商业授权 + 验证 token 有效性，是中长期方案

### 2.4 AKShare（开源）

- **字段覆盖**：`stock_zh_a_hist` 不含换手率；`stock_individual_basic_info_xq` 含行业但无换手率/股息率
- **频次**：无限制但稳定性差（爬虫，易被封）
- **结论**：**不推荐**作为主数据源，可作为 industry/concepts 的补充

### 2.5 东方财富爬虫（已集成 eastmoney_provider）

- **现状**：已提供 K 线，但 turnover_rate/dividend_yield 标 None
- **结论**：东方财富网页无换手率/股息率结构化字段，不推荐扩展

## 3. 推荐路径

| 优先级 | 方案 | 投入 | 收益 | 风险 |
|---|---|---|---|---|
| **P0** | Tushare 付费档升级（积分 2000+） | 付费 | 解锁 500次/分钟，23 万行 ≈ 8 小时补完 | 付费成本 |
| P1 | Tushare 增量更新（仅补最新交易日） | 免费 | 每日 1 次，不触限流 | 历史缺口不补 |
| P2 | BaoStock 补 pe/pb/roe/industry | 免费 | 提升 pe/pb/industry 覆盖 | 不解决方案2/3 |
| P3 | 同花顺 iFinD 验证 | 已有 token | 全字段高频 | 商业授权风险 |

**最小可行路径**：先 P2（BaoStock 补 pe/pb/roe/industry，免费立即生效）+ P1（Tushare 增量每日 1 次）过渡，评估 P0 付费档升级 ROI。

## 4. iFinD 轻量验证结果（2026-07-06 probe 执行）

### 验证命令
```bash
python scripts/probe_ifind_connectivity.py --confirm-live --codes 000001,002142,002027 --max-codes 3 --timeout-seconds 15 --json
```

### 验证结果

| 项目 | 结果 |
|------|------|
| **status** | **PASS_LIVE** ✅ |
| token 配置 | IFIND_AUTH_TOKEN 已配置 |
| provider | ifind_structured_provider.py 已实现 |
| 已实现方法 | get_stock_basic, get_quote, get_financial_data, get_industry |
| 已接入 provider_router | ✅ (作为 Tushare fallback) |
| live 耗时 | ~100s（3只×MCP session init + tools/call，含 throttling） |
| pe 返回 | ✅ 24.0186 |
| pb 返回 | ✅ 4.5817 |
| roe 返回 | ❌ (get_financial_data 调用失败，需排查 iFinD 侧 tool 行为) |
| industry 返回 | ⚠️ (get_stock_basic 返回空 industry) |

### 字段能力矩阵

| 字段 | 已实现 | live 返回 | 备注 |
|------|--------|----------|------|
| pe | ✅ | ✅ | via get_quote |
| pb | ✅ | ✅ | via get_quote |
| roe | ✅ (代码) | ❌ (live 失败) | 需排查 iFinD financials tool |
| industry | ✅ (代码) | ❌ (live 空) | 需排查 iFinD get_stock_info tool |
| turnover_rate | ❌ | — | 需新增方法 |
| dividend_yield | ❌ | — | 需新增方法 |
| dv_ratio | ❌ | — | 需新增方法 |
| dv_ttm | ❌ | — | 需新增方法 |
| market_cap | ❌ | — | 需新增方法 |
| concepts | ❌ | — | 需新增方法 |

### 判断

- **iFinD 可达但字段有限**：pe/pb 可作 Tushare 估值 fallback，但不解决 turnover_rate/dividend_yield 缺口
- **不可替代 Tushare daily_basic**：iFinD 当前不提供换手率/股息率
- **扩展需要新方法**：需要先确认 iFinD MCP 有无换手率/股息率 tool，再开发 ifind_structured_provider 新方法
- **ROI 评估**：如果 iFinD MCP 不支持换手率/股息率，则开发新方法无意义，应回到 Tushare 付费档

## 5. 本轮不做的事

- 不执行任何 `--apply` / `--refresh-live`
- 不修改 Tushare token 配置
- 不自动升级付费档
- 不引入 AKShare（爬虫不稳定）

## 5. 验收标准（下一轮执行时）

1. `daily_prices.turnover_rate > 0` 数量 > 0（方案3 可 READY）
2. `daily_prices.dividend_yield > 0` 数量 > 0（方案2 可 READY）
3. `/api/strategy-pools` 返回方案2/3 status=READY 且 items.length>0
4. 前端 `/pools` 页面方案2/3 显示真实股票卡片而非数据缺口说明卡
