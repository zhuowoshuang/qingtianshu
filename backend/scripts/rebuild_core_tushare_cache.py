from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env", override=False)

from app.services.cache import stock_cache
from app.services.data_provider.proxy_circuit_breaker import snapshot as proxy_snapshot
from app.services.data_provider.provider_router import (
    get_financial_indicator,
    get_kline,
    get_quote,
    get_stock_profile,
    get_valuation,
)

DEFAULT_CODES = ["600519", "600036", "600030", "000568", "002142", "300059"]


def main() -> None:
    codes = DEFAULT_CODES
    if "--codes" in sys.argv:
        index = sys.argv.index("--codes")
        if index + 1 < len(sys.argv):
            codes = [item.strip() for item in sys.argv[index + 1].split(",") if item.strip()]

    circuit = proxy_snapshot()
    if circuit.get("status") == "open" and "--ignore-circuit" not in sys.argv:
        print("circuit=open, abort rebuild")
        return

    print("=== rebuild_core_tushare_cache ===")
    print(f"codes={codes}")
    print(f"cache_path={stock_cache.get_path()}")
    print()

    for code in codes:
        quote, quote_lineage = get_quote(code, request_mode="force_live")
        profile, profile_lineage = get_stock_profile(code, request_mode="force_live")
        valuation, valuation_lineage = get_valuation(code, request_mode="force_live")
        financial, financial_lineage = get_financial_indicator(code, request_mode="force_live")
        bars, kline_lineage = get_kline(code, 120, request_mode="force_live")
        print(
            f"{code}: quote={quote_lineage.sourceStatus} "
            f"profile={profile_lineage.sourceStatus} "
            f"valuation={valuation_lineage.sourceStatus} "
            f"financial={financial_lineage.sourceStatus} "
            f"kline={kline_lineage.sourceStatus} bars={len(bars)}"
        )
        time.sleep(1)


if __name__ == "__main__":
    main()
