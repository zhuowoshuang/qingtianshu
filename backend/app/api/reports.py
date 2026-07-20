"""Reports API."""

from __future__ import annotations

from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from app.api.auth import get_current_user
from app.db.session import get_db
from app.models.report import Report, ReportEvent
from app.models.research_report import ResearchReport
from app.models.stock import Stock
from app.models.stock_score import StockScore
from app.models.daily_price import DailyPrice
from app.models.financial_metric import FinancialMetric
from app.models.technical_indicator import TechnicalIndicator
from app.models.trade_signal import TradeSignal
from app.services.audit import log_operation
from app.services.compliance import build_report_footer, build_report_header, sanitize_research_text
from app.services.data_credibility import (
    REAL_SCORE_SOURCE,
    REPORT_STATUS_DEMO,
    REPORT_STATUS_INSUFFICIENT,
    REPORT_STATUS_PARTIAL_NO_VALUATION,
    REPORT_STATUS_REAL,
    report_data_status,
)
from app.services.quota import check_quota
from app.services.report import generate_daily_report, generate_stock_report, generate_style_report
from app.services.score_diagnostics import diagnose_single_stock_score

router = APIRouter(prefix="/api/reports", tags=["报告"])

_REPORT_CATEGORY_MAP = {
    "DAILY": "daily_candidate",
    "DAILY_CANDIDATE": "daily_candidate",
    "STOCK": "stock_research",
    "STYLE": "stock_research",
    "STRATEGY": "strategy_validation",
}


def _report_category(report: Report) -> str:
    """Map legacy persisted report types to the three formal report-center views."""
    return _REPORT_CATEGORY_MAP.get(report.report_type, "stock_research")

_PUBLIC_REPORT_FORBIDDEN_TERMS = (
    "BUY", "ADD", "REDUCE", "SELL", "买入", "加仓", "减仓", "卖出",
    "建议仓位", "入场价", "目标价", "止损价", "持有周期", "suggested_position",
    "entry_price", "target_price", "stop_loss_price", "holding_period",
)


def _sanitize_public_report_markdown(content: str) -> str:
    """Keep public reports as research summaries, never execution instructions."""
    lines = []
    for line in content.splitlines():
        if any(term in line for term in _PUBLIC_REPORT_FORBIDDEN_TERMS):
            lines.append("- 该项交易执行含义不在正式研究摘要中，需继续验证。")
        else:
            lines.append(line)
    return "\n".join(lines)


def _public_report_json(value):
    if isinstance(value, dict):
        return {
            key: _public_report_json(item)
            for key, item in value.items()
            if key not in {"suggested_position", "entry_price", "target_price", "stop_loss_price", "holding_period", "signal_type"}
        }
    if isinstance(value, list):
        return [_public_report_json(item) for item in value]
    return value


def _report_status_from_display_tier(display_tier: str | None) -> str:
    mapping = {
        "formal_real": "real_backed",
        "real_observation": "real_observation",
        "data_quality_limited": "data_quality_limited",
        "data_insufficient": "data_insufficient",
        "demo_only": "demo_backed",
    }
    return mapping.get(display_tier or "", "data_insufficient")


def _latest_score_for_stock(db: Session, stock_id: int) -> StockScore | None:
    """返回该股票最新的正式评分 (real_calculated), 不 fallback demo.

    稳定排序: score_date DESC → id DESC (同日期取最新写入)
    无正式评分时返回 None, 不隐式 fallback quick_seed_demo.
    """
    return (
        db.query(StockScore)
        .filter(
            StockScore.stock_id == stock_id,
            StockScore.score_source == REAL_SCORE_SOURCE,
            StockScore.total_score.isnot(None),
        )
        .order_by(StockScore.score_date.desc(), StockScore.id.desc())
        .first()
    )


def _latest_price_for_stock(db: Session, stock_id: int) -> DailyPrice | None:
    return db.query(DailyPrice).filter(DailyPrice.stock_id == stock_id).order_by(DailyPrice.trade_date.desc()).first()


