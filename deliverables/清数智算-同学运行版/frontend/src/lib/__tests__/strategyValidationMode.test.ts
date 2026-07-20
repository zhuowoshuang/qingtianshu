import { describe, expect, it } from "vitest";

import { formalDataMode, isStrategyValidationPreviewEnabled } from "@/features/strategy-validation/validation-mode";

describe("strategy validation data mode", () => {
  it("only enables preview in isolated acceptance, development, or test", () => {
    expect(isStrategyValidationPreviewEnabled("isolated_acceptance", "1")).toBe(true);
    expect(isStrategyValidationPreviewEnabled("development", "1")).toBe(true);
    expect(isStrategyValidationPreviewEnabled("test", "1")).toBe(true);
    expect(isStrategyValidationPreviewEnabled("production", "1")).toBe(false);
  });

  it("keeps formal empty data distinct from preview", () => {
    expect(formalDataMode("not_ready")).toBe("empty");
    expect(formalDataMode("partial")).toBe("partial");
    expect(formalDataMode("ready")).toBe("real");
  });
});
