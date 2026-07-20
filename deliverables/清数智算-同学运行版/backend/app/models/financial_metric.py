from sqlalchemy import Column, Integer, String, Date, Float, ForeignKey, DateTime, func, Index
from app.db.base import Base


class FinancialMetric(Base):
    """财务指标表"""
    __tablename__ = "financial_metrics"

    id = Column(Integer, primary_key=True, autoincrement=True)
    stock_id = Column(Integer, ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False, index=True)
    report_period = Column(String(10), nullable=False, comment="兼容报告期标识: 2024Q4")
    report_date = Column(Date, comment="兼容字段；仅在供应商明确给出公告日期时写入")
    period_end = Column(Date, nullable=True, comment="财务报告期末日期")
    announcement_date = Column(Date, nullable=True, index=True, comment="供应商披露的公告日期")
    available_at = Column(DateTime, nullable=True, index=True, comment="该版本数据最早可用于研究的时间")
    provider = Column(String(50), nullable=True, comment="数据供应商")
    data_version = Column(String(100), nullable=True, comment="供应商数据版本或内容指纹")
    availability_confidence = Column(String(20), nullable=False, default="unknown", comment="reported/collected/unknown")
    collected_at = Column(DateTime, nullable=False, server_default=func.now(), comment="采集入库时间")
    revenue = Column(Float, comment="营业收入(亿)")
    revenue_yoy = Column(Float, comment="营收同比增长率")
    net_profit = Column(Float, comment="净利润(亿)")
    net_profit_yoy = Column(Float, comment="净利润同比增长率")
    gross_margin = Column(Float, comment="毛利率")
    net_margin = Column(Float, comment="净利率")
    roe = Column(Float, comment="净资产收益率")
    roa = Column(Float, comment="总资产收益率")
    debt_ratio = Column(Float, comment="资产负债率")
    operating_cashflow = Column(Float, comment="经营现金流(亿)")
    free_cashflow = Column(Float, comment="自由现金流(亿)")
    eps = Column(Float, comment="每股收益")
    book_value_per_share = Column(Float, comment="每股净资产")
    created_at = Column(DateTime, server_default=func.now())

    # M-03: 复合索引
    __table_args__ = (
        Index("idx_fin_stock_period", "stock_id", "report_period"),
        Index("idx_fin_stock_available", "stock_id", "available_at"),
    )
