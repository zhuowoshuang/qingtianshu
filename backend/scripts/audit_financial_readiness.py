"""财务数据能力审计"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.session import SessionLocal
from app.models.stock import Stock
from app.models.financial_metric import FinancialMetric
from sqlalchemy import func

TEST_STOCKS = ["600519", "300750", "002415", "000858", "600036"]

FIELDS = ["revenue", "revenue_yoy", "net_profit", "net_profit_yoy",
          "gross_margin", "net_margin", "roe", "debt_ratio", "eps", "book_value_per_share"]

def main():
    db = SessionLocal()
    results = []

    for code in TEST_STOCKS:
        stock = db.query(Stock).filter(Stock.symbol == code).first()
        if not stock:
            print(f"[{code}] NOT FOUND")
            results.append({"code": code, "readiness": "NOT_FOUND"})
            continue

        fins = db.query(FinancialMetric).filter(FinancialMetric.stock_id == stock.id).order_by(FinancialMetric.report_period.desc()).all()
        n = len(fins)
        latest = fins[0] if fins else None

        field_status = {}
        for f in FIELDS:
            val = getattr(latest, f, None) if latest else None
            field_status[f] = val is not None

        available = sum(1 for v in field_status.values() if v)
        total_fields = len(FIELDS)

        readiness = "FINANCIAL_NOT_READY"
        can_score = False
        missing = [f for f, v in field_status.items() if not v]

        if n >= 4 and available >= 7:
            readiness = "FINANCIAL_READY"
            can_score = True
        elif n >= 1 and available >= 4:
            readiness = "FINANCIAL_PARTIAL"
            can_score = True
        else:
            readiness = "FINANCIAL_NOT_READY"
            can_score = False

        result = {
            "code": code, "name": stock.name, "periods": n,
            "latest_period": str(latest.report_period) if latest else None,
            "available": available, "total_fields": total_fields,
            "field_status": field_status, "missing": missing,
            "readiness": readiness, "can_score": can_score,
        }
        results.append(result)
        print(f"[{readiness}] {code} {stock.name}: {n} periods, {available}/{total_fields} fields, "
              f"missing={missing[:3]}{'...' if len(missing)>3 else ''}")

    db.close()
    print(f"\n=== SUMMARY ===")
    for r in results:
        print(f"  {r['code']}: {r['readiness']} ({r.get('periods',0)} periods, {r.get('available',0)}/{r.get('total_fields',10)} fields, can_score={r.get('can_score',False)})")
    return results


if __name__ == "__main__":
    main()
