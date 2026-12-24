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


def resolve_bible(key: str, text: str, root: Path | None = None, pin_list: str = "PIN.txt"):
    """A key's Bible text and provenance, or None if it does not map.

    root reads a copy of another pin instead of the pinned Bible; pin_list names that pin's own digest list.
    """
    if key.startswith(("tianxia.subpath.", "tianxia.tradition.")):
        excerpt = subpath_excerpt(key)
        if not excerpt:
            return None
        book = {
            "body": "01_body_refining_subpaths.md",
            "qi": "02_qi_cultivation_subpaths.md",
            "spirit": "03_spirit_awakening_traditions.md",
        }[key.split(".")[2]]
        heading = excerpt.partition("\n")[0].lstrip("# ")
        section = bible_section("03_paths_and_subpaths/" + book, heading, root=root, pin_list=pin_list)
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


@dataclass(frozen=True)
class BibleEntry:
    """One printed Book 2 / Book 5 entry from the pinned Bible.

    ``text`` is the verbatim span (heading entries reuse ``bible_section``;
    bullet entries run to the next same-or-lower-indent bullet, a blank line
    followed by unindented text, or a heading), except that a bullet entry
    under a heading that prints a ``**Prerequisite:**`` line carries that
    line above its bullet span, so the text is the whole printed entry.
    Combined names share one span and one ``entry_sha256``. Structured
    fields are read only from where the Bible prints them and stay
    ``None``/empty when unprinted.
    """

    name: str
    text: str
    rel_path: str
    line_start: int
    line_end: int
    file_sha256: str
    entry_sha256: str
    kind: str
    cultivation_level: int | None = None
    tags: tuple[str, ...] = ()
    prerequisite: str | None = None
    action: str | None = None
    range: str | None = None
    duration: str | None = None
    cost: str | None = None


@dataclass(frozen=True)
class BibleGap:
    """A printed entry-shaped name that fails closed (never returned as an entry)."""

    rel_path: str
    name: str
    why: str
    line_start: int | None = None


_BULLET_RE = re.compile(r"^([ \t]*)- \*\*(.+?)(?:[:.]\*\*|\*\*[:.])")
_PLAIN_BULLET_RE = re.compile(r"^([ \t]*)- ")
_CL_HEADING_RE = re.compile(r"\(CL\s*(\d+)\+\)")
_CL_ANY_RE = re.compile(r"CL\s*(\d+)\+")
_ACTION_WORDS = {"action", "bonus action", "reaction", "passive", "free action",
                 "no action", "object interaction", "interact"}
_EMPTY_FIELDS = {"action": None, "range": None, "duration": None, "cost": None}


def _lead_parts(text: str) -> tuple[str, str | None, bool]:
    """Split a lead/heading into name text, trailing parenthetical, italic flag."""
    stripped = text.strip()
    match = re.match(r"^(.*?)\s*(\*?\(.*\)\*?)\s*$", stripped)
    if not match:
        return stripped, None, False
    segment = match.group(2)
    inside = segment[segment.index("(") + 1:segment.rindex(")")]
    return match.group(1).strip(), inside, segment.startswith("*(")


def _names(name_part: str) -> list[str]:
    # A combined lead joins names with &, /, or a comma list ("A, B & C").
    parts = re.split(r",?\s+(?:&|/)\s+", name_part.strip().strip("*").strip())
    names: list[str] = []
    for part in parts:
        names.extend(head.strip() for head in part.split(",") if head.strip())
    return [name.strip().strip("*").strip() for name in names if name.strip()]


def _lead_candidates(name_part: str) -> list[str]:
    """Printed forms of one lead, in order: whole, &-parts, split names."""
    whole = name_part.strip().strip("*").strip()
    parts = re.split(r",?\s+(?:&|/)\s+", whole)
    out: list[str] = []
    for cand in [whole, *parts, *_names(name_part)]:
        cand = cand.strip()
        if cand and cand not in out:
            out.append(cand)
    return out


def _split_top(text: str) -> list[str]:
    parts, depth, current = [], 0, ""
    for char in text:
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth = max(0, depth - 1)
        if char == "," and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += char
    parts.append(current)
    return parts


_DISTANCE_RE = re.compile(r"\d[\s-]*(?:ft|feet|miles?)\b", re.IGNORECASE)
_RANGE_WORDS = {"sphere", "aura", "cube", "cone", "reach", "touch", "self",
                "self/touch", "melee"}


