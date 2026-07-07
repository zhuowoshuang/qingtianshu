"""本地缓存层：JSON 文件缓存 + 过期判断"""
from __future__ import annotations
import json
import time
from pathlib import Path
from typing import Any, Optional

CACHE_DIR = Path(__file__).resolve().parents[2] / "data_cache" / "structured"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

TTL = {
    "quote": 300,           # 5分钟
    "kline": 3600,          # 1小时
    "profile": 86400,       # 24小时（基本面变化少）
    "valuation": 600,       # 10分钟
    "financial": 3600,      # 1小时
    "concepts": 86400,      # 24小时
    "sector": 1800,         # 30分钟
    "detail": 600,          # 10分钟
    "skill_explanation": 3600,  # 1小时
    "library": 300,         # 5分钟（观察池聚合表，避免 15 只串行 live fan-out）
}


def _path(category: str, key: str) -> Path:
    safe = key.replace("/", "_").replace("\\", "_")
    return CACHE_DIR / f"{category}_{safe}.json"


def get(category: str, key: str) -> tuple[Optional[dict], bool]:
    """返回 (data, is_stale)。data=None 表示无缓存。"""
    p = _path(category, key)
    if not p.exists():
        return None, False
    try:
        data = json.loads(p.read_text())
        ts = data.get("_cached_at", 0)
        ttl = TTL.get(category, 600)
        stale = (time.time() - ts) > ttl
        return data, stale
    except Exception:
        return None, False


def put(category: str, key: str, data: dict):
    """写入缓存"""
    data["_cached_at"] = time.time()
    data["_ttl"] = TTL.get(category, 600)
    data["_expire_at"] = time.time() + TTL.get(category, 600)
    _path(category, key).write_text(json.dumps(data, ensure_ascii=False, default=str))


def count() -> int:
    """返回缓存文件数"""
    return len(list(CACHE_DIR.glob("*.json")))


def get_path() -> str:
    """返回缓存目录路径"""
    return str(CACHE_DIR)


# ── K 线缓存 Key 构建 (含 limit/market/period/adjust/version) ──

KLINE_CACHE_SCHEMA_VERSION = 2


def build_kline_cache_key(
    code: str,
    *,
    market: str = "A_SHARE",
    period: str = "day",
    adjust: str = "none",
    limit: int = 250,
) -> str:
    """构建带参数的 K 线缓存 key, 避免不同请求命中相同缓存

    新格式: kline_v2_A_SHARE_600519_day_none_250
    旧格式 (legacy): kline_600519 (仅 code)
    """
    parts = [
        "kline",
        f"v{KLINE_CACHE_SCHEMA_VERSION}",
        market,
        code,
        period,
        adjust,
        str(limit),
    ]
    return "_".join(parts)


def put_kline_safe(code: str, bars: list[dict], *, limit: int = 250) -> bool:
    """写入 K 线缓存 (防短数据覆盖长数据)

    返回 True 表示写入成功, False 表示数据不如已有缓存而跳过
    """
    new_key = build_kline_cache_key(code=code, limit=limit)
    new_count = len(bars)

    # 检查旧缓存 (可能命中不同 key)
    existing_path = _path("kline", new_key)
    if existing_path.exists():
        try:
            existing_data = json.loads(existing_path.read_text())
            existing_count = len(existing_data.get("bars", []))
            existing_end = ""
            if existing_data.get("bars"):
                existing_end = existing_data["bars"][-1].get("date", "")
            new_end = bars[-1].get("date", "") if bars else ""
            # 新数据不比旧数据更完整 → 跳过
            if existing_count > new_count and existing_end >= new_end:
                return False
        except Exception:
            pass

    cache_data = {
        "schemaVersion": KLINE_CACHE_SCHEMA_VERSION,
        "source": bars[0].get("source", "") if bars else "",
        "barsCount": new_count,
        "startDate": bars[0].get("date", "") if bars else "",
        "endDate": bars[-1].get("date", "") if bars else "",
        "bars": bars,
    }
    put("kline", new_key, cache_data)
    return True


def get_kline_cache_meta(code: str, *, limit: int = 250) -> dict:
    """读取 K 线缓存元数据 (不加载 bars)"""
    new_key = build_kline_cache_key(code=code, limit=limit)
    data, stale = get("kline", new_key)
    if data:
        return {
            "key": new_key,
            "count": len(data.get("bars", [])),
            "stale": stale,
            "schemaVersion": data.get("schemaVersion", 1),
            "startDate": data.get("startDate", ""),
            "endDate": data.get("endDate", ""),
        }
    # 检查旧格式
    old_data, old_stale = get("kline", code)
    if old_data:
        return {
            "key": f"kline_{code} (legacy)",
            "count": len(old_data.get("bars", [])),
            "stale": old_stale,
            "schemaVersion": 0,  # legacy
            "startDate": "",
            "endDate": "",
            "legacy": True,
        }
    return {"key": "", "count": 0, "stale": False, "schemaVersion": 0, "startDate": "", "endDate": ""}
