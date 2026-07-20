### Task 1: Formal Stock And User Context Contract

**Files:**
- Modify: `backend/app/services/ai_companion.py:1-280`
- Test: `backend/tests/test_ai_memory_companion.py`

**Interfaces:**
- Consumes: `build_stock_context(db, user_id, symbol, conversation_id, review_task_id)`.
- Produces: the same function with additive `formal_score`, `research_signal`, `context_counts`, `price_as_of`, and `score_as_of` keys.

- [ ] **Step 1: Write failing context tests**

Add tests that seed one A-share stock, a 2026-07-17 `DailyPrice`, one `real_calculated` score, one newer `quick_seed_demo` score, and a research-only signal. Assert:

```python
context = ai_companion.build_stock_context(db, user_a, "600519")
assert context["data_as_of"] == "2026-07-17"
assert context["formal_score"] == {
    "score_date": "2026-07-17",
    "total_score": 23.0,
    "display_label": "椋庨櫓瑙傚療",
    "calculation_mode": "partial_fundamental",
    "completeness_score": 0.1,
    "missing_fields": ["cash_flow", "debt_ratio", "pe"],
    "method_version": "score_v2_pti",
    "batch_id": "score-2026-07-17",
}
assert context["research_signal"]["signal_scope"] == "research_only"
assert context["context_counts"]["confirmed_memories"] == 0
assert "quick_seed_demo" not in json.dumps(context, ensure_ascii=False)
```

Also seed a confirmed memory owned by user B and assert it is absent from user A's context.

- [ ] **Step 2: Run tests and verify red state**

Run:

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -k "formal_stock_context or context_excludes_demo or context_user_isolation" -q
```

Expected: failures because the new context keys do not exist.

- [ ] **Step 3: Implement bounded formal context**

Import `StockScore` and `TradeSignal`. Query the latest formal records no later than the latest price date:

```python
score = (
    db.query(StockScore)
    .filter(
        StockScore.stock_id == stock.id,
        StockScore.score_source == "real_calculated",
        StockScore.score_date <= price.trade_date,
    )
    .order_by(desc(StockScore.score_date), desc(StockScore.id))
    .first()
)
signal = (
    db.query(TradeSignal)
    .filter(
        TradeSignal.stock_id == stock.id,
        TradeSignal.signal_source == "real_calculated",
        TradeSignal.signal_date <= price.trade_date,
    )
    .order_by(desc(TradeSignal.signal_date), desc(TradeSignal.id))
    .first()
)
```

Parse `missing_fields` as a JSON list with an empty-list fallback. Store display labels through the existing research-language mapper, never raw BUY/SELL wording. Add only IDs to `context_ids` and only bounded summaries to the prompt context.

- [ ] **Step 4: Run focused tests**

Run the command from Step 2. Expected: all selected tests pass.

- [ ] **Step 5: Commit the context contract**

```powershell
git add backend/app/services/ai_companion.py backend/tests/test_ai_memory_companion.py
git commit -m "feat: add formal research context to AI companion"
```

---

