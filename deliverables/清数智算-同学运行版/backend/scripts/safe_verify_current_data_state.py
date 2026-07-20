from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.services.cache import stock_cache


def inspect_code(code: str) -> dict:
    result = {}
    for category in ["profile", "quote", "valuation", "financial", "kline", "concepts"]:
        payload, stale = stock_cache.get(category, code)
        if not payload:
            result[category] = {"exists": False}
            continue
        result[category] = {
            "exists": True,
            "stale": stale,
            "legacy": bool(payload.get("legacy")) or payload.get("sourceStatus") == "legacy_stale_cache",
            "sourceStatus": payload.get("sourceStatus", ""),
            "provider": payload.get("originProvider", payload.get("source", "")),
            "updatedAt": payload.get("updatedAt", payload.get("report_period", "")),
            "bars": len(payload.get("bars", [])) if category == "kline" else None,
        }
    return result


def main() -> None:
    codes = ["600519", "600036", "600030", "000568", "002142", "300059"]
    print("=== safe_verify_current_data_state ===")
    print(f"cache_path={stock_cache.get_path()}")
    print(f"cache_files={stock_cache.count()}")
    print()

    for code in codes:
        data = inspect_code(code)
        ready = data["quote"]["exists"] and data["profile"]["exists"]
        stale_or_legacy = any(data[item].get("stale") or data[item].get("legacy") for item in data if data[item].get("exists"))
        print(
            f"{code}: ready={'yes' if ready else 'no'} "
            f"stale_or_legacy={'yes' if stale_or_legacy else 'no'} "
            f"quote={data['quote'].get('sourceStatus', '-') or '-'} "
            f"profile={data['profile'].get('sourceStatus', '-') or '-'} "
            f"valuation={data['valuation'].get('sourceStatus', '-') or '-'} "
            f"financial={data['financial'].get('sourceStatus', '-') or '-'}"
        )

    legacy_count = 0
    stale_count = 0
    for file in Path(stock_cache.get_path()).glob("*.json"):
        payload = json.loads(file.read_text(encoding="utf-8", errors="ignore"))
        if payload.get("legacy") or payload.get("sourceStatus") == "legacy_stale_cache":
            legacy_count += 1
        elif payload.get("_cached_at") and payload.get("_ttl") and payload["_cached_at"] + payload["_ttl"] < __import__("time").time():
            stale_count += 1

    print()
    print(f"legacy_cache_files={legacy_count}")
    print(f"stale_cache_files={stale_count}")
    print("live_probe=skipped")


if __name__ == "__main__":
    main()
