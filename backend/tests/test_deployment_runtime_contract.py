from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[2]


def test_local_start_is_real_data_and_migration_first():
    script = (ROOT / "scripts" / "start.ps1").read_text(encoding="utf-8")

    assert '$BackendPort = 8001' in script
    assert '$FrontendPort = 4101' in script
    assert '$env:MOCK_DATA = "false"' in script
    assert '$env:ADATA_USE_FIXTURES = "false"' in script
    assert "alembic upgrade head" in script
    assert "Start-Process" in script
    assert "-WindowStyle Hidden" in script
    assert ".next-prod/standalone/server.js" in script.replace("\\", "/")
    assert "node_modules/next/dist/bin/next" not in script
    assert '$env:MOCK_DATA = "true"' not in script

    for relative in ("scripts/start_backend.ps1", "scripts/start_frontend.ps1"):
        helper = (ROOT / relative).read_text(encoding="utf-8")
        assert 'MOCK_DATA = "true"' not in helper
        assert "8000" not in helper


def test_frontend_local_proxy_uses_the_same_backend_port_as_startup():
    local_env = (ROOT / "frontend" / ".env.local").read_text(encoding="utf-8")
    next_config = (ROOT / "frontend" / "next.config.js").read_text(encoding="utf-8")

    assert "NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8001" in local_env
    assert "http://127.0.0.1:8000" not in local_env
    assert '"http://127.0.0.1:8001"' in next_config


def test_production_compose_wires_ai_and_freshness_scheduler():
    compose = (ROOT / "infra" / "docker-compose.production.yml").read_text(encoding="utf-8")

    assert "AI_API_BASE_URL: ${AI_API_BASE_URL:-}" in compose
    assert "AI_API_KEY: ${AI_API_KEY:-}" in compose
    assert "AI_MODEL: ${AI_MODEL:-}" in compose
    assert '"--retry-minutes", "5"' in compose
    assert '"--hour"' not in compose
    assert '"--minute"' not in compose

    dockerfile = (ROOT / "frontend" / "Dockerfile").read_text(encoding="utf-8")
    assert "/app/.next-prod/standalone" in dockerfile
    assert "/app/.next-prod/static" in dockerfile
    assert "/app/.next/standalone" not in dockerfile


def test_production_env_template_documents_ai_without_a_secret_value():
    template = (ROOT / "infra" / ".env.production.example").read_text(encoding="utf-8")

    assert "AI_API_BASE_URL=" in template
    assert "AI_API_KEY=" in template
    assert "AI_MODEL=" in template
    assert "tokendance" not in template.lower()


def test_production_preflight_rejects_placeholder_secrets():
    preflight = (ROOT / "scripts" / "production" / "preflight.sh").read_text(encoding="utf-8")

    assert "replace_with_" in preflight
    assert "placeholder" in preflight


def test_production_backup_is_atomic_and_restore_stops_backup_writer():
    backup = (ROOT / "scripts" / "production" / "backup-now.sh").read_text(encoding="utf-8")
    deploy = (ROOT / "scripts" / "production" / "deploy.sh").read_text(encoding="utf-8")
    restore = (ROOT / "scripts" / "production" / "restore-backup.sh").read_text(encoding="utf-8")

    assert "pg_dump" in backup
    assert "pg_restore --list" in backup
    assert ".dump.tmp" in backup
    assert "sha256" in backup
    assert "postgres-backup" in restore
    assert "pg_restore --list" in restore
    assert "sha256sum -c" in restore
    assert "ALLOW_UNHASHED_BACKUP" in restore
    assert 'sh "$ROOT/scripts/production/preflight.sh"' in backup
    assert 'sh "$ROOT/scripts/production/preflight.sh"' in deploy


def test_host_backup_path_uses_the_same_base_as_compose_bind_mount():
    release_lib = (ROOT / "scripts" / "production" / "release-lib.sh").read_text(encoding="utf-8")
    backup = (ROOT / "scripts" / "production" / "backup-now.sh").read_text(encoding="utf-8")
    preflight = (ROOT / "scripts" / "production" / "preflight.sh").read_text(encoding="utf-8")

    assert "resolve_backup_dir" in release_lib
    assert "resolve_backup_dir" in backup
    assert "resolve_backup_dir" in preflight
    assert 'dirname "$ENV_FILE"' in release_lib


def test_only_caddy_publishes_production_ports():
    import yaml

    compose = yaml.safe_load((ROOT / "infra" / "docker-compose.production.yml").read_text(encoding="utf-8"))
    published = {
        name: service.get("ports", [])
        for name, service in compose["services"].items()
        if service.get("ports")
    }

    assert published == {"caddy": ["80:80", "443:443", "443:443/udp"]}


