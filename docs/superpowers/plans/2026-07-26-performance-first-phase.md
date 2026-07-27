# Performance First Phase Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reduce avoidable web-request latency and background resource contention while preserving financial data semantics and public API compatibility.

**Architecture:** Keep FastAPI, SQLite, Redis and the current worker topology. Add request timing at the ASGI boundary, turn the background loop into a staggered, non-reentrant scheduler, and make the dashboard aggregate response the only automatic initial page request. Preserve every existing module endpoint and use existing structured background-job records instead of introducing a monitoring platform.

**Tech Stack:** Python 3.12/3.11, FastAPI, pytest, SQLite WAL, vanilla JavaScript.

## Global Constraints

- Do not change financial formulas, source metadata, data freshness semantics, permissions, or existing response contracts.
- Do not add a dependency or database migration in this phase.
- Do not log request bodies, session tokens, credentials, or private portfolio data.
- Preserve individual dashboard endpoints for compatibility and explicit card refresh.
- Validate each behavior with a failing test before its implementation.

---

## File Structure

- Modify `app/main.py`: register bounded request timing middleware and preserve `X-Request-ID` propagation.
- Modify `app/services/background.py`: introduce deterministic initial delays and same-job exclusion.
- Modify `app/static/high-fidelity-demo.js`: remove automatic module fan-out after a dashboard aggregate response.
- Modify `tests/test_api.py`: assert timing middleware's public request-id behavior without asserting private logs.
- Modify `tests/test_background_schedule.py`: assert initial scheduling and reentrancy rules through extracted scheduler helpers.
- Modify `tests/test_today_dashboard_frontend.py`: assert the frontend does not automatically invoke the recovery fan-out.

### Task 1: Request timing middleware

**Files:**
- Modify: `app/main.py`
- Modify: `tests/test_api.py`

**Interfaces:**
- Produces: `X-Request-ID` response header for every non-streaming and streaming request.
- Produces: a standard-library logger event with `request_id`, `method`, `path`, `status_code`, and `duration_ms`; no request body or authorization data.

- [ ] **Step 1: Write the failing test**

