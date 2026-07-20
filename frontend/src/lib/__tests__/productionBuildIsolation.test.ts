import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

describe("frontend build directory isolation", () => {
  it("keeps default production build and start away from the live dev directory", () => {
    const pkg = JSON.parse(readFileSync(resolve(process.cwd(), "package.json"), "utf8")) as {
      scripts: Record<string, string>;
    };

    expect(pkg.scripts.build).toContain("next-production.mjs build");
    expect(pkg.scripts.start).toContain("next-production.mjs start");
  });
});
