from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env", override=False)

from app.services.data_provider.proxy_circuit_breaker import reset, snapshot as proxy_snapshot
from app.services.data_provider.tushare_provider import get_proxy_host, is_available, test_connection


def main() -> None:
    print("=== verify_tushare_proxy_live ===")
    print(f"tokenConfigured={is_available()}")
    print(f"proxyHost={get_proxy_host() or 'none'}")
    reset()
    before = proxy_snapshot()
    print(f"circuitBefore={before['status']}")
    ok, error = test_connection(force_live=True)
    after = proxy_snapshot()
    print(f"liveOk={ok}")
    print(f"error={error or ''}")
    print(f"circuitAfter={after['status']}")
    print(f"failureType={after.get('lastFailureType')}")
    print(f"failureCount={after['failureCount']}")
    print(f"emptyRowsCount={after['emptyRowsCount']}")


if __name__ == "__main__":
    main()
