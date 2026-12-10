"""Reader checks for bible_entries / bible_gaps on the real pinned Bible (BIBLEENTRIES1).

Only entry names and line numbers are copied here; spans, hashes and fields are
always read back from the pinned Bible itself.
"""
from __future__ import annotations

import json

import pytest

from non_sphere_authority import subpath_excerpts as sx

AIR = "02_aspects_of_the_dao/01_air.md"
DEATH = "02_aspects_of_the_dao/16_death.md"
BEAST = "02_aspects_of_the_dao/07_beastmastery.md"
ALCHEMY = "02_aspects_of_the_dao/02_alchemy.md"
BLACKSMITH = "02_aspects_of_the_dao/10_blacksmith.md"
VERDANT = "02_aspects_of_the_dao/76_verdant_growth.md"
INSIGHTS_1 = "05_cultivation_insights/01_path_and_general_insights.md"
INSIGHTS_2 = "05_cultivation_insights/02_aspect_cultivation_insights.md"

# source.path files that legitimately live outside this repo (COVSRCPATH1):
# one entry per path, with the reason. Everything else must resolve in-repo;
# a missing in-repo path is a finding, not an allowlist candidate.
SOURCE_PATH_ALLOWLIST: dict[str, str] = {
    "LocalSources/04_spheres_talents/Tianxia_Sphere_Compendium_Latest_R0I_85Spheres.md":
        "owner-local print tree outside the repo by design; row sha-pinned",
}


def _by_name(rel: str) -> dict[str, list[sx.BibleEntry]]:
    out: dict[str, list[sx.BibleEntry]] = {}
    for entry in sx.bible_entries(rel):
        out.setdefault(entry.name, []).append(entry)
    return out


@pytest.fixture(scope="module")
def pinned() -> None:
    if not (sx.APP / "authority/bible/PIN.txt").is_file():
        pytest.skip("The public snapshot does not include the pinned source Bible")


def test_heading_entry_reuses_bible_section(pinned) -> None:
    section = sx.bible_section(AIR, "Cutting Wind *(Cutting)*")
    entry = _by_name(AIR)["Cutting Wind"][0]
    assert (entry.line_start, entry.line_end) == (57, 58)
    assert entry.kind == "heading"
    assert entry.text == section.text
    assert entry.entry_sha256 == section.section_sha256
    assert entry.cultivation_level == 1


def test_bullet_entry_and_span_ends(pinned) -> None:
    entries = _by_name(DEATH)
    # Each span end rule on real bullets: next same-indent bullet, then heading.
    assert (entries["Grave Chill"][0].line_start, entries["Grave Chill"][0].line_end) == (57, 57)
    assert (entries["Mark for the Grave"][0].line_start, entries["Mark for the Grave"][0].line_end) == (58, 58)
    assert (entries["Rotting Grasp"][0].line_start, entries["Rotting Grasp"][0].line_end) == (59, 59)
    assert entries["Grave Chill"][0].entry_sha256


def test_group_heading_bullets_are_the_entries(pinned) -> None:
    entries = _by_name(DEATH)
    assert "Grave Chill & Mark for the Grave" not in entries
    assert entries["Grave Chill"][0].kind == "bullet"
    assert entries["Mark for the Grave"][0].kind == "bullet"


def test_combined_bullet_name_shares_one_sha(pinned) -> None:
    entries = _by_name(BEAST)
    lookout, training = entries["Lookout"][0], entries["Mount Training"][0]
    assert lookout.line_start == training.line_start == 57
    assert lookout.entry_sha256 == training.entry_sha256
    assert lookout.text == training.text


def test_book5_sub_rule_headings_join_previous_insight(pinned) -> None:
    entries = _by_name(INSIGHTS_2)
    listener = entries["Breath-Thread Listener"][0]
    assert "Breath Reading" not in entries
    assert "### Breath Reading" in listener.text
    assert listener.prerequisite == "Way of Air, Spirit Awakening, CL8+"


