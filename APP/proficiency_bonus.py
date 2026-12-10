"""Proficiency Bonus by cultivation level, read from the pinned Bible.

The one pure function every caller uses: stage 2 creation and advancement,
combat Path numbers, and the final compiler. The compiler carries this
module beside itself in its derived release tree, like bible_sections.py,
so this stays a top-level module rather than a combat package module
(which stage 2 would have to import through combat's package init).

Numbers are parsed once, then cached, from the "Realms, Proficiency Bonus,
and Ability Caps" tables (CL 0-20 and Mythic CL 21-40) in Book 1 through
the pinned Bible reader in non_sphere_authority/subpath_excerpts.py. The
derived compiler tree carries a copy of that reader beside this module,
so the import falls back to the top-level module name there. A table that
does not print every CL 0-40 exactly once fails closed.
"""
from __future__ import annotations

from functools import cache
import operator
import re

_BIBLE_REL = "01_cultivators_handbook/01_welcome_and_core_rules.md"
_BIBLE_HEADING = "Realms, Proficiency Bonus, and Ability Caps"
_CL_RANGE_RE = re.compile(r"\*{0,2}(\d+)(?:\s*[–-]\s*(\d+))?\*{0,2}")
_PB_ENTRY_RE = re.compile(r"\+(\d+)\s*(?:\(CL\s*(\d+)(?:\s*[–-]\s*(\d+))?\s*\))?")
_NON_CL_PAREN_RE = re.compile(r"\((?!CL\b)[^)]*\)")


@cache
def _table() -> dict[int, int]:
    try:
        from non_sphere_authority.subpath_excerpts import bible_section
    except ImportError:  # Derived compiler tree: the reader sits beside this module.
        from subpath_excerpts import bible_section
    section = bible_section(_BIBLE_REL, _BIBLE_HEADING)
    table: dict[int, int] = {}
    for line in section.text.splitlines():
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 3:
            continue
        match = _CL_RANGE_RE.fullmatch(cells[0])
        if not match:
            continue
        lo = int(match.group(1))
        hi = int(match.group(2) or lo)
        # A printed note such as "+10 (+2 Mythic)" is not a CL subrange.
        pb_cell = _NON_CL_PAREN_RE.sub("", cells[2])
        entries = [
            (int(pb), int(sub_lo) if sub_lo else None,
             int(sub_hi or sub_lo) if sub_lo else None)
            for pb, sub_lo, sub_hi in _PB_ENTRY_RE.findall(pb_cell)
        ]
        if not entries:
            raise ValueError(f"{_BIBLE_REL}: no Proficiency Bonus printed for CL {lo}-{hi}")
        if any(sub_lo is not None for _, sub_lo, _ in entries):
            covered: set[int] = set()
            for pb, sub_lo, sub_hi in entries:
                if sub_lo is None or sub_hi is None:
                    raise ValueError(f"{_BIBLE_REL}: bare Proficiency Bonus in the CL {lo}-{hi} row")
                for cl in range(sub_lo, sub_hi + 1):
                    if cl in table:
                        raise ValueError(f"{_BIBLE_REL}: CL {cl} prints two Proficiency Bonuses")
                    table[cl] = pb
                    covered.add(cl)
            if covered != set(range(lo, hi + 1)):
                raise ValueError(f"{_BIBLE_REL}: the CL {lo}-{hi} row does not print every level")
        else:
            if len(entries) != 1:
                raise ValueError(f"{_BIBLE_REL}: CL {lo}-{hi} prints several Proficiency Bonuses")
            pb = entries[0][0]
            for cl in range(lo, hi + 1):
                if cl in table:
                    raise ValueError(f"{_BIBLE_REL}: CL {cl} prints two Proficiency Bonuses")
                table[cl] = pb
    if set(table) != set(range(41)):
        raise ValueError(f"{_BIBLE_REL}: Proficiency Bonus table does not cover CL 0-40 exactly once")
    return table


def proficiency_bonus(cl: int) -> int:
    """The printed Proficiency Bonus for cultivation level ``cl`` (CL 0-40)."""
    if isinstance(cl, bool):
        raise TypeError("cultivation level must be an integer, not a boolean")
    try:
        level = operator.index(cl)
    except TypeError:
        raise TypeError("cultivation level must be an integer") from None
    try:
        return _table()[level]
    except KeyError:
        raise ValueError(f"CL {level} has no printed Proficiency Bonus (the Bible prints CL 0-40)") from None
