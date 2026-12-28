"""A technique of one's own. Whoever stands in the Foundation Realm can make moves that nobody has taught them, as many as their proficiency bonus.

What such a move can be comes from the game's own forge (creation/forging.py): the character's arts, put to each of six jobs, and compiled for the fight board. What it takes is printed in the
Handbook, chapter 9: three days and a roll for each step of its Complexity, the square of it in materials, and half of both for whoever has to try again. A move holds its place for good."""
from __future__ import annotations

import json
from pathlib import Path

from combat import forged, immortal
from combat.body_variants import inward_line
from creation.forging import PIECES

from . import arts, mortal, scars, sect, standing, treasures
from .world import clock_label

IMMORTAL = dict(part.strip().split("\n", 1) for part in Path(__file__).with_name("immortal.md").read_text(encoding="utf-8").split("## ")[1:])
FROM = 5  # the level at which a body can carry a move of its own
HIGH = 3  # so many Immortal Arts there are to choose from
STRAIN = 5  # short by this much, and it comes back at them
WORKED = ("({name} has spent {days} on a move that nobody has taught them, and this has gone into it: {paid}. {came} It is {when}. "
          "Write the days in passing, what they tried first and what it did to the place where they were trying, {ends}.)")
CAME = {True: "It holds, and it is theirs: they call it {title}. {about}", False: "It will not hold together yet. What it is meant to be: {about}"}
ENDS = {True: "and then the first time it comes right, as somebody would have seen it who happened to be standing there", False: "and then the best attempt, and how near it was"}


def read(smith, design: dict, walks: tuple) -> dict:
    """A design like any other art (arts.art)."""
    lines, inward = smith.text(design), arts.art(design["primary"], *walks)["inward"]
    return {"key": design["name"], "name": design["name"], "cost": smith.cost(design)["cp"], "aspect": None, "text": "\n".join([design["picture"], *lines]), "inward": inward,
            "about": f"Their own move, which nobody else has. {design['idea']} It looks like this: {design['picture']} {arts.short(' '.join(lines), design['name'])}",
            "harms": any(part["type"] in ("attack", "save", "damage") for part in smith.compiled(design)["effects"])}


def raised(shop, design: dict, walks: tuple) -> dict:
    """The same for an Immortal Art: something they could do before, raised by a Dao. Every level from the Nascent Soul Realm on brings one."""
    shown, inward = shop.shown(design), inward_line(design["source"].partition("@")[0], *walks) or ""
    # The Workshop prints the source, then one line per factor and burden, then any ritual.
    pieces = {at: IMMORTAL[key] for at, key in enumerate([*design["factors"], *design["burdens"]], 1) if key in IMMORTAL}
    lines = [line for at, line in enumerate(shown["lines"]) if at not in pieces]
    about = f"An Immortal Art, which nobody else has. {design['idea']} It looks like this: {design['picture']} {arts.short(' '.join(lines), design['name'])}"
    return {"key": design["name"], "name": design["name"], "cost": immortal.price(design, shop.source(design), shop.who)["cp"], "aspect": None, "inward": inward,
            "text": "\n".join([design["picture"], shown["use"], *lines, *pieces.values()]), "about": " ".join([about, *pieces.values()]), "burdens": design["burdens"],
            "harms": any(part["type"] in ("attack", "save", "damage") for part in shop.art(design)["effects"])}


def high(shop, dice, have: list[dict]) -> list[dict]:
    """The Immortal Arts that a new level lets them choose from, each good for something else, and first for what none of theirs can do yet."""
    found, (first, every) = [], shop.tasks(have)
    for job in dict.fromkeys([*first, *dice.sample(every, len(every))]):
        found += shop.best(job, dice, apart=[*have, *found]) if len(found) < HIGH else []
    return found


def _begun(one: dict, but: dict | None = None) -> list[dict]:
    """The moves that they have worked on and that would not hold together, as they have named and described them, without this one."""
    return [each for each in one["data"].get("begun", []) if not but or any(each[key] != but[key] for key in PIECES)]


