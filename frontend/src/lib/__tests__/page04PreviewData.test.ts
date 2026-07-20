import { describe, expect, it } from "vitest";
import { getPreviewReportContent, REPORTS_PREVIEW_ITEMS } from "@/features/reports/preview-data";

describe("PAGE-04 controlled preview data", () => {
  it("contains the three supported report categories without formal identifiers", () => {
    expect(new Set(REPORTS_PREVIEW_ITEMS.map((item) => item.category))).toEqual(new Set(["daily_candidate", "stock_research", "strategy_validation"]));
    expect(REPORTS_PREVIEW_ITEMS.every((item) => item.id >= 9000)).toBe(true);
  });
  it("returns a substantive controlled snapshot for a preview report", () => {
    const detail = getPreviewReportContent(REPORTS_PREVIEW_ITEMS[0]);
    expect(detail.content_json).toEqual({ preview: true, controlled: true });
    expect(detail.content_markdown).toContain("风险与失效条件");
  });
});
