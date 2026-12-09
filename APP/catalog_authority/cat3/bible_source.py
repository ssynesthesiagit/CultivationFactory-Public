"""Bible source facts shared by the CAT1 builder and the CAT3 compiler.

Everything here comes from the pinned Bible: entries through the one reader, and the pin id, its
stamp and the file lists from ``authority/bible/PIN.txt``. Nothing is typed in.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from non_sphere_authority.subpath_excerpts import (
    APP as BIBLE_APP, BibleEntry, BibleSection, bible_entries, bible_gaps, bible_sections,
)

BIBLE_DIR = "authority/bible"
ASPECT_BOOK = "02_aspects_of_the_dao/"
INSIGHT_BOOK = "05_cultivation_insights/"
REALMS = ("Mortal", "Foundation", "Core Formation", "Nascent Soul", "Immortal")
_CL_RE = re.compile(r"\bCL\s*(\d+)")


def read_pin(app_root: Path) -> tuple[str, str, dict[str, str]]:
    """The Bible pin id, its stamp, and the pinned files (relative path -> sha256)."""
    lines = (app_root / BIBLE_DIR / "PIN.txt").read_text(encoding="utf-8").splitlines()
    pin_id, stamp = lines[0].split()[:2]
    rows = (line.split("  ", 1) for line in lines[1:] if line.strip())
    return pin_id, stamp, {relative: digest for digest, relative in rows}


SOURCE_PACK, SOURCE_VERSION, PINNED_FILES = read_pin(BIBLE_APP)


def normalize(value: str) -> str:
    folded = unicodedata.normalize("NFKD", value).replace("’", "'").replace("‘", "'")
    return re.sub(r"[^a-z0-9]+", " ", folded.casefold()).strip()


def slug(value: str) -> str:
    return normalize(value).replace(" ", "_")


def realm_for_cl(minimum_cl: int) -> str:
    if minimum_cl >= 20:
        return "Immortal"
    if minimum_cl >= 15:
        return "Nascent Soul"
    if minimum_cl >= 10:
        return "Core Formation"
    if minimum_cl >= 5:
        return "Foundation"
    return "Mortal"


def aspect_files() -> list[tuple[str, str]]:
    """(relative path, Aspect id suffix) of each pinned Aspect file, in file order."""
    rows = []
    for relative in sorted(PINNED_FILES):
        if not relative.startswith(ASPECT_BOOK):
            continue
        number, _, suffix = Path(relative).stem.partition("_")
        if number != "00":
            rows.append((relative, suffix))
    return rows


def insight_files() -> list[str]:
    """Each pinned Insight file, in file order (the book's own rules file prints no Insight)."""
    return [
        relative for relative in sorted(PINNED_FILES)
        if relative.startswith(INSIGHT_BOOK) and not Path(relative).name.startswith("00_")
    ]


def aspect_section(rel_path: str) -> tuple[str, BibleSection]:
    """The Aspect file's one printed level-1 heading and its section."""
    sections = bible_sections(rel_path, 1)
    if len(sections) != 1:
        raise ValueError(f"{rel_path}: expected one level-1 heading, found {len(sections)}")
    return next(iter(sections.items()))


@lru_cache(maxsize=None)
def _level_two(rel_path: str) -> tuple[tuple[str, int, int], ...]:
    return tuple((raw, section.line_start, section.line_end) for raw, section in bible_sections(rel_path, 2).items())


def enclosing_heading(rel_path: str, line: int) -> str | None:
    """The printed level-2 heading whose section holds this line."""
    for raw, first, last in _level_two(rel_path):
        if first <= line <= last:
            return raw
    return None


def heading_realm(heading: str | None) -> str | None:
    """The realm a talent heading names, longest name first so 'Core Formation' is not read as 'Foundation'."""
    folded = (heading or "").casefold()
    if "talent" not in folded:
        return None
    for realm in ("Core Formation", "Nascent Soul", "Foundation", "Immortal", "Mortal"):
        if realm.casefold() in folded:
            return realm
    return None


def minimum_cl(entry: BibleEntry) -> int:
    """The strictest printed Cultivation Level: the heading's, or a higher one in the entry's own prerequisite."""
    printed = [int(value) for value in _CL_RE.findall(entry.prerequisite or "")]
    return max([entry.cultivation_level, *printed])


@dataclass(frozen=True)
class Placed:
    """One printed entry with the level-2 heading that holds it."""

    entry: BibleEntry
    heading: str | None
    realm: str | None
    ordinal: int

    @property
    def key(self) -> tuple[str, int, str]:
        return (self.entry.rel_path, self.entry.line_start, normalize(self.entry.name))


def placed_entries(rel_path: str, *, first_ordinal: int = 0) -> list[Placed]:
    """Every printed entry of one pinned file, in printed order, with its enclosing heading."""
    rows = []
    for offset, entry in enumerate(bible_entries(rel_path)):
        heading = enclosing_heading(rel_path, entry.line_start)
        realm = None
        if not entry.base and entry.cultivation_level is not None:
            realm = heading_realm(heading) or realm_for_cl(entry.cultivation_level)
        rows.append(Placed(entry, heading, realm, first_ordinal + offset))
    return rows


def gap_rows(rel_path: str) -> list[dict[str, Any]]:
    """The reader's own gaps for one file, as gap-list rows."""
    return [gap_row(gap.rel_path, gap.name, gap.why, gap.line_start) for gap in bible_gaps(rel_path)]


def gap_row(rel_path: str, name: str, why: str, line: int | None = None) -> dict[str, Any]:
    row: dict[str, Any] = {"file": rel_path, "name": name, "why": why}
    if line is not None:
        row["line"] = line
    return row


def citation(rel_path: str, file_sha256: str, first: int, last: int, span_sha256: str, section: str) -> dict[str, Any]:
    """Where a compiled row is printed: pin, file, line span and the span's sha256."""
    return {
        "source_pack": SOURCE_PACK,
        "source_version": SOURCE_VERSION,
        "source_path": f"{BIBLE_DIR}/{rel_path}",
        "source_file_sha256": file_sha256,
        "source_anchor": f"line:{first}",
        "source_line": first,
        "source_line_end": last,
        "source_context_sha256": span_sha256,
        "source_section": section,
    }


def entry_citation(entry: BibleEntry, section: str) -> dict[str, Any]:
    return citation(entry.rel_path, entry.file_sha256, entry.line_start, entry.line_end, entry.entry_sha256, section)


def section_citation(section: BibleSection, title: str) -> dict[str, Any]:
    return citation(
        section.rel_path, section.file_sha256, section.line_start, section.line_end, section.section_sha256, title,
    )
