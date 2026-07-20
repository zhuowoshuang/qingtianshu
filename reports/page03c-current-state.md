# PAGE-03C current-state audit

## Scope and visual references

- Formal route: `/backtest`
- Explicit preview route: `/backtest?preview=1`
- Current page component: `frontend/src/app/backtest/page.tsx`
- Project reference image: `清数/策略验证.png` (its continuous-NAV metrics are intentionally outside PAGE-03C's current data boundary)
- Previous target image: `D:\111\xwechat_files\wxid_l2u49w7zyxr822_872d\temp\RWTemp\2026-07\d1078b05261200d6bc3aafa285db1f5a\ceb9d447ee2e9ef9fb4959b890aeaf0c.png`
- Current screenshots before this refinement: `reports/page03b-e2e/{1440,1024,768,390}/strategy-validation-preview.png`

## Current structure before this refinement

The page has a metadata strip, a compact three-value strip, a left maturity panel and a right replay panel. PAGE-03C's required layout is stricter: three separate summary cards, then a full-width replay subject, followed by a compact statistics-readiness panel.

## Current data evidence (isolated SQLite `tmp/page01e/page01e.db`)

| data nature | batches | candidate items | next-open available | T+3 available | T+5 available | T+10 available |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| real_market | 0 | 0 | 0 | 0 | 0 | 0 |
| synthetic_fixture | 3 | 15 | 5 | 0 | 0 | 0 |

The observed formal `/backtest` data were synthetic fixtures because the service only applied the `real_market` filter when `APP_ENV=production`. This is a formal/preview isolation defect: an isolated-acceptance deployment could render test fixtures on the formal path.

## Existing switching rules

- The frontend chooses static preview data only when `NEXT_PUBLIC_APP_ENV` is `isolated_acceptance`, `development`, or `test` **and** the URL has `?preview=1`.
- The current backend validation summary/replay query filters `data_nature=real_market` only in production.
- The frontend does not intentionally fall back to static preview data after a formal API failure; however the backend defect above means the formal API itself can return fixtures.

## Key defects

1. Formal endpoints can expose `synthetic_fixture` batches outside production.
2. Six metric cards amplify unavailable statistics when current samples are immature.
3. Cross-batch distributions consume primary page space before the 30-outcome minimum is reached.
4. Historical replay is confined to a narrow column and uses a wide table despite being the most useful current capability.
5. Data maturity and the formal/preview boundary are too low on the page.

## PAGE-03C plan

- Replace the compact three-value strip with three separately titled summary cards that expose per-period backfill counts and the 30-result readiness threshold.
- Promote historical batch replay to a full-width primary region; use a seven-column desktop grid with a card representation below 768px, never a scrollable table.
- Add explicit `data_mode`, `validation_stage`, `outcome_completion` and `statistics_readiness` API contract fields.
- Filter formal statistics and replay items to persisted A-share `qualified_candidate` system items only.
- Retain mode switching, data glossary, replay selector and replay detail. Do not implement continuous portfolio metrics, cumulative net value, annualised return, Sharpe, drawdown, benchmark/excess return or portfolio curves.
- Do not implement continuous portfolio metrics, cumulative net value, annualised return, Sharpe, drawdown, benchmark/excess return or portfolio curves.
