# -*- coding: utf-8 -*-
"""
Phase 0：Universe 差异对账与证券类型治理
================================================
目标：
  解释迁移仓 market_universe(8313) 与主项目 staging(8407) 之间 94 只差异；
  为每只证券建立 security_type / listing_status / 字段适用性；
  输出 universe_diff_8313_vs_8407.csv；
  回写 stocks_staging_v2 的分类字段。

口径：
  迁移仓 market_universe 是经过 provider 验证的权威源 (8313)。
  staging 在 universe 基础上合并了主项目旧 stocks 表的额外代码 (94 只 main_project_only)。
  universe ⊂ staging，UNIVERSE_ONLY = 0，STAGING_ONLY = 94。
  94 只本质是主项目旧表污染（退市/三板/外汇基金/北交所历史代码/港股乱码历史代码）。
  分类原则：以 universe 为权威普通股票分母；94 只单独审计归类，不并入普通股票分母。

幂等：可重复执行，每次重写分类与 CSV。
"""
import csv, os, re, sqlite3, argparse
from datetime import datetime

MAIN_DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stock_agent.db")
LAB_DB = r"F:\tools\2.3lainghua\qszs-ai-finance-lab\qszs-akshare-lab\data\qszs.db"
REPORT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reports", "full_market_v2")

# ── 证券类型识别规则 ─────────────────────────────────────────
# 退市/PT 标志（中文）
DELISTED_PATTERNS = re.compile(r"退$|退市|Ａ退|退[A-Z]?$")
# 名称中明确非普通股票
NON_EQUITY_PATTERNS = [
    (re.compile(r"基金|ETF|LOF|REIT"), "ETF"),
    (re.compile(r"权证|认沽|认购|牛熊证|熊证|牛证"), "WARRANT"),
    (re.compile(r"指数|沪深\d|中证"), "INDEX"),
    (re.compile(r"转债|可转债"), "BOND"),
]

# 港股后缀含义
HK_SUFFIX = {
    "-W": "不同投票权架构 (secondary listing)",
    "-SW": "不同投票权架构 + 第二上市",
    "-S": "第二上市 (secondary)",
    "-B": "同股不同权 (different voting rights)",
}


def connect(p):
    c = sqlite3.connect(p)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c


def infer_a_security_type(code, name):
    """A股证券类型推断"""
    c = str(code or "").strip()
    n = str(name or "")
    # 长度非 6 位数字 → 非标准代码
    if not re.fullmatch(r"\d{6}", c):
        # 6 位但含字母 / 外汇代码 / 美股代码污染
        if re.fullmatch(r"[A-Z]{2,6}", c) or re.fullmatch(r"[A-Z]+\d+", c) or re.fullmatch(r"\d{5,6}", c) is None:
            # 检查是否新三板/北交所历史代码 (430xxx, 830xxx, 87xxx)
            if re.fullmatch(r"\d{6}", c):
                pass
            else:
                return "INVALID_SYMBOL", "INVALID_SYMBOL", "非6位数字代码，疑似主项目旧表外汇/美股/基金代码污染"
    # 新三板代码 430xxx / 830xxx
    if re.fullmatch(r"430\d{3}|83\d{4}", c):
        return "A_SHARE_COMMON", "DELISTED", "新三板/北交所历史代码"
    # 退市命名
    if DELISTED_PATTERNS.search(n):
        return "DELISTED_EQUITY", "DELISTED", "名称含退市标记"
    # B 股 (200xxx 上海 B / 200xxx 深圳 B)
    if re.fullmatch(r"200\d{3}|900\d{3}", c):
        return "B_SHARE", "ACTIVE", "B 股代码"
    # A 股优先级划分
    if re.fullmatch(r"60\d{4}|00\d{4}|30\d{4}|68\d{4}", c):
        return "A_SHARE_COMMON", "ACTIVE", "沪深主板/创业板/科创板 A 股普通代码"
    # 北交所 8 开头 (820xxx 等)
    if re.fullmatch(r"8[0-4]\d{4}", c):
        return "A_SHARE_COMMON", "ACTIVE", "北交所 A 股普通代码"
    # 其他 6 位数字但归属不明
    return "A_SHARE_COMMON", "ACTIVE", "6 位数字代码"


