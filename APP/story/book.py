"""The world book: short pages on one subject each, in plain text files anyone can edit in ``book/``.

Every turn the game looks up the pages that matter and hands them to the game master, who never has to search.
A page is a ``## Title`` and the paragraph under it. What follows ``Secret:`` is for the game master alone.
Lines that start with ``- `` are possible answers to a mystery: each new world draws one from every block of them.
"""
from __future__ import annotations

from pathlib import Path
import re

BOOK = Path(__file__).parent / "book"
ANSWERS = re.compile(r"(?:^- [^\n]+\n?)+", re.M)


def books(region: str) -> tuple[str, ...]:
    """The files that hold true in this land."""
    return "everywhere", "running", region


def ref(book: str, title: str) -> str:
    return f"p:{book}:{title}"


def _written() -> list[tuple[str, str, str]]:
    return [(file.stem, title.strip(), text) for file in sorted(BOOK.glob("*.md"))
            for title, text in re.findall(r"^## ([^\n]+)\n(.*?)(?=^#|\Z)", file.read_text(encoding="utf-8"), re.M | re.S)]


def pages() -> dict[str, str]:
    """Every page by its reference, as it reads today, without the answers to its mysteries."""
    return {ref(file, title): f"{title}. {' '.join(ANSWERS.sub('', text).split())}" for file, title, text in _written()}


def mysteries() -> dict[str, list[list[str]]]:
    """The possible answers on each page that has any, block by block."""
    return {ref(file, title): [re.findall(r"^- ([^\n]+)", block, re.M) for block in blocks]
            for file, title, text in _written() if (blocks := ANSWERS.findall(text))}
