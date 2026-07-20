### Task 4: Frontend Companion Content And Evidence UX

**Files:**
- Modify: `frontend/src/lib/api.ts:880-920`
- Modify: `frontend/src/app/assistant/page.tsx`
- Test: `frontend/src/app/assistant/__tests__/AssistantPage.test.tsx`

**Interfaces:**
- Extends `ConversationMessageItem` with `response_mode`, `fallback_reason`, and `data_as_of`.
- Extends context audit items with `response_mode`, `fallback_reason`, and `context_counts`.

- [ ] **Step 1: Write failing frontend tests**

Add tests that assert:

```tsx
expect(screen.getByRole("button", { name: "甯垜鏁寸悊鎴戠幇鍦ㄦ渶鎷呭績鐨勬槸浠€涔? })).toBeVisible();
expect(screen.getByText("浜嬪疄涓庡鐩樻彁绾?)).toBeVisible();
expect(screen.getByText("鏈厤缃ā鍨嬶紝宸蹭娇鐢ㄦ湰鍦板彈鎺т簨瀹炴暣鐞?)).toBeVisible();
expect(screen.getByText("鏁版嵁鎴嚦 2026-07-17")).toBeVisible();
```

Click a starter and assert it fills the textarea without automatically sending. Keep the existing failed-send input-preservation test.

- [ ] **Step 2: Run tests and verify red state**

```powershell
cd frontend
npm test -- --run src/app/assistant/__tests__/AssistantPage.test.tsx
```

Expected: companion starters and fallback metadata are absent.

- [ ] **Step 3: Add API types**

Extend types additively:

```ts
export type ConversationMessageItem = {
  id: number;
  role: "user" | "assistant";
  content: string;
  status: string;
  response_mode?: "model" | "deterministic_fallback" | null;
  fallback_reason?: string | null;
  data_as_of?: string | null;
  created_at: string | null;
};
```

Do not remove existing fields or change API paths.

- [ ] **Step 4: Implement companion-first empty and reply states**

Add four starter buttons from the design. For assistant messages show:

- `AI 闄即` for `response_mode=model`.
- `浜嬪疄涓庡鐩樻彁绾瞏 for `deterministic_fallback`.
- A visible fallback reason mapped to safe Chinese copy.
- `鏁版嵁鎴嚦 YYYY-MM-DD` when present.

Do not disable the textarea solely because `provider.available=false`; non-stream send must remain available because the backend can generate deterministic content. Change the placeholder to explain the fallback instead.

- [ ] **Step 5: Run frontend tests and static checks**

```powershell
cd frontend
npm test -- --run src/app/assistant/__tests__/AssistantPage.test.tsx
npm run typecheck
npm run lint
```

Expected: all commands exit 0.

- [ ] **Step 6: Commit frontend content flow**

```powershell
git add frontend/src/lib/api.ts frontend/src/app/assistant/page.tsx frontend/src/app/assistant/__tests__/AssistantPage.test.tsx
git commit -m "feat: complete user companion conversation UX"
```

---

