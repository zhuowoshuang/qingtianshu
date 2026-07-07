"""
清数智算 "A股四大板块总览" 最终数据对齐审计脚本
只读, 不修改任何数据
"""
import json, os, sqlite3, sys
from collections import defaultdict

DB = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'backend', 'stock_agent.db')
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'four_boards_real_sample.json')
RECON = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'four_boards_reconciliation.json')

print(f"DB: {DB}")
print(f"DB size: {os.path.getsize(DB)//(1024*1024)} MB")
conn = sqlite3.connect(DB)
conn.row_factory = sqlite3.Row
cur = conn.cursor()

# ============ SECTION 3: Table Structures ============
print("\n=== TABLE STRUCTURES ===")
for table in ['stocks','daily_prices','stock_scores','trade_signals','stock_industry_snapshots','valuation_snapshots_staging_v2','financial_metrics']:
    try:
        cur.execute(f"SELECT COUNT(*) FROM {table}")
        cnt = cur.fetchone()[0]
        cur.execute(f"PRAGMA table_info({table})")
        cols = [(r[1], r[2]) for r in cur.fetchall()]
        print(f"{table}: {cnt} rows, cols={len(cols)}")
    except:
        print(f"{table}: NOT FOUND")

# ============ SECTION 4: Recent 15 trade_dates ============
print("\n=== RECENT 15 TRADE DATES ===")
cur.execute("SELECT DISTINCT trade_date FROM daily_prices WHERE trade_date >= '2026-06-15' ORDER BY trade_date DESC LIMIT 20")
dates = [r[0] for r in cur.fetchall()]
print(f"Recent dates: {dates}")

def board(symbol):
    if not symbol or not symbol.isdigit(): return "other"
    if symbol.startswith("688"): return "star"
    if symbol.startswith(("300","301")): return "chinext"
    if symbol.startswith(("600","601","603","605")): return "sh_main"
    if symbol.startswith(("000","001","002","003","004")): return "sz_main"
    return "other"

date_coverage = []
for d in dates[:15]:
    cur.execute("""
        SELECT s.symbol FROM daily_prices dp JOIN stocks s ON s.id=dp.stock_id
        WHERE dp.trade_date=? AND dp.close>0 AND dp.open>0 AND dp.high>0 AND dp.low>0
    """, (d,))
    symbols = [r[0] for r in cur.fetchall()]
    boards = defaultdict(int)
    for s in symbols: boards[board(s)] += 1
    date_coverage.append({
        'date': d,
        'total': len(symbols),
        'sh_main': boards['sh_main'],
        'sz_main': boards['sz_main'],
        'star': boards['star'],
        'chinext': boards['chinext'],
        'other': boards['other'],
    })
    print(f"  {d}: total={len(symbols)} SH={boards['sh_main']} SZ={boards['sz_main']} STAR={boards['star']} CHINEXT={boards['chinext']}")

# Find best date
max_cov = max(r['total'] for r in date_coverage)
for r in date_coverage:
    r['ratio'] = r['total'] / max_cov if max_cov > 0 else 0

# Method A: >= 95% of max
method_a = [r for r in date_coverage if r['ratio'] >= 0.95]
price_as_of_a = method_a[0]['date'] if method_a else date_coverage[0]['date']

# Method C: all boards >= 85% of their own max
board_max = {}
for r in date_coverage:
    for b in ['sh_main','sz_main','star','chinext']:
        board_max[b] = max(board_max.get(b,0), r[b])
method_c = [r for r in date_coverage if all(r[b] >= board_max[b]*0.85 for b in ['sh_main','sz_main','star','chinext'])]
price_as_of_c = method_c[0]['date'] if method_c else date_coverage[0]['date']

print(f"\nMax coverage: {max_cov}")
print(f"Method A (>=95%): {price_as_of_a}")
print(f"Method C (all boards >=85%): {price_as_of_c}")

price_as_of = price_as_of_a  # Use Method A as default

