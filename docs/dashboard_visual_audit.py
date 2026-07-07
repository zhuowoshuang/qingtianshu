"""Dashboard visual audit helper.

Usage:
  set DASHBOARD_AUDIT_USER=admin
  set DASHBOARD_AUDIT_PASS=...
  python docs/dashboard_visual_audit.py baseline
  python docs/dashboard_visual_audit.py final

The script:
  - logs in through the real backend auth API
  - injects the authenticated localStorage state into the frontend origin
  - captures dashboard screenshots at multiple viewport sizes
  - captures one regression screenshot for shared PageShell pages
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Iterable

import requests
from playwright.sync_api import ConsoleMessage, Page, sync_playwright


ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS_DIR = ROOT / "docs" / "screenshots"
FRONTEND_BASE = os.environ.get("DASHBOARD_AUDIT_FRONTEND", "http://127.0.0.1:4101")
BACKEND_BASE = os.environ.get("DASHBOARD_AUDIT_BACKEND", "http://127.0.0.1:8000")
VIEWPORTS = [
    ("1536", 1536, 960),
    ("1440", 1440, 900),
    ("1280", 1280, 800),
    ("1024", 1024, 768),
    ("390", 390, 844),
]
REGRESSION_PAGES = [
    ("signals", "/signals"),
    ("stocks", "/stocks"),
    ("pools", "/pools"),
    ("reports", "/reports"),
    ("backtest", "/backtest"),
    ("free-stocks", "/free-stocks"),
]


def require_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"Missing required environment variable: {name}")
    return value


def login() -> dict:
    identifier = require_env("DASHBOARD_AUDIT_USER")
    password = require_env("DASHBOARD_AUDIT_PASS")
    response = requests.post(
        f"{BACKEND_BASE}/api/auth/login",
        json={"identifier": identifier, "password": password},
        timeout=15,
    )
    response.raise_for_status()
    data = response.json()
    return {
        "token": data["access_token"],
        "user": {
            "username": data["username"],
            "phone": data.get("phone"),
            "user_id": data.get("user_id"),
            "display_name": data["display_name"],
            "role": data["role"],
        },
    }


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def wait_dashboard_ready(page: Page) -> None:
    page.goto(f"{FRONTEND_BASE}/dashboard", wait_until="domcontentloaded")
    for attempt in range(6):
        page.wait_for_timeout(1500)
        page.wait_for_load_state("networkidle", timeout=30000)
        page.wait_for_timeout(1200)
        body_text = page.locator("body").inner_text(timeout=5000)
        if "加载中..." not in body_text and "今日投研驾驶舱" in body_text:
            return
        if attempt < 5:
            page.reload(wait_until="domcontentloaded")
    raise RuntimeError("Dashboard did not finish rendering before capture")


def capture_dashboard(page: Page, prefix: str, width_label: str, full_page: bool) -> Path:
    suffix = "full" if full_page else "viewport"
    path = ARTIFACTS_DIR / f"{prefix}-{width_label}-{suffix}.png"
    page.screenshot(path=str(path), full_page=full_page)
    return path


def inject_auth(page: Page, auth_state: dict) -> None:
    token = auth_state["token"]
    user_json = json.dumps(auth_state["user"], ensure_ascii=False)
    page.add_init_script(
        f"""
        (() => {{
          window.localStorage.setItem('token', {json.dumps(token)});
          window.localStorage.setItem('user', {json.dumps(user_json)});
        }})();
        """
    )


def collect_page_metrics(page: Page) -> dict:
    return page.evaluate(
        """() => {
          const header = document.querySelector('header, main, body');
          const inputs = Array.from(document.querySelectorAll('input'))
            .map((node) => ({
              placeholder: node.getAttribute('placeholder') || '',
              type: node.getAttribute('type') || '',
            }));
          const searchCount = inputs.filter((item) => item.placeholder.includes('搜索股票')).length;
          return {
            title: document.title,
            width: window.innerWidth,
            height: window.innerHeight,
            scrollWidth: document.documentElement.scrollWidth,
            searchCount,
            bodyText: document.body.innerText.slice(0, 500),
            cardCount: document.querySelectorAll('section').length,
          };
        }"""
    )


def capture_regression_pages(auth_state: dict, prefix: str) -> list[Path]:
    captured: list[Path] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        page = context.new_page()
        inject_auth(page, auth_state)
        for name, route in REGRESSION_PAGES:
            page.goto(f"{FRONTEND_BASE}{route}", wait_until="domcontentloaded")
            for attempt in range(4):
                page.wait_for_timeout(1200)
                page.wait_for_load_state("networkidle", timeout=30000)
                body_text = page.locator("body").inner_text(timeout=5000)
                if "加载中..." not in body_text:
                    break
                if attempt < 3:
                    page.reload(wait_until="domcontentloaded")
            out_path = ARTIFACTS_DIR / f"{prefix}-{name}-regression.png"
            page.screenshot(path=str(out_path), full_page=False)
            captured.append(out_path)
        browser.close()
    return captured


def run(prefix: str) -> None:
    ensure_dir(ARTIFACTS_DIR)
    auth_state = login()
    console_messages: list[str] = []
    failed_requests: list[str] = []
    metrics: list[dict] = []
    captured_paths: list[str] = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        for width_label, width, height in VIEWPORTS:
            context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
            page = context.new_page()

            page.on("console", lambda msg: console_messages.append(f"{msg.type}: {msg.text}"))
            page.on(
                "response",
                lambda response: failed_requests.append(f"{response.status} {response.url}")
                if response.status >= 400
                else None,
            )

            inject_auth(page, auth_state)
            wait_dashboard_ready(page)
            metrics.append({"viewport": width_label, **collect_page_metrics(page)})

            captured_paths.append(str(capture_dashboard(page, prefix, width_label, False)))
            if width_label != "390":
                captured_paths.append(str(capture_dashboard(page, prefix, width_label, True)))
            context.close()

        browser.close()

    for path in capture_regression_pages(auth_state, prefix):
        captured_paths.append(str(path))

    report = {
        "prefix": prefix,
        "frontend": FRONTEND_BASE,
        "backend": BACKEND_BASE,
        "captured_paths": captured_paths,
        "metrics": metrics,
        "console_messages": console_messages,
        "failed_requests": failed_requests,
    }
    report_path = ARTIFACTS_DIR / f"{prefix}-report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(report_path)
    for item in captured_paths:
        print(item)


def main(argv: Iterable[str]) -> None:
    args = list(argv)
    prefix = args[1] if len(args) > 1 else "dashboard-baseline"
    run(prefix)


if __name__ == "__main__":
    main(sys.argv)
