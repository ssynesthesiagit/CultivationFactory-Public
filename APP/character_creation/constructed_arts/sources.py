"""Quote published source blocks bound by hash, and resolve pinned Bible sections.

Bible sections come from ``non_aspect_authority.subpath_excerpts.bible_section``
(rel_path + line range + file SHA against the Bible PIN).

A locked talent record carries only a source anchor (``line:N:column:M``)
into a pack source file and that file's SHA-256.  The constructors quote the
printed block at that anchor so a technique's effect text is the published
text, never a paraphrase.  The file must hash to the record's source hash or
nothing is quoted.
"""
from __future__ import annotations

import functools
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Mapping

from app.core import resolve_stored_data_path
from bible_sections import STORE_PATH, section_store
from non_aspect_authority.subpath_excerpts import BibleSection, bible_line_span, bible_section

_ANCHOR_RE = re.compile(r"^line:(\d+)(?::column:(\d+))?$")
_HEADING_RE = re.compile(r"^(#{1,6})\s")
_MAX_BLOCK_LINES = 80
_MAX_BLOCK_CHARS = 4000


def installed_factory_root(vendor_dir: Path) -> Path | None:
    """Return the extracted pack root the adapter configured, if any."""
    config = Path(vendor_dir) / "factory_adapter.json"
    if not config.is_file():
        return None
    try:
        root = json.loads(config.read_text(encoding="utf-8")).get("factory_root")
    except (OSError, ValueError):
        return None
    if not isinstance(root, str) or not root:
        return None
    # ``vendor_dir`` is the settings vendor dir, i.e. ``<data_dir>/vendor``.
    return resolve_stored_data_path(root, Path(vendor_dir).parent)


@functools.lru_cache(maxsize=32)
def _verified_source_lines(path: str, expected_hash: str, size: int, mtime_ns: int) -> tuple[str, ...] | None:
    """Read and hash-verify one source file once per (path, hash, size, mtime).

    A compile reads the same multi-megabyte compendium for every constructed
    art it materializes; the verified lines are immutable for the life of
    the extracted pack, so identical bytes are not re-read and re-hashed.
    """

    data = Path(path).read_bytes()
    if hashlib.sha256(data).hexdigest() != expected_hash:
        return None
    return tuple(data.decode("utf-8", errors="replace").splitlines())


def _source_lines(factory_root: Path, source_path: str, expected_hash: str) -> list[str] | None:
    root = Path(factory_root).resolve()
    path = (root / source_path).resolve()
    try:
        path.relative_to(root)
    except ValueError:
        return None
    try:
        stat = path.stat()
    except OSError:
        return None
    if not path.is_file():
        return None
    lines = _verified_source_lines(str(path), expected_hash, stat.st_size, stat.st_mtime_ns)
    return None if lines is None else list(lines)


@functools.cache
def native_source_catalog(app: Path) -> dict:
    """Shared read-only catalog of native Art construction profiles."""
    return json.loads((app / "combat/rules/native_art_sources.json").read_bytes())


def _compiled_quotation(source: Mapping[str, Any]) -> str:
    """Resolve a compiled Bible anchor against the stored block passages."""
    path = source.get("factory_source_path") or source.get("path")
    file_hash = source.get("source_file_sha256") or source.get("source_hash")
    anchor = _ANCHOR_RE.fullmatch(str(source.get("anchor", "")))
    if not anchor:
        return ""
    start = int(anchor[1])
    row = section_store(STORE_PATH).get(path, {}).get(str(start))
    if row is None or file_hash != row["source_file_sha256"]:
        return ""
    if source.get("path", path) != path or source.get("source_hash", file_hash) != file_hash:
        return ""
    return row["text"]


def published_block(factory_root: Path | None, source: Mapping[str, Any]) -> str:
    """Return the printed block at a record's source anchor, or an empty string.

    The block runs from the anchored line to the next heading of the same or
    a higher level, bounded in size.  An unverifiable source yields nothing
    rather than a guess.
    """
    if isinstance(source, Mapping) and str(source.get("factory_source_path") or source.get("path", "")).startswith("authority/bible/"):
        return _compiled_quotation(source)
    if factory_root is None or not isinstance(source, Mapping):
        return ""
    path = source.get("path")
    anchor = source.get("anchor")
    expected_hash = source.get("source_hash")
    if not isinstance(path, str) or not isinstance(anchor, str) or not isinstance(expected_hash, str):
        return ""
    match = _ANCHOR_RE.match(anchor)
    if not match:
        return ""
    lines = _source_lines(factory_root, path, expected_hash)
    if lines is None:
        return ""
    start = int(match.group(1)) - 1
    if start < 0 or start >= len(lines):
        return ""
    heading = _HEADING_RE.match(lines[start])
    level = len(heading.group(1)) if heading else 6
    block = [lines[start]]
    for index in range(start + 1, min(start + _MAX_BLOCK_LINES, len(lines))):
        next_heading = _HEADING_RE.match(lines[index])
        if next_heading and len(next_heading.group(1)) <= level:
            break
        block.append(lines[index])
    text = "\n".join(block).strip()
    return text[:_MAX_BLOCK_CHARS]


