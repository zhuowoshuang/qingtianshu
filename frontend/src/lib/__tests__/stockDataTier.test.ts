import { describe, expect, it } from "vitest";

import { deriveStockDataTier } from "../stockDataTier";

describe("deriveStockDataTier", () => {
  it("lets the formal partial score override a usable secondary snapshot", () => {
    const tier = deriveStockDataTier(
      {
        score: 72,
        quote: {},
        klines: Array.from({ length: 20 }, () => ({})),
        aggregateLineage: { usable: true, componentStatuses: { quote: "stale_cache" } },
      },
      { calculation_mode: "partial_fundamental", completeness_score: 0.1 },
    );

    expect(tier).toBe("partial");
  });

  it("only labels a sufficiently complete full-fundamental score as real", () => {
    expect(
      deriveStockDataTier(null, { calculation_mode: "full_fundamental", completeness_score: 0.9 }),
    ).toBe("real");
    expect(
      deriveStockDataTier(null, { calculation_mode: "full_fundamental", completeness_score: 0.6 }),
    ).toBe("partial");
  });
});
