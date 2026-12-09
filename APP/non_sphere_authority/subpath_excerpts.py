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


@dataclass(frozen=True)
class BibleEntry:
    """One printed Book 2 / Book 5 entry from the pinned Bible.

    ``text`` is the verbatim span (heading entries reuse ``bible_section``;
    bullet entries run to the next same-or-lower-indent bullet, a blank line
    followed by unindented text, or a heading). Combined names share one
    span and one ``entry_sha256``. Structured fields are read only from
    where the Bible prints them and stay ``None``/empty when unprinted.
    ``base`` marks an entry printed under the Aspect's base-ability heading;
    the Bible prints no Cultivation Level there, so it stays ``None``.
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
    base: bool = False


@dataclass(frozen=True)
class BibleGap:
    """A printed entry-shaped name that fails closed (never returned as an entry)."""

    rel_path: str
    name: str
    why: str
    line_start: int | None = None


# A list item is a bullet or a numbered item; its bold lead is the printed name.
_LIST_ITEM_RE = re.compile(r"^([ \t]*)(?:[-*+]|\d+\.)[ \t]+")
_BULLET_RE = re.compile(r"^([ \t]*)(?:[-*+]|\d+\.)[ \t]+\*\*(.+?)(?:[:.]\*\*|\*\*[:.])")
_CL_HEADING_RE = re.compile(r"\(CL\s*(\d+)\+\)")
_CL_ANY_RE = re.compile(r"CL\s*(\d+)\+")
_CL_RANGE_RE = re.compile(r"CL\s*\d+\s*[+\-\u2013\u2014]\s*\d+\+")
_GM_GATED_RE = re.compile(r"GM-Gated", re.IGNORECASE)
_BASE_HEADING_RE = re.compile(r"\bBase Abilit(?:y|ies)\b")
_ACTION_WORDS = {"action", "bonus action", "reaction", "passive", "free action",
                 "no action", "object interaction", "interact"}
_EMPTY_FIELDS = {"action": None, "range": None, "duration": None, "cost": None}


def _printed_cl(inside: str | None, italic: bool) -> int | None:
    """The CL an entry prints in its own italic tag, e.g. *(CL 5+, Armor Training)*.

    A range or a GM gate prints no single acquisition level, so it gives None (fail closed).
    """
    if not inside or not italic:
        return None
    if _GM_GATED_RE.search(inside) or _CL_RANGE_RE.search(inside):
        return None
    match = _CL_ANY_RE.search(inside)
    return int(match.group(1)) if match else None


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
    # A comma alone is part of one printed name ("After You, Honored Guest").
    text = name_part.strip().strip("*").strip()
    if not re.search(r"[&/]", text):
        return [text] if text else []
    parts = re.split(r",?\s+(?:&|/)\s+", text)
    names: list[str] = []
    for part in parts:
        names.extend(head.strip() for head in part.split(",") if head.strip())
    return [name.strip().strip("*").strip() for name in names if name.strip()]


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
    return match is not None and not match.group(1)


def _entry_item(line: str) -> re.Match[str] | None:
    """A list item that is an entry: a top-level item, or a nested item with its own printed cost.

    A nested item without its own cost line is part of the parent entry's span (Addendum 2, 1a).
    """
    match = _BULLET_RE.match(line)
    if match is None:
        return None
    if not match.group(1):
        return match
    name_part, inside, italic = _lead_parts(match.group(2))
    return match if _classify_paren(inside, italic)[0]["cost"] else None


def _bullet_span(lines: list[str], start: int, indent: int, heading_starts: set[int]) -> int:
    end = start + 1
    while end < len(lines):
        if end in heading_starts:
            break
        line = lines[end]
        bullet = _LIST_ITEM_RE.match(line)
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


def _parse_book2(book: _Book) -> tuple[tuple[BibleEntry, ...], tuple[BibleGap, ...]]:
    lines = book.lines
    heading_starts = {heading.start for heading in book.headings}
    records: list[tuple[int, int, BibleEntry]] = []
    gaps: list[tuple[int, int, BibleGap]] = []
    seq = 0

    def enclosing_placement(before: int) -> tuple[int | None, bool]:
        # The entry's own heading encloses it: start at that level so only a
        # shallower heading above can decide, never a sibling of the same level.
        heading = book.headings[before]
        return _placement_above(book, heading.start, heading.level)

    def add_gap(name: str, why: str, line_index: int) -> None:
        nonlocal seq
        gaps.append((line_index + 1, seq, BibleGap(book.rel_path, name, why, line_index + 1)))
        seq += 1

    def add_bullet(start: int, cl: int | None, base: bool, prerequisite: str | None) -> None:
        nonlocal seq
        match = _BULLET_RE.match(lines[start])
        assert match is not None
        name_part, inside, italic = _lead_parts(match.group(2))
        fields, tags = _classify_paren(inside, italic)
        tag_cl = _printed_cl(inside, italic)
        if tag_cl is not None and not base:
            cl = tag_cl
        end = _bullet_span(lines, start, _indent(lines[start]), heading_starts)
        text = "\n".join(lines[start:end])
        digest = sha256(text.encode("utf-8")).hexdigest()
        for name in _names(name_part):
            if cl is None and not base:
                add_gap(name, "no printed Cultivation Level", start)
            else:
                records.append((start + 1, seq, BibleEntry(
                    name, text, book.rel_path, start + 1, end, book.digest, digest,
                    "bullet", cl, tags, prerequisite,
                    fields["action"], fields["range"], fields["duration"], fields["cost"], base)))
                seq += 1

    for index, heading in enumerate(book.headings):
        if heading.level != 3:
            continue
        cl, base = enclosing_placement(index)
        probe = _next_nonblank(lines, heading.start + 1, heading.end)
        prerequisite = None
        stat_line = None
        if probe is not None and lines[probe].lstrip().startswith("**Prerequisite:**"):
            prerequisite = _prerequisite(lines[probe])
            stat_line = lines[probe]
            probe = _next_nonblank(lines, probe + 1, heading.end)
        elif probe is not None and lines[probe].lstrip().startswith("**"):
            stat_line = lines[probe]
            probe = None
        if probe is not None and _is_top_bullet(lines[probe]):
            for line_index in range(heading.start + 1, heading.end):
                if _entry_item(lines[line_index]) is not None:
                    # A bullet's placement is its own line's: the heading that encloses it
                    # (this one, printing its CL) decides, never a heading above it.
                    add_bullet(line_index, *enclosing_placement_line(book, line_index), prerequisite)
            continue
        section = book.section(index)
        name_part, inside, italic = _lead_parts(heading.raw)
        tags = _classify_paren(inside, True)[1] if inside is not None and italic else ()
        fields = _stat_fields(stat_line) if stat_line else dict(_EMPTY_FIELDS)
        own_cl = None
        if prerequisite and not (_GM_GATED_RE.search(prerequisite) or _CL_RANGE_RE.search(prerequisite)):
            match = _CL_ANY_RE.search(prerequisite)
            own_cl = int(match.group(1)) if match else None
        tag_cl = _printed_cl(inside, italic)
        entry_cl = tag_cl if tag_cl is not None else (cl if cl is not None else own_cl)
        if base:
            entry_cl = None
        for name in _names(name_part):
            if entry_cl is None and not base:
                add_gap(name, "no printed Cultivation Level", heading.start)
            else:
                records.append((section.line_start, seq, BibleEntry(
                    name, section.text, book.rel_path, section.line_start, section.line_end,
                    section.file_sha256, section.section_sha256, "heading", entry_cl, tags,
                    prerequisite, fields["action"], fields["range"],
                    fields["duration"], fields["cost"], base)))
                seq += 1

    covered = [False] * len(lines)
    for heading in book.headings:
        if heading.level == 3:
            for line_index in range(heading.start, min(heading.end, len(lines))):
                covered[line_index] = True
    for line_index, line in enumerate(lines):
        if covered[line_index] or line_index in heading_starts:
            continue
        if _entry_item(line) is not None:
            add_bullet(line_index, *enclosing_placement_line(book, line_index), None)

    records.sort(key=lambda item: (item[0], item[1]))
    gaps.sort(key=lambda item: (item[0], item[1]))
    return tuple(item[2] for item in records), tuple(item[2] for item in gaps)


def _placement_above(book: _Book, before: int, start_level: int | None = None) -> tuple[int | None, bool]:
    """The nearest heading that ENCLOSES a line decides its CL; ranges and gates fail closed.

    A heading decides only for the lines it encloses: walking up from the line, a
    heading of the same or a shallower level than one already passed has ended its
    section and is skipped (a sibling's CL is never borrowed). ``start_level`` is the
    level of the entry's own heading, when the entry is one, so the walk begins
    inside it. A level-2 heading ends the search: its own CL decides, and a section
    without one gives none (a later realm heading above it is not the entry's).
    """
    innermost: int | None = start_level
    for heading in reversed(book.headings):
        if heading.start >= before:
            continue
        if innermost is not None and heading.level >= innermost:
            continue
        innermost = heading.level
        if heading.level == 2 and _BASE_HEADING_RE.search(heading.raw):
            return None, True
        if _GM_GATED_RE.search(heading.raw) or _CL_RANGE_RE.search(heading.raw):
            return None, False
        match = _CL_HEADING_RE.search(heading.raw)
        if match:
            return int(match.group(1)), False
        if heading.level == 2:
            return None, False
    return None, False


def enclosing_placement_line(book: _Book, line_index: int) -> tuple[int | None, bool]:
    return _placement_above(book, line_index)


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


_BACKGROUNDS_BOOK = "01_cultivators_handbook/13_backgrounds.md"
_BACKGROUND_NUMBER_RE = re.compile(r"^\d+\.\s*")


def _background_options(line: str) -> list[tuple[str, str, str]]:
    """(sphere, talent, state) printed in one Background's Aspect & Talent line.

    The Bible joins the options with middle dots as Sphere (*Talent* or *Talent*).
    A Dormant/Preparatory Aspect is bolded and its state is the italic marker
    (*(Dormant)*); a marker that also names a talent prints it after the dash
    (*(Dormant - Witness Seal)*), so the talent is the part after the dash.
    """
    options: list[tuple[str, str, str]] = []
    for part in line.split(":**", 1)[-1].split("\u00b7"):
        part = part.strip()
        if not part:
            continue
        plain = part.replace("**", "")
        sphere = plain.split("*")[0].strip(" (")
        for mark in re.findall(r"\*([^*]+)\*", plain):
            marker = mark.strip().strip("()").strip()
            low = marker.casefold()
            state = ""
            if low.startswith("dormant"):
                state = "Dormant"
            elif low.startswith("preparatory"):
                state = "Preparatory"
            if state:
                marker = marker.split("\u2014")[-1].strip() if "\u2014" in marker else ""
                if not marker or marker.casefold() in ("dormant", "preparatory"):
                    continue
            elif not marker or marker in (",", "or") or marker.startswith("choose"):
                continue
            options.append((sphere, marker, state))
    return options


def _parse_backgrounds(book: _Book) -> tuple[tuple[BibleEntry, ...], tuple[BibleGap, ...]]:
    """One entry per Background Aspect/Talent option; a Background prints no Cultivation Level."""
    records: list[tuple[int, int, BibleEntry]] = []
    seq = 0
    for heading in book.headings:
        if heading.level != 3:
            continue
        name_part, _, _ = _lead_parts(heading.raw)
        background = _BACKGROUND_NUMBER_RE.sub("", name_part).strip()
        for line_index in range(heading.start + 1, heading.end):
            line = book.lines[line_index]
            if "Aspect & Talent" not in line:
                continue
            span = line.strip()
            digest = sha256(span.encode("utf-8")).hexdigest()
            for sphere, talent, state in _background_options(line):
                records.append((line_index + 1, seq, BibleEntry(
                    talent, span, book.rel_path, line_index + 1, line_index + 1, book.digest, digest,
                    "background-route", None, (background, sphere, state),
                    None, None, None, None, None, False)))
                seq += 1
    return tuple(item[2] for item in records), ()


def _parse_entries(book: _Book) -> tuple[tuple[BibleEntry, ...], tuple[BibleGap, ...]]:
    if book.rel_path.startswith("05_cultivation_insights/"):
        return _parse_book5(book)
    if book.rel_path.startswith("02_aspects_of_the_dao/"):
        return _parse_book2(book)
    if book.rel_path == _BACKGROUNDS_BOOK:
        return _parse_backgrounds(book)
    return (), ()


@cache
def _parsed_entries(rel_path: str, root: Path | None, pin_list: str) -> tuple[tuple[BibleEntry, ...], tuple[BibleGap, ...]]:
    return _parse_entries(_bible_book(rel_path, root, pin_list))


def bible_entries(rel_path: str | Path, *, root: Path | None = None, pin_list: str = "PIN.txt") -> list[BibleEntry]:
    """Every Book 2 / Book 5 entry, and every Book 1 Background route option, the pinned Bible prints, in printed order."""
    return list(_parsed_entries(Path(rel_path).as_posix(), root, pin_list)[0])


def bible_gaps(rel_path: str | Path, *, root: Path | None = None, pin_list: str = "PIN.txt") -> list[BibleGap]:
    """Printed entry-shaped names in one Bible file that fail closed (no entry)."""
    return list(_parsed_entries(Path(rel_path).as_posix(), root, pin_list)[1])
