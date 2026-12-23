"""What the people around the characters do of their own accord.

Everyone who turns up gets a life at once, and nobody has to write it. The background is the one that comes closest to what
is said of them, the Dao is drawn, whole or gone wrong, and the years come from years.jsonl: things that happen to somebody
raised like this, things that happen where such a Dao is at work, and something from the last days. Each can be met in four
ways, and this person's own mind takes one, so the past fits whoever they are.

When the player acts, the same mind settles how one of the people there acts too. It is a small network (mind.json, made by
tools/story_mind.py) that reads the meanings of a life in order and knows then how much this person takes, yields, goes
around or refuses, depending on who stands before them. It keeps a person as 32 numbers (``being``), so only what is new has
to be read. The dice have the last word, so nobody is ever sure of anyone. The game master only writes what it looks like.
"""
from __future__ import annotations

from functools import lru_cache
import json
from math import exp, tanh
from pathlib import Path
import re

from . import dao, mortal, spirits
from .world import named, plain

PRESSED = ("stronger", "weaker", "asking")
YEARS = {word: age for age, word in enumerate("five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split(), 5)} | {
    word: age for age, word in zip(range(30, 100, 10), "thirty forty fifty sixty seventy eighty ninety".split())}
FELT = .15  # how much each point of liking or hatred weighs
COMMON = .5  # how much of what everybody tends to do is left in a choice; the rest is the person's own

HOW = ("take what they want by force or by threat", "give way or give something up", "go around it, with a lie, a trade or a better moment", "refuse, or do what nobody expects")
ACTS = "({name} has a will of their own. Without being asked they {how}: one thing they do or say in this passage, out of what they want, that changes the scene. Leave it out if {player} now makes it impossible.)"


@lru_cache(maxsize=1)
def years() -> list[dict]:
    return [json.loads(line) for line in Path(__file__).with_name("years.jsonl").read_text(encoding="utf-8").splitlines()]


def aged(about: str) -> int:
    """How old somebody is, going by what is said of them."""
    words = re.findall(r"[a-z]+|[0-9]+", about.lower())
    for word, after in zip(words, [*words[1:], ""]):
        if word in YEARS and (YEARS[word] > 12 or after == "years") or word.isdigit() and 4 < int(word) < 100:
            return YEARS.get(word) or int(word)
    return next((age for word, age in (("boy", 10), ("girl", 10), ("child", 9), ("young", 20), ("old", 64), ("elder", 70)) if word in words), 0) or mortal.chance.choice((24, 31, 38, 46, 57))


def begin(one: dict, embed) -> None:
    """A life for someone new: background, Dao, and the older years, each met in their own way."""
    net, own = network(), one["data"]
    if "spirit" in own:
        return _begin_spirit(one, embed)
    [said] = meanings([f"{one['name']}, {one['about']} {one['hidden']}"], embed)
    near = lambda past: sum(a * b for a, b in zip(said, net["raised"][past]["means"]))
    own.update(background=max(net["raised"], key=near), age=aged(one["about"]), dao=mortal.chance.choice(list(dao.aspects())), wrong=mortal.chance.random() < 1 / 3)
    own.update(older=[], being=[0.0] * len(net["hear.bias"]))
    for heard in (net["raised"][own["background"]]["heard"], net["daos"][dao.aspects()[own["dao"]]["key"]][own["wrong"]]):
        own["being"] = live(own["being"], heard)
    whose = ("", own["background"], dao.aspects()[own["dao"]]["key"])
    for stage, count in (("child", 1 if own["age"] < 15 else 2), ("young", own["age"] >= 15), ("grown", (own["age"] >= 24) + (own["age"] >= 38)), ("lately", 1)):
        for year in mortal.chance.sample([year for year in years() if year["age"] == stage and year["of"] in whose], int(count)):
            did = _alone(own["being"])
            own["older"].append(f"{year['when']} {year['met'][did]}")
            own["being"] = live(own["being"], year["heard"][did])


def _begin_spirit(one: dict, embed) -> None:
    """A spirit has a Dao too, and a long life of its own kind."""
    net, own = network(), one["data"]
    own.update(background="Spirit", age=mortal.chance.choice((90, 300, 700)), dao=mortal.chance.choice(list(dao.aspects())), wrong=mortal.chance.random() < 1 / 3, older=[])
    own["being"] = live([0.0] * len(net["hear.bias"]), net["daos"][dao.aspects()[own["dao"]]["key"]][own["wrong"]])
    for stage, count in (("long ago", 3), ("lately", 1)):
        for case, ways in mortal.chance.sample(spirits.years(stage), count):
            own["older"].append(f"{case} {ways[_alone(own['being'])]}")
            lives(one, own["older"][-1:], embed)


def _alone(being: list[float]) -> int:
    """Which way someone takes when it is not known who stands before them."""
    return pick(*([sum(column) / len(PRESSED) for column in zip(*rows)] for rows in (like(being), network()["everybody"])))


@lru_cache(maxsize=1)
def network() -> dict:
    return json.loads(Path(__file__).with_name("mind.json").read_text())


def times(rows: list[list[float]], x: list[float], plus: list[float] | None = None) -> list[float]:
    return [sum(a * b for a, b in zip(row, x)) + more for row, more in zip(rows, plus or [0.0] * len(rows))]


def hear(sentence: list[float]) -> list[float]:
    """A sentence's meaning as the network takes it in."""
    net = network()
    return [tanh(x) for x in times(net["hear.weight"], sentence, net["hear.bias"])]


def live(being: list[float], heard: list[float]) -> list[float]:
    """Who they are after this."""
    net, size = network(), len(being)
    sigmoid = lambda x: 1 / (1 + exp(-x))
    new, old = times(net["live.weight_ih_l0"], heard, net["live.bias_ih_l0"]), times(net["live.weight_hh_l0"], being, net["live.bias_hh_l0"])
    reset, kept = [sigmoid(new[at] + old[at]) for at in range(size)], [sigmoid(new[size + at] + old[size + at]) for at in range(size)]
    fresh = [tanh(new[2 * size + at] + reset[at] * old[2 * size + at]) for at in range(size)]
    return [round(kept[at] * being[at] + (1 - kept[at]) * fresh[at], 5) for at in range(size)]


def like(being: list[float]) -> list[list[float]]:
    """How far this person differs from everybody, for each kind of pressure and each way."""
    out = times(network()["like.weight"], being)
    return [out[at:at + len(HOW)] for at in range(0, len(out), len(HOW))]


def meanings(texts: list[str], embed) -> list[list[float]]:
    return embed([f"title: none | text: {text}" for text in texts])


def pick(own: list[float], everybody: list[float]) -> int:
    return mortal.chance.choices(range(len(HOW)), [exp(mine + COMMON * common) for mine, common in zip(own, everybody)])[0]


def does(one: dict, pressed: str, score: int = 0) -> int:
    """Which of the four ways this person takes. ``score`` is what they feel for whoever is before them: a friend is spared, an enemy is not."""
    at = PRESSED.index(pressed)
    hard, soft, *others = like(one["data"]["being"])[at]
    return pick([hard - FELT * score, soft + FELT * score, *others], network()["everybody"][at])


def acts(scene, words: str) -> str:
    """How one of the people here acts of their own accord, now that the player has said or done this. Empty if nobody does."""
    around = [one for one in scene.people() if "being" in one["data"] and named(one["name"], scene.last + " " + words.title())]
    if not around:
        return ""
    one, player = mortal.chance.choice(around), scene.actor
    pressed = "asking" if "?" in words or {"ask", "beg", "please"} & set(plain(words).split()) else "stronger" if one["data"]["age"] < 15 or player["data"]["level"] else "weaker"
    return ACTS.format(name=one["name"], how=HOW[does(one, pressed, scene.world.bond(one["id"], player["id"]))], player=player["name"])


def lives(one: dict, lines: list[str], embed) -> None:
    """This has happened to them, and they are a little different after it."""
    for meant in meanings(lines, embed):
        one["data"]["being"] = live(one["data"]["being"], hear(meant))


def grow(scene, passage: str, embed) -> list[dict]:
    """After a passage: whoever is new gets a life, and whoever was in it has lived through it. Returns those who changed."""
    changed = []
    for one in scene.people():
        if "being" not in one["data"]:
            begin(one, embed)
            changed.append(one)
        elif seen := [part for part in passage.split("\n\n") if named(one["name"], part)]:
            lives(one, seen, embed)
            changed.append(one)
    return changed
