# Design QA — PAGE-03C

## Inputs compared

- Reference: `F:\tools\融资衔 - 副本\清数\策略验证.png`
- Implementation: `/backtest?preview=1` at 1280px, then mobile validation at 390px.

## Result: passed for PAGE-03C scope

The implementation retains the product's white cards, soft grey background, purple primary state, left navigation, compact metadata strip and Chinese financial-product typography. It deliberately does **not** reproduce the reference image's NAV, drawdown, Sharpe, benchmark and annual-return surfaces: PAGE-03C explicitly prohibits those unsupported continuous-portfolio metrics.

Visible PAGE-03C improvements: the page makes preview data unmistakable, replaces large unavailable period cards with compact maturity progress, elevates historical batch replay into a primary card, and removes the fixed-width replay table. At 390px, the title clears the fixed menu control, maturity labels wrap, and no page or constrained inner horizontal overflow was detected.