def _report_status_meta(report: Report) -> tuple[str, str | None]:
    content_json = report.content_json if isinstance(report.content_json, dict) else {}
    status = content_json.get("report_data_status")
    source = content_json.get("score_source_used")
    if status:
        return status, source
    return REPORT_STATUS_REAL, source


def _report_warning_block(status: str, source: str | None) -> str:
    if status == REPORT_STATUS_REAL:
        return ""
    if status == REPORT_STATUS_DEMO:
        return (
            "> 研究提示：本报告基于演示评分或历史演示链路生成，仅用于系统联调与展示，"
            "不代表真实评分结论，不构成投资建议。\n\n"
        )
    if status == REPORT_STATUS_PARTIAL_NO_VALUATION or source == REAL_SCORE_SOURCE:
        return (
            "> 研究提示：该股票已具备正式观察分和研究信号，但部分财务及估值字段尚未覆盖。"
            "当前报告仅展示已验证的数据与研究状态，不对缺失字段进行推断或填充。\n\n"
        )
    return (
        "> 研究提示：当前真实行情已接入，但财务、技术指标或正式评分尚未完成，"
        "本报告仅展示数据状态与待补齐项，不构成正式研究结论。\n\n"
    )


def _present_report_markdown(report: Report) -> str:
    content = _sanitize_public_report_markdown(sanitize_research_text(report.content_markdown or ""))
    # Reports created through the API are persisted with their compliance
    # header/footer already attached.  Re-wrapping that immutable snapshot on
    # every GET duplicated sections and replaced the visible generation time
    # with the current request time.
    if content.lstrip().startswith("## 报告说明"):
        disclaimer_parts = content.split("\n## 免责声明")
        if len(disclaimer_parts) > 2:
            content = disclaimer_parts[0] + "\n## 免责声明" + disclaimer_parts[-1]
        return content
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    status, source = _report_status_meta(report)
    header = build_report_header(
        report_type=report.report_type,
        generated_at=generated_at,
        data_as_of=str(report.report_date),
        data_sources="公开市场数据、数据库评分、第三方研报抓取结果",
        mode="研究口径 / 历史回放 / 非实盘",
        has_live_trading=False,
    )
    footer = build_report_footer(generated_at)
    return f"{header}{_report_warning_block(status, source)}{content}{footer}"


def _persist_compliant_report(report: Report, db: Session) -> Report:
    report.title = sanitize_research_text(report.title)
    report.summary = sanitize_research_text(report.summary)
    report.content_markdown = _present_report_markdown(report)
    db.add(report)
    db.commit()
    db.refresh(report)
    return report


def _get_accessible_report(db: Session, report_id: int, user) -> Report:
    report = db.query(Report).filter(Report.id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="报告不存在或已删除")
    if user.role != "admin" and report.user_id != user.id:
        log_operation(
            db,
            user=user,
            action="permission_denied",
            target_type="report",
            target_id=report_id,
            status="failed",
            message="attempt to access another user's report",
        )
        raise HTTPException(status_code=403, detail="无权访问该报告")
    return report


def _report_event_metrics(db: Session, report_ids: list[int]) -> dict[int, dict[str, int]]:
    metrics = {report_id: {"download_count": 0, "html_views": 0, "png_downloads": 0, "pdf_downloads": 0} for report_id in report_ids}
    if not report_ids:
        return metrics
    rows = db.query(
        ReportEvent.report_id, ReportEvent.action, ReportEvent.format, func.count(ReportEvent.id)
    ).filter(ReportEvent.report_id.in_(report_ids)).group_by(
        ReportEvent.report_id, ReportEvent.action, ReportEvent.format
    ).all()
    for report_id, action, format_name, count in rows:
        target = metrics[report_id]
        if action == "download": target["download_count"] += count
        if action == "view" and format_name == "html": target["html_views"] += count
        if action == "download" and format_name == "png": target["png_downloads"] += count
        if action == "download" and format_name == "pdf": target["pdf_downloads"] += count
    return metrics


