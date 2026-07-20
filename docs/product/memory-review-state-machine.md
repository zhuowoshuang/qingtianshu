# 复盘与记忆状态机

## MemoryReviewTask

合法主路径：

`pending -> in_progress -> completed`

其他路径：

- `pending|in_progress -> dismissed`
- 任意非归档状态可由维护流程进入 `archived`，但不删除来源记忆。
- `completed` 必须提供同一用户、已确认的 `ReflectionSession`。
- 重复创建同一用户、同一来源、同一任务类型的活跃任务时复用原任务。

## ReflectionSession

`draft -> confirmed -> deleted`

- `draft` 不进入完成统计。
- 确认必须包含用户结论；AI 不能代替用户确认。
- 确认时保存的客观数据快照保持不可变。
- 已确认复盘不原地改写；需要补充时创建新复盘。

## UserConfirmedPattern

`draft -> confirmed <-> disabled -> deleted`

- 草稿必须关联当前用户的已确认记忆或复盘证据。
- 无证据不得确认。
- 只有 `confirmed + user_confirmed + use_in_future_context` 可进入未来 AI 上下文。
- `disabled` 与 `deleted` 均不能被上下文检索。

## WeeklyReflection

`draft -> confirmed -> archived`

- 草稿可编辑；确认时复制 `draft_json` 到 `confirmed_json`。
- 已确认快照不可修改。
- 同一用户、日期区间只允许一份活跃草稿；重复生成复用原草稿。