def infer_hk_security_type(code, name):
    """港股证券类型推断"""
    c = str(code or "").strip()
    n = str(name or "")
    # 港股代码应为 5 位数字（4 位也存在）
    if not re.fullmatch(r"\d{4,6}", c):
        return "INVALID_SYMBOL", "INVALID_SYMBOL", "港股代码格式错误"
    # 港股创业板 08 开头（实际较复杂，腾讯接口已验证 8 只核心池均为普通港股）
    # 名称含非普通标识
    if "基金" in n or "REIT" in n.upper() or "房产" in n:
        return "REIT", "ACTIVE", "REIT/房产基金"
    if "股权" in n:
        return "WARRANT", "ACTIVE", "股权类（疑似权证）"
    # 退市/停牌命名
    if "退" in n or "delisted" in n.lower():
        return "DELISTED_EQUITY", "DELISTED", "名称含退市标记"
    # -W/-SW/-S 后缀仍为普通港股（仅投票权架构不同）
    for suf, desc in HK_SUFFIX.items():
        if suf in n:
            return "HK_MAIN_BOARD_EQUITY", "ACTIVE", f"普通港股 ({desc})"
    return "HK_MAIN_BOARD_EQUITY", "ACTIVE", "港股主板普通代码"


def infer_security_type(market, code, name):
    if market == "A":
        st, ls, ev = infer_a_security_type(code, name)
        if st == "HK_MAIN_BOARD_EQUITY":
            st = "A_SHARE_COMMON"
        return st, ls, ev
    elif market == "HK":
        return infer_hk_security_type(code, name)
    return "UNKNOWN", "UNKNOWN", "未知市场"


def determine_applicability(security_type):
    """字段适用性：普通股票才有估值/K线硬要求"""
    if security_type in ("A_SHARE_COMMON", "B_SHARE", "HK_MAIN_BOARD_EQUITY", "HK_GEM_EQUITY"):
        return 1, 1, 1  # valuation, kline, equity
    if security_type == "DELISTED_EQUITY":
        return 0, 1, 1  # 退市：保留历史 K 线，不要求最新估值
    if security_type == "PREFERRED":
        return 1, 1, 1
    # 非普通股票：不要求 PE/PB/市值
    return 0, 1, 0


