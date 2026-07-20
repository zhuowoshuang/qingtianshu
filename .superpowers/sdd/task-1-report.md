# Task 1 Report: Formal Stock And User Context Contract

## Status

Implementation complete and verified locally. Commit not created because both allowed
source files were already untracked before this task and are absent from `HEAD` and all
visible branch history. Staging either file would commit pre-existing work outside this
task, contrary to the task constraint.

## RED Evidence

Command:

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -k "formal_stock_context or context_excludes_demo or context_user_isolation" -q
```

Result: `3 failed, 12 deselected`.

The failures were the expected missing additive contract keys:

- `price_as_of`
- `formal_score`
- `context_counts`

## GREEN Evidence

Focused command after implementation:

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -k "formal_stock_context or context_excludes_demo or context_user_isolation" -q
```

Result: `3 passed, 12 deselected`.

Final module verification:

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -q
python -m compileall app/services/ai_companion.py
```

Result: `15 passed, 1 warning`; compile succeeded. The remaining warning is the existing
Starlette `TestClient` deprecation warning for `httpx` and is unrelated to this task.

## Files Changed

- `backend/app/services/ai_companion.py`
  - Adds bounded `formal_score`, `research_signal`, `context_counts`, `price_as_of`, and
    `score_as_of` context fields.
  - Selects only `real_calculated` score and signal rows no later than the latest price.
  - Normalizes `missing_fields` with an empty-list fallback.
  - Maps raw rating and signal values to research-language labels before prompt inclusion.
  - Stores only formal score and signal IDs in `context_ids`.
- `backend/tests/test_ai_memory_companion.py`
  - Adds tests for latest formal score/signal selection, demo exclusion, and user isolation.

## Self Review

- Verified raw `BUY`/`SELL` values are not placed into the new prompt summaries.
- Verified `quick_seed_demo` is excluded by explicit source filters.
- Verified user B's confirmed memory does not appear in user A's context or count.
- A self-review run initially found an accidental removal of the existing
  `sanitize_research_text` import. It was restored before the final `15 passed` run.
- `git diff --check` completed without whitespace errors for the task changes.

## Commit

Not created. `git status --short` shows both allowed source files as `??`, `git ls-files`
does not know either path, and `git log --all -- <path>` has no baseline. A commit would
therefore contain complete pre-existing untracked files rather than only Task 1 changes.

## Concerns

- A maintainer must first establish a reviewed baseline commit for the existing
  `ai_companion.py` and `test_ai_memory_companion.py`, or explicitly authorize committing
  their complete current contents. After that, the Task 1 delta can be committed safely.
- This task intentionally does not change API routes, fallback behavior, or frontend
  presentation; those belong to later tasks in the approved implementation plan.

## Follow-up Review Evidence

The follow-up review added tests before implementation changes. All new tests passed
against the existing Task 1 implementation, so `backend/app/services/ai_companion.py`
was not changed in this follow-up.

New coverage verifies:

- A `quick_seed_demo` score dated on the latest price date cannot displace an older
  formal score, and a same-cutoff demo signal cannot displace a formal signal.
- User B's confirmed reflection, pattern, review task, and conversation message are all
  excluded when user A requests the same stock context.
- `context_as_prompt` contains research language and excludes raw `BUY` and `SELL`
  enums from the formal score and signal summaries.
- `missing_fields` values of `None`, invalid JSON text, and a non-list JSON value all
  become empty lists in both score and signal context.

Focused review command:

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -k "newer_demo or excludes_reflection or prompt_uses_research or missing_fields_falls" -q
```

Result: `6 passed, 15 deselected, 1 warning`.

Final command:

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -q
```

Result: `21 passed, 1 warning`. The warning remains the existing Starlette `TestClient`
deprecation warning for `httpx`.

## Second Review Evidence

Added a price-cutoff regression test that writes newer `real_calculated` score and signal
records dated `2026-07-18` after a latest price dated `2026-07-17`. The context continues
to select the formal score and formal signal dated `2026-07-16`, proving both formal
record queries are constrained by `<= price.trade_date`.

Focused command:

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -k "newer_formal_score" -q
```

Result: `1 passed, 21 deselected, 1 warning`.

Final command:

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -q
```

Result: `22 passed, 1 warning`. No implementation change, staging, or commit was made.
