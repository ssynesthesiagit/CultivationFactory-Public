"""The houses of a land: every sect and clan that has a seat of its own, besides the one whose town the land's own file tells of.

Each has a page, ``regions/houses/<land>/<house>.md``, with everything that is its own: what it believes, its one law, its village, its
trial, its duties, masters, rooms and bouts, and who rules it. ``mortal.region("<land>/<house>")`` is the land as whoever belongs to that house has it: the
land's own record with the page laid over it. The parts that the land's own house has in files of their own (``*_sect.md``, ``*_trial.md``,
``*_duties.md``, ``*_matters.md``) have the same form here, each under its title. A page can also have the circles among the pupils.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path
import re

FOLDER = Path(__file__).parent / "regions" / "houses"
FIELD = {"small": 8, "middling": 16, "great": 32, "vast": 64}  # how many go in when a house of this size holds its bouts
PRIMER = """This story plays at the {name}, a {size} {order}, whose seat is at {town}, {by}. {line} What it tells everybody who asks to come in: {creed} Their one law: {law} Its trial: {begins} The {first} of {there}, of whom everybody in the land has heard, live days away and have no say here."""
INSIDE = ("hall", "mat", "books", "chamber", "ring", "yards", "kitchen", "more")  # the places that lie in the house itself; the others are in its village


@lru_cache(maxsize=None)
def every(land: str) -> tuple[str, ...]:
    """The keys of the houses that a land has besides its own."""
    return tuple(f"{land}/{file.stem}" for file in sorted((FOLDER / land).glob("*.md")))


@lru_cache(maxsize=None)
def page(key: str) -> dict[str, str]:
    """A house's page, or what the file of a land says about its own house."""
    return parts(FOLDER / f"{key}.md" if "/" in key else FOLDER.parent / f"{key}_sect.md")


@lru_cache(maxsize=None)
def head(key: str) -> dict:
    """Whoever rules a house, what everybody in the land knows of them, and for what they send, once, for somebody who has risen in it (sect.sent_for)."""
    has = page(key)
    (name, stands, looks, fame, speaks, wants, *says), (matter, *behind) = (has[part].strip().removeprefix("## ").split("\n") for part in ("Head", "Audience"))
    title, level, place = stands.split(" | ")
    return {"name": name, "title": title, "level": int(level), "at": place, "about": f"{title}. {looks}", "fame": fame, "hidden": " ".join((wants, speaks, *says)), "matter": matter, "behind": [one.removeprefix("- ") for one in behind]}


@lru_cache(maxsize=None)
def seat(key: str) -> str:
    """The town that lives by a house. The page has only its name where the land's own file of cities already tells of it."""
    here = page(key)["Town"].strip()
    return here if "\n" in here else re.search(rf"^{re.escape(here)}\n(?:.+\n?)+", (FOLDER.parent / f"{key.partition('/')[0]}_cities.md").read_text(encoding="utf-8"), re.M)[0]


def parts(file: Path) -> dict[str, str]:
    """What stands in a file under each of its titles."""
    return dict(re.findall(r"^# ([^\n]+)\n(.*?)(?=^# |\Z)", file.read_text(encoding="utf-8"), re.M | re.S))


def said(text: str) -> dict[str, str]:
    """The lines of a part that say one thing each, as in ``law: Nobody sits down first.``"""
    return dict(re.findall(r"^([a-z]+): (.+)$", text, re.M))


def _rows(text: str) -> list[list[str]]:
    return [line.split(" | ") for line in re.findall(r"^- (.+)$", text, re.M)]


def blocks(text: str) -> Iterator[tuple[str, list[str], list[str]]]:
    """What stands under each ##: its first line, the other lines, and those with a dash."""
    for block in re.split(r"^## ", text, flags=re.M)[1:]:
        head, *rows = [row.strip() for row in block.strip().split("\n") if row.strip()]
        yield head, [row for row in rows if not row.startswith("- ")], [row[2:] for row in rows if row.startswith("- ")]


def scheme(head: str, rows: list[str], ways: list[str]) -> dict | None:
    """One scheme out of its first line, the other lines and those with a dash, if it has everything that belongs to it."""
    clues = [row[2:].split(" | ") for row in rows[2:5] if row.startswith("> ")]
    if len(rows) != 8 or len(ways) != 3 or [len(clue) for clue in clues] != [2, 2, 2] or [row.partition(": ")[0] for row in rows[5:]] != ["Done", "Failed", "Since"]:
        return None
    size, effect, *sides = rows[0].split(" | ")
    return {"title": head, "size": size, "effect": effect, **dict(zip(("one", "other"), sides)), "truth": rows[1], "signs": ways, "clues": clues, **{key: row.partition(": ")[2] for key, row in zip(("done", "failed", "since"), rows[5:])}}


