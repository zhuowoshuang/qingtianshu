"""Bulk fill A-share daily prices via BaoStock."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from scripts.enrich_with_baostock import get_db, task_kline

db = get_db()
symbols = [row[0] for row in db.execute(
    "SELECT DISTINCT s.symbol FROM stocks s LEFT JOIN daily_prices dp ON s.id=dp.stock_id "
    "WHERE s.market='A_SHARE' AND dp.id IS NULL ORDER BY s.symbol"
).fetchall()]
db.close()

total = len(symbols)
print(f'A-shares missing prices: {total}')

batch_size = 500
for i in range(0, total, batch_size):
    batch = symbols[i:i+batch_size]
    print(f'Batch {i//batch_size+1}/{(total+batch_size-1)//batch_size}: {len(batch)} stocks...')
    db = get_db()
    task_kline(db, batch, dry_run=False, limit=0, days=250)
    db.close()
    print(f'  Done. {min(i+batch_size,total)}/{total}')
print('ALL DONE')