def _range_token(token: str, low: str) -> bool:
    # A range token prints a distance ("60 ft", "1 mile"), a shape word, or a
    # contact word. Substring matches misread words that merely contain a unit
    # ("Craft" carries "ft", "Grafted" carries "ft", "Breaching" carries
    # "reach"), so units match only as whole words and/or with a number.
    if _DISTANCE_RE.search(token):
        return True
    return low in _RANGE_WORDS or low.startswith("self/")


def _classify_paren(inside: str | None, italic: bool) -> tuple[dict[str, str | None], tuple[str, ...]]:
    fields = dict(_EMPTY_FIELDS)
    tags: list[str] = []
    if inside is None:
        return fields, ()
    for raw in _split_top(inside):
        if italic:
            marks = re.findall(r"\*([^*()]+)\*", raw)
            plain = re.sub(r"\*[^*()]+\*", " ", raw).strip(" ,")
            if marks and (not plain or not re.search(r"\d", plain)):
                for mark in marks:
                    tags.extend(part.strip() for part in mark.split("/") if part.strip())
                if not plain:
                    continue
        token = raw.strip().strip("*").strip()
        if not token:
            continue
        low = token.lower()
        if low.startswith("trigger:"):
            continue
        if fields["cost"] is None and re.search(r"\d+\s*CP\b", token):
            fields["cost"] = token
        elif fields["action"] is None and (low in _ACTION_WORDS
                                           or low.startswith("procedure")
                                           or low.startswith("replace ")):
            fields["action"] = token
        elif fields["duration"] is None and re.search(
                r"\b(min|minute|minutes|hour|hours|day|days|week|weeks)\b", low):
            fields["duration"] = token
        elif fields["range"] is None and _range_token(token, low):
            fields["range"] = token
        elif italic and not re.search(r"\d", token):
            tags.extend(part.strip().strip("*").strip()
                        for part in token.split("/") if part.strip())
    return fields, tuple(tags)


def _prerequisite(line: str) -> str | None:
    # Book 5 prints prerequisites two ways: **Prerequisite:** ..., or a
    # plain "Requires: ..." first line. Both mark an Insight entry (B5).
    match = re.match(r"\s*\*\*Prerequisite:\*\*\s*(.*)$", line)
    if match is None:
        match = re.match(r"\s*Requires:\s*(.*)$", line)
    if not match:
        return None
    text = match.group(1).strip()
    cuts = [index for index in (text.find(" | "), text.find(" · ")) if index != -1]
    if cuts:
        text = text[:min(cuts)].strip()
    return text or None


def _stat_fields(line: str) -> dict[str, str | None]:
    fields = dict(_EMPTY_FIELDS)
    match = re.search(r"\*\*(Bonus Action|Action|Reaction|Passive|Free Action|No Action)\*\*", line)
    if match:
        fields["action"] = match.group(1)
    else:
        match = re.search(r"\*\*(Procedure[^*]*)\*\*", line)
        if match:
            fields["action"] = match.group(1).strip()
    for key, label in (("range", "Range"), ("duration", "Duration"), ("cost", "Cost")):
        match = re.search(rf"\*\*{label}:\*\*\s*([^|]+)", line)
        if match:
            fields[key] = match.group(1).strip()
    return fields


def _next_nonblank(lines: list[str], start: int, stop: int) -> int | None:
    index = start
    while index < stop and not lines[index].strip():
        index += 1
    return index if index < stop else None


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" \t"))


def _is_top_bullet(line: str) -> bool:
    match = _BULLET_RE.match(line)
    return match is not None and not match.group(1).strip()


def _bullet_span(lines: list[str], start: int, indent: int, heading_starts: set[int]) -> int:
    end = start + 1
    while end < len(lines):
        if end in heading_starts:
            break
        line = lines[end]
        bullet = _PLAIN_BULLET_RE.match(line)
        if bullet and _indent(line) <= indent:
            break
        if not line.strip():
            nxt = end + 1
            while nxt < len(lines) and not lines[nxt].strip():
                nxt += 1
            if nxt >= len(lines) or nxt in heading_starts:
                break
            if _indent(lines[nxt]) == 0 and not lines[nxt].startswith("#"):
                break
        end += 1
    return _section_end(lines, end)


def _heading_probe(lines: list[str], heading: Heading) -> tuple[str | None, str | None, str | None, int | None]:
    """Prerequisite/stat probe under one heading.

    Returns (prerequisite text, prerequisite line, stat line, probe): probe is
    the first non-blank line after an optional Prerequisite line, or None when
    the first non-blank line is another bold stat lead (a heading entry, not a
    bullet list) or the heading is empty.
    """
    probe = _next_nonblank(lines, heading.start + 1, heading.end)
    prerequisite = None
    prerequisite_line = None
    stat_line = None
    if probe is not None and lines[probe].lstrip().startswith("**Prerequisite:**"):
        prerequisite = _prerequisite(lines[probe])
        prerequisite_line = lines[probe]
        stat_line = lines[probe]
        probe = _next_nonblank(lines, probe + 1, heading.end)
    elif probe is not None and lines[probe].lstrip().startswith("**"):
        stat_line = lines[probe]
        probe = None
    return prerequisite, prerequisite_line, stat_line, probe


