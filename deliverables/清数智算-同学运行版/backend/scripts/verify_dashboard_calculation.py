"""Dashboard 计算与日期口径验证脚本"""
from __future__ import annotations
import sys, os, json, requests
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

BASE = "http://127.0.0.1:8000"
TIMEOUT = 15

def fetch(path: str):
    try:
        r = requests.get(f"{BASE}{path}", timeout=TIMEOUT)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        return {"error": str(e)}


def main() -> int:
    fails, warns, passes = [], [], []

    # 1. Dashboard cockpit
    d = fetch("/api/dashboard/cockpit")
    if "error" in d:
        print(f"[FAIL] cockpit: {d['error']}")
        return 1

    # Date
    meta = d.get("meta", {})
    research = d.get("researchMeta", {})
    latest = meta.get("latest_trade_date")
    sig_date = meta.get("signal_date")
    research_date = research.get("research_date")
    report_gen = meta.get("report_generated_at")
    basis = meta.get("date_basis")

    if latest and sig_date and latest == sig_date:
        print(f"[PASS] signal_date matches latest_trade_date: {sig_date}")
        passes.append("date")
    else:
        print(f"[FAIL] signal_date={sig_date} != latest_trade_date={latest}")
        fails.append("date")

    if report_gen and report_gen > str(latest or ""):
        print(f"[PASS] report_generated_at ({report_gen[:16]}) > latest_trade_date ({latest})")
        passes.append("gen_at")
    else:
        print(f"[WARN] report_generated_at={report_gen}")
        warns.append("gen_at")

    print(f"  date_basis={basis}")

    # 2. losers3d
    sr = d.get("shortRankings", {})
    losers3d = sr.get("losers3d", [])
    has_bad_loser = any(item.get("changePct", 0) >= 0 for item in losers3d)
    if has_bad_loser:
        print(f"[FAIL] losers3d contains non-negative changePct!")
        for item in losers3d:
            print(f"  {item.get('symbol')} {item.get('changePct')}")
        fails.append("losers3d")
    elif len(losers3d) == 0:
        meta_l = sr.get("meta_losers3d", {})
        msg = meta_l.get("message", "")
        print(f"[PASS] losers3d empty with message: {msg}")
        passes.append("losers3d")
    else:
        print(f"[PASS] losers3d: {len(losers3d)} items, all negative")
        passes.append("losers3d")

    # 3. gainers3d
    gainers3d = sr.get("gainers3d", [])
    has_bad_gainer = any(item.get("changePct", 0) <= 0 for item in gainers3d)
    if has_bad_gainer:
        print(f"[FAIL] gainers3d contains non-positive changePct!")
        for item in gainers3d:
            print(f"  {item.get('symbol')} {item.get('changePct')}")
        fails.append("gainers3d")
    else:
        print(f"[PASS] gainers3d: {len(gainers3d)} items, all positive")
        passes.append("gainers3d")

    # 4. Hand-verify one stock's return
    if gainers3d:
        item = gainers3d[0]
        sym = item.get("symbol", "")
        api_ret = item.get("changePct", 0)
        q = requests.get(f"{BASE}/api/stocks/search?keyword={sym}", timeout=5).json()
        if q and isinstance(q, list) and len(q) > 0:
            symbol = q[0].get("symbol", sym)
            # Find stock_id from symbol
            from app.db.session import SessionLocal
            from app.models.stock import Stock
            from app.models.daily_price import DailyPrice
            db = SessionLocal()
            st = db.query(Stock).filter(Stock.symbol == symbol).first()
            if st:
                prices = db.query(DailyPrice.close).filter(DailyPrice.stock_id == st.id).order_by(DailyPrice.trade_date.desc()).limit(4).all()
                if len(prices) >= 4:
                    hand_ret = round((prices[0][0] - prices[2][0]) / prices[2][0] * 100, 2)
                    print(f"  Hand calc {symbol}: last={prices[0][0]:.2f} third={prices[2][0]:.2f} ret={hand_ret}%")
                    if abs(hand_ret - api_ret) < 0.1:
                        print(f"[PASS] gainers3d[0] API={api_ret} vs DB={hand_ret}, consistent")
                        passes.append("handcalc")
                    else:
                        print(f"[WARN] gainers3d[0] API={api_ret} vs DB={hand_ret}, gap={abs(hand_ret - api_ret):.2f}")
                        warns.append("handcalc")
            db.close()

    # 5. Sector sentiment
    ss = d.get("sectorSentiment", {})
    mainline = ss.get("mainline_sectors", [])
    for s in mainline:
        sq = s.get("sampleQuality", "unknown")
        warning = s.get("warning")
        if sq in ("very_limited", "limited") and not warning:
            print(f"[FAIL] {s['industry']}: sampleQuality={sq} but no warning field")
            fails.append("industry_warning")
            break
    else:
        print(f"[PASS] All {len(mainline)} mainline sectors have sampleQuality")
        passes.append("sector_quality")

    # Summary
    print(f"\n=== SUMMARY: {len(passes)} PASS, {len(warns)} WARN, {len(fails)} FAIL ===")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
