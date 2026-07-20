import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models.user import User
from app.commands import provision_admin as command


def _session_factory():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)


def test_provision_admin_reactivates_imported_account(monkeypatch):
    factory = _session_factory()
    with factory() as db:
        db.add(
            User(
                username="root-user",
                user_id="root-user",
                phone="13800138000",
                password_hash="legacy",
                role="user",
                status="disabled",
                is_active=False,
            )
        )
        db.commit()
    monkeypatch.setattr(command.settings, "APP_ENV", "production")
    monkeypatch.setattr(command, "SessionLocal", factory)

    result = command.provision_admin(
        user_id="root-user",
        phone="13800138000",
        password="StrongAdmin123",
    )

    assert result.role == "admin"
    assert result.status == "active"
    assert result.is_active is True
    assert result.password_hash != "legacy"


def test_provision_admin_rejects_weak_password(monkeypatch):
    monkeypatch.setattr(command.settings, "APP_ENV", "production")
    with pytest.raises(RuntimeError, match="at least 12"):
        command.provision_admin(user_id="admin", phone="13800138000", password="weak")
