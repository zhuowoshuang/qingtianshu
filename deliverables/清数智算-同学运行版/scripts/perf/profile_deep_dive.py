"""
Deep-dive profiling: isolate each subquery, ORM vs raw SQL, identify exact bottlenecks.
"""
import time, sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'backend'))

from app.db.session import SessionLocal, engine
from app.models.stock import Stock
from app.models.stock_score import StockScore
from app.models.trade_signal import TradeSignal
from app.models.daily_price import DailyPrice
from sqlalchemy import and_, func, case, event

sql_log = []
@event.listens_for(engine, 'before_cursor_execute')
def before(conn, cursor, statement, params, context, executemany):
    sql_log.append({'sql': statement, 'params': params, 'start': time.perf_counter()})

@event.listens_for(engine, 'after_cursor_execute')
def after(conn, cursor, statement, params, context, executemany):
    if sql_log:
        sql_log[-1]['end'] = time.perf_counter()
        sql_log[-1]['ms'] = (sql_log[-1]['end'] - sql_log[-1]['start']) * 1000

REAL_SCORE_SOURCE = 'real_calculated'

print('=' * 80)
print('DEEP DIVE: /api/stocks full request simulation')
print('=' * 80)

# ============================================================
# 1. Full ORM simulation of stocks API
# ============================================================
db = SessionLocal()
sql_log.clear()
t_total = time.perf_counter()

# Build subqueries
t0 = time.perf_counter()
latest_score_subquery = (
    db.query(StockScore.stock_id.label('stock_id'),
             func.max(StockScore.score_date).label('latest_score_date'))
    .group_by(StockScore.stock_id).subquery()
)
latest_signal_subquery = (
    db.query(TradeSignal.stock_id.label('stock_id'),
             func.max(TradeSignal.signal_date).label('latest_signal_date'))
    .group_by(TradeSignal.stock_id).subquery()
)
latest_price_subquery = (
    db.query(DailyPrice.stock_id.label('stock_id'),
             func.max(DailyPrice.trade_date).label('latest_trade_date'))
    .group_by(DailyPrice.stock_id).subquery()
)
t1 = time.perf_counter()

# Build base query
base_query = (
    db.query(
        Stock.id.label('stock_id'), Stock.symbol, Stock.name, Stock.market,
        Stock.exchange, Stock.industry, Stock.status.label('stock_status'),
        StockScore.total_score, StockScore.quality_score, StockScore.valuation_score,
        StockScore.growth_score, StockScore.trend_score, StockScore.risk_score,
        StockScore.rating, StockScore.score_source, StockScore.score_date,
        StockScore.reason_summary,
        TradeSignal.signal_type, TradeSignal.signal_strength,
        TradeSignal.signal_source, TradeSignal.signal_date, TradeSignal.logic_json,
        DailyPrice.close.label('latest_close'), DailyPrice.pe, DailyPrice.pb,
        DailyPrice.trade_date, DailyPrice.turnover_rate,
    )
    .select_from(latest_score_subquery)
    .join(Stock, Stock.id == latest_score_subquery.c.stock_id)
    .join(StockScore, and_(
        StockScore.stock_id == latest_score_subquery.c.stock_id,
        StockScore.score_date == latest_score_subquery.c.latest_score_date))
    .outerjoin(latest_signal_subquery, latest_signal_subquery.c.stock_id == Stock.id)
    .outerjoin(TradeSignal, and_(
        TradeSignal.stock_id == latest_signal_subquery.c.stock_id,
        TradeSignal.signal_date == latest_signal_subquery.c.latest_signal_date))
    .outerjoin(latest_price_subquery, latest_price_subquery.c.stock_id == Stock.id)
    .outerjoin(DailyPrice, and_(
        DailyPrice.stock_id == latest_price_subquery.c.stock_id,
        DailyPrice.trade_date == latest_price_subquery.c.latest_trade_date))
    .filter(Stock.status != 'DELETED')
    .filter(StockScore.score_source == REAL_SCORE_SOURCE)
)
t2 = time.perf_counter()

# Phase: COUNT
sql_log.clear()
t3 = time.perf_counter()
total = base_query.count()
t4 = time.perf_counter()
count_ms = (t4 - t3) * 1000
count_sql = [(s['ms'], s['sql'][:200]) for s in sql_log if 'ms' in s]

# Phase: .all() — THE BOTTLENECK
sql_log.clear()
t5 = time.perf_counter()
all_rows = base_query.all()
t6 = time.perf_counter()
all_ms = (t6 - t5) * 1000
all_sql = [(s['ms'], s['sql'][:200]) for s in sql_log if 'ms' in s]

