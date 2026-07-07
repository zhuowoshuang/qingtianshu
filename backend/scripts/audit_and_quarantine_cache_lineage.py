"""缓存污染扫描与隔离脚本"""
import json, os, sys, shutil, time
from pathlib import Path
from datetime import datetime

CACHE_DIR = Path(__file__).resolve().parent.parent / "app" / "data_cache" / "structured"
QUARANTINE_BASE = Path(__file__).resolve().parent.parent / "app" / "data_cache" / "quarantine"

def scan_cache():
    if not CACHE_DIR.exists():
        print(f"Cache dir not found: {CACHE_DIR}")
        return [], 0

    files = list(CACHE_DIR.glob("*.json"))
    polluted = []
    clean = 0

    for f in files:
        try:
            d = json.loads(f.read_text())
        except:
            polluted.append({"file": f.name, "reasons": ["parse_error"]})
            continue

        reasons = []

        # 检查旧格式缓存（缺少 lineage 字段）
        if "originProvider" not in d and "provider" not in d and "_cached_at" in d:
            reasons.append("legacy_cache_no_lineage")

        # 检查 sourceStatus 包含 live 但有 _cached_at（说明是缓存文件）
        src = d.get("sourceStatus", d.get("source", ""))
        if "live" in str(src) and "_cached_at" in d:
            reasons.append("cache_file_with_live_status")

        # 检查 name 为空
        name = d.get("name", "")
        if not name and f.name.startswith(("quote_", "profile_")):
            reasons.append("empty_name")

        # 检查 valuation pe/pb 全空
        if f.name.startswith("valuation_"):
            pe = d.get("pe")
            pb = d.get("pb")
            if pe is None and pb is None:
                reasons.append("valuation_all_empty")

        # 检查 financial roe/eps 全空
        if f.name.startswith("financial_"):
            roe = d.get("roe")
            eps = d.get("eps")
            if roe is None and eps is None:
                reasons.append("financial_all_empty")

        # 检查 kline length=0
        if f.name.startswith("kline_"):
            bars = d.get("bars", d.get("klines", []))
            if len(bars) == 0:
                reasons.append("kline_empty")

        # 检查 baostock 来源但没有 usedFallback 标记
        provider = d.get("provider", d.get("source", ""))
        if provider == "baostock" and "public_live" in str(src):
            reasons.append("baostock_without_fallback_marker")

        if reasons:
            polluted.append({"file": f.name, "reasons": reasons})
        else:
            clean += 1

    return polluted, clean


def quarantine_files(polluted, quarantine_dir):
    quarantined = 0
    for item in polluted:
        src = CACHE_DIR / item["file"]
        dst = quarantine_dir / item["file"]
        if src.exists():
            shutil.move(str(src), str(dst))
            quarantined += 1
    return quarantined


def main():
    quarantine = "--quarantine" in sys.argv

    print("=== 缓存污染扫描 ===")
    print(f"Cache dir: {CACHE_DIR}")
    print(f"Mode: {'quarantine' if quarantine else 'read-only'}")
    print()

    polluted, clean = scan_cache()

    print(f"scannedCount: {len(polluted) + clean}")
    print(f"pollutedCount: {len(polluted)}")
    print(f"cleanCount: {clean}")
    print()

    if polluted:
        print("=== 污染清单 ===")
        pollution_types = {}
        for item in polluted:
            for r in item["reasons"]:
                pollution_types[r] = pollution_types.get(r, 0) + 1
            print(f"  {item['file']}: {', '.join(item['reasons'])}")
        print()
        print("pollutionTypes:")
        for k, v in sorted(pollution_types.items(), key=lambda x: -x[1]):
            print(f"  {k}: {v}")

    quarantined = 0
    if quarantine and polluted:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        qdir = QUARANTINE_BASE / ts
        qdir.mkdir(parents=True, exist_ok=True)
        quarantined = quarantine_files(polluted, qdir)
        print(f"\nquarantinePath: {qdir}")
        print(f"quarantinedCount: {quarantined}")
    elif quarantine:
        print("\nNo polluted files to quarantine.")

    print(f"\n=== RESULT: {'PASS' if not polluted else 'WARN'} ===")


if __name__ == "__main__":
    main()
