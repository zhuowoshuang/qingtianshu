/**
 * researchFilters 纯函数测试（Vitest 版，直接 import .ts 消除 .js 镜像同步风险）。
 * 运行：npm run test:vitest
 */
import { describe, expect, it } from "vitest";

import {
  describeReasons,
  describeMissing,
  canRunBasicBacktest,
  canRunFullBacktest,
  canRunBacktest,
} from "@/lib/researchFilters";

// ── signals 排序 ──
// ── readiness 原因映射 ──
describe("readiness 原因映射", () => {
  it("describeReasons 多码拼接/空/去重", () => {
    expect(describeReasons(["price_history_missing", "insufficient_trading_days"])).toBe(
      "选定区间内缺少价格行情；可用交易日数量不足",
    );
    expect(describeReasons([])).toBe("");
    expect(describeReasons(["price_history_missing", "price_history_missing"])).toBe("选定区间内缺少价格行情");
  });

  it("describeMissing 多字段/空", () => {
    expect(describeMissing(["financial_snapshot", "technical_indicator"])).toBe("财务快照、技术指标");
    expect(describeMissing([])).toBe("无");
  });
});

// ── stocks URL query 同步 ──
// ── backtest readiness 状态聚合 ──
describe("backtest readiness 状态聚合", () => {
  const READY = {
    status: "READY" as const,
    priceBarsAvailable: true,
    factorDataAvailable: true,
    availableTradingDays: 20,
    requiredTradingDays: 10,
  };
  const PARTIAL = { ...READY, status: "PARTIAL" as const, factorDataAvailable: false };
  const NOT_READY = {
    status: "NOT_READY" as const,
    priceBarsAvailable: false,
    factorDataAvailable: false,
    availableTradingDays: 3,
    requiredTradingDays: 10,
  };

  it("READY 可基础+完整，按钮可点", () => {
    expect(canRunBasicBacktest(READY)).toBe(true);
    expect(canRunFullBacktest(READY)).toBe(true);
    expect(canRunBacktest(READY)).toBe(true);
  });

  it("PARTIAL 仅基础可运行，完整不可", () => {
    expect(canRunBasicBacktest(PARTIAL)).toBe(true);
    expect(canRunFullBacktest(PARTIAL)).toBe(false);
    expect(canRunBacktest(PARTIAL)).toBe(true);
  });

  it("NOT_READY/null 全禁", () => {
    expect(canRunBasicBacktest(NOT_READY)).toBe(false);
    expect(canRunBacktest(NOT_READY)).toBe(false);
    expect(canRunBacktest(null)).toBe(false);
  });

  it("交易日不足不可回测（不绕过校验）", () => {
    const low = { ...NOT_READY, priceBarsAvailable: true, availableTradingDays: 5 };
    expect(canRunBasicBacktest(low)).toBe(false);
  });


});

