# Local Production Gate Design

## Objective

Close the local production release gate for the existing deployment topology without changing financial calculations, score semantics, market-data contents, QMT behavior, or public product scope.

The gate must prove that PostgreSQL, authenticated Redis, the async backtest Worker, the data-pipeline scheduler, and current market-data freshness are real and durable. If any condition is false, readiness remains HTTP 503 with an actionable blocker. No fallback to memory Redis, empty data, or synthetic heartbeat is allowed in production.

## Scope

Included: readiness contract tests, Compose dependency wiring, preflight and recovery diagnostics, and a dated verification report.

Excluded: database schema/data changes, indexes, caches, score or signal changes, QMT integration, market-data scraping, and any weakening of `/api/ready`.

## Design Decisions

1. `/api/health` remains liveness/dependency visibility; `/api/ready` remains the fail-closed release gate.
2. Redis heartbeat keys with TTL are the only evidence of a live Worker or scheduler. A stale key is equivalent to a stopped process.
3. Compose remains the process supervisor. Long-running services must be included in deployment, rollback, backup-restore, and readiness diagnostics.
4. Tests may stub dependencies to exercise contracts, but test evidence is not operational readiness.
5. Local Windows verification must report absent Docker/Redis/VPS infrastructure instead of substituting mocks.

## Acceptance Criteria

- A healthy Compose deployment starts API, Worker, scheduler, frontend, and backup services with dependency ordering.
- Missing or stale Worker/scheduler heartbeats keep `/api/ready` at 503 until a fresh heartbeat is observed.
- Redis outage keeps readiness at 503 and never promotes an in-memory backend in production.
- Deployment timeout output includes API, Worker, scheduler, and frontend status/logs.
- Backend readiness tests cover the failure contracts.
- The final report separates code/test evidence from unavailable host evidence.
