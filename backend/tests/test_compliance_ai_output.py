"""合规过滤 AI 输出测试

验证 sanitize_research_text 能正确替换风险词，
以及 finalize_ai_output 会追加免责声明。
"""
import pytest

from app.services.compliance import sanitize_research_text
from app.services.ai_service import finalize_ai_output


class TestComplianceAIOutput:
    """风险词替换测试"""

    def test_buy_replaced(self):
        text = "建议买入该股票"
        result = sanitize_research_text(text)
        assert "买入" not in result
        assert "关注" in result or "研究" in result

    def test_sell_replaced(self):
        text = "卖出信号明显"
        result = sanitize_research_text(text)
        assert "卖出" not in result

    def test_target_price_replaced(self):
        text = "目标价100元"
        result = sanitize_research_text(text)
        assert "目标价" not in result

    def test_stop_loss_replaced(self):
        text = "止损价80元"
        result = sanitize_research_text(text)
        assert "止损" not in result

    def test_position_replaced(self):
        text = "建议仓位50%"
        result = sanitize_research_text(text)
        assert "建议仓位" not in result

    def test_multiple_risks(self):
        text = "买入信号，目标价100元，止损价80元，建议仓位50%"
        result = sanitize_research_text(text)
        assert "买入" not in result
        assert "目标价" not in result
        assert "止损" not in result
        assert "建议仓位" not in result


class TestAIDisclaimer:
    """免责声明测试"""

    def test_disclaimer_appended(self):
        """AI 输出应追加免责声明"""
        text = "该股票基本面良好"
        result = finalize_ai_output(text)
        assert "以上内容仅为研究观察，不构成投资建议。" in result

    def test_disclaimer_not_on_empty(self):
        """空输出不应追加免责声明"""
        assert finalize_ai_output("") == ""
        assert finalize_ai_output(None) == ""

    def test_finalize_sanitizes_risk_words(self):
        """finalize_ai_output 应同时过滤风险词并追加声明"""
        text = "建议买入，目标价100元"
        result = finalize_ai_output(text)
        assert "买入" not in result
        assert "目标价" not in result
        assert "以上内容仅为研究观察" in result
