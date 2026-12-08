"""A typed mechanic key's printed Bible block: its text and its provenance.

The pinned Bible is public (owner 2026-11-30: the full pinned folder may be public), so this lookup reads only
authority/bible and the Subpath excerpt metadata. It never opens the bundled compendium archive or a model
proposal, which is why it lives apart from tools/typed_mechanics_helpers.py (that module gathers rows from the
compendium too, so a test importing it needs private material). Users: tools/typed_mechanics_helpers.py (printed
row gathering), tools/rebind_aspect_bible.py (a pin move) and the tests that read one row's printed block.
"""
from __future__ import annotations

import hashlib
import importlib.util
import sys
from functools import lru_cache
from pathlib import Path

from non_sphere_authority.subpath_excerpts import bible_section, subpath_excerpt

APP = Path(__file__).resolve().parents[1]

BIBLE_ROOT = APP / "authority/bible"


@lru_cache(maxsize=None)
def bible_index(root: Path):
    """The pinned Bible's matcher; a copy of another pin is read by that pin's own matcher."""
    if root == BIBLE_ROOT:
        from authority.bible.tools.check_damage_floor import BibleIndex
        return BibleIndex(root)
    name = "_bible_matcher_" + hashlib.sha256(str(root).encode("utf-8")).hexdigest()[:16]
    spec = importlib.util.spec_from_file_location(name, root / "tools/check_damage_floor.py")
    matcher = importlib.util.module_from_spec(spec)
    sys.modules[name] = matcher
    spec.loader.exec_module(matcher)
    return matcher.BibleIndex(root)


@lru_cache(maxsize=None)
def bible_file_sha(root: Path, rel: str) -> str:
    return hashlib.sha256((root / rel).read_bytes()).hexdigest()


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
                   "text_sha256": hashlib.sha256(bible.encode("utf-8")).hexdigest()}
