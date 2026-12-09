"""Reader checks for bible_entries / bible_gaps on the real pinned Bible (BIBLEENTRIES1).

Only entry names and line numbers are copied here; spans, hashes and fields are
always read back from the pinned Bible itself.
"""
from __future__ import annotations

import pytest

from non_sphere_authority import subpath_excerpts as sx

AIR = "02_aspects_of_the_dao/01_air.md"
DEATH = "02_aspects_of_the_dao/16_death.md"
BEAST = "02_aspects_of_the_dao/07_beastmastery.md"
ALCHEMY = "02_aspects_of_the_dao/02_alchemy.md"
BLACKSMITH = "02_aspects_of_the_dao/10_blacksmith.md"
EQUIPMENT = "02_aspects_of_the_dao/23_equipment.md"
WEAPONS = "02_aspects_of_the_dao/81_weapons.md"
JESTER = "02_aspects_of_the_dao/41_jester.md"
VERDANT = "02_aspects_of_the_dao/76_verdant_growth.md"
WEATHER = "02_aspects_of_the_dao/82_weather.md"
YIN = "02_aspects_of_the_dao/85_yin.md"
INSIGHTS_1 = "05_cultivation_insights/01_path_and_general_insights.md"
INSIGHTS_2 = "05_cultivation_insights/02_aspect_cultivation_insights.md"
BACKGROUNDS = "01_cultivators_handbook/13_backgrounds.md"
SPACE = "02_aspects_of_the_dao/67_space.md"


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


def test_comma_alone_is_part_of_one_printed_name(pinned) -> None:
    # A comma alone is part of one printed name: 41_jester.md:47
    # "After You, Honored Guest" is one talent, never "After You" and "Honored Guest".
    # Only a lead that also joins names with & or / ("A, B & C") is a list.
    entries = _by_name(JESTER)
    assert "After You, Honored Guest" in entries
    assert "After You" not in entries
    assert "Honored Guest" not in entries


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


def test_base_heading_entry_has_base_flag_and_no_cl(pinned) -> None:
    # B1a: the Bible prints the base package's placement as a level-2 heading,
    # so an entry under it is an entry (never a CL 0); elsewhere no CL is a gap.
    hand = _by_name(DEATH)["Withering Hand"][0]
    assert hand.base is True
    assert hand.cultivation_level is None
    assert "Death Control Limit" in {gap.name for gap in sx.bible_gaps(DEATH)}
    assert "Death Control Limit" not in _by_name(DEATH)


def test_numbered_base_list_items_are_entries(pinned) -> None:
    # Addendum 2, 1a: the base package is printed as a numbered list here too.
    base = [entry for entry in sx.bible_entries(WEATHER) if entry.base]
    assert [(entry.line_start, entry.name) for entry in base] == [
        (34, "Read the Sky"), (35, "Sky Mantle"), (36, "Cloud Shroud"), (37, "Gather Weather"),
    ]
    assert all(entry.kind == "bullet" and entry.cultivation_level is None for entry in base)


def test_nested_list_items_belong_to_their_parent(pinned) -> None:
    # Addendum 2, 1a: a nested item without its own cost line is part of the parent span.
    entries = _by_name(YIN)
    assert "Mortal" not in entries
    thread = entries["Withdrawing Thread"][0]
    assert (thread.line_start, thread.line_end) == (35, 40)
    assert "Mortal (CL 1–4)" in thread.text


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


def test_entry_italic_tag_prints_its_cl(pinned) -> None:
    # Addendum 3, item 4: the italic parenthetical right after the bold name is the
    # entry's printed prerequisite, e.g. 23_equipment.md:110.
    assert _by_name(EQUIPMENT)["Black Armor Legion Scripture"][0].cultivation_level == 5


def test_heading_cl_does_not_leak_to_a_sibling(pinned) -> None:
    # 67_space.md:119 "### Secret Inheritance: Void Between Worlds (CL 17+)" ends at
    # :125 "### Immortal Technique: True Teleport *(Post-20 / Immortal Realm Only)*",
    # whose only CL is prose ("CL 21+"). A heading decides only inside its own section.
    assert _by_name(SPACE)["Secret Inheritance: Void Between Worlds"][0].cultivation_level == 17
    gaps = {gap.name: gap for gap in sx.bible_gaps(SPACE)}
    assert gaps["Immortal Technique: True Teleport"].why == "no printed Cultivation Level"
    assert "Immortal Technique: True Teleport" not in _by_name(SPACE)
    # The enclosing heading's own CL still reaches the bullets it encloses:
    # 81_weapons.md:85 "### Nascent Soul (CL 15+)" decides for :86-87, not the
    # level-2 range heading above it.
    assert _by_name(WEAPONS)["One Weapon, Ten Thousand Forms"][0].cultivation_level == 15


def test_entries_are_in_printed_order(pinned) -> None:
    starts = [(e.line_start, e.name) for e in sx.bible_entries(AIR)]
    assert starts == sorted(starts, key=lambda item: item[0])
    # 02_aspects_of_the_dao/01_air.md prints the base package first:
    # :28 "### Wind-Hand Training" and :31 "### Gather Current", before
    # :57 "### Cutting Wind *(Cutting)*" and the Gale Push heading.
    assert [name for _, name in starts[:2]] == ["Wind-Hand Training", "Gather Current"]


def test_background_aspect_talent_options_are_entries(pinned) -> None:
    # Addendum 4, item 1: the Background chapter prints the Background/Origin talent
    # routes as Aspect & Talent bullets in several forms (plain, Dormant, Preparatory).
    entries = sx.bible_entries(BACKGROUNDS)
    pairs = {(e.tags[1], e.name) for e in entries}
    assert len(pairs) == 77
    assert all(e.kind == "background-route" and e.cultivation_level is None for e in entries)
    assert {e.name for e in entries if e.tags[1] == "Darkness"} == {"Blindfold", "Hide in Darkness", "Shadowed Mien"}
    witness = next(e for e in entries if e.name == "Witness Seal")
    assert witness.tags[1:] == ("Karma", "Dormant")
    assert sx.bible_gaps(BACKGROUNDS) == []
