# -*- coding: utf-8 -*-
"""回归测试: 核心数据完整性 + L2 readiness + PB missing."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import storage

CORE = [
    ('600519','A'),('000858','A'),('000333','A'),('600036','A'),('601318','A'),
    ('300059','A'),('300750','A'),('002594','A'),('601012','A'),('601899','A'),
    ('002415','A'),('600276','A'),('600900','A'),
    ('00700','HK'),('09988','HK'),('03690','HK'),('01810','HK'),('00941','HK'),
    ('00883','HK'),('02318','HK'),('01299','HK'),
]
failures = 0

def check(name, cond, msg=""):
    global failures
    if cond:
        print(f"  PASS {name}")
    else:
        print(f"  FAIL {name}: {msg}")
        failures += 1

conn = storage.get_connection()

print("=== 1. Kline code not empty ===")
empty = conn.execute("SELECT COUNT(*) FROM kline_daily WHERE code IS NULL OR code=''").fetchone()[0]
check("kline code empty = 0", empty == 0, f"found {empty} rows with empty code")

print("\n=== 2. Kline by code (21 stocks) ===")
rows = conn.execute("SELECT code, market, COUNT(*) as bars FROM kline_daily GROUP BY code, market ORDER BY market, code").fetchall()
check(f"kline stocks >= 21", len(rows) >= 21, f"only {len(rows)} stocks")
for code, market in CORE:
    match = [r for r in rows if r['code'] == code and r['market'] == market]
    has = len(match) > 0 and match[0]['bars'] >= 60
    bars = match[0]['bars'] if match else 0
    check(f"  {code} {market}: bars={bars}", has, f"missing or <60 bars")

print("\n=== 3. A-share universe code format ===")
bad = conn.execute("SELECT COUNT(*) FROM market_universe WHERE market='A' AND (code LIKE 'sh%' OR code LIKE 'sz%' OR code LIKE 'bj%')").fetchone()[0]
check("A-share codes no sh/sz/bj prefix", bad == 0, f"{bad} codes still have prefix")

print("\n=== 4a. Core pool: no NO_RECORD ===")
for code, market in CORE:
    dq = conn.execute("SELECT readiness_level FROM data_quality WHERE code=? AND market=?", (code, market)).fetchone()
    has = dq is not None and dq['readiness_level'] != 'NO_RECORD'
    check(f"  {code} {market}", has, "NO_RECORD")

print("\n=== 4b. A-share: 13/13 L2_ANALYZABLE ===")
a_l2 = conn.execute("SELECT COUNT(*) FROM data_quality WHERE market='A' AND readiness_level='L2_ANALYZABLE' AND code IN (SELECT code FROM data_quality WHERE market='A' LIMIT 20)").fetchone()[0]
a_l2_all = 0
for code, market in CORE:
    if market != 'A': continue
    dq = conn.execute("SELECT readiness_level FROM data_quality WHERE code=? AND market=?", (code, market)).fetchone()
    if dq and dq['readiness_level'] == 'L2_ANALYZABLE':
        a_l2_all += 1
check(f"A-share L2_ANALYZABLE: {a_l2_all}/13", a_l2_all == 13, f"only {a_l2_all}/13")

print("\n=== 4c. HK: 8/8 L2_ANALYZABLE_WITH_PB_MISSING ===")
hk_l2_pb = 0
for code, market in CORE:
    if market != 'HK': continue
    dq = conn.execute("SELECT readiness_level FROM data_quality WHERE code=? AND market=?", (code, market)).fetchone()
    if dq and dq['readiness_level'] in ('L2_ANALYZABLE_WITH_PB_MISSING', 'L2_ANALYZABLE'):
        hk_l2_pb += 1
check(f"HK L2: {hk_l2_pb}/8", hk_l2_pb == 8, f"only {hk_l2_pb}/8")

print("\n=== 5. HK PB not faked ===")
hk_pb = conn.execute("SELECT COUNT(*) FROM snapshots WHERE market='HK' AND pb_ratio IS NOT NULL AND pb_ratio != 0").fetchone()[0]
check(f"HK PB real values: {hk_pb} (should be 0)", hk_pb == 0, f"found {hk_pb} faked PB values")

print("\n=== 6. L3_REPORTABLE = 0 ===")
l3 = conn.execute("SELECT COUNT(*) FROM data_quality WHERE readiness_level='L3_REPORTABLE'").fetchone()[0]
check(f"L3_REPORTABLE: {l3} (should be 0)", l3 == 0, f"{l3} stocks have L3")

print("\n=== 7. Coverage dual口径 ===")
has_dual = conn.execute("SELECT COUNT(*) FROM coverage_audit_summary WHERE checked_coverage_pct IS NOT NULL").fetchone()[0]
check("coverage has checked_coverage_pct", has_dual > 0, "missing dual口径")

print("\n=== 8. No empty-code K-lines ===")
code_empty = conn.execute("SELECT COUNT(*) FROM kline_daily WHERE code IS NULL OR code=''").fetchone()[0]
check(f"kline code empty: {code_empty} (should be 0)", code_empty == 0, f"{code_empty} rows with empty code")

print(f"\n{'='*40}")
if failures == 0:
    print("ALL CHECKS PASSED")
    sys.exit(0)
else:
    print(f"{failures} CHECKS FAILED")
    sys.exit(1)