def test_scheduled_postgres_backup_verifies_and_hashes_each_dump():
    compose = (ROOT / "infra" / "docker-compose.production.yml").read_text(encoding="utf-8")

    assert 'pg_restore --list "$$tmp"' in compose
    assert 'sha256sum "$$(basename "$$final")"' in compose


def test_application_images_are_tagged_with_an_immutable_release_version():
    import yaml

    compose = yaml.safe_load((ROOT / "infra" / "docker-compose.production.yml").read_text(encoding="utf-8"))
    services = compose["services"]

    backend_image = "${QINGSHU_BACKEND_IMAGE:-qingshu/backend}:${RELEASE_VERSION:?RELEASE_VERSION is required}"
    frontend_image = "${QINGSHU_FRONTEND_IMAGE:-qingshu/frontend}:${RELEASE_VERSION:?RELEASE_VERSION is required}"
    for service_name in ("migrate", "sqlite-import", "api", "backtest-worker", "data-pipeline-scheduler"):
        assert services[service_name]["image"] == backend_image
    assert services["frontend"]["image"] == frontend_image


def test_release_preflight_requires_a_safe_non_mutable_version():
    preflight = (ROOT / "scripts" / "production" / "preflight.sh").read_text(encoding="utf-8")
    release_lib = (ROOT / "scripts" / "production" / "release-lib.sh").read_text(encoding="utf-8")
    env_template = (ROOT / "infra" / ".env.production.example").read_text(encoding="utf-8")

    assert "validate_release_version" in preflight
    assert "validate_image_repository" in preflight
    assert "RELEASE_VERSION" in preflight
    assert "latest" in release_lib
    assert "QINGSHU_BACKEND_IMAGE=" in env_template
    assert "QINGSHU_FRONTEND_IMAGE=" in env_template
    assert "RELEASE_VERSION=" in env_template


def test_deploy_creates_backup_records_release_and_rolls_back_on_failure():
    deploy = (ROOT / "scripts" / "production" / "deploy.sh").read_text(encoding="utf-8")

    assert 'sh "$ROOT/scripts/production/backup-now.sh"' in deploy
    assert "BACKUP_RESULT_FILE" in deploy
    assert "record_release" in deploy
    assert "mark_current_release" in deploy
    assert "rollback-release.sh" in deploy
    assert "trap on_deploy_exit EXIT" in deploy
    assert "alembic downgrade" not in deploy


def test_rollback_only_switches_versioned_application_images():
    rollback = (ROOT / "scripts" / "production" / "rollback-release.sh").read_text(encoding="utf-8")

    assert "CONFIRM_ROLLBACK" in rollback
    assert "TARGET_RELEASE_VERSION" in rollback
    assert "validate_release_version" in rollback
    assert "--no-build --no-deps" in rollback
    assert "wait_for_application_readiness" in rollback
    assert "mark_current_release" in rollback
    assert 'FAILED_RELEASE_VERSION="$RELEASE_VERSION"' in (ROOT / "scripts" / "production" / "deploy.sh").read_text(encoding="utf-8")
    assert '${AUTOMATIC_ROLLBACK:-0}' in rollback
    assert "FROM_RELEASE_VERSION" in rollback
    assert "alembic downgrade" not in rollback
    assert "pg_restore" not in rollback


def test_release_ledger_is_atomic_and_does_not_capture_secrets():
    release_lib = (ROOT / "scripts" / "production" / "release-lib.sh").read_text(encoding="utf-8")
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8")

    assert "validate_release_version" in release_lib
    assert "record_release" in release_lib
    assert "mark_current_release" in release_lib
    assert ".tmp" in release_lib
    assert "mv \"$tmp\" \"$record\"" in release_lib
    assert "JWT_SECRET_KEY" not in release_lib
    assert "POSTGRES_PASSWORD" not in release_lib
    assert "AI_API_KEY" not in release_lib
    assert "infra/releases/" in ignored


def test_windows_launch_scripts_are_parseable_by_powershell_51():
    for relative in ("scripts/start.ps1", "scripts/start_backend.ps1", "scripts/start_frontend.ps1"):
        path = str(ROOT / relative).replace("'", "''")
        command = (
            "$errors = $null; "
            f"[System.Management.Automation.Language.Parser]::ParseFile('{path}', [ref]$null, [ref]$errors) | Out-Null; "
            "if ($errors.Count -gt 0) { $errors | ForEach-Object { Write-Error $_.Message }; exit 1 }"
        )
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", command],
            capture_output=True,
            timeout=10,
        )
        stderr = result.stderr.decode("utf-8", errors="replace")
        assert result.returncode == 0, f"{relative} parse errors: {stderr}"
