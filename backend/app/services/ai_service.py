"""
AI 分析服务 — 基于 DeepSeek 大模型生成投资洞察
使用线程池执行同步 HTTP 调用，避免阻塞 FastAPI 事件循环
"""
import json
import logging
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

from app.services.compliance import sanitize_research_text

# 单线程池，限制并发 AI 调用数
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ai-service")

logger = logging.getLogger(__name__)

# 免责声明，追加到所有 AI 输出末尾
AI_DISCLAIMER = "\n\n以上内容仅为研究观察，不构成投资建议。"


def finalize_ai_output(text: Optional[str]) -> str:
    """合规过滤 AI 输出并追加免责声明。

    所有从大模型返回、最终展示给用户的文本都必须经过此函数：
    1. 通过 sanitize_research_text 替换风险词
    2. 追加合规免责声明
    """
    sanitized = sanitize_research_text(text)
    if not sanitized:
        return ""
    return sanitized + AI_DISCLAIMER


def _get_deepseek_config(db) -> Optional[dict]:
    """从数据库读取 DeepSeek 配置"""
    from app.models.api_config import ApiConfig
    from app.core.config import decrypt_api_key

    config = db.query(ApiConfig).filter(ApiConfig.provider == "deepseek").first()
    if not config or not config.is_enabled or not config.api_key:
        return None

    params = {"model": "deepseek-chat", "temperature": 0.7, "max_tokens": 2000}
    if config.config_json:
        try:
            params.update(json.loads(config.config_json))
        except json.JSONDecodeError:
            pass

    return {
        "api_key": decrypt_api_key(config.api_key),
        "base_url": (config.base_url or "https://api.deepseek.com").rstrip("/"),
        **params,
    }


