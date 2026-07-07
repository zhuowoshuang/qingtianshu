# -*- coding: utf-8 -*-
"""
腾讯港股估值快照 provider (主项目侧)
====================================
复用迁移仓 qszs-akshare-lab 中已在 8 只核心池验证过的 tencent_hk_spot 实现。
统一返回结构与 unit/availability/missing_reason 标注。

港股 raw field 映射（迁移仓已验证）：
  [1]=name [2]=code [3]=price [4]=pre_close [5]=open
  [6]=volume [30]=datetime [31]=change_amount [32]=change_pct(%)
  [33]=high [34]=low [36]=volume [37]=amount(HKD)
  [39]=pe_ratio [43]=amplitude [44]=circ_mv(亿HKD) [45]=total_mv(亿HKD)
  [46]=english_name (NOT pb!) [48]=52w_high [49]=52w_low [75]=currency(HKD)

PB 在港股腾讯接口中不可用 → missing_reason=NOT_SUPPORTED_BY_PROVIDER
"""
import os, sys, time, json
from datetime import datetime, timezone
import importlib.util

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
import requests

LAB_ROOT = r"F:\tools\2.3lainghua\qszs-ai-finance-lab\qszs-akshare-lab"
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36'


def _load_lab_tencent():
    """importlib 加载迁移仓 app/providers/tencent_kline.py（含 fetch_tencent_hk_spot）"""
    fp = os.path.join(LAB_ROOT, "app", "providers", "tencent_kline.py")
    spec = importlib.util.spec_from_file_location("lab_tencent_kline", fp)
    mod = importlib.util.module_from_spec(spec)
    # 迁移仓 tencent_kline 仅依赖 requests，无 app.config，可直接 exec
    spec.loader.exec_module(mod)
    return mod


_TX = _load_lab_tencent()
fetch_tencent_hk_spot = _TX.fetch_tencent_hk_spot


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def fetch_hk_valuation_batch(codes):
    """港股估值快照批量抓取。codes=['00700',...]。
    返回：list[dict] 含 code/name/price/pe_ratio/total_market_cap/float_market_cap/
          provider_used/source_function/fetched_at/unit_status/availability_status/missing_fields/missing_reasons
    PB 全部 NOT_SUPPORTED_BY_PROVIDER。
    """
    if not codes:
        return []
    r = fetch_tencent_hk_spot(codes)
    out = []
    got = {d['code']: d for d in (r.get('data') or [])}
    for c in codes:
        d = got.get(c)
        if d and d.get('price') and d['price'] > 0:
            missing = []
            reasons = []
            if d.get('pe_ratio') is None:
                missing.append('pe_ratio'); reasons.append('FIELD_EMPTY_OR_LOSS_MAKING')
            if d.get('total_market_cap') is None:
                missing.append('total_market_cap'); reasons.append('FIELD_EMPTY')
            if d.get('float_market_cap') is None:
                missing.append('float_market_cap'); reasons.append('FIELD_EMPTY')
            # PB 始终不可用
            missing.append('pb_ratio'); reasons.append('NOT_SUPPORTED_BY_PROVIDER')
            out.append({
                'code': c, 'name': d.get('name', ''), 'price': d.get('price'),
                'change_pct': d.get('change_pct'), 'volume': d.get('volume'),
                'amount': d.get('amount'),
                'pe_ratio': d.get('pe_ratio'), 'pb_ratio': None,
                'total_market_cap': d.get('total_market_cap'),
                'float_market_cap': d.get('float_market_cap'),
                'provider_used': 'tencent_hk_spot', 'source_function': 'tencent_hk_spot',
                'fetched_at': now_iso(), 'unit_status': 'INFERRED',
                'availability_status': 'AVAILABLE', 'missing_reason': '',
                'missing_fields': missing, 'missing_reasons': reasons,
                'valuation_source_type': 'REALTIME_SNAPSHOT', 'is_latest': 1,
            })
        else:
            out.append({
                'code': c, 'name': d.get('name', '') if d else '', 'price': None,
                'change_pct': None, 'volume': None, 'amount': None,
                'pe_ratio': None, 'pb_ratio': None, 'total_market_cap': None, 'float_market_cap': None,
                'provider_used': 'tencent_hk_spot', 'source_function': 'tencent_hk_spot',
                'fetched_at': now_iso(), 'unit_status': 'INFERRED',
                'availability_status': 'TEMPORARY_FETCH_FAILED',
                'missing_reason': 'TENCENT_HK_NO_DATA',
                'missing_fields': ['price','pe_ratio','pb_ratio','total_market_cap','float_market_cap'],
                'missing_reasons': ['TEMPORARY_FETCH_FAILED', 'NOT_SUPPORTED_BY_PROVIDER'],
                'valuation_source_type': 'FAILED', 'is_latest': 1,
            })
    return out


def probe_hk_fields(codes):
    """Phase 3 probe：输出真实 raw field 映射表 + 字段长度变化检测"""
    if not codes:
        return {}
    # 直接调迁移仓 fetch_tencent_hk_spot 拿原始 + 字段长度
    import requests as _req
    symbols = [f"hk{c}" for c in codes]
    url = f"http://qt.gtimg.cn/q={','.join(symbols)}"
    s = _req.Session(); s.trust_env = False
    r = s.get(url, headers={'Referer': 'http://finance.qq.com', 'User-Agent': UA}, timeout=12)
    r.encoding = 'gbk'
    raw_lengths = []
    samples = []
    for line in r.text.strip().split('\n'):
        if '="' not in line or '=""' in line:
            continue
        try:
            data = line.split('"')[1]
            fields = data.split('~')
            raw_lengths.append(len(fields))
            if len(samples) < 5:
                samples.append({
                    'len': len(fields),
                    'code': fields[2] if len(fields) > 2 else '',
                    'name': fields[1] if len(fields) > 1 else '',
                    'price': fields[3] if len(fields) > 3 else '',
                    'pe': fields[39] if len(fields) > 39 else '',
                    'total_mv_yi': fields[45] if len(fields) > 45 else '',
                    'circ_mv_yi': fields[44] if len(fields) > 44 else '',
                    'f46_english': fields[46] if len(fields) > 46 else '',
                    'currency': fields[75] if len(fields) > 75 else '',
                })
        except (IndexError, ValueError):
            continue
    # 同时调 fetch_hk_valuation_batch 拿标准化结果
    norm = fetch_hk_valuation_batch(codes)
    return {
        'requested': len(codes),
        'raw_field_lengths': {'min': min(raw_lengths) if raw_lengths else 0, 'max': max(raw_lengths) if raw_lengths else 0, 'distinct': sorted(set(raw_lengths))},
        'raw_samples': samples,
        'normalized_count': len(norm),
        'normalized_with_price': sum(1 for x in norm if x.get('price') and x['price'] > 0),
        'normalized_with_pe': sum(1 for x in norm if x.get('pe_ratio') is not None),
        'normalized_with_total_mv': sum(1 for x in norm if x.get('total_market_cap') is not None),
    }
