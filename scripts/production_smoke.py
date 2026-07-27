from __future__ import annotations

import argparse
import json
import ssl
import sys
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def fetch(base_url: str, path: str, *, timeout: float) -> tuple[Any, Any]:
    request = Request(
        f"{base_url.rstrip('/')}{path}",
        headers={"User-Agent": "QingshuProductionSmoke/1.0"},
    )
    context = ssl.create_default_context()
    with urlopen(request, timeout=timeout, context=context) as response:
        raw = response.read()
        content_type = response.headers.get("Content-Type", "")
        body: Any
        if "application/json" in content_type:
            body = json.loads(raw.decode("utf-8"))
        else:
            body = raw.decode("utf-8", errors="replace")
        return body, response.headers


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def run(base_url: str, timeout: float) -> list[str]:
    results: list[str] = []

    health, health_headers = fetch(base_url, "/health", timeout=timeout)
    require(isinstance(health, dict) and health.get("status"), "invalid /health")
    require(bool(health_headers.get("X-Request-ID")), "/health lacks X-Request-ID")
    results.append("health")

    ready, _ = fetch(base_url, "/ready", timeout=timeout)
    require(ready.get("status") == "ready", "/ready is not ready")
    checks = ready.get("checks") or {}
    require(
        all(checks.get(name) is True for name in ("database", "schema", "redis")),
        f"dependency readiness failed: {checks}",
    )
    results.append("ready")

    demo, demo_headers = fetch(base_url, "/demo", timeout=timeout)
    require("清数智算" in demo, "/demo does not contain the product shell")
    require(
        demo_headers.get("X-Content-Type-Options", "").lower() == "nosniff",
        "/demo lacks nosniff",
    )
    results.append("demo")

    query = urlencode({"q": "300750.SZ", "limit": 3})
    search, _ = fetch(base_url, f"/api/v1/stocks/search?{query}", timeout=timeout)
    items = search.get("items") or []
    require(
        any(item.get("symbol") == "300750.SZ" for item in items),
        "A-share search did not return 300750.SZ",
    )
    results.append("search:300750.SZ")

    score, _ = fetch(
        base_url,
        "/api/v1/stocks/300750.SZ/score-card",
        timeout=timeout,
    )
    require(score.get("symbol") == "300750.SZ", "score-card symbol mismatch")
    require(
        bool(
            score.get("data_as_of")
            or score.get("generatedAt")
            or score.get("market_timestamp")
            or score.get("updated_at")
            or (score.get("cache") or {}).get("dataAsOf")
            or (score.get("quote") or {}).get("marketTimestamp")
        ),
        "score-card lacks a data timestamp",
    )
    results.append("score-card:300750.SZ")

    today, _ = fetch(base_url, "/api/v1/dashboard/today", timeout=timeout)
    require(
        isinstance(today, dict)
        and bool(
            today.get("market_date")
            or today.get("as_of")
            or today.get("data_as_of")
            or today.get("asOfMarketDate")
            or today.get("generatedAt")
        ),
        "today dashboard lacks its market date",
    )
    results.append("today-dashboard")
    return results


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run read-only production smoke checks against Qingshu."
    )
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--timeout", type=float, default=20.0)
    args = parser.parse_args()
    try:
        results = run(args.base_url, args.timeout)
    except (HTTPError, URLError, TimeoutError, RuntimeError, ValueError) as exc:
        print(f"production smoke failed: {exc}", file=sys.stderr)
        return 1
    for result in results:
        print(f"PASS {result}")
    print(f"{len(results)}/{len(results)} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
