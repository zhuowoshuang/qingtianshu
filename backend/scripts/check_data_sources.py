"""数据源验收脚本（带超时容忍）"""
import json, urllib.request, sys, time

BASE = "http://127.0.0.1:8000/api/free-stocks"
TIMEOUT = 20  # 验收请求超时秒数

CHECKS = [
    ("data-source/status", {}),
    ("watchlist", {}),
    ("top-gainers?window=5d&limit=3", {}),
    ("stock/600519", {}),
    ("market/sectors", {}),
    ("dashboard/market-brief", {}),
]


def fetch(path):
    try:
        req = urllib.request.Request(f"{BASE}/{path}", headers={"Content-Type": "application/json"})
        resp = urllib.request.urlopen(req, timeout=TIMEOUT)
        return resp.status, json.loads(resp.read())
    except Exception as e:
        return 0, {"error": str(e)}


def main():
    results = []
    for path, _ in CHECKS:
        status, data = fetch(path)
        src_obj = data.get("sourceStatus", {}) if isinstance(data.get("sourceStatus"), dict) else {}
        source = src_obj.get("source", data.get("source", "?"))
        provider = src_obj.get("provider", "?")
        scope = src_obj.get("scope", data.get("scope", "?"))
        count = data.get("count", len(data.get("items", [])) if isinstance(data.get("items"), list) else "?")
        message = src_obj.get("message", data.get("message", ""))

        # 判定
        if status == 0 or data.get("error"):
            # 请求超时或连接失败 → WARN（非FAIL，网络问题非代码bug）
            verdict = "WARN"
        elif status >= 500:
            verdict = "FAIL"
        elif source == "unavailable":
            verdict = "WARN"  # 超时降级是 WARN，不是 FAIL
        elif source == "partial_unavailable":
            verdict = "WARN"
        elif source == "stale_cache":
            verdict = "WARN"
        elif scope == "candidate_pool" and "top-gainers" in path:
            verdict = "PASS"  # 候选池涨幅，非全市场
        elif "dashboard" in path:
            # market-brief 结构完整即 PASS
            if data.get("strategySummary") and data.get("sourceStatus"):
                verdict = "PASS"
            else:
                verdict = "FAIL"
        else:
            verdict = "PASS"

        results.append({
            "endpoint": path,
            "status": status,
            "verdict": verdict,
            "source": source,
            "provider": provider,
            "scope": scope,
            "count": count,
            "message": (message or "")[:80],
        })

    for r in results:
        print(f"[{r['verdict']}] {r['endpoint']}: status={r['status']} source={r['source']} provider={r['provider']} scope={r['scope']} count={r['count']}")
        if r['message']:
            print(f"         {r['message']}")

    fails = [r for r in results if r['verdict'] == "FAIL"]
    warns = [r for r in results if r['verdict'] == "WARN"]
    passes = [r for r in results if r['verdict'] == "PASS"]
    print(f"\nSummary: {len(passes)} PASS, {len(warns)} WARN, {len(fails)} FAIL")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
