# PAGE-04D layout and interaction audit

- Viewport: 1440x900, browser zoom 100 percent, content width 1200px.
- Before: computed grid was `1152px`; aside and reader both width 1152px; stacked.
- After: computed grid is `350px 780.4px`; aside 350px; reader 780.4px; not stacked; no page overflow.
- Root cause: Tailwind arbitrary `lg:grid-cols` did not emit in the active production artifact.
- Fix: explicit `.report-workspace` desktop CSS in `frontend/src/app/globals.css`.
- Preview interaction: category switch produced `/reports?preview=1&category=stock_research` and selected=true.
- Formal interaction: created a daily candidate report, then archived it. `/reports?archived=1` returned the same persisted report.
- Generation defect fixed: date values in candidate payload now pass through `jsonable_encoder` before JSON persistence.
