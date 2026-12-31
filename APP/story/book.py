"""The world book: short pages on one subject each, in plain text files anyone can edit in ``book/``.

Every turn the game looks up the pages that matter and hands them to the game master, who never has to search.
A page is a ``## Title`` and the paragraph under it. What follows ``Secret:`` is for the game master alone.
Lines that start with ``- `` are possible answers to a mystery: each new world draws one from every block of them.
The far places and the cities of a land are pages too (atlas.py), and so is what is true in each of the lessons that a school gives (lessons.md).
An answer may be followed by the signs it gives of itself, each after `` > ``. They become news one after another (days.py).
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import re

from . import atlas, houses, mortal

BOOK, REGIONS = Path(__file__).with_name("book"), Path(__file__).with_name("regions")
COMMON = ("everywhere", "running", "lessons")
OWN = ("The first evening", "The sect")  # the matters that each house has for itself
ANSWERS = re.compile(r"(?:^- [^\n]+\n?)+", re.M)


def books(region: str) -> tuple[str, ...]:
    """The files that hold true in this land."""
    return *COMMON, *mortal.lands(region)


def cases(file: Path) -> list[tuple[str, str, list[str]]]:
    """From a file of cases: the part each stands in, what it is about, and the four ways it can go."""
    return [(part, *case) for part, text in re.findall(r"^# ([^\n]+)\n(.*?)(?=^# |\Z)", file.read_text(encoding="utf-8"), re.M | re.S) for case in _cases(text)]


def _cases(text: str) -> list[tuple[str, list[str]]]:
    return [(case, re.findall(r"^- (.+)$", ways, re.M)) for case, ways in re.findall(r"^## (.+)\n((?:- .+\n?)+)", text, re.M)]


@lru_cache(maxsize=None)
def matters(key: str) -> list[tuple[str, str, list[str]]]:
    """What people want of a character in this land, and everywhere: where it fits, the matter, and what may be behind it. A house has its own for the evening before its trial and for what goes on in its yards."""
    if "/" in key:
        return [(part, *case) for part in OWN for case in _cases(houses.page(key)[part])] + [row for row in matters(key.partition("/")[0]) if row[0] not in OWN]
    out = []
    for land in mortal.lands(key):
        own = cases(REGIONS / f"{land}_matters.md")
        out = [row for row in out if row[0] not in {part for part, *_ in own}] + own
    return out + [row for row in cases(REGIONS / "everywhere_matters.md") if key != "ocean" or row[0] != "The road"]  # no cart goes by at sea


@lru_cache(maxsize=None)
def errands(region: str, kind: str) -> dict[str, dict]:
    """The work that is given out in a land: its "duties", its "jobs", the "ways" to qi and the "openings". Those of a "town" are "jobs" too. A house has "duties" of its own."""
    return work(houses.page(region)["Duties"] if "/" in region else (REGIONS / f"{region}_{kind}.md").read_text(encoding="utf-8"))


def work(text: str) -> dict[str, dict]:
    """Every errand in a text, by its title."""
    jobs = {}
    for title, place, hours, danger, who, about, rows in re.findall(r"^## (.+)\n(.+?) \| (\d+) \| (\d)(?: \| (.+))?\n(.+)\n((?:(?:  )?- .+\n?)+)", text, re.M):
        wrongs, answers = [], {}
        for wrong, lines in re.findall(r"^- (.+)((?:\n  - .+)*)", rows, re.M):
            wrongs.append(wrong)
            if lines:
                first, second, third = lines.split("\n  - ")[1:]
                answers[wrong] = dict(line.rsplit(" | ", 1) for line in (first, second, third))
        jobs[title] = {"title": title, "place": place, "hours": int(hours), "danger": int(danger), "who": who, "about": about, "wrongs": wrongs, "answers": answers}
    return jobs


def ref(book: str, title: str) -> str:
    return f"p:{book}:{title}"


@lru_cache(maxsize=1)
def lessons() -> list[tuple[str, str, str]]:
    """What beginners are taught at every school: the name of the lesson, what is true in it, and how it goes."""
    return re.findall(r"^## (.+)\nTruth: (.+)\nLesson: (.+)$", Path(__file__).with_name("lessons.md").read_text(encoding="utf-8"), re.M)


@lru_cache(maxsize=1)
def _written() -> list[tuple[str, str, str]]:
    return [(file.stem, title.strip(), text) for file in sorted(BOOK.glob("*.md")) if file.stem in (*COMMON, *mortal.LANDS)
            for title, text in re.findall(r"^## ([^\n]+)\n(.*?)(?=^#|\Z)", file.read_text(encoding="utf-8"), re.M | re.S)] + [(land, title, text) for land in mortal.LANDS for title, text in atlas.pages(land)] + [("lessons", title, truth) for title, truth, _ in lessons()]


@lru_cache(maxsize=1)
def pages() -> dict[str, str]:
    """Every page by its reference, as it reads today, without the answers to its mysteries."""
    return {ref(file, title): f"{title}. {' '.join(ANSWERS.sub('', text).split())}" for file, title, text in _written()}


@lru_cache(maxsize=1)
def mysteries() -> dict[str, list[list[str]]]:
    """The possible answers on each page that has any, block by block."""
    return {ref(file, title): [[line.split(" > ")[0] for line in re.findall(r"^- ([^\n]+)", block, re.M)] for block in blocks]
            for file, title, text in _written() if (blocks := ANSWERS.findall(text))}


@lru_cache(maxsize=None)
def signs(region: str) -> dict[str, list[str]]:
    """The answers that show themselves in this land in time, and how."""
    return {answer: shown for file, _, text in _written() if file in (*COMMON, region) for line in re.findall(r"^- ([^\n]+)", text, re.M) for answer, *shown in [line.split(" > ")] if shown}
