"""What the people around the characters do of their own accord.

Everyone who turns up gets a life at once, and nobody has to write it. The background is the one that comes closest to what
is said of them, the Dao is drawn, whole or gone wrong, and the years come from years.jsonl: things that happen to somebody
raised like this, things that happen where such a Dao is at work, and something from the last days. Each can be met in four
ways, and this person's own mind takes one, so the past fits whoever they are.

A small network (mind.npz, made by tools/story_mind.py) reads such a life once, in order, and keeps who somebody is as 32 numbers
(``being``). They stay: whatever happens later is remembered, not written over them, so nobody wears down into everybody else.
Only the death of somebody they trust, or a great deed of whoever they trust or hate, may change them for good, and it seldom does (``turns``).
From them and whoever stands there comes how much this person takes, yields, goes around or refuses. The dice have the last word, so
nobody is ever sure of anyone. In a scene the same network says which of their memories come back to them (``recalls``).
The game master only writes what it looks like.
"""
from __future__ import annotations

from bisect import bisect
from functools import lru_cache, reduce
import json
from math import exp, log1p
from pathlib import Path
import re

import numpy as np

from . import dao, mortal, signs, spirits
from .world import DAY, named, plain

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
TURNS = 1 / 4  # how often something so big that it could change somebody does
COMMON = .5  # how much of what everybody tends to do is left in a choice; the rest is the person's own

HOW = ("take what they want by force or by threat", "give way or give something up", "go around it, with a lie, a trade or a better moment", "refuse, or do what nobody expects")
LEANS = {"LEAD": 0, "RUSH": 0, "GIVE": 1, "BEAR": 1, "BEND": 2, "DARE": 2, "HOLD": 3, "SHOW": 3}  # and which of them the hour of a day leans to
LEAN = .7  # how hard it leans: about twice as many take that way
ACTS = "({name} has a will of their own. Without being asked they {how}: one thing they do or say in this passage, out of what they want, that changes the scene. Leave it out if {player} now makes it impossible.)"


@lru_cache(maxsize=1)
def years() -> list[dict]:
    rows = Path(__file__).with_name("years.jsonl").read_text(encoding="utf-8").splitlines()
    return [{**json.loads(row), "heard": heard} for row, heard in zip(rows, network()["years.heard"])]


def aged(about: str) -> int:
    """How old somebody is, going by what is said of them."""
    if said := AGE.search(about.lower()):
        return sum(YEARS.get(part) or int(part) for part in said[0].split("-"))
    words = re.findall(r"[a-z]+", about.lower())
    return next((age for word, age in (("boy", 10), ("girl", 10), ("child", 9), ("young", 20), ("old", 64), ("elder", 70)) if word in words), 0) or mortal.chance.choice((24, 31, 38, 46, 57))


def level(one: dict) -> int:
    """How far somebody has come in cultivation, going by their rank and their years. A mortal is at 0."""
    if (own := one["data"].get("level")) is not None:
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
    near = net["raised.means"] @ np.array(meanings([f"{one['name']}, {one['about']} {own.get('wants', '')} {one['hidden']}"], embed)[0])
    own.update(background=str(net["raised"][near.argmax()]), age=own.get("age") or aged(one["about"]), dao=own.get("dao") or mortal.chance.choice(dao.common(one["region"])), wrong=mortal.chance.random() < 1 / 3)
    if level(one) and "beast" not in own:
        own.setdefault("path", dao.walks(one))
    own.update(older=[], being=_made(own))
    if "rules" in own:  # what made them stands on the page of their house
        return
    whose = ("", own["background"], dao.every()[own["dao"]]["key"])
    for stage, count in (("child", 1 if own["age"] < 15 else 2), ("young", own["age"] >= 15), ("grown", (own["age"] >= 24) + (own["age"] >= 38)), ("lately", 1)):
        every = {year["when"]: year for year in years() if year["age"] == stage and year["of"] in whose}
        for when in _new(every, int(count), others):
            did = _alone(own["being"])
            own["older"].append(f"{when} {every[when]['met'][did]}")
            own["being"] = live(own["being"], every[when]["heard"][did])
    others += own["older"]


def _begin_spirit(one: dict, embed, others: list[str]) -> None:
    """A spirit has a Dao too, and a long life of its own kind."""
    own = one["data"]
    own.update(background="Spirit", age=mortal.chance.choice((90, 300, 700)), dao=mortal.chance.choice(list(dao.aspects())), wrong=mortal.chance.random() < 1 / 3, older=[])
    own["being"] = _made(own)
    for stage, count in (("long ago", 3), ("lately", 1)):
        every = dict(spirits.years(stage))
        for case in _new(every, count, others):
            own["older"].append(f"{case} {every[case][_alone(own['being'])]}")
            own["being"] = live(own["being"], *hear(meanings(own["older"][-1:], embed)))
    others += own["older"]


def _made(own: dict) -> list[float]:
    """Who they are before anything has happened to them: where they come from, and their Dao."""
    net = network()
    made = [heard for name, heard in zip(net["raised"], net["raised.heard"]) if name == own["background"]]
    return reduce(live, [*made, net["daos.heard"][net["daos"] == dao.every()[own["dao"]]["key"]][0][int(own["wrong"])]], [0.0] * len(net["hear.bias"]))


def turns(one: dict, embed) -> None:
    """Something has shaken somebody. Most stay who they are. In a few their Dao goes wrong over it, or finds its way back, and it is one of the years that made them."""
    own = one["data"]
    what = own.pop("shaken")
    if mortal.chance.random() < TURNS:
        own.update(wrong=not own["wrong"], older=[*own["older"], what])
        own["being"] = reduce(live, hear(meanings(own["older"], embed)), _made(own))


