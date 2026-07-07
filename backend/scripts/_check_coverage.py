import sqlite3
c = sqlite3.connect(r'f:\tools\融资衔 - 副本\backend\stock_agent.db')
now = c.execute('SELECT COUNT(DISTINCT stock_id) FROM daily_prices').fetchone()[0]
total_a = c.execute("SELECT COUNT(*) FROM stocks WHERE market='A_SHARE'").fetchone()[0]
total_hk = c.execute("SELECT COUNT(*) FROM stocks WHERE market='HK'").fetchone()[0]
total = c.execute('SELECT COUNT(*) FROM stocks').fetchone()[0]
print(f'A-shares with prices: {now}/{total_a} ({now*100//total_a}%)')
print(f'Total with prices: {now}/{total} ({now*100//total}%)')
print(f'HK in DB: {total_hk}')
c.close()