def _circle(head: str, rows: list[str], people: list[str]) -> dict:
    """Pupils who keep together: what everybody sees of them, what they are after, how one gets in, and who they are."""
    name, at = head.split(" | ")
    does, wants, enters = rows
    who = [dict(zip(("name", "at", "dao", "path", "level", "about", "wants"), one.split(" | "))) for one in people]
    return {"name": name, "at": at, "about": f"{does} What they are after: {wants} How one gets in: {enters}", "people": [one | {"level": int(one["level"]), "circle": name} for one in who]}


@lru_cache(None)
def teachings(key: str) -> tuple[str, ...]:
    """One Way for each master, in the order they stand on the house's page."""
    return tuple(rows[0].split(" | ")[1] for _, rows, _ in blocks(page(key)["Masters"]))


def enter(land: dict) -> dict:
    """Enter this house under its masters' phases. A licence follows the master."""
    register = land["register"]
    land.update(entry="", closed={})
    if register:
        ways = teachings(land["house"])
        phases = Counter(register[way]["phase"] for way in ways)
        del phases["No phase"]
        entry = "Registered under " + ", then ".join(name for name, _ in phases.most_common(2)) + "."
        limited = {way: row["standing"] for way, row in register.items() if row["standing"] in ("watched", "sealed", "foreign")}
        licensed = [way for way in ways if way in limited]
        land["closed"] = {way: standing for way, standing in limited.items() if way not in ways}
        if licensed:
            entry += " Licence for " + ", ".join(way.removeprefix("Way of ") for way in licensed) + "."
            if any(register[way]["standing"] == "sealed" for way in licensed):
                entry += " Rites only. Inspectors call here and good houses stay away."
        land["entry"] = entry
        land["primer"] = [*land["primer"], f"{land['sect']}. {entry}"]
    return land


def over(land: dict, key: str) -> dict:
    """The land's record with a house's page laid over it."""
    has = page(key)
    own, trial, bouts, sale = (said(has[title]) for title in ("House", "Trial", "Bouts", "Sale"))
    circles = [_circle(*block) for block in blocks(has.get("Circles", ""))]
    town, at, by, about = re.match(r"## (.+)\n\d+ \| ([\d. ]+) \| (.+)\n.+\n(.+)", here := seat(key)).groups()
    spots, people = _rows(has["Places"]), _rows(has["People"])
    where, who = {role: name for role, name, _ in spots}, {role: name for role, name, *_ in people}
    lowest, all_ = ("a sworn retainer", "Retainers") if own["order"] == "clan" else ("an outer disciple", "Disciples")
    disciple = {
        "is": f"{lowest} of the {own['name']}, who has passed its trial and is no candidate any more: {own['wears']}", "wears": own["wears"], "gives": own["gives"], "enters": own["enters"],
        "page": f"{all_} of the {own['name']}", "errands": "duties", "at": where["hall"], "clerk": who["clerk"], "books": where["books"], "chamber": where["chamber"], "mat": where["mat"],
        "costs": {what: int(own[what]) for what in ("pill", "reading", "chamber")}, "pay": dict(enumerate(map(int, own["pay"].split()), 1)), "wants": own["wants"].split(),
        "bouts": {**bouts, "field": FIELD[own["size"]], "at": where["ring"], "hour": int(bouts["hour"]), "healed": True}, "sale": {**sale, "at": where["hall"], "hour": int(sale["hour"]), "host": who["clerk"], "comer": bouts["comer"]}}
    return enter(land | {
        "house": key, "hosts": own.get("hosts"), "head": head(key), "sect": own["name"], "known": own["line"], **{part: own[part] for part in ("order", "size", "creed", "law")}, "spots": where | {"town": town}, "start": where["start"], "gate": where["gate"], "host": f"{who['host']}, {own['host']}",
        "map": land["map"] | {"home": [float(share) for share in at.split()], "town": town, "by": by, "gate": here.partition("\nGate: ")[2].partition("\n")[0].strip()}, "starts": land["starts"] | {"trial": own["trial"]},
        "trial": {**trial, "stages": [{"place": place, "hour": hour, "about": about, "work": work, "events": 2} for place, hour, about, work in re.findall(r"^## (.+) \| (.+)\n(.+)\n(.+)", has["Trial"], re.M)]},
        "standing": land["standing"] | {"disciple": disciple, "refused": {"is": f"who took the trial of the {own['name']} and was turned away", "page": "Turned away", "errands": "ways", "at": where["start"]}},
        "places": [{"name": town, "about": about}] + [{"name": name, "about": about} | ({} if role == "house" else {"in": own["name"] if role in INSIDE else town}) for role, name, about in spots],
        "people": [{"name": name, "at": place, "about": about, "hidden": hidden} for _, name, place, about, hidden in people] + [one for circle in circles for one in circle["people"]], "circles": circles,
        "corners": re.findall(r"^- (.+)$", has["Corners"], re.M),
        "primer": land["primer"][:4] + [PRIMER.format(**own, town=town, by=by, first=land["sect"], there=land["map"]["town"], begins=own["trial"])]})
