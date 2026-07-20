# Data Freshness Closed Loop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build an A-share end-of-day pipeline that reaches a quality-gated database snapshot and makes committed resource changes visible to signed-in users within three seconds, with a fifteen-second polling fallback.

**Architecture:** Keep the existing modular monolith. Add persistent resource versions beside the existing `DataPipelineRun`, publish committed changes through Redis Streams, expose authenticated status/event APIs, and let one frontend coordinator refresh only pages that depend on changed resources. Replace the production call to the legacy per-symbol refresh function with a batch-by-trading-date provider adapter and bounded retry scheduler.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, Redis Streams, APScheduler, Next.js 14, React, TypeScript, Vitest, Pytest.

## Global Constraints

- A-share only; no Hong Kong data in the formal flow.
- Latest completed trading session only; no intraday real-time claim.
- Minimum formal price coverage is 98%; failed gates keep the last successful snapshot.
- Redis is mandatory in public production, but tests use deterministic in-memory fakes.
- All schema changes use Alembic expand-style migrations.
- Private events include and enforce `user_id`; no cross-user cache or event reuse.
- Existing APIs remain compatible; new fields and routes are additive.
- No new message broker, microservice, ML platform, or unlicensed scraping source.
- The current workspace intentionally has no clean Git history; record checkpoints in the plan and do not create commits.

---

### Task 1: Persistent resource versions and freshness status

**Files:**
- Create: `backend/app/models/data_resource_version.py`
- Create: `backend/app/services/data_freshness.py`
- Create: `backend/app/api/data_runtime.py`
- Create: `backend/alembic/versions/f7b8c9d0e1a2_data_freshness_resources.py`
- Modify: `backend/app/models/data_pipeline_run.py`
- Modify: `backend/app/models/__init__.py`
- Modify: `backend/app/main.py`
- Modify: `backend/app/db/migration_guard.py`
- Test: `backend/tests/test_data_freshness_contract.py`

**Interfaces:**
- Produces `advance_resource_version(db, resource_name, data_as_of, pipeline_run_id, payload_digest, user_id=None) -> DataResourceVersion`.
- Produces `build_data_status(db, now=None) -> dict`.
- Produces authenticated `GET /api/data/status`.
- `DataResourceVersion` has a unique `(resource_name, owner_key)` scope, optional `user_id`, and a monotonic integer `version`; public rows use `owner_key="public"` so SQL NULL semantics cannot create duplicate public versions.

- [ ] **Step 1: Write failing persistence and status tests**

```python
def test_resource_version_increments_in_one_owner_scope(db):
    first = advance_resource_version(db, "market-data", date(2026, 7, 17), 1, "a")
    second = advance_resource_version(db, "market-data", date(2026, 7, 17), 2, "b")
    assert first.version == 1
    assert second.version == 2

def test_status_reports_stale_completed_session(db):
    seed_calendar(db, open_dates=[date(2026, 7, 16), date(2026, 7, 17)])
    seed_prices(db, trade_date=date(2026, 7, 15))
    status = build_data_status(db, now=datetime(2026, 7, 18, 9, 0))
    assert status["state"] == "stale"
    assert status["target_session"] == "2026-07-17"
    assert status["latest_successful_session"] == "2026-07-15"
```

- [ ] **Step 2: Verify RED**

Run: `python -m pytest tests/test_data_freshness_contract.py -q`

Expected: collection fails because `app.services.data_freshness` and `DataResourceVersion` do not exist.

- [ ] **Step 3: Add model, migration, status service and router**

```python
class DataResourceVersion(Base):
    __tablename__ = "data_resource_versions"
    id = Column(Integer, primary_key=True)
    resource_name = Column(String(80), nullable=False)
    owner_key = Column(String(100), nullable=False, default="public")
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    version = Column(Integer, nullable=False, default=1)
    data_as_of = Column(Date, nullable=True)
    pipeline_run_id = Column(Integer, ForeignKey("data_pipeline_runs.id"), nullable=True)
    payload_digest = Column(String(128), nullable=True)
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
```

The migration also expands `data_pipeline_runs` with `request_id`, `coverage_json`, `next_retry_at`, and `stage_started_at`. Set the application schema guard to revision `f7b8c9d0e1a2`.

