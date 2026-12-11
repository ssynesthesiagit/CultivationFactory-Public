"""Every mechanic source.path citation resolves in-repo or is allowlisted (COVSRCPATH1).

Only the source.path test survives here: it is the one main added after this
file was cut as judged-dead (SDCUT2RB3 merge). It reads only the generated
authority JSON and stats the cited files, all of which ship in the public
snapshot.
"""
from __future__ import annotations

import json

from non_sphere_authority import subpath_excerpts as sx

# source.path files that legitimately live outside this repo (COVSRCPATH1):
# one entry per path, with the reason. Everything else must resolve in-repo;
# a missing in-repo path is a finding, not an allowlist candidate.
SOURCE_PATH_ALLOWLIST: dict[str, str] = {
    "LocalSources/04_spheres_talents/Tianxia_Sphere_Compendium_Latest_R0I_85Spheres.md":
        "owner-local print tree (gitignored LocalSources/), outside the repo by design",
}

# source.path files known unresolved today: pre-Bible print compendia under
# 09_RULES/Source_Text/ that were never in git, cited by mechanics whose text
# now lives in the in-repo Bible. These are NOT allowlisted as legitimate:
# they are strict expected failures. The test fails if the unresolved set
# differs from this set in either direction, so a new stale citation fails
# the test and a completed rebind forces the entry's removal (COVSRCPATH1F1).
SOURCE_PATH_KNOWN_UNRESOLVED: dict[str, str] = {
    "09_RULES/Source_Text/Tianxia_Sphere_Compendium_Latest_R0I_85Spheres.md":
        "rebind owed: cite each mechanic's in-repo Bible aspect file instead",
    "09_RULES/Source_Text/Paths/Body/Tianxia_Body_Refining_Subpath_Compendium_R8.md":
        "rebind owed: cite authority/bible/03_paths_and_subpaths/01_body_refining_subpaths.md",
    "09_RULES/Source_Text/Paths/Spirit/Tianxia_Spirit_Awakening_Tradition_Compendium_R7.md":
        "rebind owed: cite authority/bible/03_paths_and_subpaths/03_spirit_awakening_traditions.md",
}


def _source_path_exists(rel: str) -> bool:
    if (sx.APP / rel).is_file():
        return True
    # Bare filenames are cited without their directory; the service joins
    # them under non_sphere_authority/authority/
    # (non_sphere_authority/service.py: `authority_root / row["index_file"]`).
    return "/" not in rel and (sx.APP / "non_sphere_authority/authority" / rel).is_file()


def test_every_mechanic_source_path_exists_or_is_allowlisted() -> None:
    # No `pinned` fixture: this reads only the generated authority JSON and
    # stats the cited files, all of which ship in the public snapshot.
    mechanics = json.loads(
        (sx.APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_bytes()
    )["mechanics"]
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
