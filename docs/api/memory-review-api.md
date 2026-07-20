# 复盘与记忆 API

所有端点需要登录，资源查询必须包含当前 `user_id`。跨用户 ID 返回 404 或 400，不泄露资源是否存在。

## 首页和时间线

- `GET /api/memory-review/overview`
- `GET /api/memories?q=&symbol=&memory_type=&emotional_state=&source_type=&confirmed=&date_from=&date_to=&page=&page_size=`

## 复盘任务

- `GET /api/memory-review/tasks`
- `POST /api/memory-review/tasks`
- `GET /api/memory-review/tasks/{id}`
- `POST /api/memory-review/tasks/{id}/start`
- `POST /api/memory-review/tasks/{id}/dismiss`
- `POST /api/memory-review/tasks/{id}/complete`，请求体 `{"reflection_id": 1}`。

完成接口只接受当前用户已确认复盘，并在同一事务中关联任务与复盘。

## 复盘

- `GET /api/reflections`
- `GET/PATCH/DELETE /api/reflections/{id}`
- `POST /api/reflections/draft`
- `POST /api/reflections/{id}/confirm`

草稿创建时固定 `market_snapshot` 与 `data_as_of`。确认需要 `user_conclusion`。

## 长期模式

- `POST /api/confirmed-patterns/drafts`
- `POST /api/confirmed-patterns/{id}/confirm`
- `POST /api/confirmed-patterns/{id}/enable`
- `POST /api/confirmed-patterns/{id}/disable`
- `PATCH/DELETE /api/confirmed-patterns/{id}`

## 周度回顾

- `GET /api/weekly-reflections`
- `POST /api/weekly-reflections/generate`
- `GET/PATCH/DELETE /api/weekly-reflections/{id}`
- `POST /api/weekly-reflections/{id}/confirm`

生成端点使用确定性事实汇总，不在未配置 AI Provider 时伪造 AI 观察。确认后快照不可改写。