```python
@router.get("/status")
def data_status(db: Session = Depends(get_db), _user=Depends(get_current_user)):
    return build_data_status(db)
```

- [ ] **Step 4: Verify GREEN and migration round trip**

Run:

```powershell
python -m pytest tests/test_data_freshness_contract.py -q
Copy-Item stock_agent.db tmp/data-freshness-migration.db
$env:DATABASE_URL='sqlite:///./tmp/data-freshness-migration.db'
alembic upgrade head
alembic downgrade f6a7b8c9d0e1
alembic upgrade head
Remove-Item Env:DATABASE_URL
```

Expected: tests pass; upgrade, downgrade, and re-upgrade exit 0 without changing the original database.

- [ ] **Step 5: Record checkpoint**

Record the changed files and verification output in `reports/data-freshness-command-log.txt`; do not create a Git commit in this history-free workspace.

---

### Task 2: Redis resource event stream and authenticated replay

**Files:**
- Create: `backend/app/services/resource_events.py`
- Modify: `backend/app/core/redis.py`
- Modify: `backend/app/api/data_runtime.py`
- Test: `backend/tests/test_resource_event_stream.py`

**Interfaces:**
- Produces `publish_resource_event(event: ResourceEvent) -> str | None` after database commit.
- Produces `read_resource_events(last_event_id, user_id, resources, block_ms) -> list[ResourceEvent]`.
- Produces authenticated streaming `GET /api/resources/stream?resources=market-data,candidates`.

- [ ] **Step 1: Write failing stream and user isolation tests**

```python
def test_private_event_is_only_visible_to_owner(fake_stream):
    publish_resource_event(ResourceEvent(resource="reports", version=2, user_id=11))
    assert len(read_resource_events("0-0", 11, {"reports"}, 0)) == 1
    assert read_resource_events("0-0", 12, {"reports"}, 0) == []

def test_public_market_event_is_visible_to_all_users(fake_stream):
    publish_resource_event(ResourceEvent(resource="market-data", version=3))
    assert read_resource_events("0-0", 11, {"market-data"}, 0)[0].version == 3
```

- [ ] **Step 2: Verify RED**

Run: `python -m pytest tests/test_resource_event_stream.py -q`

Expected: collection fails because `app.services.resource_events` does not exist.

- [ ] **Step 3: Implement Redis Stream helpers and SSE serialization**

```python
RESOURCE_EVENT_STREAM = "resource-events"

def append_resource_event(fields: dict[str, str], maxlen: int = 10000) -> str:
    client = require_redis("resource event stream")
    return str(client.xadd(RESOURCE_EVENT_STREAM, fields, maxlen=maxlen, approximate=True))

def read_resource_event_rows(last_id: str, block_ms: int = 15000):
    client = require_redis("resource event stream")
    return client.xread({RESOURCE_EVENT_STREAM: last_id}, count=100, block=block_ms)
```

The SSE generator emits `id`, `event: resource-changed`, and one JSON `data` line. It sends a heartbeat comment when no row arrives. It filters private rows before yielding.

- [ ] **Step 4: Verify GREEN**

Run: `python -m pytest tests/test_resource_event_stream.py -q`

Expected: all tests pass, including public/private filtering and replay from the last event ID.

- [ ] **Step 5: Record checkpoint**

Append commands and results to `reports/data-freshness-command-log.txt`.

---

### Task 3: Batch A-share ingestion, coverage gate and retry scheduler

**Files:**
- Create: `backend/app/services/a_share_batch_ingestion.py`
- Modify: `backend/app/services/data_pipeline.py`
- Modify: `backend/app/commands/run_data_pipeline_scheduler.py`
- Modify: `infra/docker-compose.production.yml`
- Test: `backend/tests/test_a_share_batch_pipeline.py`
- Test: `backend/tests/test_data_pipeline_scheduler.py`

**Interfaces:**
- Produces `fetch_a_share_daily_batch(session_date) -> BatchFetchResult` using the configured Tushare `daily` endpoint by `trade_date`.
- Produces `validate_batch(rows, active_universe) -> BatchQualityResult` with a 0.98 threshold.
- Produces `upsert_daily_batch(db, rows, lineage) -> BatchWriteResult`.
- `run_daily_data_pipeline` accepts an injected fetcher for deterministic tests and publishes only after all database stages commit.

