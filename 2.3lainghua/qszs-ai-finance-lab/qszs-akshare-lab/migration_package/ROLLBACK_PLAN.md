# 回滚方案

## 数据库回滚

- 迁移前执行 `pg_dump` 备份主项目 DB
- 回滚: `pg_restore` 恢复
- 新增表 (data_quality, snapshots, kline_daily, provider_stats): `DROP TABLE IF EXISTS ... CASCADE`

## API 回滚

- 阶段1: 删除 `GET /api/core-pool/readiness` endpoint
- 阶段2: 删除 `GET /api/stocks/{market}/{code}/*` endpoints
- 阶段3: 删除 `GET /api/reports/*` endpoint
- Git revert 对应 commit

## 前端回滚

- 移除 readiness badge 组件
- 移除 K线图组件
- 移除估值卡片组件
- 恢复非核心池可点击状态 (如有)
- 移除 "数据摘要" tab
- 恢复 "建设中" 占位 (如有 AI/信号/回测入口)

## 报告页回滚

- 删除 report_builder 集成代码
- 恢复原有报告模板

## 只读备份策略

- 迁移前: 全库 pg_dump
- 迁移中: 不做结构变更, 只新增表和数据
- 回滚原则: 新增表可直接 DROP, 不修改主项目已有表