# ============ SECTION 5: Board stock pool ============
print(f"\n=== BOARD STOCK POOL (price_as_of={price_as_of}) ===")
cur.execute("SELECT id, symbol, name, market, exchange FROM stocks")
all_stocks = {r['symbol']: dict(r) for r in cur.fetchall()}
board_stocks = defaultdict(list)
other_stocks = []
for sym, s in all_stocks.items():
    b = board(sym)
    if b != 'other':
        board_stocks[b].append(sym)
    else:
        other_stocks.append(sym)

print(f"sh_main: {len(board_stocks['sh_main'])} | sz_main: {len(board_stocks['sz_main'])} | star: {len(board_stocks['star'])} | chinext: {len(board_stocks['chinext'])} | other: {len(other_stocks)}")
total_4board = sum(len(v) for v in board_stocks.values())
print(f"Total 4-board stocks: {total_4board} | Total stocks: {len(all_stocks)}")

# Other breakdown
other_cats = defaultdict(list)
for s in other_stocks:
    if s.startswith('8'): other_cats['bj_exchange'].append(s)
    elif s.startswith('4') or s.startswith('83'): other_cats['nEEQ'].append(s)
    elif not s.isdigit(): other_cats['non_numeric'].append(s)
    else: other_cats['other_digit'].append(s)
for k,v in other_cats.items():
    print(f"  {k}: {len(v)} examples={v[:5]}")

# ============ SECTION 5.2: Count those with data on price_as_of ============
cur.execute("""
    SELECT s.symbol, dp.close, dp.open, dp.high, dp.low, dp.volume, dp.turnover, dp.pe, dp.pb, dp.turnover_rate, dp.pre_close
    FROM daily_prices dp JOIN stocks s ON s.id=dp.stock_id
    WHERE dp.trade_date=?
""", (price_as_of,))
price_data = {r['symbol']: dict(r) for r in cur.fetchall()}

board_stats = {}
for b in ['sh_main','sz_main','star','chinext']:
    syms = board_stocks[b]
    with_price = [s for s in syms if s in price_data and price_data[s]['close'] and price_data[s]['close'] > 0]
    with_prev = [s for s in with_price if price_data[s]['pre_close'] and price_data[s]['pre_close'] > 0]
    with_pe = [s for s in with_price if price_data[s]['pe'] and price_data[s]['pe'] > 0]
    with_pb = [s for s in with_price if price_data[s]['pb'] and price_data[s]['pb'] > 0]
    with_tor = [s for s in with_price if price_data[s]['turnover_rate'] is not None and price_data[s]['turnover_rate'] > 0]
    print(f"{b}: pool={len(syms)} price={len(with_price)} prevClose={len(with_prev)} PE={len(with_pe)} PB={len(with_pb)} turnover={len(with_tor)}")

# ============ SECTION 6: Single-stock prev close ============
print(f"\n=== PREV CLOSE COMPARISON ===")
# Find globalPrevDate
cur.execute("SELECT MAX(trade_date) FROM daily_prices WHERE trade_date < ?", (price_as_of,))
global_prev_date = cur.fetchone()[0]
print(f"Global prev date: {global_prev_date}")

cur.execute("""
    SELECT s.symbol, dp.close as prev_close
    FROM daily_prices dp JOIN stocks s ON s.id=dp.stock_id
    WHERE dp.trade_date=?
""", (global_prev_date,))
global_prev = {r['symbol']: r['prev_close'] for r in cur.fetchall()}

# Per-stock prev close
cur.execute("""
    SELECT s.symbol, dp.trade_date, dp.close
    FROM daily_prices dp JOIN stocks s ON s.id=dp.stock_id
    WHERE dp.trade_date < ? AND dp.close > 0
    ORDER BY s.symbol, dp.trade_date DESC
""", (price_as_of,))
stock_prev_raw = cur.fetchall()
stock_prev = {}
for r in stock_prev_raw:
    if r['symbol'] not in stock_prev:
        stock_prev[r['symbol']] = {'date': r['trade_date'], 'close': r['close']}