- [ ] **Step 1: Write failing batch, quality and publish-order tests**

```python
def test_batch_coverage_below_threshold_does_not_generate_candidates(db):
    seed_active_stocks(db, 100)
    result = run_daily_data_pipeline(db_factory=db_factory(db), fetcher=lambda _: rows_for(97))
    assert result["status"] == "partial"
    assert result["coverage"]["ratio"] == pytest.approx(.97)
    assert candidate_count(db) == 0

def test_completed_batch_advances_versions_before_event_publish(db, event_spy):
    seed_active_stocks(db, 100)
    result = run_daily_data_pipeline(db_factory=db_factory(db), fetcher=lambda _: rows_for(100))
    assert result["status"] == "completed"
    assert event_spy.events[0].version == resource_version(db, "market-data")
```

- [ ] **Step 2: Verify RED**

Run: `python -m pytest tests/test_a_share_batch_pipeline.py tests/test_data_pipeline_scheduler.py -q`

Expected: tests fail because the batch service and injected pipeline boundaries do not exist.

- [ ] **Step 3: Implement the batch provider and quality gate**

```python
def fetch_a_share_daily_batch(session_date: date) -> BatchFetchResult:
    result = safe_call_tushare_api("daily", trade_date=session_date.strftime("%Y%m%d"))
    if not result.ok:
        raise ProviderNotReady(result.error or "daily batch unavailable")
    return normalize_daily_rows(result.data, session_date=session_date, source="tushare_daily")

def passes_price_gate(eligible: int, valid: int) -> bool:
    return eligible > 0 and valid / eligible >= 0.98
```

Use one database writer transaction with dialect-specific upsert. Do not call `seed.refresh_daily()` from the formal pipeline.

- [ ] **Step 4: Implement bounded scheduler retries**

Create an interval job every five minutes. It exits quickly outside trading days or the 15:20-19:00 window, and it coalesces duplicate runs by pipeline idempotency key. Add a startup reconciliation call. Keep the Docker scheduler as the only production scheduler; leave the API-process scheduler disabled.

- [ ] **Step 5: Verify GREEN**

Run: `python -m pytest tests/test_a_share_batch_pipeline.py tests/test_data_pipeline_scheduler.py tests/test_online_outcome_backfill.py -q`

Expected: all tests pass; a 97% batch remains partial, a 100% batch completes, and duplicate attempts do not duplicate price rows or candidates.

- [ ] **Step 6: Record checkpoint**

Append commands and results to `reports/data-freshness-command-log.txt`.

---

### Task 4: Frontend resource coordinator and immediate write visibility

**Files:**
- Create: `frontend/src/lib/resourceSync.ts`
- Create: `frontend/src/components/data/ResourceSyncProvider.tsx`
- Create: `frontend/src/components/data/DataFreshnessBar.tsx`
- Modify: `frontend/src/lib/useResourceAutoRefresh.ts`
- Modify: `frontend/src/lib/api.ts`
- Modify: `frontend/src/app/layout.tsx`
- Modify: `frontend/src/app/dashboard/page.tsx`
- Modify: `frontend/src/app/candidates/page.tsx`
- Modify: `frontend/src/app/research-list/page.tsx`
- Modify: `frontend/src/app/backtest/page.tsx`
- Modify: `frontend/src/app/reports/page.tsx`
- Modify: `frontend/src/app/tracking/page.tsx`
- Modify: `frontend/src/app/memories/page.tsx`
- Modify: `frontend/src/app/assistant/page.tsx`
- Test: `frontend/src/lib/__tests__/resourceSync.test.ts`
- Test: `frontend/src/components/data/__tests__/DataFreshnessBar.test.tsx`

**Interfaces:**
- Produces `subscribeToResources(resources, callback) -> unsubscribe`.
- Produces `useResourceAutoRefresh(refresh, { resources, disabled, fallbackIntervalMs: 15000 })`.
- Produces `getDataStatus() -> DataStatusResponse`.

- [ ] **Step 1: Write failing event coalescing, fallback and status rendering tests**

