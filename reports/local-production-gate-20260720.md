# Local Production Gate Validation

Date: 2026-07-20
Status: `partially_completed`

## Scope

This round closed the existing local release-gate work around authenticated Redis, durable Worker/scheduler heartbeats, deployment diagnostics, rollback, and backup recovery. It did not change score calculations, signal semantics, database schema/data, indexes, caches, QMT, or market-data contents.

## Changes

### Readiness

- `backend/app/services/production_readiness.py` now treats Redis failure while reading Worker/scheduler heartbeats as `redis_unavailable` and keeps both process blockers present. Missing or expired heartbeat keys remain `durable_worker_missing` and/or `data_pipeline_scheduler_missing`.
- `backend/tests/test_production_readiness.py` adds coverage for Redis loss during heartbeat lookup and missing/expired heartbeat values.

### Release and recovery

- `scripts/production/release-lib.sh` now has a shared runtime-service check for API, backtest Worker, scheduler, and frontend. Readiness still calls `/api/ready`; the runtime check does not replace it.
- `scripts/production/deploy.sh` and `scripts/production/rollback-release.sh` wait for readiness and verify required services before marking the release successful.
- `scripts/production/restore-backup.sh` runs preflight, stops the same runtime set before restore, restarts Worker/scheduler with the application, and keeps traffic closed when readiness fails.
- `docs/operations/production-recovery-runbook.md` documents heartbeat TTLs, readiness versus liveness, restricted diagnostics, rollback, and restore boundaries.
- `reports/production-recovery-operator-evidence-20260720.md` records the operational evidence boundary.

Task 2 found the existing Compose topology already has the required dependency ordering and `restart: unless-stopped` configuration, so no Compose file change was necessary.

## Verification

| Command | Result |
| --- | --- |
| `python -m compileall app` | PASS |
| `python -m pytest tests/test_production_readiness.py -q` | PASS: 8 passed |
| `python -m pytest tests/test_deployment_runtime_contract.py -q` | PASS: 15 passed after rollback contract fix |
| `python -m pytest tests/test_deployment_runtime_contract.py tests/test_production_readiness.py -q` | PASS: 23 passed |
| `git diff --check` | PASS; only pre-existing CRLF normalization warnings |
| Docker Compose runtime start/readiness | NOT RUN: Docker Engine and Docker Compose are not installed on this Windows host |
| POSIX shell syntax / Linux failure-recovery rehearsal | NOT RUN: `sh`/Bash are not installed locally |
| Public URL, TLS, external monitoring, real Redis TTL expiry | NOT VERIFIED: requires the real Linux release host and authorized production configuration |

## Data and migration impact

No database migration, schema change, data rewrite, backup restore, index, or production database command was executed. Existing release scripts retain forward-only migration and explicit backup/restore confirmation behavior. The added readiness logic is fail-closed and does not create synthetic data or heartbeats.

## Git boundary

The plan/spec commit is `25bbd71`. The repository also contains extensive pre-existing modified and untracked files from earlier product rounds, including backend models/services, frontend pages, migrations, reports, and deployment assets. They were not reverted or cleaned. Task-specific files are listed above; the final `git status --short` must be interpreted against that pre-existing baseline.

## Remaining release blockers

This work is not a public production deployment. A real Linux Docker host still needs to run preflight, Compose config validation, deployment, `/api/ready`, heartbeat expiry/recovery, rollback, backup restore, TLS/domain checks, authorized data-source checks, and external monitoring validation. Until those are completed, `/api/ready` is expected to remain 503 whenever Redis, Worker/scheduler heartbeats, or market-data freshness are not genuinely available.

## Final conclusion

`partially_completed`: the code-level readiness and release-recovery contracts are implemented and the affected backend tests pass, but real container/runtime and public-host acceptance could not be performed on this machine. This is not a claim that the product is publicly live or production-ready.
