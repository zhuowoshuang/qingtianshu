# Task 3 Report: API Persistence, Compatibility, And Idempotency

## Status

Implemented and verified within the assigned scope. No migration, frontend change,
or stream-path behavior change was made. No files were staged or committed.

## Implementation

- `backend/app/api/ai_memory.py`
  - Routes the non-stream message endpoint through `generate_companion_reply`.
  - Persists model replies as `completed` and deterministic replies as
    `fallback_completed`, with the fallback reason in `error_type` and no model name.
  - Persists prompt version, context IDs, tool calls, data cutoff, token usage, and
    a compatibility JSON audit envelope for provider and context counts.
  - Adds compatible response and conversation-message fields: `response_mode`,
    `fallback_reason`, `provider`, `model`, `model_name`, `prompt_version`,
    `context_ids`, `tool_calls`, and `data_as_of`. The send response also exposes
    `context_summary`.
  - Replays an existing idempotency key using the assistant record matched by
    `request_id`, without another provider call or additional messages.
  - Keeps `/messages/stream` model-only and documents that deterministic fallback is
    available from the non-stream endpoint.
- `backend/tests/test_ai_memory_companion.py`
  - Replaces the former HTTP 503 expectation with API coverage for provider-not-
    configured, timeout, empty content, and unsafe output fallbacks.
  - Verifies persisted fallback metadata through both conversation and context-audit
    reads, idempotent replay without another provider call, and successful model
    metadata persistence.
  - Updates gateway-retry mocks to satisfy the existing validated five-section
    companion reply contract.

## TDD Evidence

Initial red command:

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -k "non_stream_message_persists or platform_provider_is_resolved" -q
```

Result: `5 failed`. The expected failures showed the old non-stream endpoint returned
HTTP 503 for unavailable providers, marked invalid provider output as `completed`, and
omitted the additive response metadata.

## Verification

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -k "non_stream_message_persists or platform_provider_is_resolved" -q
python -m pytest tests/test_ai_memory_companion.py tests/test_resource_mutation_mapping.py -q
python -m compileall app
```

- Focused API contract tests: `5 passed, 49 deselected`.
- Task target plus related resource tests: `57 passed`.
- `compileall app`: passed.
- The test commands emitted one existing Starlette `TestClient` / `httpx` deprecation
  warning and no Task 3 failure.
- A full `python -m pytest -q` run exceeded the initial 120-second execution limit;
  per the user instruction it was then stopped and is not reported as passing.

## Compatibility And Risk

- No database schema change is required. Existing assistant records with the legacy
  tool-call array remain readable; new non-stream records use an internal JSON envelope
  while the public `tool_calls` contract remains an array.
- All conversation lookup, idempotency lookup, assistant replay lookup, and audit
  lookup remain scoped by `user_id`.
- Deterministic fallback adds no model cost after the service determines a model result
  is unavailable, empty, or unsafe. The non-stream path still performs one bounded
  orchestration attempt and stores its result for idempotent reuse.
- Remaining validation scope: full backend `pytest` was intentionally not completed at
  the user's direction. The focused tests above cover the changed endpoint and related
  resource mapping.

## Manual Verification

1. Create a conversation with no configured AI provider.
2. POST one message with an idempotency key and verify HTTP 200,
   `fallback_completed`, `deterministic_fallback`, and `not_configured`.
3. Repeat the same request and verify the same assistant `message_id` with
   `reused=true`.
4. GET the conversation and `/context-audit`; verify the fallback metadata, data date,
   context IDs, tool calls, and context counts are retained.
5. Configure a valid provider and repeat with a compliant five-section response; verify
   `completed`, `response_mode=model`, provider, model, and prompt version.

## Review Repair

### Changes

- Added an in-process, reference-counted keyed lock using
  `(user_id, conversation_id, idempotency_key)`. The lock guards idempotency lookup,
  bounded companion generation, persistence, and the explicit database commit; its
  table entry is removed after the final waiter leaves.
- Retained the database unique constraint as the cross-process protection. An
  `IntegrityError` rolls back and returns the completed assistant response when one is
  available, otherwise returns a clear HTTP 409 instead of exposing a database error.
- A pre-existing user message without its assistant reply now returns HTTP 409 rather
  than serializing the user message as a reused assistant result.
- `CompanionReply` now carries provider metadata. `complete` supplies provider and
  model in its usage metadata, and `generate_companion_reply` uses that same completed
  call result without resolving the provider again. The API persists `reply.provider`.
- The non-stream API test matrix now includes `invalid_structure`; the stream endpoint
  remains provider-gated and returns HTTP 503 when no provider is available.

### Review TDD Evidence

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -k "concurrent_idempotency or unfinished_idempotency or cross_user_idempotency or stream_message_keeps_provider or invalid_structure" -q
python -m pytest tests/test_ai_memory_companion.py -k "provider_metadata_from_the_completed_call" -q
```

- Initial concurrency run: one request raised the database `IntegrityError` and the
  unfinished-request case returned HTTP 200; both exposed the reviewed defects.
- Initial provider-metadata run: failed because `generate_companion_reply` performed a
  second `resolve_provider` call after the completed model call.

### Review Verification

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -k "concurrent_idempotency or unfinished_idempotency or cross_user_idempotency or stream_message_keeps_provider or invalid_structure or provider_metadata_from_the_completed_call" -q
python -m pytest tests/test_ai_memory_companion.py tests/test_resource_mutation_mapping.py -q
python -m compileall app
```

- Review-focused tests: `5 passed, 55 deselected`.
- Target plus related resource tests: `63 passed`.
- `compileall app`: passed.
- The existing Starlette `TestClient` / `httpx` deprecation warning remains the only
  warning. No files were staged or committed.
