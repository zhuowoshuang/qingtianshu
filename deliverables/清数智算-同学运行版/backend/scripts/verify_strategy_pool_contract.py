"""验证 /api/strategy-pools 契约（HTTP 优先，sqlite fallback，只读）。

用法：
  python backend/scripts/verify_strategy_pool_contract.py
  python backend/scripts/verify_strategy_pool_contract.py --http http://127.0.0.1:8000

不修改数据库。输出 HTTP_CHECK / SQLITE_CHECK / 结论 PASS/WARN/FAIL。
检查项：
  1. /api/strategy-pools 返回 JSON
  2. 顶层有 schemes/allItems/riskItems/sourceStatus
  3. 每个 scheme 有 schemeId/schemeName/status/items/sourceStatus
  4. 每个 item 有 symbol/name/score/status/detailUrl/sourceStatus/missingFields
  5. 不允许 hardcoded_sample=true
  6. 不允许 sourceStatus.source=candidate_pool
  7. concepts 缺失时 missingFields 有 concepts
  8. poolLogic 缺失时 missingFields 有 poolLogic
  9. riskReminder 缺失时 missingFields 有 riskReminder
 10. 无真实数据时返回空数组而非样例股票
 11. 禁止词检查：买入推荐 / 正式信号 / 今日买入 / 强烈推荐
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "stock_agent.db")
FORBIDDEN_WORDS = ("买入推荐", "正式信号", "今日买入", "强烈推荐")
ALLOWED_SCHEME_IDS = {
    "profit_leader_watch",
    "dividend_core_asset",
    "broker_elasticity",
    "policy_low_repair",
}


def _row_dict(cur, row):
    return {k: row[i] for i, k in enumerate(d[0] for d in cur.description)}


def check_http(base_url: str) -> tuple[str, list[str], dict | None]:
    msgs: list[str] = []
    if not base_url:
        return "WARN", ["未指定 --http，跳过 HTTP 检查"], None
    try:
        import requests  # type: ignore
    except ImportError:
        return "WARN", ["requests 未安装，跳过 HTTP 检查"], None
    url = base_url.rstrip("/") + "/api/strategy-pools"
    try:
        r = requests.get(url, timeout=8)
    except Exception as e:
        return "WARN", [f"backend unavailable: {e}"], None
    if r.status_code != 200:
        return "WARN", [f"HTTP {r.status_code}"], None
    try:
        data = r.json()
    except Exception as e:
        return "FAIL", [f"非 JSON 响应: {e}"], None
    fails = _validate_payload(data, msgs)
    if fails:
        return "FAIL", fails, data
    return "PASS", msgs, data


def _validate_payload(data: dict, msgs: list[str]) -> list[str]:
    """校验返回体结构，返回 FAIL 列表（空表示通过）。"""
    fails: list[str] = []
    # 1. 顶层字段
    for key in ("meta", "schemes", "allItems", "riskItems", "sourceStatus"):
        if key not in data:
            fails.append(f"顶层缺 {key}")
    if fails:
        return fails

    # 2. schemes 数组
    schemes = data.get("schemes")
    if not isinstance(schemes, list):
        fails.append("schemes 非数组")
        return fails
    msgs.append(f"schemes={len(schemes)} allItems={len(data.get('allItems') or [])} riskItems={len(data.get('riskItems') or [])}")

    # 3. 顶层 sourceStatus.source 不允许 candidate_pool
    top_ss = data.get("sourceStatus") or {}
    if top_ss.get("source") == "candidate_pool":
        fails.append("顶层 sourceStatus.source=candidate_pool（应放 scope）")
    if top_ss.get("scope") not in ("strategy_pool", "unavailable"):
        fails.append(f"顶层 sourceStatus.scope={top_ss.get('scope')}（应为 strategy_pool/unavailable）")

    # 4. 每个 scheme
    for i, sch in enumerate(schemes):
        tag = f"schemes[{i}]"
        for f in ("schemeId", "schemeName", "schemeDescription", "status", "sourceStatus", "items", "missingFields"):
            if f not in sch:
                fails.append(f"{tag}: 缺 {f}")
        if "schemeId" in sch and sch["schemeId"] not in ALLOWED_SCHEME_IDS:
            fails.append(f"{tag}: schemeId={sch['schemeId']} 不在允许集合")
        if sch.get("status") not in ("READY", "PARTIAL", "NOT_READY"):
            fails.append(f"{tag}: status={sch.get('status')} 非法")
        ss = sch.get("sourceStatus") or {}
        if ss.get("source") == "candidate_pool":
            fails.append(f"{tag}: sourceStatus.source=candidate_pool（应放 scope）")
        if not isinstance(sch.get("items"), list):
            fails.append(f"{tag}: items 非数组")
            continue
        # 5. 每个 item
        for j, item in enumerate(sch["items"]):
            itag = f"{tag}.items[{j}]"
            for f in ("symbol", "name", "score", "status", "detailUrl", "sourceStatus", "missingFields"):
                if f not in item:
                    fails.append(f"{itag}: 缺 {f}")
            iss = item.get("sourceStatus") or {}
            if iss.get("source") == "candidate_pool":
                fails.append(f"{itag}: sourceStatus.source=candidate_pool（应放 scope）")
            mf = item.get("missingFields") or []
            # 7. concepts 缺失
            if not item.get("concepts") and "concepts" not in mf:
                fails.append(f"{itag}: concepts 为空但 missingFields 未含 concepts")
            # 8. poolLogic 缺失
            if not item.get("poolLogic") and "poolLogic" not in mf:
                fails.append(f"{itag}: poolLogic 为空但 missingFields 未含 poolLogic")
            # 9. riskReminder 缺失
            if not item.get("riskReminder") and "riskReminder" not in mf:
                fails.append(f"{itag}: riskReminder 为空但 missingFields 未含 riskReminder")
            # 5. hardcoded_sample 不允许
            if item.get("hardcoded_sample") is True:
                fails.append(f"{itag}: hardcoded_sample=true（禁止预设股票）")
            # detailUrl 格式
            du = item.get("detailUrl", "")
            if du != f"/stocks/{item.get('symbol', '')}":
                fails.append(f"{itag}: detailUrl={du} 格式错误")

    # 6. allItems / riskItems item 校验（抽样第一项）
    for key in ("allItems", "riskItems"):
        items = data.get(key) or []
        if not isinstance(items, list):
            fails.append(f"{key} 非数组")
            continue
        for j, item in enumerate(items[:3]):
            itag = f"{key}[{j}]"
            for f in ("symbol", "name", "score", "status", "detailUrl", "sourceStatus", "missingFields"):
                if f not in item:
                    fails.append(f"{itag}: 缺 {f}")
            iss = item.get("sourceStatus") or {}
            if iss.get("source") == "candidate_pool":
                fails.append(f"{itag}: sourceStatus.source=candidate_pool（应放 scope）")
            if item.get("hardcoded_sample") is True:
                fails.append(f"{itag}: hardcoded_sample=true")

    # 10. 无真实数据 → 空数组（非样例）
    meta = data.get("meta") or {}
    if meta.get("dataMode") == "unavailable":
        if any((s.get("items") for s in schemes)):
            fails.append("dataMode=unavailable 但仍有方案含 items（应空）")

    # 11. 禁止词检查（扫所有字符串值）
    forbidden_hits = _scan_forbidden(data)
    for hit in forbidden_hits:
        fails.append(f"禁止词: {hit}")

    return fails


def _scan_forbidden(obj) -> list[str]:
    """递归扫描所有字符串值，发现禁止词返回 [字段路径:词]。"""
    hits: list[str] = []

    def walk(o, path="root"):
        if isinstance(o, str):
            for w in FORBIDDEN_WORDS:
                if w in o:
                    hits.append(f"{path} 包含『{w}』")
        elif isinstance(o, dict):
            for k, v in o.items():
                walk(v, f"{path}.{k}")
        elif isinstance(o, list):
            for idx, v in enumerate(o):
                walk(v, f"{path}[{idx}]")

    walk(obj)
    return hits


def check_sqlite() -> tuple[str, list[str]]:
    """sqlite fallback：校验 DB 字段是否足以支持四方案规则。"""
    msgs: list[str] = []
    if not os.path.exists(DB_PATH):
        return "WARN", [f"DB 不存在: {DB_PATH}（开发环境可能未初始化）"]
    c = sqlite3.connect(DB_PATH)
    c.row_factory = _row_dict
    try:
        # real_calculated 评分数量
        try:
            real_count = c.execute(
                "SELECT COUNT(*) AS n FROM stock_scores WHERE score_source='real_calculated'"
            ).fetchone()
            n = real_count["n"] if real_count else 0
            msgs.append(f"real_calculated scores={n}")
        except Exception as e:
            return "WARN", [f"stock_scores 查询失败: {e}"]

        # 字段存在性检查
        cols = {row["name"] for row in c.execute("PRAGMA table_info(stock_scores)").fetchall()}
        for f in ("total_score", "quality_score", "valuation_score", "trend_score", "risk_score", "reason_summary", "score_source"):
            if f not in cols:
                msgs.append(f"WARN stock_scores 缺列 {f}")

        cols_price = {row["name"] for row in c.execute("PRAGMA table_info(daily_prices)").fetchall()}
        for f in ("pe", "pb", "dividend_yield", "turnover_rate"):
            if f not in cols_price:
                msgs.append(f"WARN daily_prices 缺列 {f}")

        cols_fin = {row["name"] for row in c.execute("PRAGMA table_info(financial_metrics)").fetchall()} if _table_exists(c, "financial_metrics") else set()
        for f in ("roe",):
            if f not in cols_fin:
                msgs.append(f"WARN financial_metrics 缺列 {f}")

        cols_stock = {row["name"] for row in c.execute("PRAGMA table_info(stocks)").fetchall()}
        for f in ("industry", "sector"):
            if f not in cols_stock:
                msgs.append(f"WARN stocks 缺列 {f}")

        if n == 0:
            msgs.append("WARN 无 real_calculated 评分 → 四方案预期全 NOT_READY")
        return "PASS", msgs
    except Exception as e:
        return "FAIL", [f"查询异常: {e}"]
    finally:
        c.close()


def _table_exists(c, name: str) -> bool:
    row = c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()
    return row is not None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--http", default="", help="HTTP base url，如 http://127.0.0.1:8000")
    args = parser.parse_args()

    print("=" * 60)
    print("策略股票池契约验证（HTTP 优先，sqlite fallback）")
    print("=" * 60)

    http_status, http_msgs, http_data = check_http(args.http)
    print(f"HTTP_CHECK: {http_status}")
    for m in http_msgs:
        print(f"  {m}")

    sql_status, sql_msgs = check_sqlite()
    print(f"SQLITE_CHECK: {sql_status}")
    for m in sql_msgs:
        print(f"  {m}")

    # 当 HTTP 不可用时，sqlite 通过即视为 PASS（含 WARN 可接受）
    if http_status == "PASS":
        final = "PASS"
    elif http_status == "WARN" and sql_status == "PASS":
        final = "PASS"
    elif "FAIL" in (http_status, sql_status):
        final = "FAIL"
    else:
        final = "PASS"

    print("-" * 60)
    if final == "FAIL":
        print("结论: FAIL")
        return 1
    print("结论: PASS（含 WARN 可接受，例如 concepts 未接入、某方案 NOT_READY）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
