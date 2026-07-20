# Local Production Gate Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Close the existing local production release gate around Redis, durable Worker, data scheduler, readiness diagnostics, and recovery evidence without changing financial or market-data semantics.

**Architecture:** Keep the current Compose topology and fail-closed `/api/ready` service. Add only contract-level checks, process/dependency wiring, and release diagnostics. Verification must distinguish deterministic tests from unavailable host infrastructure.

**Tech Stack:** FastAPI, SQLAlchemy, Redis, Docker Compose v2, POSIX shell release scripts, pytest.

## Global Constraints

- Preserve existing user-auth, score, signal, data-source, and API behavior.
- Do not modify database schema/data, add indexes, add caches, scrape data, or integrate QMT.
- Do not weaken readiness or replace Redis/heartbeats with in-memory or synthetic values.
- Do not reset, clean, or revert unrelated worktree changes.
- Manual file edits use `apply_patch`; reviewers are read-only.

## Task 1: Harden readiness contracts

**Files:** `backend/app/services/production_readiness.py`, `backend/app/core/redis.py`, `backend/tests/test_production_readiness.py`.

1. Inspect heartbeat TTL and Redis failure behavior.
2. Add only missing contract-level behavior so absent/stale heartbeats remain blockers.
3. Add isolated tests for missing Redis, missing heartbeats, and freshness boundaries.
4. Run `python -m pytest tests/test_production_readiness.py -q` and `python -m compileall app` from `backend`.

## Task 2: Verify production process wiring

**Files:** `infra/docker-compose.production.yml`, `infra/.env.production.example`, `scripts/production/preflight.sh`, `scripts/production/release-lib.sh`, and directly related deployment files only if required.

1. Verify API, Worker, scheduler, and migration dependency ordering and restartability.
2. Add only missing health/dependency checks or diagnostics; do not bypass `/api/ready`.
3. Ensure deployment timeout output includes required long-running services and preserves rollback safety.
4. Validate shell syntax and Compose configuration where supported; record exact host blockers otherwise.

## Task 3: Close recovery and operator evidence

**Files:** `scripts/production/deploy.sh`, `scripts/production/restore-backup.sh`, a dated production-readiness report, and a concise operator runbook under `docs/operations/` if needed.

1. Confirm failed deploys, rollback, and backup restore stop/restart Worker and scheduler consistently.
2. Make failure output actionable without leaking secrets.
3. Document liveness, readiness, heartbeat TTL, and market-data freshness.
4. Document exact Linux-host commands and mark them unverified locally when Docker/Redis/VPS are absent.

## Task 4: Verification and release gate report

**Files:** `reports/local-production-gate-20260720.md`, `.superpowers/sdd/local-production-gate-progress.md`.

1. Run affected backend tests and static checks.
2. Run frontend checks only if deployment changes touch frontend build inputs; otherwise record why they were not rerun.
3. Check `git diff --check`, `git status --short`, and available readiness evidence.
4. Report verified, completed with failures, partially completed, or blocked. Never claim public readiness from mocked tests or missing Docker infrastructure.

## Final Validation Commands

```powershell
Set-Location "F:\tools\融资衔 - 副本\backend"
python -m compileall app
python -m pytest tests/test_production_readiness.py -q
Set-Location "F:\tools\融资衔 - 副本"
git diff --check
git status --short
```

On a Linux release host:

```sh
sh scripts/production/preflight.sh
docker compose --env-file infra/.env.production -f infra/docker-compose.production.yml config --quiet
sh scripts/production/deploy.sh
docker compose --env-file infra/.env.production -f infra/docker-compose.production.yml ps
docker compose --env-file infra/.env.production -f infra/docker-compose.production.yml logs --tail=120 backtest-worker data-pipeline-scheduler
```