# Compare
diff_count = 0
same_count = 0
only_stock = 0
for b in ['sh_main','sz_main','star','chinext']:
    syms = [s for s in board_stocks[b] if s in price_data and price_data[s]['close'] and price_data[s]['close'] > 0]
    b_same = 0; b_diff = 0; b_only = 0
    for s in syms:
        gp = global_prev.get(s)
        sp = stock_prev.get(s)
        if gp and sp:
            if abs(gp - sp['close']) < 0.001:
                b_same += 1
            else:
                b_diff += 1
        elif sp:
            b_only += 1
    print(f"{b}: same={b_same} diff={b_diff} only_stock={b_only}")
    same_count += b_same; diff_count += b_diff; only_stock += b_only
print(f"TOTAL: same={same_count} diff={diff_count} only_stock={only_stock}")

# Pick 20 diff examples
diff_examples = []
for b in ['sh_main','sz_main','star','chinext']:
    syms = [s for s in board_stocks[b] if s in price_data and s in stock_prev and price_data[s]['close'] and price_data[s]['close'] > 0]
    for s in syms[:15]:
        gp = global_prev.get(s)
        sp = stock_prev.get(s)
        if gp and sp and abs(gp - sp['close']) >= 0.001:
            pd = price_data[s]
            diff_examples.append({
                'symbol': s, 'board': b,
                'today_close': pd['close'],
                'global_prev_date': global_prev_date, 'global_prev': gp,
                'stock_prev_date': sp['date'], 'stock_prev': sp['close'],
                'change_global': round((pd['close']/gp-1)*100,2) if gp else None,
                'change_stock': round((pd['close']/sp['close']-1)*100,2) if sp else None,
            })
            if len(diff_examples) >= 20: break
    if len(diff_examples) >= 20: break

print(f"\nDiff examples (first 5):")
for ex in diff_examples[:5]:
    print(f"  {ex['symbol']}: stock_prev={ex['stock_prev']} ({ex['stock_prev_date']}) vs global={ex['global_prev']} ({ex['global_prev_date']}) → chg_stock={ex['change_stock']}% chg_global={ex['change_global']}%")

