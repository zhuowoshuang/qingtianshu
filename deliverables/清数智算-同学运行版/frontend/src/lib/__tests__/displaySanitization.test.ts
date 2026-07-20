import { describe, expect, it } from "vitest";

import { mapSourceLabel } from "@/lib/displayMappers";
import { sanitizeDisplayText } from "@/lib/utils";

describe("user-facing data labels", () => {
  it("hides known mojibake instead of rendering corrupted score reasons", () => {
    expect(sanitizeDisplayText("浼樺娍: ROE | 椋庨櫓: 现金流", "编码异常")).toBe("编码异常");
  });

  it("maps persisted A-share daily bars to a clear Chinese source label", () => {
    expect(mapSourceLabel("local_database")).toBe("本地A股日线");
  });
});
