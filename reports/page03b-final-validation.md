# PAGE-03B final validation

## Status

`partially_completed`

The strategy-validation page, dedicated validation APIs, actual-outcome service and browser interaction path are implemented and verified. The status remains partial because the isolated database does not contain a production-scale real-market validation history; the labelled `?preview=1` route exists only for non-production visual acceptance.

## Verified behaviour

- Default `/backtest` reads only the strategy-validation APIs. It does not fall back to preview values.
- `?preview=1` is available only in `isolated_acceptance`, development, or test environments and renders a prominent preview notice.
- Backend statistics aggregate persisted candidate outcomes and mark distributions below 30 samples as insufficient instead of emitting fabricated percentages.
- Historical replay reads saved candidate batch, candidate item, saved reasons, saved scenario interval and saved result outcome; it does not rerun current screening logic.
- No cumulative net-value curve, annualized return, maximum drawdown, Sharpe ratio, win/loss ratio or other unsupported portfolio-level metric is rendered.
- Current data and user-facing labels use Chinese business terms; raw strategy and entry-method identifiers are restricted to collapsed development information.
- 390px page-level overflow was detected and repaired. Tables remain locally scrollable rather than forcing the full document width.

## Evidence

- Browser desktop screenshot: `reports/page03b-e2e/1440/strategy-validation-preview.png`
- Responsive evidence and interactions: `reports/page03b-browser-validation.md`
- Commands, including initial failures and corrections: `reports/page03b-command-log.txt`
- Backend tests: `backend/tests/test_strategy_validation.py`
