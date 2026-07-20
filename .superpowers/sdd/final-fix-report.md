# Final Fix Report

## 完成状态

状态：已完成并通过定向验证。严格修改 6 个既定业务/测试文件和本报告；未暂存、未提交，未运行全量测试。

最终复审 Important 已关闭：deterministic fallback 正文披露现在只依据本次执行的 `provider_attempted`，不再依据 `fallback_reason` 推断模型是否被调用。

## 实际修改文件

- `backend/app/services/ai_companion.py`
- `backend/app/api/ai_memory.py`
- `backend/tests/test_ai_memory_companion.py`
- `frontend/src/lib/api.ts`
- `frontend/src/app/assistant/page.tsx`
- `frontend/src/app/assistant/__tests__/AssistantPage.test.tsx`
- `.superpowers/sdd/final-fix-report.md`

## 核心修复与数据流

1. 安全检测改为逐个执行词匹配局部否定/历史上下文。同句“否定买入但建议加仓”以及无标点并列版本均降级；历史买卖记录和明确否定事实继续允许。
2. 上下文不再 raw slice。新增有界 JSON 投影，对用户问题、字符串、列表、对象字段和深度设置硬上限；超限时按优先级丢弃完整条目并重算 IDs、计数和工具调用。`CompanionReply` 携带实际发送的上下文元数据，API 持久化该元数据；流式路径也使用同一有效 JSON 投影。
3. `ProviderUnavailable` 携带稳定 `code/attempted/provider/model`。降级不再二次 resolve 配置；未配置、配置不完整、密钥不可读标记为未调用，超时/空内容/不安全/结构无效保留本次调用及 provider/model/usage（可用时）。
4. 历史助手消息仅在 `status=completed` 且 `model_name/prompt_version` 都可靠时序列化为 `model`；`fallback_completed` 为 `deterministic_fallback`，其余为 `null` 并在前端中性显示。
5. 首次发送在任何 await 前使用 ref 同步加锁并生成一次 idempotency key；双击只创建一次会话并发送一次，失败对账和 finally 解锁保持有效。

用户隔离、demo 数据排除、非流式确定性 fallback 和流式 model-only 语义未改变。未修改金融公式、数据口径、数据库模型或迁移。

## 定向验证

- `cd backend; python -m pytest tests/test_ai_memory_companion.py tests/test_api_smoke.py -k "conversation or ai or memory" -q`
  - 通过：`76 passed, 56 deselected, 1 warning`。
  - 警告：既有 Starlette TestClient/httpx 弃用警告。
- `cd frontend; npm test -- --run src/app/assistant/__tests__/AssistantPage.test.tsx`
  - 通过：`1 file, 13 tests`。
- `cd frontend; npm run typecheck`
  - 通过。
- `cd frontend; npm run lint`
  - 通过。

未运行全量 pytest、全量前端测试、生产 build 或浏览器 E2E，遵循最终收口指令。

最终复审 TDD：新增 `config_incomplete`、`key_unreadable` 且 `provider_attempted=false` 的回归测试，初始为 `2 failed, 1 passed`；builder 改为显式接收 attempted 后，聚焦验证为 `4 passed, 63 deselected`。`timeout` 及输出未采用路径继续披露“未采用模型输出”。

## 兼容、迁移与成本

API 仅增加可选 `provider_attempted` 元数据，旧记录和旧客户端可继续读取；无数据库迁移。上下文投影会减少超长请求 token，未新增模型调用或依赖。被拒绝的模型输出仍可能产生一次已配置 provider 的正常调用成本，现会保留 provider/model/token 元数据供审计。

## 剩余风险与人工验证

剩余风险仅为本轮未执行浏览器 E2E、生产 build 和全量回归。人工验证：无历史会话时快速双击发送，确认仅生成一个会话/一轮回复；分别模拟 `not_configured`、`timeout`、`invalid_structure`，确认来源文案和审计 provider/model/引用 IDs 一致；加载缺少模型审计字段的历史消息，确认显示“来源未记录/历史回复”。

## 下一轮工作包

1. 运行登录态浏览器 E2E，覆盖首次双击、三类降级和历史中性显示。
2. 在发布候选环境运行生产 build 与关键链路回归。
3. 将既有 Starlette/httpx 弃用警告纳入独立依赖升级评估。
