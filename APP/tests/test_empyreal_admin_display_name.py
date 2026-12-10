"""Regression for the subpath rename: the old clan name appears nowhere in tracked text.

Owner rulings: 2026-10-24 (the subpath is not named after the clan) and
2026-11-30 (no mention of the old clan name in subpaths, anywhere).

The scan reads tracked files with git, the Bible copy included, and checks paths
and contents case-insensitively. The pattern is assembled from pieces so this
file does not match itself.
"""
import json
import re
import subprocess
from pathlib import Path

from non_sphere_authority.owner_subpaths import load_owner_subpaths

APP = Path(__file__).resolve().parents[1]
ROOT = APP.parent
SUBPATH_ID = "tianxia.subpath.qi.empyreal_administrator"
PACK_ID = "tianxia.owner.subpaths.empyreal_administrator"
FEATURE_SUFFIXES = (
    "court_beneath_the_colorless_star",
    "court_of_duty",
    "edict_of_shared_purpose",
    "empyreal_investiture",
    "white_sun_judgment",
)
FEATURE_IDS = {SUBPATH_ID + ".feature." + name for name in FEATURE_SUFFIXES}
OWNER_DOCUMENT = APP / "non_sphere_authority/authority/owner_subpaths.d/empyreal_administrator.json"
OLD_NAME = re.compile("|".join([r"cai[ _-]?" + "clan", r"\bcai" + "_"]), re.IGNORECASE)
PLAYER_FILES = [
    APP / "authority/typed_mechanics/player_text.json",
    APP / "authority/typed_mechanics/rules_text.json",
    APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json",
]


def _tracked_files():
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True
    ).stdout.decode("utf-8")
    return [p for p in out.split("\0") if p]


def _tracked_text_hits():
    hits = []
    for rel in _tracked_files():
        if OLD_NAME.search(rel):
            hits.append("path: " + rel)
    grep = subprocess.run(
        ["git", "grep", "-n", "-I", "-i", "-E", OLD_NAME.pattern, "--", "."],
        cwd=ROOT, capture_output=True, text=True,
    )
    if grep.returncode not in (0, 1):
        raise AssertionError("git grep failed: " + grep.stderr)
    hits.extend(line for line in grep.stdout.splitlines() if line)
    return hits


def test_tracked_text_and_paths_never_name_the_old_clan():
    hits = _tracked_text_hits()
    assert hits == [], "\n".join(hits[:20])


def test_subpath_pack_and_feature_ids_are_the_new_ones():
    rows, _ = load_owner_subpaths(APP)
    row = next(r for r in rows if r["canonical_id"] == SUBPATH_ID)
    assert {f["canonical_id"] for f in row["feature_progression"]} == FEATURE_IDS
    document = json.loads(OWNER_DOCUMENT.read_text(encoding="utf-8"))
    assert document["pack_id"] == PACK_ID


def test_player_visible_name_is_empyreal_administrator():
    rows, _ = load_owner_subpaths(APP)
    row = next(r for r in rows if r["canonical_id"] == SUBPATH_ID)
    assert row["display_name"] == "Empyreal Administrator"
    owner_texts = [row["display_name"], *row.get("aliases", [])]
    owner_texts += [f["display_name"] for f in row["feature_progression"]]
    owner_texts += [f["source_markdown"] for f in row["feature_progression"]]
    assert not any(OLD_NAME.search(t) for t in owner_texts)
    for path in PLAYER_FILES:
        assert not OLD_NAME.search(path.read_text(encoding="utf-8")), path.name
