import { describe, expect, it } from "vitest";
import { isResearchPreviewEnabled } from "@/lib/researchPreviewMode";

describe("research-list preview isolation", () => {
  it("keeps an empty formal list in formal mode", () => {
    expect(isResearchPreviewEnabled("development", null)).toBe(false);
  });
  it("requires explicit preview=1 in allowed environments", () => {
    expect(isResearchPreviewEnabled("development", "1")).toBe(true);
    expect(isResearchPreviewEnabled("isolated_acceptance", "1")).toBe(true);
  });
  it("rejects preview in production", () => {
    expect(isResearchPreviewEnabled("production", "1")).toBe(false);
  });
});
