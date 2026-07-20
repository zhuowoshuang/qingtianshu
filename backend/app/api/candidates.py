"""Daily candidate, historical scenario and replay APIs."""
from __future__ import annotations

from datetime import date, datetime
import json

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from sqlalchemy.orm import Session

from app.api.auth import get_current_analyst, get_member_user
from app.db.session import get_db
from app.models.candidate import CandidateBatch, CandidateItem
from app.models.report import Report
from app.services.candidate_loop import OFFICIAL_REPLAY_START, SHANGHAI_TZ, get_candidate_batch, generate_candidate_batch, resolve_display_candidate_batch, summarize_candidate_backtest

router = APIRouter(prefix="/api/candidates", tags=["每日候选"])


@router.get("")
@router.get("/today")
def get_today_candidates(
    research_date: date | None = Query(None),
    portfolio_mode: str = Query("concentrated"),
    db: Session = Depends(get_db),
    user=Depends(get_member_user),
):
    if research_date is not None:
        return get_candidate_batch(db, research_date, portfolio_mode)
    return resolve_display_candidate_batch(db, now_shanghai=datetime.now(SHANGHAI_TZ), portfolio_mode=portfolio_mode)


@router.get("/replay")
def replay_candidates(
    research_date: date = Query(...),
    portfolio_mode: str = Query("concentrated"),
    db: Session = Depends(get_db),
    user=Depends(get_member_user),
):
    if research_date < OFFICIAL_REPLAY_START:
        raise HTTPException(status_code=422, detail={"code": "REPLAY_DATE_BEFORE_SUPPORTED_START", "message": f"正式历史回放仅支持 {OFFICIAL_REPLAY_START} 起的已持久化批次。"})
    return resolve_display_candidate_batch(
        db,
        now_shanghai=datetime.now(SHANGHAI_TZ),
        requested_replay_date=research_date,
        portfolio_mode=portfolio_mode,
    )


@router.post("/generate")
def generate_candidates(
    research_date: date | None = Query(None),
    portfolio_mode: str = Query("concentrated"),
    db: Session = Depends(get_db),
    user=Depends(get_current_analyst),
):
    if research_date is None:
        resolved = resolve_display_candidate_batch(db, now_shanghai=datetime.now(SHANGHAI_TZ), portfolio_mode=portfolio_mode)
        research_date = resolved.get("expected_signal_date")
        if research_date is None:
            raise HTTPException(status_code=409, detail="尚未确认可生成候选的完整A股收盘日期")
    return generate_candidate_batch(db, research_date, portfolio_mode, force=False, batch_type="close_confirmed")


@router.get("/backtest-summary")
def candidate_backtest_summary(
    start_date: date | None = Query(None),
    end_date: date | None = Query(None),
    db: Session = Depends(get_db),
    user=Depends(get_member_user),
):
    return summarize_candidate_backtest(db, start_date, end_date)


@router.post("/backtest-summary/report")
def create_candidate_backtest_report(db: Session = Depends(get_db), user=Depends(get_member_user)):
    summary = summarize_candidate_backtest(db)
    report_cutoff = date.fromisoformat(str(summary["end_date"])) if summary.get("end_date") else date.today()
    idempotency_key = f"strategy-validation:{user.id}:{summary['strategy_version']}:{report_cutoff}"
    existing = db.query(Report).filter(Report.idempotency_key == idempotency_key).first()
    if existing:
        return {"report_id": existing.id, "title": existing.title, "report_type": existing.report_type, "data_status": "real_observation", "duplicate": True}
    content = [
        "# 策略整体回测研究报告",
        f"策略版本：{summary['strategy_version']}",
        f"回测区间：{summary['start_date'] or '--'} 至 {summary['end_date'] or '--'}",
        f"正式成交口径：{summary['execution_methods']['T+1_open']}",
        f"T日口径：{summary['execution_methods']['observation_close']}",
        f"VWAP口径：{summary['execution_methods']['T+1_vwap']}",
        f"候选批次：{summary['batch_count']}；候选股票：{summary['candidate_count']}",
        "收益、回撤和夏普仅在真实完成的历史批次基础上汇总，不用缺失值补零。",
    ]
    for horizon, value in summary["horizons"].items():
        content.append(f"{horizon}：样本 {value['count']}，平均 {value['average_return']}，中位 {value['median_return']}。")
    report = Report(user_id=user.id, market="A_SHARE", report_date=report_cutoff, report_type="STRATEGY", style="research_summary", title="策略整体回测研究报告", summary="每日候选策略的历史整体表现与成交口径说明。", content_markdown="\n".join(content), content_json={"report_data_status": "real_observation", "strategy_summary": jsonable_encoder(summary)}, idempotency_key=idempotency_key)
    db.add(report); db.commit(); db.refresh(report)
    return {"report_id": report.id, "title": report.title, "report_type": report.report_type, "data_status": "real_observation"}


