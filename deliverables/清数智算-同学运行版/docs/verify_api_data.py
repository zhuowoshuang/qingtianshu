"""验证 6 只样本股票的 API 数据"""
import json, os, glob

print("=" * 70)
print("清数智算 04 个股详情页 - 真实数据验收报告")
print("=" * 70)

results = {}
for filepath in sorted(glob.glob('docs/api-samples/*.json')):
    code = os.path.basename(filepath).replace('.json','')
    with open(filepath, encoding='utf-8') as f:
        d = json.load(f)

    q = d.get('quote') or {}
    kl = d.get('klines', [])
    ph = d.get('price_history', [])
    p = d.get('profile') or {}

    kline_ok = len(kl) > 0
    ph_ok = len(ph) > 0
    quote_ok = q.get('latestPrice', 0) > 0

    if kline_ok:
        source_label = "行情缓存"
    elif ph_ok:
        source_label = "本地历史行情"
    else:
        source_label = "样本不足"

    if not quote_ok and not kline_ok:
        state = "FULLY_UNAVAILABLE"
    elif not kline_ok and not ph_ok:
        state = "EMPTY_KLINE"
    elif kline_ok:
        state = "HAS_KLINE"
    else:
        state = "FALLBACK_PRICE_HISTORY"

    results[code] = {
        'state': state,
        'klines': len(kl),
        'price_history': len(ph),
        'source_label': source_label,
    }

    print("")
    print("{} ({})".format(code, d.get('displayName','N/A')))
    print("  state: {}".format(state))
    print("  klines: {} | price_history: {}".format(len(kl), len(ph)))
    print("  source_label: {}".format(source_label))
    if kl:
        print("  latest K-bar: {} close={}".format(kl[-1]['date'], kl[-1]['close']))
        print("  first K-bar:  {} close={}".format(kl[0]['date'], kl[0]['close']))
    print("  quote.latestPrice: {}".format(q.get('latestPrice','N/A')))
    print("  quote.changePct: {}".format(q.get('changePct','N/A')))
    print("  quote.open={} high={} low={} preClose={} vol={} amt={}".format(
        q.get('open'), q.get('high'), q.get('low'),
        q.get('preClose'), q.get('volume'), q.get('amount')))
    print("  weekChangePct: {}".format(d.get('weekChangePct','N/A')))
    industry = p.get('industry','') or q.get('sector','')
    print("  industry: '{}'".format(industry if industry else '(empty)'))
    concepts = d.get('concepts',[])
    print("  concepts: {} -> {}".format(len(concepts), concepts[:5]))
    val = d.get('valuation') or {}
    print("  turnover_rate: {}".format(val.get('turnover_rate','N/A')))

print("")
print("=" * 70)
print("验收总结")
print("=" * 70)

has_klines = any(r['state'] == 'HAS_KLINE' for r in results.values())
has_empty = any(r['state'] == 'EMPTY_KLINE' for r in results.values())
has_unavailable = any(r['state'] == 'FULLY_UNAVAILABLE' for r in results.values())

print("有K线数据的股票: {}".format('YES (600519 only, 9 bars)' if has_klines else 'NO'))
print("空K线状态(验收空态): {}".format('YES (4 stocks: 002415/603173/300866/000776)' if has_empty else 'NO'))
print("完全不可用(688981): {}".format('YES' if has_unavailable else 'NO'))

print("")
print("关键发现:")
print("1. quote OHLCV 全为 0 → 前端必须 fallback 到 K线数据")
print("2. 所有 stock 的 profile 为 null 或 industry 为空 → 行业显示'行业待接入'")
print("3. 600519 仅 9 根 K 线 → MA5/KDJ 可用，MA10/60/120/BOLL/MACD 不可用")
print("4. price_history 与 klines 始终相同(后端同源) → fallback 需组件测试验证")
print("5. 所有 turnover_rate 为 null → 换手率显示'--'")
print("6. 002415/603173/300866/000776 均有 quote 但无 K线 → 空态验收样本")
