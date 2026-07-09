/**
 * researchFilters 纯函数测试（Vitest 版，直接 import .ts 消除 .js 镜像同步风险）。
 * 运行：npm run test:vitest
 */
import { describe, expect, it } from "vitest";

import {
  FORMAL_TYPE_RANK,
  RISK_TYPE_RANK,
  isFormalSignal,
  isRiskSignal,
  sortSignalsByPriority,
  describeReasons,
  describeMissing,
  stocksFilterToQueryString,
  parseStocksFilterFromParams,
  canRunBasicBacktest,
  canRunFullBacktest,
  canRunBacktest,
  backtestRunButtonLabel,
  readinessStatusLabel,
  isReadinessForSymbol,
} from "@/lib/researchFilters";

// ── signals 排序 ──
describe("signals 排序契约", () => {
  it("formal BUY 必须排在 ADD/WATCH 前", () => {
    const items = [
      { signal_type: "WATCH", signal_strength: 5, total_score: 70, symbol: "A" },
      { signal_type: "ADD", signal_strength: 3, total_score: 80, symbol: "B" },
      { signal_type: "BUY", signal_strength: 2, total_score: 90, symbol: "C" },
    ];
    const sorted = sortSignalsByPriority(items, "formal");
    expect(sorted[0].signal_type).toBe("BUY");
    expect(sorted.map((i) => i.signal_type)).toEqual(["BUY", "ADD", "WATCH"]);
  });

  it("同类 BUY 按 signal_strength DESC", () => {
    const items = [
      { signal_type: "BUY", signal_strength: 2, total_score: 90, symbol: "A" },
      { signal_type: "BUY", signal_strength: 5, total_score: 80, symbol: "B" },
    ];
    expect(sortSignalsByPriority(items, "formal")[0].signal_strength).toBe(5);
  });

  it("同分时 symbol ASC 稳定", () => {
    const items = [
      { signal_type: "BUY", signal_strength: 5, total_score: 90, symbol: "B" },
      { signal_type: "BUY", signal_strength: 5, total_score: 90, symbol: "A" },
    ];
    expect(sortSignalsByPriority(items, "formal")[0].symbol).toBe("A");
  });

  it("risk: SELL→REDUCE→DATA_INSUFFICIENT", () => {
    const items = [
      { signal_type: "DATA_INSUFFICIENT", signal_strength: 1, total_score: 30, symbol: "D" },
      { signal_type: "REDUCE", signal_strength: 4, total_score: 40, symbol: "E" },
      { signal_type: "SELL", signal_strength: 5, total_score: 50, symbol: "F" },
    ];
    expect(sortSignalsByPriority(items, "risk").map((i) => i.signal_type)).toEqual([
      "SELL",
      "REDUCE",
      "DATA_INSUFFICIENT",
    ]);
  });

  it("risk/formal 命离", () => {
    expect(isRiskSignal("BUY")).toBe(false);
    expect(isRiskSignal("SELL")).toBe(true);
    expect(isFormalSignal("SELL", "real_calculated")).toBe(false);
    expect(isFormalSignal("BUY", "real_calculated")).toBe(true);
    expect(isFormalSignal("BUY", "quick_seed_demo")).toBe(false);
  });
});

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
describe("stocks URL query 同步", () => {
  it("keyword 中文 encode，page=1 省略", () => {
    expect(stocksFilterToQueryString({ keyword: "海康", market: "", rating: "", page: 1 })).toBe(
      "/stocks?keyword=%E6%B5%B7%E5%BA%B7",
    );
  });

  it("多参数同步", () => {
    expect(stocksFilterToQueryString({ keyword: "", market: "A_SHARE", rating: "BUY", page: 2 })).toBe(
      "/stocks?market=A_SHARE&rating=BUY&page=2",
    );
  });

  it("空态回 /stocks", () => {
    expect(stocksFilterToQueryString({ keyword: "", market: "", rating: "", page: 1 })).toBe("/stocks");
  });

  it("解析完整 URL query / 空 / 非法 page", () => {
    const params1 = new URLSearchParams("keyword=海康&market=A_SHARE&rating=BUY&page=3");
    expect(parseStocksFilterFromParams(params1)).toEqual({
      keyword: "海康",
      market: "A_SHARE",
      rating: "BUY",
      page: 3,
    });
    expect(parseStocksFilterFromParams(new URLSearchParams(""))).toEqual({
      keyword: "",
      market: "",
      rating: "",
      page: 1,
    });
    expect(parseStocksFilterFromParams(new URLSearchParams("page=-5")).page).toBe(1);
  });
});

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

  it("按钮文案/状态文案", () => {
    expect(backtestRunButtonLabel(READY)).toBe("运行回测");
    expect(backtestRunButtonLabel(PARTIAL)).toBe("运行基础行情回测");
    expect(backtestRunButtonLabel(NOT_READY)).toBe("暂不满足回测条件");
    expect(backtestRunButtonLabel(null)).toBe("暂不满足回测条件");
    expect(backtestRunButtonLabel(READY, true)).toBe("正在执行回测…");
    expect(readinessStatusLabel(READY)).toBe("数据准备完成");
    expect(readinessStatusLabel(PARTIAL)).toBe("基础行情可用");
    expect(readinessStatusLabel(NOT_READY)).toBe("暂不满足回测条件");
    expect(readinessStatusLabel(null)).toBe("正在检查");
  });

  it("竞态保护：symbol 必须一致", () => {
    expect(isReadinessForSymbol({ symbol: "002415" }, "002415")).toBe(true);
    expect(isReadinessForSymbol({ symbol: "002415" }, "688261")).toBe(false);
    expect(isReadinessForSymbol(null, "002415")).toBe(false);
    expect(isReadinessForSymbol({ symbol: "002415" }, "")).toBe(false);
  });
});

// ── 镜像一致性校验（直接 import .ts，无需 .js 镜像）──
describe("镜像一致性", () => {
  it("FORMAL/RISK TYPE_RANK 键值", () => {
    expect(FORMAL_TYPE_RANK.BUY).toBe(0);
    expect(FORMAL_TYPE_RANK.WATCH).toBe(2);
    expect(RISK_TYPE_RANK.SELL).toBe(0);
    expect(RISK_TYPE_RANK.DATA_INSUFFICIENT).toBe(2);
  });
});
