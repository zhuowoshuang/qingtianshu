import sqlite3
db = sqlite3.connect('backend/stock_agent.db', timeout=30)
cur = db.cursor()
cur.execute("""UPDATE full_market_fetch_checkpoint SET status='SUCCESS', provider_used='tencent_bj_kline', last_error='', updated_at=datetime('now') WHERE data_type='kline' AND status='FAILED' AND code LIKE '920%'""")
db.commit()
print('fixed rows:', cur.rowcount)
print('checkpoint FAILED remaining:', db.execute("SELECT COUNT(*) FROM full_market_fetch_checkpoint WHERE data_type='kline' AND status='FAILED'").fetchone()[0])
print('checkpoint SUCCESS:', db.execute("SELECT COUNT(*) FROM full_market_fetch_checkpoint WHERE data_type='kline' AND status='SUCCESS'").fetchone()[0])
db.close()
