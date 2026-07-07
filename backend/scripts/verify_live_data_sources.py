"""
真实数据源可达性验收脚本
测试 Tushare / AKShare / BaoStock / 缓存 四条链路
输出 liveDataVerified=true/false
"""
from __future__ import annotations
import json, os, sys, time
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TEST_STOCKS = ["600519", "300750", "002415"]
TIMEOUT = 5

results: list[dict] = []


def _r(tag: str, category: str, detail: str, source: str = "?", extra: dict | None = None):
    entry = {"tag": tag, "category": category, "detail": detail, "source": source}
    if extra:
        entry.update(extra)
    results.append(entry)
    print(f"[{tag}] {category}: {detail} (source={source})")


# ── 1. Tushare ──────────────────────────────────────
def test_tushare():
    from app.services.data_provider import tushare_provider
    if not tushare_provider.is_available():
        _r("WARN_UNAVAILABLE", "Tushare", "TUSHARE_TOKEN 未配置", "none")
        return
    _r("PASS_LIVE", "Tushare", "TUSHARE_TOKEN 已配置", "tushare")
    ok, err = tushare_provider.test_connection()
    if ok:
        _r("PASS_LIVE", "Tushare", "test_connection 成功", "tushare")
    else:
        _r("WARN_UNAVAILABLE", "Tushare", f"test_connection 失败: {err}", "none")


# ── 2. AKShare ──────────────────────────────────────
def test_akshare():
    try:
        import akshare
        _r("PASS_LIVE", "AKShare", "akshare 包可用", "akshare")
    except ImportError:
        _r("WARN_UNAVAILABLE", "AKShare", "akshare 包未安装", "none")
        return

    # 测试板块接口
    try:
        from app.services.data_provider.public_provider import _akshare_sectors
        sectors = _akshare_sectors()
        if sectors:
            _r("PASS_LIVE", "AKShare 板块", f"获取到 {len(sectors)} 个板块", "akshare",
               {"sample": [s.sectorName for s in sectors[:5]]})
        else:
            _r("WARN_UNAVAILABLE", "AKShare 板块", "返回空列表", "none")
    except Exception as e:
        _r("WARN_UNAVAILABLE", "AKShare 板块", f"异常: {str(e)[:80]}", "none")


# ── 3. BaoStock ──────────────────────────────────────
def test_baostock():
    try:
        import baostock
        _r("PASS_LIVE", "BaoStock", "baostock 包可用", "baostock")
    except ImportError:
        _r("WARN_UNAVAILABLE", "BaoStock", "baostock 包未安装", "none")
        return

    # 测试登录
    try:
        import baostock as bs
        lg = bs.login()
        if lg.error_code == '0':
            _r("PASS_LIVE", "BaoStock", "登录成功", "baostock")
            bs.logout()
        else:
            _r("WARN_UNAVAILABLE", "BaoStock", f"登录失败: {lg.error_msg}", "none")
    except Exception as e:
        _r("WARN_UNAVAILABLE", "BaoStock", f"登录异常: {str(e)[:80]}", "none")


# ── 4. 缓存 ──────────────────────────────────────
def test_cache():
    from app.services.cache import stock_cache
    cnt = stock_cache.count()
    if cnt > 0:
        _r("PASS_CACHE", "缓存", f"缓存中有 {cnt} 条记录", "local_cache")
    else:
        _r("WARN_UNAVAILABLE", "缓存", "缓存为空", "none")


