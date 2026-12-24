"""The world book: short pages on one subject each, in plain text files anyone can edit in ``book/``.

Every turn the game looks up the pages that matter and hands them to the game master, who never has to search.
A page is a ``## Title`` and the paragraph under it. What follows ``Secret:`` is for the game master alone.
Lines that start with ``- `` are possible answers to a mystery: each new world draws one from every block of them.
The far places of a land (``regions/*_roads.md``) are pages too.
An answer may be followed by the signs it gives of itself, each after `` > ``. They become news one after another (days.py).
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import re

BOOK, REGIONS = Path(__file__).with_name("book"), Path(__file__).with_name("regions")
ANSWERS = re.compile(r"(?:^- [^\n]+\n?)+", re.M)


def books(region: str) -> tuple[str, ...]:
    """The files that hold true in this land."""
    return "everywhere", "running", region


def cases(file: Path) -> list[tuple[str, str, list[str]]]:
    """From a file of cases: the part each stands in, what it is about, and the four ways it can go."""
    return [(part, case, re.findall(r"^- (.+)$", ways, re.M)) for part, text in re.findall(r"^# ([^\n]+)\n(.*?)(?=^# |\Z)", file.read_text(encoding="utf-8"), re.M | re.S)
            for case, ways in re.findall(r"^## (.+)\n((?:- .+\n?)+)", text, re.M)]


def ref(book: str, title: str) -> str:
    return f"p:{book}:{title}"


def _written() -> list[tuple[str, str, str]]:
    return [(file.stem, title.strip(), text) for file in sorted(BOOK.glob("*.md"))
            for title, text in re.findall(r"^## ([^\n]+)\n(.*?)(?=^#|\Z)", file.read_text(encoding="utf-8"), re.M | re.S)] + [
        (file.stem.removesuffix("_roads"), title, f"{about} It is {days} day{'s' * (days != '1')} from the town, {by}.") for file in sorted(REGIONS.glob("*_roads.md"))
        for title, days, by, about in re.findall(r"^## (.+)\n(\d+) \|.*\| (.+)\n.+\n(.+)$", file.read_text(encoding="utf-8"), re.M)]


def pages() -> dict[str, str]:
    """Every page by its reference, as it reads today, without the answers to its mysteries."""
    return {ref(file, title): f"{title}. {' '.join(ANSWERS.sub('', text).split())}" for file, title, text in _written()}


def mysteries() -> dict[str, list[list[str]]]:
    """The possible answers on each page that has any, block by block."""
    return {ref(file, title): [[line.split(" > ")[0] for line in re.findall(r"^- ([^\n]+)", block, re.M)] for block in blocks]
            for file, title, text in _written() if (blocks := ANSWERS.findall(text))}


@lru_cache(maxsize=4)
def signs(region: str) -> dict[str, list[str]]:
    """The answers that show themselves in this land in time, and how."""
    return {answer: shown for file, _, text in _written() if file in books(region) for line in re.findall(r"^- ([^\n]+)", text, re.M) for answer, *shown in [line.split(" > ")] if shown}
