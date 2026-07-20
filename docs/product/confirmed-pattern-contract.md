# 用户确认长期模式契约

长期模式不是心理标签。正式模式必须同时满足：

- `user_id` 与当前用户一致；
- 至少一个 `evidence_memory_ids` 或 `evidence_reflection_ids`；
- 证据属于当前用户、未删除且已确认；
- 用户编辑并执行确认动作；
- `status=confirmed`、`user_confirmed=true`。

AI 只能提供 `draft`。草稿不得进入上下文。用户可停用 `use_in_future_context`，停用后即使文本仍保留，也不能在后续对话中引用。删除为软删除，证据原文不受影响。
