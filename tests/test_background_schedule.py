from datetime import datetime, timezone
import threading

from app.services.background import BackgroundScheduler, is_china_pre_market_refresh_due


def test_pre_market_refresh_runs_once_after_china_target_time_on_weekday():
    now = datetime(2026, 7, 24, 0, 5, tzinfo=timezone.utc)  # 08:05 China time

    assert is_china_pre_market_refresh_due(now, None, hour=7, minute=30) is True


def test_pre_market_refresh_does_not_repeat_on_same_china_date_or_weekend():
    now = datetime(2026, 7, 24, 0, 5, tzinfo=timezone.utc)
    same_day = datetime(2026, 7, 23, 23, 35, tzinfo=timezone.utc)  # 07:35 China
    saturday = datetime(2026, 7, 25, 0, 5, tzinfo=timezone.utc)

    assert is_china_pre_market_refresh_due(now, same_day, hour=7, minute=30) is False
    assert is_china_pre_market_refresh_due(saturday, None, hour=7, minute=30) is False


def test_initial_due_times_stagger_startup_jobs():
    initial_due = BackgroundScheduler.initial_due_times(100.0)

    assert initial_due["market_intraday_refresh"] == 100.0
    assert initial_due["data_quality_audit"] == 115.0
    assert initial_due["a_share_information_refresh"] == 130.0
    assert initial_due["market_pulse_article"] == 160.0
    assert initial_due["financial_driver_refresh"] == 400.0
    assert "financial_drivers_refresh" not in initial_due
    assert initial_due["market_review_candidates_refresh"] == 640.0
    assert initial_due["li_zong_strategy_refresh"] == 610.0
    assert sorted(initial_due.values()) == [
        100.0,
        115.0,
        130.0,
        *range(160, 641, 30),
    ]
    assert len(initial_due) == len(set(initial_due.values()))


def test_market_review_loop_waits_for_its_initial_schedule_delay():
    class FakeStop:
        def __init__(self):
            self.waits = []

        def is_set(self):
            return False

        def wait(self, timeout):
            self.waits.append(timeout)
            return True

    scheduler = object.__new__(BackgroundScheduler)
    scheduler._stop = FakeStop()

    scheduler._market_review_loop(
        initial_delay_seconds=BackgroundScheduler.INITIAL_DUE_DELAYS[
            "market_review_candidates_refresh"
        ]
    )

    assert scheduler._stop.waits == [540]


def test_running_li_zong_job_is_skipped_without_creating_database_record():
    class FakeDatabase:
        def __init__(self):
            self.start_calls = 0

        def start_background_job(self, job_name):
            self.start_calls += 1
            return "unexpected-job-id"

    scheduler = object.__new__(BackgroundScheduler)
    scheduler.database = FakeDatabase()
    scheduler._running_job_lock = threading.Lock()
    scheduler._running_jobs = {"li_zong_strategy_refresh"}
    scheduler._skipped_running_counts = {}

    scheduler._run_job("li_zong_strategy_refresh", lambda: {})

    assert scheduler.database.start_calls == 0
    assert scheduler._skipped_running_counts == {"li_zong_strategy_refresh": 1}
    assert scheduler._running_jobs == {"li_zong_strategy_refresh"}


def test_failed_job_paths_release_running_marker_for_subsequent_invocation():
    class FakeDatabase:
        def __init__(self):
            self.start_calls = 0
            self.fail_next_finish = False

        def start_background_job(self, job_name):
            self.start_calls += 1
            return f"job-{self.start_calls}"

        def finish_background_job(self, job_id, status, **kwargs):
            if self.fail_next_finish:
                self.fail_next_finish = False
                raise RuntimeError("database unavailable")

    scheduler = object.__new__(BackgroundScheduler)
    scheduler.database = FakeDatabase()
    scheduler._running_job_lock = threading.Lock()
    scheduler._running_jobs = set()
    scheduler._skipped_running_counts = {}

    scheduler._run_job(
        "li_zong_strategy_refresh",
        lambda: (_ for _ in ()).throw(RuntimeError("task failed")),
    )
    assert scheduler._running_jobs == set()
    scheduler._run_job("li_zong_strategy_refresh", lambda: {})
    assert scheduler.database.start_calls == 2

    scheduler.database.fail_next_finish = True
    scheduler._run_job("li_zong_strategy_refresh", lambda: {})
    assert scheduler._running_jobs == set()
    scheduler._run_job("li_zong_strategy_refresh", lambda: {})
    assert scheduler.database.start_calls == 4
