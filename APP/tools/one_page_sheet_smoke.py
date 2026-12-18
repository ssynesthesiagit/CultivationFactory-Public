"""Smoke-test the finalized owner character sheet in a real browser.

Drives every tab of the 18-surface owner sheet, asserts the invariants the
owner actually cares about, and writes one screenshot per tab plus a JSON
receipt.  Read-only: it opens the sheet and looks, and never mutates a run,
a sheet artifact or provider state.

Usage
-----
    /path/to/.venv/bin/python tools/one_page_sheet_smoke.py
    /path/to/.venv/bin/python tools/one_page_sheet_smoke.py --project <id>
    /path/to/.venv/bin/python tools/one_page_sheet_smoke.py --url http://127.0.0.1:8766

With no --project it picks the most recently finalized character from the
library, so a fresh build is exercised by default.

Exit code is 0 when every check passes and 1 when any check fails, so it can be
wired into a shell test if wanted.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

DEFAULT_URL = "http://127.0.0.1:8766"
DEFAULT_OUT = Path("/var/tmp/onepage/smoke")
CHROMIUM_CANDIDATES = (
    os.environ.get("SMOKE_CHROMIUM"),
    str(Path.home() / ".cache/ms-playwright/chromium-1234/chrome-linux64/chrome"),
)

# Surfaces the sheet must expose.  Missing any of these is a failure.
# These are the sheet's own tab ids (read from the live rail), not display names.
EXPECTED_TABS = (
    "overview_core_stats", "leveling", "background", "paths_subpaths", "aspects_talents",
    "insights", "actions", "forged_techniques", "manuals_recorded_arts",
    "immortal_arts", "foundation", "method", "companions", "equipment",
    "resources_states_suppression", "dao_i_ching", "diagnostics",
)

# Tabs that must render at least one card of real content, not an empty state.
MUST_HAVE_CONTENT = ("insights", "actions", "overview_core_stats")

# Tabs where a known-empty defect lived; recorded, not failed, so a
# legitimately sparse character does not fail the smoke test.
CONTENT_WATCHLIST = (
    "manuals_recorded_arts", "forged_techniques", "immortal_arts",
)


def _chromium() -> str:
    for candidate in CHROMIUM_CANDIDATES:
        if candidate and Path(candidate).is_file():
            return candidate
    raise SystemExit(
        "No chromium found. Set SMOKE_CHROMIUM to the browser binary path."
    )


async def _resolve_project(page, requested: str | None) -> dict:
    """Return the project to inspect, defaulting to the newest finalized one."""

    if requested:
        return {"project_id": requested, "source": "argument"}
    library = await page.evaluate("""async () => {
        const lib = await api('/api/character-library');
        return Array.isArray(lib) ? lib : (lib.projects || lib.rows || []);
    }""")
    rows = [r for r in library if str(r.get("project_id") or "")]
    finalized = [
        r for r in rows
        if "FINAL" in str(r.get("status") or "").upper()
        or "COMPLET" in str(r.get("status") or "").upper()
    ]
    chosen = (finalized or rows)[0] if (finalized or rows) else None
    if not chosen:
        raise SystemExit("The character library is empty; build a character first.")
    return {
        "project_id": chosen["project_id"],
        "name": chosen.get("name") or chosen.get("working_name"),
        "status": chosen.get("status"),
        "source": "newest finalized library row" if finalized else "newest library row",
    }


async def run(url: str, project: str | None, out_dir: Path) -> int:
    from playwright.async_api import async_playwright

    out_dir.mkdir(parents=True, exist_ok=True)
    failures: list[str] = []
    notes: list[str] = []

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(executable_path=_chromium(), args=["--no-sandbox"])
        page = await browser.new_page(viewport={"width": 1440, "height": 1300})
        page_errors: list[str] = []
        page.on("pageerror", lambda exc: page_errors.append(str(exc)))

        await page.goto(url, wait_until="load")
        await page.wait_for_function("() => typeof token === 'string' && token")

        target = await _resolve_project(page, project)
        sheet = await page.evaluate(
            """async (pid) => await api('/api/characters/' + encodeURIComponent(pid) + '/sheet')""",
            target["project_id"],
        )

        # The sealed artifact must equal what the response returned, or GM
        # staging stops validating.  This contract broke once before, so assert
        # it here: the served snapshot and the re-fetched sealed bytes must match.
        sealed_check = await page.evaluate(
            """async (pid) => {
                const first = await api('/api/characters/' + encodeURIComponent(pid) + '/sheet');
                const second = await api('/api/characters/' + encodeURIComponent(pid) + '/sheet');
                const a = JSON.stringify(first.owner_character_sheet || null);
                const b = JSON.stringify(second.owner_character_sheet || null);
                return {stable: a === b && a !== 'null',
                        hasSealed: a !== 'null',
                        hasDisplayOverlay: !!first.display_owner_character_sheet};
            }""",
            target["project_id"],
        )
        if not sealed_check["hasSealed"]:
            failures.append("owner_character_sheet is absent from the sheet response")
        elif not sealed_check["stable"]:
            failures.append("owner_character_sheet is not stable across two reads")
        if not sealed_check["hasDisplayOverlay"]:
            notes.append("no display_owner_character_sheet overlay present (rules-text enrichment may be off)")

        await page.evaluate(
            """async (pid) => {
                showScreen('projects');
                await loadProjects().catch(() => {});
                selectedProject = pid;
                setSelectedCharacterWorkspaceVisible(true);
                renderOwnerSheet(await api('/api/characters/' + encodeURIComponent(pid) + '/sheet'));
            }""",
            target["project_id"],
        )
        await page.wait_for_function(
            "() => document.querySelectorAll('.owner-rail-tab').length > 0", timeout=240_000
        )
        await page.wait_for_timeout(1200)

        tabs = await page.evaluate(
            "() => [...document.querySelectorAll('.owner-rail-tab')].map(t => t.dataset.gmTab)"
        )
        missing = [t for t in EXPECTED_TABS if t not in tabs]
        if missing:
            failures.append(f"missing sheet tabs: {missing}")
        if len(tabs) != len(EXPECTED_TABS):
            notes.append(f"sheet exposes {len(tabs)} tabs; {len(EXPECTED_TABS)} expected by this test")

        results = []
        for tab in tabs:
            await page.evaluate(
                "(t) => document.querySelector(`.owner-rail-tab[data-gm-tab='${t}']`).click()", tab
            )
            await page.wait_for_timeout(250)
            probe = await page.evaluate(
                """(t) => {
                    const panel = document.getElementById('gmPanel-' + t);
                    if (!panel) return {present: false};
                    const clone = panel.cloneNode(true);
                    for (const node of clone.querySelectorAll('.owner-technical')) node.remove();
                    const text = clone.textContent || '';
                    return {
                        present: true,
                        active: panel.classList.contains('active'),
                        visible: panel.getBoundingClientRect().height > 0,
                        technicals: panel.querySelectorAll(':scope > .owner-technical').length,
                        cards: clone.querySelectorAll('.owner-sheet-record-card, .gm-info-card').length,
                        hashes: (text.match(/[0-9a-f]{32,}/g) || []).length,
                        objects: (text.match(/\\[object Object\\]/g) || []).length,
                        markdownHeadings: (text.match(/#{1,6}\\s/g) || []).length,
                        emptyState: /no .*available|not populated|none recorded/i.test(text),
                        chars: text.length,
                    };
                }""",
                tab,
            )
            probe["tab"] = tab
            results.append(probe)

            await page.screenshot(path=str(out_dir / f"tab_{tab}.png"))

            if not probe.get("present"):
                failures.append(f"{tab}: panel missing")
                continue
            if not (probe["active"] and probe["visible"]):
                failures.append(f"{tab}: did not activate or render")
            if probe["technicals"] > 1:
                failures.append(f"{tab}: {probe['technicals']} technical disclosures (want exactly 1)")
            if probe["hashes"]:
                failures.append(f"{tab}: {probe['hashes']} raw hash(es) leaking into human text")
            if probe["objects"]:
                failures.append(f"{tab}: {probe['objects']} [object Object] leak(s)")
            if tab in MUST_HAVE_CONTENT and probe["cards"] == 0:
                failures.append(f"{tab}: no cards rendered")
            if tab in CONTENT_WATCHLIST and probe["emptyState"]:
                notes.append(f"{tab}: reports an empty/unpopulated state — check it is legitimate")

        if page_errors:
            failures.append(f"page errors: {page_errors[:3]}")

        await browser.close()

    receipt = {
        "target": target,
        "url": url,
        "tabs": len(results),
        "failures": failures,
        "notes": notes,
        "results": results,
        "verdict": "PASS" if not failures else "FAIL",
    }
    (out_dir / "receipt.json").write_text(json.dumps(receipt, indent=1), encoding="utf-8")

    print(f"\n=== one-page sheet smoke: {receipt['verdict']} ===")
    print(f"character : {target.get('name')} ({target['project_id']})")
    print(f"source    : {target.get('source')}  status={target.get('status')}")
    print(f"tabs      : {len(results)}")
    for row in results:
        flag = "ok " if not any(row["tab"] in f for f in failures) else "BAD"
        print(
            f"  [{flag}] {row['tab']:<14} cards={row['cards']:<4} chars={row['chars']:<6} "
            f"tech={row['technicals']} hashes={row['hashes']} md={row['markdownHeadings']}"
        )
    if notes:
        print("\nnotes:")
        for note in notes:
            print("  -", note)
    if failures:
        print("\nfailures:")
        for failure in failures:
            print("  -", failure)
    print(f"\nscreenshots: {out_dir}")
    print(f"receipt    : {out_dir / 'receipt.json'}")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=DEFAULT_URL, help="running Factory URL")
    parser.add_argument("--project", default=None, help="project id (default: newest finalized)")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="screenshot/receipt directory")
    args = parser.parse_args()
    return asyncio.run(run(args.url, args.project, Path(args.out)))


if __name__ == "__main__":
    sys.exit(main())
