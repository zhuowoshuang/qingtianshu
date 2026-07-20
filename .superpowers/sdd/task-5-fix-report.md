# Task 5 浏览器验收缺陷修复报告

## 完成状态

已实现并完成目标验证，未提交代码。

## 根因与修复

`build_deterministic_companion` 对所有 `deterministic_fallback` 使用了“未调用 AI 模型”的固定文案；前端消息来源和上下文审计也将所有确定性 fallback 统一显示为“未调用模型”。因此，已调用 provider 但因 `timeout`、`empty_content`、`unsafe_output` 或 `invalid_structure` 未采用模型输出的场景被错误表述。

后端现在仅在 `fallback_reason=not_configured` 时输出“未调用 AI 模型”。其他 fallback 输出“本内容由本地规则整理，未采用模型输出”。前端依据具体原因显示“未调用模型”、“模型调用未完成”或“模型输出未采用”，并在审计面板继续显示 `deterministic fallback` 与具体 `fallback_reason`。

独立复审补充：历史 `deterministic_fallback` 可能缺少 `fallback_reason`，此时不能反推模型是否被调用。前端对缺失或未知原因统一显示“历史事实提纲（调用状态未记录）”与“降级原因未记录”；审计行显示 `deterministic fallback · 降级原因未记录`。

## 兼容性与影响

未修改 API、Schema、数据库模型、迁移或持久化字段。`response_mode=deterministic_fallback` 和原有 `fallback_reason` 保持不变；只修正用户可见文本和来源标签。没有额外模型调用、数据访问或成本影响。

## 验证

- `cd backend && python -m pytest tests/test_ai_memory_companion.py -q`：60 passed，1 warning（第三方 Starlette TestClient 弃用警告）。
- `cd frontend && npm run test:vitest -- src/app/assistant/__tests__/AssistantPage.test.tsx`：12 passed。
- `cd frontend && npm run typecheck`：通过。
- `cd frontend && npm run lint`：通过。

## 人工验收

使用已连接 provider 提交导致 `invalid_structure` 的回复：消息和“本轮上下文”应显示“模型输出未采用”，审计行应显示 `deterministic fallback · invalid_structure`，且页面不应出现该轮“未调用模型”。使用 `not_configured` 提交时，两个来源标签应显示“未调用模型”。打开缺少 `fallback_reason` 的历史降级记录时，两个来源标签应显示“历史事实提纲（调用状态未记录）”，原因和审计行均显示“降级原因未记录”。
