"""The peoples a cultivator may come from, as the Cultivator's Handbook prints them (chapter 2, step 1)."""
from functools import cache
from pathlib import Path
import re

BOOK = Path(__file__).resolve().parents[1] / "authority/bible/01_cultivators_handbook/02_character_creation.md"
HALF_SPIRIT, YAO = "Half-Spirit", "Yao"  # the two that bring a choice of their own: whose likeness, and a Core from birth


def _table(first):
    """The rows of the printed table whose first column has this title, as one dictionary each."""
    lines = BOOK.read_text(encoding="utf-8").split(f"\n| {first} |", 1)[1].split("\n\n", 1)[0].splitlines()
    titles = [first, *_cells(lines[0])]
    return [dict(zip(titles, _cells(line.removeprefix("|")))) for line in lines[2:]]


def _cells(line):
    return [cell.strip(" *") for cell in line.strip().removesuffix("|").split("|") if cell.strip()]


def _name(title):
    return re.split(r" [(—]", title)[0]


@cache
def peoples():
    """By name, the plain Human first: what was true of them before anyone taught them an art, and their chapter."""
    chapters = {_name(part.split("\n", 1)[0]): part.split("\n", 1)[1].split("\n### ")[0].strip() for part in BOOK.read_text(encoding="utf-8").split("\n#### ")[1:]}
    return {name: {"line": row["What Was True of You Before Anyone Taught You an Art?"], "text": chapters[name]} for row in _table("People") for name in (_name(row["People"]),)}


@cache
def likenesses():
    """The kin whose likeness a Half-Spirit may carry."""
    return {row["Kin"]: f"{row['What Shows']}. You notice: {_low(row['What You Notice'])}. You crave: {_low(row['What You Crave'])}." for row in _table("Kin")}


@cache
def hungers():
    """What a devil takes out of other people, and what else it can live on."""
    return {row["What You Hunger For"]: f"You can live on this instead: {_low(row['What You Can Live On (Leavings)'])}." for row in _table("What You Hunger For")}


def told(being):
    """What this person is, for their sheet: what kind of thing it is, its name and the printed words."""
    texts = (("People", "people", {name: row["text"] for name, row in peoples().items()}), ("Likeness", "likeness", likenesses()), ("Devil's hunger", "hunger", hungers()))
    return [(kind, being[key], words[being[key]]) for kind, key, words in texts if being.get(key)]


def _low(words):
    return words[:1].lower() + words[1:]
