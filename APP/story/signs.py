"""The sign that a day stands under. The game casts it for each character, and the day climbs through its six lines from dawn to night.

The line of the hour says in which way a matter turns, so the trouble of a day has one shape, and the game master finds the people and things for it.
A line that moves tips over once its hour is past, and by night the sign has become another one. Nothing is kept: a day stands under its sign before anybody has looked.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import random
import re

from factory_authoring import aspect_dao
from .world import DAY, HOUR

LINES = (5, 8, 11, 14, 18, 21)  # the hour at which each line begins, from the bottom up
YARROW = {6: 1, 7: 5, 8: 7, 9: 3}  # how often a count of the stalks leaves each number; odd is a whole line, and 6 and 9 move

SHAPE = " How this day is, for you alone: {shape} Let it show in what people here want and in what goes wrong for them, and let nobody remark on it."
TURNS = "it comes about in this way, for which you find the people and the things: {turn}"
BECOMES = " The day is turning into another, for you alone: {shape} Let the end lean that way as far as what {name} did allows."


@lru_cache(maxsize=1)
def signs() -> dict[tuple, dict]:
    """The sixty-four, by their six lines."""
    data = aspect_dao.authority()
    lines = {row["number"]: (*data["trigrams"][row["lower"]]["lines"], *data["trigrams"][row["upper"]]["lines"]) for row in data["hexagrams"].values()}
    text = (Path(__file__).parent / "signs.md").read_text(encoding="utf-8")
    return {lines[int(number)]: {"number": int(number), "hanzi": hanzi, "name": name, "seen": seen, "shape": shape, "turns": re.findall("^- (.+)$", turns, re.M), "lines": lines[int(number)]}
            for number, hanzi, name, seen, shape, turns in re.findall(r"^## (\d+) (\S+) (.+)\n(.+)\n(.+)\n((?:- .+\n){6})", text, re.M)}


def of(world, one: dict, at: int | None = None) -> dict:
    """What somebody's day stands under at this hour: the sign as it was cast, as it is by now and as it will be, the line of the hour, and whether that one moves."""
    since = (world.now if at is None else at) - LINES[0] * HOUR
    day, hour = since // DAY, since % DAY // HOUR + LINES[0]
    cast = random.Random(f"{world.reign} {one['name']} {day}").choices([*YARROW], [*YARROW.values()], k=6)
    line, moves = sum(hour >= begins for begins in LINES) - 1, [each in (6, 9) for each in cast]
    tipped = lambda until: signs()[tuple(each % 2 ^ (moves[place] and place < until) for place, each in enumerate(cast))]
    return {"day": day, "line": line, "moves": moves, "cast": tipped(0), "now": tipped(line), "becomes": tipped(6)}


def hour(scene) -> tuple[tuple, bool]:
    """The trigram that the line of the hour lies in, as it stands by now, and whether that line moves."""
    day = of(scene.world, scene.actor)
    half = day["line"] // 3 * 3
    return day["now"]["lines"][half:half + 3], day["moves"][day["line"]]


def turn(scene) -> str:
    """The way in which a matter turns at this hour."""
    day = of(scene.world, scene.actor)
    return TURNS.format(turn=day["cast"]["turns"][day["line"]].format(name=scene.actor["name"]))


def shape(scene, at: int | None = None) -> str:
    return SHAPE.format(shape=of(scene.world, scene.actor, at)["cast"]["shape"])


def end(scene) -> str:
    """What the day turns into, if any line of it moves."""
    day = of(scene.world, scene.actor)
    return BECOMES.format(shape=day["becomes"]["shape"], name=scene.actor["name"]) if any(day["moves"]) else ""


def view(world, one: dict) -> dict:
    """What the player may read: the figure and its saying, and what it turns into. What to make of them is theirs."""
    day = of(world, one)
    seen = lambda sign: {key: sign[key] for key in ("number", "hanzi", "name", "seen", "lines")}
    return {"line": day["line"], "moves": day["moves"], **seen(day["cast"]), "becomes": seen(day["becomes"]) if any(day["moves"]) else None}


def dawns(scene) -> dict | None:
    """A new day has begun for the character since they last looked."""
    data, day = scene.actor["data"], of(scene.world, scene.actor)["day"]
    if data.get("day") == day:
        return None
    data["day"] = day
    return view(scene.world, scene.actor)