def test_structured_fields_read_where_printed_and_absent_where_not(pinned) -> None:
    death = _by_name(DEATH)
    grave_chill = death["Grave Chill"][0]
    assert grave_chill.action == "Action"
    assert grave_chill.range == "60 ft"
    assert grave_chill.cost == "2 CP"
    assert grave_chill.duration is None
    assert grave_chill.cultivation_level == 1

    air = _by_name(AIR)
    wind_wall = air["Wind Wall"][0]
    assert wind_wall.action == "Action"
    assert wind_wall.range == "60 ft"
    assert wind_wall.duration == "Concentration, up to 1 minute"
    assert wind_wall.cost == "1 CP"
    assert wind_wall.prerequisite == "CL 5+"
    assert wind_wall.tags == ("Guard", "Current")
    assert wind_wall.cultivation_level == 5

    assert air["Cutting Wind"][0].tags == ("Cutting",)
    assert air["Wind-Sense"][0].cost is None
    assert air["Wind-Sense"][0].range is None and air["Wind-Sense"][0].action is None


def test_fail_closed_gap_for_entry_without_printed_cl(pinned) -> None:
    gaps = {gap.name: gap for gap in sx.bible_gaps(DEATH)}
    assert "Death Control Limit" in gaps
    assert gaps["Death Control Limit"].why == "no printed Cultivation Level"
    assert "Death Control Limit" not in _by_name(DEATH)


def test_craft_tag_is_not_a_range(pinned) -> None:
    # "Craft" contains "ft"; a substring range test misreads the italic tag
    # *(Craft Engine Apex)* as a range and drops the tag (BIBLEENTRIES1F1).
    alchemy = _by_name(ALCHEMY)
    for name in ("Living Pill Spirit", "Grand Pill Hall"):
        assert alchemy[name][0].range is None
    pill = alchemy["Realm Ascension Pill"][0]
    assert pill.range is None
    assert pill.tags == ("Immortal Craft Miracle",)
    forge = _by_name(BLACKSMITH)["Incarnation of the Living Forge"][0]
    assert forge.range is None
    assert forge.tags == ("Craft Engine Apex — Grounded Master",)
    # Same substring trap through the bullet lead: *(Graft)* carries "ft".
    seed = _by_name(VERDANT)["Seed Pouch Method"][0]
    assert seed.range is None
    assert seed.tags == ("Graft",)


def test_book5_insight_without_printed_cl_fails_closed(pinned) -> None:
    gaps = {gap.name: gap for gap in sx.bible_gaps(INSIGHTS_1)}
    assert "Ancestral Bloodline Awakening" in gaps
    assert gaps["Ancestral Bloodline Awakening"].why == "no printed Cultivation Level"
    assert gaps["Ancestral Bloodline Awakening"].line_start == 700
    assert "Ancestral Bloodline Awakening" not in _by_name(INSIGHTS_1)
    # No Book 5 entry may come back without a printed CL.
    assert all(e.cultivation_level is not None for e in sx.bible_entries(INSIGHTS_1))
    assert all(e.cultivation_level is not None for e in sx.bible_entries(INSIGHTS_2))


def test_entries_are_in_printed_order(pinned) -> None:
    starts = [(e.line_start, e.name) for e in sx.bible_entries(AIR)]
    assert starts == sorted(starts, key=lambda item: item[0])
    assert [name for _, name in starts[:2]] == ["Cutting Wind", "Gale Push"]


def _source_path_exists(rel: str) -> bool:
    if (sx.APP / rel).is_file():
        return True
    # Bare filenames are cited without their directory; the catalog joins
    # them under non_sphere_authority/authority/ (catalog/service.py).
    return "/" not in rel and (sx.APP / "non_sphere_authority/authority" / rel).is_file()


def test_every_mechanic_source_path_exists_or_is_allowlisted(pinned) -> None:
    mechanics = json.loads(
        (sx.APP / "authority/Tianxia_Typed_Mechanics_Authority_R1.json").read_bytes()
    )["mechanics"]
    assert mechanics, "typed authority carries no mechanics"
    by_path: dict[str, list[str]] = {}
    for mechanic_id, row in mechanics.items():
        path = (row.get("source") or {}).get("path")
        assert isinstance(path, str) and path, f"{mechanic_id} cites no source.path"
        by_path.setdefault(path, []).append(mechanic_id)
    stale = sorted(set(SOURCE_PATH_ALLOWLIST) - set(by_path))
    assert not stale, f"allowlist paths no mechanic cites any more: {stale}"
    unresolved = {
        path: sorted(ids)
        for path, ids in sorted(by_path.items())
        if path not in SOURCE_PATH_ALLOWLIST and not _source_path_exists(path)
    }
    assert not unresolved, "mechanic source.path files missing from the repo: " + "; ".join(
        f"{path} ({len(ids)} mechanics, e.g. {', '.join(ids[:3])})"
        for path, ids in unresolved.items()
    )
