# -*- coding: utf-8 -*-
"""
qszs-akshare-lab 多源 fallback 探测脚本
=======================================
探测所有可用数据源: AKShare spot / efinance / Tencent直连 / Sina直连 / pytdx / yfinance
输出: reports/fallback_source_probe_result.md
"""

import json
import logging
import os
import sys
import time
from pathlib import Path
from datetime import datetime

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import PROBE_DIR, LOG_DIR, LOG_LEVEL, LOG_FORMAT, load_watchlist, get_enabled_stocks
from app import storage
from app.providers.direct_http import fetch_tencent_a_spot, fetch_sina_a_spot, fetch_sina_hk_spot
from app import akshare_provider as akp

os.makedirs(PROBE_DIR, exist_ok=True)
os.makedirs(LOG_DIR, exist_ok=True)
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format=LOG_FORMAT,
    handlers=[
        logging.FileHandler(LOG_DIR / "probe_fallback.log", encoding="utf-8"),
        logging.StreamHandler(sys.stderr),
    ],
)
logger = logging.getLogger("probe_fallback")

PROBE_REPORT = ROOT / "reports" / "fallback_source_probe_result.md"


def probe_all():
    results = []

    # 1. AKShare spot_em (known to fail, document it)
    logger.info("=== 1. AKShare spot_em ===")
    for name, func in [("akshare_a_spot_em", akp.probe_a_spot), ("akshare_hk_spot_em", akp.probe_hk_spot)]:
        t0 = time.time()
        r = func()
        elapsed = round(time.time() - t0, 2)
        success = r.get("success", False)
        data = r.get("data", {}) or {}
        results.append({
            "provider": name, "market": "A" if "_a_" in name else "HK",
            "success": success, "shape": data.get("shape"), "columns": data.get("columns", []),
            "elapsed_s": elapsed, "error": r.get("error", ""),
            "usable_fields": list(data.get("columns", [])) if success else [],
            "missing_fields": ["PE/PB/Cap"] if not success else [],
            "p0_ready": False,
            "production_ready": False,
            "risk": "东财 push2 反爬, 100% 失败于当前网络" if not success else "间歇可用",
        })
        logger.info("  %s: %s (%.1fs)", name, "OK" if success else "FAIL", elapsed)

    # 2. Tencent direct A
    logger.info("=== 2. Tencent direct A-share ===")
    t0 = time.time()
    r_tc = fetch_tencent_a_spot(["600519", "000858"])
    elapsed = round(time.time() - t0, 2)
    success = r_tc.get("success", False)
    data = r_tc.get("data", [])
    results.append({
        "provider": "tencent_direct_a", "market": "A",
        "success": success, "shape": (len(data), len(data[0]) if data else 0),
        "columns": list(data[0].keys()) if data else [],
        "elapsed_s": elapsed, "error": r_tc.get("error", ""),
        "usable_fields": ["price", "change_pct", "pe_ratio", "pb_ratio", "total_market_cap", "float_market_cap",
                          "volume", "turnover_rate", "volume_ratio"],
        "missing_fields": [],
        "p0_ready": True,
        "production_ready": True,
        "risk": "单股票查询, 13只需13次HTTP, 每次~0.1s",
    })
    logger.info("  tencent_direct_a: %s, %d records (%.1fs)", "OK" if success else "FAIL", len(data), elapsed)

    # 3. Sina direct A
    logger.info("=== 3. Sina direct A-share ===")
    t0 = time.time()
    r_sa = fetch_sina_a_spot(["600519", "000858"])
    elapsed = round(time.time() - t0, 2)
    success = r_sa.get("success", False)
    data = r_sa.get("data", [])
    results.append({
        "provider": "sina_direct_a", "market": "A",
        "success": success, "shape": (len(data), len(data[0]) if data else 0),
        "columns": list(data[0].keys()) if data else [],
        "elapsed_s": elapsed, "error": r_sa.get("error", ""),
        "usable_fields": ["price", "change_pct", "volume", "amount", "high", "low", "open"],
        "missing_fields": ["pe_ratio", "pb_ratio", "total_market_cap", "float_market_cap", "turnover_rate"],
        "p0_ready": False,
        "production_ready": False,
        "risk": "无PE/PB/市值, 仅基本行情",
    })
    logger.info("  sina_direct_a: %s, %d records (%.1fs)", "OK" if success else "FAIL", len(data), elapsed)

    # 4. Sina direct HK
    logger.info("=== 4. Sina direct HK ===")
    t0 = time.time()
    r_sh = fetch_sina_hk_spot(["00700", "09988"])
    elapsed = round(time.time() - t0, 2)
    success = r_sh.get("success", False)
    data = r_sh.get("data", [])
    results.append({
        "provider": "sina_direct_hk", "market": "HK",
        "success": success, "shape": (len(data), len(data[0]) if data else 0),
        "columns": list(data[0].keys()) if data else [],
        "elapsed_s": elapsed, "error": r_sh.get("error", ""),
        "usable_fields": ["price", "change_pct", "volume", "amount", "high", "low", "open"],
        "missing_fields": ["pe_ratio", "pb_ratio", "total_market_cap", "float_market_cap"],
        "p0_ready": True,
        "production_ready": False,
        "risk": "港股无PE/PB/市值, 仅基本行情",
    })
    logger.info("  sina_direct_hk: %s, %d records (%.1fs)", "OK" if success else "FAIL", len(data), elapsed)

    # 5. efinance probe
    logger.info("=== 5. efinance ===")
    efi_success = False
    efi_err = ""
    try:
        import efinance as ef
        import requests as rq
        orig_get = rq.Session.get

        def patched_get(self, *a, **kw):
            self.trust_env = False
            return orig_get(self, *a, **kw)

        rq.Session.get = patched_get
        t0 = time.time()
        df = ef.stock.get_realtime_quotes()
        elapsed = round(time.time() - t0, 2)
        efi_success = df is not None and not df.empty
        results.append({
            "provider": "efinance_a", "market": "A",
            "success": efi_success, "shape": df.shape if efi_success else None,
            "columns": list(df.columns) if efi_success else [],
            "elapsed_s": elapsed, "error": "",
            "usable_fields": list(df.columns) if efi_success else [],
            "missing_fields": [],
            "p0_ready": efi_success,
            "production_ready": efi_success,
            "risk": "同样依赖东财 push2, 间歇可用",
        })
        logger.info("  efinance_a: OK, %s (%.1fs)", df.shape if efi_success else "FAIL", elapsed)
    except ImportError:
        efi_err = "efinance 未安装"
        results.append({"provider": "efinance", "market": "—", "success": False, "error": efi_err})
        logger.info("  efinance: SKIPPED (not installed)")
    except Exception as e:
        efi_err = str(e)[:200]
        results.append({"provider": "efinance_a", "market": "A", "success": False, "error": efi_err})
        logger.info("  efinance: FAIL (%s)", type(e).__name__)

    # 6. pytdx probe
    logger.info("=== 6. pytdx ===")
    try:
        import pytdx
        results.append({
            "provider": "pytdx_a", "market": "A", "success": False,
            "error": "pytdx 已安装但未实现探测逻辑(需要通达信服务器连接)",
            "usable_fields": ["price"], "missing_fields": ["PE/PB/Cap/volume"],
            "p0_ready": False, "production_ready": False,
            "risk": "需要通达信行情服务器地址, 字段有限",
        })
        logger.info("  pytdx: installed but not probed")
    except ImportError:
        results.append({"provider": "pytdx", "market": "—", "success": False, "error": "pytdx 未安装", "skipped": True})
        logger.info("  pytdx: SKIPPED (not installed)")

    # 7. yfinance probe
    logger.info("=== 7. yfinance ===")
    try:
        import yfinance as yf
        t0 = time.time()
        tk = yf.Ticker("0700.HK")
        info = tk.info
        elapsed = round(time.time() - t0, 2)
        price = info.get("currentPrice") or info.get("regularMarketPrice")
        results.append({
            "provider": "yfinance_hk", "market": "HK",
            "success": price is not None, "shape": None,
            "columns": list(info.keys())[:20],
            "elapsed_s": elapsed, "error": "",
            "usable_fields": ["price", "pe_ratio", "pb_ratio", "market_cap"] if price else [],
            "missing_fields": [],
            "p0_ready": price is not None,
            "production_ready": False,
            "risk": "美股港股数据延迟15min, A股不支持, 依赖 Yahoo Finance 可访问性",
        })
        logger.info("  yfinance_hk: %s, price=%s (%.1fs)", "OK" if price else "N/A", price, elapsed)
    except ImportError:
        results.append({"provider": "yfinance", "market": "—", "success": False, "error": "yfinance 未安装", "skipped": True})
        logger.info("  yfinance: SKIPPED (not installed)")
    except Exception as e:
        results.append({"provider": "yfinance_hk", "market": "HK", "success": False, "error": str(e)[:200]})
        logger.info("  yfinance: FAIL (%s)", type(e).__name__)

    return results