def _serialize_report_list_item(db: Session, report: Report, event_metrics: dict[str, int] | None = None) -> dict:
    status, source = _report_status_meta(report)
    snapshot = report.content_json if isinstance(report.content_json, dict) else {}
    return {
        "id": report.id,
        "report_date": str(report.report_date),
        "report_type": report.report_type,
        "style": report.style,
        "stock_code": report.stock_code,
        "stock_name": report.stock_name,
        "market": report.market,
        "title": sanitize_research_text(report.title),
        "summary": sanitize_research_text(report.summary),
        "download_count": (event_metrics or {}).get("download_count", 0) if event_metrics is not None else db.query(ReportEvent).filter(ReportEvent.report_id == report.id, ReportEvent.action == "download").count(),
        "html_views": (event_metrics or {}).get("html_views", 0) if event_metrics is not None else db.query(ReportEvent).filter(ReportEvent.report_id == report.id, ReportEvent.format == "html", ReportEvent.action == "view").count(),
        "png_downloads": (event_metrics or {}).get("png_downloads", 0) if event_metrics is not None else db.query(ReportEvent).filter(ReportEvent.report_id == report.id, ReportEvent.format == "png", ReportEvent.action == "download").count(),
        "pdf_downloads": (event_metrics or {}).get("pdf_downloads", 0) if event_metrics is not None else db.query(ReportEvent).filter(ReportEvent.report_id == report.id, ReportEvent.format == "pdf", ReportEvent.action == "download").count(),
        "created_at": str(report.created_at) if report.created_at else None,
        "report_data_status": status,
        "score_source_used": source,
        "category": _report_category(report),
        "data_as_of": snapshot.get("data_as_of") or snapshot.get("research_date") or str(report.report_date),
        "source_batch_id": report.candidate_batch_id or snapshot.get("batch_id") or snapshot.get("candidate_batch_id"),
        "candidate_item_id": report.candidate_item_id or snapshot.get("candidate_item_id"),
        "generation_status": "completed",
        "is_archived": bool(report.is_archived),
        "archived_at": str(report.archived_at) if report.archived_at else None,
    }


def _build_data_insufficient_report(stock: Stock, report_date: date, score_source: str | None) -> Report:
    status = report_data_status(score_source)
    title = f"{stock.symbol} {stock.name} 数据状态说明"
    summary = "真实行情已接入，但底层真实评分链路尚未完成。本报告仅说明当前数据状态与待补齐项。"
    content = "\n".join(
        [
            f"# {stock.symbol} {stock.name} 数据状态说明",
            "",
            "## 当前已接入",
            "- 已接入股票基础信息与历史行情数据。",
            "- 可继续同步第三方研报、财务数据和技术指标。",
            "",
            "## 当前未完成",
            "- 真实五维评分尚未生成或无法验证来源。",
            "- 正式研究信号尚未生成或仍处于演示隔离状态。",
            "- 当前不能形成完整个股研究结论。",
            "",
            "## 使用边界",
            "- 本页仅用于研究辅助和系统联调。",
            "- 不构成投资建议，不代表未来收益。",
        ]
    )
    return Report(
        report_date=report_date,
        report_type="STOCK",
        style="data_status",
        stock_code=stock.symbol,
        stock_name=stock.name,
        market=stock.market,
        title=title,
        summary=summary,
        content_markdown=content,
        content_json={
            "report_data_status": status,
            "score_source_used": score_source,
            "report_mode": "data_status",
        },
    )


