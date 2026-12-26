"""Rebuild the two display-only Subpath excerpt catalogs from the pinned Bible.

From APP: python -m tools.rebuild_subpath_excerpts
Entries come from Bible Book 3 headings; the sealed Index is not read. This
tool also writes the one generated progression index the engine reads.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import unicodedata


APP = Path(__file__).resolve().parents[1]
if str(APP) not in sys.path:
    sys.path.insert(0, str(APP))

from non_aspect_authority.owner_subpaths import TIERS
from non_aspect_authority.subpath_excerpts import (
    Heading,
    _books,
    _read_book,
    _section_end,
    _title,
)

AUTHORITY = Path("non_aspect_authority/authority")
BIBLE_INDEX = "subpath_tradition_index_bible.json"
INDEX_EXCERPTS = "subpath_index_excerpts.json"
OWNER_EXCERPTS = "owner_subpath_excerpts.json"
_LEADING_NUMBER_RE = re.compile(r"^\d+\s+")
_CL_RE = re.compile(r"^CL\s*(\d+)\s*(?:\u2014|-|\u2013)\s*(.+)$")
# Bible Book 3 books that carry entries: file, id prefix, owning Path, entry heading level.
_ENTRY_BOOKS = (
    ("03_paths_and_subpaths/01_body_refining_subpaths.md", "tianxia.subpath.body", "tianxia.path.body_refining", 2),
    ("03_paths_and_subpaths/02_qi_cultivation_subpaths.md", "tianxia.subpath.qi", "tianxia.path.qi_cultivation", 3),
    ("03_paths_and_subpaths/03_spirit_awakening_traditions.md", "tianxia.tradition.spirit", "tianxia.path.spirit_awakening", 2),
)


def _slug(text: str) -> str:
    """Record-id slug for a printed name (macrons fold: Ninp\u014d -> ninpo)."""
    folded = unicodedata.normalize("NFKD", text)
    folded = "".join(char for char in folded if not unicodedata.combining(char))
    folded = folded.lower().replace("\u2019", "'").replace("&", " and ")
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", folded).strip("_"))


def _identity(lines: list[str]) -> dict:
    """Aspect synergies (or a Tradition's Aspect Lean) printed in an entry lead."""
    for line in lines:
        match = re.search(r"\*\*Common Aspect Synergies:\*\*\s*(.+?)\s*$", line)
        if match:
            return {"aspect_synergies": [part.strip() for part in match.group(1).split(",") if part.strip()]}
        match = re.search(r"\*\*Aspect Lean:\*\*\s*(.*?)\.\s", line)
        if match:
            return {"aspect_lean": [part.strip() for part in match.group(1).split(",") if part.strip()]}
    return {}


def bible_entries(bible: Path) -> list[dict]:
    """Subpath/Tradition entries derived from Bible Book 3 headings.

    An entry is a heading at its book's entry level carrying CL features;
    the other headings at that level are section groupings. A feature is a
    CL heading at one of the TIERS other than a printed Forbidden
    Consequence block, which is a rider on the tier feature, not a feature.
    """
    entries: list[dict] = []
    seen: set[str] = set()
    for rel_path, prefix, path_id, level in _ENTRY_BOOKS:
        book = _read_book(bible, rel_path)
        for index, heading in enumerate(book.headings):
            if heading.level != level or _CL_RE.match(heading.raw) or heading.raw.startswith("Cultivation Level "):
                continue
            features: list[dict] = []
            stop = len(book.lines)
            for child in book.headings[index + 1:heading.end_index]:
                match = _CL_RE.match(child.raw)
                if not match:
                    continue
                if stop == len(book.lines):
                    stop = child.start
                name = match.group(2).strip()
                if name.startswith("Forbidden Consequence"):
                    continue
                features.append((int(match.group(1)), name))
            if not features:
                continue
            display_name = re.sub(r"^\d+\.\s*", "", heading.raw)
            canonical_id = f"{prefix}.{_slug(display_name)}"
            tiers = tuple(tier for tier, _name in features)
            if tiers != TIERS:
                raise ValueError(f"{canonical_id}: feature tiers {tiers}, expected {TIERS}")
            if canonical_id in seen:
                raise ValueError(f"{canonical_id}: duplicate Bible entry heading")
            seen.add(canonical_id)
            entries.append({
                "canonical_id": canonical_id,
                "display_name": display_name,
                "owning_path_id": path_id,
                "identity": _identity(book.lines[heading.start:stop]),
                "feature_progression": [
                    {"canonical_id": f"{canonical_id}.feature.{_slug(name)}",
                     "display_name": name, "granted_at_cl": tier}
                    for tier, name in features
                ],
            })
    return entries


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
    entries = bible_entries(bible)
    owner_entries = [
        row for path in sorted((authority / "owner_subpaths.d").glob("*.json"))
        for row in json.loads(path.read_bytes())["entries"]
    ]
    groups = []
    for rows, owner in ((entries, False), (owner_entries, True)):
        excerpts = {}
        for row in rows:
            excerpts[row["canonical_id"]] = resolve_excerpt(bible, row, entry_index=entry_index)
            for feature in row["feature_progression"]:
                excerpts[feature["canonical_id"]] = resolve_excerpt(
                    bible, feature, row, owner=owner, entry_index=entry_index
                )
        groups.append(excerpts)
    return groups[0], groups[1]


def main() -> None:
    index_payload = (json.dumps({"entries": bible_entries(APP / "authority/bible")},
                                ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    index_path = APP / AUTHORITY / BIBLE_INDEX
    if not index_path.exists() or index_path.read_bytes() != index_payload:
        index_path.write_bytes(index_payload)
        print(index_path.relative_to(APP))
    for file, excerpts in zip((INDEX_EXCERPTS, OWNER_EXCERPTS), build_excerpts(APP)):
        path = APP / AUTHORITY / file
        payload = (json.dumps(excerpts, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
        if not path.exists() or path.read_bytes() != payload:
            path.write_bytes(payload)
            print(path.relative_to(APP))


if __name__ == "__main__":
    main()
