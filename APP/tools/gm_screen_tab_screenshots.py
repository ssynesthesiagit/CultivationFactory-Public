"""Load a character package into the GM Screen headlessly and screenshot all 18 sheet tabs.

Usage:
    ../.venv/bin/python tools/gm_screen_tab_screenshots.py --gm-screen-dir <unzipped GMScreen dir> \
        --package <character package zip> --out <folder> [--browser /usr/bin/brave]

Playwright's bundled browser is not installed on this machine; Brave works via
executable_path. Tab labels follow the package's GM_Screen_Tab_Expectation_Manifest.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

LABELS = [
    "Overview / Core Stats", "Leveling Ledger", "Background & Origin", "Paths & Subpaths", "Aspects & Talents",
    "Insights", "Actions", "Forged Techniques", "Martial Manuals / Recorded Arts",
    "Immortal Arts", "Foundation", "Method", "Companions, Spirits & Beasts", "Equipment",
    "Resources, States & Suppression", "Dao & I Ching", "Diagnostics",
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--gm-screen-dir", required=True)
    parser.add_argument("--package", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--browser", default="/usr/bin/brave")
    args = parser.parse_args()
    from playwright.sync_api import sync_playwright

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    index = Path(args.gm_screen_dir) / "index.html"
    found: dict[str, str] = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.browser, args=["--no-sandbox", "--disable-gpu"])
        page = browser.new_page(viewport={"width": 1500, "height": 1000})
        page.goto(index.as_uri())
        page.wait_for_timeout(1500)
        page.set_input_files("#packageFileInput", args.package)
        page.wait_for_timeout(5000)
        page.click('button.tab-button[data-tab="fight"]')
        page.wait_for_timeout(2000)
        page.screenshot(path=str(out / "00_character_viewer.jpg"), type="jpeg", quality=60)
        for index_number, label in enumerate(LABELS, 1):
            locator = page.get_by_role("button", name=label, exact=True)
            if locator.count() == 0:
                locator = page.get_by_text(label, exact=True)
            if locator.count() == 0:
                found[label] = "NOT FOUND"
                continue
            locator.first.scroll_into_view_if_needed()
            locator.first.click()
            page.wait_for_timeout(700)
            filename = f"{index_number:02d}_{re.sub(r'[^a-z0-9]+', '_', label.lower()).strip('_')}.jpg"
            page.screenshot(path=str(out / filename), type="jpeg", quality=60)
            found[label] = filename
        browser.close()
    print(json.dumps(found, indent=1))
    return 0 if all(value.endswith(".jpg") for value in found.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
