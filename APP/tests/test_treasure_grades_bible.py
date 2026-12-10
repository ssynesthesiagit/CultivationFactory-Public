"""Treasure refinement bonuses match the pinned Bible's grade table.

# Bible: Cultivator's Handbook 1. Treasure Grades & Refinement Ceilings

The expected bonus for each grade is read from that Bible table here, not
typed into this test, so a builder that copies the table wrongly (or a
hand-typed replacement for the shared reader) fails against the printed
numbers the fights are meant to use.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from non_sphere_authority.subpath_excerpts import bible_section

APP = Path(__file__).resolve().parents[1]
BIBLE_BOOK = "06_treasury_and_armory/02_custom_forging_and_materials.md"
BIBLE_HEADING = "1. Treasure Grades & Refinement Ceilings"
AUTHORITY_FILES = (
    "Tianxia_Treasure_Weapon_Authority_R1.json",
    "Tianxia_Treasure_Armor_Authority_R1.json",
)


def _bible_refinement_bonuses() -> dict[str, int]:
    """Max Refinement Bonus per grade, parsed from the printed Bible table rows.

    Each row is `| **<Grade> Treasure** | <Realm> | `<+N>` | ...`, so the
    bonus is read from the third cell of each printed row.
    """
    section = bible_section(BIBLE_BOOK, BIBLE_HEADING)
    bonuses: dict[str, int] = {}
    for line in section.text.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 3:
            continue
        name = re.fullmatch(r"\*\*([^*]+)\*\*", cells[0])
        bonus = re.search(r"\+(\d+)", cells[2])
        if name and bonus:
            bonuses[name.group(1).split()[0]] = int(bonus.group(1))
    assert bonuses, f"no refinement bonuses parsed from the Bible table in {BIBLE_BOOK}"
    return bonuses


@pytest.mark.parametrize("authority_file", AUTHORITY_FILES)
def test_authority_refinement_matches_the_bible(authority_file: str) -> None:
    authority = json.loads((APP / "authority" / authority_file).read_text(encoding="utf-8"))
    bible = _bible_refinement_bonuses()
    assert authority["grade_order"], f"{authority_file} publishes no grade_order"
    for grade in authority["grade_order"]:
        entry = authority["grades"][grade]
        assert grade in bible, f"{grade} is not printed in the Bible grade table"
        assert entry["refinement_bonus"] == bible[grade], (
            f"{authority_file}: {grade} refinement_bonus is "
            f"{entry['refinement_bonus']}, but the Bible prints {bible[grade]}"
        )


def test_shared_grade_table_refinement_matches_the_bible() -> None:
    from factory_authoring.treasure_grades import treasure_grade_table

    bible = _bible_refinement_bonuses()
    table = treasure_grade_table()
    assert table, "the shared treasure grade table is empty"
    for grade, entry in table.items():
        assert grade in bible, f"{grade} is not printed in the Bible grade table"
        assert entry["refinement_bonus"] == bible[grade], (
            f"shared grade table: {grade} refinement_bonus is "
            f"{entry['refinement_bonus']}, but the Bible prints {bible[grade]}"
        )
