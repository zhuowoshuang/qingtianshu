"""补全并规范化 stocks.industry 字段（dry-run 优先，缓存优先，不默认请求 live）。

用法：
  python scripts/backfill_stock_industry_for_strategy_pools.py --dry-run
  python scripts/backfill_stock_industry_for_strategy_pools.py --apply
  python scripts/backfill_stock_industry_for_strategy_pools.py --apply --refresh-live --codes 600030,000001

优先级：
1. Stock.industry 已有值：保留（不覆盖）
2. stock_cache profile 缓存中的 industry：写入
3. 显式 --refresh-live 且 circuit closed：低频请求 Tushare stock_basic
4. 不允许用前端硬编码；不允许为了让方案 READY 人工指定行业

industryNormalized 有限映射（service 层规范化，不写库）：
- 证券、证券业、券商、券商信托 → 证券
- 银行 → 银行
- 白酒、饮料制造 → 白酒/消费
- 房地产、房地产开发 → 房地产
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "stock_agent.db")
BACKUP_DIR = os.path.join(os.path.dirname(__file__), "..", "backups")

# 有限映射（不乱扩，仅用于策略池方案判断）
INDUSTRY_NORMALIZE_MAP = {
    "证券": "证券",
    "证券业": "证券",
    "券商": "证券",
    "券商信托": "证券",
    "银行": "银行",
    "白酒": "白酒/消费",
    "饮料制造": "白酒/消费",
    "房地产": "房地产",
    "房地产开发": "房地产",
}


def normalize_industry(industry: str | None) -> str | None:
    """规范化行业字段（有限映射，不写库）。"""
    if not industry or not industry.strip():
        return None
    ind = industry.strip()
    # 精确匹配
    if ind in INDUSTRY_NORMALIZE_MAP:
        return INDUSTRY_NORMALIZE_MAP[ind]
    # 包含匹配（如 "证券业" 包含 "证券"）
    for key, val in INDUSTRY_NORMALIZE_MAP.items():
        if key in ind:
            return val
    return ind  # 无映射则原样返回（不强行猜）


def _read_profile_cache(symbol: str) -> dict | None:
    """从 stock_cache profile 缓存读取 industry。"""
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
        from app.services.cache import stock_cache
        cached, _ = stock_cache.get("profile", symbol)
        return cached
    except Exception:
        return None


def _fetch_live_stock_basic(symbol: str) -> str | None:
    """显式 live 请求 Tushare stock_basic（需 circuit closed）。"""
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
        from app.services.data_provider.proxy_circuit_breaker import snapshot as circuit_snapshot
        circuit = circuit_snapshot()
        if circuit.get("status") == "open":
            return None
        from app.services.data_provider.tushare_provider import get_stock_basic
        profile = get_stock_basic(symbol)
        time.sleep(2)  # 每次请求 sleep >= 2 秒
        return profile.industry if profile and profile.industry else None
    except Exception:
        return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", default=True, help="只扫描不写库（默认）")
    parser.add_argument("--apply", dest="dry_run", action="store_false", help="实际写库")
    parser.add_argument("--codes", type=str, default="", help="只处理指定 symbol，逗号分隔")
    parser.add_argument("--max-codes", type=int, default=0, help="最多处理条数，0=全部")
    parser.add_argument("--refresh-live", action="store_true", default=False, help="允许低频请求 Tushare live（默认 false）")
    args = parser.parse_args()
    write = not args.dry_run

    if not os.path.exists(DB_PATH):
        print(f"FAIL: DB 不存在 {DB_PATH}")
        return 1

    codes_filter = [s.strip() for s in args.codes.split(",") if s.strip()] if args.codes else []

    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row

    # 修复前统计
    total = c.execute("SELECT COUNT(*) AS n FROM stocks").fetchone()["n"]
    ind_before = c.execute("SELECT COUNT(*) AS n FROM stocks WHERE industry IS NOT NULL AND length(trim(industry))>0").fetchone()["n"]
    real_total = c.execute("SELECT COUNT(DISTINCT stock_id) AS n FROM stock_scores WHERE score_source='real_calculated'").fetchone()["n"]
    real_with_ind_before = c.execute("""SELECT COUNT(DISTINCT s.id) AS n FROM stocks s JOIN stock_scores ss ON ss.stock_id=s.id
      WHERE ss.score_source='real_calculated' AND s.industry IS NOT NULL AND length(trim(s.industry))>0""").fetchone()["n"]

    # 查询待处理股票（industry 为空或仅空白的）
    sql = "SELECT id, symbol, name, industry FROM stocks WHERE industry IS NULL OR length(trim(industry))=0"
    params: list = []
    if codes_filter:
        placeholders = ",".join(["?"] * len(codes_filter))
        sql += f" AND symbol IN ({placeholders})"
        params.extend(codes_filter)
    sql += " ORDER BY id"
    if args.max_codes > 0:
        sql += f" LIMIT {args.max_codes}"
    rows = c.execute(sql, params).fetchall()

    filled_records = []
    filled_count = 0
    cache_source_count = 0
    live_source_count = 0
    skipped_count = 0

    for row in rows:
        symbol = row["symbol"]
        new_industry = None
        source = None

        # 优先级 2：profile cache
        cached = _read_profile_cache(symbol)
        if cached and cached.get("industry"):
            new_industry = cached["industry"].strip()
            source = "tushare_cache"

        # 优先级 3：live（显式开关）
        if not new_industry and args.refresh_live:
            live_ind = _fetch_live_stock_basic(symbol)
            if live_ind:
                new_industry = live_ind.strip()
                source = "tushare_proxy_live"

        if new_industry:
            filled_count += 1
            if source == "tushare_cache":
                cache_source_count += 1
            elif source == "tushare_proxy_live":
                live_source_count += 1
            filled_records.append({
                "stock_id": row["id"],
                "symbol": symbol,
                "name": row["name"],
                "before": row["industry"],
                "after": new_industry,
                "industrySource": source,
                "industryNormalized": normalize_industry(new_industry),
            })
            if write:
                c.execute("UPDATE stocks SET industry=? WHERE id=?", (new_industry, row["id"]))
        else:
            skipped_count += 1

    backup_path = None
    if write and filled_records:
        os.makedirs(BACKUP_DIR, exist_ok=True)
        backup_path = os.path.join(
            BACKUP_DIR, f"stock_industry_backfill_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        )
        with open(backup_path, "w", encoding="utf-8") as f:
            json.dump({"filled_at": datetime.now().isoformat(timespec="seconds"), "records": filled_records}, f, ensure_ascii=False, indent=2)
        c.commit()

    # 修复后统计
    ind_after = c.execute("SELECT COUNT(*) AS n FROM stocks WHERE industry IS NOT NULL AND length(trim(industry))>0").fetchone()["n"]
    real_with_ind_after = c.execute("""SELECT COUNT(DISTINCT s.id) AS n FROM stocks s JOIN stock_scores ss ON ss.stock_id=s.id
      WHERE ss.score_source='real_calculated' AND s.industry IS NOT NULL AND length(trim(s.industry))>0""").fetchone()["n"]
    c.close()

    print("=" * 60)
    print(f"stock.industry 补全 ({'dry-run' if not write else 'WRITE'})")
    print("=" * 60)
    print(f"totalStocks: {total}")
    print(f"industryCoverage before: {ind_before} ({ind_before*100//total if total else 0}%)")
    print(f"industryCoverage after:  {ind_after} ({ind_after*100//total if total else 0}%)")
    print(f"corePoolIndustryCoverage (real_scored) before: {real_with_ind_before}/{real_total}")
    print(f"corePoolIndustryCoverage (real_scored) after:  {real_with_ind_after}/{real_total}")
    print(f"待处理(空industry): {len(rows)}")
    print(f"已补全: {filled_count} (tushare_cache={cache_source_count}, tushare_proxy_live={live_source_count})")
    print(f"无法补全: {skipped_count}")
    if backup_path:
        print(f"备份文件: {backup_path}")
    print("--- 补全示例（前 10）---")
    for r in filled_records[:10]:
        print(f"  {r['symbol']} {r['name']}: '{r['before']}' → '{r['after']}' (source={r['industrySource']}, normalized={r['industryNormalized']})")

    if not write and filled_count > 0:
        print("-" * 60)
        print("dry-run 未写库。确认后用 --apply 执行实际补全。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