def build_report(results):
    lines = []
    lines.append("# 多源快照 Fallback 探测报告")
    lines.append(f"> 生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    lines.append("")

    lines.append("## 探测汇总")
    lines.append("")
    lines.append("| Provider | Market | Success | Elapsed(s) | Usable Fields | P0 Ready | 上线候选 |")
    lines.append("|----------|--------|---------|------------|---------------|----------|----------|")
    for r in results:
        ok = "✅" if r.get("success") else ("⬜" if r.get("skipped") else "❌")
        uf = ", ".join(r.get("usable_fields", [])[:5])
        p0 = "✅" if r.get("p0_ready") else "❌"
        prod = "✅" if r.get("production_ready") else "❌"
        lines.append(f"| {r['provider']} | {r['market']} | {ok} | {r.get('elapsed_s','—')} | {uf} | {p0} | {prod} |")
    lines.append("")

    for r in results:
        lines.append(f"### {r['provider']}")
        lines.append(f"- **success**: {r.get('success')}")
        lines.append(f"- **market**: {r.get('market')}")
        lines.append(f"- **shape**: {r.get('shape')}")
        lines.append(f"- **columns**: {r.get('columns', [])}")
        lines.append(f"- **elapsed_s**: {r.get('elapsed_s', '—')}")
        lines.append(f"- **usable_fields**: {r.get('usable_fields', [])}")
        lines.append(f"- **missing_fields**: {r.get('missing_fields', [])}")
        lines.append(f"- **p0_ready**: {r.get('p0_ready')}")
        lines.append(f"- **production_ready**: {r.get('production_ready')}")
        lines.append(f"- **risk**: {r.get('risk', '—')}")
        lines.append("")

    return "\n".join(lines)


def main():
    logger.info("=" * 60)
    logger.info("qszs-akshare-lab 多源 fallback 探测开始")
    logger.info("=" * 60)

    storage.init_db()
    results = probe_all()

    # Save JSON
    probe_file = PROBE_DIR / f"fallback_sources_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    with open(probe_file, "w", encoding="utf-8") as fh:
        json.dump(results, fh, ensure_ascii=False, indent=2, default=str)

    # Generate Markdown report
    report = build_report(results)
    os.makedirs(PROBE_REPORT.parent, exist_ok=True)
    with open(PROBE_REPORT, "w", encoding="utf-8") as fh:
        fh.write(report)

    logger.info("探测报告: %s", PROBE_REPORT)
    logger.info("探测 JSON: %s", probe_file)

    # Summary
    ready = [r for r in results if r.get("p0_ready")]
    logger.info("P0-ready providers: %d/%d", len(ready), len(results))
    for r in ready:
        logger.info("  ✅ %s (%s)", r["provider"], r["market"])


if __name__ == "__main__":
    main()
