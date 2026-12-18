"""Refresh exact-text general rider conversions without model calls or source edits.

Run this script, then build_typed_mechanics_authority.py, then the census builder.
--check verifies deterministic regeneration without writing. The converter always
rebuilds the ordinary authority with its own supplement disabled, so rerunning
does not consume already-converted output or replace other reviewers' work.
"""
from __future__ import annotations

import argparse
import collections
from pathlib import Path
import sys

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from factory_authoring.rider_pattern_conversions import conversions, encode

OUTPUT = APP / "authority/typed_mechanics/general_rider_patterns.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    from tools.build_typed_mechanics_authority import build
    from tools.typed_mechanics_helpers import source_texts

    data = conversions(build(include_general_riders=False), source_texts())
    payload = encode(data)
    counts = collections.Counter(m["pattern"] for r in data["mechanics"].values() for m in r["matches"])
    print(f"General rider conversions: {len(data['mechanics'])} mechanics; {dict(sorted(counts.items()))}")
    if args.check:
        if not OUTPUT.is_file() or OUTPUT.read_text(encoding="utf-8") != payload:
            print("General rider supplement is stale; run this script without --check.", file=sys.stderr)
            return 1
    else:
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        temporary = OUTPUT.with_suffix(".json.tmp")
        temporary.write_text(payload, encoding="utf-8")
        temporary.replace(OUTPUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
