"""Display prose and shared Markdown section reader for the pinned Bible."""
from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from hashlib import sha256
import json
from pathlib import Path
import re

APP = Path(__file__).resolve().parents[1]

_TITLE_PUNCT_RE = re.compile(r"[‐-―\-–—:,.*_`()\[\]/]")
_HEADING_RE = re.compile(r"(#{1,6})\s+(.*\S)\s*")


@cache
def _catalogs(app: Path) -> dict[str, str]:
    authority = app / "non_sphere_authority/authority"
    return (json.loads((authority / "subpath_index_excerpts.json").read_bytes())
            | json.loads((authority / "owner_subpath_excerpts.json").read_bytes()))


def subpath_excerpt(record_id: str, app: Path = APP) -> str | None:
    """Exact Bible excerpt (possibly empty); None for a non-Subpath record."""
    return _catalogs(app).get(record_id)


def _title(text: str) -> str:
    # Match Karpal's boundary inventory: punctuation, spacing and case
    # differences in the metadata do not change the identity of a heading.
    text = text.lower().replace("’", "'").replace("&", " and ")
    text = _TITLE_PUNCT_RE.sub(" ", text).replace("'", "")
    return " ".join(text.split())


@dataclass(frozen=True)
class BibleSection:
    """A heading and all subsections, ending before the next peer or ancestor.

    Trailing blank lines and final dividers are excluded. The inclusive,
    one-based span covers exactly text; section_sha256 hashes its UTF-8 bytes.
    """

    text: str
    rel_path: str
    line_start: int
    line_end: int
    file_sha256: str
    section_sha256: str


@dataclass(frozen=True)
class Heading:
    level: int
    title: str
    raw: str
    end_index: int
    start: int
    end: int


@dataclass
class _Book:
    lines: list[str]
    headings: list[Heading]
    by_raw: dict[str, list[int]]
    by_title: dict[str, list[int]]
    by_level: dict[int, list[int]]
    rel_path: str
    digest: str
    sections: dict[int, BibleSection]

    def section(self, index: int) -> BibleSection:
        if index not in self.sections:
            heading = self.headings[index]
            text = "\n".join(self.lines[heading.start:heading.end])
            self.sections[index] = BibleSection(
                text, self.rel_path, heading.start + 1, heading.end, self.digest,
                sha256(text.encode("utf-8")).hexdigest(),
            )
        return self.sections[index]


class BibleHeadingError(ValueError):
    """A verified Bible file has no single section under the requested heading."""


@cache
def _pins(bible: Path, pin_list: str = "PIN.txt") -> dict[str, str]:
    """A pin's own list of `digest  path` rows. Only PIN.txt opens with a header line."""
    lines = (bible / pin_list).read_text(encoding="utf-8").splitlines()
    rows = lines[1:] if pin_list == "PIN.txt" else lines
    return {relative: digest for digest, relative in (line.split("  ", 1) for line in rows)}


def _books(bible: Path) -> tuple[str, ...]:
    return tuple(rel for rel in _pins(bible) if rel.startswith("03_paths_and_subpaths/") and rel.endswith(".md"))


def _section_end(lines: list[str], stop: int) -> int:
    """Trim trailing blank lines and dividers before an exclusive boundary."""
    while stop and lines[stop - 1].strip() in ("", "---"):
        stop -= 1
    return stop