def _bullet_entry(book: _Book, start: int, name: str, prerequisite: str | None,
                  prerequisite_line: str | None, cl: int | None,
                  heading_starts: set[int]) -> BibleEntry:
    """One bullet BibleEntry: span text with its governing Prerequisite line."""
    match = _BULLET_RE.match(book.lines[start])
    assert match is not None
    _, inside, italic = _lead_parts(match.group(2))
    fields, tags = _classify_paren(inside, italic)
    end = _bullet_span(book.lines, start, _indent(book.lines[start]), heading_starts)
    text = "\n".join(book.lines[start:end])
    if prerequisite_line is not None:
        text = prerequisite_line + "\n" + text
    return BibleEntry(
        name, text, book.rel_path, start + 1, end, book.digest,
        sha256(text.encode("utf-8")).hexdigest(), "bullet", cl, tags, prerequisite,
        fields["action"], fields["range"], fields["duration"], fields["cost"])


def _heading_entry(book: _Book, index: int, name: str, prerequisite: str | None,
                   stat_line: str | None, cl: int | None) -> BibleEntry:
    """One heading BibleEntry over its whole section span."""
    heading = book.headings[index]
    section = book.section(index)
    _, inside, italic = _lead_parts(heading.raw)
    tags = _classify_paren(inside, True)[1] if inside is not None and italic else ()
    fields = _stat_fields(stat_line) if stat_line else dict(_EMPTY_FIELDS)
    return BibleEntry(
        name, section.text, book.rel_path, section.line_start, section.line_end,
        section.file_sha256, section.section_sha256, "heading", cl, tags, prerequisite,
        fields["action"], fields["range"], fields["duration"], fields["cost"])


def _parse_book2(book: _Book) -> tuple[tuple[BibleEntry, ...], tuple[BibleGap, ...]]:
    lines = book.lines
    heading_starts = {heading.start for heading in book.headings}
    records: list[tuple[int, int, BibleEntry]] = []
    gaps: list[tuple[int, int, BibleGap]] = []
    seq = 0

    def enclosing_cl(before: int) -> int | None:
        for index in range(before - 1, -1, -1):
            heading = book.headings[index]
            if heading.level == 2:
                match = _CL_HEADING_RE.search(heading.raw)
                return int(match.group(1)) if match else None
        return None

    def add_gap(name: str, why: str, line_index: int) -> None:
        nonlocal seq
        gaps.append((line_index + 1, seq, BibleGap(book.rel_path, name, why, line_index + 1)))
        seq += 1

    def add_bullet(start: int, cl: int | None, prerequisite: str | None,
                   prerequisite_line: str | None = None) -> None:
        nonlocal seq
        match = _BULLET_RE.match(lines[start])
        assert match is not None
        name_part, _, _ = _lead_parts(match.group(2))
        for name in _names(name_part):
            if cl is None:
                add_gap(name, "no printed Cultivation Level", start)
            else:
                records.append((start + 1, seq, _bullet_entry(
                    book, start, name, prerequisite, prerequisite_line, cl, heading_starts)))
                seq += 1

    for index, heading in enumerate(book.headings):
        if heading.level != 3:
            continue
        cl = enclosing_cl(index)
        prerequisite, prerequisite_line, stat_line, probe = _heading_probe(lines, heading)
        if probe is not None and _is_top_bullet(lines[probe]):
            for line_index in range(heading.start + 1, heading.end):
                if _is_top_bullet(lines[line_index]):
                    add_bullet(line_index, cl, prerequisite, prerequisite_line)
            continue
        name_part, _, _ = _lead_parts(heading.raw)
        for name in _names(name_part):
            if cl is None:
                add_gap(name, "no printed Cultivation Level", heading.start)
            else:
                entry = _heading_entry(book, index, name, prerequisite, stat_line, cl)
                records.append((entry.line_start, seq, entry))
                seq += 1

    covered = [False] * len(lines)
    for heading in book.headings:
        if heading.level == 3:
            for line_index in range(heading.start, min(heading.end, len(lines))):
                covered[line_index] = True
    for line_index, line in enumerate(lines):
        if covered[line_index] or line_index in heading_starts:
            continue
        if _is_top_bullet(line):
            add_bullet(line_index, enclosing_cl_line(book, line_index), None)

    records.sort(key=lambda item: (item[0], item[1]))
    gaps.sort(key=lambda item: (item[0], item[1]))
    return tuple(item[2] for item in records), tuple(item[2] for item in gaps)