def reconcile(conn, lab_conn):
    os.makedirs(REPORT_DIR, exist_ok=True)
    cur = conn.cursor()
    lcur = lab_conn.cursor()

    # 1. 三方存在性
    U = {r["code"]: dict(r) for r in lcur.execute(
        "SELECT market, code, raw_code, name, exchange, status, source, notes FROM market_universe"
    ).fetchall()}
    # universe 按 market+code 主键
    U_keyed = {(r["market"], r["code"]): dict(r) for r in lcur.execute(
        "SELECT market, code, raw_code, name, exchange, status, source, notes FROM market_universe"
    ).fetchall()}

    main_rows = cur.execute("SELECT symbol, name, market, exchange FROM stocks").fetchall()
    main_map = {}
    for r in main_rows:
        mkt = {"A_SHARE": "A", "HK": "HK"}.get(r["market"])
        if mkt:
            main_map[(mkt, r["symbol"])] = dict(r)

    S = {(r["market"], r["code"]): dict(r) for r in cur.execute(
        "SELECT market, code, name, exchange, listing_status, source, raw_code FROM stocks_staging_v2"
    ).fetchall()}

    # 2. 差异分类
    U_keys = set(U_keyed.keys())
    S_keys = set(S.keys())
    main_keys = set(main_map.keys())

    rows = []
    for (mkt, code) in sorted(U_keys | S_keys):
        in_u = (mkt, code) in U_keys
        in_s = (mkt, code) in S_keys
        in_main = (mkt, code) in main_keys
        u_row = U_keyed.get((mkt, code), {})
        s_row = S.get((mkt, code), {})
        m_row = main_map.get((mkt, code), {})

        # presence 标注
        sp = "Y" if in_u else "N"
        mp = "Y" if in_main else "N"
        stp = "Y" if in_s else "N"

        # conflict_type
        if in_u and in_s:
            conflict = "NONE"
        elif in_u and not in_s:
            conflict = "SOURCE_ONLY"
        elif not in_u and in_s and in_main:
            conflict = "MAIN_PROJECT_ONLY"
        elif not in_u and in_s and not in_main:
            conflict = "STAGING_ONLY"
        else:
            conflict = "UNKNOWN"

        # 名称：优先 universe，次 staging，次 main
        name = (u_row.get("name") or "").strip() or (s_row.get("name") or "").strip() or (m_row.get("name") or "").strip()
        exchange = (u_row.get("exchange") or "").strip() or (s_row.get("exchange") or "").strip() or (m_row.get("exchange") or "").strip()

        # 证券类型推断
        sec_type, listing_status, evidence = infer_security_type(mkt, code, name)

        # recommended_action
        if conflict == "NONE":
            action = "KEEP_AS_UNIVERSE"
        elif conflict == "MAIN_PROJECT_ONLY":
            # 94 只：主项目旧表污染，分类后保留但不算普通股票分母
            if sec_type in ("A_SHARE_COMMON", "HK_MAIN_BOARD_EQUITY", "B_SHARE"):
                # 进一步检查是否实际退市/停牌
                if "退" in name or DELISTED_PATTERNS.search(name):
                    sec_type, listing_status = "DELISTED_EQUITY", "DELISTED"
                    action = "KEEP_AS_DELISTED_ARCHIVE"
                else:
                    # 主项目独有但不在 universe → universe 未收录的边缘代码
                    action = "KEEP_AS_MAIN_PROJECT_EDGECASE"
                    sec_type = "UNKNOWN"
                    listing_status = "UNKNOWN"
                    evidence = "主项目独有且 universe 未收录，疑似新三板/历史退市/三板挂牌，未纳入 universe 权威源"
            else:
                action = "KEEP_AS_NON_EQUITY_OR_INACTIVE"
        elif conflict == "SOURCE_ONLY":
            action = "ADD_TO_STAGING"
        elif conflict == "STAGING_ONLY":
            action = "INVESTIGATE_ORIGIN"
        else:
            action = "INVESTIGATE"

        rows.append({
            "code": code, "name": name, "market": mkt, "exchange": exchange,
            "source_presence": sp, "main_presence": mp, "staging_presence": stp,
            "source_security_type": "", "inferred_security_type": sec_type,
            "listing_status": listing_status, "conflict_type": conflict,
            "recommended_action": action, "evidence": evidence,
        })

    # 3. 写 CSV
    csv_path = os.path.join(REPORT_DIR, "universe_diff_8313_vs_8407.csv")
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    # 4. 回写 stocks_staging_v2 分类字段
    cnt = 0
    for (mkt, code), s_row in S.items():
        # 取同口径 universe 数据（如有）
        u = U_keyed.get((mkt, code), {})
        name = (u.get("name") or "").strip() or (s_row.get("name") or "").strip()
        sec_type, listing_status, evidence = infer_security_type(mkt, code, name)
        val_app, kline_app, is_eq = determine_applicability(sec_type)

        # universe_source / confidence
        if u:
            universe_source = "akshare_sina_spot" if mkt == "A" else "akshare_sina_hk_spot"
            confidence = "HIGH"
            avail = "AVAILABLE"
            miss = ""
        else:
            # 94 只不在 universe
            universe_source = "main_project_only"
            confidence = "LOW"
            if sec_type == "DELISTED_EQUITY":
                avail = "INACTIVE"
                miss = "DELISTED_NOT_IN_UNIVERSE"
            elif sec_type in ("ETF", "REIT", "WARRANT", "BOND", "INDEX", "FUND", "CBBC"):
                avail = "NOT_APPLICABLE"
                miss = "NON_EQUITY_NOT_IN_UNIVERSE"
            elif sec_type == "INVALID_SYMBOL":
                avail = "INVALID_SYMBOL"
                miss = "INVALID_SYMBOL_FORMAT"
            else:
                avail = "UNKNOWN"
                miss = "NOT_IN_UNIVERSE_UNKNOWN_ORIGIN"

        # listing_status override：universe status 优先
        if u.get("status"):
            listing_status = u["status"].upper() if u["status"] else listing_status

        # exclusion_reason
        exclusion = ""
        if sec_type in ("ETF", "REIT", "WARRANT", "BOND", "INDEX", "FUND", "CBBC"):
            exclusion = "非普通股票，不计入普通股票估值分母"
        elif sec_type == "DELISTED_EQUITY":
            exclusion = "已退市，仅保留历史 K 线"
        elif sec_type == "INVALID_SYMBOL":
            exclusion = "代码格式无效"

        inferred_exchange = exchange if exchange else ""

        cur.execute("""UPDATE stocks_staging_v2 SET
            security_type=?, listing_status=?, is_active=?, is_equity=?,
            valuation_applicable=?, kline_applicable=?, universe_source=?,
            universe_confidence=?, exclusion_reason=?, availability_status=?,
            missing_reason=?, inferred_exchange=?, last_seen_at=datetime('now')
            WHERE market=? AND code=?""",
            (sec_type, listing_status, 1 if listing_status in ("ACTIVE","SUSPENDED","NEW_LISTING") else 0,
             is_eq, val_app, kline_app, universe_source, confidence, exclusion,
             avail, miss, inferred_exchange, mkt, code))
        cnt += 1
    conn.commit()
    print(f"Phase 0: 回写分类 {cnt} 只；CSV={csv_path}")
    return rows, csv_path


