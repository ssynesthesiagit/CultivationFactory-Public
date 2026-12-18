#!/usr/bin/env python3
"""Rebind previously admitted Bible reviews, and every record of a moved hash, for certified line pairs.

Run from APP: python tools/rebind_aspect_bible.py OLD_BIBLE CHANGED_LINES [--path-map TSV] [--built BASE_REF].
OLD_BIBLE is a local copy of the previous pin, including its own matcher and its own digest list
(PIN.txt, or SHA256SUMS for a pin from before PIN.txt). Each key's old and new text come from the
builder's own resolver, so a hash moves only where the builder would bind it.

One rule decides every holder. A sha256 moves only where its place names the
thing it is the hash of: the Bible file's path, or the key. If any tracked file
outside the Bible copy and docs holds a hash about to move in a place that names
neither, nothing is written. Python files are never written.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
import hashlib
from itertools import zip_longest
import json
from pathlib import Path
import re
import subprocess
import sys

APP = Path(__file__).resolve().parents[1]
REPO = APP.parent
sys.path.insert(0, str(APP))

from tools.aspect_term_values import json_values  # noqa: E402
from tools.aspect_terms import aspect_terms  # noqa: E402


def line_pairs(path):
    lines = path.read_text(encoding="utf-8").splitlines()
    if len(lines) % 3:
        raise ValueError(f"Incomplete line pair in {path}")
    for header, old, new in zip(lines[::3], lines[1::3], lines[2::3]):
        if not (header.startswith("@@ ") and old.startswith("- ") and new.startswith("+ ")):
            raise ValueError(f"Invalid line pair: {header!r}")
        yield header[3:].rsplit(":", 1)[0], old[2:], new[2:]


def text_sha(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def uncertified_lines(old, new, pairs):
    """Compare two source texts, including an admitted ZIP review and its pinned successor.

    A different line count is never a wording-only change. Callers that have
    established equivalent section boundaries may pass the bounded texts.
    """
    left, right = old.splitlines(), new.splitlines()
    return [(a, b) for a, b in zip_longest(left, right)
            if a != b and (a is None or b is None or (a, b) not in pairs)]


def review_paths():
    from tools import typed_mechanics_helpers as typed

    yield typed.REVIEWED_FINAL
    yield from sorted((typed.REVIEWED_FINAL.parent / "reviewed_final.d").glob("*.json"))


def write_reviews(bindings, wording, *, pinned_paths=(), record_wording=None):
    """Write review bindings and return the IDs left untouched in pinned files."""
    kept = set()
    for path in review_paths():
        is_pinned = path in pinned_paths
        text = path.read_bytes().decode("utf-8")
        admitted = {key for key, row in json.loads(text)["mechanics"].items()
                    if key in bindings and row.get("text_sha256") == bindings[key][0]}

        def update(value, key, offset):
            if len(key) < 3 or key[0] != "mechanics" or key[1] not in admitted:
                return value
            old_sha, new_sha = bindings[key[1]]
            if key[2:] == ("text_sha256",):
                if value == old_sha:
                    if is_pinned:
                        kept.add(key[1])
                    else:
                        return new_sha
                return value
            if is_pinned:
                return value
            if record_wording is not None:
                return record_wording(key[1], value)
            return wording(value) if any(c.isspace() for c in value) else value

        changed = json_values(text, update)
        if changed != text:
            path.write_bytes(changed.encode("utf-8"))
    return kept


_SEARCH_SKIPS = ("APP/authority/bible/", "docs/")
_SHA = re.compile(r"(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])")
_SHA_BYTES = re.compile(_SHA.pattern.encode())
_PLACE = re.compile(r"(#.*|:\d+)$")
_DOCUMENT_LINES = re.compile(r"[^\n]*\n|[^\n]+")


class Stopped(Exception):
    """A hash about to move has a holder the rule cannot tie; nothing was written."""


@dataclass
class Held:
    """A Bible file, a file this run rewrites, or a key, with the sha256 values holders bind for it."""
    label: str           # a file's path, or a key
    hashes: dict         # old sha256 -> new sha256; equal when the value stays
    paths: tuple = ()    # a file's own paths; for a key, the paths of the Bible file holding its section
    renames: tuple = ()  # path map rows for the strings that name a moving Bible file
    size: tuple = None   # a changed file's (old, new) byte counts
    kept: bool = False   # not certified: its holders are listed and never moved
    key: bool = False    # a reviewed key: a review row tied to it carries its quoted wording along

    def named_by(self, value):
        place = _PLACE.sub("", value)
        return value == self.label or any(
            place == path or place.endswith("/" + path) or path.endswith("/" + place) for path in self.paths)


def path_renames(path):
    rows = [line.split("\t") for line in path.read_text(encoding="utf-8").splitlines() if line] if path else []
    if any(len(row) != 2 or not all(row) for row in rows):
        raise ValueError(f"Path map rows are old<TAB>new: {path}")
    return tuple(map(tuple, rows))


def mapped(value, renames):
    """Rename the start of every path component that a path map row names."""
    value = "/" + value
    for old, new in renames:
        value = value.replace("/" + old, "/" + new)
    return value[1:]


def _file_sha(data):
    return hashlib.sha256(data).hexdigest()


def _ties(document, table):
    """Apply the one holder rule to a parsed JSON document.

    A string equal to a held sha256 belongs to the nearest thing its place
    names: going outward from the string, a key on its path, then a string
    field of the object holding that key. It moves only when every thing named
    there agrees on one new value; a kept thing's holder is listed instead.
    """
    edits, tied, kept, reworded, key_named = {}, set(), Counter(), {}, 0

    def tie(value, path, above):
        nonlocal key_named
        for depth in range(len(path) - 1, -1, -1):
            box, key = above[depth], path[depth]
            if not isinstance(box, dict):
                continue
            for by_key in (True, False):
                owners = [thing for thing in table[value] if (thing.named_by(key) if by_key else any(
                    isinstance(field, str) and thing.named_by(field) for field in box.values()))]
                if not owners:
                    continue
                if all(thing.kept for thing in owners):
                    tied.add(path)
                    kept.update(thing.label for thing in owners)
                elif not any(thing.kept for thing in owners) and len({thing.hashes[value] for thing in owners}) == 1:
                    tied.add(path)
                    for thing in owners:
                        if thing.hashes[value] != value:
                            edits[path] = thing.hashes[value]
                            if thing.key:
                                reworded[path[:depth + 1] if by_key else path[:depth]] = thing.label
                        if thing.size and isinstance(above[-1], dict) and type(above[-1].get("size")) is int \
                                and above[-1]["size"] == thing.size[0]:
                            edits[(*path[:-1], "size")] = thing.size[1]
                        if by_key:
                            key_named += mapped(key, thing.renames) != key
                            continue
                        for name, field in box.items():
                            if isinstance(field, str) and thing.named_by(field):
                                edits[(*path[:depth], name)] = mapped(field, thing.renames)
                return

    def visit(node, path, above):
        if isinstance(node, dict):
            for key, value in node.items():
                visit(value, (*path, key), (*above, node))
        elif isinstance(node, list):
            for index, value in enumerate(node):
                visit(value, (*path, index), (*above, node))
        elif isinstance(node, str) and node in table:
            tie(node, path, above)

    visit(document, (), ())
    return edits, tied, kept, reworded, key_named


def _holders(path, text, table, reword):
    """One file under the holder rule: new text, lines of untied moving hashes, kept holders, key-named paths."""
    is_jsonl = path.suffix == ".jsonl"
    out, untied, kept, key_named, start = [], [], Counter(), 0, 0
    for source in (_DOCUMENT_LINES.findall(text) if is_jsonl else [text]):
        hits = [match for match in _SHA.finditer(source) if match[0] in table]
        explained, changed = set(), source
        if hits and (is_jsonl or path.suffix == ".json"):
            try:
                document = json.loads(source)
            except ValueError:
                document = None
            edits, tied, held, reworded, named = _ties(document, table)
            kept.update(held)
            key_named += named

            def change(value, where, offset):
                if where in tied:
                    explained.add(offset + 1)
                if where in edits:
                    return edits[where]
                if reword and isinstance(value, str) and any(
                        where[:size] in reworded for size in range(len(where) + 1)):
                    return reword(value)
                return value

            if tied:
                changed = json_values(source, change, numbers=True)
        for match in hits:
            if match.start() not in explained:
                if any(not thing.kept and thing.hashes[match[0]] != match[0] for thing in table[match[0]]):
                    untied.append(text.count("\n", 0, start + match.start()) + 1)
                kept.update(thing.label for thing in table[match[0]] if thing.kept)
        out.append(changed)
        start += len(source)
    return "".join(out), untied, kept, key_named


def _git(*args):
    return subprocess.run(["git", "-C", str(REPO), *args], check=True, capture_output=True).stdout


def tracked_files():
    """Every tracked file outside the pinned Bible copy and docs."""
    names = _git("ls-files", "-z").decode("utf-8").split("\0")
    return [REPO / name for name in names if name and not name.startswith(_SEARCH_SKIPS)]


def move_holders(things, reviews=(), reword=None):
    """Move every holder of the given things by the one rule, or stop before any write.

    Files this run rewrites become things themselves, so a record of their
    sha256 and size moves by the same rule; that repeats until it settles.
    """
    def label(path):
        return path.relative_to(REPO).as_posix() if path.is_relative_to(REPO) else str(path)

    reviews, found = set(reviews), {}
    for path in dict.fromkeys([*tracked_files(), *sorted(reviews)]):
        if path.is_file():
            found[path] = {token.decode() for token in _SHA_BYTES.findall(path.read_bytes())}
    chain, done = {}, {}
    for _round in range(9):
        table = defaultdict(list)
        for thing in (*things, *chain.values()):
            for old in thing.hashes:
                table[old].append(thing)
        results = {}
        for path, tokens in found.items():
            held = sorted(tokens & table.keys())
            if held:
                sign = (path, tuple((old, thing.label, thing.hashes[old], thing.kept)
                                    for old in held for thing in table[old]))
                if sign not in done:
                    data = path.read_bytes()
                    text, *rest = _holders(path, data.decode("utf-8", "surrogateescape"), table,
                                           reword if path in reviews else None)
                    done[sign] = (data, text.encode("utf-8", "surrogateescape"), *rest)
                results[path] = done[sign]
        rewritten = {
            path: Held(label(path), {_file_sha(old): _file_sha(new)}, (label(path),), size=(len(old), len(new)))
            for path, (old, new, *_rest) in results.items() if old != new}
        if rewritten == chain:
            break
        chain = rewritten
    else:
        raise ValueError("rebind: files that record each other's sha256 do not settle")
    untied = [f"STOPPED: rebind: {label(path)}:{line} holds a moved hash with no path or key field"
              for path, result in sorted(results.items()) for line in result[2]]
    if untied:
        raise Stopped("\n".join(untied))
    kept = defaultdict(dict)
    for path, result in sorted(results.items()):
        for name, count in sorted(result[3].items()):
            kept[name][label(path)] = count
    for path in rewritten:
        path.write_bytes(results[path][1])
    return {
        "rewritten": sorted(label(path) for path in rewritten),
        "kept_holders": kept,
        "paths_in_keys": {label(path): result[4] for path, result in sorted(results.items()) if result[4]},
    }


def rebind(old_root, pairs_path, path_map_path=None, built=None):
    from non_aspect_authority.subpath_excerpts import BIBLE_ROOT, BibleHeadingError, resolve_bible
    from tools import build_typed_mechanics_authority as builder
    from tools import typed_mechanics_helpers as typed

    pairs = defaultdict(set)
    for rel, old, new in line_pairs(pairs_path):
        pairs[rel].add((old, new))
    renames = path_renames(path_map_path)
    # The old pin's files are verified against its own list, as the pinned Bible's are against PIN.txt.
    old_pin = (old_root, "PIN.txt" if (old_root / "PIN.txt").is_file() else "SHA256SUMS")

    def resolve(key, text, *pin):
        """The builder's reading of one key: (file, line, end line, text, text sha256), then a heading error."""
        try:
            found = resolve_bible(key, text, *pin)
        except BibleHeadingError as error:
            return None, str(error)
        if found is None:
            return None, None
        section, source = found
        return (source["path"].removeprefix("authority/bible/"), source["line"], source["end_line"],
                section, source["text_sha256"]), None

    finals = typed.load_finals()
    old_mapped, new_mapped = set(), set()
    before, after, kept, keys = set(), set(), {}, {}
    gaps = defaultdict(Counter)
    rows = typed._gather_sources()
    for row in rows:
        key = row["id"]
        old, old_error = resolve(key, row["text"], *old_pin)
        new, new_error = resolve(key, row["text"])
        if old:
            old_mapped.add(key)
            gaps[old[0].split("/")[0]]["old_mapped"] += 1
        if new:
            new_mapped.add(key)
            gaps[new[0].split("/")[0]]["new_mapped"] += 1
        current = finals.get(key, {}).get("text_sha256")
        old_sha = old[4] if old else None
        new_sha = new[4] if new else None
        # A key whose text changed is kept unless every changed line is a certified pair on a mapped path.
        why = None
        if old_error or new_error:
            why = {"error": old_error or new_error}
        elif old and not new:
            why = {"error": "no section in the pinned Bible"}
        elif old and old_sha != new_sha:
            uncertified = uncertified_lines(old[3], new[3], pairs[old[0]])
            if uncertified:
                why = {"first_uncertified_line": uncertified[0], "uncertified_lines": len(uncertified)}
            elif mapped(old[0], renames) != new[0]:
                why = {"error": f"the path map does not lead to {new[0]}"}
        if why:
            place = {"file": old[0], "line": old[1], "heading": old[3].partition("\n")[0]} if old else {}
            kept[key] = {**place, **why}
        if old and (why or old_sha != new_sha):
            keys[key] = Held(key, {old_sha: old_sha if why else new_sha},
                             (old[0], mapped(old[0], renames)), kept=bool(why), key=True)
        bound = old_sha is not None and current == old_sha
        if bound:
            before.add(key)
            gaps[old[0].split("/")[0]]["old_switched"] += 1
        if new_sha and (current == new_sha or (bound and not why)):
            after.add(key)
            gaps[new[0].split("/")[0]]["new_switched"] += 1

    # The built rules text of a key is bound by its own sha256. (The clarified
    # player text used to be checked here too; it is now projected from the
    # rules text at read time, so the rules binding is the only stored chain.)
    unsettled = set()
    if built:
        for path, texts in ((builder.RULES_TEXT, lambda data: data),):
            was = texts(json.loads(_git("show", f"{built}:{path.relative_to(REPO).as_posix()}")))
            now = texts(json.loads(path.read_bytes()))
            for key, thing in keys.items():
                if isinstance(was.get(key), str):
                    old_sha = text_sha(was[key])
                    new_sha = old_sha if thing.kept else text_sha(now[key]) if isinstance(now.get(key), str) else None
                    if new_sha is None or thing.hashes.setdefault(old_sha, new_sha) != new_sha:
                        unsettled.add(key)

    files = {"moved": [], "kept": {}, "gone": []}
    things = list(keys.values())
    for path in sorted(path for path in old_root.rglob("*") if path.is_file()):
        rel = path.relative_to(old_root).as_posix()
        paths = (rel, mapped(rel, renames))
        target = BIBLE_ROOT / paths[1]
        old_bytes = path.read_bytes()
        old_sha = _file_sha(old_bytes)
        if not target.is_file():
            files["gone"].append(rel)
            things.append(Held(rel, {old_sha: old_sha}, paths, kept=True))
            continue
        new_bytes = target.read_bytes()
        if new_bytes == old_bytes:
            if paths[0] != paths[1]:
                things.append(Held(rel, {old_sha: old_sha}, paths, renames))
            continue
        try:
            uncertified = uncertified_lines(old_bytes.decode("utf-8"), new_bytes.decode("utf-8"), pairs[rel])
        except UnicodeDecodeError:
            uncertified = [("not text", "not text")]
        if uncertified:
            files["kept"][rel] = uncertified[0]
            things.append(Held(rel, {old_sha: old_sha}, paths, kept=True))
        else:
            files["moved"].append(rel)
            things.append(Held(rel, {old_sha: _file_sha(new_bytes)}, paths, renames, (len(old_bytes), len(new_bytes))))

    moved = move_holders(
        things,
        (*review_paths(), builder.REVIEWS),
        lambda value: aspect_terms(value) if any(c.isspace() for c in value) else value)
    return {
        "sources": len(rows),
        "mapped_before": len(old_mapped), "mapped_after": len(new_mapped),
        "mapping_added": sorted(new_mapped - old_mapped), "mapping_lost": sorted(old_mapped - new_mapped),
        "switched_before": len(before), "switched_after": len(after),
        # Every key whose text changed is in exactly one of these, whether or not a final binds it.
        "rebound": sorted(key for key, thing in keys.items() if not thing.kept), "kept": kept,
        "by_book": gaps, "files": files, "built_unsettled": sorted(unsettled), **moved,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("old_bible", type=Path)
    parser.add_argument("changed_lines", type=Path)
    parser.add_argument("--path-map", type=Path, help="old<TAB>new rows for renamed Bible folders and files")
    parser.add_argument("--built", metavar="BASE_REF",
                        help="after a build: also move holders of each key's rules text and clarified text, "
                             "from their sha256 at this commit to their sha256 on disk")
    args = parser.parse_args()
    try:
        result = rebind(args.old_bible, args.changed_lines, args.path_map, args.built)
    except Stopped as stop:
        sys.exit(str(stop))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
