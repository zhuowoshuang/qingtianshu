from __future__ import annotations

from pathlib import Path

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def production_compose() -> dict:
    return yaml.safe_load(
        (PROJECT_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    )


def test_production_compose_has_complete_internal_topology() -> None:
    compose = production_compose()
    services = compose["services"]

    assert set(services) >= {
        "postgres",
        "redis",
        "migrate",
        "web",
        "worker",
        "nginx",
        "cloudflared",
    }
    for service_name in ("postgres", "redis", "web", "nginx"):
        assert "ports" not in services[service_name]
    assert compose["networks"]["backend"]["internal"] is True


def test_production_compose_pins_critical_images_and_redis_aof() -> None:
    services = production_compose()["services"]

    assert services["postgres"]["image"] == "postgres:16.4-bookworm"
    assert services["redis"]["image"] == "redis:7.4.2-alpine"
    assert services["nginx"]["image"] == "nginx:1.27.3-alpine"
    assert services["cloudflared"]["image"] == "cloudflare/cloudflared:2025.2.1"
    assert services["redis"]["command"][-2:] == ["--appendfsync", "everysec"]
    assert all(
        ":latest" not in str(service.get("image", ""))
        for service in services.values()
    )


def test_web_and_worker_share_image_and_wait_for_dependencies() -> None:
    services = production_compose()["services"]

    assert services["web"]["image"] == services["worker"]["image"]
    assert services["web"]["depends_on"]["postgres"]["condition"] == "service_healthy"
    assert services["web"]["depends_on"]["redis"]["condition"] == "service_healthy"
    assert services["web"]["depends_on"]["migrate"]["condition"] == (
        "service_completed_successfully"
    )
    assert services["worker"]["depends_on"]["migrate"]["condition"] == (
        "service_completed_successfully"
    )
