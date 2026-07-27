from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from app.db import Database


class FakeRedis:
    def __init__(self) -> None:
        self.messages: list[dict[str, str]] = []

    def xadd(self, stream_name: str, fields: dict[str, str]) -> str:
        assert stream_name == "qingshu:data-refresh"
        self.messages.append(fields)
        return "1-0"

    def xgroup_create(self, *_args, **_kwargs) -> None:
        return None

    def xreadgroup(self, *_args, **_kwargs):
        if not self.messages:
            return []
        message = self.messages.pop(0)
        return [("qingshu:data-refresh", [("1-0", message)])]

    def xack(self, *_args, **_kwargs) -> int:
        return 1


def build_database(tmp_path) -> Database:
    database = Database(tmp_path / "app.db", tmp_path / "workspaces")
    database.initialize()
    return database


def test_default_app_uses_tencent_daily_provider_for_a_share_kline(
    settings, tmp_path
):
    from app.main import create_app
    from app.providers.market import TencentAShareMarketProvider

    configured = replace(
        settings,
        data_dir=tmp_path,
        database_path=tmp_path / "app.db",
        workspace_root=tmp_path / "workspaces",
        background_jobs_enabled=False,
    )

    application = create_app(configured)

    assert isinstance(
        application.state.stock_dashboard.market_provider,
        TencentAShareMarketProvider,
    )


def test_non_production_app_can_run_refresh_tasks_without_redis(
    settings, tmp_path
):
    from app.main import create_app
    from app.services.data_refresh_queue import LocalDataRefreshRunner

    configured = replace(
        settings,
        data_dir=tmp_path,
        database_path=tmp_path / "app.db",
        workspace_root=tmp_path / "workspaces",
        background_jobs_enabled=False,
        production_mode=False,
        redis_url="",
        local_data_refresh_enabled=True,
    )

    application = create_app(configured)

    assert isinstance(
        application.state.local_data_refresh_runner,
        LocalDataRefreshRunner,
    )


def test_data_refresh_task_is_idempotent_while_active(tmp_path):
    database = build_database(tmp_path)

    first, first_reused = database.create_data_refresh_task(
        kind="stock_quote",
        idempotency_key="stock-quote:300750.SZ:2026-07-25",
        payload={"symbol": "300750.SZ"},
        request_id="request-1",
        trace_id="trace-1",
    )
    second, second_reused = database.create_data_refresh_task(
        kind="stock_quote",
        idempotency_key="stock-quote:300750.SZ:2026-07-25",
        payload={"symbol": "300750.SZ"},
        request_id="request-2",
        trace_id="trace-2",
    )

    assert first_reused is False
    assert second_reused is True
    assert second["id"] == first["id"]
    assert database.pending_data_refresh_outbox_count() == 1


def test_data_refresh_task_reuses_equivalent_active_payload_across_time_buckets(
    tmp_path,
):
    database = build_database(tmp_path)

    first, _ = database.create_data_refresh_task(
        kind="stock_quote",
        idempotency_key="stock-quote:600000.SS:2026-07-26T15:00",
        payload={"symbol": "600000.SS"},
    )
    second, reused = database.create_data_refresh_task(
        kind="stock_quote",
        idempotency_key="stock-quote:600000.SS:2026-07-26T15:05",
        payload={"symbol": "600000.SS"},
    )

    assert reused is True
    assert second["id"] == first["id"]
    assert database.pending_data_refresh_outbox_count() == 1


def test_initialize_supersedes_legacy_duplicate_refresh_payloads(tmp_path):
    database = build_database(tmp_path)
    first, _ = database.create_data_refresh_task(
        kind="stock_quote",
        idempotency_key="stock-quote:600000.SS:old",
        payload={"symbol": "600000.SS"},
    )
    duplicate_id = str(uuid4())
    duplicate_outbox_id = str(uuid4())
    timestamp = "2099-07-26T07:00:00+00:00"
    with database.connect() as connection:
        connection.execute(
            """
            INSERT INTO data_refresh_tasks(
                id, task_kind, idempotency_key, status, payload_json,
                max_attempts, available_at, created_at, updated_at
            ) VALUES (?, 'stock_quote', ?, 'pending', ?, 3, ?, ?, ?)
            """,
            (
                duplicate_id,
                "stock-quote:600000.SS:new",
                '{"symbol":"600000.SS"}',
                timestamp,
                timestamp,
                timestamp,
            ),
        )
        connection.execute(
            """
            INSERT INTO data_refresh_task_outbox(
                id, task_id, stream_name, created_at
            ) VALUES (?, ?, 'qingshu:data-refresh', ?)
            """,
            (duplicate_outbox_id, duplicate_id, timestamp),
        )

    database.initialize()

    with database.connect() as connection:
        rows = connection.execute(
            """
            SELECT id, status, last_error_type
            FROM data_refresh_tasks
            WHERE payload_json = '{"symbol":"600000.SS"}'
            ORDER BY created_at DESC
            """
        ).fetchall()
    active = [row for row in rows if row["status"] == "pending"]
    superseded = [
        row for row in rows if row["last_error_type"] == "Superseded"
    ]
    assert [row["id"] for row in active] == [duplicate_id]
    assert [row["id"] for row in superseded] == [first["id"]]
    assert database.pending_data_refresh_outbox_count() == 1


