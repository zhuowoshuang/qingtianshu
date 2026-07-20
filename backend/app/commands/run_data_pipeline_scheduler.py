from __future__ import annotations

import argparse
import json
import logging
import os
from datetime import datetime, time
from zoneinfo import ZoneInfo

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.core.redis import publish_data_pipeline_scheduler_heartbeat
from app.services.data_pipeline import run_daily_data_pipeline


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
SHANGHAI = ZoneInfo("Asia/Shanghai")
RETRY_WINDOW_START = time(15, 20)
RETRY_WINDOW_END = time(19, 0)


def heartbeat() -> None:
    publish_data_pipeline_scheduler_heartbeat(f"pipeline-scheduler-{os.getpid()}")


def should_attempt_pipeline(now: datetime | None = None) -> bool:
    current = now or datetime.now(SHANGHAI)
    if current.tzinfo is None:
        current = current.replace(tzinfo=SHANGHAI)
    local = current.astimezone(SHANGHAI)
    return local.weekday() < 5 and RETRY_WINDOW_START <= local.time() < RETRY_WINDOW_END


def execute(*, force: bool = False) -> None:
    if not force and not should_attempt_pipeline():
        return
    result = run_daily_data_pipeline(sync_market_data=True)
    logger.info("daily pipeline result=%s", json.dumps(result, ensure_ascii=False, default=str))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--hour", type=int, default=18)
    parser.add_argument("--minute", type=int, default=10)
    parser.add_argument("--retry-minutes", type=int, default=5)
    args = parser.parse_args()
    if args.once:
        heartbeat()
        execute(force=True)
        return
    scheduler = BlockingScheduler(timezone="Asia/Shanghai")
    scheduler.add_job(
        execute,
        IntervalTrigger(minutes=max(1, args.retry_minutes), timezone="Asia/Shanghai"),
        id="a_share_daily_pipeline",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
    )
    scheduler.add_job(heartbeat, IntervalTrigger(seconds=15), id="data_pipeline_heartbeat", max_instances=1, coalesce=True)
    heartbeat()
    # Boot reconciliation is safe because the pipeline is idempotent and uses
    # the latest complete session rather than today's unfinished daily bar.
    execute(force=True)
    logger.info("A-share daily pipeline scheduler started with %s-minute retries", max(1, args.retry_minutes))
    scheduler.start()


if __name__ == "__main__":
    main()
