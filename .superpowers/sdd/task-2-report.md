# Task 2 Report

## Status

Implemented and verified within the assigned file scope. No files were staged, committed, reset, or cleaned.

## Changes

- Added `CompanionReply`, `generate_companion_reply`, and a deterministic five-section companion builder.
- Upgraded the companion prompt to `companion_v3` and requires the five companion headings.
- Added strict execution-language detection before compliance rewriting; unsafe model output is discarded rather than persisted through the new orchestration path.
- Deterministic fallback uses only the bounded user text, company, latest daily record, formal score, confirmed memories, and explicit missing fields. It marks that no AI model was called and does not emit prohibited trading terms.
- Added TDD coverage for no configuration, provider timeout, empty provider content, unsafe execution output, and direct trading instructions. Updated the existing prompt-version audit assertion.

## TDD Evidence

Initial red command:

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -k "deterministic or unsafe_output or empty_content" -q
```

Result before implementation: 4 failed because `generate_companion_reply` did not exist.

## Verification

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -k "deterministic or unsafe_output or empty_content" -q
python -m pytest tests/test_ai_memory_companion.py -q
python -m compileall -q app/services/ai_companion.py tests/test_ai_memory_companion.py
git diff --check -- backend/app/services/ai_companion.py backend/tests/test_ai_memory_companion.py
```

- Focused fallback/safety tests: 4 passed, 22 deselected.
- Full target test file: 27 passed; one pre-existing `httpx`/Starlette deprecation warning.
- `compileall`: passed.

## Third Review Repair

- Replaced the remaining pattern-by-phrase safety gate with sentence-level evaluation. Any sentence containing `买入`、`卖出`、`加仓` or `减仓` now falls back unless it carries explicit historical/record/review context or explicit negation/prohibition context; this does not depend on a stock name, ticker, or position wording.
- Applied the same negative-only allowance to target price, stop-loss price, position, return or commitment, and automatic-trading terms. `买入贵州茅台`、`卖出600519` and `全仓买入该股` are all rejected.
- Added Setext heading rejection for a non-heading line followed by `===` or `---`, in addition to the existing ATX-heading restriction.

### Third Review TDD Evidence

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -k "execution_sentence_without_safe_context or setext_markdown_headings or factual_and_negated or non_automated_trading_disclaimer or review_probe_execution_variants" -q
python -m pytest tests/test_ai_memory_companion.py -q
python -m compileall -q app/services/ai_companion.py tests/test_ai_memory_companion.py
```

- Initial third-review probe run: 5 failed as expected before implementation.
- Focused third-review tests: 14 passed, 37 deselected.
- Full target test file: 51 passed; one pre-existing `httpx`/Starlette deprecation warning.
- `compileall`: passed.
- `git diff --check`: passed with no output. The assigned service and test files were already untracked in the dirty workspace, so Git did not provide a diff stat.

## Scope And Follow-up

- Modified: `backend/app/services/ai_companion.py`, `backend/tests/test_ai_memory_companion.py`, `.superpowers/sdd/task-2-report.md`.
- Financial data behavior: missing fields remain explicit; no values are synthesized.
- Cost behavior: provider or safety failures do not retry in `generate_companion_reply`; fallback performs no model call.
- Integration note: current API endpoints still invoke the legacy `complete`/`stream_complete` paths. Wiring `generate_companion_reply` and its response metadata into endpoint persistence is outside this task's explicitly permitted file scope.

## Review Repair

- Replaced the unconditional trading-term detector with execution-language patterns. Historical records, negated research boundaries, and factual references such as `历史买入后基本面变化`、`不提供买入建议`、`卖出记录` are preserved; direct actions, numeric target price or position statements, return promises, and automatic-trading claims still fall back.
- Preserved those approved factual references before the generic compliance text replacement, which otherwise rewrote their historical meaning.
- Added bounded structural validation for model replies: exactly the five headings in order, no empty section, a 1,200-character maximum per section, a 6,000-character total maximum, and no report-style phrases such as `完整研究报告`.
- Added explicit fallback missing-data items for a `None` daily close and a `None` formal-score total. The builder does not manufacture zero values.
- Kept `ai_memory.py` unchanged; production API wiring remains Task 3 scope.

### Review TDD Evidence

The new focused regression command initially produced seven behavior failures: factual/negated references were rejected, automatic trading was accepted, three invalid structures were accepted, and two `None` values were omitted from the outstanding-items section. The automatic-disclaimer regression was also observed failing before the negative disclaimer exception was added.

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -k "factual or numeric_or_automated or non_automated_trading_disclaimer or invalid_companion_structure or missing_none" -q
```

- Review-focused regression tests: 11 passed, 27 deselected.
- Full target test file after repair: 38 passed; one pre-existing `httpx`/Starlette deprecation warning.
- `compileall` after repair: passed.

## Second Review Repair

- Added review probes for `买入该股`、`请卖出该股`、`会自动交易`、`收益承诺：本金翻倍`、`仓位三成` and `目标价一百元`; each now produces the deterministic fallback with `unsafe_output`.
- Kept the factual and negated-expression regressions green, including `历史买入后基本面变化`、`不提供买入建议` and `卖出记录`.
- Replaced the limited report-phrase-only defense with a Markdown heading count check: a valid model reply contains exactly the five required level-two headings and no other Markdown heading at any level. Nested and trailing `###` headings are rejected as `invalid_structure`.

### Second Review TDD Evidence

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -k "review_probe_execution_variants or extra_markdown_heading or factual_and_negated or non_automated_trading_disclaimer" -q
python -m pytest tests/test_ai_memory_companion.py -q
python -m compileall -q app/services/ai_companion.py tests/test_ai_memory_companion.py
```

- Initial second-review probe run: 8 failed as expected before implementation.
- Focused second-review tests: 11 passed, 35 deselected.
- Full target test file: 46 passed; one pre-existing `httpx`/Starlette deprecation warning.
- `compileall`: passed.
