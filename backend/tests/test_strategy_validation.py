from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.models.candidate import CandidateBatch, CandidateItem, HorizonScenario, RealizedOutcome
from app.services.candidate_loop import get_strategy_validation_replay, list_strategy_validation_replays, summarize_strategy_validation


def _db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _seed_validation_batch(db, *, data_nature="real_market"):
    batch = CandidateBatch(
        research_date=date(2026, 7, 10), data_as_of=date(2026, 7, 10), batch_type="historical_replay",
        strategy_version="open_gap_rules_v1", portfolio_mode="concentrated", status="ready", source_scope="A_SHARE",
        data_nature=data_nature, candidate_count=30,
    )
    db.add(batch); db.flush()
    for index in range(30):
        item = CandidateItem(batch_id=batch.id, symbol=f"60{index:04d}", stock_name=f"股票{index}", rank=index + 1, positive_reasons=["历史保存理由"], data_status="available")
        db.add(item); db.flush()
        for horizon, value in (("NEXT_OPEN", 0.002), ("T+3", 0.004), ("T+5", 0.006), ("T+10", 0.008)):
            db.add(HorizonScenario(candidate_item_id=item.id, horizon=horizon, sample_size=30, return_p20=-0.01, return_p50=0.003, return_p80=0.01, up_ratio=0.6, result_status="available", return_protocol_version="v2"))
            db.add(RealizedOutcome(candidate_item_id=item.id, horizon=horizon, entry_method="T+1_open", entry_date=date(2026, 7, 13), result_status="available", actual_return=value, return_protocol_version="v2"))
    db.commit()
    return batch.id


def test_validation_summary_uses_actual_outcomes_and_never_creates_nav_metrics():
    db = _db(); _seed_validation_batch(db)
    summary = summarize_strategy_validation(db, portfolio_mode="concentrated")
    assert summary["status"] == "ready"
    assert summary["period_statistics"]["next_open"]["sample_size"] == 30
    assert summary["period_statistics"]["next_open"]["positive_ratio"] == 1.0
    assert "sharpe_ratio" in summary["unavailable_metrics"]


def test_validation_replay_reads_persisted_reasons_and_result_position():
    db = _db(); batch_id = _seed_validation_batch(db)
    options = list_strategy_validation_replays(db, portfolio_mode="concentrated")
    assert options["items"][0]["batch_id"] == batch_id
    replay = get_strategy_validation_replay(db, batch_id=batch_id)
    assert replay["items"][0]["reasons"] == ["历史保存理由"]
    assert replay["items"][0]["outcomes"]["next_open"]["result_position"] == "p20_to_p50"


def test_formal_validation_excludes_synthetic_fixture_in_every_environment():
    db = _db()
    _seed_validation_batch(db, data_nature="synthetic_fixture")

    summary = summarize_strategy_validation(db, portfolio_mode="concentrated")
    replays = list_strategy_validation_replays(db, portfolio_mode="concentrated")

    assert summary["status"] == "not_ready"
    assert summary["metadata"]["formal_data_only"] is True
    assert summary["batch_summary"] == {
        "batch_count": 0,
        "candidate_count": 0,
        "completed_batch_count": 0,
        "completed_outcome_count": 0,
        "latest_batch_date": None,
    }
    assert replays == {"items": []}


def test_formal_validation_replay_rejects_synthetic_fixture():
    db = _db()
    batch_id = _seed_validation_batch(db, data_nature="synthetic_fixture")

    try:
        get_strategy_validation_replay(db, batch_id=batch_id)
    except ValueError as exc:
        assert str(exc) == "VALIDATION_REPLAY_BATCH_NOT_AVAILABLE"
    else:
        raise AssertionError("synthetic fixture must not be accessible through formal replay")


def test_formal_summary_returns_batch_replay_contract_and_counts_by_horizon():
    db = _db(); _seed_validation_batch(db)
    summary = summarize_strategy_validation(db, portfolio_mode="concentrated")

    assert summary["data_mode"] == "real"
    assert summary["validation_stage"] == "cross_batch_statistics"
    assert summary["metadata"]["minimum_distribution_sample"] == 30
    assert summary["outcome_completion"] == {
        "next_open": 30, "holding_3d": 30, "holding_5d": 30, "holding_10d": 30,
    }
    assert summary["statistics_readiness"]["next_open"] == {
        "sample_size": 30, "minimum_required": 30, "is_ready": True,
    }


def test_formal_summary_excludes_non_qualified_and_user_added_items():
    db = _db(); batch_id = _seed_validation_batch(db)
    batch = db.query(CandidateBatch).filter(CandidateBatch.id == batch_id).one()
    for rank, (source, qualification) in enumerate((("user_added", "qualified_candidate"), ("system_candidate", "observation_only")), start=31):
        item = CandidateItem(batch_id=batch.id, symbol=f"69{rank:04d}", stock_name="不应统计", rank=rank, source=source, qualification_status=qualification, data_status="available")
        db.add(item); db.flush()
        db.add(RealizedOutcome(candidate_item_id=item.id, horizon="NEXT_OPEN", entry_method="T+1_open", entry_date=date(2026, 7, 13), result_status="available", actual_return=0.5))
    db.commit()

    summary = summarize_strategy_validation(db, portfolio_mode="concentrated")
    replay = get_strategy_validation_replay(db, batch_id=batch_id)

    assert summary["batch_summary"]["candidate_count"] == 30
    assert summary["outcome_completion"]["next_open"] == 30
    assert len(replay["items"]) == 30