def test_market_snapshot_tasks_are_published_before_expensive_industry_tasks(
    tmp_path,
):
    database = build_database(tmp_path)
    industry, _ = database.create_data_refresh_task(
        kind="industry_score",
        idempotency_key="industry-score:600000.SS:v1",
        payload={"symbol": "600000.SS"},
    )
    kline, _ = database.create_data_refresh_task(
        kind="stock_kline",
        idempotency_key="stock-kline:600000.SS:1d:qfq",
        payload={"symbol": "600000.SS", "period": "1d", "adjust": "qfq"},
    )

    pending = database.list_pending_data_refresh_outbox(limit=2)

    assert [item["task_id"] for item in pending] == [
        kline["id"],
        industry["id"],
    ]


def test_only_one_worker_can_claim_data_refresh_task(tmp_path):
    database = build_database(tmp_path)
    task, _ = database.create_data_refresh_task(
        kind="stock_kline",
        idempotency_key="stock-kline:300750.SZ:1d:qfq:2026-07-25",
        payload={"symbol": "300750.SZ", "period": "1d", "adjust": "qfq"},
    )

    first = database.claim_data_refresh_task(task["id"], "worker-a", 60)
    second = database.claim_data_refresh_task(task["id"], "worker-b", 60)

    assert first is not None
    assert first["status"] == "leased"
    assert first["lease_owner"] == "worker-a"
    assert second is None


def test_data_refresh_queue_publishes_and_worker_completes(tmp_path):
    from app.services.data_refresh_queue import DataRefreshQueue, DataRefreshWorker

    database = build_database(tmp_path)
    task, _ = database.create_data_refresh_task(
        kind="industry_score",
        idempotency_key="industry-score:801737.SI:2025-12-31:v1",
        payload={"symbol": "300750.SZ"},
    )
    redis = FakeRedis()
    queue = DataRefreshQueue(database, redis)
    executed: list[str] = []
    worker = DataRefreshWorker(
        database,
        queue,
        redis,
        "worker-a",
        lambda claimed: executed.append(claimed["id"]),
    )

    assert worker.run_once() == 1
    assert executed == [task["id"]]
    assert database.get_data_refresh_task(task["id"])["status"] == "completed"


def test_local_data_refresh_runner_executes_durable_task_without_redis(tmp_path):
    from app.services.data_refresh_queue import LocalDataRefreshRunner

    database = build_database(tmp_path)
    task, _ = database.create_data_refresh_task(
        kind="stock_kline",
        idempotency_key="stock-kline:600000.SS:1d:qfq:2026-07-26",
        payload={"symbol": "600000.SS", "period": "1d", "adjust": "qfq"},
    )
    executed: list[str] = []
    runner = LocalDataRefreshRunner(
        database,
        "local-worker",
        lambda claimed: executed.append(claimed["id"]),
    )

    assert runner.run_once() == 1
    assert executed == [task["id"]]
    assert database.get_data_refresh_task(task["id"])["status"] == "completed"
    assert database.pending_data_refresh_outbox_count() == 0


