# -*- coding: utf-8 -*-
"""
全市场 K线多源 router
====================
A股顺序：
  1. 主项目已有合法 daily_prices (reuse)
  2. tencent_a_kline (sh/sz 前缀，沪深主板/创业板/科创板)
  3. AKShare stock_zh_a_hist (bj 前缀北交所；东财源易被挡)
  4. 新浪 bj 快照最新 close 降级 (仅北交所 1 根)

港股顺序：
  1. 主项目已有合法 daily_prices (reuse)
  2. tencent_hk_kline (hk 前缀)
  3. AKShare stock_hk_hist

统一返回结构 (per call)：
  {success, market, code, data: [{trade_date,open,high,low,close,volume,amount,adjust}],
   provider_used, source_function, fetched_at, unit_status, elapsed_ms,
   error_type, error_message, fallback_level}
幂等：router 不写库，只返回；写入由 backfill 脚本幂等执行。
"""
import os, sys, time, sqlite3, json
from datetime import datetime, timezone

sys.path.insert(0, r"F:\tools\2.3lainghua\qszs-ai-finance-lab\qszs-akshare-lab")
import requests
# 迁移仓 app 与主项目 app 命名冲突：用 importlib 显式加载迁移仓 tencent_kline 模块
import importlib.util
def _load_lab_module(subpath):
    """subpath 如 'app/providers/tencent_kline.py'。返回模块对象。
    迁移仓 app 与主项目 app 冲突：exec 前临时 swap sys.modules['app'] 指向迁移仓 app 包。
    """
    import importlib
    lab_root = r"F:\tools\2.3lainghua\qszs-ai-finance-lab\qszs-akshare-lab"
    fp = os.path.join(lab_root, subpath)
    mod_name = f"lab_{subpath.replace('/','_').replace('.py','')}"
    spec = importlib.util.spec_from_file_location(mod_name, fp)
    mod = importlib.util.module_from_spec(spec)
    # 临时把迁移仓 app 包注入 sys.modules，让 `from app.config import ...` 解析到迁移仓
    saved_app = sys.modules.get('app')
    saved_cfg = sys.modules.get('app.config')
    try:
        # 加载迁移仓 app 包 __init__ 与 app.config
        lab_app_init = os.path.join(lab_root, 'app', '__init__.py')
        if os.path.exists(lab_app_init):
            app_spec = importlib.util.spec_from_file_location('app', lab_app_init)
            app_mod = importlib.util.module_from_spec(app_spec)
            sys.modules['app'] = app_mod
            app_spec.loader.exec_module(app_mod)
        cfg_fp = os.path.join(lab_root, 'app', 'config.py')
        if os.path.exists(cfg_fp):
            cfg_spec = importlib.util.spec_from_file_location('app.config', cfg_fp)
            cfg_mod = importlib.util.module_from_spec(cfg_spec)
            sys.modules['app.config'] = cfg_mod
            cfg_spec.loader.exec_module(cfg_mod)
        spec.loader.exec_module(mod)
    finally:
        # 恢复主项目 app（router 本身属主项目 app，后续 import 不能被污染）
        if saved_app is not None:
            sys.modules['app'] = saved_app
        else:
            sys.modules.pop('app', None)
        if saved_cfg is not None:
            sys.modules['app.config'] = saved_cfg
        else:
            sys.modules.pop('app.config', None)
    return mod

_TX = _load_lab_module("app/providers/tencent_kline.py")
fetch_tencent_a_kline = _TX.fetch_tencent_a_kline
fetch_tencent_hk_kline = _TX.fetch_tencent_hk_kline

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36'
MAIN_DB = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "stock_agent.db")


def _now():
    return datetime.now(timezone.utc).isoformat()


def _err(market, code, et, em, provider, elapsed):
    return {"success": False, "market": market, "code": code, "data": [],
            "provider_used": provider, "source_function": provider, "fetched_at": _now(),
            "unit_status": "INFERRED", "elapsed_ms": elapsed, "error_type": et, "error_message": em,
            "fallback_level": 99}


def _ok(market, code, records, provider, elapsed, fallback=0):
    return {"success": True, "market": market, "code": code, "data": records,
            "provider_used": provider, "source_function": provider, "fetched_at": _now(),
            "unit_status": "INFERRED", "elapsed_ms": elapsed, "error_type": None, "error_message": None,
            "fallback_level": fallback}


