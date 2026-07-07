import sqlite3
db = sqlite3.connect('backend/stock_agent.db', timeout=10)
db.row_factory = sqlite3.Row
cur = db.cursor()
# A股估值缺口（valuation 表无 AVAILABLE price）
n = cur.execute("""SELECT COUNT(*) FROM stocks_staging_v2 s
   LEFT JOIN valuation_snapshots_staging_v2 v ON v.market=s.market AND v.code=s.code
   WHERE s.market='A' AND s.universe_source!='main_project_only' AND s.listing_status='ACTIVE'
   AND s.security_type IN ('A_SHARE_COMMON','B_SHARE')
   AND (v.price IS NULL OR v.price=0 OR v.availability_status IS NULL
        OR v.availability_status IN ('TEMPORARY_FETCH_FAILED','NO_MARKET_DATA'))""").fetchone()[0]
print('A股估值缺口:', n)
total = cur.execute("SELECT COUNT(*) FROM stocks_staging_v2 s WHERE s.market='A' AND s.universe_source!='main_project_only' AND s.listing_status='ACTIVE' AND s.security_type IN ('A_SHARE_COMMON','B_SHARE')").fetchone()[0]
with_price = cur.execute("""SELECT COUNT(*) FROM valuation_snapshots_staging_v2 v JOIN stocks_staging_v2 s
   ON s.market=v.market AND s.code=v.code
   WHERE v.market='A' AND v.price IS NOT NULL AND v.price>0
   AND s.universe_source!='main_project_only' AND s.listing_status='ACTIVE'
   AND s.security_type IN ('A_SHARE_COMMON','B_SHARE')""").fetchone()[0]
with_pe = cur.execute("""SELECT COUNT(*) FROM valuation_snapshots_staging_v2 v JOIN stocks_staging_v2 s
   ON s.market=v.market AND s.code=v.code
   WHERE v.market='A' AND v.pe_ratio IS NOT NULL
   AND s.universe_source!='main_project_only' AND s.listing_status='ACTIVE'
   AND s.security_type IN ('A_SHARE_COMMON','B_SHARE')""").fetchone()[0]
with_pb = cur.execute("""SELECT COUNT(*) FROM valuation_snapshots_staging_v2 v JOIN stocks_staging_v2 s
   ON s.market=v.market AND s.code=v.code
   WHERE v.market='A' AND v.pb_ratio IS NOT NULL
   AND s.universe_source!='main_project_only' AND s.listing_status='ACTIVE'
   AND s.security_type IN ('A_SHARE_COMMON','B_SHARE')""").fetchone()[0]
with_mv = cur.execute("""SELECT COUNT(*) FROM valuation_snapshots_staging_v2 v JOIN stocks_staging_v2 s
   ON s.market=v.market AND s.code=v.code
   WHERE v.market='A' AND v.total_market_cap IS NOT NULL AND v.total_market_cap>0
   AND s.universe_source!='main_project_only' AND s.listing_status='ACTIVE'
   AND s.security_type IN ('A_SHARE_COMMON','B_SHARE')""").fetchone()[0]
def pct(x): return round(x/total*100,2) if total else 0
print(f'A股 total={total} price={with_price}({pct(with_price)}%) pe={with_pe}({pct(with_pe)}%) pb={with_pb}({pct(with_pb)}%) mv={with_mv}({pct(with_mv)}%)')
# 港股覆盖率也复算一遍（验证）
ht = cur.execute("SELECT COUNT(*) FROM stocks_staging_v2 s WHERE s.market='HK' AND s.universe_source!='main_project_only' AND s.listing_status='ACTIVE' AND s.security_type='HK_MAIN_BOARD_EQUITY'").fetchone()[0]
hp = cur.execute("""SELECT COUNT(*) FROM valuation_snapshots_staging_v2 v JOIN stocks_staging_v2 s
   ON s.market=v.market AND s.code=v.code WHERE v.market='HK' AND v.price IS NOT NULL AND v.price>0
   AND s.universe_source!='main_project_only' AND s.listing_status='ACTIVE' AND s.security_type='HK_MAIN_BOARD_EQUITY'""").fetchone()[0]
hpe = cur.execute("""SELECT COUNT(*) FROM valuation_snapshots_staging_v2 v JOIN stocks_staging_v2 s
   ON s.market=v.market AND s.code=v.code WHERE v.market='HK' AND v.pe_ratio IS NOT NULL
   AND s.universe_source!='main_project_only' AND s.listing_status='ACTIVE' AND s.security_type='HK_MAIN_BOARD_EQUITY'""").fetchone()[0]
print(f'港股 total={ht} price={hp}({round(hp/ht*100,2) if ht else 0}%) pe={hpe}({round(hpe/ht*100,2) if ht else 0}%)')
db.close()