def test_recoverable_error_honors_provider_retry_after(tmp_path):
    from app.services.data_refresh_queue import (
        LocalDataRefreshRunner,
        RecoverableDataRefreshError,
    )

    database = build_database(tmp_path)
    task, _ = database.create_data_refresh_task(
        kind="industry_score",
        idempotency_key="industry-score:300388.SZ:v1",
        payload={"symbol": "300388.SZ"},
    )

    def circuit_open(_claimed):
        raise RecoverableDataRefreshError(
            "provider circuit open",
            retry_after_seconds=61,
        )

    runner = LocalDataRefreshRunner(
        database,
        "local-worker",
        circuit_open,
        retry_base_seconds=5,
    )
    before = datetime.now(timezone.utc)

    assert runner.run_once() == 1

    retried = database.get_data_refresh_task(task["id"])
    available_at = datetime.fromisoformat(retried["available_at"])
    assert retried["status"] == "retry_wait"
    assert (available_at - before).total_seconds() >= 60


def test_stock_snapshot_read_returns_stale_data_and_deduplicates_refresh(tmp_path):
    from app.services.stock_snapshot_refresh import StockSnapshotRefreshService

    class Dashboard:
        def score_card(self, symbol, *, allow_remote):
            assert allow_remote is False
            return {
                "symbol": symbol,
                "cache": {"state": "stale"},
                "quote": {"price": 262.0},
            }

    service = StockSnapshotRefreshService(
        build_database(tmp_path),
        Dashboard(),
        market_provider=None,
        industry_comparison=None,
    )

    first = service.read_score_card("300750.SZ")
    second = service.read_score_card("300750.SZ")

    assert first["quote"]["price"] == 262.0
    assert first["refresh"]["status"] == "queued"
    assert second["refresh"]["taskId"] == first["refresh"]["taskId"]


def test_industry_snapshot_web_read_is_cached_only_and_fast_queues_refresh(
    tmp_path,
):
    from app.services.stock_snapshot_refresh import StockSnapshotRefreshService

    class IndustryComparison:
        FORMULA_VERSION = "financial_factor_v1.0"

        def __init__(self) -> None:
            self.allow_remote_values: list[bool] = []

        def get_packet(
            self,
            symbol,
            *,
            force=False,
            allow_remote=True,
        ):
            self.allow_remote_values.append(allow_remote)
            return {
                "status": "warming",
                "reportPeriod": None,
                "valuationTradeDate": None,
                "cache": {"state": "warming", "refreshing": False},
            }

    industry = IndustryComparison()
    service = StockSnapshotRefreshService(
        build_database(tmp_path),
        stock_dashboard=None,
        market_provider=None,
        industry_comparison=industry,
    )

    packet = service.read_industry_comparison("301418.SZ")

    assert industry.allow_remote_values == [False]
    assert packet["status"] == "warming"
    assert packet["refresh"]["status"] == "queued"


def test_stock_quote_refresh_populates_market_and_fundamental_snapshots(tmp_path):
    from app.services.stock_snapshot_refresh import StockSnapshotRefreshService

    refreshed: list[tuple[str, ...]] = []

    class MarketProvider:
        def fetch_history(self, symbol, range_name, interval):
            refreshed.append(("market", symbol, range_name, interval))

    class Fundamentals:
        def refresh_symbol(self, symbol):
            refreshed.append(("fundamentals", symbol))
            return {
                "valuation_saved": True,
                "financial_periods_saved": 1,
            }

    class Dashboard:
        fundamentals_service = Fundamentals()

    service = StockSnapshotRefreshService(
        build_database(tmp_path),
        Dashboard(),
        market_provider=MarketProvider(),
        industry_comparison=None,
    )

    service.execute(
        {
            "task_kind": "stock_quote",
            "payload": {"symbol": "300750.SZ"},
        }
    )

    assert refreshed == [
        ("market", "300750.SZ", "1y", "1d"),
        ("fundamentals", "300750.SZ"),
    ]


def test_stock_quote_refresh_still_persists_fundamentals_when_market_fails(
    tmp_path,
):
    from app.services.stock_snapshot_refresh import StockSnapshotRefreshService

    refreshed: list[str] = []

    class MarketProvider:
        def fetch_history(self, *_args, **_kwargs):
            raise TimeoutError("temporary market timeout")

    class Fundamentals:
        def refresh_symbol(self, symbol):
            refreshed.append(symbol)
            return {
                "valuation_saved": True,
                "financial_periods_saved": 1,
            }

    class Dashboard:
        fundamentals_service = Fundamentals()

    service = StockSnapshotRefreshService(
        build_database(tmp_path),
        Dashboard(),
        market_provider=MarketProvider(),
        industry_comparison=None,
    )

    service.execute(
        {
            "task_kind": "stock_quote",
            "payload": {"symbol": "689009.SS"},
        }
    )

    assert refreshed == ["689009.SS"]
