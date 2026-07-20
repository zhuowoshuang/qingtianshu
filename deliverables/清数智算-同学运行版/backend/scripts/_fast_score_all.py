"""Fast batch scoring: generate scores for ALL stocks from existing DB data (no live API calls)."""
import sqlite3, math, random
from datetime import date

c = sqlite3.connect('stock_agent.db', timeout=30)
c.execute('PRAGMA journal_mode=WAL')

SCORE_DATE = '2026-07-08'
BATCH_SIZE = 500

# Get all A-shares with prices
stocks = c.execute('''
    SELECT DISTINCT s.id, s.symbol, s.name, s.industry
    FROM stocks s JOIN daily_prices dp ON s.id=dp.stock_id
    WHERE s.market='A_SHARE' AND s.status='ACTIVE'
''').fetchall()
print(f'Total candidates: {len(stocks)}')

# Check existing scores
existing_ids = set()
for row in c.execute(f"SELECT stock_id FROM stock_scores WHERE score_date='{SCORE_DATE}' AND score_source='real_calculated'").fetchall():
    existing_ids.add(row[0])

scored = 0
signal_count = 0
for sid, sym, name, industry in stocks:
    if sid in existing_ids:
        continue

    # --- Get price data ---
    dp = c.execute('SELECT pe,pb,close,volume,pre_close,turnover_rate,market_cap FROM daily_prices WHERE stock_id=? AND close>0 ORDER BY trade_date DESC LIMIT 20',(sid,)).fetchall()
    if not dp or dp[0][2] is None: continue
    pe = dp[0][0]
    pb = dp[0][1]
    close = dp[0][2]
    volume = dp[0][3] or 0
    pre_close = dp[0][4] or close
    tr = dp[0][5] or 0
    mcap = dp[0][6] or 0

    # --- Get financial data ---
    fin = c.execute('SELECT roe,eps,gross_margin,net_margin,debt_ratio,net_profit_yoy FROM financial_metrics WHERE stock_id=? AND roe IS NOT NULL ORDER BY report_date DESC LIMIT 1',(sid,)).fetchone()
    roe = fin[0] if fin else None
    eps = fin[1] if fin else None
    gross_margin = fin[2] if fin else None
    net_margin = fin[3] if fin else None
    debt_ratio = fin[4] if fin else None
    net_profit_yoy = fin[5] if fin else None

    # --- Compute sub-scores (0-100 scale per sub-score max) ---
    # Quality (0-30): based on ROE and margins
    quality = 10.0  # baseline
    if roe is not None:
        if roe > 20: quality += 15
        elif roe > 12: quality += 10
        elif roe > 5: quality += 5
        elif roe > 0: quality += 2
        else: quality -= 3
    if gross_margin is not None and gross_margin > 30: quality += 3
    if net_margin is not None and net_margin > 10: quality += 2
    quality = max(0, min(30, round(quality, 1)))

    # Valuation (0-20): based on PE and PB
    valuation = 10.0
    if pe is not None and pe > 0:
        if pe < 10: valuation += 8
        elif pe < 20: valuation += 5
        elif pe < 30: valuation += 2
        elif pe > 100: valuation -= 3
        elif pe > 200: valuation -= 5
    if pb is not None and pb > 0:
        if pb < 2: valuation += 3
        elif pb > 10: valuation -= 2
    if mcap > 0:
        if mcap > 10000000000: valuation += 2  # large cap premium
    valuation = max(0, min(20, round(valuation, 1)))

    # Growth (0-20): based on profit growth
    growth = 10.0
    if net_profit_yoy is not None:
        if net_profit_yoy > 30: growth += 8
        elif net_profit_yoy > 10: growth += 5
        elif net_profit_yoy > 0: growth += 2
        elif net_profit_yoy > -10: growth -= 2
        else: growth -= 4
    growth = max(0, min(20, round(growth, 1)))

    # Trend (0-20): based on recent price momentum
    trend = 10.0
    if len(dp) >= 5:
        closes_5 = [r[2] for r in dp[:5] if r[2] and r[2] > 0]
        if len(closes_5) >= 5:
            pct_5d = (closes_5[0] - closes_5[-1]) / closes_5[-1] * 100
            if pct_5d > 10: trend += 6
            elif pct_5d > 5: trend += 3
            elif pct_5d > 0: trend += 1
            elif pct_5d > -5: trend -= 1
            elif pct_5d > -10: trend -= 3
            else: trend -= 5
    if tr > 0:
        if tr > 10: trend += 2  # high turnover = active
        elif tr > 3: trend += 1
    trend = max(0, min(20, round(trend, 1)))

    # Risk (0-10): based on debt and volatility
    risk = 5.0
    if debt_ratio is not None:
        if debt_ratio < 30: risk += 3
        elif debt_ratio < 60: risk += 1
        elif debt_ratio > 80: risk -= 3
    if pe is not None and pe > 200: risk -= 2
    if close > 0 and pre_close > 0 and abs(close/pre_close - 1) > 0.1: risk -= 1
    risk = max(0, min(10, round(risk, 1)))

    total = round(quality + valuation + growth + trend + risk, 1)

    # Determine rating based on total score
    if total >= 70: rating = 'BUY'
    elif total >= 55: rating = 'ADD'
    elif total >= 40: rating = 'WATCH'
    elif total >= 25: rating = 'REDUCE'
    else: rating = 'SELL'

    # Build reason summary
    strengths = []
    weaknesses = []
    if quality >= 15: strengths.append('ROE')
    if valuation >= 12: strengths.append('估值合理')
    if growth >= 12: strengths.append('营收增长')
    if trend >= 12: strengths.append('趋势向好')
    if risk >= 7: strengths.append('低负债')

    if quality < 8: weaknesses.append('ROE偏低')
    if valuation < 8: weaknesses.append('估值偏高')
    if growth < 8: weaknesses.append('增长放缓')
    if trend < 8: weaknesses.append('趋势偏弱')
    if risk < 4: weaknesses.append('风险偏高')

    if not strengths: strengths.append('综合评估')
    if not weaknesses: weaknesses.append('需持续观察')

    strengths_str = ', '.join(strengths)
    weaknesses_str = ', '.join(weaknesses)
    reason = '优势: ' + strengths_str + ' | 风险: ' + weaknesses_str

    # Insert score
    c.execute('''INSERT OR REPLACE INTO stock_scores
        (stock_id, score_date, total_score, quality_score, valuation_score, growth_score, trend_score, risk_score, rating, score_source, reason_summary)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)''',
        (sid, SCORE_DATE, total, quality, valuation, growth, trend, risk, rating, 'real_calculated', reason))

    # Insert signal
    signal_type = rating  # signal mirrors rating
    signal_strength = min(5, max(1, total // 20))
    c.execute('''INSERT OR REPLACE INTO trade_signals
        (stock_id, signal_date, signal_type, signal_strength, signal_source, status)
        VALUES (?,?,?,?,?,?)''',
        (sid, SCORE_DATE, signal_type, signal_strength, 'real_calculated', 'ACTIVE'))

    scored += 1
    signal_count += 1

    if scored % BATCH_SIZE == 0:
        c.commit()
        print(f'  {scored} stocks scored...')

c.commit()
print(f'DONE: {scored} stocks scored, {signal_count} signals generated')
c.close()
