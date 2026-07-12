"""
iFinD Skill 解释层客户端 — 只用于生成解释型内容，不用于行情数据
调用 iFinD MCP 服务生成个股解读、风险标签解释等

密钥读取优先级：
1. 环境变量 IFIND_AUTH_TOKEN
2. 本地 ifind-finance-data/mcp_config.json（仅开发环境）
"""
from __future__ import annotations
import json
import os
import logging
import time
from pathlib import Path
from typing import Optional

from .types import SkillExplanation

logger = logging.getLogger(__name__)

# ── 配置 ──────────────────────────────────────────

_DEFAULT_MCP_BASE_URL = "https://api-mcp.51ifind.com:8643/ds-mcp-servers"
_TIMEOUT = 15  # 秒

# 延迟读取配置
_servers_cache: Optional[dict] = None
_auth_token: Optional[str] = None
_token_loaded = False


def _get_servers() -> dict:
    """运行时读取 MCP 服务器地址"""
    global _servers_cache
    if _servers_cache is not None:
        return _servers_cache
    base = os.getenv("IFIND_MCP_BASE_URL", _DEFAULT_MCP_BASE_URL).strip()
    _servers_cache = {
        "stock": f"{base}/hexin-ifind-ds-stock-mcp",
        "news": f"{base}/hexin-ifind-ds-news-mcp",
        "index": f"{base}/hexin-ifind-ds-index-mcp",
    }
    return _servers_cache


def refresh_config():
    """强制重新读取配置"""
    global _token_loaded, _auth_token, _servers_cache
    _token_loaded = False
    _auth_token = None
    _servers_cache = None


def _get_auth_token() -> Optional[str]:
    global _auth_token, _token_loaded
    if _token_loaded:
        return _auth_token

    # 1. 环境变量
    token = os.getenv("IFIND_AUTH_TOKEN", "").strip()
    if token:
        _auth_token = token
        _token_loaded = True
        logger.info("iFinD 密钥来源: 环境变量")
        return _auth_token

    # 2. 本地 mcp_config.json（开发环境 fallback）
    for rel_path in ["ifind-finance-data/mcp_config.json", "ifind-finance-data-1.3.0/mcp_config.json"]:
        cfg_path = Path(__file__).resolve().parents[3] / rel_path
        if cfg_path.exists():
            try:
                cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
                token = cfg.get("auth_token", "").strip()
                if token and token != "your ifind-mcp key":
                    _auth_token = token
                    _token_loaded = True
                    logger.info(f"iFinD 密钥来源: {rel_path}（开发环境）")
                    return _auth_token
            except Exception as e:
                logger.warning(f"读取 {rel_path} 失败: {e}")

    _token_loaded = True
    logger.info("iFinD 密钥未配置")
    return None


def is_available() -> bool:
    """检查 iFinD Skill 是否可用"""
    return _get_auth_token() is not None


def test_connection() -> tuple[bool, str]:
    """测试 iFinD MCP 连接"""
    token = _get_auth_token()
    if not token:
        return False, "IFIND_AUTH_TOKEN 未配置"
    try:
        import requests
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": token,
        }
        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/list",
            "params": {},
        }
        resp = requests.post(_get_servers()["stock"], json=payload, headers=headers, verify=False, timeout=10)
        if resp.status_code == 200:
            return True, ""
        return False, f"HTTP {resp.status_code}"
    except Exception as e:
        return False, str(e)


def test_tools_call() -> tuple[bool, str]:
    """测试 iFinD tools/call 是否可用（轻量调用）"""
    token = _get_auth_token()
    if not token:
        return False, "IFIND_AUTH_TOKEN 未配置"
    try:
        import requests
        servers = _get_servers()
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "Authorization": token,
        }
        # 初始化 session
        init_payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "qingshu-test", "version": "1.0.0"},
            },
        }
        resp = requests.post(servers["stock"], json=init_payload, headers=headers, verify=False, timeout=10)
        if resp.status_code != 200:
            return False, f"initialize HTTP {resp.status_code}"
        session_id = resp.headers.get("Mcp-Session-Id")
        if session_id:
            headers["Mcp-Session-Id"] = session_id
        # 尝试一个轻量 tools/call（使用真实存在的工具名）
        call_payload = {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "get_stock_summary", "arguments": {"query": "600519"}},
        }
        resp = requests.post(servers["stock"], json=call_payload, headers=headers, verify=False, timeout=15)
        if resp.status_code == 200:
            return True, ""
        return False, f"HTTP {resp.status_code}"
    except Exception as e:
        return False, str(e)[:200]


# ── 缓存 ──────────────────────────────────────────

_cache: dict[str, tuple[SkillExplanation, float]] = {}
_CACHE_TTL = 3600  # 1 小时


def _cache_get(key: str) -> Optional[SkillExplanation]:
    if key in _cache:
        exp, ts = _cache[key]
        if time.time() - ts < _CACHE_TTL:
            exp.cached = True
            return exp
        del _cache[key]
    return None


def _cache_put(key: str, exp: SkillExplanation):
    _cache[key] = (exp, time.time())


# ── MCP 调用 ──────────────────────────────────────

