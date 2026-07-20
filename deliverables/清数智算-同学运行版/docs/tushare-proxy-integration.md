# Tushare 代理接入文档

## 概述

清数智算系统支持通过代理地址访问 Tushare 数据，以提高稳定性和访问速度。

## 环境变量

在 `backend/.env` 中配置：

```bash
# Tushare API Token（必填）
TUSHARE_TOKEN=你的tushare_token

# Tushare 代理地址（可选，推荐）
TUSHARE_HTTP_URL=https://tu.brze.top

# 请求频率限制（可选，默认 0.65 秒）
TUSHARE_RATE_LIMIT_SECONDS=0.65
```

**安全要求：**
- 不要将 token 硬编码到代码中
- 不要将 token 提交到 Git
- `.env` 文件已在 `.gitignore` 中排除

## 代理接入原理

Tushare 的 HTTP URL 可以通过修改内部客户端地址来实现代理：

```python
from tushare.pro import client as _ts_client
_ts_client.DataApi._DataApi__http_url = "https://tu.brze.top"

import tushare as ts
pro = ts.pro_api(token)
```

**注意：** 必须在 `ts.pro_api(token)` 之前设置代理地址。

## Provider 初始化

`backend/app/services/data_provider/tushare_provider.py` 中的初始化逻辑：

1. 运行时读取环境变量（不在 import 时读取）
2. 如果 `TUSHARE_HTTP_URL` 存在，设置代理地址
3. 创建 `ts.pro_api(token)` 客户端
4. 每次请求前执行频率控制（`_throttle()`）

## 频率控制

- 默认请求间隔：0.65 秒
- 通过 `TUSHARE_RATE_LIMIT_SECONDS` 环境变量配置
- 每次请求前检查上次请求时间，不足间隔则 sleep

## 降级策略

数据源优先级：
1. Tushare（最高优先级）
2. BaoStock（A股历史数据兜底）
3. 本地缓存
4. 不可用

当 Tushare 不可用时：
- 自动降级到 BaoStock
- sourceStatus 标记为 "public_live" 或 "stale_cache"
- 不会崩溃或返回错误

## 验证脚本

运行最小验证：

```bash
python backend/scripts/verify_tushare_proxy_live.py
```

输出示例：
```
[PASS_LIVE] tushare.daily trade_date=20260423 rows=5494 provider=tushare_proxy
```

## data-source/status 接口

```bash
# 默认读取缓存
curl http://localhost:8000/api/free-stocks/data-source/status

# 强制实时检查（会请求 Tushare）
curl "http://localhost:8000/api/free-stocks/data-source/status?force_check=true"
```

返回字段：
- `tushareConfigured`: token 是否配置
- `tushareAvailable`: Tushare 是否可用
- `tushareMode`: "proxy" 或 "official"
- `proxyHost`: 代理地址
- `liveDataMode`: "live" / "rate_limited" / "auth_error" / "unavailable"
- `readDataMode`: "live" / "cache" / "legacy_cache" / "unavailable"
- `recommendedDisplayStatus`: 推荐显示状态

## 常见问题

### 代理返回 "invalid tenant key"

原因：Token 对代理无效，可能需要在代理平台注册或获取专用 token。

解决：
1. 确认 token 是否在代理平台有效
2. 尝试直连官方接口验证 token 有效性
3. 联系代理平台获取正确的 token

### 代理返回 "server refused"

原因：请求频率过高，被限流。

解决：
1. 增加 `TUSHARE_RATE_LIMIT_SECONDS`（建议 1.0-2.0）
2. 等待限流解除
3. 减少并发请求

### Token 未配置

原因：`.env` 中没有 `TUSHARE_TOKEN`。

解决：
1. 在 [tushare.pro](https://tushare.pro) 注册并获取 token
2. 在 `backend/.env` 中添加 `TUSHARE_TOKEN=你的token`
3. 重启后端服务

## 不构成投资建议

本系统提供的数据和分析仅供研究参考，不构成投资建议。投资有风险，入市需谨慎。