# Phase: Python stats
t7 = time.perf_counter()
a_share = sum(1 for r in all_rows if r.market == 'A_SHARE')
hk = sum(1 for r in all_rows if r.market == 'HK')
real_rows = [r for r in all_rows if r.score_source == REAL_SCORE_SOURCE]
highest_score = max((r.total_score or 0) for r in real_rows) if real_rows else 0
risk_elevated = sum(1 for r in all_rows
    if r.score_source == REAL_SCORE_SOURCE and (r.signal_type or r.rating) in ('REDUCE', 'SELL'))
t8 = time.perf_counter()

# Phase: ORDER BY + page
sql_log.clear()
t9 = time.perf_counter()
order_cols = [
    case((StockScore.score_source == REAL_SCORE_SOURCE, 1), else_=0).desc(),
    StockScore.total_score.desc().nullslast(),
    StockScore.score_date.desc().nullslast(),
    Stock.symbol.asc(),
]
rows = base_query.order_by(*order_cols).offset(0).limit(50).all()
t10 = time.perf_counter()
page_ms = (t10 - t9) * 1000
page_sql = [(s['ms'], s['sql'][:200]) for s in sql_log if 'ms' in s]

# Phase: ORM item build
t11 = time.perf_counter()
items = []
for row in rows:
    risk_flags = []
    stock_name = row.name or ''
    if 'ST' in stock_name.upper(): risk_flags.append('ST')
    if isinstance(row.pe, (int, float)) and row.pe >= 60: risk_flags.append('PE_high')
    items.append({'symbol': row.symbol, 'name': row.name, 'total_score': row.total_score,
                  'risk_flags': risk_flags[:3]})
t12 = time.perf_counter()

total_ms = (time.perf_counter() - t_total) * 1000

print(f'\nPhase breakdown (TOTAL={total_ms:.0f}ms):')
print(f'  Build subqueries:     {(t1-t0)*1000:6.1f}ms')
print(f'  Build base_query:     {(t2-t1)*1000:6.1f}ms')
print(f'  COUNT query:          {count_ms:6.1f}ms  (total={total})')
print(f'  .all() all rows:      {all_ms:6.1f}ms  ({len(all_rows)} rows)  <<< CRITICAL')
print(f'  Python stats loop:    {(t8-t7)*1000:6.1f}ms')
print(f'  Page query (50 rows): {page_ms:6.1f}ms                        <<< CRITICAL')
print(f'  ORM item build:       {(t12-t11)*1000:6.1f}ms  ({len(rows)} items)')
print(f'  SQL sum (.all+page):  {all_ms+page_ms:6.1f}ms')

if count_sql:
    print(f'\nCOUNT SQL ({len(count_sql)} stmts):')
    for ms, sql in count_sql:
        print(f'  [{ms:6.1f}ms] {sql[:130]}')
if all_sql:
    print(f'\n.all() SQL ({len(all_sql)} stmts):')
    for ms, sql in all_sql:
        print(f'  [{ms:6.1f}ms] {sql[:130]}')
if page_sql:
    print(f'\nPage SQL ({len(page_sql)} stmts):')
    for ms, sql in page_sql:
        print(f'  [{ms:6.1f}ms] {sql[:130]}')

db.close()

# ============================================================
# 2. Isolate each subquery GROUP BY cost
# ============================================================
print(f'\n{"="*80}')
print('SUBQUERY COST ISOLATION (each GROUP BY individually)')
print('='*80)

db2 = SessionLocal()

sql_log.clear()
t0 = time.perf_counter()
r1 = db2.query(StockScore.stock_id, func.max(StockScore.score_date)).group_by(StockScore.stock_id).all()
t1 = time.perf_counter()
ms1 = (t1 - t0) * 1000
n1 = len(r1)
print(f'  Subquery 1: MAX(score_date) GROUP BY stock_id ON stock_scores')
print(f'    Time: {ms1:.1f}ms, rows: {n1}')
for s in sql_log:
    if 'ms' in s: print(f'    SQL: [{s["ms"]:.1f}ms] {s["sql"][:150]}')

sql_log.clear()
t0 = time.perf_counter()
r2 = db2.query(TradeSignal.stock_id, func.max(TradeSignal.signal_date)).group_by(TradeSignal.stock_id).all()
t1 = time.perf_counter()
ms2 = (t1 - t0) * 1000
n2 = len(r2)
print(f'  Subquery 2: MAX(signal_date) GROUP BY stock_id ON trade_signals')
print(f'    Time: {ms2:.1f}ms, rows: {n2}')
for s in sql_log:
    if 'ms' in s: print(f'    SQL: [{s["ms"]:.1f}ms] {s["sql"][:150]}')

