"""Provision the first production administrator without persisting plaintext secrets."""
from __future__ import annotations

import os
import re

from sqlalchemy import or_

from app.api.auth import hash_password
from app.core.config import settings
from app.db.session import SessionLocal
from app.models.user import User


def _validate_password(password: str) -> None:
    if (
        len(password) < 12
        or not re.search(r"[A-Z]", password)
        or not re.search(r"[a-z]", password)
        or not re.search(r"\d", password)
    ):
        raise RuntimeError(
            "INITIAL_ADMIN_PASSWORD must be at least 12 characters and contain upper, lower and numeric characters"
        )


def provision_admin(*, user_id: str, phone: str, password: str, display_name: str = "系统管理员") -> User:
    if settings.APP_ENV != "production":
        raise RuntimeError("provision_admin is restricted to APP_ENV=production")
    user_id = user_id.strip()
    phone = re.sub(r"\s+", "", phone)
    if not 2 <= len(user_id) <= 32 or re.search(r"[<>{}'\";\\]", user_id):
        raise RuntimeError("INITIAL_ADMIN_USER_ID is invalid")
    if not re.fullmatch(r"(?:\+?86)?1\d{10}", phone):
        raise RuntimeError("INITIAL_ADMIN_PHONE must be a valid mainland China mobile number")
    _validate_password(password)

    db = SessionLocal()
    try:
        matches = db.query(User).filter(or_(User.username == user_id, User.user_id == user_id, User.phone == phone)).all()
        if len(matches) > 1:
            raise RuntimeError("user id and phone belong to different existing accounts")
        user = matches[0] if matches else User(username=user_id, user_id=user_id)
        user.username = user_id
        user.user_id = user_id
        user.phone = phone
        user.display_name = display_name.strip() or "系统管理员"
        user.password_hash = hash_password(password)
        user.role = "admin"
        user.status = "active"
        user.is_active = True
        if user.id is None:
            db.add(user)
        db.commit()
        db.refresh(user)
        return user
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def main() -> int:
    required = {
        "INITIAL_ADMIN_USER_ID": os.getenv("INITIAL_ADMIN_USER_ID", ""),
        "INITIAL_ADMIN_PHONE": os.getenv("INITIAL_ADMIN_PHONE", ""),
        "INITIAL_ADMIN_PASSWORD": os.getenv("INITIAL_ADMIN_PASSWORD", ""),
    }
    missing = [name for name, value in required.items() if not value]
    if missing:
        raise RuntimeError(f"missing transient environment variables: {', '.join(missing)}")
    user = provision_admin(
        user_id=required["INITIAL_ADMIN_USER_ID"],
        phone=required["INITIAL_ADMIN_PHONE"],
        password=required["INITIAL_ADMIN_PASSWORD"],
        display_name=os.getenv("INITIAL_ADMIN_DISPLAY_NAME", "系统管理员"),
    )
    print(f"production administrator provisioned: id={user.id}, user_id={user.user_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