def _call_deepseek_sync(api_key: str, base_url: str, model: str, prompt: str,
                         temperature: float = 0.7, max_tokens: int = 2000) -> Optional[str]:
    """同步调用 DeepSeek Chat API（在线程池中执行）"""
    url = f"{base_url}/chat/completions"
    payload = json.dumps({
        "model": model,
        "messages": [
            {"role": "system", "content": "你是清数智算的A股研究辅助助手。只整理给定事实、数据边界、风险和待验证问题；不得补写新闻或财务事实，不得给出买卖、加减仓、目标价、止损价、仓位或收益承诺。请使用专业但易懂的中文和Markdown。"},
            {"role": "user", "content": prompt},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }).encode("utf-8")

    req = urllib.request.Request(url, data=payload, headers={
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            result = json.loads(resp.read().decode("utf-8"))
            message = result["choices"][0]["message"]
            content = message.get("content") or message.get("reasoning_content") or ""
            return content
    except Exception as e:
        logger.warning(f"DeepSeek API 调用失败: {e}")
        return None


def _call_deepseek(api_key: str, base_url: str, model: str, prompt: str,
                    temperature: float = 0.7, max_tokens: int = 2000) -> Optional[str]:
    """调用 DeepSeek Chat API（通过线程池避免阻塞事件循环）"""
    future = _executor.submit(
        _call_deepseek_sync, api_key, base_url, model, prompt, temperature, max_tokens
    )
    try:
        return future.result(timeout=35)  # 比 HTTP 超时多 5 秒
    except Exception as e:
        logger.warning(f"DeepSeek 线程池调用失败: {e}")
        return None


def generate_ai_market_insight(db, market_data: dict) -> str:
    """生成 AI 市场洞察（用于每日报告）"""
    cfg = _get_deepseek_config(db)
    if not cfg:
        return ""

    prompt = f"""请基于以下市场数据，给出专业的投资洞察分析（300-500字）：

## 市场状态
- 市场情绪标签：{market_data.get('market_status', '未知')}
- 高关注研究样本：{market_data.get('buy_add', 0)} 个
- 风险升高研究样本：{market_data.get('reduce_sell', 0)} 个

## 高关注研究样本
{json.dumps(market_data.get('top_buys', []), ensure_ascii=False, indent=2)}

## 风险预警
{json.dumps(market_data.get('risk_items', []), ensure_ascii=False, indent=2)}

请从以下角度分析：
1. **市场情绪判断**：当前市场处于什么阶段
2. **研究线索与风险**：哪些板块或个股值得继续核验，哪些数据仍缺失
3. **数据边界**：哪些结论当前不能成立
4. **关键观察点**：接下来需要验证什么"""

    result = _call_deepseek(cfg["api_key"], cfg["base_url"], cfg["model"], prompt, cfg["temperature"], cfg["max_tokens"])
    return finalize_ai_output(result)


def generate_ai_stock_analysis(db, stock_data: dict) -> str:
    """生成 AI 个股分析（用于个股报告）"""
    cfg = _get_deepseek_config(db)
    if not cfg:
        return ""

    prompt = f"""请基于以下个股数据，给出深度投资分析（400-600字）：

## 基本信息
- 股票：{stock_data.get('name', '')}（{stock_data.get('symbol', '')}）
- 市场：{stock_data.get('market', '')} | 行业：{stock_data.get('industry', '')}

## 五维评分
- 总分：{stock_data.get('total_score', 0)}/100 | 评级：{stock_data.get('rating', '')}
- 质量：{stock_data.get('quality_score', 0)}/30 | 估值：{stock_data.get('valuation_score', 0)}/20
- 成长：{stock_data.get('growth_score', 0)}/20 | 趋势：{stock_data.get('trend_score', 0)}/20
- 风险：{stock_data.get('risk_score', 0)}/10

## 行情数据
- 收盘价：{stock_data.get('close', 'N/A')} | PE：{stock_data.get('pe', 'N/A')} | PB：{stock_data.get('pb', 'N/A')}
- 市值：{stock_data.get('market_cap', 'N/A')}亿 | 股息率：{stock_data.get('dividend_yield', 'N/A')}%

## 技术指标
- RSI14：{stock_data.get('rsi14', 'N/A')} | MACD：{stock_data.get('macd', 'N/A')}
- MA20：{stock_data.get('ma20', 'N/A')} | MA60：{stock_data.get('ma60', 'N/A')}

## 研究状态
- 类型：{stock_data.get('signal_type', 'N/A')} | 强度：{stock_data.get('signal_strength', 'N/A')}

## 财务摘要
{json.dumps(stock_data.get('financials', []), ensure_ascii=False, indent=2)}

请从以下角度分析：
1. **核心优势与风险**：这家公司最大的看点和隐患是什么
2. **估值数据边界**：当前估值数据能支持哪些研究判断
3. **量价结构**：趋势、波动和关键观察条件是什么
4. **待验证事项**：继续研究前需要核验哪些事实"""

    result = _call_deepseek(cfg["api_key"], cfg["base_url"], cfg["model"], prompt, cfg["temperature"], cfg["max_tokens"])
    return finalize_ai_output(result)


def generate_ai_style_insight(db, style_data: dict) -> str:
    """生成 AI 风格策略洞察（用于风格报告）"""
    cfg = _get_deepseek_config(db)
    if not cfg:
        return ""

    prompt = f"""请基于以下{style_data.get('style_name', '')}投资策略数据，给出专业分析（300-500字）：

## 策略概况
- 风格：{style_data.get('style_name', '')} — {style_data.get('style_desc', '')}
- 精选标的：{style_data.get('pick_count', 0)} 只
- 行业分布：{json.dumps(style_data.get('industry_dist', {}), ensure_ascii=False)}

## Top 标的
{json.dumps(style_data.get('top_picks', [])[:5], ensure_ascii=False, indent=2)}

请分析：
1. **策略适配性**：当前市场环境是否适合该策略
2. **标的选择评价**：选出的标的质量如何
3. **风险提示**：该策略在当前环境下的主要风险
4. **验证建议**：后续需要积累哪些真实样本"""

    result = _call_deepseek(cfg["api_key"], cfg["base_url"], cfg["model"], prompt, cfg["temperature"], cfg["max_tokens"])
    return finalize_ai_output(result)
