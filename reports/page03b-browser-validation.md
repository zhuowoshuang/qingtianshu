# PAGE-03B browser validation

- URL: `http://127.0.0.1:4101/backtest?preview=1`
- Environment: `isolated_acceptance`; preview is explicitly labelled and is not used outside allowed non-production environments.
- Browser user: `PAGE01 User A` (normal user).

## Interactions

1. The preview notice rendered before result cards.
2. The `组合分散` control changed the replay list to diversified batches rather than only changing its visual state.
3. Selecting a replay batch refreshed the persisted/preview replay rows.
4. Selecting 东方财富 opened the `历史批次回放详情` drawer, including the signal date, target opening day, saved reasons, historical interval and result position.
5. Browser console log collection returned `[]`.

## Responsive evidence

| viewport | result |
| --- | --- |
| 1440 | two-column results/replay composition rendered; screenshot: `reports/page03b-e2e/1440/strategy-validation-preview.png` |
| 1024 | cards and the two main regions remained readable; screenshot: `reports/page03b-e2e/1024/strategy-validation-preview.png` |
| 768 | narrow layout rendered without page-level horizontal overflow; screenshot: `reports/page03b-e2e/768/strategy-validation-preview.png` |
| 390 | initial overflow discovered and corrected. Final browser DOM: `innerWidth=390`, `document.scrollWidth=385`, `body.scrollWidth=385`; no page-level horizontal overflow. |

The two data tables retain their own intentional horizontal scroll container on narrow screens; the page container itself does not overflow.