def _alone(being: list[float]) -> int:
    """Which way someone takes when it is not known who stands before them."""
    return pick(*(np.mean(rows, 0) for rows in (like(being), network()["everybody"][:len(PRESSED)])))


@lru_cache(maxsize=1)
def network() -> dict[str, np.ndarray]:
    with np.load(Path(__file__).with_name("mind.npz")) as kept:
        return {name: value.astype(np.float32) if value.dtype == np.float16 else value for name, value in kept.items()}


def _through(name: str, x: np.ndarray) -> np.ndarray:
    net = network()
    return x @ net[f"{name}.weight"].T + net.get(f"{name}.bias", 0)


def hear(meanings) -> np.ndarray:
    """What sentences mean, as the network takes them in."""
    return np.tanh(_through("hear", np.array(meanings, np.float32)))


def live(being: list[float], heard: np.ndarray) -> list[float]:
    """Who they are after this."""
    net, sure = network(), lambda x: 1 / (1 + np.exp(-x))
    new, old = (np.split(net[f"live.weight_{of}_l0"] @ x + net[f"live.bias_{of}_l0"], 3) for of, x in (("ih", heard), ("hh", np.array(being, np.float32))))
    reset, kept = sure(new[0] + old[0]), sure(new[1] + old[1])
    return [round(x, 5) for x in (kept * being + (1 - kept) * np.tanh(new[2] + reset * old[2])).tolist()]


def like(being: list[float], score: int = 0) -> list[list[float]]:
    """How far this person differs from everybody, for each kind of pressure and each way. ``score`` is what they feel for whoever is before them."""
    kinds = np.eye(len(network()["everybody"]))[:len(PRESSED)]
    return _through("like", np.tanh(_through("think", np.array([[*being, score / 10, abs(score) / 10, *kind] for kind in kinds], np.float32)))).tolist()


def recalls(scene, one: dict, meaning: list[float] | None, until: int) -> list[dict]:
    """What comes back to somebody of their own life before ``until``: the two moments that this one calls up in them, and always the last.
    ``meaning`` is that of what is going on. It is not the closest words that call something up, but what weighs on them and whom it was with."""
    world, player = scene.world, scene.actor["id"]
    *life, last = world.life(one["id"], until, player) or [None]
    if meaning and "being" in one["data"] and (read := [row for row in life if row["v"]]):
        ask = _through("ask", np.concatenate([hear(meaning), one["data"]["being"]]).astype(np.float32))
        hints = np.array([[log1p((world.now - row["at"]) / DAY) / 8, row["same"], row["same"] * abs(world.bond(one["id"], player)) / 10] for row in read], np.float32)
        near = _through("key", hear([np.frombuffer(row["v"], np.float32) for row in read])) @ ask / len(ask) ** .5 + hints @ network()["hint"]
        life = [read[at] for at in sorted(np.argsort(near)[-2:])]
    return life[-2:] + [last] * bool(last)


def meanings(texts: list[str], embed) -> list[list[float]]:
    return embed([f"title: none | text: {text}" for text in texts])


def pick(own: list[float], everybody: list[float], hour: int = -1) -> int:
    return mortal.chance.choices(range(len(HOW)), [exp(mine + COMMON * common + LEAN * (way == hour)) for way, (mine, common) in enumerate(zip(own, everybody))])[0]


def does(one: dict, pressed: str, score: int = 0, hour: int = -1) -> int:
    """Which of the four ways this person takes. A friend is spared, an enemy is not. A beast wants to eat, or to be left alone."""
    if "file" in one["data"]:
        return 3  # left without an order, it only defends itself
    if "beast" in one["data"]:
        return 0 if one["data"]["eats"] == "m" and score <= 0 else 3
    at = PRESSED.index(pressed)
    return pick(like(one["data"]["being"], score)[at], network()["everybody"][at], hour)


def toward(scene, one: dict | None, pressed: str = "") -> int:
    """Which of the four ways somebody takes with the character. The hour of the character's day leans on it, and more on somebody without a mind of their own."""
    if one and ("beast" in one["data"] or "file" in one["data"]):
        return does(one, pressed, scene.world.bond(one["id"], scene.actor["id"]))
    hour, player = LEANS[dao.OF[signs.hour(scene)[0]]], scene.actor
    if not one or "being" not in one["data"]:
        return pick([0] * len(HOW), [0] * len(HOW), hour)
    return does(one, pressed or before(one, player), scene.world.bond(one["id"], player["id"]), hour)


def around(scene, words: str) -> list[dict]:
    """The people here with a mind of their own, and on their feet, whom these words name, or else those whom the last passage names."""
    minds = [one for one in scene.people() if "being" in one["data"] and one["data"].get("lies", 0) <= scene.world.now]
    return [one for one in minds if named(one["name"], words.title())] or [one for one in minds if named(one["name"], scene.last)]


def before(one: dict, player: dict) -> str:
    """Who stands before them, when there is nothing to ask."""
    strength = player["body"]["level"]
    if not player["data"].get("peered", {}).get(one["name"]):
        strength = player["data"].get("seems", strength)
    return "stronger" if one["data"]["age"] < 15 or strength >= max(1, level(one)) else "weaker"


def will(scene, one: dict, words: str) -> str:
    """How somebody here acts of their own accord, now that the player has said or done this."""
    return HOW[toward(scene, one, "asking" if "?" in words or {"ask", "beg", "please"} & set(plain(words).split()) else "")]


def acts(scene, words: str) -> str:
    """What the game master has to know of whoever these words are for. Empty if they name nobody."""
    if not (spoken := [one for one in around(scene, words) if named(one["name"], words.title())]):
        return ""
    return ACTS.format(name=spoken[0]["name"], how=will(scene, spoken[0], words), player=scene.actor["name"])
