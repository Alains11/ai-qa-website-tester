"""Playwright browser driver (optional, lazily imported)."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def playwright_available() -> bool:
    try:
        import playwright  # noqa: F401
    except ImportError:
        return False
    return True


def capture_screenshots(url: str, output_dir: Path) -> list[Path]:
    """Capture desktop/mobile screenshots; requires the browser extra."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "Playwright not installed. Run: pip install -e '.[browser]' "
            "&& playwright install chromium"
        ) from exc
    output_dir.mkdir(parents=True, exist_ok=True)
    shots: list[Path] = []
    viewports: list[dict[str, Any]] = [
        {"name": "desktop", "width": 1280, "height": 800},
        {"name": "mobile", "width": 390, "height": 844},
    ]
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for vp in viewports:
            page = browser.new_page(viewport={"width": vp["width"], "height": vp["height"]})
            page.goto(url)
            path = output_dir / f"{vp['name']}.png"
            page.screenshot(path=str(path))
            shots.append(path)
            page.close()
        browser.close()
    return shots
