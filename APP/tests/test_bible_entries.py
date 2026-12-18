"""Every mechanic source.path citation resolves in-repo or is allowlisted (COVSRCPATH1).

The source-path check must inspect the complete authority and its cited files.
Some citations point to private source documents omitted from the public export,
so this corpus-wide check must stay private; synthetic paths cannot verify it.
"""
from __future__ import annotations

import json
from functools import cache

from non_aspect_authority import subpath_excerpts as sx

# source.path files that legitimately live outside this repo (COVSRCPATH1):
# one entry per path, with the reason. Everything else must resolve in-repo;
# a missing in-repo path is a finding, not an allowlist candidate.
SOURCE_PATH_ALLOWLIST: dict[str, str] = {}

# source.path files known unresolved today. Empty: every mechanic's citation now
# resolves in-repo after BIBLEPATHS1 repointed the last pre-Bible print compendia
# to the pinned Bible. This is NOT an allowlist: the test fails if the unresolved
# set differs from this set in either direction, so a new stale citation fails
# the test and a completed rebind forces the entry's removal (COVSRCPATH1F1).
SOURCE_PATH_KNOWN_UNRESOLVED: dict[str, str] = {}


@cache
def _mechanics() -> dict:
    # Both tests read the same generated authority; neither mutates it.
    return json.loads(
        (sx.APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_bytes()
    )["mechanics"]


def _source_path_exists(rel: str) -> bool:
    if (sx.APP / rel).is_file():
        return True
    # Bare filenames are cited without their directory; the service joins
    # them under non_aspect_authority/authority/
    # (non_aspect_authority/service.py: `authority_root / row["index_file"]`).
    return "/" not in rel and (sx.APP / "non_aspect_authority/authority" / rel).is_file()


def test_every_mechanic_source_path_exists_or_is_allowlisted() -> None:
    # Inspect all cited files in the full corpus, including private sources.
    mechanics = _mechanics()
    assert mechanics, "typed authority carries no mechanics"
    by_path: dict[str, list[str]] = {}
    for mechanic_id, row in mechanics.items():
        path = (row.get("source") or {}).get("path")
        if not path:
            continue
        by_path.setdefault(path, []).append(mechanic_id)
    stale = sorted(set(SOURCE_PATH_ALLOWLIST) - set(by_path))
    assert not stale, f"allowlist paths no mechanic cites any more: {stale}"
    unresolved = {
        path: sorted(ids)
        for path, ids in sorted(by_path.items())
        if path not in SOURCE_PATH_ALLOWLIST and not _source_path_exists(path)
    }
    unexpected = {p: ids for p, ids in unresolved.items() if p not in SOURCE_PATH_KNOWN_UNRESOLVED}
    assert not unexpected, "mechanic source.path files missing from the repo: " + "; ".join(
        f"{path} ({len(ids)} mechanics, e.g. {', '.join(ids[:3])})"
        for path, ids in unexpected.items()
    )
    fixed = sorted(set(SOURCE_PATH_KNOWN_UNRESOLVED) - set(unresolved))
    assert not fixed, (
        "known-unresolved source.path now resolves or is no longer cited; "
        f"remove it from SOURCE_PATH_KNOWN_UNRESOLVED: {fixed}"
    )


def test_forge_marks_carry_typed_forms() -> None:
    mechanics = _mechanics()

    hammer = mechanics["BLACKSMITH_BASE_HAMMER_THE_MARK"]
    mark = next(e for e in hammer["effects"] if e.get("type") == "mark")
    assert mark.get("mark") == "Forge Mark" and mark.get("stacking") == "PB", (
        "Hammer the Mark must place a counted Forge Mark capped at Proficiency Bonus"
    )
    assert mark.get("duration") == {"kind": "minutes", "amount": 1}, (
        "a Forge Mark lasts 1 minute (Aspect chassis print)"
    )