@router.post("/{batch_id}/report")
def create_candidate_report(batch_id: int, db: Session = Depends(get_db), user=Depends(get_member_user)):
    batch = db.query(CandidateBatch).filter(CandidateBatch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="候选批次不存在")
    idempotency_key = f"daily-candidate:{user.id}:{batch_id}"
    existing = db.query(Report).filter(Report.idempotency_key == idempotency_key).first()
    if existing:
        return {"report_id": existing.id, "title": existing.title, "report_type": existing.report_type, "data_status": "real_observation", "duplicate": True}
    payload = get_candidate_batch(db, batch.research_date, batch.portfolio_mode)
    lines = [
        f"# 每日候选研究摘要（{payload['research_date']}）",
        f"策略版本：{payload['strategy_version']}",
        f"数据截止：{payload['data_as_of'] or '未确认'}",
        "",
        "算法口径：多因子规则加权策略，不代表机器学习训练结果，也不构成投资建议。",
    ]
    for item in payload["items"]:
        lines.extend([
            f"## {item['rank']}. {item['name']}（{item['symbol']}）",
            f"板块：{item['sector'] or '未分类'}；角色：{item['role']}；规则总分：{item['total_score']}",
            "候选理由：" + "；".join(item["positive_reasons"]),
            "风险：" + ("；".join(item["risk_reasons"]) or "暂无额外风险字段"),
            "外部证据：" + item["detail"].get("external_catalyst", "当前未取得可追溯的外部催化证据，候选主要由市场与量价因子驱动。"),
        ])
        for scenario in item["scenarios"]:
            lines.append(f"{scenario['horizon']}：样本 {scenario['sample_size']}，收益区间 {scenario['return_p20']} / {scenario['return_p50']} / {scenario['return_p80']}，状态 {scenario['result_status']}。")
    report = Report(user_id=user.id, stock_code=None, stock_name=None, market="A_SHARE", report_date=payload["research_date"], report_type="DAILY_CANDIDATE", style="research_summary", title=f"每日候选研究摘要 {payload['research_date']}", summary="基于多因子规则加权策略的每日候选及历史条件收益情景。", content_markdown="\n".join(lines), content_json=jsonable_encoder({"report_data_status": "real_observation", "batch_id": batch_id, "strategy_version": payload["strategy_version"], "data_as_of": str(payload["data_as_of"]) if payload["data_as_of"] else None, "items": payload["items"]}), candidate_batch_id=batch_id, idempotency_key=idempotency_key)
    db.add(report); db.commit(); db.refresh(report)
    return {"report_id": report.id, "title": report.title, "report_type": report.report_type, "data_status": "real_observation"}


@router.post("/items/{item_id}/report")
def create_candidate_item_report(item_id: int, db: Session = Depends(get_db), user=Depends(get_member_user)):
    item = db.query(CandidateItem).filter(CandidateItem.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="候选股票不存在")
    batch = db.query(CandidateBatch).filter(CandidateBatch.id == item.batch_id).first()
    if not batch:
        raise HTTPException(status_code=409, detail="候选项缺少所属批次，无法生成可追溯研究摘要")
    idempotency_key = f"candidate-item:{user.id}:{batch.id}:{item.id}"
    existing = db.query(Report).filter(Report.idempotency_key == idempotency_key).first()
    if existing:
        return {"report_id": existing.id, "title": existing.title, "report_type": existing.report_type, "data_status": "real_observation", "duplicate": True}
    stock = item.symbol
    detail = item.detail_json or {}
    report = Report(user_id=user.id, stock_code=stock, stock_name=None, market="A_SHARE", report_date=batch.research_date, report_type="STOCK", style="research_summary", title=f"{stock} 研究摘要", summary="候选理由、历史条件收益情景和风险复核。", content_markdown=f"# {stock} 研究摘要\n\n研究日期：{batch.research_date}\n\n策略版本：{batch.strategy_version}\n\n候选理由：{'；'.join(item.positive_reasons or [])}\n\n风险：{'；'.join(item.risk_reasons or []) or '暂无额外风险字段'}\n\n数据截止：{batch.data_as_of or detail.get('data_as_of') or '未确认'}\n\n当前未取得可追溯的外部催化证据，候选主要由市场与量价因子驱动。", content_json={"report_data_status": "real_observation", "candidate_batch_id": batch.id, "candidate_item_id": item.id, "research_date": str(batch.research_date), "strategy_version": batch.strategy_version, "data_as_of": str(batch.data_as_of) if batch.data_as_of else None, "calculation_mode": item.calculation_mode, "missing_fields": detail.get("missing_fields", [])}, candidate_batch_id=batch.id, candidate_item_id=item.id, idempotency_key=idempotency_key)
    db.add(report); db.commit(); db.refresh(report)
    return {"report_id": report.id, "title": report.title, "report_type": report.report_type, "data_status": "real_observation"}
