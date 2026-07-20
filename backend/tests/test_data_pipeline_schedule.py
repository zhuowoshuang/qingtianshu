from datetime import datetime
from zoneinfo import ZoneInfo

from app.commands.run_data_pipeline_scheduler import should_attempt_pipeline


SHANGHAI = ZoneInfo("Asia/Shanghai")


def _at(value: str) -> datetime:
    return datetime.fromisoformat(value).replace(tzinfo=SHANGHAI)


def test_post_close_retry_window_is_bounded_to_weekdays():
    assert should_attempt_pipeline(_at("2026-07-17T15:19:00")) is False
    assert should_attempt_pipeline(_at("2026-07-17T15:20:00")) is True
    assert should_attempt_pipeline(_at("2026-07-17T18:59:59")) is True
    assert should_attempt_pipeline(_at("2026-07-17T19:00:00")) is False
    assert should_attempt_pipeline(_at("2026-07-18T16:00:00")) is False
