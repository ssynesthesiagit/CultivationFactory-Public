"""Regenerate the compact ability-card digests from the owner's rules text (SOL192).

    python tools/build_tooltip_digests.py            # rewrite authority/typed_mechanics/tooltip_digests.json
    python tools/build_tooltip_digests.py --check    # exit 1 if any record's digest is stale or missing
    python tools/build_tooltip_digests.py --report   # coverage only, no write

Deterministic and model-free: see combat/tooltip_digest.py. After the owner edits rules_text.json (or
owner_text_edits.json and the authority builder), the changed records show "Summary pending" with their full text
until this tool is rerun.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from combat import tooltip_digest as td  # noqa: E402


def coverage(built: dict) -> dict:
    sections = Counter()
    records = Counter()
    for entry in built["records"].values():
        statuses = [s["status"] for s in entry["sections"]]
        sections.update(statuses)
        useful = [s for s in statuses if s != "empty"]
        if "open" in statuses:
            # Repeated or scoped facts: no compact card for (part of) this record; its complete rules show open.
            records["open_full_rules"] += 1
            continue
        records["full" if useful and all(s == "full" for s in useful)
                else "mixed" if "full" in useful else "partial" if useful else "fallback"] += 1
    return {"records": len(built["records"]), "record_status": dict(records), "section_status": dict(sections)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--report", action="store_true")
    args = parser.parse_args(argv)
    from combat.status_text import RULES_TEXT_PATH
    texts = json.loads(RULES_TEXT_PATH.read_text(encoding="utf-8"))
    built = td.build_all(texts)
    if args.check:
        try:
            current = json.loads(td.DIGESTS_PATH.read_text(encoding="utf-8"))["records"]
        except (OSError, ValueError, KeyError):
            current = {}
        stale = sorted(k for k, v in built["records"].items() if (current.get(k) or {}).get("sha") != v["sha"])
        print(json.dumps({"stale": len(stale), "examples": stale[:10]}))
        return 1 if stale else 0
    report = coverage(built)
    print(json.dumps(report, indent=1))
    if not args.report:
        td.write_digests(built, td.DIGESTS_PATH)
        print(f"wrote {td.DIGESTS_PATH.relative_to(APP)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
