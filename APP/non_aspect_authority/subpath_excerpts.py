"""Display prose and shared Markdown section reader for the pinned Bible."""
from __future__ import annotations

from dataclasses import dataclass
from functools import cache, lru_cache
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import re
import sys

APP = Path(__file__).resolve().parents[1]

_TITLE_PUNCT_RE = re.compile(r"[‐-―\-–—:,.*_`()\[\]/]")
_HEADING_RE = re.compile(r"(#{1,6})\s+(.*\S)\s*")


@cache
def _catalogs(app: Path) -> dict[str, str]:
    """Both display catalogs, the owner's only when this tree has it.

    The index catalog covers the published Subpaths and ships with the code; the owner catalog holds the owner's own
    Subpath display text, so a copy of this tree that does not carry it (the public snapshot ships only what a public
    test reads) reads the published Subpaths instead of failing every reader.
    """
    authority = app / "non_aspect_authority/authority"
    catalogs = json.loads((authority / "subpath_index_excerpts.json").read_bytes())
    owner = authority / "owner_subpath_excerpts.json"
    if owner.is_file():
        catalogs |= json.loads(owner.read_bytes())
    return catalogs


def subpath_excerpt(record_id: str, app: Path = APP) -> str | None:
    """Exact Bible excerpt (possibly empty); None for a non-Subpath record."""
    return _catalogs(app).get(record_id)


def _title(text: str) -> str:
    # Punctuation, spacing and case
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


BIBLE_ROOT = APP / "authority/bible"


def _table_reader():
    """The pinned matcher, with one correction to its cut: a Book 5 Insight ends at the next Insight.

    Its named parts (a rite, a drawback, a set of choices) are printed at the Insight's own heading level and
    carry no Prerequisite line, so a level cut alone drops them."""
    from authority.bible.tools.check_damage_floor import BibleIndex

    class Reader(BibleIndex):
        def slice_entry_block(self, rel, ln):
            start, end, text = super().slice_entry_block(rel, ln)
            if not rel.startswith("05_cultivation_insights/") or "**Prerequisite:**" not in text:
                return start, end, text
            lines = self.get_lines(rel)
            heading = lines[start - 1].split(" ", 1)[0] + " "
            while True:
                part = next((i for i in range(end, len(lines)) if lines[i].strip()), None)
                if part is None or not lines[part].startswith(heading):
                    return start, end, "\n".join(lines[start - 1:end])
                _, last, body = super().slice_entry_block(rel, part + 1)
                if "**Prerequisite:**" in body:
                    return start, end, "\n".join(lines[start - 1:end])
                end = last

    return Reader


@lru_cache(maxsize=None)
def bible_index(root: Path):
    """The pinned Bible's matcher; a copy of another pin is read by that pin's own matcher."""
    if root == BIBLE_ROOT:
        return _table_reader()(root)
    name = "_bible_matcher_" + sha256(str(root).encode("utf-8")).hexdigest()[:16]
    spec = importlib.util.spec_from_file_location(name, root / "tools/check_damage_floor.py")
    matcher = importlib.util.module_from_spec(spec)
    sys.modules[name] = matcher
    spec.loader.exec_module(matcher)
    return matcher.BibleIndex(root)


@lru_cache(maxsize=None)
def bible_file_sha(root: Path, rel: str) -> str:
    return sha256((root / rel).read_bytes()).hexdigest()


# Bible Book 3 books that carry entries: file, id prefix, owning Path, entry heading level.
ENTRY_BOOKS = (
    ("03_paths_and_subpaths/01_body_refining_subpaths.md", "tianxia.subpath.body", "tianxia.path.body_refining", 2),
    ("03_paths_and_subpaths/02_qi_cultivation_subpaths.md", "tianxia.subpath.qi", "tianxia.path.qi_cultivation", 3),
    ("03_paths_and_subpaths/03_spirit_awakening_traditions.md", "tianxia.tradition.spirit", "tianxia.path.spirit_awakening", 2),
    ("03_paths_and_subpaths/06_gun_subpaths.md", "tianxia.subpath.gun", "tianxia.path.gun", 3),
)