```typescript
it("coalesces multiple changed resources into one refresh", async () => {
  const refresh = vi.fn();
  const unsubscribe = subscribeToResources(["market-data", "scores"], refresh);
  emitResourceForTest("market-data", 2);
  emitResourceForTest("scores", 4);
  await vi.advanceTimersByTimeAsync(300);
  expect(refresh).toHaveBeenCalledTimes(1);
  unsubscribe();
});

it("keeps the last successful date visible while syncing", () => {
  render(<DataFreshnessBar status={{ state:"syncing", latest_successful_session:"2026-07-15", target_session:"2026-07-17", progress:42 }} />);
  expect(screen.getByText(/继续显示 2026-07-15/)).toBeInTheDocument();
});
```

- [ ] **Step 2: Verify RED**

Run: `npm test -- --run src/lib/__tests__/resourceSync.test.ts src/components/data/__tests__/DataFreshnessBar.test.tsx`

Expected: tests fail because the resource coordinator and freshness component do not exist.

- [ ] **Step 3: Implement one authenticated fetch-stream coordinator**

```typescript
export type ResourceEvent = { id:string; resource:string; version:number; user_id?:number|null; changed_at:string };

export function subscribeToResources(resources: string[], callback: (event: ResourceEvent) => void) {
  return coordinator.subscribe(new Set(resources), callback);
}
```

The coordinator opens one `fetch` stream using the current bearer token, persists the last event ID in session storage, retries with bounded exponential backoff, emits a local `resource-changed` event, and never logs tokens.

- [ ] **Step 4: Integrate resource dependencies and freshness bar**

Each listed page registers only its design-specified resources. Existing page data remains rendered while background requests run. All POST/PATCH/DELETE calls continue broadcasting a local event, and successful pages merge returned objects before background validation.

- [ ] **Step 5: Verify GREEN**

Run:

```powershell
npm test -- --run src/lib/__tests__/resourceSync.test.ts src/components/data/__tests__/DataFreshnessBar.test.tsx src/app/candidates/__tests__ src/app/research-list/__tests__ src/app/tracking/__tests__ src/app/reports/__tests__
npm run typecheck
```

Expected: event tests and affected page tests pass; TypeScript exits 0.

- [ ] **Step 6: Record checkpoint**

Append commands and results to `reports/data-freshness-command-log.txt`.

---

### Task 5: Readiness, deployment and end-to-end verification

**Files:**
- Modify: `backend/app/services/production_readiness.py`
- Modify: `backend/tests/test_production_readiness.py`
- Modify: `docs/production-public-deployment.md`
- Create: `reports/data-freshness-final-validation.md`
- Create: `reports/data-freshness-e2e-results.json`

**Interfaces:**
- Readiness returns blockers for stale formal data, missing scheduler heartbeat, missing Redis, and failed latest pipeline.
- Browser acceptance proves resource propagation without manual refresh.

- [ ] **Step 1: Write failing readiness tests**

```python
def test_readiness_blocks_when_latest_completed_session_is_stale(db, redis_ready):
    seed_formal_data(db, date(2026, 7, 15))
    seed_calendar(db, date(2026, 7, 17))
    result = build_production_readiness(db)
    assert "formal_data_stale" in {item["code"] for item in result["blockers"]}
```

- [ ] **Step 2: Verify RED, implement readiness, verify GREEN**

Run: `python -m pytest tests/test_production_readiness.py -q`

Expected before implementation: stale blocker assertion fails. After implementation: all readiness tests pass.

- [ ] **Step 3: Run release-level automated verification**

Run:

```powershell
python -m compileall -q app
python -m pytest -q
npm test -- --run
npm run typecheck
npm run build
```

Record pass, fail, skip, warning, exit code, and duration. Do not hide existing failures.

- [ ] **Step 4: Run isolated data propagation acceptance**

Start PostgreSQL/Redis/API/frontend/scheduler with the production compose configuration and an isolated database. Import one new trading session, wait on the pipeline status condition, and verify an authenticated browser changes from the old date to the new date without reload. Then interrupt the stream and verify the fifteen-second fallback. Use two users to verify private event isolation.

- [ ] **Step 5: Validate rollback path**

Disable the scheduler and stream feature flags, confirm the latest successful snapshot remains readable, downgrade the isolated database to `f6a7b8c9d0e1`, then re-upgrade to head.

- [ ] **Step 6: Write final evidence**

Write exact commands, timings, coverage, resource versions, browser results, Redis state, remaining blockers, and public-release status to `reports/data-freshness-final-validation.md` and `reports/data-freshness-e2e-results.json`.
