"""恢复 quarantine 缓存为 legacy_stale_cache"""
import json, os, sys, time, shutil
from pathlib import Path
from datetime import datetime

CACHE_DIR = Path(__file__).resolve().parent.parent / "app" / "data_cache" / "structured"
QUARANTINE_BASE = Path(__file__).resolve().parent.parent / "app" / "data_cache" / "quarantine"


def find_latest_quarantine():
    dirs = sorted(QUARANTINE_BASE.glob("*"), reverse=True)
    for d in dirs:
        if d.is_dir() and list(d.glob("*.json")):
            return d
    return None


def migrate_file(src: Path, dst: Path, codes_filter: list[str] = None) -> bool:
    """迁移单个缓存文件"""
    try:
        d = json.loads(src.read_text())
    except:
        return False

    # 如果指定了股票代码，只恢复那些
    fname = src.stem  # e.g. quote_600519
    if codes_filter:
        code = fname.split("_", 1)[1] if "_" in fname else ""
        if code not in codes_filter:
            return False

    # 添加 lineage 字段
    origin_provider = d.get("source", d.get("provider", "tushare"))
    origin_status = d.get("sourceStatus", "tushare_proxy_live")

    d["originProvider"] = origin_provider
    d["originSourceStatus"] = origin_status
    d["provider"] = origin_provider
    d["sourceMode"] = "cache"
    d["sourceStatus"] = "legacy_stale_cache"
    d["usedCache"] = True
    d["usedFallback"] = False
    d["liveFetchOk"] = False
    d["legacy"] = True
    d["migratedAt"] = datetime.now().isoformat()
    d["_cached_at"] = time.time()
    d["_ttl"] = 3600  # 1 hour
    d["_expire_at"] = time.time() + 3600

    # dataQuality
    category = fname.split("_")[0] if "_" in fname else ""
    missing = []
    if category == "quote":
        if not d.get("name"):
            missing.append("name")
        if not d.get("latestPrice"):
            missing.append("latestPrice")
    elif category == "profile":
        if not d.get("name"):
            missing.append("name")
    elif category == "valuation":
        if not d.get("pe") and not d.get("pb"):
            missing.extend(["pe", "pb"])
    elif category == "financial":
        if not d.get("roe") and not d.get("eps"):
            missing.extend(["roe", "eps"])

    d["dataQuality"] = {
        "complete": len(missing) == 0,
        "missingFields": missing,
    }

    dst.write_text(json.dumps(d, ensure_ascii=False, default=str))
    return True


def main():
    codes_filter = None
    if "--codes" in sys.argv:
        idx = sys.argv.index("--codes")
        if idx + 1 < len(sys.argv):
            codes_filter = sys.argv[idx + 1].split(",")

    qdir = find_latest_quarantine()
    if not qdir:
        print("No quarantine directory found")
        return

    files = list(qdir.glob("*.json"))
    print(f"=== 恢复 quarantine 缓存 ===")
    print(f"Quarantine: {qdir}")
    print(f"Files: {len(files)}")
    if codes_filter:
        print(f"Filter: {codes_filter}")
    print()

    restored = 0
    skipped = 0
    errors = 0

    for f in sorted(files):
        dst = CACHE_DIR / f.name
        if dst.exists():
            skipped += 1
            continue
        if migrate_file(f, dst, codes_filter):
            restored += 1
        else:
            errors += 1

    print(f"restored: {restored}")
    print(f"skipped (already exists): {skipped}")
    print(f"errors: {errors}")
    print(f"total cache files: {len(list(CACHE_DIR.glob('*.json')))}")


if __name__ == "__main__":
    main()
