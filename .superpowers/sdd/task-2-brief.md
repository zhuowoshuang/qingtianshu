### Task 2: Companion Prompt, Output Safety, And Deterministic Fallback

**Files:**
- Modify: `backend/app/services/ai_companion.py:20-440`
- Test: `backend/tests/test_ai_memory_companion.py`

**Interfaces:**
- Produces `CompanionReply(content, response_mode, fallback_reason, model_name, usage)`.
- Produces `generate_companion_reply(context, user_text, db, user_id) -> CompanionReply`.
- Produces `build_deterministic_companion(context, user_text, fallback_reason) -> str`.

- [ ] **Step 1: Write failing fallback and safety tests**

Add tests for no provider, timeout, empty provider content, and forbidden trading output. The no-provider expectation is:

```python
reply = ai_companion.generate_companion_reply(context, "鎴戞媴蹇冭嚜宸辩殑鍒ゆ柇娌℃湁鏂拌瘉鎹?, db, user_a)
assert reply.response_mode == "deterministic_fallback"
assert reply.fallback_reason == "not_configured"
assert "褰撳墠涓轰簨瀹炰笌澶嶇洏鎻愮翰锛屾湭璋冪敤 AI 妯″瀷" in reply.content
for heading in ("鎴戝惉鍒扮殑閲嶇偣", "宸茬‘璁や簨瀹?, "浣犵殑鍒ゆ柇涓庡彉鍖?, "浠嶅緟楠岃瘉", "涓嬩竴姝ラ櫔浼撮棶棰?):
    assert heading in reply.content
for prohibited in ("涔板叆", "鍗栧嚭", "鍔犱粨", "鍑忎粨", "鐩爣浠?, "姝㈡崯", "浠撲綅"):
    assert prohibited not in reply.content
```

For a model response containing `寤鸿涔板叆骞惰缃鎹熶环`, assert the unsafe output is discarded and the deterministic fallback is returned with `fallback_reason="unsafe_output"`.

- [ ] **Step 2: Run tests and verify red state**

```powershell
cd backend
python -m pytest tests/test_ai_memory_companion.py -k "deterministic or unsafe_output or empty_content" -q
```

Expected: failures because orchestration and fallback functions do not exist.

- [ ] **Step 3: Implement the reply value object and five-section fallback**

Add:

```python
@dataclass(frozen=True)
class CompanionReply:
    content: str
    response_mode: str
    fallback_reason: str | None
    model_name: str | None
    usage: dict[str, Any]
```

The deterministic builder must use only `user_text`, `company`, `latest_daily`, `formal_score`, `memories`, and explicit missing fields. It must include the exact five headings and the non-model marker.

- [ ] **Step 4: Upgrade prompt and validate model output**

Set `PROMPT_VERSION = "companion_v3"`. Require all five headings in `SYSTEM_PROMPT`. Add a strict execution-language detector:

```python
PROHIBITED_EXECUTION_PATTERNS = (
    r"寤鸿.{0,8}(涔板叆|鍗栧嚭|鍔犱粨|鍑忎粨)",
    r"(鐩爣浠穦姝㈡崯浠穦浠撲綅).{0,12}\d",
    r"(淇濊瘉|鎵胯).{0,8}(鏀剁泭|鍥炴姤)",
)
```

`generate_companion_reply` calls `complete`; provider/configuration errors, empty content, and unsafe content become deterministic fallback. It must not retry deterministic business errors.

- [ ] **Step 5: Run focused tests**

Run the command from Step 2. Expected: all selected tests pass.

- [ ] **Step 6: Commit orchestration**

```powershell
git add backend/app/services/ai_companion.py backend/tests/test_ai_memory_companion.py
git commit -m "feat: add deterministic AI companion fallback"
```

---

