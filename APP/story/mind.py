"""What the people around the characters do of their own accord.

Everyone who turns up gets a life at once, and nobody has to write it. The background is the one that comes closest to what
is said of them, the Dao is drawn, whole or gone wrong, and the years come from years.jsonl: things that happen to somebody
raised like this, things that happen where such a Dao is at work, and something from the last days. Each can be met in four
ways, and this person's own mind takes one, so the past fits whoever they are.

When the player acts, the same mind settles how one of the people there acts too. It is a small network (mind.json, made by
tools/story_mind.py) that reads the meanings of a life in order and knows then how much this person takes, yields, goes
around or refuses, depending on who stands before them. A person is kept as 32 numbers, so only what is new has to be read:
who their background, their Dao and their years have made them (``root``) hardly changes any more, and the last few things that
happened to them (``late``) lie on top of it. ``being`` is both together. The dice have the last word, so nobody is ever sure
of anyone. The game master only writes what it looks like.
"""
from __future__ import annotations

from bisect import bisect
from functools import lru_cache, reduce
import json
from math import exp, sumprod, tanh
from pathlib import Path
import re

from . import dao, mortal, spirits
from .world import named, plain

PRESSED = ("stronger", "weaker", "asking")
ONES, TEENS = "one two three four five six seven eight nine".split(), "ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
YEARS = {word: age for ages, words in ((range(1, 10), ONES), (range(10, 20), TEENS), (range(20, 100, 10), TENS)) for age, word in zip(ages, words)}
AGE = re.compile(rf"(?<!for )\b(?:\d\d|{'|'.join(TEENS[3:])}|(?:{'|'.join(TENS)})(?:-(?:{'|'.join(ONES)}))?)\b(?! years(?! old))"  # a small number has to stand alone
                 rf"|\b(?:\d|{'|'.join(ONES[4:] + TEENS[:3])})(?=[,.;]| years old|$)")
RANKS = (  # what is said of somebody who cultivates, and their level; 0 is by their years
    (re.compile(r"\belder\b(?! (?:brother|sister|son|daughter|cousin))|\b[pm]atriarch|\bsect master\b", re.I), 12),
    (re.compile(r"\binner disciple\b|\bdeacon\b|\bouter steward\b", re.I), 6),
    (re.compile(r"\bsenior (?:brother|sister|disciple)\b", re.I), 4),
    (re.compile(r"\bnew disciple\b", re.I), 1),
    (re.compile(r"\b(?:disciple|cultivator)\b(?!')", re.I), 0))
FEW, TRACE = 4, .02  # how many of the last things weigh on somebody, and how much of a thing is left in them for good after that
FELT = .15  # how much each point of liking or hatred weighs
COMMON = .5  # how much of what everybody tends to do is left in a choice; the rest is the person's own

HOW = ("take what they want by force or by threat", "give way or give something up", "go around it, with a lie, a trade or a better moment", "refuse, or do what nobody expects")
ACTS = "({name} has a will of their own. Without being asked they {how}: one thing they do or say in this passage, out of what they want, that changes the scene. Leave it out if {player} now makes it impossible.)"


@lru_cache(maxsize=1)
def years() -> list[dict]:
    return [json.loads(line) for line in Path(__file__).with_name("years.jsonl").read_text(encoding="utf-8").splitlines()]


def aged(about: str) -> int:
    """How old somebody is, going by what is said of them."""
    if said := AGE.search(about.lower()):
        return sum(YEARS.get(part) or int(part) for part in said[0].split("-"))
    words = re.findall(r"[a-z]+", about.lower())
    return next((age for word, age in (("boy", 10), ("girl", 10), ("child", 9), ("young", 20), ("old", 64), ("elder", 70)) if word in words), 0) or mortal.chance.choice((24, 31, 38, 46, 57))


