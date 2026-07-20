from __future__ import annotations

import argparse
import json
import logging
import os

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.core.redis import publish_data_pipeline_scheduler_heartbeat
from app.services.data_pipeline import run_daily_data_pipeline


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def heartbeat() -> None:
    publish_data_pipeline_scheduler_heartbeat(f"pipeline-scheduler-{os.getpid()}")


def execute() -> None:
    result = run_daily_data_pipeline(sync_market_data=True)
    logger.info("daily pipeline result=%s", json.dumps(result, ensure_ascii=False, default=str))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--hour", type=int, default=18)
    parser.add_argument("--minute", type=int, default=10)
    args = parser.parse_args()
    if args.once:
        heartbeat()
        execute()
        return
    scheduler = BlockingScheduler(timezone="Asia/Shanghai")
    scheduler.add_job(
        execute,
        CronTrigger(hour=args.hour, minute=args.minute, day_of_week="mon-fri", timezone="Asia/Shanghai"),
        id="a_share_daily_pipeline",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=3600,
    )
    scheduler.add_job(heartbeat, IntervalTrigger(seconds=15), id="data_pipeline_heartbeat", max_instances=1, coalesce=True)
    heartbeat()
    logger.info("A-share daily pipeline scheduler started at %02d:%02d Asia/Shanghai", args.hour, args.minute)
    scheduler.start()


if __name__ == "__main__":
    main()
