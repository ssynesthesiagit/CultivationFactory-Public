"""Check the display catalogs against the installed source Bible, not exported evidence."""
import html
import json
import re
from pathlib import Path

import pytest

from canonical_catalog.service import CanonicalCatalogAuthorityService
from combat.typed_numbers import authority_mechanics
from factory_authoring.record_display import present_records
from non_aspect_authority.service import NonAspectAuthorityService
from non_aspect_authority.subpath_excerpts import subpath_excerpt
from tools.rebuild_subpath_excerpts import AUTHORITY, BIBLE_INDEX, INDEX_EXCERPTS, OWNER_EXCERPTS, bible_entries, build_excerpts

APP = Path(__file__).resolve().parents[1]
EMPYREAL = "tianxia.subpath.qi.empyreal_administrator"
_CATALOGS = ("subpath_index_excerpts.json", "owner_subpath_excerpts.json")


def _require_bible_and_catalogs():
    """Run only where every file these tests read is installed.

    The public snapshot ships the pinned Bible (PIN.txt) but not the owner
    excerpt catalog, and scrambles catalog prose, so the byte-equality and
    live-lookup checks below cannot run there at full strength.
    """
    authority = APP / "non_aspect_authority/authority"
    if not (APP / "authority/bible/PIN.txt").is_file() or not all((authority / name).is_file() for name in _CATALOGS):
        pytest.skip("The public snapshot does not include the installed Bible excerpt catalogs")


def test_subpath_display_catalogs_match_pinned_bible_sections():
    bible = APP / "authority/bible"
    _require_bible_and_catalogs()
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
    assert rebuilt_owner[EMPYREAL].startswith("## Empyreal Administrator\n")
    assert all(installed_owner.values())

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


def test_every_typed_subpath_and_tradition_row_resolves_to_a_bible_excerpt():
    """Every typed subpath/tradition row resolves through the game's excerpt lookup.

    The test above checks the catalogs against the Bible; this checks the
    reverse direction: a typed row added without a catalog entry (or a split
    whose parent lost its entry) would otherwise slip through.
    """
    _require_bible_and_catalogs()
    # A split ability shares its parent feature's printed source (the builder
    # stamps split_of on the child), and the catalog is keyed by the parent,
    # so the child's excerpt is its parent's.
    rows = sorted(
        (record_id, record.get("split_of") or record_id)
        for record_id, record in authority_mechanics().items()
        if record_id.startswith(("tianxia.subpath.", "tianxia.tradition."))
    )
    assert rows, "typed authority carries no subpath/tradition rows"
    for record_id, excerpt_id in rows:
        assert subpath_excerpt(excerpt_id), record_id


def test_generated_progression_index_matches_bible_headings():
    """The engine reads the generated index, so it must not go stale against the Bible."""
    _require_bible_and_catalogs()
    index_path = APP / AUTHORITY / BIBLE_INDEX
    if not index_path.is_file():
        pytest.skip("The public snapshot does not include the generated Bible progression index")
    installed = json.loads(index_path.read_bytes())["entries"]
    assert installed == bible_entries(APP / "authority/bible")


def test_every_path_subpath_and_aspect_card_is_the_opening_of_its_own_section():
    """A creation card without its printed opening leaves the player choosing by name alone."""
    _require_bible_and_catalogs()
    authority = NonAspectAuthorityService(root_dir=APP)
    choices = [
        (row["display_name"], {"choice_id": row["path_id"], "content_type": "path", "ns1r_authority": row})
        for row in authority.path_catalog()["records"]
    ]
    choices += [
        (row["display_name"], {"choice_id": row["canonical_id"], "content_type": row["option_type"]})
        for row in authority.subpath_catalog()["records"]
    ]
    choices += [
        (row["display_name"], {
            "choice_id": row["canonical_aspect_id"], "content_type": "aspect",
            "source_reference": row["source_reference"],
        })
        for row in CanonicalCatalogAuthorityService(APP).list_aspects()["records"]
    ]
    assert choices
    for name, choice in choices:
        card = present_records(choice)["player_card"]["html"]
        title, _, body = card.partition("</h3>")
        assert name in html.unescape(title), name
        assert re.sub(r"<[^>]+>", "", body).strip(), name
