from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.commands import migrate_memory_review_legacy
from app.db.base import Base
from app.models.ai_memory import MemoryEntry, MemoryReviewTask
from app.models.user import User


def test_legacy_review_task_migration_is_idempotent_and_preserves_source(monkeypatch, tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'review-migration.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    db = factory()
    user = User(username="legacy-review", password_hash="x", display_name="旧用户", role="user", is_active=True)
    db.add(user); db.flush()
    memory = MemoryEntry(user_id=user.id, memory_level="deep", status="confirmed", user_confirmed=True, original_text="旧原文必须保留", next_review_date=date(2026, 7, 15))
    db.add(memory); db.commit(); db.close()
    monkeypatch.setattr(migrate_memory_review_legacy, "SessionLocal", factory)
    first = migrate_memory_review_legacy.run(apply=True)
    second = migrate_memory_review_legacy.run(apply=True)
    db = factory()
    try:
        assert first["created"] == 1 and second["created"] == 0 and second["reused"] == 1
        assert db.query(MemoryReviewTask).count() == 1
        assert db.query(MemoryEntry).one().original_text == "旧原文必须保留"
    finally:
        db.close(); engine.dispose()
