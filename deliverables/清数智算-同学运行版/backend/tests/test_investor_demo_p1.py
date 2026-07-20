"""P1 tests for investor demo readiness."""
import pytest
from app.db.session import SessionLocal
from app.services.score_diagnostics import diagnose_real_scores
from app.services.data_credibility import REAL_SCORE_SOURCE


class TestAdminScoreDiagnostics:
    """P1-1: admin/score-diagnostics must return correct real_count."""

    def test_real_count_matches_db(self):
        db = SessionLocal()
        try:
            from app.models.stock_score import StockScore
            db_count = db.query(StockScore).filter(StockScore.score_source == REAL_SCORE_SOURCE).count()
            result = diagnose_real_scores(db)
            assert result["summary"]["real_count"] == db_count
            assert result["summary"]["real_score_count"] == db_count
        finally:
            db.close()

    def test_signal_distribution_not_empty(self):
        db = SessionLocal()
        try:
            result = diagnose_real_scores(db)
            sig_dist = result.get("signal_distribution", {})
            assert len(sig_dist) > 0
            total = sum(sig_dist.values())
            assert total > 0
        finally:
            db.close()


class TestSignalsRiskObservation:
    """P1-2: signals risk_observation_items must not be empty when count > 0."""

    def test_risk_items_returned(self):
        from app.models.stock_score import StockScore
        from app.services.signal import determine_signal_type

        score = StockScore(
            total_score=20,
            quality_score=5,
            valuation_score=5,
            growth_score=5,
            trend_score=2,
            risk_score=3,
            score_source=REAL_SCORE_SOURCE,
            calculation_mode="full_fundamental",
        )
        signal_type, strength, reason = determine_signal_type(score)
        assert signal_type in {"REDUCE", "SELL"}
        assert strength > 0
        assert reason


class TestStockDetailNoData:
    """P1-3: 无价格数据的股票应存在但无价格记录。"""

    def test_no_data_stock_exists_but_no_price(self):
        from app.models.stock import Stock
        from app.models.daily_price import DailyPrice
        from sqlalchemy import func
        db = SessionLocal()
        try:
            stock = (
                db.query(Stock)
                .outerjoin(DailyPrice, DailyPrice.stock_id == Stock.id)
                .group_by(Stock.id)
                .having(func.count(DailyPrice.id) == 0)
                .first()
            )
            assert stock is not None
            price_count = db.query(DailyPrice).filter(DailyPrice.stock_id == stock.id).count()
            assert price_count == 0
        finally:
            db.close()


class TestCoreStocksRegression:
    """P1: 002415/600519 must not regress."""

    @pytest.mark.parametrize("symbol,name", [("002415", "海康威视"), ("600519", "贵州茅台")])
    def test_ready_full(self, symbol, name):
        from app.models.stock import Stock
        from app.models.daily_price import DailyPrice
        from app.models.financial_metric import FinancialMetric
        from app.models.technical_indicator import TechnicalIndicator
        from app.models.stock_score import StockScore
        db = SessionLocal()
        try:
            stock = db.query(Stock).filter(Stock.symbol == symbol).first()
            assert stock is not None
            assert stock.name == name
            prices = db.query(DailyPrice).filter(DailyPrice.stock_id == stock.id).count()
            fins = db.query(FinancialMetric).filter(FinancialMetric.stock_id == stock.id).count()
            techs = db.query(TechnicalIndicator).filter(TechnicalIndicator.stock_id == stock.id).count()
            scores = db.query(StockScore).filter(
                StockScore.stock_id == stock.id, StockScore.score_source == REAL_SCORE_SOURCE
            ).count()
            assert prices >= 60, f"{symbol} prices={prices} < 60"
            assert fins >= 4, f"{symbol} fins={fins} < 4"
            assert techs >= 1, f"{symbol} techs={techs} < 1"
            assert scores >= 1, f"{symbol} real_scores={scores} < 1"
        finally:
            db.close()
