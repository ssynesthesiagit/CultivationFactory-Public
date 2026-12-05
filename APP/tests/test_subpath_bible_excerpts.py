"""Check the display catalogs against the installed source Bible, not exported evidence."""
import json
from pathlib import Path

import pytest

from tools.rebuild_subpath_excerpts import AUTHORITY, INDEX_EXCERPTS, OWNER_EXCERPTS, build_excerpts

APP = Path(__file__).resolve().parents[1]
CAI = "tianxia.subpath.qi.cai_clan_empyreal_administrator"


def test_subpath_display_catalogs_match_pinned_bible_sections():
    bible = APP / "authority/bible"
    if not (bible / "PIN.txt").is_file():
        pytest.skip("The public snapshot does not include the pinned source Bible")
    rebuilt_index, rebuilt_owner = build_excerpts(APP)
    installed_index = json.loads((APP / AUTHORITY / INDEX_EXCERPTS).read_bytes())
    installed_owner = json.loads((APP / AUTHORITY / OWNER_EXCERPTS).read_bytes())
    for installed, rebuilt in ((installed_index, rebuilt_index), (installed_owner, rebuilt_owner)):
        assert installed.keys() == rebuilt.keys()
        for record_id, excerpt in rebuilt.items():
            assert installed[record_id] == excerpt, record_id
    # The original 352 are a subset of the full live catalog.
    assert len(installed_index) == 156 + 780
    assert len(installed_owner) == 1 + 5

    qi = (bible / "03_paths_and_subpaths/02_qi_cultivation_subpaths.md").read_bytes().decode()
    if not rebuilt_owner[CAI]:
        assert "## Cai Clan Empyreal Administrator\n" in qi, f"{CAI}: known: awaiting re-pin"
    else:
        assert rebuilt_owner[CAI].startswith("## Empyreal Administrator\n")
    assert all(text for key, text in installed_owner.items() if key != CAI)

    # Check both boundary modes independently of the rebuild: the lead block
    # ends at its first child; a feature includes its children, not its sibling.
    entry = "tianxia.subpath.qi.five_elements_cultivator"
    lead = qi.index("\n### Five Elements Cultivator\n") + 1
    child = qi.index("\n#### Elemental Alignment\n", lead)
    assert installed_index[entry] == qi[lead:child].rstrip("\n")
    feature = "tianxia.subpath.qi.spear_meridian_cultivator.feature.nine_gate_exploitation"
    start = qi.index("#### CL10 — Nine-Gate Exploitation\n")
    stop = qi.index("\n#### CL14 — Heaven-Piercing Spear Road\n", start)
    lines = qi[start:stop].splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    if lines and lines[-1].strip() == "---":
        lines.pop()
    while lines and not lines[-1].strip():
        lines.pop()
    assert installed_index[feature] == "\n".join(lines)