def _build_data_status_report_v2(db: Session, stock: Stock, report_date: date, score_source: str | None) -> Report:
    status = report_data_status(score_source)
    price_count = db.query(DailyPrice).filter(DailyPrice.stock_id == stock.id).count()
    financial_count = db.query(FinancialMetric).filter(FinancialMetric.stock_id == stock.id).count()
    technical_count = db.query(TechnicalIndicator).filter(TechnicalIndicator.stock_id == stock.id).count()
    score_count = db.query(StockScore).filter(StockScore.stock_id == stock.id, StockScore.score_source == REAL_SCORE_SOURCE).count()
    signal_count = db.query(TradeSignal).filter(TradeSignal.stock_id == stock.id).count()

    has_real_score = score_source == REAL_SCORE_SOURCE and score_count > 0

    missing_items: list[str] = []
    if price_count == 0:
        missing_items.append("行情")
    if financial_count == 0:
        missing_items.append("财务")
    if technical_count == 0:
        missing_items.append("技术指标")
    if score_count == 0:
        missing_items.append("正式评分")
    if price_count == 0 or financial_count == 0:
        missing_items.append("估值字段")
    if price_count == 0:
        missing_items.append("市值字段")

    core_summary = (
        "该股票已具备正式观察分和研究信号，但部分财务及估值字段尚未覆盖。当前报告仅展示已验证的数据与研究状态。"
        if has_real_score
        else "该股票已进入基础股票库，但当前尚未形成完整正式评分链路。"
    )
    score_status = (
        "正式评分已生成（不基于演示数据）"
        if has_real_score
        else ("暂无" if score_count == 0 else f"{score_count} 条")
    )
    why_block = (
        "财务指标和估值数据尚未覆盖，系统不对缺失字段进行推断或填充。"
        if has_real_score
        else f"因为当前缺少{'、'.join(missing_items) if missing_items else '关键因子'}，系统不会用演示评分伪装成正式研究结论。"
    )

    content = "\n".join(
        [
            f"# {stock.symbol} {stock.name} 数据状态说明",
            "",
            "## 核心摘要",
            core_summary,
            "",
            "## 当前覆盖状态",
            "- 股票基础信息：已接入",
            f"- 行情数据：{'暂无' if price_count == 0 else f'{price_count} 条'}",
            f"- 财务数据：{'暂无' if financial_count == 0 else f'{financial_count} 期'}",
            f"- 技术指标：{'暂无' if technical_count == 0 else '已接入'}",
            f"- 正式评分：{score_status}",
            f"- 研究信号：{'暂无' if signal_count == 0 else f'{signal_count} 条'}",
            "",
            "## 缺失数据",
            *([f"- {item}" for item in missing_items] if missing_items else ["- 无严重缺失项"]),
            "",
            "## 说明",
            why_block,
            "",
                        "## 后续补数路径" if not has_real_score else "## 后续完善方向",
        ]
        + (
            ["1. 补行情", "2. 补财务", "3. 计算技术指标", "4. 生成正式评分", "5. 形成研究信号"]
            if not has_real_score
            else ["1. 补财务数据", "2. 补估值字段", "3. 完善技术指标"]
        )
        + [
            "",
            "## 推荐参考标的" if not has_real_score else "",
        ]
        + (["- 002415 海康威视", "- 600519 贵州茅台"] if not has_real_score else [])
        + [
            "",
            "## 免责声明",
            "仅用于研究辅助，不构成投资建议。",
        ]
    )
    return Report(
        report_date=report_date,
        report_type="STOCK",
        style="data_status",
        stock_code=stock.symbol,
        stock_name=stock.name,
        market=stock.market,
        title=f"{stock.symbol} {stock.name} 数据状态说明",
        summary="该股票已进入基础股票库，但当前尚未形成完整真实评分链路。本报告用于说明当前覆盖状态、缺失项与后续补数路径。",
        content_markdown=content,
        content_json={
            "report_data_status": status,
            "score_source_used": score_source,
            "report_mode": "data_status",
            "missing_items": missing_items,
            "price_count": price_count,
            "financial_count": financial_count,
            "technical_count": technical_count,
            "score_count": score_count,
            "signal_count": signal_count,
        },
    )