sql_log.clear()
t0 = time.perf_counter()
r3 = db2.query(DailyPrice.stock_id, func.max(DailyPrice.trade_date)).group_by(DailyPrice.stock_id).all()
t1 = time.perf_counter()
ms3 = (t1 - t0) * 1000
n3 = len(r3)
print(f'  Subquery 3: MAX(trade_date) GROUP BY stock_id ON daily_prices (685K rows!)')
print(f'    Time: {ms3:.1f}ms, rows: {n3}')
for s in sql_log:
    if 'ms' in s: print(f'    SQL: [{s["ms"]:.1f}ms] {s["sql"][:150]}')

print(f'\n  Subquery cost sum: {ms1+ms2+ms3:.1f}ms')
print(f'  Subquery 3 (daily_prices) is {ms3/(ms1+ms2+ms3)*100:.0f}% of total subquery cost'
      if (ms1+ms2+ms3) > 0 else '')

db2.close()

# ============================================================
# 3. Raw SQL: measure exact SQL without ORM overhead
# ============================================================
print(f'\n{"="*80}')
print('RAW SQLITE: measure exact SQL cost (no ORM)')
print('='*80)

import sqlite3
conn = sqlite3.connect(os.path.join(os.path.dirname(__file__), '..', '..', 'backend', 'stock_agent.db'))
c = conn.cursor()

# The full stocks page query (identical to what SQLAlchemy generates)
full_sql = '''
SELECT s.id, s.symbol, s.name, s.market, s.exchange, s.industry, s.status,
       ss.total_score, ss.quality_score, ss.valuation_score, ss.growth_score,
       ss.trend_score, ss.risk_score, ss.rating, ss.score_source, ss.score_date,
       ss.reason_summary, ts.signal_type, ts.signal_strength, ts.signal_source,
       ts.signal_date, ts.logic_json, dp.close, dp.pe, dp.pb, dp.trade_date,
       dp.turnover_rate
FROM (
    SELECT stock_id, MAX(score_date) AS latest_score_date
    FROM stock_scores WHERE score_source = 'real_calculated'
    GROUP BY stock_id
) ls
JOIN stocks s ON s.id = ls.stock_id
JOIN stock_scores ss ON ss.stock_id = ls.stock_id AND ss.score_date = ls.latest_score_date
LEFT JOIN (SELECT stock_id, MAX(signal_date) AS latest_signal_date
           FROM trade_signals GROUP BY stock_id) lsi ON lsi.stock_id = s.id
LEFT JOIN trade_signals ts ON ts.stock_id = lsi.stock_id AND ts.signal_date = lsi.latest_signal_date
LEFT JOIN (SELECT stock_id, MAX(trade_date) AS latest_trade_date
           FROM daily_prices GROUP BY stock_id) lp ON lp.stock_id = s.id
LEFT JOIN daily_prices dp ON dp.stock_id = lp.stock_id AND dp.trade_date = lp.latest_trade_date
WHERE s.status != 'DELETED' AND ss.score_source = 'real_calculated'
ORDER BY ss.total_score DESC, ss.score_date DESC, s.symbol ASC
LIMIT 50 OFFSET 0
'''

# Warm
c.execute(full_sql).fetchall()
c.execute(full_sql).fetchall()

times = []
for _ in range(10):
    t0 = time.perf_counter()
    rows = c.execute(full_sql).fetchall()
    times.append((time.perf_counter() - t0) * 1000)
times.sort()
print(f'\n  Full page query (raw SQL, 10 runs):')
print(f'    Min={times[0]:.1f}ms  P50={times[5]:.1f}ms  P95={times[9]:.1f}ms  rows={len(rows)}')

# COUNT query with only necessary JOINs
count_lean_sql = '''
SELECT COUNT(*)
FROM (
    SELECT stock_id, MAX(score_date) AS latest_score_date
    FROM stock_scores WHERE score_source = 'real_calculated'
    GROUP BY stock_id
) ls
JOIN stocks ON stocks.id = ls.stock_id
WHERE stocks.status != 'DELETED'
'''
c.execute(count_lean_sql).fetchall()
c.execute(count_lean_sql).fetchall()
times_c = []
for _ in range(10):
    t0 = time.perf_counter()
    cnt = c.execute(count_lean_sql).fetchone()[0]
    times_c.append((time.perf_counter() - t0) * 1000)
