"""Rebuild the two display-only Subpath excerpt catalogs from the pinned Bible.

From APP: python -m tools.rebuild_subpath_excerpts
The sealed Index and owner records are inputs, not destinations.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys


APP = Path(__file__).resolve().parents[1]
if str(APP) not in sys.path:
    sys.path.insert(0, str(APP))

from non_sphere_authority.subpath_excerpts import (
    Heading,
    _books,
    _read_book,
    _section_end,
    _title,
)

AUTHORITY = Path("non_sphere_authority/authority")
INDEX = "Tianxia_Subpath_Tradition_Index_Master_P2B.json"
INDEX_EXCERPTS = "subpath_index_excerpts.json"
OWNER_EXCERPTS = "owner_subpath_excerpts.json"
AWAITING_REPIN = "tianxia.subpath.qi.cai_clan_empyreal_administrator"
_LEADING_NUMBER_RE = re.compile(r"^\d+\s+")


def _build_entry_index(bible: Path) -> dict[str, tuple[tuple[str, int], ...]]:
    grouped: dict[str, list[tuple[str, int]]] = {}
    for path in _books(bible):
        for i, heading in enumerate(_read_book(bible, path).headings):
            if heading.level in (2, 3):
                key = _LEADING_NUMBER_RE.sub("", heading.title)
                grouped.setdefault(key, []).append((path, i))
    return {key: tuple(items) for key, items in grouped.items()}


def _entry_heading(
    display_name: str,
    entry_index: dict[str, tuple[tuple[str, int], ...]],
) -> list[tuple[str, int]]:
    return list(entry_index.get(_title(display_name), ()))


class MissingHeading(ValueError):
    """No heading matches the exact record identity and level."""


def resolve_excerpt(
    bible: Path,
    row: dict,
    parent: dict | None = None,
    *,
    owner: bool = False,
    entry_index: dict[str, tuple[tuple[str, int], ...]],
) -> str:
    """Return exact printed lines: the entry's lead block or the feature's whole section."""
    if parent is None:
        matches = _entry_heading(row["display_name"], entry_index)
    else:
        parents = _entry_heading(parent["display_name"], entry_index)
        if len(parents) == 1:
            path, i = parents[0]
            scope = [(path, i + 1, _read_book(bible, path).headings[i].end_index)]
        elif not parents and owner:
            # A book may print the owner progression before its entry title
            # aligns. The level + title still has to identify one section.
            scope = [(path, 0, len(_read_book(bible, path).headings)) for path in _books(bible)]
        else:
            raise ValueError(f"{parent['canonical_id']}: {len(parents)} parent headings")
        level = row["granted_at_cl"]
        name = _title(row["display_name"])
        # Normalization collapses spaces and treats the book's dash spellings equally.
        expected = (
            (f"cl{level} {name}", f"cl {level} {name}", f"cultivation level {level} {name}")
            if owner
            else (f"cl{level} {name}", f"cl {level} {name}")
        )
        matches = [
            (path, i)
            for path, start, stop in scope
            for title in expected
            for i in _read_book(bible, path).by_title.get(title, ())
            if start <= i < stop
        ]
    if not matches:
        raise MissingHeading(f"{row['canonical_id']}: no Bible heading for {row['display_name']}")
    if len(matches) > 1:
        raise ValueError(f"{row['canonical_id']}: {len(matches)} Bible headings for {row['display_name']}")
    path, i = matches[0]
    book = _read_book(bible, path)
    heading: Heading = book.headings[i]
    if parent is not None:
        section = book.section(i)
        return section.text if section.line_end > section.line_start else ""
    # An entry displays only the lead before its first child or sibling.
    stop = book.headings[i + 1].start if i + 1 < len(book.headings) else len(book.lines)
    end = _section_end(book.lines, stop)
    return "\n".join(book.lines[heading.start:end]) if end > heading.start + 1 else ""


def build_excerpts(app: Path) -> tuple[dict[str, str], dict[str, str]]:
    """Read the two catalogs, rejecting missing/ambiguous headings before writing."""
    authority = app / AUTHORITY
    bible = app / "authority/bible"
    entry_index = _build_entry_index(bible)
    entries = json.loads((authority / INDEX).read_bytes())["entries"]
    owner_entries = [
        row for path in sorted((authority / "owner_subpaths.d").glob("*.json"))
        for row in json.loads(path.read_bytes())["entries"]
    ]
    groups = []
    for rows, owner in ((entries, False), (owner_entries, True)):
        excerpts = {}
        for row in rows:
            rid = row["canonical_id"]
            try:
                excerpts[rid] = resolve_excerpt(bible, row, entry_index=entry_index)
            except MissingHeading:
                if not owner or rid != AWAITING_REPIN:
                    raise
                print(f"{rid}: known: awaiting re-pin", file=sys.stderr)
                excerpts[rid] = ""
            for feature in row["feature_progression"]:
                excerpts[feature["canonical_id"]] = resolve_excerpt(
                    bible, feature, row, owner=owner, entry_index=entry_index
                )
        groups.append(excerpts)
    return groups[0], groups[1]


def main() -> None:
    for file, excerpts in zip((INDEX_EXCERPTS, OWNER_EXCERPTS), build_excerpts(APP)):
        path = APP / AUTHORITY / file
        payload = (json.dumps(excerpts, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
        if not path.exists() or path.read_bytes() != payload:
            path.write_bytes(payload)
            print(path.relative_to(APP))


if __name__ == "__main__":
    main()
