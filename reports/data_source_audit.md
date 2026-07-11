# 数据源只读审计报告（6 类现状，未改代码）

本轮按路线 B：只读审计，不修改任何代码。审计基于 HEAD `efc0d66`。

## 1. mock 泄漏风险

**现状：低风险，但有 3 个独立入口需警惕。**

- `app/data_providers/__init__.py:29` 与 `app/main.py:141` 各自独立读 `MOCK_DATA` 环境变量（默认 `"false"`）。默认关闭，走 `CompositeProvider`（真实）。
- `app/seed.py:67` 用 `type(provider).__name__ == "MockProvider"` 判断是否 mock 模式，与上面两处独立读环境变量解耦——若某次 `MOCK_DATA=true` 启动后 seed 写库，再切回 `MOCK_DATA=false`，**seed 写入的 mock 数据不会自动清除**，会残留在生产库被真实接口读出。
- `mock_provider.py` 内 `np.random` 生成假价格/假研报，URL 字面含 `mock_{symbol}`——设计内的 mock，非泄漏，但若 mock 模式启动过一次，历史 mock 行会留在 `stock_scores`/`trade_signals` 表里，`score_source="quick_seed_demo"` 标记存在但**不会自动清理**。

**结论**：mock 默认关，不会主动泄漏。残留风险来自「曾开过 mock → 写库 → 切回真实」后无清理路径。建议下一轮加一个 `cleanup_mock_data` 命令脚本。

## 2. 真实源熔断/fallback

**现状：CompositeProvider 用裸 `except Exception: pass` 吞错，无显式熔断。**

- `composite_provider.py` 22/54/73/81/97/110/117 七处 `except Exception`，其中 81/97/117 是 `pass`——源失败时静默返回空，**无 fallback 到次源、无熔断计数、无重试**。
- 真实熔断逻辑在 `app/services/data_provider/proxy_circuit_breaker.py`（280 行，有 `ProxyCircuitState`/`_classify_error`/`_append_history`），但只作用于 `provider_router`（新链），**不作用于 `CompositeProvider`（旧链）**。
- 主业务已迁到 `provider_router`（`__init__.py` 注释明示），旧 `CompositeProvider` 仅历史脚本用。故真实主链有熔断，但旧脚本路径无。

**结论**：主链（provider_router）有熔断；旧链（CompositeProvider）吞错无 fallback，但仅历史脚本用，非主业务。建议下一轮评估旧链是否可彻底废弃。

## 3. 多源裁决

**现状：provider_router 有显式 lineage 裁决，CompositeProvider 按 yahoo→xueqiu 顺序硬编码。**

- `provider_router.py` 用 `build_baostock_fallback_lineage` 等构建 fallback lineage，`_cache_status` 区分 `legacy_stale_cache`/`stale_cache`/`tushare_cache`，有 `RequestMode` 4 档（cache_only/cache_first/prefer_live/force_live）控制源优先级。
- `CompositeProvider` 无显式优先级，`fetch_valuation`/`fetch_reports` 等方法内硬编码先 yahoo 后 xueqiu，yahoo 失败才退 xueqiu——**同一字段两源取值不同时无裁决，先到先用**。

**结论**：主链有 lineage 裁决机制；旧链无。多源对同一字段（PE/PB/市值）取值差异无自动裁决，靠源顺序隐式决定。建议下一轮对关键字段加显式裁决规则（如 PE 取中位数、市值取最新源）。

## 4. 字段缺口

**现状：eastmoney_provider 对 turnover_rate/market_cap/pe/pb/dividend_yield 在失败时显式返回 None，无降级补取。**

- `eastmoney_provider.py` 236-265：行情字段失败时 `None`，**不会回退到 xueqiu 或 yahoo 补取**。
- `provider_router` 有 fallback lineage，但仅对日线行情（daily_prices），**估值字段（pe/pb/market_cap/dividend_yield）无跨源补取**。
- 这直接影响上一轮 batch_score 的价格驱动评分：`_lookback_best_metrics` 回看 30 日取首个非 None PE/PB，若整段 None 则评分维度拿基础分——**字段缺口被评分引擎隐式吞掉，不报错**。

**结论**：估值字段缺口无跨源补取，被评分引擎降级吞掉。建议下一轮对 pe/pb/market_cap 加 xueqiu/yahoo 二次补取。

## 5. 数据源配额/鉴权

**现状：未审计到 token 失效/配额耗尽的显式处理，但不代表无问题。**

- `provider_router.py` 有 `tushare_cache` 状态标记，暗示 tushare 有缓存兜底。
- `app/services/data_provider/` 下有 `tushare_safe_client.py`、`ifind_skill_client.py`、`ifind_provider.py`——本审计未深入查其 token 刷新与配额计数逻辑（上下文限制）。
- `http_client.py` 有 `_is_cn_url` 分流国内/海外代理，但无 token 失效的 401/403 特化重试。

**结论**：未发现显式问题，但未深入。建议下一轮单列审计 tushare/ifind 的 token 刷新与配额耗尽时的降级路径。

## 6. http_client 代理绕过

**现状：国内站自动绕过代理，海外站走代理，逻辑存在但无环境级回退。**

- `http_client.py`：`get_session_cn() if _is_cn_url(url) else get_session()`——国内站（eastmoney/xueqiu）绕过代理直连，海外站（yahoo）走代理。
- 无「代理失败 → 直连回退」或「直连失败 → 代理回退」的双向兜底；代理挂了海外源就全失败，国内源无影响。

**结论**：国内源（eastmoney/xueqiu）不依赖代理，稳定；海外源（yahoo）依赖代理，代理失效时无回退。建议下一轮对 yahoo 路径加「代理失败 → 直连试探」兜底。

## 综合结论

| 类 | 风险等级 | 是否需下一轮修复 |
|---|---|---|
| 1 mock 泄漏 | 低（默认关） | 建议加 mock 残留清理脚本 |
| 2 熔断/fallback | 中（旧链） | 主链已有；旧链建议废弃 |
| 3 多源裁决 | 中 | 关键字段建议加显式裁决 |
| 4 字段缺口 | **高** | 估值字段建议加跨源补取 |
| 5 配额/鉴权 | 未定 | 需下一轮专项审计 |
| 6 代理绕过 | 低 | 海外源建议加直连兜底 |

**最优先**：第 4 类（字段缺口）——直接影响评分引擎拿不到 pe/pb/market_cap，导致价格驱动评分维度降级吞掉，用户无感但评分质量受损。

本轮未修改任何代码，纯只读审计。下一轮建议从第 4 类入手，加估值字段跨源补取。