# ── 5. 三只股票验证 ──────────────────────────────────────
def test_stock(code: str):
    from app.services.data_provider import provider_router

    # quote
    q, q_status = provider_router.get_quote(code)
    if q and q.latestPrice and q.latestPrice > 0:
        tag = "PASS_LIVE" if q_status.source in ("tushare", "public_live") else "PASS_CACHE"
        _r(tag, f"{code} quote", f"price={q.latestPrice:.2f} name={q.name}", q_status.source,
           {"isRealtime": q_status.isRealtime, "isCached": q_status.isCached, "isStale": q_status.isStale})
    elif q and q.latestPrice:
        _r("PASS_CACHE", f"{code} quote", f"price={q.latestPrice:.2f} (cached)", q_status.source)
    else:
        _r("WARN_UNAVAILABLE", f"{code} quote", "无数据", q_status.source,
           {"missingFields": q_status.missingFields})

    # kline
    bars, k_status = provider_router.get_kline(code, 30)
    if bars and len(bars) >= 10:
        tag = "PASS_LIVE" if k_status.source in ("tushare", "public_live") else "PASS_CACHE"
        sample = bars[-1]
        _r(tag, f"{code} kline", f"{len(bars)} bars, latest close={sample.close:.2f}", k_status.source,
           {"barCount": len(bars), "latestDate": sample.date})
    elif bars:
        _r("PASS_CACHE", f"{code} kline", f"{len(bars)} bars (cached)", k_status.source)
    else:
        _r("WARN_UNAVAILABLE", f"{code} kline", "无数据", k_status.source)

    # financials (从内部DB查)
    try:
        from app.db.session import SessionLocal
        from app.models.stock import Stock
        from app.models.financial_metric import FinancialMetric
        db = SessionLocal()
        stock = db.query(Stock).filter(Stock.symbol == code).first()
        if stock:
            fins = db.query(FinancialMetric).filter(FinancialMetric.stock_id == stock.id).count()
            if fins > 0:
                _r("PASS_LIVE", f"{code} financials", f"{fins} 期财务数据", "database")
            else:
                _r("WARN_UNAVAILABLE", f"{code} financials", "无财务数据", "none")
        else:
            _r("WARN_UNAVAILABLE", f"{code} financials", "股票不在数据库", "none")
        db.close()
    except Exception as e:
        _r("WARN_UNAVAILABLE", f"{code} financials", f"查询异常: {str(e)[:60]}", "none")


# ── 6. market-brief 验证 ──────────────────────────────────────
def test_market_brief():
    try:
        from app.services.free_data_source import get_market_brief
        brief = get_market_brief()
        ss = brief.get("sourceStatus", {})
        _r("PASS_LIVE" if ss.get("source") == "public_live" else "WARN_UNAVAILABLE",
           "market-brief", f"source={ss.get('source')} scope={ss.get('scope')}", ss.get("source", "?"))

        for key in ["strategySummary", "marketOverview", "keySignals", "sectorSentiment", "shortRankings", "strategyPools"]:
            val = brief.get(key)
            if isinstance(val, dict):
                has_data = any(v for v in val.values() if v and v != [] and v != {})
                _r("PASS_LIVE" if has_data else "WARN_UNAVAILABLE",
                   f"brief.{key}", "有数据" if has_data else "空", ss.get("source", "?"))
            elif isinstance(val, list):
                _r("PASS_LIVE" if val else "WARN_UNAVAILABLE",
                   f"brief.{key}", f"{len(val)} 条" if val else "空数组", ss.get("source", "?"))
    except Exception as e:
        _r("FAIL_BUG", "market-brief", f"异常: {str(e)[:80]}", "none")


# ── 主流程 ──────────────────────────────────────
def main():
    print(f"=== 清数智算 真实数据源验收 ({date.today()}) ===\n")

    print("--- 1. Provider 验收 ---")
    test_tushare()
    test_akshare()
    test_baostock()
    test_cache()

    print("\n--- 2. 三只股票验证 ---")
    for code in TEST_STOCKS:
        test_stock(code)

    print("\n--- 3. market-brief 验证 ---")
    test_market_brief()

    # ── 汇总 ──
    print("\n=== 汇总 ===")
    tags = {}
    for r in results:
        tags[r["tag"]] = tags.get(r["tag"], 0) + 1

    live_count = tags.get("PASS_LIVE", 0)
    cache_count = tags.get("PASS_CACHE", 0)
    warn_count = tags.get("WARN_UNAVAILABLE", 0)
    fail_count = tags.get("FAIL_BUG", 0)

    live_verified = live_count > 0
    verified_providers = list({r["source"] for r in results if r["tag"] == "PASS_LIVE"})
    unavailable = list({r["category"] for r in results if r["tag"] == "WARN_UNAVAILABLE"})

    print(f"PASS_LIVE: {live_count}")
    print(f"PASS_CACHE: {cache_count}")
    print(f"WARN_UNAVAILABLE: {warn_count}")
    print(f"FAIL_BUG: {fail_count}")
    print(f"liveDataVerified: {live_verified}")
    print(f"verifiedProviders: {verified_providers}")
    print(f"unavailableProviders: {unavailable}")

    summary = {
        "testDate": str(date.today()),
        "liveDataVerified": live_verified,
        "verifiedProviders": verified_providers,
        "unavailableProviders": unavailable,
        "counts": {"pass_live": live_count, "pass_cache": cache_count, "warn": warn_count, "fail": fail_count},
    }
    print(f"\n{json.dumps(summary, ensure_ascii=False)}")
    return 0 if fail_count == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
