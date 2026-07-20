import { describe, expect, it } from "vitest";

import { diffResourceVersions, matchesResourceEvent, resourceFromPath, runtimeStatusLabel } from "@/lib/resourceSync";


describe("resource synchronization contract", () => {
  it("detects only resources whose durable version advanced", () => {
    expect(
      diffResourceVersions(
        { "market-data": { version: 3 }, reports: { version: 8 } },
        { "market-data": { version: 4 }, reports: { version: 8 }, tracking: { version: 1 } },
      ),
    ).toEqual(["market-data", "tracking"]);
  });

  it("filters events by the resources consumed by a page", () => {
    expect(matchesResourceEvent({ resource: "reports" }, ["reports"])).toBe(true);
    expect(matchesResourceEvent({ resource: "market-data" }, ["reports", "tracking"])).toBe(false);
    expect(matchesResourceEvent({ path: "/reports/3", method: "PATCH" }, ["reports"])).toBe(true);
  });

  it("maps the deployed AI and memory routes to their live resources", () => {
    expect(resourceFromPath("/api/conversations/3/messages")).toBe("assistant");
    expect(resourceFromPath("/api/memories/quick")).toBe("memories");
    expect(resourceFromPath("/api/reflections")).toBe("memories");
    expect(resourceFromPath("/api/memory-reports")).toBe("memories");
  });

  it("uses honest Chinese freshness labels", () => {
    expect(runtimeStatusLabel("ready")).toBe("数据已就绪");
    expect(runtimeStatusLabel("syncing")).toBe("盘后数据同步中");
    expect(runtimeStatusLabel("quality_blocked")).toBe("数据覆盖不足，沿用上一完整快照");
    expect(runtimeStatusLabel("waiting_provider")).toBe("数据源暂未返回，系统自动重试中");
  });
});
