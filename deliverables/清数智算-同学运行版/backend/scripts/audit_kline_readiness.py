"""K线数据能力审计"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.session import SessionLocal
from app.models.stock import Stock
from app.models.daily_price import DailyPrice
from app.models.technical_indicator import TechnicalIndicator
from app.services.data_provider import provider_router
from sqlalchemy import func

TEST_STOCKS = ["600519", "300750", "002415", "000858", "600036"]

def main():
    db = SessionLocal()
    results = []

    for code in TEST_STOCKS:
        stock = db.query(Stock).filter(Stock.symbol == code).first()
        if not stock:
            results.append({"code": code, "readiness": "NOT_FOUND"})
            print(f"[{code}] NOT FOUND")
            continue

        prices = db.query(DailyPrice).filter(DailyPrice.stock_id == stock.id).order_by(DailyPrice.trade_date).all()
        tech = db.query(TechnicalIndicator).filter(TechnicalIndicator.stock_id == stock.id).count()
        n = len(prices)

        dates = [p.trade_date for p in prices]
        closes = [p.close for p in prices if p.close is not None]
        has_ohlc = all(p.open and p.high and p.low and p.close for p in prices[-10:]) if n >= 10 else False
        has_vol = any(p.volume and p.volume > 0 for p in prices[-10:]) if n >= 10 else False

        dupes = len(dates) - len(set(dates))
        is_sorted = dates == sorted(dates)

        readiness = "NOT_READY"
        can_do = []
        cannot_do = []

        if n >= 250 and has_ohlc:
            readiness = "READY_FULL"
            can_do = ["MA5", "MA20", "MA60", "MA120", "Bollinger20", "MACD12/26/9", "KDJ9", "RSI14", "HighLow", "1year_chart"]
        elif n >= 120 and has_ohlc:
            readiness = "READY_PARTIAL"
            can_do = ["MA5", "MA20", "MA60", "Bollinger20", "MACD12/26/9", "KDJ9", "RSI14", "HighLow", "90day_chart"]
            cannot_do = ["MA120", "1year_chart"]
        elif n >= 60 and has_ohlc:
            readiness = "READY_PARTIAL"
            can_do = ["MA5", "MA20", "MA60", "Bollinger20", "MACD12/26/9", "HighLow"]
            cannot_do = ["KDJ9", "RSI14", "MA120", "1year_chart"]
        elif n >= 20 and has_ohlc:
            readiness = "READY_PARTIAL"
            can_do = ["MA5", "MA20", "Bollinger20", "HighLow"]
            cannot_do = ["MA60", "MACD12/26/9", "KDJ9", "RSI14", "MA120", "1year_chart"]
        else:
            readiness = "NOT_READY"
            cannot_do = ["all_indicators"]

        source = prices[-1].__dict__.get("source", "unknown") if prices else "none"

        result = {
            "code": code, "name": stock.name, "n": n,
            "first": str(dates[0]) if dates else None,
            "last": str(dates[-1]) if dates else None,
            "has_ohlc": has_ohlc, "has_vol": has_vol,
            "dupes": dupes, "sorted": is_sorted,
            "tech_count": tech, "readiness": readiness,
            "can_do": can_do, "cannot_do": cannot_do, "source": source,
        }
        results.append(result)
        print(f"[{readiness}] {code} {stock.name}: {n} bars, ohlc={has_ohlc}, tech={tech}, "
              f"range={dates[0] if dates else '?'}~{dates[-1] if dates else '?'}")

    db.close()

    print(f"\n=== SUMMARY ===")
    for r in results:
        print(f"  {r['code']}: {r['readiness']} ({r.get('n',0)} bars)")
    return results


if __name__ == "__main__":
    main()
