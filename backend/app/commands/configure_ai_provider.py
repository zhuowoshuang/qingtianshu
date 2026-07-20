"""Safely update and, when required, re-key one platform LLM configuration."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from cryptography.fernet import Fernet

from app.core.config import ApiKeyCryptoError, decrypt_api_key, encrypt_api_key, settings
from app.db.session import SessionLocal
from app.models.api_config import ApiConfig

_MODEL_PATTERN = re.compile(r"^[A-Za-z0-9._:/-]{1,120}$")


def _validate_url(value: str) -> str:
    parsed = urlparse(value)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError("平台 AI Base URL 必须是有效的 HTTPS 地址")
    return value.rstrip("/")


def _database_path() -> Path | None:
    prefix = "sqlite:///"
    if not settings.DATABASE_URL.lower().startswith(prefix):
        return None
    raw = settings.DATABASE_URL[len(prefix):]
    path = Path(raw)
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()
    return path


def _backup_sqlite() -> Path | None:
    source_path = _database_path()
    if source_path is None or not source_path.exists():
        return None
    backup_dir = source_path.parent / "tmp" / "provider-config-backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    target = backup_dir / f"{source_path.stem}.before-ai-provider-{datetime.now():%Y%m%dT%H%M%S}.db"
    with sqlite3.connect(source_path) as source, sqlite3.connect(target) as destination:
        source.backup(destination)
    return target


def _decrypt_with_legacy_secret(ciphertext: str, secret_file: Path) -> str:
    secret = secret_file.read_text(encoding="utf-8").strip()
    if len(secret) < 32:
        raise ValueError("旧密钥文件内容无效")
    fernet_key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest())
    return Fernet(fernet_key).decrypt(ciphertext.encode()).decode()


def configure(*, provider: str, base_url: str, model: str, legacy_secret_file: Path | None) -> dict[str, str | bool | None]:
    base_url = _validate_url(base_url)
    if not _MODEL_PATTERN.fullmatch(model):
        raise ValueError("模型名称格式无效")
    backup = _backup_sqlite()
    db = SessionLocal()
    try:
        item = db.query(ApiConfig).filter(ApiConfig.provider == provider).first()
        if item is None:
            raise RuntimeError(f"平台配置 {provider} 不存在；请先通过管理后台安全录入 API Key")
        if not item.api_key:
            raise RuntimeError(f"平台配置 {provider} 缺少 API Key；请先通过管理后台安全录入")
        rekeyed = False
        try:
            decrypt_api_key(item.api_key)
        except ApiKeyCryptoError:
            if legacy_secret_file is None:
                raise RuntimeError("现有 API Key 无法解密，必须提供旧密钥文件进行安全重新加密")
            plaintext = _decrypt_with_legacy_secret(item.api_key, legacy_secret_file)
            item.api_key = encrypt_api_key(plaintext)
            rekeyed = True
        extra = {}
        if item.config_json:
            try:
                parsed = json.loads(item.config_json)
                if isinstance(parsed, dict):
                    extra.update(parsed)
            except json.JSONDecodeError:
                pass
        extra["model"] = model
        item.base_url = base_url
        item.config_json = json.dumps(extra, ensure_ascii=False, separators=(",", ":"))
        item.is_enabled = True
        db.commit()
        return {
            "provider": provider,
            "base_url": base_url,
            "model": model,
            "rekeyed": rekeyed,
            "backup": str(backup) if backup else None,
        }
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Configure one encrypted platform AI provider")
    parser.add_argument("--provider", default="deepseek")
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--legacy-secret-file", type=Path)
    args = parser.parse_args()
    result = configure(
        provider=args.provider.strip().lower(),
        base_url=args.base_url.strip(),
        model=args.model.strip(),
        legacy_secret_file=args.legacy_secret_file,
    )
    # This output is intentionally metadata-only. The API Key is never printed.
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
