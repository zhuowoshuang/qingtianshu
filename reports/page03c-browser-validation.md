# PAGE-03C browser validation

- Runtime: frontend `http://127.0.0.1:4101` (production Next build); backend `http://127.0.0.1:8001` with `APP_ENV=isolated_acceptance` and isolated SQLite database.
- Formal route `/backtest`, authenticated as `PAGE01 User A`: 0 formal batches, 0 candidates and 0 completed outcomes. The page displayed the formal sample-accumulation state; no preview fixture was rendered.
- Preview route `/backtest?preview=1`: the preview notice was visible, cards were labelled as preview data, historical replay rows were available, and the formal-empty state was absent.
- At 1280px, formal and preview pages reported no document-level horizontal overflow.
- At 390px, preview page reported `scrollWidth=390`, `innerWidth=390`, zero constrained inner horizontal scrollers, and no application console warnings or errors.
- Mobile header title was offset specifically for the fixed menu button. Maturity status changes to a second line instead of overflowing.

Known non-application message: the browser host emitted one Statsig registration network timeout during the test. It was not present in the page console log and did not affect the local application.