# ============ SECTION 7: Real change stats (per-stock method) ============
print(f"\n=== CHANGE STATS (per-stock prev close) ===")
board_changes = {}
for b in ['sh_main','sz_main','star','chinext']:
    syms = [s for s in board_stocks[b] if s in price_data and price_data[s]['close'] and price_data[s]['close'] > 0]
    up = down = flat = nodata = 0
    changes = []
    for s in syms:
        sp = stock_prev.get(s)
        if not sp or sp['close'] <= 0:
            nodata += 1; continue
        chg = (price_data[s]['close'] / sp['close'] - 1) * 100
        changes.append(chg)
        if chg > 1e-8: up += 1
        elif chg < -1e-8: down += 1
        else: flat += 1
    med = sorted(changes)[len(changes)//2] if changes else 0
    avg = sum(changes)/len(changes) if changes else 0
    up_ratio = up/(up+down+flat) if (up+down+flat) > 0 else 0
    board_changes[b] = {'up':up,'down':down,'flat':flat,'nodata':nodata,'total':len(syms),
                        'median':round(med,4),'avg':round(avg,4),'upRatio':round(up_ratio,4)}
    print(f"{b}: up={up} down={down} flat={flat} nodata={nodata} total={len(syms)} median={med:.2f}% avg={avg:.2f}% upRatio={up_ratio:.3f}")

# ============ SECTION 8: PE/PB/turnover source comparison ============
print(f"\n=== PE/PB/TURNOVER SOURCES ===")
# daily_prices
cur.execute("""
    SELECT s.symbol, dp.pe, dp.pb, dp.turnover_rate
    FROM daily_prices dp JOIN stocks s ON s.id=dp.stock_id
    WHERE dp.trade_date=? AND dp.pe IS NOT NULL AND dp.pe > 0
""", (price_as_of,))
dp_pe_count = 0; dp_pb_count = 0; dp_tor_count = 0
for r in cur.fetchall():
    if r['pe'] and r['pe'] > 0: dp_pe_count += 1
    if r['pb'] and r['pb'] > 0: dp_pb_count += 1
    if r['turnover_rate'] is not None and r['turnover_rate'] > 0: dp_tor_count += 1

# valuation_snapshots_staging_v2
try:
    cur.execute("SELECT COUNT(*) FROM valuation_snapshots_staging_v2")
    vs_count = cur.fetchone()[0]
    cur.execute("SELECT * FROM valuation_snapshots_staging_v2 LIMIT 1")
    vs_cols = [d[0] for d in cur.description]
    print(f"valuation_snapshots_staging_v2: {vs_count} rows, cols={vs_cols}")
except: vs_count = 0

print(f"daily_prices on {price_as_of}: PE={dp_pe_count} PB={dp_pb_count} turnover_rate={dp_tor_count}")
print(f"valuation_snapshots_staging_v2: {vs_count} rows")

# Check sample values
cur.execute("""
    SELECT s.symbol, dp.pe, dp.pb, dp.turnover_rate
    FROM daily_prices dp JOIN stocks s ON s.id=dp.stock_id
    WHERE dp.trade_date=? AND s.symbol IN ('600519','002415','300866','000776','688981')
""", (price_as_of,))
print("Sample PE/PB/turnover_rate:")
for r in cur.fetchall():
    print(f"  {r['symbol']}: PE={r['pe']} PB={r['pb']} turnover_rate={r['turnover_rate']}")

# ============ SECTION 9: UNIT VERIFICATION ============
print(f"\n=== UNIT VERIFICATION ===")
cur.execute("SELECT symbol, close, pre_close, pe, pb, turnover_rate FROM daily_prices dp JOIN stocks s ON s.id=dp.stock_id WHERE dp.trade_date=? AND s.symbol='600519'", (price_as_of,))
r = cur.fetchone()
if r:
    print(f"600519: close={r['close']} pre_close={r['pre_close']} PE={r['pe']} PB={r['pb']} turnover_rate={r['turnover_rate']}")
    if r['pre_close'] and r['pre_close'] > 0:
        chg = (r['close']/r['pre_close']-1)*100
        print(f"  → preClose changePct={(r['close']/r['pre_close']-1)*100:.4f}%")
    print(f"  turnover_rate meaning: {r['turnover_rate']} = {r['turnover_rate']}% (direct read)")

# ============ SECTION 10: OUTLIERS ============
print(f"\n=== OUTLIERS ===")
for b in ['sh_main','sz_main','star','chinext']:
    syms = board_stocks[b]
    values = []
    for s in syms:
        if s in price_data and price_data[s]['close'] and price_data[s]['close'] > 0:
            sp = stock_prev.get(s)
            if sp and sp['close'] > 0:
                values.append((s, (price_data[s]['close']/sp['close']-1)*100))
    if values:
        values.sort(key=lambda x: x[1])
        print(f"{b}: changePct min={values[0][1]:.2f}% ({values[0][0]}) max={values[-1][1]:.2f}% ({values[-1][0]}) n={len(values)}")

# PE/PB outliers
cur.execute("""
    SELECT s.symbol, dp.pe, dp.pb FROM daily_prices dp JOIN stocks s ON s.id=dp.stock_id
    WHERE dp.trade_date=? AND dp.pe > 0 ORDER BY dp.pe DESC LIMIT 5
""", (price_as_of,))
print("Top 5 PE:")
for r in cur.fetchall(): print(f"  {r['symbol']}: PE={r['pe']}")

cur.execute("""
    SELECT s.symbol, dp.pe, dp.pb FROM daily_prices dp JOIN stocks s ON s.id=dp.stock_id
    WHERE dp.trade_date=? AND dp.pe < 0 LIMIT 5
""", (price_as_of,))
neg_pe = cur.fetchall()
print(f"Negative PE count: {len(neg_pe)}")

# ============ SECTION 14: Score timestamps ============
print(f"\n=== SCORE TIMESTAMPS ===")
cur.execute("SELECT score_date, COUNT(*) FROM stock_scores GROUP BY score_date ORDER BY score_date DESC LIMIT 15")
print("Score dates (top 15):")
for r in cur.fetchall(): print(f"  {r[0]}: {r[1]} records")

cur.execute("SELECT MAX(created_at), MIN(created_at) FROM stock_scores")
print(f"Score created_at range: {cur.fetchone()}")

cur.execute("SELECT COUNT(*) FROM stock_scores WHERE score_date > '2026-07-07'")
future = cur.fetchone()[0]
print(f"Scores with date > today (2026-07-07): {future}")

# ============ SECTION 15-16: Score filtering & dedup ============
print(f"\n=== SCORE SOURCES & DEDUP ===")
cur.execute("SELECT DISTINCT score_source FROM stock_scores")
print("Score sources:", [r[0] for r in cur.fetchall()])

# Dedup: per stock, keep latest score_date, then latest id
cur.execute("""
    SELECT stock_id, COUNT(*) FROM stock_scores
    GROUP BY stock_id HAVING COUNT(*) > 1 ORDER BY COUNT(*) DESC LIMIT 10
""")
dup_stocks = [(r[0], r[1]) for r in cur.fetchall()]
print(f"Stocks with >1 score: {len(dup_stocks)}")
for sid, cnt in dup_stocks[:5]:
    cur.execute("SELECT symbol FROM stocks WHERE id=?", (sid,))
    sym = cur.fetchone()
    cur.execute("SELECT id, total_score, score_date, score_source, created_at FROM stock_scores WHERE stock_id=? ORDER BY score_date DESC, id DESC", (sid,))
    rows = cur.fetchall()
    print(f"  stock_id={sid} {sym['symbol'] if sym else '?'}: {cnt} scores → keeping id={rows[0]['id']} date={rows[0]['score_date']} score={rows[0]['total_score']}")

# ============ SECTION 17: Top 3 filtering ============
print(f"\n=== TOP 3 FILTERING ===")
# Cutoff: 10 trading days before price_as_of
cur.execute("SELECT DISTINCT trade_date FROM daily_prices WHERE trade_date <= ? ORDER BY trade_date DESC LIMIT 11", (price_as_of,))
trading_dates = [r[0] for r in cur.fetchall()]
cutoff_10d = trading_dates[-1] if len(trading_dates) >= 11 else trading_dates[0]
print(f"10-trading-day cutoff: {cutoff_10d}")

# Dedup scores
cur.execute("""
    SELECT ss.* FROM stock_scores ss
    JOIN (SELECT stock_id, MAX(id) as max_id FROM stock_scores GROUP BY stock_id) latest
    ON ss.stock_id=latest.stock_id AND ss.id=latest.max_id
    WHERE ss.score_source != 'demo'
    AND ss.score_source != 'snapshot'
""")
valid_scores_raw = [dict(r) for r in cur.fetchall()]
print(f"Valid scores (deduped, non-demo): {len(valid_scores_raw)}")

# Join with stocks to get board
scored_stocks = {}
for sc in valid_scores_raw:
    sid = sc['stock_id']
    cur.execute("SELECT symbol, name FROM stocks WHERE id=?", (sid,))
    st = cur.fetchone()
    if st:
        sym = st['symbol']
        b = board(sym)
        if b != 'other':
            sc['symbol'] = sym
            sc['name'] = st['name']
            sc['board'] = b
            scored_stocks[sym] = sc

# Filter: has price data, not future, not ST, not 退
top3_by_board = {}
for b in ['sh_main','sz_main','star','chinext']:
    candidates = []
    for sym, sc in scored_stocks.items():
        if sc['board'] != b: continue
        if sym not in price_data: continue
        if not price_data[sym].get('close') or price_data[sym]['close'] <= 0: continue
        if sc['score_date'] > price_as_of: continue  # future
        if sc['score_date'] < cutoff_10d: continue  # expired
        cur.execute("SELECT name FROM stocks WHERE symbol=?", (sym,))
        name = cur.fetchone()
        if name and ('ST' in name['name'] or '退' in name['name']): continue
        candidates.append((sc['total_score'], sym, sc))
    candidates.sort(key=lambda x: -x[0])
    top3_by_board[b] = candidates[:3]
    print(f"{b}: candidates={len(candidates)} top3={[f'{c[1]}({c[0]})' for c in candidates[:3]]}")

# ============ SECTION 20: Industry ============
print(f"\n=== INDUSTRY ===")
cur.execute("SELECT COUNT(*), COUNT(DISTINCT stock_id) FROM stock_industry_snapshots")
ind_counts = cur.fetchone()
print(f"industry_snapshots: {ind_counts[0]} rows, {ind_counts[1]} unique stocks")

# Check overlap with boards
cur.execute("""
    SELECT DISTINCT s.symbol FROM stock_industry_snapshots si JOIN stocks s ON s.id=si.stock_id
    WHERE si.industry IS NOT NULL AND si.industry != ''
""")
ind_stocks = set(r[0] for r in cur.fetchall())
for b in ['sh_main','sz_main','star','chinext']:
    syms = set(board_stocks[b])
    has_ind = syms & ind_stocks
    print(f"{b}: {len(syms)} stocks, {len(has_ind)} with industry ({len(has_ind)*100//max(1,len(syms))}%)")

# ============ SECTION 21: Industry sentiment ============
print(f"\n=== INDUSTRY SENTIMENT (>=10 samples) ===")
# Get industry per stock
cur.execute("""
    SELECT s.symbol, MIN(si.industry) as industry FROM stock_industry_snapshots si
    JOIN stocks s ON s.id=si.stock_id WHERE si.industry IS NOT NULL AND si.industry != ''
    GROUP BY s.symbol
""")
stock_industry = {r['symbol']: r['industry'] for r in cur.fetchall()}

# Calculate per-stock change, then aggregate by industry
ind_changes = defaultdict(list)
for sym, ind in stock_industry.items():
    if sym in price_data and price_data[sym]['close'] and price_data[sym]['close'] > 0:
        sp = stock_prev.get(sym)
        if sp and sp['close'] > 0:
            chg = (price_data[sym]['close'] / sp['close'] - 1) * 100
            ind_changes[ind].append(chg)

ind_stats = {}
for ind, chgs in ind_changes.items():
    if len(chgs) >= 10:
        chgs_sorted = sorted(chgs)
        med = chgs_sorted[len(chgs_sorted)//2]
        avg = sum(chgs)/len(chgs)
        up = sum(1 for c in chgs if c > 1e-8)
        up_ratio = up/len(chgs)
        ind_stats[ind] = {'count':len(chgs),'median':round(med,4),'avg':round(avg,4),'upRatio':round(up_ratio,4)}

# Top 8 by median change
top8 = sorted(ind_stats.items(), key=lambda x: -x[1]['median'])[:8]
print("Top 8 industries by median change:")
for i, (ind, stats) in enumerate(top8):
    print(f"  {i+1}. {ind}: median={stats['median']:.2f}% avg={stats['avg']:.2f}% upRatio={stats['upRatio']:.3f} n={stats['count']}")

# ============ SECTION 12: Four scores ============
print(f"\n=== FOUR SCORES (per board, per-stock prev) ===")
def cross_percentile(values, n_total=4):
    """Rank-based percentile among 4 boards"""
    if not values or len(values) < 2: return 50
    ranked = sorted(values)
    percentiles = {}
    for v in values:
        rank = ranked.index(v)
        pct = round(rank / (len(ranked)-1) * 100 if len(ranked) > 1 else 50)
        percentiles[v] = pct
    return percentiles

board_scores = {}
for b in ['sh_main','sz_main','star','chinext']:
    syms = [s for s in board_stocks[b] if s in price_data and price_data[s]['close'] and price_data[s]['close'] > 0]
    changes = []
    turnovers = []
    pes = []
    pbs = []
    for s in syms:
        sp = stock_prev.get(s)
        if sp and sp['close'] > 0:
            changes.append((price_data[s]['close']/sp['close']-1)*100)
        pd = price_data[s]
        if pd.get('turnover_rate') and pd['turnover_rate'] > 0: turnovers.append(pd['turnover_rate'])
        if pd.get('pe') and pd['pe'] > 0: pes.append(pd['pe'])
        if pd.get('pb') and pd['pb'] > 0: pbs.append(pd['pb'])

    up = sum(1 for c in changes if c > 1e-8)
    up_ratio = up/len(changes) if changes else 0
    med_chg = sorted(changes)[len(changes)//2] if changes else 0
    avg_chg = sum(changes)/len(changes) if changes else 0
    med_tor = sorted(turnovers)[len(turnovers)//2] if turnovers else 0
    med_pe = sorted(pes)[len(pes)//2] if pes else 0
    med_pb = sorted(pbs)[len(pbs)//2] if pbs else 0

    board_scores[b] = {
        'upRatio': round(up_ratio,4),
        'medianChangePct': round(med_chg,4),
        'equalWeightChangePct': round(avg_chg,4),
        'turnoverRateMedian': round(med_tor,4),
        'peMedian': round(med_pe,2),
        'pbMedian': round(med_pb,2),
        'sampleCount': len(changes),
    }
    print(f"{b}: upRatio={up_ratio:.3f} medChg={med_chg:.2f}% avgChg={avg_chg:.2f}% tor={med_tor:.4f} PE={med_pe:.1f} PB={med_pb:.2f} n={len(changes)}")

# Cross-sectional percentiles
for metric in ['upRatio','medianChangePct','equalWeightChangePct','turnoverRateMedian']:
    values = {b: board_scores[b][metric] for b in board_scores}
    vals_list = list(values.values())
    pcts = cross_percentile(vals_list)
    print(f"\n{metric} cross-sectional:")
    for b in board_scores:
        pct = round(pcts[values[b]])
        print(f"  {b}: {values[b]:.4f} → percentile={pct}")

# Money effect = upRatio * 100
# Activity = turnover rate percentile
# Heat = medianChangePct mapped
# Valuation pressure = PE percentile (higher PE = more pressure)
# Market temperature = 0.3*avg(heat) + 0.3*avg(moneyEffect) + 0.2*avg(activity) + 0.2*avg(100-valuationPressure)

money_effect_vals = {b: board_scores[b]['upRatio']*100 for b in board_scores}
heat_vals = {b: board_scores[b]['medianChangePct'] for b in board_scores}
activity_vals = {b: board_scores[b]['turnoverRateMedian'] for b in board_scores}
vp_vals = {b: board_scores[b]['peMedian'] for b in board_scores}

money_pcts = cross_percentile(list(money_effect_vals.values()))
heat_pcts = cross_percentile(list(heat_vals.values()))
activity_pcts = cross_percentile(list(activity_vals.values()))
vp_pcts = cross_percentile(list(vp_vals.values()))

print(f"\n=== MARKET TEMPERATURE ===")
for b in board_scores:
    me = round(money_pcts.get(money_effect_vals[b], 50))
    ht = round(heat_pcts.get(heat_vals[b], 50))
    ac = round(activity_pcts.get(activity_vals[b], 50))
    vp = round(vp_pcts.get(vp_vals[b], 50))
    temp = round(0.30*ht + 0.30*me + 0.20*ac + 0.20*(100-vp))
    label = 'hot' if temp >= 70 else 'warm' if temp >= 50 else 'cool' if temp >= 30 else 'cold'
    print(f"  {b}: moneyEffect={me} heat={ht} activity={ac} valPressure={vp} → temperature={temp} ({label})")

# Market overall
market_temp = round(sum(0.30*round(heat_pcts.get(heat_vals[b],50)) + 0.30*round(money_pcts.get(money_effect_vals[b],50)) + 0.20*round(activity_pcts.get(activity_vals[b],50)) + 0.20*(100-round(vp_pcts.get(vp_vals[b],50))) for b in board_scores) / 4)
print(f"Market temperature: {market_temp}")

# ============ RECONCILIATION ============
print(f"\n=== RECONCILIATION ===")
total_up = sum(board_changes[b]['up'] for b in board_changes)
total_down = sum(board_changes[b]['down'] for b in board_changes)
total_flat = sum(board_changes[b]['flat'] for b in board_changes)
total_nodata = sum(board_changes[b]['nodata'] for b in board_changes)
total_all = sum(board_changes[b]['total'] for b in board_changes)
print(f"Market breadth: up={total_up} down={total_down} flat={total_flat} nodata={total_nodata} total={total_all}")
for b in board_changes:
    bc = board_changes[b]
    check = bc['up'] + bc['down'] + bc['flat'] + bc['nodata']
    print(f"  {b}: {bc['up']}+{bc['down']}+{bc['flat']}+{bc['nodata']} = {check} == {bc['total']}? {'OK' if check==bc['total'] else 'FAIL'}")

# ============ SAVE RESULTS ============
print(f"\n=== SAVING RESULTS ===")

# Generate real JSON
real_json = {
    "meta": {
        "priceAsOf": price_as_of,
        "generatedAt": "2026-07-07",
        "universe": "A-share four main boards (SH main, SZ main, STAR, ChiNext)",
        "boardCount": 4,
        "stockCount": sum(len(v) for v in board_stocks.values()),
    },
    "boards": [],
    "marketBreadth": {
        "upCount": total_up, "downCount": total_down, "flatCount": total_flat,
        "noDataCount": total_nodata, "totalValid": total_all,
    },
    "marketTemperature": {"score": market_temp},
    "industrySentiment": [{"industry": ind, **stats} for ind, stats in top8],
    "dataQuality": {
        "priceCoverage": round(total_all / sum(len(v) for v in board_stocks.values()), 4),
    },
}

for b in ['sh_main','sz_main','star','chinext']:
    bs = board_scores[b]
    bc = board_changes[b]
    board_names = {'sh_main':'上证主板','sz_main':'深证主板','star':'科创板','chinext':'创业板'}
    top3 = top3_by_board.get(b, [])
    real_json["boards"].append({
        "board": b, "displayName": board_names.get(b, b),
        "stockCount": len(board_stocks[b]),
        "validPriceCount": bc['total'],
        "upCount": bc['up'], "downCount": bc['down'], "flatCount": bc['flat'],
        "medianChangePct": bs['medianChangePct'],
        "equalWeightChangePct": bs['equalWeightChangePct'],
        "upRatio": bs['upRatio'],
        "turnoverRateMedian": bs['turnoverRateMedian'],
        "peMedian": bs['peMedian'],
        "pbMedian": bs['pbMedian'],
        "priorityTop3": [{"symbol": c[1], "score": c[0], "name": c[2].get('name','')} for c in top3],
    })

with open(OUT, 'w', encoding='utf-8') as f:
    json.dump(real_json, f, ensure_ascii=False, indent=2)
print(f"Saved real sample: {OUT}")

# Save reconciliation
recon = {
    "priceAsOf": price_as_of,
    "prevCloseMethod": "per_stock_last_valid",
    "globalPrevDate": global_prev_date,
    "sameWithGlobal": same_count,
    "diffFromGlobal": diff_count,
    "onlyStockPrev": only_stock,
    "scoreFilter": {
        "cutoffDate": cutoff_10d,
        "futureScoresExcluded": future,
        "dedupMethod": "per_stock_max_id",
    },
    "peSource": "daily_prices",
    "pbSource": "daily_prices",
    "turnoverSource": "daily_prices",
    "valuationAsOf": price_as_of,
    "crossSectionalMethod": "rank_percentile_among_4",
    "crossSectionalNote": "Only 4 data points → scores are 0/33/67/100 only",
}
with open(RECON, 'w', encoding='utf-8') as f:
    json.dump(recon, f, ensure_ascii=False, indent=2)
print(f"Saved reconciliation: {RECON}")

conn.close()
print("\n=== AUDIT COMPLETE ===")