@cache
def _read_book(bible: Path, rel_path: str, pin_list: str = "PIN.txt") -> _Book:
    path = bible / rel_path
    if not path.is_file():
        raise FileNotFoundError(f"Missing Bible file: {path}")
    expected = _pins(bible, pin_list).get(rel_path)
    if expected is None:
        raise ValueError(f"{rel_path}: missing from Bible {pin_list}")
    data = path.read_bytes()
    digest = sha256(data).hexdigest()
    if digest != expected:
        raise ValueError(f"{rel_path}: Bible {pin_list} SHA-256 mismatch: expected {expected}, got {digest}")

    lines = data.decode("utf-8").split("\n")
    titles = []
    by_raw: dict[str, list[int]] = {}
    by_title: dict[str, list[int]] = {}
    by_level: dict[int, list[int]] = {}
    fenced = False
    for line, text in enumerate(lines):
        if text.startswith("```"):
            fenced = not fenced
        elif not fenced and text.startswith("#"):
            match = _HEADING_RE.fullmatch(text)
            if match:
                raw = match[2]
                title = _title(raw)
                index = len(titles)
                level = len(match[1])
                titles.append((line, level, raw, title))
                by_raw.setdefault(raw, []).append(index)
                by_title.setdefault(title, []).append(index)
                by_level.setdefault(level, []).append(index)

    # A section stops at the nearest following heading of equal or shallower depth.
    next_at_level = [len(titles)] * 7
    headings = []
    for index in reversed(range(len(titles))):
        start, level, raw, title = titles[index]
        end_index = min(next_at_level[1:level + 1])
        next_at_level[level] = index
        stop = titles[end_index][0] if end_index < len(titles) else len(lines)
        end = _section_end(lines, stop)
        headings.append(Heading(level, title, raw, end_index, start, end))
    headings.reverse()
    return _Book(lines, headings, by_raw, by_title, by_level, rel_path, digest, {})


def _bible_book(rel_path: str | Path, root: Path | None = None, pin_list: str = "PIN.txt") -> _Book:
    """A verified book of the pinned Bible, or of another pin's copy checked against that pin's own list."""
    rel = Path(rel_path)
    if not str(rel_path).strip() or not rel.parts or rel.is_absolute() or ".." in rel.parts:
        raise ValueError(f"Bible path must stay inside authority/bible: {rel_path!r}")
    if root is None:
        return _read_book(APP / "authority/bible", rel.as_posix())
    return _read_book(root, rel.as_posix(), pin_list)


def _within(book: _Book, indices: list[int] | tuple, within: BibleSection | None) -> list[int]:
    if within is None:
        return list(indices)
    if within.rel_path != book.rel_path or within.file_sha256 != book.digest:
        raise ValueError("Bible section scope belongs to a different file")
    return [i for i in indices if within.line_start <= book.headings[i].start + 1 <= within.line_end]


def bible_section(rel_path: str | Path, heading: str, *, within: BibleSection | None = None,
                  root: Path | None = None, pin_list: str = "PIN.txt") -> BibleSection:
    """Find one pinned section by exact printed heading, then by normalized title.

    root reads another pin's copy instead, verified against that pin's own list.
    """
    book = _bible_book(rel_path, root, pin_list)
    target = heading.strip()
    matches = _within(book, book.by_raw.get(target, ()), within)
    if not matches and (normalized := _title(target)):
        matches = _within(book, book.by_title.get(normalized, ()), within)
    if not matches:
        raise BibleHeadingError(f"{rel_path}: missing Bible heading {heading!r}")
    if len(matches) > 1:
        raise BibleHeadingError(f"{rel_path}: {len(matches)} Bible headings match {heading!r}")
    return book.section(matches[0])


def bible_section_at_line(rel_path: str | Path, line_start: int) -> BibleSection:
    """Resolve a heading by its one-based start in the PIN-verified book."""
    book = _bible_book(rel_path)
    for index, heading in enumerate(book.headings):
        if heading.start + 1 == line_start:
            return book.section(index)
    raise ValueError(f"{rel_path}: no Bible heading at line {line_start}")


def bible_sections(rel_path: str | Path, level: int, *, within: BibleSection | None = None) -> dict[str, BibleSection]:
    """Return the pinned sections at one heading level, in printed order."""
    if isinstance(level, bool) or not isinstance(level, int) or not 1 <= level <= 6:
        raise ValueError(f"Markdown heading level must be 1..6, got {level!r}")
    book = _bible_book(rel_path)
    sections = {}
    for index in _within(book, book.by_level.get(level, ()), within):
        item = book.headings[index]
        if item.raw in sections:
            raise ValueError(f"{rel_path}: duplicate level-{level} heading {item.raw!r}")
        sections[item.raw] = book.section(index)
    return sections
