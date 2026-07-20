# 清数智算真实数据可达性验收报告

**测试时间**：2026-07-02  
**测试环境**：Windows 11 + Python 3.12 + SQLite  
**后端**：http://localhost:8000  
**前端**：http://localhost:4101

---

## 验收结论

- **liveDataVerified**: ✅ TRUE
- **verifiedProviders**: BaoStock, AKShare(包可用), 公开源(public_live), 数据库(database)
- **unavailableProviders**: Tushare(未配置), AKShare板块接口(网络不可达)

---

## 数据源状态

| 数据源 | 状态 | 说明 |
|--------|------|------|
| Tushare | ⚠️ 未配置 | `TUSHARE_TOKEN` 存在但连接未验证 |
| AKShare | ✅ 包可用 / ⚠️ 板块接口不可达 | 包安装正常，但板块接口返回空 |
| BaoStock | ✅ 可用 | 登录成功，K线获取正常 |
| iFinD | 🔒 预留 | 未接入 |
| 数据库缓存 | ✅ 64 条 | 有缓存数据 |

---

## 三只股票验证结果

### 600519 贵州茅台

| 数据类型 | 来源 | 状态 |
|----------|------|------|
| quote | public_live (BaoStock) | ✅ price=1193.01 |
| kline | cache (本地缓存) | ✅ 12 bars |
| financials | database | ✅ 8 期 |
| sourceStatus | public_live | ✅ |

### 300750 宁德时代

| 数据类型 | 来源 | 状态 |
|----------|------|------|
| quote | public_live (BaoStock) | ✅ price=383.84 |
| kline | public_live (BaoStock) | ✅ 27 bars |
| financials | database | ✅ 8 期 |
| sourceStatus | public_live | ✅ |

### 002415 海康威视

| 数据类型 | 来源 | 状态 |
|----------|------|------|
| quote | public_live (BaoStock) | ✅ price=34.03 |
| kline | public_live (BaoStock) | ✅ 27 bars |
| financials | database | ✅ 8 期 |
| sourceStatus | public_live | ✅ |

---

## market-brief 真实性

| 模块 | 状态 | 来源 | 说明 |
|------|------|------|------|
| strategySummary | ✅ 有数据 | partial_unavailable | 基于候选池涨幅推断 |
| marketOverview | ⚠️ 空 | unavailable | 需要 Tushare 或 iFinD |
| keySignals | ⚠️ 空 | unavailable | 需要真实评分 |
| sectorSentiment | ⚠️ 空 | unavailable | AKShare 板块接口不可达 |
| shortRankings | ✅ 有数据 | partial_unavailable | 候选池涨幅排行 |
| strategyPools | ⚠️ 空 | unavailable | 需要真实评分数据 |

---

## 验证命令结果

```
python backend/scripts/verify_live_data_sources.py
→ PASS_LIVE: 13, PASS_CACHE: 2, WARN: 7, FAIL: 0
→ liveDataVerified: True

python backend/scripts/check_data_sources.py  
→ 0 PASS, 6 WARN, 0 FAIL

npm run build → 成功
```

---

## 可用于首页改版的数据

| 数据 | 来源 | 状态 | 建议 |
|------|------|------|------|
| 关注股票行情 | BaoStock + 缓存 | ✅ 可用 | 直接使用 |
| K线数据 | BaoStock + 缓存 | ✅ 可用 | 直接使用 |
| 候选池涨幅排行 | BaoStock | ✅ 可用 | 标注 scope=candidate_pool |
| 板块排行 | AKShare | ⚠️ 当前不可达 | 需网络恢复后使用 |
| strategySummary | 基于涨幅推断 | ✅ 可用 | 非正式策略建议 |
| shortRankings | 候选池 | ✅ 可用 | 标注非全市场 |

## 不可用于首页的数据

| 数据 | 原因 |
|------|------|
| 全市场涨幅排行 | 无全市场扫描能力 |
| 正式研究信号 | 评分数据不足 |
| 行业情绪 | AKShare 不可达 |
| 策略股票池 | 需要真实评分 |

---

## 下一步建议

1. **验证 Tushare 连通性**：配置 `TUSHARE_TOKEN` 后测试 `test_connection()`
2. **首页改版接入 market-brief**：接口已就绪，策略摘要+候选池涨幅可用
3. **AKShare 板块接口恢复**：网络恢复后板块数据自动可用