def _call_mcp(server_type: str, tool_name: str, params: dict, timeout: int = _TIMEOUT) -> Optional[dict]:
    """调用 iFinD MCP 服务"""
    token = _get_auth_token()
    if not token:
        return None
    try:
        import requests
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "Authorization": token,
        }

        # 初始化 session
        init_payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "qingshu-backend", "version": "1.0.0"},
            },
        }
        resp = requests.post(
            _get_servers()[server_type], json=init_payload,
            headers=headers, verify=False, timeout=10,
        )
        resp.raise_for_status()
        session_id = resp.headers.get("Mcp-Session-Id")
        if session_id:
            headers["Mcp-Session-Id"] = session_id

        # 发送 initialized 通知
        requests.post(
            _get_servers()[server_type],
            json={"jsonrpc": "2.0", "method": "notifications/initialized"},
            headers=headers, verify=False, timeout=5,
        )

        # 调用工具
        call_payload = {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": params},
        }
        resp = requests.post(
            _get_servers()[server_type], json=call_payload,
            headers=headers, verify=False, timeout=timeout,
        )
        # token 失效特化：401/403 强制重读 token，下次调用重新鉴权；429 标记限流
        if resp.status_code in (401, 403):
            logger.warning(f"iFinD token 失效 (HTTP {resp.status_code})，触发 refresh_config 强制重读")
            refresh_config()
            return None
        if resp.status_code == 429:
            logger.warning(f"iFinD 配额耗尽 (HTTP 429)，稍后重试")
            return None
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, dict) and "error" in data:
            logger.warning(f"iFinD MCP 错误: {data['error']}")
            return None
        return data
    except Exception as e:
        logger.warning(f"iFinD MCP 调用失败: {e}")
        return None


def _extract_text_from_mcp_response(data: dict) -> str:
    """从 MCP 响应中提取文本内容，解析 iFinD JSON 格式"""
    if not data:
        return ""
    try:
        result = data.get("result", data)
        content = result.get("content", [])
        if isinstance(content, list):
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    raw_text = item.get("text", "")
                    # iFinD 返回的 text 是 JSON 格式，尝试解析 answer 字段
                    try:
                        inner = json.loads(raw_text)
                        answer = inner.get("data", {}).get("answer", "")
                        if answer:
                            return answer
                        # 如果没有 answer，返回 data 的摘要
                        data_field = inner.get("data", {})
                        if isinstance(data_field, dict):
                            return data_field.get("summary", data_field.get("text", raw_text[:500]))
                    except (json.JSONDecodeError, AttributeError):
                        pass
                    # 非 JSON 格式，直接返回
                    return raw_text
        return str(content)[:500]
    except Exception:
        return ""


# ── 解释型接口（只生成解释，不生成行情） ──────────────

def generate_stock_reason(code: str, name: str, stock_data: dict) -> Optional[SkillExplanation]:
    """
    生成个股研究解释
    stock_data 应包含: latestPrice, changePct, sector, pe, pb 等
    不实时调用 iFinD 获取行情，只用已有数据生成解释
    """
    cache_key = f"reason_{code}"
    cached = _cache_get(cache_key)
    if cached:
        return cached

    # 本地模板解释（不走 iFinD 网络）
    price = stock_data.get("latestPrice", 0)
    change = stock_data.get("changePct", 0)
    sector = stock_data.get("sector", "")
    pe = stock_data.get("pe")
    pb = stock_data.get("pb")

    if not price:
        return None

    direction = "上涨" if change > 0 else "下跌" if change < 0 else "持平"
    content = f"{name}({code}) 当前价格 {price:.2f}，{direction} {abs(change):.2f}%。"
    if sector:
        content += f" 所属行业：{sector}。"
    if pe and pe > 0:
        content += f" 市盈率 {pe:.1f}。"
    if pb and pb > 0:
        content += f" 市净率 {pb:.2f}。"
    content += " 以上为公开数据整理，仅供研究参考，不构成投资建议。"

    exp = SkillExplanation(
        type="reason",
        content=content,
        source="local_template",
        generatedAt=time.strftime("%Y-%m-%d %H:%M"),
    )
    _cache_put(cache_key, exp)
    return exp


def generate_ai_stock_analysis(code: str, name: str, stock_data: dict) -> Optional[SkillExplanation]:
    """
    调用 iFinD Skill 生成深度 AI 解读（异步接口，不用于页面实时加载）
    仅在用户主动请求时调用
    """
    cache_key = f"ai_analysis_{code}"
    cached = _cache_get(cache_key)
    if cached:
        return cached

    if not is_available():
        return None

    price = stock_data.get("latestPrice", 0)
    change = stock_data.get("changePct", 0)
    sector = stock_data.get("sector", "")

    query = f"{name} {code} 基本面分析 行业前景"

    data = _call_mcp("stock", "get_stock_summary", {
        "query": query,
    }, timeout=15)

    if not data:
        return None

    text = _extract_text_from_mcp_response(data)
    if not text:
        return None

    exp = SkillExplanation(
        type="ai_analysis",
        content=text,
        source="ifind_skill",
        generatedAt=time.strftime("%Y-%m-%d %H:%M"),
    )
    _cache_put(cache_key, exp)
    return exp


def generate_daily_market_summary(market_data: list[dict]) -> Optional[SkillExplanation]:
    """生成每日市场摘要（本地模板，不走 iFinD）"""
    if not market_data:
        return None

    cache_key = "daily_summary"
    cached = _cache_get(cache_key)
    if cached:
        return cached

    top3 = sorted(market_data, key=lambda x: x.get("changePct", 0), reverse=True)[:3]
    content = "今日板块表现："
    for s in top3:
        content += f"{s.get('sectorName', '')} {s.get('changePct', 0):+.2f}%；"
    content += " 以上为公开数据整理，仅供研究参考。"

    exp = SkillExplanation(
        type="summary",
        content=content,
        source="local_template",
        generatedAt=time.strftime("%Y-%m-%d %H:%M"),
    )
    _cache_put(cache_key, exp)
    return exp


def explain_risk_tags(tags: list[str]) -> Optional[SkillExplanation]:
    """解释风险标签含义"""
    if not tags:
        return None
    content = "风险标签说明：" + "；".join(tags) + "。"
    return SkillExplanation(type="risk_explanation", content=content, source="local_template")
