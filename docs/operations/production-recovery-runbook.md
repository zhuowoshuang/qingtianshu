# Production Recovery Runbook

## Scope

This runbook covers versioned application rollback and PostgreSQL backup restore. It does not perform Alembic downgrade or an automatic database restore during a failed deployment. Database migrations must remain backward-compatible with the previous application release; incompatible changes require a forward repair.

The runtime set is `api`, `backtest-worker`, `data-pipeline-scheduler`, and `frontend`. A successful recovery requires all four containers to be running and `/api/ready` to return success. The readiness gate also requires authenticated Redis, a current backtest-worker heartbeat (TTL 30 seconds), a current data-pipeline-scheduler heartbeat (TTL 45 seconds), and current market-data freshness. Do not reopen public traffic from a container-running result alone.

## Failed Deployment And Rollback

`deploy.sh` creates a verified backup before mutation. If a later migration, startup, or readiness check fails and a previous release exists, it invokes the rollback script for that release. The deploy command still exits non-zero even when the application image rollback succeeds. The failed deployment does not downgrade or restore PostgreSQL automatically.

```sh
export RELEASE_VERSION=2026.07.20.2
sh scripts/production/deploy.sh
```

Manual application-image rollback uses an explicit version and confirmation gate:

```sh
CONFIRM_ROLLBACK=ROLLBACK sh scripts/production/rollback-release.sh 2026.07.20.1
```

## Backup Restore

Restore validates the dump catalog and checksum before stopping Caddy, API, Worker, Scheduler, frontend, and backup writer. It then restores PostgreSQL, runs forward migrations, starts the same runtime set, and waits for readiness plus container liveness. If restore fails before restart, those services intentionally remain stopped because starting against a partially restored database is unsafe.

```sh
CONFIRM_RESTORE=RESTORE sh scripts/production/restore-backup.sh infra/backups/qingshu_YYYYMMDD_HHMMSS.dump
```

## Restricted Diagnostics

Run these commands only in a restricted operator session. Do not paste raw container logs into tickets or chat, because application or provider failures may contain sensitive request context. The release scripts intentionally print service state but do not stream container logs automatically.

```sh
docker compose --env-file infra/.env.production -f infra/docker-compose.production.yml ps
docker compose --env-file infra/.env.production -f infra/docker-compose.production.yml logs --tail=120 backtest-worker data-pipeline-scheduler
docker compose --env-file infra/.env.production -f infra/docker-compose.production.yml exec -T api python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/api/ready', timeout=5).status)"
```

Confirm that `/api/ready` succeeds only after the two heartbeat TTL windows have elapsed. If it remains blocked, keep public traffic closed and remediate the specific readiness blocker, including market-data freshness, before retrying recovery.

## Verification Boundary

The commands above must be rehearsed on the Linux production host with Docker Engine, Docker Compose v2, Redis, and the real VPS configuration. They are not verified by the local Windows host when those dependencies are unavailable.
