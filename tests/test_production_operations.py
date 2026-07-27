from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import sys
import threading


ROOT = Path.cwd()


class _SmokeHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        payloads = {
            "/health": {"status": "ok"},
            "/ready": {
                "status": "ready",
                "checks": {"database": True, "schema": True, "redis": True},
            },
            "/demo": "<!doctype html><html><body>清数智算</body></html>",
            "/api/v1/stocks/search?q=300750.SZ&limit=3": {
                "items": [{"symbol": "300750.SZ"}],
                "query": "300750.SZ",
            },
            "/api/v1/stocks/300750.SZ/score-card": {
                "symbol": "300750.SZ",
                "data_as_of": "2026-07-24",
            },
            "/api/v1/dashboard/today": {
                "market_date": "2026-07-24",
                "indices": [],
            },
        }
        body = payloads.get(self.path)
        if body is None:
            self.send_response(404)
            self.end_headers()
            return
        encoded = (
            body.encode("utf-8")
            if isinstance(body, str)
            else json.dumps(body).encode("utf-8")
        )
        self.send_response(200)
        self.send_header(
            "Content-Type",
            "text/html; charset=utf-8"
            if isinstance(body, str)
            else "application/json",
        )
        self.send_header("X-Request-ID", "smoke-request-id")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def log_message(self, format: str, *args: object) -> None:
        del format, args


def test_production_smoke_checks_public_contracts() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _SmokeHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts" / "production_smoke.py"),
                "--base-url",
                f"http://127.0.0.1:{server.server_port}",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=20,
        )
    finally:
        server.shutdown()
        thread.join(timeout=5)

    assert result.returncode == 0, result.stderr
    assert "6/6 checks passed" in result.stdout
    assert "300750.SZ" in result.stdout


def test_production_scripts_keep_database_restore_non_destructive() -> None:
    backup = (ROOT / "scripts" / "backup_postgres.ps1").read_text("utf-8")
    restore = (ROOT / "scripts" / "restore_postgres.ps1").read_text("utf-8")
    deploy = (ROOT / "scripts" / "deploy_lighthouse.ps1").read_text("utf-8")

    assert "pg_dump" in backup
    assert "qingshu_restore_check_" in restore
    assert "pg_restore" in restore
    assert "DROP DATABASE" in restore
    assert "DROP DATABASE qingshu" not in restore
    assert "git archive" in deploy
    assert '[string]$RemoteRoot = "/opt/qingshu"' in deploy
    assert '$RemoteRoot/releases' in deploy
    assert "chmod 600 /opt/qingshu/.env" in deploy
    assert "docker compose" in deploy
    assert "rm -rf /opt/qingshu" not in deploy