def level(one: dict) -> int:
    """How far somebody has come in cultivation, going by their rank and their years. A mortal is at 0."""
    if own := one["data"].get("level"):
        return own
    if "spirit" in one["data"]:
        return 3
    of = next((of for words, of in RANKS if words.search(f"{one['name']}, {one['about']}")), None)
    return min(4, max(1, ((one["data"].get("age") or aged(one["about"])) - 13) // 4)) if of == 0 else of or 0


def lived(world) -> list[str]:
    """What has already happened to somebody in this world."""
    return [row["value"] for row in world.rows("SELECT value FROM thing, json_each(data, '$.older') WHERE kind='person'")]


def _new(whens, count: int, others: list[str]) -> list[str]:
    """Drawn by lot, and first of all what has happened to nobody here yet."""
    met = sorted(others)
    return sorted(mortal.chance.sample(list(whens), len(whens)), key=lambda when: bisect(met, when + "\uffff") - bisect(met, when))[:count]


def begin(one: dict, embed, others: list[str]) -> None:
    """A life for someone new: background, Dao, and the older years, each met in their own way. ``others`` are the years that people here have had, and gets these too."""
    net, own = network(), one["data"]
    if "spirit" in own:
        return _begin_spirit(one, embed, others)
    [said] = meanings([f"{one['name']}, {one['about']} {one['hidden']}"], embed)
    near = lambda past: sumprod(said, net["raised"][past]["means"])
    own.update(background=max(net["raised"], key=near), age=aged(one["about"]), dao=own.get("dao") or mortal.chance.choice(list(dao.aspects())), wrong=mortal.chance.random() < 1 / 3)
    own.update(older=[], being=[0.0] * len(net["hear.bias"]))
    for heard in (net["raised"][own["background"]]["heard"], net["daos"][dao.aspects()[own["dao"]]["key"]][own["wrong"]]):
        own["being"] = live(own["being"], heard)
    whose = ("", own["background"], dao.aspects()[own["dao"]]["key"])
    for stage, count in (("child", 1 if own["age"] < 15 else 2), ("young", own["age"] >= 15), ("grown", (own["age"] >= 24) + (own["age"] >= 38)), ("lately", 1)):
        every = {year["when"]: year for year in years() if year["age"] == stage and year["of"] in whose}
        for when in _new(every, int(count), others):
            did = _alone(own["being"])
            own["older"].append(f"{when} {every[when]['met'][did]}")
            own["being"] = live(own["being"], every[when]["heard"][did])
    own.update(root=own["being"], late=[])
    others += own["older"]


def _begin_spirit(one: dict, embed, others: list[str]) -> None:
    """A spirit has a Dao too, and a long life of its own kind."""
    net, own = network(), one["data"]
    own.update(background="Spirit", age=mortal.chance.choice((90, 300, 700)), dao=mortal.chance.choice(list(dao.aspects())), wrong=mortal.chance.random() < 1 / 3, older=[])
    own["being"] = live([0.0] * len(net["hear.bias"]), net["daos"][dao.aspects()[own["dao"]]["key"]][own["wrong"]])
    for stage, count in (("long ago", 3), ("lately", 1)):
        every = dict(spirits.years(stage))
        for case in _new(every, count, others):
            own["older"].append(f"{case} {every[case][_alone(own['being'])]}")
            own["being"] = live(own["being"], *map(hear, meanings(own["older"][-1:], embed)))
    own.update(root=own["being"], late=[])
    others += own["older"]


def _alone(being: list[float]) -> int:
    """Which way someone takes when it is not known who stands before them."""
    return pick(*([sum(column) / len(PRESSED) for column in zip(*rows)] for rows in (like(being), network()["everybody"])))


@lru_cache(maxsize=1)
def network() -> dict:
    return json.loads(Path(__file__).with_name("mind.json").read_text())


def times(rows: list[list[float]], x: list[float], plus: list[float] | None = None) -> list[float]:
    return [sumprod(row, x) + more for row, more in zip(rows, plus or [0.0] * len(rows))]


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


def around(scene, words: str) -> list[dict]:
    """The people here with a mind of their own, and on their feet, whom these words name, or else those whom the last passage names."""
    minds = [one for one in scene.people() if "being" in one["data"] and one["data"].get("lies", 0) <= scene.world.now]
    return [one for one in minds if named(one["name"], words.title())] or [one for one in minds if named(one["name"], scene.last)]


def before(one: dict, player: dict) -> str:
    """Who stands before them, when there is nothing to ask."""
    return "stronger" if one["data"]["age"] < 15 or player["body"]["level"] >= max(1, level(one)) else "weaker"


def will(scene, one: dict, words: str) -> str:
    """How somebody here acts of their own accord, now that the player has said or done this."""
    player = scene.actor
    pressed = "asking" if "?" in words or {"ask", "beg", "please"} & set(plain(words).split()) else before(one, player)
    return HOW[does(one, pressed, scene.world.bond(one["id"], player["id"]))]


def acts(scene, words: str) -> str:
    """What the game master has to know of whoever these words are for. Empty if they name nobody."""
    if not (spoken := [one for one in around(scene, words) if named(one["name"], words.title())]):
        return ""
    return ACTS.format(name=spoken[0]["name"], how=will(scene, spoken[0], words), player=scene.actor["name"])


def lives(happened: list[tuple[dict, str]], embed) -> None:
    """This has happened to these people, one thing after the other, and they are a little different after it. If every scene went
    into who they are, each would take a piece of the person, and after forty of them everybody would choose alike."""
    for (one, _), meant in zip(happened, meanings([line for _, line in happened], embed)):
        own = one["data"]
        if "root" not in own:
            _rooted(own, embed)
        own["late"].append([round(x, 3) for x in hear(meant)])
        if len(own["late"]) > FEW:
            own["root"] = [round(was + TRACE * (now - was), 5) for was, now in zip(own["root"], live(own["root"], own["late"].pop(0)))]
        own["being"] = reduce(live, own["late"], own["root"])


def _rooted(own: dict, embed) -> None:
    """Whoever comes from a world saved before there was a root gets back who they were made as, from what is written of them."""
    net = network()
    made = [net["raised"][own["background"]]["heard"]] if own["background"] in net["raised"] else []
    made += [net["daos"][dao.aspects()[own["dao"]]["key"]][own["wrong"]], *map(hear, meanings(own["older"], embed))]
    own.update(root=reduce(live, made, [0.0] * len(net["hear.bias"])), late=[])


def grow(scene, passage: str, embed) -> list[dict]:
    """After a passage: whoever was in it has lived through it. Returns those who changed."""
    parts = passage.split("\n\n")
    seen = [(one, "\n\n".join(told)) for one in scene.people() if (told := [part for part in parts if named(one["name"], part)])]
    if seen:
        lives(seen, embed)
    return [one for one, _ in seen]
