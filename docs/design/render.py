#!/usr/bin/env python3
"""Render the documentation diagrams from their HTML sources.

Usage:
  python docs/design/render.py

Requires Playwright (`pip install playwright`). It tries an installed Chrome
first, then falls back to Playwright's bundled Chromium.
"""
from __future__ import annotations

import os
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
OUT = ROOT.parent / "assets"
PAGES = {
    "hero": (1600, 900),
    "architecture": (1800, 1100),
    "workflow": (1800, 900),
    "modes": (1600, 950),
    "outputs": (1600, 950),
}
CHROME_CANDIDATES = [
    os.environ.get("CHROME_PATH"),
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    executable = next((p for p in CHROME_CANDIDATES if p and Path(p).exists()), None)
    with sync_playwright() as playwright:
        browser = (
            playwright.chromium.launch(executable_path=executable, headless=True)
            if executable
            else playwright.chromium.launch(headless=True)
        )
        for name, (width, height) in PAGES.items():
            page = browser.new_page(
                viewport={"width": width, "height": height},
                device_scale_factor=2,
            )
            page.goto((ROOT / f"{name}.html").resolve().as_uri(), wait_until="load")
            page.screenshot(path=str(OUT / f"{name}.png"))
            page.close()
            print(f"rendered {name}.png")
        browser.close()


if __name__ == "__main__":
    main()
