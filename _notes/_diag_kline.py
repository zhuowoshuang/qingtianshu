import sqlite3
db = sqlite3.connect('backend/stock_agent.db', timeout=10)
db.row_factory = sqlite3.Row
cur = db.cursor()
def buckets(mkt, sec, total):
    rows = cur.execute(f"""SELECT CASE WHEN COALESCE(k.kcnt,0)=0 THEN '0'
        WHEN COALESCE(k.kcnt,0)<60 THEN '1-59'
        WHEN COALESCE(k.kcnt,0)<120 THEN '60-119'
        WHEN COALESCE(k.kcnt,0)<250 THEN '120-249'
        ELSE '>=250' END bucket, COUNT(*) c
        FROM stocks_staging_v2 s LEFT JOIN (SELECT market,code,COUNT(*)kcnt FROM daily_prices_staging_v2 GROUP BY market,code) k
        ON k.market=s.market AND k.code=s.code
        WHERE s.market=? AND s.universe_source!='main_project_only' AND s.listing_status='ACTIVE'
        AND s.security_type=? GROUP BY bucket ORDER BY bucket""", (mkt, sec)).fetchall()
    print(f'== {mkt} bars (分母{total}) ==')
    for r in rows:
        b = r['bucket']; c = r['c']
        pct = c/total*100 if total else 0
        print(f'  {b}: {c} ({pct:.2f}%)')
    return {r['bucket']: r['c'] for r in rows}

a_total = cur.execute("SELECT COUNT(*) FROM stocks_staging_v2 WHERE market='A' AND universe_source!='main_project_only' AND listing_status='ACTIVE' AND security_type='A_SHARE_COMMON'").fetchone()[0]
hk_total = cur.execute("SELECT COUNT(*) FROM stocks_staging_v2 WHERE market='HK' AND universe_source!='main_project_only' AND listing_status='ACTIVE' AND security_type='HK_MAIN_BOARD_EQUITY'").fetchone()[0]
A = buckets('A', 'A_SHARE_COMMON', a_total)
HK = buckets('HK', 'HK_MAIN_BOARD_EQUITY', hk_total)

print('=== integrity ===')
print('dup kline keys:', cur.execute("SELECT COUNT(*) FROM (SELECT market,code,trade_date,adjust,COUNT(*)c FROM daily_prices_staging_v2 GROUP BY market,code,trade_date,adjust HAVING c>1)").fetchone()[0])
print('bad OHLC:', cur.execute("SELECT COUNT(*) FROM daily_prices_staging_v2 WHERE open<=0 OR high<=0 OR low<=0 OR close<=0 OR high<low OR high<open OR high<close OR low>open OR low>close").fetchone()[0])
print('neg volume:', cur.execute("SELECT COUNT(*) FROM daily_prices_staging_v2 WHERE volume<0").fetchone()[0])
print('neg amount:', cur.execute("SELECT COUNT(*) FROM daily_prices_staging_v2 WHERE amount<0").fetchone()[0])
print('empty code:', cur.execute("SELECT COUNT(*) FROM stocks_staging_v2 WHERE code IS NULL OR code=''").fetchone()[0])
print('kline total rows:', cur.execute('SELECT COUNT(*) FROM daily_prices_staging_v2').fetchone()[0])
print('A SUCCESS:', cur.execute("SELECT COUNT(*) FROM full_market_fetch_checkpoint WHERE data_type='kline' AND status='SUCCESS' AND market='A'").fetchone()[0])
print('HK SUCCESS:', cur.execute("SELECT COUNT(*) FROM full_market_fetch_checkpoint WHERE data_type='kline' AND status='SUCCESS' AND market='HK'").fetchone()[0])
db.close()
