"""The one treasure grade table read by both treasure authority builders.

``refinement_bonus`` comes from the pinned Bible's grade table
# Bible: Cultivator's Handbook 1. Treasure Grades & Refinement Ceilings
(06_treasury_and_armory/02_custom_forging_and_materials.md) through the
shared Bible reader. The Bible does not print enchantment capacity and its
appraisal band contradicts its own entries, so those two columns keep the
game's current values, typed here once instead of once per builder.
"""

from __future__ import annotations

import re

from non_sphere_authority.subpath_excerpts import bible_section

BIBLE_BOOK = "06_treasury_and_armory/02_custom_forging_and_materials.md"
BIBLE_HEADING = "1. Treasure Grades & Refinement Ceilings"
GRADES = ("Spiritual", "Saint", "Sovereign", "Imperial")

# Kept from the previous per-builder tables: the Bible prints no enchantment
# capacity, and its appraisal band contradicts its own entries.
_TABLE_TAIL = {
    "Spiritual": {"enchantment_capacity": 1, "appraisal_gt": 200},
    "Saint": {"enchantment_capacity": 3, "appraisal_gt": 2000},
    "Sovereign": {"enchantment_capacity": 6, "appraisal_gt": 20000},
    "Imperial": {"enchantment_capacity": 10, "appraisal_gt": 100000},
}

# Rows are `| **<Grade> Treasure** | <Realm> | `<+N>` | ...`; the bonus is the
# third column (Max Refinement Bonus), so later columns cannot be misread.
_ROW = re.compile(
    r"^\|\s*\*\*(?P<name>[^*]+)\*\*\s*\|[^|]*\|\s*`\+(?P<bonus>\d+)`", re.MULTILINE
)


def bible_refinement_bonuses() -> dict[str, int]:
    """Max Refinement Bonus per printed grade name, read from the pinned Bible."""
    section = bible_section(BIBLE_BOOK, BIBLE_HEADING)
    bonuses = {
        match.group("name").split()[0]: int(match.group("bonus"))
        for match in _ROW.finditer(section.text)
    }
    missing = [grade for grade in GRADES if grade not in bonuses]
    if missing:
        raise ValueError(f"{BIBLE_BOOK}: no Max Refinement Bonus printed for {missing}")
    return bonuses


def treasure_grade_table() -> dict[str, dict[str, int]]:
    """The full grade table both treasure builders write into their authority."""
    bonuses = bible_refinement_bonuses()
    return {
        grade: {"refinement_bonus": bonuses[grade], **_TABLE_TAIL[grade]}
        for grade in GRADES
    }
