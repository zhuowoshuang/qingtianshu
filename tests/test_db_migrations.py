from __future__ import annotations

from app.db import Database


def test_initialize_records_idempotent_schema_baseline(tmp_path):
    database = Database(tmp_path / "app.db", tmp_path / "workspaces")

    database.initialize()
    database.initialize()

    with database.connect() as connection:
        rows = connection.execute(
            "SELECT migration_id FROM schema_migrations ORDER BY migration_id"
        ).fetchall()

    assert [row["migration_id"] for row in rows] == [
        "0001_schema_baseline",
        "0002_user_phone_and_payment_orders",
        "0003_ai_research_runs",
        "0004_market_review_snapshots",
        "0005_research_task_reliability",
    ]


def test_initialize_provisions_phone_and_payment_order_schema(tmp_path):
    database = Database(tmp_path / "app.db", tmp_path / "workspaces")
    database.initialize()

    with database.connect() as connection:
        user_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(users)")
        }
        order_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(payment_orders)")
        }

    assert {"phone_e164", "phone_verification_status"} <= user_columns
    assert {"user_id", "provider", "status", "payment_enabled"} <= order_columns


def test_initialize_provisions_durable_ai_research_schema(tmp_path):
    database = Database(tmp_path / "app.db", tmp_path / "workspaces")
    database.initialize()

    with database.connect() as connection:
        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(ai_research_runs)")
        }

    assert {
        "run_id",
        "conversation_id",
        "snapshot_json",
        "dimensions_json",
        "detail_status",
        "detailed_answer",
    } <= columns


def test_initialize_provisions_market_review_evidence_schema(tmp_path):
    database = Database(tmp_path / "app.db", tmp_path / "workspaces")
    database.initialize()

    with database.connect() as connection:
        snapshot_columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(market_review_snapshots)"
            )
        }
        conclusion_columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(market_review_conclusions)"
            )
        }

    assert {"period_start", "period_end", "status", "source_status_json"} <= snapshot_columns
    assert {"source", "published_at", "url", "affected_sectors_json"} <= conclusion_columns
