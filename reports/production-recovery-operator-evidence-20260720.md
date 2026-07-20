# Production Recovery Operator Evidence - 2026-07-20

## Status

`partially_completed`

## Static Evidence

- Deployment starts `api`, `backtest-worker`, `data-pipeline-scheduler`, `frontend`, `postgres-backup`, and `caddy`, then requires API readiness and running-state verification for API, Worker, Scheduler, and frontend.
- Automatic and manual rollback restart `api`, `backtest-worker`, `data-pipeline-scheduler`, `frontend`, and `caddy`, then use the same readiness and running-state verification.
- Backup restore stops Caddy, API, Worker, Scheduler, frontend, and backup writer before the database mutation. After a successful restore and forward migration, it starts API, Worker, Scheduler, frontend, backup writer, and Caddy, then uses the same readiness and running-state verification.
- `/api/ready` remains the authoritative readiness gate for Redis availability, Worker heartbeat (30 seconds), Scheduler heartbeat (45 seconds), and market-data freshness. Container running state alone is not treated as recovery success.
- Failure output provides `docker compose ps` state and does not stream container logs. Automatic log output is disabled to avoid exposing secrets.

## Local Validation

- A pre-change static contract check failed as expected because the shared runtime readiness function and its three callers did not exist.
- Docker runtime rehearsal is not executed on this Windows host when Docker Engine or Docker Compose v2 is unavailable. The Linux-host commands and safety boundary are documented in `docs/operations/production-recovery-runbook.md`.

## Remaining Release Gate

Run a controlled failed deployment, manual rollback, and backup restore on the Linux release host. Capture only redacted command status, release ledger metadata, container state, and `/api/ready` result. Do not copy environment files, provider tokens, passwords, or raw logs into evidence.
