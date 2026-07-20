### Task 5: Full Verification And Real Login Acceptance

**Files:**
- Modify only if verification exposes a scoped defect in files already listed.

**Interfaces:**
- Verifies the complete path: assistant page -> conversation API -> bounded context -> model/fallback -> persistence -> reload -> audit panel.

- [ ] **Step 1: Run backend verification**

```powershell
cd backend
python -m compileall app
python -m pytest tests/test_ai_memory_companion.py tests/test_api_smoke.py -k "conversation or ai or memory" -q
python -m pytest tests/test_resource_mutation_mapping.py tests/test_public_auth_security.py -q
```

Expected: exit 0 with no failed tests. Report any existing deprecation warnings.

- [ ] **Step 2: Run frontend verification**

```powershell
cd frontend
npm run lint
npm run typecheck
npm test
npm run build
```

Expected: all commands exit 0.

- [ ] **Step 3: Verify real configured-model conversation**

Using the real logged-in local site at `http://127.0.0.1:4101/assistant?symbol=600519`:

1. Send 鈥滄垜鎷呭績鑷繁鐨勫垽鏂洿澶氭潵鑷环鏍兼尝鍔紝璇峰府鎴戝尯鍒嗕簨瀹炲拰鍋囪鈥濄€?2. Confirm all five sections appear.
3. Confirm data date is 2026-07-17.
4. Confirm context audit includes company, price, formal score, user memory, and recent conversation calls actually used.
5. Confirm no target price, position, buy/sell instruction, or fabricated news appears.

- [ ] **Step 4: Verify deterministic fallback**

Temporarily use a test user with no personal/default provider or monkeypatch provider resolution in an isolated test database. Send the same question and verify:

- HTTP 200 and `fallback_completed`.
- Visible `浜嬪疄涓庡鐩樻彁绾瞏 label.
- Explicit non-model notice and safe fallback reason.
- Five sections, 2026-07-17 boundary, and no trading instructions.
- Reload preserves the mode and content.

Do not disable or delete the platform's production provider configuration for this check.

- [ ] **Step 5: Inspect browser runtime**

Check Console for errors, Network for duplicate sends, and verify rapid double-click does not create duplicate assistant messages. Verify 390px layout has no page-level horizontal overflow.

- [ ] **Step 6: Record final state**

Report:

- Model and fallback paths tested.
- Context sources and date boundary.
- Test/build command exit codes.
- Any warnings, skipped checks, provider cost, and remaining limitations.
- No claim of model quality beyond the tested prompts.

- [ ] **Step 7: Commit scoped verification fixes if any**

If Step 1-5 required no code changes, do not create an empty commit. Otherwise stage only the scoped files and commit:

```powershell
git add backend/app/services/ai_companion.py backend/app/api/ai_memory.py backend/tests/test_ai_memory_companion.py frontend/src/lib/api.ts frontend/src/app/assistant/page.tsx frontend/src/app/assistant/__tests__/AssistantPage.test.tsx
git commit -m "fix: close AI companion acceptance gaps"
```
