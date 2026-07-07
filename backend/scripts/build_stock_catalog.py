"""
全市场股票目录构建脚本
生成一份完整的股票目录，包含代码、名称、行业、板块、标签等信息
输出 JSON 文件供快速查询
"""
import json
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

DB_PATH = Path(__file__).resolve().parent.parent / "stock_agent.db"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "data_catalog"


def build_catalog():
    db = sqlite3.connect(str(DB_PATH))
    db.row_factory = sqlite3.Row
    c = db.cursor()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # 1. 获取所有股票基础信息
    c.execute("""
        SELECT s.id, s.symbol, s.name, s.market, s.exchange, s.industry,
               si.industry as bs_industry, si.industry_code
        FROM stocks s
        LEFT JOIN stock_industry_snapshots si ON s.symbol = si.symbol AND si.provider = 'baostock'
        ORDER BY s.symbol
    """)
    stocks = c.fetchall()

    # 2. 获取最新行情
    c.execute("""
        SELECT dp.stock_id, dp.close, dp.pe, dp.pb, dp.trade_date
        FROM daily_prices dp
        INNER JOIN (
            SELECT stock_id, max(trade_date) as max_date
            FROM daily_prices
            GROUP BY stock_id
        ) latest ON dp.stock_id = latest.stock_id AND dp.trade_date = latest.max_date
    """)
    price_map = {}
    for r in c.fetchall():
        price_map[r['stock_id']] = {
            'close': r['close'],
            'pe': r['pe'],
            'pb': r['pb'],
            'trade_date': str(r['trade_date']),
        }

    # 3. 获取最新财务数据
    c.execute("""
        SELECT fm.stock_id, fm.roe, fm.eps, fm.gross_margin, fm.net_margin,
               fm.debt_ratio, fm.net_profit_yoy, fm.report_period
        FROM financial_metrics fm
        INNER JOIN (
            SELECT stock_id, max(report_period) as max_period
            FROM financial_metrics
            GROUP BY stock_id
        ) latest ON fm.stock_id = latest.stock_id AND fm.report_period = latest.max_period
    """)
    fin_map = {}
    for r in c.fetchall():
        fin_map[r['stock_id']] = {
            'roe': r['roe'],
            'eps': r['eps'],
            'gross_margin': r['gross_margin'],
            'net_margin': r['net_margin'],
            'debt_ratio': r['debt_ratio'],
            'net_profit_yoy': r['net_profit_yoy'],
            'report_period': r['report_period'],
        }

    # 4. 获取估值快照
    c.execute("""
        SELECT symbol, pe_ttm, pb_mrq, close, trade_date
        FROM valuation_snapshots
        WHERE provider = 'baostock'
    """)
    val_map = {}
    for r in c.fetchall():
        val_map[r['symbol']] = {
            'pe_ttm': r['pe_ttm'],
            'pb_mrq': r['pb_mrq'],
            'close': r['close'],
            'trade_date': r['trade_date'],
        }

    # 5. 获取概念映射
    concept_file = Path(__file__).resolve().parent.parent / "app" / "services" / "data_provider" / "concept_mapping.json"
    concept_map = {}
    if concept_file.exists():
        concept_map = json.loads(concept_file.read_text(encoding="utf-8"))

    # 6. 构建目录
    catalog = []
    stats = {
        'total': 0,
        'a_share': 0,
        'hk': 0,
        'with_industry': 0,
        'with_price': 0,
        'with_pe': 0,
        'with_financial': 0,
        'with_concepts': 0,
    }

    for stock in stocks:
        symbol = stock['symbol']
        market = stock['market']
        industry = stock['bs_industry'] or stock['industry'] or ''

        # 行情
        price = price_map.get(stock['id'], {})
        val = val_map.get(symbol, {})
        fin = fin_map.get(stock['id'], {})
        concepts = concept_map.get(symbol, {}).get('concepts', [])

        # 生成标签
        tags = []
        if industry:
            tags.append(industry[:6])
        if concepts:
            tags.extend(concepts[:2])
        if fin.get('roe') and fin['roe'] > 15:
            tags.append('高ROE')
        if val.get('pe_ttm') and val['pe_ttm'] < 15:
            tags.append('低估值')
        if price.get('pe') and price['pe'] < 15:
            tags.append('低PE')

        entry = {
            'symbol': symbol,
            'name': stock['name'] or '',
            'market': market,
            'exchange': stock['exchange'] or '',
            'industry': industry,
            'concepts': concepts,
            'tags': tags[:5],
            'latest_price': price.get('close') or val.get('close'),
            'pe': price.get('pe') or val.get('pe_ttm'),
            'pb': price.get('pb') or val.get('pb_mrq'),
            'roe': fin.get('roe'),
            'eps': fin.get('eps'),
            'gross_margin': fin.get('gross_margin'),
            'net_margin': fin.get('net_margin'),
            'net_profit_yoy': fin.get('net_profit_yoy'),
            'data_quality': {
                'has_industry': bool(industry),
                'has_price': bool(price.get('close')),
                'has_pe': bool(price.get('pe') or val.get('pe_ttm')),
                'has_financial': bool(fin.get('roe')),
                'has_concepts': bool(concepts),
            },
        }
        catalog.append(entry)

        # 统计
        stats['total'] += 1
        if market == 'A_SHARE':
            stats['a_share'] += 1
        elif market == 'HK':
            stats['hk'] += 1
        if industry:
            stats['with_industry'] += 1
        if price.get('close'):
            stats['with_price'] += 1
        if price.get('pe') or val.get('pe_ttm'):
            stats['with_pe'] += 1
        if fin.get('roe'):
            stats['with_financial'] += 1
        if concepts:
            stats['with_concepts'] += 1

    # 7. 输出文件
    today = date.today().isoformat()

    # 完整目录
    full_path = OUTPUT_DIR / f"stock_catalog_{today}.json"
    full_path.write_text(json.dumps({
        'metadata': {
            'generated_at': datetime.now().isoformat(),
            'total_stocks': len(catalog),
            'stats': stats,
        },
        'stocks': catalog,
    }, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f"Full catalog: {full_path} ({len(catalog)} stocks)")

    # 按行业分组
    industry_groups = {}
    for s in catalog:
        ind = s['industry'] or '未分类'
        if ind not in industry_groups:
            industry_groups[ind] = []
        industry_groups[ind].append(s['symbol'])

    industry_path = OUTPUT_DIR / f"industry_groups_{today}.json"
    industry_path.write_text(json.dumps(industry_groups, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f"Industry groups: {industry_path} ({len(industry_groups)} industries)")

    # 核心股票目录（有完整数据的）
    core = [s for s in catalog if s['data_quality']['has_industry'] and s['data_quality']['has_price']]
    core_path = OUTPUT_DIR / f"core_catalog_{today}.json"
    core_path.write_text(json.dumps({
        'metadata': {
            'generated_at': datetime.now().isoformat(),
            'total': len(core),
            'filter': 'has_industry AND has_price',
        },
        'stocks': core,
    }, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f"Core catalog: {core_path} ({len(core)} stocks)")

    # 统计报告
    print(f"\n=== 目录统计 ===")
    for k, v in stats.items():
        print(f"  {k}: {v}")

    db.close()


if __name__ == "__main__":
    build_catalog()
