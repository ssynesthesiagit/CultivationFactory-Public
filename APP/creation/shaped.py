"""Asks a model for lines of ``TAG | what`` in a given shape.

The shape is a grammar that names every word that is allowed in a line. A local model cannot write outside of it. The answer of any
other one is brought into it afterwards: sentences stay as they are written, and where one of a few names had to be chosen, the nearest is taken.
"""
from __future__ import annotations

from difflib import SequenceMatcher
from functools import lru_cache
import json
import re
from typing import Any, Callable

from story import models

PARTS = re.compile(r'"(?:[^"\\]|\\.)*"|[()|]|\w+')
STRICT = """

Write these lines and nothing else, each beginning with its word in capitals and |. Take every name exactly as it is printed above, and only names that are offered there.
{few}"""
FEW = "These lines begin with one of their own words:\n"


def ask(row: dict[str, Any], system: str, talk: list[str], on_text: Callable[[str], Any] = lambda text: None, *, limit: int, shape: str, **habits: Any) -> str:
    """The answer, in its shape. ``on_text`` gets it as it grows. ``habits`` are settings that only a local model knows."""
    if models.local(row):
        return models.ask({**row, "options": {**row.get("options", {}), **habits}}, system, talk, on_text, limit=limit, shape=shape)
    written = done = ""

    def heard(text: str) -> Any:
        nonlocal written, done
        lines, _, growing = text.rpartition("\n")
        if lines != written:
            written, done = lines, fitted(lines, shape, whole=False)
        return on_text(done + growing)

    said = models.ask(row, system, [*talk[:-1], talk[-1] + STRICT.format(few=few(shape))], heard, limit=2 * limit, shape=shape)
    if "|" not in said:
        raise OSError("The answer has none of the lines.")
    answer = fitted(said, shape)
    on_text(answer)
    return answer


@lru_cache(maxsize=4)
def _rules(shape: str) -> dict[str, list]:
    """The rules of a grammar as trees: a list of ways, each a list of texts, names of rules and further lists. A rule of signs is a sentence and left out."""
    def ways(parts: list[str], at: int) -> tuple[list, int]:
        found: list[list] = [[]]
        while at < len(parts) and parts[at] != ")":
            if parts[at] == "|":
                found.append([])
            elif parts[at] == "(":
                inner, at = ways(parts, at + 1)
                found[-1].append(inner)
            else:
                found[-1].append(json.loads(parts[at]) if parts[at][0] == '"' else (parts[at],))
            at += 1
        return found, at

    rows = dict(line.split(" ::= ", 1) for line in shape.strip().split("\n"))
    return {name: ways(PARTS.findall(row), 0)[0] for name, row in rows.items() if name == "root" or not re.match(r"\[|said|title", row)}


def _starts(part: Any, rules: dict[str, list]) -> list[str]:
    """What a part of a rule can begin with, up to the end of the line."""
    if isinstance(part, list):
        return [one for way in part for one in _starts(way[0], rules)]
    return [part.split("\n")[0]] if isinstance(part, str) else _starts(rules[part[0]], rules) if part[0] in rules else [""]


def few(shape: str) -> str:
    """The lines that begin with one of a few words, with these words."""
    rules, found = _rules(shape), {}

    def visit(way: list, tag: str) -> str:
        for part in way:
            if isinstance(part, str):
                last = part.split("\n")[-1]
                tag = last.partition(" | ")[0] if " | " in last else ""
            elif ways := part if isinstance(part, list) else rules.get(part[0]):
                if tag:
                    found.setdefault(tag, {}).update(dict.fromkeys(_starts(ways, rules)))
                tag = [visit(one, "") for one in ways][-1]
            else:
                tag = ""
        return tag

    visit(rules["root"][0], "")
    rows = [f"{tag}: {' / '.join(words)}" for tag, words in found.items() if len(words) <= 12]
    return FEW + "\n".join(rows) if rows else ""


def fitted(answer: str, shape: str, *, whole: bool = True) -> str:
    """The answer in its shape. One that is still being written ends before the first line that is not there yet."""
    rules, out, rest, last, fresh = _rules(shape), [], "", "", True
    lines: dict[str, str] = {}
    for line in answer.split("\n"):
        tag, bar, said = line.partition("|")
        if bar:
            lines.setdefault(tag.strip(" *-"), said.strip(" *"))

    def nearest(ways: list) -> list:
        said = rest.lower()
        piece = re.split(r"[;,|]", said)[0].strip()
        near = lambda name: 1 + len(name) if name and said.startswith(name) else max(SequenceMatcher(None, name, one).ratio() for one in {piece, said[:80]})
        found = [(max(near(one.lower()) for one in _starts(way[0], rules)), way) for way in ways]
        best, way = max(found, key=lambda one: one[0])
        return way if best > .6 else next((way for way in ways if last and last in _starts(way[0], rules)), way)  # a place without an answer of its own repeats the one before

    def walk(way: list) -> bool:
        nonlocal rest, last, fresh
        for part in way:
            if isinstance(part, list) or isinstance(part, tuple) and part[0] in rules:
                ways = part if isinstance(part, list) else rules[part[0]]
                if not walk(nearest(ways) if len(ways) > 1 else ways[0]):
                    return False
            elif isinstance(part, tuple):
                said, bar, after = rest.partition("|")
                out.append(said.strip())
                rest = bar + after
            else:
                for number, text in enumerate(part.split("\n")):
                    fresh = fresh or number > 0
                    if not text:
                        continue
                    if fresh:
                        tag, _, text = text.partition(" | ")
                        if not whole and tag not in lines:
                            return False
                        rest, fresh = lines.get(tag, ""), False
                        out.append(("\n" if out else "") + tag + " | ")
                    if rest.lower().startswith(text.lower()):
                        rest = rest[len(text):].lstrip()
                    elif not re.search(r"\w", text):
                        rest = "".join(re.split("[;,|/]" if text.strip() in ";," else re.escape(text.strip()), rest, maxsplit=1)[1:]).lstrip()
                    if re.search(r"\w", text):
                        last = text
                    out.append(text)
        return True

    finished = walk(rules["root"][0])
    return "".join(out) + ("" if finished or not out else "\n")
