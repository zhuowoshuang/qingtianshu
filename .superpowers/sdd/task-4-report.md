# Task 4 Frontend Companion Content And Evidence UX Report

## Status

Implemented and verified within the assigned frontend scope. No files were staged or committed because the worktree is already dirty and the task prohibits committing.

## Modified Files

- `frontend/src/lib/api.ts`
- `frontend/src/app/assistant/page.tsx`
- `frontend/src/app/assistant/__tests__/AssistantPage.test.tsx`
- `.superpowers/sdd/task-4-report.md`

## Implementation

- Added additive conversation message, send-response, and context-audit TypeScript contracts for `response_mode`, `fallback_reason`, `provider`, `model`, `prompt_version`, `context_ids`, `tool_calls`, `data_as_of`, and `context_counts`.
- Kept the existing non-stream send API path. A provider with `available=false` no longer disables the textarea or send button; the placeholder states that the backend will return a controlled fact-and-review outline.
- Distinguished assistant replies as `AI 陪伴` or `事实与复盘提纲`, displayed the bounded data date and mapped fallback reasons to safe Chinese explanations.
- Added context audit summaries for cited memories, reflections, and formal scores, plus source, model-mode, and reference-ID inspection.
- Added four companion prompts for review judgment, concerns, prior judgment changes, and validation questions. They only fill the textarea and never auto-send. The empty state explicitly excludes buy/sell, position, target-price, and return-promise guidance.
- Retained the existing in-flight lock, failure alert, input preservation, and retry behavior. Loading now explains deterministic fallback availability.

## TDD And Verification

- Added the fallback/starter regression test before the implementation and ran `npm test -- --run src/app/assistant/__tests__/AssistantPage.test.tsx`; after isolating existing shared mocks, it failed only because the new companion UI did not yet exist.
- `npx vitest run src/app/assistant/__tests__/AssistantPage.test.tsx` passed: 1 file, 10 tests.
- `npm run typecheck` passed.
- `npm run lint` passed.
- `git diff --check -- frontend/src/lib/api.ts frontend/src/app/assistant/page.tsx frontend/src/app/assistant/__tests__/AssistantPage.test.tsx` passed.

## Compatibility, Data, And Cost

- No API routes, database schema, migrations, financial calculations, or backend behavior changed.
- The frontend types are additive and accept null/optional metadata for historical messages.
- No new network calls, dependencies, model calls, or recurring cost were introduced.

## Remaining Risk And Manual Validation

- Browser E2E against a live backend was not run in this task. Validate after login with both a configured provider and an unconfigured provider.
- In the unconfigured case, enter a concern, send it, and confirm the returned message is tagged `事实与复盘提纲`, shows a fallback reason and data boundary, while preserving no trade-execution language.
- In the configured case, confirm the assistant message is tagged `AI 陪伴`, and expand the audit panel to inspect the real context IDs and tool calls.

## Next Work Packages

1. Run authenticated browser E2E for configured-model and deterministic-fallback paths against the deployed API.
2. Confirm production response payloads populate the frontend audit fields for historical and newly created assistant messages.
3. Add visual regression coverage for desktop and mobile audit-panel layout if the release process supports it.

## Review Fixes

- Added a request sequence and effect cleanup guard around conversation loading. Only the current active conversation can write messages, audit data, loading state, or a load error; an unmounted page ignores both fulfilled and rejected requests.
- Added a dedicated current-conversation loading indicator. Changing conversations clears stale messages, audit data, and send errors before the next result is accepted.
- Changed assistant reply labeling so only `response_mode=model` renders `AI 陪伴`. Historical assistant records without response metadata now render `来源未记录/历史回复`; `fallback_completed` remains the deterministic fallback label.
- Expanded the unavailable-provider test to type and send a question, assert `sendConversationMessage` is called, and verify the deterministic fallback response is rendered. The starter test remains separate and asserts only textarea prefill with no send.
- Added controllable-Promise tests for out-of-order conversation loads and unmount rejection. The red run reproduced stale-result replacement, unmount error reporting, and the incorrect historical `AI 陪伴` label before implementation.