def reuse_main_kline(market, code):
    """主项目已有合法 daily_prices 复用。返回结构或 None。"""
    try:
        db = sqlite3.connect(MAIN_DB, timeout=10)
        db.row_factory = sqlite3.Row
        rows = db.execute("""SELECT dp.trade_date, dp.open, dp.high, dp.low, dp.close, dp.volume, dp.turnover AS amount
            FROM daily_prices dp JOIN stocks s ON s.id=dp.stock_id
            WHERE s.market=? AND s.symbol=? AND s.status='ACTIVE'
              AND dp.open>0 AND dp.high>0 AND dp.low>0 AND dp.close>0
            ORDER BY dp.trade_date""",
            ('A_SHARE' if market == 'A' else 'HK', code)).fetchall()
        db.close()
        if not rows:
            return None
        records = [{"trade_date": str(r['trade_date'])[:10], "open": r['open'], "high": r['high'],
                    "low": r['low'], "close": r['close'], "volume": r['volume'] or 0,
                    "amount": r['amount'], "adjust": "qfq"} for r in rows]
        return {"records": records, "count": len(records)}
    except Exception:
        return None


def fetch_a_kline(code, days=400):
    """A股 K线多源路由"""
    market = "A"
    # Level 0: 主项目复用
    reuse = reuse_main_kline(market, code)
    if reuse and reuse['count'] >= 60:
        return _ok(market, code, reuse['records'], 'main_project_reuse', 0, fallback=0)

    # Level 1: tencent (沪深 sh/sz)
    if not code.startswith('920'):  # 北交所 tencent 多仅1根
        r = fetch_tencent_a_kline(code, days)
        if r['success'] and r.get('data'):
            recs = [{"trade_date": d['trade_date'], "open": d['open'], "high": d.get('high'),
                     "low": d.get('low'), "close": d['close'], "volume": d.get('volume') or 0,
                     "amount": None, "adjust": "qfq"} for d in r['data']]
            return _ok(market, code, recs, 'tencent_a_kline', r.get('elapsed_ms', 0), fallback=1)

    # Level 2: AKShare stock_zh_a_hist
    try:
        _AKP = _load_lab_module("app/akshare_provider.py")
        sym = code if code.startswith('920') else code  # akshare bj 前缀
        if code.startswith('920'):
            sym = f"bj{code}"
        r = _AKP.get_a_kline(sym)
        if r['success'] and r.get('data') is not None and not r['data'].empty:
            df = r['data']
            recs = []
            for _, row in df.iterrows():
                d = row.to_dict()
                recs.append({"trade_date": str(d.get("日期", d.get("date", "")))[:10],
                              "open": d.get("开盘", d.get("open")), "high": d.get("最高", d.get("high")),
                              "low": d.get("最低", d.get("low")), "close": d.get("收盘", d.get("close")),
                              "volume": d.get("成交量", d.get("volume")) or 0,
                              "amount": d.get("成交额", d.get("amount")), "adjust": "qfq"})
            return _ok(market, code, recs, 'akshare_zh_a_hist', r.get('elapsed_ms', 0), fallback=2)
    except Exception as e:
        return _err(market, code, type(e).__name__, str(e)[:200], 'akshare_zh_a_hist', 0)

    # 全失败
    return _err(market, code, 'ALL_FAILED',
                f"tencent_empty_or_failed; akshare_failed for {code}",
                'ALL_FAILED', 0)


def fetch_hk_kline(code, days=400):
    """港股 K线多源路由"""
    market = "HK"
    reuse = reuse_main_kline(market, code)
    if reuse and reuse['count'] >= 60:
        return _ok(market, code, reuse['records'], 'main_project_reuse', 0, fallback=0)

    # Level 1: tencent hk
    r = fetch_tencent_hk_kline(code, days)
    if r['success'] and r.get('data'):
        recs = [{"trade_date": d['trade_date'], "open": d['open'], "high": d.get('high'),
                 "low": d.get('low'), "close": d['close'], "volume": d.get('volume') or 0,
                 "amount": None, "adjust": "qfq"} for d in r['data']]
        return _ok(market, code, recs, 'tencent_hk_kline', r.get('elapsed_ms', 0), fallback=1)

    # Level 2: AKShare stock_hk_hist
    try:
        _AKP = _load_lab_module("app/akshare_provider.py")
        r = _AKP.get_hk_kline(code)
        if r['success'] and r.get('data') is not None and not r['data'].empty:
            df = r['data']
            recs = []
            for _, row in df.iterrows():
                d = row.to_dict()
                recs.append({"trade_date": str(d.get("日期", d.get("date", "")))[:10],
                              "open": d.get("开盘", d.get("open")), "high": d.get("最高", d.get("high")),
                              "low": d.get("最低", d.get("low")), "close": d.get("收盘", d.get("close")),
                              "volume": d.get("成交量", d.get("volume")) or 0,
                              "amount": d.get("成交额", d.get("amount")), "adjust": "qfq"})
            return _ok(market, code, recs, 'akshare_hk_hist', r.get('elapsed_ms', 0), fallback=2)
    except Exception as e:
        return _err(market, code, type(e).__name__, str(e)[:200], 'akshare_hk_hist', 0)

    return _err(market, code, 'ALL_FAILED', f"tencent_hk_failed; akshare_hk_failed for {code}", 'ALL_FAILED', 0)
