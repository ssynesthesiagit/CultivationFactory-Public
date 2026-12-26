"""Proficiency Bonus and ability score cap by cultivation level, read from the pinned Bible.

Stage 2, creation, advancement, combat Path numbers and the final compiler all call these two functions. The compiler carries
this module beside itself in its derived release tree, like bible_sections.py, so it stays a top-level module and the import
of the Bible reader falls back to the name it has there. The numbers are the "Realms, Proficiency Bonus, and Ability Caps"
tables (CL 0-20 and the Mythic Realms 21-40) in Book 1.
"""
from __future__ import annotations

from functools import cache
import re


@cache
def _table() -> dict[int, tuple[int, int]]:
    """{level: (Proficiency Bonus, ability score cap)}"""
    try:
        from non_aspect_authority.subpath_excerpts import bible_section
    except ImportError:  # Derived compiler tree: the reader sits beside this module.
        from subpath_excerpts import bible_section
    table = {}
    text = bible_section("01_cultivators_handbook/01_welcome_and_core_rules.md", "Realms, Proficiency Bonus, and Ability Caps").text
    for row in re.findall(r"^\| \*\*(\d+)(?:–(\d+))?\*\* \|[^|]*\|([^|]*)\| *(\d+) *\|", text, re.M):
        first, last, bonus, cap = int(row[0]), int(row[1] or row[0]), row[2], int(row[3])
        mythic = sum(int(number) for number in re.findall(r"\+(\d+) Mythic", bonus))
        # "+3 (CL 5–8), +4 (CL 9)", or one number for the whole row.
        for number, start, end in re.findall(r"\+(\d+) \(CL (\d+)(?:–(\d+))?\)", bonus) or [(re.search(r"\d+", bonus)[0], first, last)]:
            for cl in range(int(start), int(end or start) + 1):
                table[cl] = int(number) + mythic, cap
    return table


def proficiency_bonus(cl: int) -> int:
    """The printed Proficiency Bonus at this level, with the Mythic Authority of level 40."""
    return _table()[cl][0]


def ability_cap(cl: int) -> int:
    """The highest score an ability reaches by advancement at this level. Magic items may go beyond it."""
    return _table()[cl][1]