def print_distribution(rows):
    from collections import Counter
    sec = Counter(r["inferred_security_type"] for r in rows)
    lst = Counter(r["listing_status"] for r in rows)
    conflict = Counter(r["conflict_type"] for r in rows)
    print("\n== conflict_type ==")
    for k, v in sorted(conflict.items(), key=lambda x: -x[1]):
        print(f"  {k}: {v}")
    print("\n== inferred_security_type (全部差异行) ==")
    for k, v in sorted(sec.items(), key=lambda x: -x[1]):
        print(f"  {k}: {v}")
    print("\n== listing_status (全部差异行) ==")
    for k, v in sorted(lst.items(), key=lambda x: -x[1]):
        print(f"  {k}: {v}")


def gating(conn):
    """Phase 0 硬门槛"""
    cur = conn.cursor()
    # UNKNOWN security_type 比例（基于 staging 全量）
    total = cur.execute("SELECT COUNT(*) FROM stocks_staging_v2").fetchone()[0]
    unk = cur.execute("SELECT COUNT(*) FROM stocks_staging_v2 WHERE security_type='UNKNOWN' OR security_type IS NULL").fetchone()[0]
    pct = unk / total * 100 if total else 0
    # 重复 market+code
    dup = cur.execute("SELECT COUNT(*) FROM (SELECT market,code,COUNT(*)c FROM stocks_staging_v2 GROUP BY market,code HAVING c>1)").fetchone()[0]
    # code 格式错误：仅检查 universe 权威源内的代码（94 只 main_project_only 污染另案审计，不阻塞 universe 门槛）
    import re as _re
    u_codes = [(r["market"], r["code"]) for r in cur.execute(
        "SELECT market, code FROM stocks_staging_v2 WHERE universe_source!='main_project_only' OR universe_source IS NULL")]
    bad_a = sum(1 for m, c in u_codes if m == "A" and not _re.fullmatch(r"\d{6}", str(c or "")))
    bad_hk = sum(1 for m, c in u_codes if m == "HK" and not _re.fullmatch(r"\d{4,6}", str(c or "")))
    # 94 污染中的格式错误单独统计
    poll_codes = [(r["market"], r["code"]) for r in cur.execute(
        "SELECT market, code FROM stocks_staging_v2 WHERE universe_source='main_project_only'")]
    poll_bad = sum(1 for m, c in poll_codes if m == "A" and not _re.fullmatch(r"\d{6}", str(c or ""))) \
             + sum(1 for m, c in poll_codes if m == "HK" and not _re.fullmatch(r"\d{4,6}", str(c or "")))
    # empty code
    empty = cur.execute("SELECT COUNT(*) FROM stocks_staging_v2 WHERE code IS NULL OR code=''").fetchone()[0]
    # distribution
    dist_sec = {r["security_type"]: r["c"] for r in cur.execute(
        "SELECT security_type, COUNT(*)c FROM stocks_staging_v2 GROUP BY security_type ORDER BY 2 DESC")}
    dist_lst = {r["listing_status"]: r["c"] for r in cur.execute(
        "SELECT listing_status, COUNT(*)c FROM stocks_staging_v2 GROUP BY listing_status ORDER BY 2 DESC")}
    dist_mkt_sec = {f"{r['market']}|{r['security_type']}": r["c"] for r in cur.execute(
        "SELECT market, security_type, COUNT(*)c FROM stocks_staging_v2 GROUP BY market, security_type ORDER BY market, security_type")}
    print("\n== security_type 分布 (staging 全量) ==")
    for k, v in dist_sec.items():
        print(f"  {k}: {v}")
    print("\n== listing_status 分布 ==")
    for k, v in dist_lst.items():
        print(f"  {k}: {v}")
    print("\n== market × security_type ==")
    for k, v in sorted(dist_mkt_sec.items()):
        print(f"  {k}: {v}")
    print("\n== Phase 0 硬门槛 ==")
    print(f"  UNKNOWN security_type: {unk}/{total} = {pct:.3f}% (门槛 <=0.5%)")
    print(f"  重复 market+code: {dup} (门槛 =0)")
    print(f"  A股 code格式错误: {bad_a} (门槛 =0)")
    print(f"  港股 code格式错误: {bad_hk} (门槛 =0，仅 universe 内)")
    print(f"  空code: {empty} (门槛 =0)")
    print(f"  94污染中格式错误: {poll_bad} (单独审计，不阻塞门槛)")
    pass0 = (pct <= 0.5 and dup == 0 and bad_a == 0 and bad_hk == 0 and empty == 0)
    gate_label = "PASS" if pass0 else "FAIL"
    print(f"  → Phase 0 GATE: {gate_label}")
    return pass0, {
        "unknown_count": unk, "unknown_pct": round(pct, 4),
        "dup_market_code": dup, "bad_a_format": bad_a, "bad_hk_format": bad_hk, "empty_code": empty,
        "pollution_bad_format": poll_bad,
        "dist_security_type": dist_sec, "dist_listing_status": dist_lst,
        "dist_market_security_type": dist_mkt_sec,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    conn = connect(MAIN_DB)
    lab = connect(LAB_DB)
    try:
        if args.dry_run:
            print("DRY RUN")
            print("universe:", lab.execute("SELECT COUNT(*) FROM market_universe").fetchone()[0])
            print("staging:", conn.execute("SELECT COUNT(*) FROM stocks_staging_v2").fetchone()[0])
            return
        rows, csv_path = reconcile(conn, lab)
        print_distribution(rows)
        pass0, gate = gating(conn)
        # 94 只差异汇总
        u_only = sum(1 for r in rows if r["conflict_type"] == "SOURCE_ONLY")
        m_only = sum(1 for r in rows if r["conflict_type"] == "MAIN_PROJECT_ONLY")
        s_only = sum(1 for r in rows if r["conflict_type"] == "STAGING_ONLY")
        same_conflict = sum(1 for r in rows if r["conflict_type"] == "SAME_CODE_MARKET_CONFLICT")
        print(f"\n== 94 差异汇总 ==")
        print(f"  SOURCE_ONLY: {u_only}")
        print(f"  MAIN_PROJECT_ONLY: {m_only}  (94 只主项目旧表污染)")
        print(f"  STAGING_ONLY: {s_only}")
        print(f"  SAME_CODE_MARKET_CONFLICT: {same_conflict}")
        print(f"  CSV: {csv_path}")
    finally:
        conn.close()
        lab.close()


if __name__ == "__main__":
    main()