@router.get("")
def list_reports(
    report_type: str = Query(None, description="report type"),
    category: str | None = Query(None, pattern="^(daily_candidate|stock_research|strategy_validation)$"),
    status: str | None = Query(None, description="report data status"),
    keyword: str | None = Query(None, max_length=80),
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
    archived: bool = Query(False, description="include archived reports only"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    query = db.query(Report)
    if user.role != "admin":
        query = query.filter(Report.user_id == user.id)
    query = query.filter(Report.is_archived.is_(archived))
    if report_type:
        query = query.filter(Report.report_type == report_type)
    if category:
        report_types = [kind for kind, family in _REPORT_CATEGORY_MAP.items() if family == category]
        query = query.filter(Report.report_type.in_(report_types))
    if keyword:
        needle = f"%{keyword.strip()}%"
        query = query.filter((Report.title.like(needle)) | (Report.stock_code.like(needle)) | (Report.stock_name.like(needle)))
    if start_date:
        query = query.filter(Report.report_date >= start_date)
    if end_date:
        query = query.filter(Report.report_date <= end_date)
    if status:
        # JSON filtering differs across supported SQLite deployments; apply this
        # small, paginated status filter after user/date/category constraints.
        candidates = query.order_by(Report.report_date.desc(), Report.id.desc()).all()
        candidates = [report for report in candidates if _report_status_meta(report)[0] == status]
        total = len(candidates)
        reports = candidates[(page - 1) * page_size: page * page_size]
        metrics = _report_event_metrics(db, [report.id for report in reports])
        return {
            "total": total, "page": page, "page_size": page_size,
            "total_pages": (total + page_size - 1) // page_size,
            "data_as_of": max((str(report.report_date) for report in reports), default=None),
            "items": [_serialize_report_list_item(db, report, metrics.get(report.id)) for report in reports],
        }

    total = query.count()
    reports = query.order_by(Report.report_date.desc(), Report.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    metrics = _report_event_metrics(db, [report.id for report in reports])
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": (total + page_size - 1) // page_size,
        "data_as_of": max((str(report.report_date) for report in reports), default=None),
        "items": [_serialize_report_list_item(db, report, metrics.get(report.id)) for report in reports],
    }


@router.get("/research")
def get_research_reports(
    symbol: str = Query(None, description="stock code or name"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    refresh: bool = Query(False, description="refresh from provider"),
    db: Session = Depends(get_db),
    _user=Depends(get_current_user),
):
    if refresh:
        from app.services.stock_sync import sync_research_reports

        sync_research_reports(db, symbol=symbol, max_pages=1)

    query = db.query(ResearchReport)
    if symbol:
        query = query.filter(
            (ResearchReport.stock_code.like(f"%{symbol}%")) | (ResearchReport.stock_name.like(f"%{symbol}%"))
        )

    total = query.count()
    reports = query.order_by(desc(ResearchReport.publish_date)).offset((page - 1) * page_size).limit(page_size).all()
    return {
        "total": total,
        "reports": [
            {
                "title": report.title,
                "stock_name": report.stock_name,
                "stock_code": report.stock_code,
                "org_name": report.org_name,
                "publish_date": str(report.publish_date) if report.publish_date else "",
                "rating": sanitize_research_text(report.rating),
                "industry": report.industry,
                "researcher": report.researcher,
                "info_code": report.info_code,
                "predict_this_year_eps": report.predict_this_year_eps,
                "predict_this_year_pe": report.predict_this_year_pe,
                "predict_next_year_eps": report.predict_next_year_eps,
                "predict_next_year_pe": report.predict_next_year_pe,
                "predict_next_two_year_eps": report.predict_next_two_year_eps,
                "predict_next_two_year_pe": report.predict_next_two_year_pe,
                "url": report.url,
            }
            for report in reports
        ],
    }


@router.get("/{report_id}")
def get_report(report_id: int, request: Request, db: Session = Depends(get_db), user=Depends(get_current_user)):
    report = _get_accessible_report(db, report_id, user)
    db.add(
        ReportEvent(
            user_id=user.id,
            report_id=report.id,
            stock_code=report.stock_code,
            report_type=report.report_type,
            format="html",
            action="view",
            ip=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
        )
    )
    db.commit()
    log_operation(db, user=user, action="report_html_view", target_type="report", target_id=report.id, message=f"report_id={report.id}", request=request)
    status, source = _report_status_meta(report)
    return {
        "id": report.id,
        "report_date": str(report.report_date),
        "report_type": report.report_type,
        "style": report.style,
        "stock_code": report.stock_code,
        "stock_name": report.stock_name,
        "market": report.market,
        "title": sanitize_research_text(report.title),
        "summary": sanitize_research_text(report.summary),
        "content_markdown": _present_report_markdown(report),
        "content_json": _public_report_json(report.content_json),
        "created_at": str(report.created_at) if report.created_at else None,
        "report_data_status": status,
        "score_source_used": source,
        "is_archived": bool(report.is_archived),
        "archived_at": str(report.archived_at) if report.archived_at else None,
    }


@router.delete("/{report_id}")
def archive_report(report_id: int, request: Request, db: Session = Depends(get_db), user=Depends(get_current_user)):
    """Archive a report without deleting its immutable snapshot or events."""
    report = _get_accessible_report(db, report_id, user)
    if report.is_archived:
        return {"id": report.id, "status": "archived", "archived_at": str(report.archived_at) if report.archived_at else None}
    report.is_archived = True
    report.archived_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.add(ReportEvent(user_id=user.id, report_id=report.id, stock_code=report.stock_code, report_type=report.report_type, format="html", action="archive", ip=request.client.host if request.client else None, user_agent=request.headers.get("user-agent")))
    db.commit()
    log_operation(db, user=user, action="report_archive", target_type="report", target_id=report.id, message=f"report_id={report.id}", request=request)
    return {"id": report.id, "status": "archived", "archived_at": str(report.archived_at)}


@router.post("/{report_id}/restore")
def restore_report(report_id: int, request: Request, db: Session = Depends(get_db), user=Depends(get_current_user)):
    """Restore an archived report while preserving its immutable snapshot."""
    report = _get_accessible_report(db, report_id, user)
    if not report.is_archived:
        return {"id": report.id, "status": "active", "archived_at": None, "duplicate": True}
    report.is_archived = False
    report.archived_at = None
    db.add(ReportEvent(user_id=user.id, report_id=report.id, stock_code=report.stock_code, report_type=report.report_type, format="html", action="restore", ip=request.client.host if request.client else None, user_agent=request.headers.get("user-agent")))
    db.commit()
    log_operation(db, user=user, action="report_restore", target_type="report", target_id=report.id, message=f"report_id={report.id}", request=request)
    return {"id": report.id, "status": "active", "archived_at": None, "duplicate": False}


@router.post("/generate")
def generate_report(
    report_type: str = Query("DAILY", description="report type"),
    stock_symbol: str = Query(None, description="stock code"),
    style: str = Query(None, description="style"),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    from app.api.admin import log_api_call
    import time

    allowed, msg = check_quota(db, user, "report")
    if not allowed:
        log_operation(db, user=user, action="report_generate", target_type="report", status="failed", message=msg)
        raise HTTPException(status_code=429, detail=msg)

    start_time = time.time()
    report_date = date.today()
    stock_name = None
    market = None

    if report_type == "DAILY":
        report = generate_daily_report(db, report_date, style=style)
        if not isinstance(report.content_json, dict):
            report.content_json = {}
        report.content_json.setdefault("report_data_status", REPORT_STATUS_REAL)
    elif report_type == "STOCK":
        if not stock_symbol:
            raise HTTPException(status_code=400, detail="请先选择要生成报告的股票")
        stock = db.query(Stock).filter(Stock.symbol == stock_symbol).first()
        if not stock:
            raise HTTPException(status_code=404, detail="未找到该股票，请重新选择")
        stock_name = stock.name
        market = stock.market
        diagnostics = diagnose_single_stock_score(db, stock.symbol) or {}
        latest_score = _latest_score_for_stock(db, stock.id)
        latest_price = _latest_price_for_stock(db, stock.id)
        score_source = getattr(latest_score, "score_source", None)
        calculation_mode = getattr(latest_score, "calculation_mode", "unknown") if latest_score else "unknown"
        status = _report_status_from_display_tier(diagnostics.get("display_tier"))
        if calculation_mode not in {"full_fundamental", "partial_fundamental"} or score_source != REAL_SCORE_SOURCE or status in {REPORT_STATUS_DEMO, REPORT_STATUS_INSUFFICIENT, "data_quality_limited"}:
            report = _build_data_status_report_v2(db, stock, report_date, score_source)
            if not isinstance(report.content_json, dict):
                report.content_json = {}
            report.content_json["report_data_status"] = status
            report.content_json["score_source_used"] = score_source
            report.content_json["calculation_mode"] = calculation_mode
            report.content_json["display_tier"] = diagnostics.get("display_tier")
        else:
            report = generate_stock_report(db, stock.id, report_date)
            if style:
                report.style = style
            report.stock_code = stock.symbol
            report.stock_name = stock.name
            report.market = stock.market
            if not isinstance(report.content_json, dict):
                report.content_json = {}
            report.content_json["report_data_status"] = status
            report.content_json["score_source_used"] = score_source
            report.content_json["display_tier"] = diagnostics.get("display_tier")
    else:
        raise HTTPException(status_code=400, detail="报告类型无效，请重新选择")

    report.user_id = user.id
    report = _persist_compliant_report(report, db)
    db.add(
        ReportEvent(
            user_id=user.id,
            report_id=report.id,
            stock_code=report.stock_code or stock_symbol,
            report_type=report.report_type,
            format="html",
            action="generate",
        )
    )
    db.commit()
    elapsed = int((time.time() - start_time) * 1000)
    log_api_call(db, user.id, user.username, "system", "/api/reports/generate", "POST", 200, elapsed)
    log_operation(db, user=user, action="report_generate", target_type="report", target_id=report.id, message=f"{report.report_type} {report.stock_code or ''}")
    status, source = _report_status_meta(report)
    return {
        "id": report.id,
        "report_id": report.id,
        "title": report.title,
        "type": report.report_type,
        "style": report.style,
        "stock_code": stock_symbol,
        "stock_name": stock_name,
        "market": market,
        "created_at": str(report.created_at) if report.created_at else None,
        "html_url": f"/reports/{report.id}",
        "pdf_url": f"/api/reports/{report.id}/pdf",
        "png_url": f"/api/reports/{report.id}/png",
        "png_supported": True,
        "report_data_status": status,
        "score_source_used": source,
    }


@router.post("/generate-style")
def generate_style_report_api(
    style: str = Query(..., description="style"),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    from app.api.admin import log_api_call
    import time

    if style not in ("steady", "aggressive", "conservative"):
        raise HTTPException(status_code=400, detail="报告风格无效，请重新选择")
    allowed, msg = check_quota(db, user, "report")
    if not allowed:
        log_operation(db, user=user, action="report_generate", target_type="report", status="failed", message=msg)
        raise HTTPException(status_code=429, detail=msg)

    start_time = time.time()
    report = generate_style_report(db, date.today(), style)
    if not isinstance(report.content_json, dict):
        report.content_json = {}
    report.content_json.setdefault("report_data_status", REPORT_STATUS_REAL)
    report = _persist_compliant_report(report, db)
    elapsed = int((time.time() - start_time) * 1000)
    log_api_call(db, user.id, user.username, "system", "/api/reports/generate-style", "POST", 200, elapsed)
    log_operation(db, user=user, action="report_generate", target_type="report", target_id=report.id, message=f"STYLE {style}")
    return {"id": report.id, "title": report.title, "type": report.report_type, "style": report.style, "report_data_status": REPORT_STATUS_REAL}


@router.get("/{report_id}/pdf")
def download_report_pdf(report_id: int, request: Request, db: Session = Depends(get_db), user=Depends(get_current_user)):
    from app.api.admin import log_api_call
    from app.services.pdf_service import generate_pdf_bytes
    from fastapi.responses import Response
    import re as _re
    import time
    import urllib.parse

    allowed, msg = check_quota(db, user, "pdf")
    if not allowed:
        log_operation(db, user=user, action="report_pdf_download", target_type="report", target_id=report_id, status="failed", message=msg, request=request)
        raise HTTPException(status_code=429, detail=msg)

    report = _get_accessible_report(db, report_id, user)
    start_time = time.time()

    stock_symbol = ""
    stock_name = ""
    title = report.title or ""
    sym_match = _re.search(r"(\d{5,6})\s+(\S+)", title)
    if sym_match:
        stock_symbol = sym_match.group(1)
        stock_name = sym_match.group(2)

    from app.services.pdf_service import generate_pdf_filename

    pdf_bytes = generate_pdf_bytes(
        _present_report_markdown(report),
        report.title or "研究报告",
        report_date=str(report.report_date),
        stock_symbol=stock_symbol,
        stock_name=stock_name,
    )
    safe_filename = generate_pdf_filename(stock_symbol, stock_name, report.report_type, str(report.report_date))
    ascii_filename = _re.sub(r"[^A-Za-z0-9._-]+", "_", safe_filename).strip("_") or "report.pdf"
    encoded_filename = urllib.parse.quote(safe_filename)
    elapsed = int((time.time() - start_time) * 1000)
    log_api_call(db, user.id, user.username, "system", f"/api/reports/{report_id}/pdf", "GET", 200, elapsed)
    db.add(
        ReportEvent(
            user_id=user.id,
            report_id=report.id,
            stock_code=report.stock_code,
            report_type=report.report_type,
            format="pdf",
            action="download",
            ip=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
        )
    )
    db.commit()
    log_operation(db, user=user, action="report_pdf_download", target_type="report", target_id=report.id, message=f"report_id={report.id}", request=request)

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{ascii_filename}"; filename*=UTF-8\'\'{encoded_filename}'},
    )


@router.get("/{report_id}/png")
def download_report_png(report_id: int, request: Request, db: Session = Depends(get_db), user=Depends(get_current_user)):
    from fastapi.responses import Response
    from PIL import Image, ImageDraw, ImageFont
    import io
    import urllib.parse

    allowed, msg = check_quota(db, user, "png")
    if not allowed:
        log_operation(db, user=user, action="report_png_download", target_type="report", target_id=report_id, status="failed", message=msg, request=request)
        raise HTTPException(status_code=429, detail=msg)

    report = _get_accessible_report(db, report_id, user)
    status, source = _report_status_meta(report)

    image = Image.new("RGB", (1200, 760), "#f6fafc")
    draw = ImageDraw.Draw(image)
    try:
        font_title = ImageFont.truetype("msyh.ttc", 42)
        font = ImageFont.truetype("msyh.ttc", 26)
        font_small = ImageFont.truetype("msyh.ttc", 22)
    except Exception:
        font_title = font = font_small = ImageFont.load_default()
    draw.rounded_rectangle((48, 48, 1152, 712), radius=26, fill="#ffffff", outline="#d7e5ee", width=2)
    draw.text((86, 86), (report.title or "研究报告")[:34], fill="#14324a", font=font_title)
    draw.text((86, 158), f"对象：{report.stock_code or '-'} {report.stock_name or ''} | {report.report_type} | {report.report_date}", fill="#486176", font=font)
    summary = (report.summary or "暂无摘要").replace("\n", " ")
    draw.text((86, 235), "核心摘要", fill="#0f766e", font=font)
    y = 286
    for i in range(0, min(len(summary), 180), 36):
        draw.text((106, y), summary[i:i + 36], fill="#1f2f3d", font=font_small)
        y += 40
    if status in {REPORT_STATUS_DEMO, REPORT_STATUS_INSUFFICIENT}:
        draw.text((86, 560), "本摘要基于演示评分或数据不足状态生成，仅供研究辅助。", fill="#9f3a38", font=font_small)
    elif status == REPORT_STATUS_PARTIAL_NO_VALUATION or source == REAL_SCORE_SOURCE:
        draw.text((86, 560), "本报告基于正式评分生成，部分财务或估值数据待补充。", fill="#d97706", font=font_small)
    draw.text((86, 610), "主要风险：市场波动、数据滞后、模型假设偏差。", fill="#9f3a38", font=font_small)
    draw.text((86, 660), "仅用于研究与辅助分析，不构成投资建议。", fill="#66788a", font=font_small)
    buf = io.BytesIO()
    image.save(buf, format="PNG", optimize=True)
    db.add(
        ReportEvent(
            user_id=user.id,
            report_id=report.id,
            stock_code=report.stock_code,
            report_type=report.report_type,
            format="png",
            action="download",
            ip=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
        )
    )
    db.commit()
    log_operation(db, user=user, action="report_png_download", target_type="report", target_id=report.id, message=f"report_id={report.id}", request=request)
    filename = f"{report.stock_code or report.report_type}_{report.stock_name or '报告'}_报告摘要_{report.report_date}.png"
    return Response(content=buf.getvalue(), media_type="image/png", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{urllib.parse.quote(filename)}"})
