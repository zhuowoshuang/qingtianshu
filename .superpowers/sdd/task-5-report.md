# Task 5 Final Verification Report

## Final status

Status: PASS. The previous release-blocking fallback disclosure defect has been repaired
and independently reviewed CLEAN. No business source code, configuration, migration,
dependency, or test was changed by this verification task; no commit was created. This
task updates only this report. The required frontend build regenerated files within the
already-untracked `frontend/.next-prod/` directory; these are build artifacts, not source
changes.

The prior defect was: a connected provider could be called, its output rejected as
`invalid_structure`, and the rendered fallback incorrectly stated that no model had been
called. The repaired behavior distinguishes output acceptance from provider invocation.

## Fresh automated verification

All commands below were rerun on 2026-07-20. Exit codes are process exit codes.

| Command | Exit | Result |
| --- | ---: | --- |
| `cd backend; python -m compileall app` | 0 | Compiled `app` successfully. |
| `cd backend; python -m pytest tests/test_ai_memory_companion.py tests/test_api_smoke.py -k "conversation or ai or memory" -q` | 0 | `69 passed, 56 deselected, 1 warning` in 22.44s. |
| `cd backend; python -m pytest tests/test_resource_mutation_mapping.py tests/test_public_auth_security.py -q` | 0 | `6 passed, 1 warning` in 7.54s. |
| `cd frontend; npm test -- --run src/app/assistant/__tests__/AssistantPage.test.tsx` | 0 | `1` file and `12` tests passed. |
| `cd frontend; npm run typecheck` | 0 | TypeScript check passed. |
| `cd frontend; npm run lint` | 0 | ESLint passed. |
| `cd frontend; npm run build` | 0 | Next.js production build passed; `/assistant` is included in the route output. |

Both backend pytest runs emitted the same known warning:
`StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead.`
No test failure or additional warning was observed.

## Real browser acceptance

The main agent completed the following real logged-in local browser verification using
the newly registered test user `codex_companion_0720`:

- Provider `deepseek-v4-flash` was connected.
- A real conversation send succeeded.
- A provider response rejected as `invalid_structure` produced a deterministic fallback
  whose content explicitly states: `本内容由本地规则整理，未采用模型输出`.
- The UI label is `事实与复盘提纲（模型输出未采用）` and exposes
  `deterministic fallback · invalid_structure`.
- This accurately distinguishes a provider call whose output was not used from the
  no-provider-call path; it closes the prior misleading disclosure and cost-audit risk.
- At `390x844`, `innerWidth=390` and `document.scrollWidth=385`; there was no
  page-level horizontal overflow.
- Console: `0` errors. One existing Next Image warning reports a missing `sizes`
  property; it did not block the assistant flow.

The real acceptance evidence covers configured-provider invocation, invalid-structure
fallback rendering, send success, and mobile layout. It does not claim general model
quality beyond the tested prompt and response path.

## Legacy data and residual risk

- A separate, old test conversation still contains two messages persisted before the
  repair, with the former misleading no-model-call wording. Those records are visible
  only to that test account; newly created messages use the repaired wording.
- This is historical test data, not a cross-user exposure or a new response defect. If
  the product requires retroactive audit-language consistency, perform a separate,
  scoped, user-isolated data correction with a migration/rollback plan; do not alter
  historical records silently in this verification task.
- No financial calculation, data cutoff, database schema, API compatibility contract, or
  provider configuration was changed by this task. The real provider call may incur its
  normal configured cost; no amount was observed or asserted here.

## Scope review

`git status --short` and `git diff --name-status` show pre-existing dirty source changes
in signals/dashboard-related paths. Their observed source file timestamps predate this
Task 5 rerun. The required build also writes generated dashboard/signals assets under the
pre-existing untracked `.next-prod` directory. This task made no source changes to
signals, dashboard, QMT, or other out-of-scope modules; file time and task reports cannot
reliably attribute the original dirty worktree changes to an earlier individual.

## Recommendation

Task 5 verification is complete and passes for the repaired fallback disclosure contract.
Keep the existing Starlette/httpx deprecation and Next Image `sizes` warning in the normal
maintenance backlog. Treat any optional historical-message correction as a separate
data-governance work package, not as a reason to block the verified new-message flow.