def enclosing_cl_line(book: _Book, line_index: int) -> int | None:
    for heading in reversed(book.headings):
        if heading.level == 2 and heading.start < line_index:
            match = _CL_HEADING_RE.search(heading.raw)
            return int(match.group(1)) if match else None
    return None


def _insight_prerequisite(lines: list[str], heading: Heading) -> tuple[str | None, int | None]:
    """Prerequisite text and its line index under one Book 5 level-3 heading.

    Most Insights print it as the first non-blank line; the Legacy block
    prints one lead sentence first, then ``Requires: ...``.
    """
    first = _next_nonblank(lines, heading.start + 1, len(lines))
    for probe in (first, _next_nonblank(lines, first + 1, len(lines)) if first is not None else None):
        if probe is None:
            break
        text = _prerequisite(lines[probe])
        if text is not None:
            return text, probe
        if probe != first:
            break
    return None, None


def _parse_book5(book: _Book) -> tuple[tuple[BibleEntry, ...], tuple[BibleGap, ...]]:
    lines = book.lines
    insights: list[int] = []
    for index, heading in enumerate(book.headings):
        if heading.level != 3:
            continue
        if _insight_prerequisite(lines, heading)[0] is not None:
            insights.append(index)
    insight_set = set(insights)
    records: list[tuple[int, int, BibleEntry]] = []
    gaps: list[tuple[int, int, BibleGap]] = []
    seq = 0
    current: int | None = None
    for index, heading in enumerate(book.headings):
        if heading.level <= 2:
            current = None
            continue
        if heading.level != 3:
            continue
        if index in insight_set:
            current = index
        elif current is None:
            name_part, _, _ = _lead_parts(heading.raw)
            for name in _names(name_part):
                gaps.append((heading.start + 1, seq, BibleGap(
                    book.rel_path, name,
                    "sub-rule heading with no preceding Insight entry", heading.start + 1)))
                seq += 1
    for index in insights:
        heading = book.headings[index]
        stop = len(lines)
        for follow in range(index + 1, len(book.headings)):
            if follow in insight_set or book.headings[follow].level <= 2:
                stop = book.headings[follow].start
                break
        end = _section_end(lines, stop)
        text = "\n".join(lines[heading.start:end])
        prerequisite, _ = _insight_prerequisite(lines, heading)
        cl_match = _CL_ANY_RE.search(prerequisite or "")
        cl = int(cl_match.group(1)) if cl_match else None
        name_part, inside, italic = _lead_parts(heading.raw)
        tags = _classify_paren(inside, True)[1] if inside is not None and italic else ()
        digest = sha256(text.encode("utf-8")).hexdigest()
        for name in _names(name_part):
            if cl is None:
                gaps.append((heading.start + 1, seq, BibleGap(
                    book.rel_path, name, "no printed Cultivation Level", heading.start + 1)))
            else:
                records.append((heading.start + 1, seq, BibleEntry(
                    name, text, book.rel_path, heading.start + 1, end, book.digest, digest,
                    "insight", cl, tags, prerequisite, None, None, None, None)))
            seq += 1
    records.sort(key=lambda item: (item[0], item[1]))
    gaps.sort(key=lambda item: (item[0], item[1]))
    return tuple(item[2] for item in records), tuple(item[2] for item in gaps)


def _parse_entries(book: _Book) -> tuple[tuple[BibleEntry, ...], tuple[BibleGap, ...]]:
    if book.rel_path.startswith("05_cultivation_insights/"):
        return _parse_book5(book)
    if book.rel_path.startswith("02_aspects_of_the_dao/"):
        return _parse_book2(book)
    return (), ()


@cache
def _parsed_entries(rel_path: str, root: Path | None, pin_list: str) -> tuple[tuple[BibleEntry, ...], tuple[BibleGap, ...]]:
    return _parse_entries(_bible_book(rel_path, root, pin_list))


def bible_entries(rel_path: str | Path, *, root: Path | None = None, pin_list: str = "PIN.txt") -> list[BibleEntry]:
    """Every Book 2 / Book 5 entry the pinned Bible prints, in printed order."""
    return list(_parsed_entries(Path(rel_path).as_posix(), root, pin_list)[0])