def _bible_pointer_text(source: Mapping[str, Any]) -> str:
    """Read a Bible line span from the pinned Bible; empty unless both hashes match."""
    path = str(source.get("factory_source_path") or source.get("path"))
    try:
        section = bible_line_span(path.removeprefix("authority/bible/"), source.get("line_start"), source.get("line_end"))
    except (OSError, ValueError):
        return ""
    file_hash = source.get("source_file_sha256") or source.get("source_hash")
    if section.file_sha256 != file_hash or section.section_sha256 != source.get("section_sha256"):
        return ""
    return section.text


def published_section(factory_root: Path | None, source: Mapping[str, Any]) -> str:
    """Return an exact source section after file and section hash checks.

    Non-Aspect Path projections carry explicit line bounds in their proof.
    The ordinary ``published_block`` helper intentionally caps a generic
    anchor; this reader uses those bounds and the section commitment so a
    constructed art cannot silently consume a truncated or adjacent feature.
    """
    if not isinstance(source, Mapping):
        return ""
    if source.get("source_kind") == "bible_section":
        # Owner progressions live outside the sealed Factory; their rules
        # text is the pinned Bible passage resolved by the owner loader.
        from non_aspect_authority.owner_subpaths import published_owner_section
        return published_owner_section(Path(__file__).resolve().parents[2], source)
    if str(source.get("factory_source_path") or source.get("path", "")).startswith("authority/bible/"):
        return _bible_pointer_text(source)
    if factory_root is None:
        return ""
    path_value = source.get("factory_source_path") or source.get("path")
    file_hash = source.get("source_file_sha256") or source.get("source_hash")
    start = source.get("line_start")
    end = source.get("line_end")
    section_hash = source.get("section_sha256")
    if (
        not isinstance(path_value, str)
        or not isinstance(file_hash, str)
        or type(start) is not int
        or type(end) is not int
        or start < 1
        or end < start
        or not isinstance(section_hash, str)
    ):
        return ""
    path = (Path(factory_root) / path_value).resolve()
    try:
        path.relative_to(Path(factory_root).resolve())
    except ValueError:
        return ""
    try:
        data = path.read_bytes()
    except OSError:
        return ""
    if hashlib.sha256(data).hexdigest() != file_hash:
        return ""
    lines = data.decode("utf-8", errors="replace").splitlines()
    if end > len(lines):
        return ""
    # Some locators end one blank line past the hashed section (the last
    # feature before a Part heading).  Blank lines carry no rules text, so
    # drop trailing blanks one at a time; only an exact hash match counts.
    while end >= start:
        section = "\n".join(lines[start - 1 : end])
        if hashlib.sha256(section.encode("utf-8")).hexdigest() == section_hash:
            return section
        if lines[end - 1].strip():
            break
        end -= 1
    return ""


COMMON_DAO_ASPECTS_BOOK = "07_immortal_arts_and_mythic/02_common_dao_aspects.md"
RESTRICTED_DAO_ASPECTS_BOOK = "07_immortal_arts_and_mythic/03_restricted_dao_aspects.md"
IMMORTAL_CONSTRUCTION_BOOK = "07_immortal_arts_and_mythic/01_immortal_art_construction.md"
IMMORTAL_CONSTRUCTION_HEADING = "Immortal Art Construction — Nascent Soul & Beyond (CL 15+)"
_RESTRICTED_ASPECTS = frozenset({"Fate", "Time", "Soul", "Heaven"})


def bible_provenance(section: BibleSection, source_id: str | None = None) -> dict[str, Any]:
    """Provenance for one pinned Bible section: rel_path, line range, PIN file SHA."""
    provenance: dict[str, Any] = {
        "path": "authority/bible/" + section.rel_path,
        "rel_path": section.rel_path,
        "anchor": f"line:{section.line_start}",
        "line_start": section.line_start,
        "line_end": section.line_end,
        "file_sha256": section.file_sha256,
        "source_hash": section.file_sha256,
        "section_sha256": section.section_sha256,
    }
    if isinstance(source_id, str) and source_id:
        provenance["source_id"] = source_id
    return provenance


def dao_aspect_section(display_name: str, heading: str | None = None) -> BibleSection:
    """Resolve one Dao Divinity section from the pinned Bible, or a subsection inside it."""
    book = RESTRICTED_DAO_ASPECTS_BOOK if display_name in _RESTRICTED_ASPECTS else COMMON_DAO_ASPECTS_BOOK
    section = bible_section(book, f"Dao Divinity: {display_name}")
    if heading is None:
        return section
    return bible_section(book, heading, within=section)


def immortal_construction_section() -> BibleSection:
    """Resolve the pinned Bible Immortal Art construction document."""
    return bible_section(IMMORTAL_CONSTRUCTION_BOOK, IMMORTAL_CONSTRUCTION_HEADING)


__all__ = [
    "bible_provenance",
    "dao_aspect_section",
    "immortal_construction_section",
    "installed_factory_root",
    "published_block",
    "published_section",
]