```python
def test_request_timing_middleware_returns_request_id(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.headers["X-Request-ID"]
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `py -3.12 -m pytest tests/test_api.py::test_request_timing_middleware_returns_request_id -v`

Expected: FAIL because `/health` does not currently attach `X-Request-ID`.

- [ ] **Step 3: Write the minimal implementation**

```python
@app.middleware("http")
async def log_request_timing(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or str(uuid4())
    started = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    logger.info("http_request_completed", extra={
        "request_id": request_id,
        "method": request.method,
        "path": request.url.path,
        "status_code": response.status_code,
        "duration_ms": round((time.perf_counter() - started) * 1000, 2),
    })
    return response
```

Use only path and method in the event; do not add query parameters or headers to logs.

- [ ] **Step 4: Run the focused test and existing API tests**

Run: `py -3.12 -m pytest tests/test_api.py -v`

Expected: PASS.

### Task 2: Staggered, non-reentrant background schedule

**Files:**
- Modify: `app/services/background.py`
- Modify: `tests/test_background_schedule.py`

**Interfaces:**
- Produces: `BackgroundScheduler._initial_due_at(now: float) -> dict[str, float]`.
- Produces: `BackgroundScheduler._run_job(job_name, function) -> dict[str, Any] | None`, returning `None` when the same job is already running.
- Consumes: existing `Database.start_background_job` and `Database.finish_background_job` contracts without schema changes.

- [ ] **Step 1: Write the failing tests**

```python
def test_initial_due_times_do_not_start_every_job_at_once():
    due = BackgroundScheduler._initial_due_at(100.0)
    assert due["market_intraday_refresh"] == 100.0
    assert due["stock_research_reports_refresh"] > 100.0
    assert len(set(due.values())) > 1

def test_running_job_is_skipped_without_second_database_write(scheduler):
    scheduler._running_jobs.add("li_zong_strategy_refresh")
    assert scheduler._run_job("li_zong_strategy_refresh", lambda: {"status": "ok"}) is None
    assert scheduler.database.started_jobs == []
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `py -3.12 -m pytest tests/test_background_schedule.py -v`

Expected: FAIL because the helper and running-job guard do not exist.

- [ ] **Step 3: Write the minimal implementation**

```python
def _initial_due_at(self, now: float) -> dict[str, float]:
    return {name: now + offset for name, offset in _INITIAL_JOB_DELAYS.items()}

def _run_job(self, job_name: str, function: Callable[[], dict[str, Any]]) -> dict[str, Any] | None:
    with self._jobs_lock:
        if job_name in self._running_jobs:
            self._skipped_running_jobs[job_name] = self._skipped_running_jobs.get(job_name, 0) + 1
            return None
        self._running_jobs.add(job_name)
    job_id = self.database.start_background_job(job_name)
    try:
        summary = function()
        self.database.finish_background_job(job_id, "completed", summary=summary)
        return summary
    except Exception as exc:
        self.database.finish_background_job(
            job_id,
            "failed",
            error=f"{type(exc).__name__}: {exc}",
        )
        return None
    finally:
        with self._jobs_lock:
            self._running_jobs.discard(job_name)
```

Define this complete delay map next to `SHANGHAI_TIMEZONE`:

```python
_INITIAL_JOB_DELAYS = {
    "market_intraday_refresh": 0,
    "data_quality_audit": 15,
    "a_share_information_refresh": 30,
    "market_pulse_article": 60,
    "market_news_refresh": 90,
    "a_share_filing_refresh": 120,
    "business_structure_refresh": 150,
    "shareholder_structure_refresh": 180,
    "analyst_expectations_refresh": 210,
    "a_share_fundamentals_refresh": 240,
    "us_equity_fundamentals_refresh": 270,
    "earnings_quality_refresh": 300,
    "financial_drivers_refresh": 330,
    "peer_valuation_refresh": 360,
    "outlook_calibration_refresh": 390,
    "stock_research_reports_refresh": 420,
    "research_outcomes_backfill": 450,
    "evidence_tasks_process": 480,
    "li_zong_strategy_refresh": 510,
}
```

Initialize `self._jobs_lock`, `self._running_jobs`, and `self._skipped_running_jobs` in `__init__`. In `_loop`, obtain `due = self._initial_due_at(time.monotonic())` once, use `due[job_name]` instead of `0.0` for each initial deadline, and retain existing interval minimums after each run. Add `skipped_running_jobs` to `status()` for observability without changing public task records.

- [ ] **Step 4: Run focused scheduler tests**

Run: `py -3.12 -m pytest tests/test_background_schedule.py -v`

Expected: PASS.

### Task 3: Eliminate automatic dashboard fan-out

**Files:**
- Modify: `app/static/high-fidelity-demo.js`
- Modify: `tests/test_today_dashboard_frontend.py`

**Interfaces:**
- Preserves: `window.QSReloadTodayDashboard()` and `window.QSReloadTodayCard(cardName)`.
- Changes: aggregate response incompleteness renders a status message but does not call every module loader automatically.

- [ ] **Step 1: Write the failing static behavior test**

```python
def test_today_dashboard_does_not_auto_fan_out_missing_modules():
    assert "todayModuleNeedsRefresh" not in JS
    assert "recoveryKeys.map(function(key){return todayLoaders[key]()})" not in JS
    assert "window.QSReloadTodayCard" in JS
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `py -3.12 -m pytest tests/test_today_dashboard_frontend.py::test_today_dashboard_does_not_auto_fan_out_missing_modules -v`

Expected: FAIL because the existing frontend computes `recoveryKeys` and calls every matching loader.

- [ ] **Step 3: Write the minimal implementation**

```javascript
window.QSReloadTodayDashboard=function(){
  var status=$('#todayDataStatus');
  if(status)status.textContent='正在更新市场数据…';
  return Promise.resolve(window.QSTodayAPI.fetchDashboard()).then(function(payload){
    window.QSUpdateTodayDashboard(payload);
    renderTodayDataStatus(payload,[]);
    return payload;
  }).catch(function(error){
    if(status)status.textContent='市场聚合数据暂不可用：'+error.message;
    throw error;
  });
};
```

Retain `todayLoaders` for explicit per-card refresh and periodic index refresh; remove only the aggregate-response recovery fan-out and its full-module fallback.

- [ ] **Step 4: Run focused frontend tests**

Run: `py -3.12 -m pytest tests/test_today_dashboard_frontend.py tests/test_today_dashboard.py -v`

Expected: PASS.

### Task 4: Cross-cutting regression verification

**Files:**
- Modify: none unless a failing regression exposes a defect in Tasks 1-3.

**Interfaces:**
- Verifies all retained routes and dashboard contracts remain available.

- [ ] **Step 1: Run affected test suite**

Run: `py -3.12 -m pytest tests/test_api.py tests/test_background_schedule.py tests/test_today_dashboard.py tests/test_today_dashboard_frontend.py -v`

Expected: PASS.

- [ ] **Step 2: Run packaging and syntax verification**

Run: `py -3.12 -m compileall app`

Expected: exit code 0.

- [ ] **Step 3: Review changed paths and manually verify dashboard behavior**

Run: `git diff -- app/main.py app/services/background.py app/static/high-fidelity-demo.js tests/test_api.py tests/test_background_schedule.py tests/test_today_dashboard_frontend.py`

Expected: only scoped observability, scheduler, dashboard, and test changes. If Git metadata remains unavailable, inspect the named files directly and report that limitation.