def resolve_bible(key: str, text: str, root: Path | None = None, pin_list: str = "PIN.txt"):
    """A key's Bible text and provenance, or None if it does not map.

    root reads a copy of another pin instead of the pinned Bible; pin_list names that pin's own digest list.
    """
    if key.startswith("tianxia.path."):
        from path_keys import PATHS
        path = PATHS.get(key.partition(".feature.")[0])
        if path and ("wheels" in path["index"] or "ranks" in path["index"]):
            index = path["index"]
            section = next(row["source_sections"][0] for row in index["features"] if row["canonical_id"] == key)
            source = section.get("factory_path", index["source"]["factory_path"])
            book = source.removeprefix("authority/bible/")
            part = (bible_line_span(book, section["source_line_start"], section["source_line_end"], root=root, pin_list=pin_list)
                    if "source_line_start" in section else bible_section(book, section["source_heading"], root=root, pin_list=pin_list))
            return part.text, {"path": source, "line": part.line_start, "end_line": part.line_end,
                               "file_sha256": part.file_sha256, "text_sha256": part.section_sha256}
    if key.startswith(("tianxia.subpath.", "tianxia.tradition.")):
        excerpt = subpath_excerpt(key)
        if not excerpt:
            return None
        book = next(rel for rel, prefix, _, _ in ENTRY_BOOKS if key.startswith(prefix + "."))
        heading = excerpt.partition("\n")[0].lstrip("# ")
        section = bible_section(book, heading, root=root, pin_list=pin_list)
        return section.text, {"path": "authority/bible/" + section.rel_path, "line": section.line_start,
                              "end_line": section.line_end, "file_sha256": section.file_sha256,
                              "text_sha256": section.section_sha256}
    if root is None:
        root = BIBLE_ROOT
    result, _error = bible_index(root).resolve_key(key, text)
    if result is None:
        return None
    rel, start, end, bible = result
    return bible, {"path": "authority/bible/" + rel, "line": start, "end_line": end,
                   "file_sha256": bible_file_sha(root, rel),
                   "text_sha256": sha256(bible.encode("utf-8")).hexdigest()}


def _source_pointer(key: str) -> dict:
    """Where the Bible prints this Subpath or gift, in the field names a character's record keeps."""
    _text, where = resolve_bible(key, "")
    return {"corpus_path": where["path"], "factory_source_path": where["path"],
            "source_file_sha256": where["file_sha256"], "line_start": where["line"],
            "line_end": where["end_line"], "section_sha256": where["text_sha256"]}


def published_subpaths(app: Path = APP) -> dict:
    """The Subpath index with the gifts of each Subpath, and every pointer, as the Bible prints them now."""
    authority = app / "non_aspect_authority/authority"
    index = json.loads((authority / "Tianxia_Subpath_Tradition_Index_Master_P2B.json").read_bytes())
    printed = json.loads((authority / "subpath_tradition_index_bible.json").read_bytes())["entries"]
    gifts = {row["canonical_id"]: row["feature_progression"] for row in printed}
    # New schools printed after the master index are open from the first Subpath level.
    indexed = {row["canonical_id"] for row in index["entries"]}
    for row in printed:
        if row["canonical_id"] not in indexed:
            index["entries"].append({**row, "catalog_order": len(index["entries"]) + 1, "access": {"tier": "open"}})
    for row in index["entries"]:
        row["feature_progression"] = [{**gift, "source": _source_pointer(gift["canonical_id"])}
                                      for gift in gifts[row["canonical_id"]]]
        row["source"] = _source_pointer(row["canonical_id"])
    return index


def bible_section_at_line(rel_path: str | Path, line_start: int) -> BibleSection:
    """Resolve a heading by its one-based start in the PIN-verified book."""
    book = _bible_book(rel_path)
    for index, heading in enumerate(book.headings):
        if heading.start + 1 == line_start:
            return book.section(index)
    raise ValueError(f"{rel_path}: no Bible heading at line {line_start}")


def bible_opening_at_line(rel_path: str | Path, line_start: int) -> str:
    """The opening of the printed section at that line, before its detail.

    An Aspect opens with its title, header table and Dao Profile, up to the first divider; any other section (a Path
    chapter, a Subpath or Tradition) runs to its first sub-heading.
    """
    lines = bible_section_at_line(rel_path, line_start).text.split("\n")
    aspect = str(rel_path).startswith("02_aspects_of_the_dao/")
    stop = next((i for i, line in enumerate(lines)
                 if i and (line.strip() == "---" if aspect else line.startswith("#"))), len(lines))
    return "\n".join(lines[:_section_end(lines, stop)])


def bible_line_span(rel_path: str | Path, line_start: int, line_end: int, *,
                    root: Path | None = None, pin_list: str = "PIN.txt") -> BibleSection:
    """One pinned inclusive line span, for printed lines that are not headings.

    Same provenance fields as a heading section; the text is exactly those lines.
    """
    book = _bible_book(rel_path, root, pin_list)
    if type(line_start) is not int or type(line_end) is not int or not 1 <= line_start <= line_end <= len(book.lines):
        raise ValueError(f"{rel_path}: line span {line_start}-{line_end} is outside the pinned book")
    text = "\n".join(book.lines[line_start - 1:line_end])
    return BibleSection(text, book.rel_path, line_start, line_end, book.digest,
                        sha256(text.encode("utf-8")).hexdigest())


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
