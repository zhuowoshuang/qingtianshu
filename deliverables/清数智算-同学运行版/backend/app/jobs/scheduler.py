from __future__ import annotations

import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

logger = logging.getLogger(__name__)

scheduler = BackgroundScheduler()


def _sync_top_stock_reports() -> None:
    from app.db.session import SessionLocal
    from app.models.stock import Stock
    from app.models.stock_score import StockScore
    from app.services.stock_sync import sync_research_reports

    db = SessionLocal()
    try:
        top_stocks = (
            db.query(Stock.symbol)
            .join(StockScore, StockScore.stock_id == Stock.id)
            .filter(StockScore.total_score >= 70)
            .distinct()
            .limit(20)
            .all()
        )
        for symbol, in top_stocks:
            try:
                sync_research_reports(db, symbol=symbol, max_pages=1)
            except Exception as exc:
                logger.error("Failed to sync reports for %s: %s", symbol, exc)
    finally:
        db.close()


def _push_daily_notification() -> None:
    from datetime import date

    from app.db.session import SessionLocal
    from app.models.trade_signal import TradeSignal
    from app.services.dashboard import get_dashboard_data
    from app.services.notification import get_notification_service

    db = SessionLocal()
    try:
        service = get_notification_service(db)
        latest = db.query(TradeSignal.signal_date).order_by(TradeSignal.signal_date.desc()).first()
        current_date = latest[0] if latest else date.today()
        data = get_dashboard_data(db, current_date)

        signals = [
            {
                "symbol": item["symbol"],
                "name": item["name"],
                "type": item["signal_type"],
                "score": item.get("logic", ""),
                "position": item.get("suggested_position", 0),
            }
            for item in data.get("top_signals", [])
        ]
        market_status = data.get("strategy_summary", {}).get("market_status", "中性")
        indices = data.get("market_summary", [])

        if service.config.get("feishu_enabled") == "true":
            service.push_daily_report(market_status, signals, indices, feishu=True)

        recipient = service.config.get("email_recipient", "")
        if recipient and service.config.get("email_password"):
            service.push_daily_report(market_status, signals, indices, to_email=recipient)
    finally:
        db.close()


def daily_refresh_job() -> None:
    from app.services.data_provider import tushare_provider
    from app.services.data_provider.proxy_circuit_breaker import snapshot as proxy_snapshot

    errors: list[str] = []
    circuit = proxy_snapshot()

    if circuit.get("status") == "open":
        logger.warning("Skip daily refresh because Tushare proxy circuit is open: %s", circuit.get("lastError", ""))
        return
    if not tushare_provider.is_available():
        logger.warning("Skip daily refresh because Tushare is not configured")
        return

    try:
        from app.seed import refresh_daily

        refresh_daily()
    except Exception as exc:
        logger.error("Daily refresh failed: %s", exc)
        errors.append(f"数据刷新失败: {exc}")

    try:
        _sync_top_stock_reports()
    except Exception as exc:
        logger.error("Research report sync failed: %s", exc)
        errors.append(f"研报同步失败: {exc}")

    try:
        _push_daily_notification()
    except Exception as exc:
        logger.error("Daily notification failed: %s", exc)
        errors.append(f"通知推送失败: {exc}")

    if errors:
        logger.error("Daily job finished with %s error(s): %s", len(errors), "; ".join(errors))
    else:
        logger.info("Daily job finished successfully")


def start_scheduler() -> None:
    if scheduler.running:
        return
    scheduler.add_job(
        daily_refresh_job,
        CronTrigger(hour=15, minute=30, day_of_week="mon-fri"),
        id="daily_refresh",
        name="daily_refresh",
        replace_existing=True,
    )
    scheduler.start()
    logger.info("Scheduler started: daily refresh at 15:30 (Mon-Fri)")


def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown()
        logger.info("Scheduler stopped")

