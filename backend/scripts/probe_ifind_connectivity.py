"""iFinD 轻量可达性与字段能力探针（只读，不写 DB/缓存/.env，不打印 token）。

用法：
  python scripts/probe_ifind_connectivity.py --json
  python scripts/probe_ifind_connectivity.py --confirm-live --codes 000001,002142,002027 --max-codes 3 --timeout-seconds 10 --json

默认：
- 没有 --confirm-live 时只输出配置与 provider 能力，不发网络请求。
- --confirm-live 时最多请求 3 只股票，不写 DB/缓存/.env。
- 所有输出均不包含 token 原文。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Optional

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

BACKEND_DIR = str(Path(__file__).resolve().parent.parent)


def _mask_token(tok: str) -> Optional[str]:
    if not tok:
        return None
    if len(tok) <= 6:
        return "***"
    return f"{tok[:3]}***{tok[-3:]}"


def _audit_ifind_provider() -> dict:
    """只读审计 iFinD 配置与 provider 能力（不发网络请求）。"""
    result: dict = {
        "tokenConfigured": False,
        "tokenMasked": None,
        "providerFound": False,
        "providerPath": "",
        "implementedMethods": [],
        "configuredFields": {},
    }

    # ── 检查 token ──
    from dotenv import dotenv_values
    env_path = os.path.join(BACKEND_DIR, ".env")
    env = dotenv_values(env_path) if os.path.exists(env_path) else {}
    token = env.get("IFIND_AUTH_TOKEN", "") or os.getenv("IFIND_AUTH_TOKEN", "")
    result["tokenConfigured"] = bool(token)
    result["tokenMasked"] = _mask_token(token)

    # ── 检查 provider 文件 ──
    provider_paths = [
        "app/services/data_provider/ifind_provider.py",
        "app/services/data_provider/ifind_structured_provider.py",
        "app/services/data_provider/ifind_skill_client.py",
    ]
    found_providers = []
    for p in provider_paths:
        full = os.path.join(BACKEND_DIR, p)
        if os.path.exists(full):
            found_providers.append(p)
            result["providerFound"] = True

    result["providerPath"] = found_providers

    # ── 审计 ifind_structured_provider 方法 ──
    try:
        sys.path.insert(0, BACKEND_DIR)
        from app.services.data_provider.ifind_structured_provider import (
            get_quote,
            get_stock_basic,
            get_financial_data,
            get_industry,
            is_available,
        )
        result["implementedMethods"].extend([
            "get_stock_basic", "get_quote", "get_financial_data", "get_industry",
        ])
        # 检查是否有其他方法
        try:
            from app.services.data_provider.ifind_structured_provider import get_valuation
            result["implementedMethods"].append("get_valuation")
        except ImportError:
            pass
        try:
            from app.services.data_provider.ifind_structured_provider import get_concepts
            result["implementedMethods"].append("get_concepts")
        except ImportError:
            pass
        try:
            from app.services.data_provider.ifind_structured_provider import get_turnover_dividend
            result["implementedMethods"].append("get_turnover_dividend")
        except ImportError:
            pass
    except Exception as e:
        result["implementedMethods"].append(f"import_error: {e}")

    # ── 字段能力矩阵 ──
    fields = ["pe", "pb", "roe", "industry", "turnover_rate", "dividend_yield",
              "dv_ratio", "dv_ttm", "market_cap", "concepts"]

    for field in fields:
        result["configuredFields"][field] = {
            "implemented": False,
            "returnedByLive": None,
            "sampleValue": None,
            "notes": "",
        }

    # 基于代码审计标记已实现字段
    if "get_quote" in str(result["implementedMethods"]) or "get_quote" in result["implementedMethods"]:
        result["configuredFields"]["pe"]["implemented"] = True
        result["configuredFields"]["pe"]["notes"] = "via get_quote → _find_column(市盈率,PE)"
        result["configuredFields"]["pb"]["implemented"] = True
        result["configuredFields"]["pb"]["notes"] = "via get_quote → _find_column(市净率,PB)"

    if "get_stock_basic" in result["implementedMethods"]:
        result["configuredFields"]["industry"]["implemented"] = True
        result["configuredFields"]["industry"]["notes"] = "via get_stock_basic → 所属行业"

    if "get_financial_data" in result["implementedMethods"]:
        result["configuredFields"]["roe"]["implemented"] = True
        result["configuredFields"]["roe"]["notes"] = "via get_financial_data → _find_column(ROE,净资产收益率)"

    # 明确缺失的字段
    for field in ["turnover_rate", "dividend_yield", "dv_ratio", "dv_ttm", "market_cap", "concepts"]:
        if not result["configuredFields"][field]["implemented"]:
            result["configuredFields"][field]["notes"] = "not_implemented: iFinD structured provider has no method for this field"

    return result


def _parse_quote_fields(data: dict) -> dict:
    """从 get_quote 返回的 dict 解析字段矩阵。"""
    fields = {}
    for key in ["pe", "pb"]:
        fields[key] = {
            "implemented": True,
            "returnedByLive": data.get(key) is not None,
            "sampleValue": str(data.get(key))[:20] if data.get(key) is not None else None,
            "notes": "via get_quote" if data.get(key) is not None else "field absent in live response",
        }
    return fields


def _parse_financial_fields(data: dict) -> dict:
    """从 get_financial_data 返回的 dict 解析字段矩阵。"""
    fields = {}
    for key in ["roe"]:
        fields[key] = {
            "implemented": True,
            "returnedByLive": data.get(key) is not None,
            "sampleValue": str(data.get(key))[:20] if data.get(key) is not None else None,
            "notes": "via get_financial_data" if data.get(key) is not None else "field absent in live response",
        }
    return fields


def _run_live_probe(codes: list[str], timeout_seconds: int) -> dict:
    """执行 live 探测（最多 3 只股票）。"""
    result: dict = {
        "status": "WARN_UNAVAILABLE",
        "httpStatus": None,
        "elapsedSeconds": 0,
        "symbols": [],
        "fieldMatrix": {},
    }

    if not codes:
        result["status"] = "WARN_UNAVAILABLE"
        result["fieldMatrix"]["_error"] = "no codes provided"
        return result

    started = time.time()

    # 确保 .env 加载到 os.environ（ifind_structured_provider.is_available() 依赖 os.getenv）
    try:
        from dotenv import load_dotenv
        env_path = os.path.join(BACKEND_DIR, ".env")
        load_dotenv(env_path, override=False)
    except Exception:
        pass

    try:
        sys.path.insert(0, BACKEND_DIR)
        from app.services.data_provider.ifind_structured_provider import (
            get_quote, get_stock_basic, get_financial_data, is_available,
        )

        if not is_available():
            result["status"] = "WARN_AUTH_FAILED"
            result["fieldMatrix"]["_error"] = "IFIND_AUTH_TOKEN not configured or empty"
            result["elapsedSeconds"] = round(time.time() - started, 2)
            return result

        # 初始化 fieldMatrix 默认值
        all_fields = ["pe", "pb", "roe", "industry", "turnover_rate",
                      "dividend_yield", "dv_ratio", "dv_ttm", "market_cap", "concepts"]
        for f in all_fields:
            result["fieldMatrix"][f] = {
                "implemented": True,
                "returnedByLive": False,
                "sampleValue": None,
                "notes": "not checked yet",
            }

        any_success = False
        for sym in codes:
            symbol_result: dict = {
                "symbol": sym,
                "quoteAvailable": False,
                "financialAvailable": False,
                "basicAvailable": False,
                "error": None,
            }

            try:
                basic = get_stock_basic(sym)
                if basic:
                    symbol_result["basicAvailable"] = True
                    result["fieldMatrix"]["industry"]["returnedByLive"] = bool(basic.get("industry"))
                    result["fieldMatrix"]["industry"]["sampleValue"] = str(basic.get("industry", ""))[:30]
                    result["fieldMatrix"]["industry"]["notes"] = "via get_stock_basic"

                quote = get_quote(sym)
                if quote:
                    symbol_result["quoteAvailable"] = True
                    any_success = True
                    for field in ["pe", "pb"]:
                        val = quote.get(field)
                        if val is not None:
                            result["fieldMatrix"][field]["returnedByLive"] = True
                            result["fieldMatrix"][field]["sampleValue"] = str(val)[:20]
                            result["fieldMatrix"][field]["notes"] = "via get_quote live"

                fin = get_financial_data(sym)
                if fin:
                    symbol_result["financialAvailable"] = True
                    any_success = True
                    for field in ["roe"]:
                        val = fin.get(field)
                        if val is not None:
                            result["fieldMatrix"][field]["returnedByLive"] = True
                            result["fieldMatrix"][field]["sampleValue"] = str(val)[:20]
                            result["fieldMatrix"][field]["notes"] = "via get_financial_data live"

            except Exception as e:
                symbol_result["error"] = str(e)[:200]

            result["symbols"].append(symbol_result)

        # 标记未实现的字段
        for field in ["turnover_rate", "dividend_yield", "dv_ratio", "dv_ttm", "market_cap", "concepts"]:
            result["fieldMatrix"][field]["implemented"] = False
            result["fieldMatrix"][field]["returnedByLive"] = False
            result["fieldMatrix"][field]["notes"] = "not_implemented_in_ifind_structured_provider"

        if any_success:
            result["status"] = "PASS_LIVE"
        else:
            result["status"] = "WARN_UNAVAILABLE"

    except Exception as e:
        err_str = str(e).lower()
        if "auth" in err_str or "token" in err_str or "401" in err_str or "403" in err_str:
            result["status"] = "WARN_AUTH_FAILED"
        elif "timeout" in err_str:
            result["status"] = "WARN_UNAVAILABLE"
            result["fieldMatrix"]["_error"] = "request timeout"
        else:
            result["status"] = "WARN_UNAVAILABLE"
            result["fieldMatrix"]["_error"] = str(e)[:200]

    result["elapsedSeconds"] = round(time.time() - started, 2)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="iFinD 轻量可达性与字段能力探针")
    parser.add_argument("--confirm-live", action="store_true", default=False,
                        help="执行 live 探测（默认只做代码审计）")
    parser.add_argument("--codes", type=str, default="000001,002142,002027",
                        help="股票代码，逗号分隔")
    parser.add_argument("--max-codes", type=int, default=3,
                        help="最多请求股票数")
    parser.add_argument("--timeout-seconds", type=int, default=10,
                        help="请求超时秒数")
    parser.add_argument("--json", action="store_true", default=False,
                        help="输出 JSON")
    parser.add_argument("--no-token-print", action="store_true", default=True,
                        help="不打印 token（默认 true）")
    args = parser.parse_args()

    # ── Step 1: 代码审计 ──
    audit = _audit_ifind_provider()

    # ── Step 2: Live 探测（如启用） ──
    live_result = None
    if args.confirm_live:
        if not audit["tokenConfigured"]:
            live_result = {
                "status": "WARN_AUTH_FAILED",
                "httpStatus": None,
                "elapsedSeconds": 0,
                "symbols": [],
                "fieldMatrix": {"_error": "IFIND_AUTH_TOKEN not configured"},
            }
        else:
            codes = [s.strip() for s in args.codes.split(",") if s.strip()]
            codes = codes[:args.max_codes]
            live_result = _run_live_probe(codes, args.timeout_seconds)
    else:
        live_result = {
            "status": "DRY_RUN_NO_LIVE",
            "httpStatus": None,
            "elapsedSeconds": 0,
            "symbols": [],
            "fieldMatrix": {},
        }

    # ── 建议 ──
    recommendation = ""
    if audit["tokenConfigured"]:
        if live_result["status"] == "PASS_LIVE":
            recommendation = (
                "iFinD live 可达，当前已支持 pe/pb/roe/industry。"
                "暂不支持 turnover_rate/dividend_yield/dv_ratio/dv_ttm/concepts。"
                "如需扩展这些字段，需要新增 ifind_structured_provider 方法并集成到 provider_router。"
            )
        elif live_result["status"] == "WARN_AUTH_FAILED":
            recommendation = "iFinD token 配置存在但认证失败，请检查 token 有效性。"
        elif live_result["status"] == "WARN_UNAVAILABLE":
            recommendation = "iFinD token 已配置但 live 请求不可达（网络/服务端问题）。"
        else:
            recommendation = "iFinD token 已配置。运行 --confirm-live 验证可达性。"
    else:
        recommendation = "iFinD token 未配置。配置 IFIND_AUTH_TOKEN 后可验证。"

    # ── 输出 ──
    output = {
        "probeTime": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "tokenConfigured": audit["tokenConfigured"],
        "tokenMasked": audit["tokenMasked"],
        "providerFound": audit["providerFound"],
        "providerPath": audit["providerPath"],
        "implementedMethods": audit["implementedMethods"],
        "configuredFields": audit["configuredFields"],
        "liveRequested": args.confirm_live,
        "liveResult": live_result,
        "recommendation": recommendation,
    }

    if args.json:
        print(json.dumps(output, ensure_ascii=False, indent=2))
    else:
        print("=" * 60)
        print("iFinD 轻量可达性与字段能力探针")
        print("=" * 60)
        print(f"tokenConfigured: {audit['tokenConfigured']}")
        print(f"tokenMasked: {audit['tokenMasked']}")
        print(f"providerFound: {audit['providerFound']}")
        print(f"providerPath: {audit['providerPath']}")
        print(f"implementedMethods: {audit['implementedMethods']}")
        print()
        print("--- 字段能力矩阵 ---")
        for field, info in audit["configuredFields"].items():
            impl = "✓" if info["implemented"] else "✗"
            print(f"  {impl} {field}: {info['notes']}")
        print()
        if args.confirm_live:
            print(f"--- Live 探测结果 ---")
            print(f"  status: {live_result['status']}")
            print(f"  elapsed: {live_result['elapsedSeconds']}s")
            for s in live_result.get("symbols", []):
                print(f"  {s['symbol']}: quote={s['quoteAvailable']} fin={s['financialAvailable']} basic={s['basicAvailable']} error={s['error']}")
            print()
            print("--- Live 字段矩阵 ---")
            for field, info in live_result.get("fieldMatrix", {}).items():
                if field.startswith("_"):
                    continue
                rv = "✓" if info.get("returnedByLive") else "✗"
                val = info.get("sampleValue") or "null"
                print(f"  {rv} {field}: {val} ({info.get('notes', '')})")
        print()
        print(f"建议: {recommendation}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
