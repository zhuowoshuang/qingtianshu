"""Run the durable backtest worker as a separate process."""
from __future__ import annotations

import argparse
import logging
import signal
import time

from app.db.migration_guard import assert_schema_current
from app.db.session import engine
from app.services.backtest_worker import new_worker_id, recover_stale_tasks, run_worker_once


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Redis-backed backtest worker")
    parser.add_argument("--once", action="store_true", help="Process at most one queue item")
    parser.add_argument("--poll-timeout", type=int, default=5)
    parser.add_argument("--stale-seconds", type=int, default=120)
    args = parser.parse_args()
    assert_schema_current(engine)
    logging.basicConfig(level=logging.INFO)
    worker_id = new_worker_id()
    recover_stale_tasks(worker_id, stale_seconds=max(30, args.stale_seconds))

    stopping = False

    def stop(*_args):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    while not stopping:
        run_worker_once(worker_id, timeout=max(1, args.poll_timeout))
        if int(time.monotonic()) % 60 < max(1, args.poll_timeout):
            recover_stale_tasks(worker_id, stale_seconds=max(30, args.stale_seconds))
        if args.once:
            break
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