def bible_gaps(rel_path: str | Path, *, root: Path | None = None, pin_list: str = "PIN.txt") -> list[BibleGap]:
    """Printed entry-shaped names in one Bible file that fail closed (no entry)."""
    return list(_parsed_entries(Path(rel_path).as_posix(), root, pin_list)[1])


def bible_entry_by_name(rel_path: str | Path, name: str, *, root: Path | None = None,
                        pin_list: str = "PIN.txt") -> BibleEntry | None:
    """One printed Book 2 entry by name, after the reader's one normalization.

    Names compare through ``_title`` (case, punctuation and spacing), over
    the printed forms of one lead (whole, ``&``-parts, split names, tag
    parenthetical stripped). Top-level bullets that ``_parse_book2`` treats
    as entries or gaps match first; headings match next. Returns ``None``
    when no printed entry matches; raises ``BibleHeadingError`` when the
    winning tier matches more than one printed entry.
    """
    rel = Path(rel_path).as_posix()
    book = _bible_book(rel, root, pin_list)
    key = _title(name)
    if not key:
        return None
    lines = book.lines
    heading_starts = {heading.start for heading in book.headings}
    if rel.startswith("02_aspects_of_the_dao/"):
        parents: dict[int, str | None] = {}
        for heading in book.headings:
            if heading.level != 3:
                continue
            _, prerequisite_line, _, probe = _heading_probe(lines, heading)
            if probe is not None and _is_top_bullet(lines[probe]):
                parents[heading.start] = prerequisite_line

        def enclosing_l3(line_index: int) -> Heading | None:
            for heading in reversed(book.headings):
                if heading.level == 3 and heading.start < line_index < heading.end:
                    return heading
            return None

        matches: dict[tuple[int, int], BibleEntry] = {}
        for line_index, line in enumerate(lines):
            if not _is_top_bullet(line):
                continue
            parent = enclosing_l3(line_index)
            if parent is not None and parent.start not in parents:
                continue
            match = _BULLET_RE.match(line)
            assert match is not None
            name_part, _, _ = _lead_parts(match.group(2))
            candidate = next((c for c in _lead_candidates(name_part) if _title(c) == key), None)
            if candidate is None:
                continue
            prerequisite_line = parents.get(parent.start) if parent is not None else None
            entry = _bullet_entry(
                book, line_index, candidate,
                _prerequisite(prerequisite_line) if prerequisite_line else None,
                prerequisite_line, enclosing_cl_line(book, line_index), heading_starts)
            matches[(entry.line_start, entry.line_end)] = entry
        if len(matches) > 1:
            raise BibleHeadingError(f"{rel}: {len(matches)} Bible entries match {name!r}")
        if matches:
            return next(iter(matches.values()))
    heading_matches: dict[tuple[int, int], BibleEntry] = {}
    for index, heading in enumerate(book.headings):
        name_part, _, _ = _lead_parts(heading.raw)
        candidate = next((c for c in _lead_candidates(name_part) if _title(c) == key), None)
        if candidate is None:
            continue
        prerequisite, _, stat_line, _ = _heading_probe(lines, heading)
        entry = _heading_entry(book, index, candidate, prerequisite, stat_line,
                               enclosing_cl_line(book, heading.start))
        heading_matches[(entry.line_start, entry.line_end)] = entry
    if len(heading_matches) > 1:
        raise BibleHeadingError(f"{rel}: {len(heading_matches)} Bible entries match {name!r}")
    return next(iter(heading_matches.values())) if heading_matches else None


def bible_text_at_line(rel_path: str | Path, line_start: int) -> str:
    """The pinned Bible text a source line names, or ValueError if it names none.

    A mechanic's source line is where the pinned-Bible matcher found its text:
    a heading start, a line inside a Book 2 / Book 5 entry span, or a printed
    bullet (or numbered / prose line) the matcher slices as one block. Core
    rules, base abilities and other blocks printed without a Cultivation
    Level are matcher blocks, not bible_entries, so they resolve here by the
    same slice the matcher returns. A blank or out-of-range line names no
    text and fails closed.
    """
    book = _bible_book(rel_path)
    if isinstance(line_start, bool) or not isinstance(line_start, int) \
            or not 1 <= line_start <= len(book.lines) or not book.lines[line_start - 1].strip():
        raise ValueError(f"{rel_path}: no Bible text at line {line_start}")
    try:
        return bible_section_at_line(rel_path, line_start).text
    except ValueError:
        pass
    for entry in bible_entries(rel_path):
        if entry.line_start <= line_start <= entry.line_end:
            return entry.text
    return bible_index(BIBLE_ROOT).slice_entry_block(book.rel_path, line_start)[2]
