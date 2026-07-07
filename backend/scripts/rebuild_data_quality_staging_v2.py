# -*- coding: utf-8 -*-
"""
Phase 5：重建 data_quality_staging_v2
====================
按证券类型分级，不再用一套规则覆盖所有。
普通股票：L0/L1/L2/L2_WITH_LIMITATION/NEW_LISTING_PARTIAL/SUSPENDED_WITH_HISTORY/DELISTED_ARCHIVE/DATA_UNAVAILABLE
非普通股：NON_EQUITY_BROWSABLE
每只含：security_type, listing_status, price_status, kline_status, valuation_status,
        readiness_level, field_applicability, missing_fields, missing_reasons, provider_used, checked_at
幂等：INSERT OR REPLACE。
"""
import json, os, sqlite3, argparse
from datetime import datetime, timezone

MAIN_DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stock_agent.db")


def now():
    return datetime.now(timezone.utc).isoformat()


def connect(p):
    c = sqlite3.connect(p, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c


def rebuild(conn):
    cur = conn.cursor()
    # 预取 kline counts / snapshot
    kline = {f"{r['market']}|{r['code']}": (r['kcnt'], r['latest']) for r in cur.execute(
        "SELECT market, code, COUNT(*) kcnt, MAX(trade_date) latest FROM daily_prices_staging_v2 GROUP BY market, code")}
    snaps = {f"{r['market']}|{r['code']}": dict(r) for r in cur.execute(
        "SELECT * FROM valuation_snapshots_staging_v2")}
    stocks = cur.execute("SELECT * FROM stocks_staging_v2").fetchall()
    cnt = 0
    for s in stocks:
        m, c = s['market'], s['code']
        key = f"{m}|{c}"
        sec = s['security_type'] or 'UNKNOWN'
        lst = s['listing_status'] or 'UNKNOWN'
        is_eq = s['is_equity'] if s['is_equity'] is not None else 1
        val_app = s['valuation_applicable'] if s['valuation_applicable'] is not None else 1
        kline_app = s['kline_applicable'] if s['kline_applicable'] is not None else 1
        k = kline.get(key, (0, None))
        kr = k[0]; ld = k[1]
        snap = snaps.get(key)
        price = snap['price'] if snap and snap.get('price') else None
        pe = snap['pe_ratio'] if snap else None
        pb = snap['pb_ratio'] if snap else None
        mv = snap['total_market_cap'] if snap else None
        prov = snap['provider_used'] if snap else ''
        avail = snap['availability_status'] if snap else None
        miss_reason = snap['missing_reason'] if snap else ''

        # field applicability
        if is_eq == 1 and val_app == 1:
            field_app = 'EQUITY_COMMON_FULL'
        elif is_eq == 1 and val_app == 0:
            field_app = 'EQUITY_NO_LATEST_VALUATION'  # 退市
        else:
            field_app = 'NON_EQUITY'

        missing = []; reasons = []
        if val_app == 1 and is_eq == 1:
            if price is None or price == 0: missing.append('price'); reasons.append(miss_reason or 'NO_PRICE')
            if pe is None: missing.append('pe_ratio'); reasons.append(miss_reason or 'FIELD_EMPTY_OR_LOSS_MAKING')
            if pb is None and m == 'A': missing.append('pb_ratio'); reasons.append(miss_reason or 'FIELD_EMPTY')
            if mv is None: missing.append('total_market_cap'); reasons.append(miss_reason or 'FIELD_EMPTY')
        # PB 港股始终不可用
        if pb is None and m == 'HK':
            if 'pb_ratio' not in missing:
                missing.append('pb_ratio'); reasons.append('NOT_SUPPORTED_BY_PROVIDER')

        # readiness
        if lst == 'DELISTED':
            readiness = 'DELISTED_ARCHIVE' if kr > 0 else 'DATA_UNAVAILABLE'
            price_status = 'ARCHIVED' if kr > 0 else 'NO_DATA'
            kline_status = 'ARCHIVED' if kr > 0 else 'NOT_READY'
            val_status = 'NOT_REQUIRED' if val_app == 0 else 'PARTIAL'
        elif lst == 'SUSPENDED':
            readiness = 'SUSPENDED_WITH_HISTORY' if kr > 0 else 'DATA_UNAVAILABLE'
            price_status = 'SUSPENDED_LAST' if price else 'NO_DATA'
            kline_status = 'READY' if kr >= 60 else ('PARTIAL' if kr > 0 else 'NOT_READY')
            val_status = 'PARTIAL' if missing else 'READY'
        elif is_eq == 0 or val_app == 0:
            # 非普通股
            readiness = 'NON_EQUITY_BROWSABLE' if (kr > 0 or price) else 'DATA_UNAVAILABLE'
            price_status = 'READY' if price else 'NO_DATA'
            kline_status = 'READY' if kr > 0 else 'NOT_READY'
            val_status = 'NOT_APPLICABLE'
        else:
            # active 普通股票
            if price is None or price == 0:
                readiness = 'DATA_UNAVAILABLE'
                price_status = 'NO_DATA'
                kline_status = 'NOT_READY' if kr == 0 else 'PARTIAL'
                val_status = 'NOT_READY'
            elif kr < 60 and lst == 'NEW_LISTING':
                readiness = 'NEW_LISTING_PARTIAL'
                price_status = 'READY'; kline_status = 'PARTIAL'; val_status = 'PARTIAL' if missing else 'READY'
            elif kr < 60:
                readiness = 'L1_BROWSABLE'
                price_status = 'READY'; kline_status = 'PARTIAL'; val_status = 'PARTIAL' if missing else 'READY'
            elif kr >= 60 and not missing:
                readiness = 'L2_ANALYZABLE'
                price_status = 'READY'; kline_status = 'READY'; val_status = 'READY'
            elif kr >= 60 and missing:
                readiness = 'L2_ANALYZABLE_WITH_LIMITATION'
                price_status = 'READY'; kline_status = 'READY'; val_status = 'PARTIAL'
            else:
                readiness = 'L1_BROWSABLE'
                price_status = 'READY'; kline_status = 'PARTIAL'; val_status = 'PARTIAL' if missing else 'READY'

        # 非 kline 适用
        if kline_app == 0:
            kline_status = 'NOT_APPLICABLE'

        conn.execute("""INSERT OR REPLACE INTO data_quality_staging_v2
            (code, market, readiness_level, snapshot_status, kline_status, valuation_status,
             price_source, price_date, kline_rows, latest_trade_date, delay_trading_days,
             provider_used, confidence_level, missing_fields, missing_reasons, checked_at,
             security_type, listing_status, field_applicability, availability_status, missing_reason, unit_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, datetime('now'), ?, ?, ?, ?, ?, 'INFERRED')""",
            (c, m, readiness, price_status, kline_status, val_status,
             prov if price else '', str(snap.get('fetched_at',''))[:10] if snap and price else '',
             kr, ld,
             prov, 'HIGH' if readiness == 'L2_ANALYZABLE' else ('MEDIUM' if readiness in ('L2_ANALYZABLE_WITH_LIMITATION','L1_BROWSABLE','NON_EQUITY_BROWSABLE','NEW_LISTING_PARTIAL') else 'LOW'),
             json.dumps(missing, ensure_ascii=False), json.dumps(reasons, ensure_ascii=False),
             sec, lst, field_app, avail or ('NOT_APPLICABLE' if is_eq == 0 else 'NO_DATA'), miss_reason or (', '.join(reasons) if reasons else '')))
        cnt += 1
    conn.commit()
    return cnt


def summary(conn):
    cur = conn.cursor()
    print("\n== readiness_level 分布 ==")
    for r in cur.execute("SELECT readiness_level, COUNT(*) c FROM data_quality_staging_v2 GROUP BY readiness_level ORDER BY 2 DESC"):
        print(f"  {r['readiness_level']}: {r['c']}")
    print("\n== market × readiness ==")
    for r in cur.execute("SELECT market, readiness_level, COUNT(*) c FROM data_quality_staging_v2 GROUP BY market, readiness_level ORDER BY market, readiness_level"):
        print(f"  {r['market']}|{r['readiness_level']}: {r['c']}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    conn = connect(MAIN_DB)
    try:
        if args.dry_run:
            print("DRY RUN: staging stocks =", conn.execute("SELECT COUNT(*) FROM stocks_staging_v2").fetchone()[0])
            return
        n = rebuild(conn)
        print(f"Phase 5: 重建 data_quality {n} 只")
        summary(conn)
    finally:
        conn.close()


if __name__ == '__main__':
    main()
