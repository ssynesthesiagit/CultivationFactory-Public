"""Spirits: what they are, what they live by, and when one comes to live among people. No model is asked for any of it.

A spirit is kept like any other person, with ``spirit`` in its data. What it takes in payment, cannot refuse, cannot bear, wants,
believes and can do is drawn from spirits.md when it arrives, so the same one lives by other rules in another world.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import re

from . import book, mortal
from .world import World

FILE = Path(__file__).with_name("spirits.md")
ROOM = 3  # how many live in one land at a time
WORDLESS = " Has no words: what comes over from them is one feeling with a thought folded into it, whole and at once. Those near them feel a push of it and guess{bound}."


@lru_cache(maxsize=1)
def known() -> dict[str, dict]:
    """Every spirit by name: what one sees, what it is, and what people talk about when it has come."""
    return {name: {"about": about, "is": secret, "sign": sign} for name, about, secret, sign in
            re.findall(r"^## (.+)\n(.+)\nSecret: (.+)\n> (.+)$", FILE.read_text(encoding="utf-8"), re.M)}


@lru_cache(maxsize=1)
def rules() -> list[tuple[str, list[str]]]:
    """The beginnings of the sentences every spirit lives by, and how each may end."""
    return [(start, re.findall(r"^- (.+)$", ends, re.M)) for start, ends in re.findall(r"^# (.+)\n((?:- .+\n?)+)", FILE.read_text(encoding="utf-8"), re.M)]


def speaks(world: World, one: dict) -> str:
    """How they make themselves understood, for the game master: a spirit, or one that walks about in a body."""
    if "spirit" not in one["data"] and "walking spirit" not in one["about"].lower():
        return ""
    return WORDLESS.format(bound=f", and {world.thing(one['data']['bound'])['name']} gets all of it" if "bound" in one["data"] else "")


def years(stage: str) -> list[tuple[str, list[str]]]:
    """What may have happened to a spirit "long ago" or "lately", and the four ways it can have met that."""
    return [(case, ways) for part, case, ways in book.cases(FILE) if part == stage]


def arrive(world: World, land: dict, day: int) -> None:
    """On some days one more comes to town, and if there is no room, one that no player has dealings with moves on."""
    due = world.setting(f"spirits {land['key']}")
    if due is not None and day < due:
        return
    town = world.named(land["start"], "place")["place"]
    fresh = [name for name in known() if not world.named(name, "person")]
    for name in mortal.chance.sample(fresh, min(len(fresh), 2 if due is None else 1)):
        one, spot = known()[name], mortal.chance.choice(world.things("kind='place' AND place=?", town))
        lives = " ".join(f"{start} {mortal.chance.choice(ends)}." for start, ends in rules())
        world.add("person", name, one["about"], hidden=f"A spirit, {one['is']} {lives}", place=spot["id"], region=land["key"], data={"spirit": day})
        world.happened(one["sign"], place=spot["id"], region=land["key"], reach="region", at=day * 1440)
    here = world.things("kind='person' AND region=? AND state='' AND place IS NOT NULL AND json_extract(data,'$.spirit') IS NOT NULL AND json_extract(data,'$.bound') IS NULL ORDER BY json_extract(data,'$.spirit')", land["key"])
    free = [one for one in here if not world.one("SELECT 1 FROM bond JOIN thing t ON t.id=toward WHERE person=? AND t.kind='player'", one["id"])]
    if len(here) > ROOM and free:
        world.change(free[0]["id"], "Moved on", place=None)
    world.set(f"spirits {land['key']}", day + mortal.chance.randint(8, 20))