times_c.sort()
print(f'  Lean COUNT (no extra JOINs): P50={times_c[5]:.1f}ms  count={cnt}')

# What if we eliminate daily_prices subquery?
no_price_sql = full_sql.replace(
    'LEFT JOIN (SELECT stock_id, MAX(trade_date) AS latest_trade_date',
    'LEFT JOIN (SELECT stock_id, MAX(trade_date) AS latest_trade_date /* SKIP').replace(
    'LEFT JOIN daily_prices dp ON dp.stock_id = lp.stock_id AND dp.trade_date = lp.latest_trade_date',
    'LEFT JOIN daily_prices dp ON 1=0 /* SKIP price data')
c.execute(no_price_sql).fetchall()
c.execute(no_price_sql).fetchall()
times_np = []
for _ in range(10):
    t0 = time.perf_counter()
    rows = c.execute(no_price_sql).fetchall()
    times_np.append((time.perf_counter() - t0) * 1000)
times_np.sort()
print(f'  Without daily_prices subquery: P50={times_np[5]:.1f}ms')

# What if we also skip trade_signals subquery?
no_both_sql = no_price_sql.replace(
    'LEFT JOIN (SELECT stock_id, MAX(signal_date) AS latest_signal_date',
    'LEFT JOIN (SELECT stock_id, MAX(signal_date) AS latest_signal_date /* SKIP').replace(
    'LEFT JOIN trade_signals ts ON ts.stock_id = lsi.stock_id AND ts.signal_date = lsi.latest_signal_date',
    'LEFT JOIN trade_signals ts ON 1=0 /* SKIP signal data')
c.execute(no_both_sql).fetchall()
c.execute(no_both_sql).fetchall()
times_nb = []
for _ in range(10):
    t0 = time.perf_counter()
    rows = c.execute(no_both_sql).fetchall()
    times_nb.append((time.perf_counter() - t0) * 1000)
times_nb.sort()
print(f'  Without price AND signal subqueries: P50={times_nb[5]:.1f}ms')

# EXPLAIN for the full query
print(f'\n  EXPLAIN QUERY PLAN (full query):')
for row in c.execute('EXPLAIN QUERY PLAN ' + full_sql).fetchall():
    print(f'    {row[3]}')

# EXPLAIN for just the subqueries
print(f'\n  EXPLAIN each subquery:')
for label, sql in [
    ('score subquery', 'EXPLAIN QUERY PLAN SELECT stock_id, MAX(score_date) FROM stock_scores WHERE score_source="real_calculated" GROUP BY stock_id'),
    ('signal subquery', 'EXPLAIN QUERY PLAN SELECT stock_id, MAX(signal_date) FROM trade_signals GROUP BY stock_id'),
    ('price subquery', 'EXPLAIN QUERY PLAN SELECT stock_id, MAX(trade_date) FROM daily_prices GROUP BY stock_id'),
]:
    print(f'    {label}:')
    for row in c.execute(sql).fetchall():
        print(f'      {row[3]}')

conn.close()

# ============================================================
# 4. Check if the backend is running and test real HTTP
# ============================================================
print(f'\n{"="*80}')
print('HTTP API TEST (if backend is running)')
print('='*80)

import urllib.request
import urllib.error
import json as json_mod

def test_endpoint(url, label):
    try:
        t0 = time.perf_counter()
        req = urllib.request.Request(url)
        resp = urllib.request.urlopen(req, timeout=10)
        data = resp.read()
        elapsed = (time.perf_counter() - t0) * 1000
        body = json_mod.loads(data)
        print(f'  {label}: HTTP {resp.status} in {elapsed:.0f}ms, items={len(body.get("items",[]))}, total={body.get("total","?")}')
        return elapsed
    except urllib.error.HTTPError as e:
        print(f'  {label}: HTTP {e.code} ERROR (backend may need auth)')
        return None
    except Exception as e:
        print(f'  {label}: FAILED - {e}')
        return None

print('  Testing http://127.0.0.1:8000/api/...')
test_endpoint('http://127.0.0.1:8000/api/signals?section=formal&sort=priority&page=1&page_size=20', '/api/signals')
test_endpoint('http://127.0.0.1:8000/api/stocks?page=1&page_size=50&sort=score_desc', '/api/stocks')

print(f'\n{"="*80}')
print('DEEP DIVE COMPLETE')
print('='*80)