def _cores(scene) -> dict[str, float]:
    """What they have cut out of beasts and carry (beasts.py), with what it is worth in GT, the dearest first."""
    has = {item["name"]: item["data"]["treasure"]["value_gt"] for item in scene.items(scene.actor["id"]) if item["data"].get("treasure", {}).get("core")}
    return dict(sorted(has.items(), key=lambda one: -one[1]))


def _takes(scene, smith, design: dict) -> dict:
    """What it takes to make it: merit for whoever is at home in a house and has enough of it, and for anybody else coin and the Cores of beasts. Whoever has worked on it before needs half of the days."""
    data, size = scene.actor["data"], smith.cost(design)["complexity"]
    price, again = 10 * size * size, len(_begun(scene.actor, design)) < len(_begun(scene.actor))
    unit = "merit" if sect.home(scene) and data.get("merit", 0) >= price else "GT"
    cores = _cores(scene) if unit == "GT" else {}
    return {"cores": list(cores), "days": (3 * size + 1) // 2 if again else 3 * size, "dc": 10 + size + len({smith.sources[key]["aspect_id"] for key in (design["primary"], *design["secondaries"])}),
            "price": price, "unit": unit, "can": unit == "merit" or data["coin"] >= (price - sum(cores.values())) * mortal.COINS["GT"]}


def offers(scene) -> list[dict]:
    """What they have begun, and what else their arts would make, by what it is good for."""
    smith, made = scene.world.bodies.smith(scene.actor)
    out = {"Begun": _begun(scene.actor)}
    for key, job in forged.rules()["jobs"].items():
        out[job["name"]] = smith.answer(None, job=key, have=made)["suggestions"]
    return [{"name": name, "rows": [{"design": {key: each[key] for key in (*PIECES, "name", "idea", "job", "picture")}, "lines": smith.text(each), "cost": smith.cost(each)["cp"], **_takes(scene, smith, each)} for each in rows]}
            for name, rows in out.items() if rows]


def forge(scene, marks: list[dict], chosen: str) -> tuple[dict, str]:
    """Days with a move of their own. ``chosen``: one of the designs on offer, with the name and the picture they have given it."""
    one, design = scene.actor, json.loads(chosen)
    smith, _ = scene.world.bodies.smith(one)
    takes, this = _takes(scene, smith, design), read(smith, design, one["body"]["walks"])
    roll, days = arts.trains(scene, marks, "", takes["dc"], days=takes["days"])
    one["data"]["begun"] = [*_begun(one, design), *[design] * (not roll["passed"])]
    left, paid = takes["price"] if roll["passed"] else takes["price"] // 2, []
    for core, worth in _cores(scene).items():
        if core in takes["cores"] and left and (worth <= left or one["data"]["coin"] < left * mortal.COINS["GT"]):  # no more than it takes, as long as there is coin for the rest
            scene.on_gone(marks, core, f"it went into {design['name']}")
            left = max(0, left - worth)
            paid.append(treasures.the(core))
    if left:
        standing.pay(scene, marks, -left, f"what goes into {design['name']}", takes["unit"])
        paid.append(f"{left} merit" if takes["unit"] == "merit" else f"{mortal.coins(left * mortal.COINS['GT'])} of cinnabar, cores and other people's straw")
    came = CAME[roll["passed"]].format(title=design["name"], about=arts.does(this))
    if roll["passed"]:
        scene.world.bodies.makes(one, design)
        marks.append({"type": "got", "text": f"{one['name']} has made a technique of their own: {design['name']}"})
    elif takes["dc"] - roll["total"] >= STRAIN:
        hurt = scars.leave(one, "empty")
        marks += hurt
        came += " On the last day it came back at them." + "".join(f" {mark['text']}" for mark in hurt)
    mortal.staked(roll, f"{design['name']}, after {days}")
    return roll, WORKED.format(name=one["name"], days=days, paid=", and ".join(paid), came=came, when=clock_label(scene.world.now), ends=ENDS[roll["passed"]])


def view(scene) -> dict | None:
    has = scene.actor["body"]
    return {"places": has["pb"], "made": len(has["own"]), "begun": [each["name"] for each in _begun(scene.actor)]} if has["level"] >= FROM else None
