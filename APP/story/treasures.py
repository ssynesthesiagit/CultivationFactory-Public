"""Treasures: the Bible's own weapons, wonders and pills, the Story's own strange things, and books that teach (manuals.py), lying about in the world.

A treasure is a thing like any other, so it can be found, bought, given away, stolen, or buried for the next life. Its ``treasure``
says which one it is, and what it does stands there alone. Whoever holds one of the Bible's has it on their sheet, and with it in a fight.
What is used up has a number of ``uses``, and the game counts them. The strange things (``strange.md``) are from before the Empire: they
do something odd, and nothing in a fight.
"""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import random
import re

from factory_authoring import owner_items, treasure_catalog
from . import arts, book, houses, manuals, mind, mortal

GRADES = ("Mortal", "Spiritual", "Saint", "Sovereign", "Imperial")
LUCK, FURTHER = 1 / 25, 1 / 5  # that something is a grade better than its like, wherever it is, and then still a grade better
KINDS = {"consumable": 4, "wondrous": 4, "weapon": 2, "strange": 2, "manual": 2}
WORLD = {"name": "Painted Map of Tianxia", "value_gt": 300, "text": "All the lands on one silk sheet, with the seas between them and the days that a ship needs. Along the edges the painter has written what is said to live there, and has crossed half of it out."}
OWNED = {False: 1 / 4}  # a mortal's keepsake
RARE = " It is of the {grade} grade: people here know such things from stories, and there are some who would kill for one."
STRAY = 1 / 5  # now and then a mortal has something of the sects, and a cultivator some old curio
LIES = 1 / 6  # a place nobody has been to before has one that nobody knows of
FOUND = {1: (0.1, 0), 2: (0.25, 1), 3: (0.5, 1)}  # an errand leads to one, and of which grade, by how dangerous it is
TEXT = houses.parts(mortal.REGIONS.parent / "treasures.md")
USED = TEXT["USED"].rstrip("\n")
SEARCHES = TEXT["SEARCHES"].rstrip("\n")
REST = re.compile(r" (?:of|for|that|who|you|with|without|on|in|from|off|to|the|nobody|everyone|heard|looking|fed|cut|signed|dated|broken in)\b.*", re.I)
HEALS = re.compile(r"regains? `?(\d+d\d+(?: \+ \d+)?)`? Hit Points")
RETURNS = re.compile(r"Regain expended Stamina, Qi, Resonance, or Chakra Points equal to (twice )?your Proficiency Bonus")


@lru_cache(maxsize=1)
def strange() -> dict[str, dict]:
    """The strange things by name: what one looks like, what it does, and its price."""
    every = (title.split(" | ") + [" ".join(says)] for _, title, says in book.cases(Path(__file__).with_name("strange.md")))
    return {name: {"name": name, "text": says, "value_gt": int(worth.removesuffix(" ST")) / 10} for name, worth, says in every}


@lru_cache(maxsize=None)
def _record(spec: str) -> dict:
    asked = json.loads(spec)
    if asked["kind"] == "map":
        return WORLD if asked["land"] == "world" else mortal.region(asked["land"])["map"]["sheet"]
    if asked["kind"] == "slip":
        from . import slips
        return dict(name=asked["title"], text=slips.outside(asked), value_gt=slips.story(asked)["price"])
    if "dose" in asked or asked["kind"] in ("lot", "flags", "tongue"):  # what somebody has taken from a beast or a plant (beasts.py, herbs.py)
        return asked
    if asked["kind"] == "strange":
        name = asked["item_name"]
        return divine()[name]["face"] if name in divine() else strange()[name]
    return owner_items.make_item(asked)["record"]


def the(name: str) -> str:
    """What it is called in the middle of a sentence. Some have an article of their own."""
    return name if name.startswith(("The ", "A ", "An ")) else f"the {name}"


def record(item: dict) -> dict:
    return _record(json.dumps(item["data"]["treasure"]))


def text(item: dict, one=None) -> str:
    """Only this holder's discoveries can change the description."""
    if one and (n := recognized(one, item)):
        story = divine()[item["name"]]
        known = [item["about"], story["voice"], story["maker"], f"{story['title']}. Worth {story['worth']} silver if you show it in public. {story['loss']}"]
        return "\n".join([*known[:n + 1], *(f"{i}. {words} Price: {TOLL[cost]}." for i, (_, cost, words) in enumerate(story["layers"][:n], 1))])
    if item["data"]["treasure"]["kind"] == "manual":
        return item["about"]
    has = record(item)
    if "grade" not in has:
        return has["text"]
    if "material" not in has:  # a listed one, with its own text
        return arts.plain(f"{has['grade']} grade. {has['text']}")
    if "enhancements" in has:
        return arts.plain(" ".join([f"{has['grade']} grade. Armour class {has['chassis']['armor_class']}, +{has['refinement_bonus']}.", has["material"]["property_text"], *(row["text"] for row in has["enhancements"])]))
    parts = [has["material"]["property_text"], *(f"{one['name']}. {one['text']}" for one in has["enchantments"])]
    return arts.plain("\n".join([f"{has['grade']} grade. +{has['refinement_bonus']} to hit and to damage, {has['chassis']['damage']}. {has['chassis']['properties']}.", *parts]))


def _english(weapon: dict) -> str:
    """The Bible calls a sabre a Dao, which is something else in this story: Hidden-Sheath Dao +1 is a Hidden-Sheath Saber."""
    own, kind = re.match(r"(.+?) \((.+?)(?: / .+)?\)", weapon["chassis"]["name"]).groups()
    return weapon["name"].removesuffix(f"{own} +{weapon['refinement_bonus']}") + kind


def noun(item: dict) -> str:
    """What people call it for short: the lantern."""
    return REST.sub("", item["name"]).split()[-1].lower()


def spoken(item: dict, words: str) -> bool:
    """Do these words name it, as one or as several? "A knee" is some other knee."""
    if "tongue" in item["data"]["treasure"]:
        return item["name"].removeprefix(item["data"]["treasure"]["tongue"]).strip() in words.lower()
    return bool(re.search(rf"(?<!\ba )(?<!\ban )\b{re.escape(noun(item).removesuffix('s'))}s?\b", words.lower()))


def _about(spec: dict) -> str:
    """What it is and does, in a sentence or two, for the game master."""
    has = _record(json.dumps(spec))
    if "dose" in spec or spec["kind"] in ("strange", "map", "lot", "flags", "tongue", "slip"):
        return has["text"]
    rare = RARE.format(**has) if GRADES.index(has["grade"]) > 1 else ""
    if "material" not in has:
        return arts.short(arts.plain(has["text"]), has["name"]) + rare
    if "enhancements" in has:
        return f"Armour of {has['material']['name']}. " + " ".join(row["text"] for row in has["enhancements"]) + rare
    return f"A weapon, made of {has['material']['name']}. " + " ".join(arts.short(arts.plain(one["text"]), one["name"]) for one in has["enchantments"]) + rare


TOLL = dict(hour="one hour", night="twelve hours", silver="half your money", qi="all your remaining breath", bond="your closest friend's affection",
            insight="your oldest lasting insight", fame="word of it spreads through town", unrest="a new worry to carry")
@lru_cache(maxsize=1)
def divine():
    """The face is the ordinary thing in the market. The rest stays in this book."""
    out = {}
    for name, (line, face, maker, voice, hunt, loss), parts in houses.blocks(Path(__file__).with_name("divine.md").read_text()):
        land, title, price = line.split(" | ")
        spots = [part.split(" | ") for part in parts[:3]]
        layers = [part.split(" | ")[1:] for part in parts[3:]]
        out[name] = dict(land=land, title=title, worth=int(price), spots=spots, layers=layers,
                         face=dict(name=name, text=face[6:], value_gt=.04), maker=maker[7:], voice=voice[7:], hunt=hunt[6:], loss=loss[6:])
    return out


def bequests(seed):
    dice = random.Random(f"The things left behind in {seed}")
    return [(name, dice.choice(divine()[name]["spots"])) for name in dice.sample([k for k, t in divine().items() if t["land"] in mortal.LANDS], dice.randint(1, 3))]


def bequeath(world):
    """Once, after the towns are settled, including in a world already being played."""
    if world.setting("bequests") is not None:
        return
    with world.saving():
        placed = []
        for name, (kind, spot, why) in bequests(world.seed):
            land = divine()[name]["land"]
            before = world.one("SELECT id,place,state FROM thing WHERE kind=? AND region=? AND name=? ORDER BY id", kind, land, spot)
            holder = before["place"] if kind == "person" and before["state"] else before["id"]
            home = before["place"] if kind == "person" else holder
            last = before["id"] if kind == "person" else world.one("SELECT id FROM thing WHERE kind='person' AND region=? AND place IS NOT NULL ORDER BY place=? DESC,id LIMIT 1", land, home)["id"]
            item = made({"kind": "strange", "item_name": name}, origin=home, last=last)
            item["about"] += " " + why
            placed.append(lay(world, item, holder, land))
        world.set("bequests", placed)


def recognized(one, item):
    """Only this keeper's discoveries. Another hand sees the same old thing."""
    return one["data"].get("opened_things", {}).get(item["name"], 0)


def trying(scene, words):
    if act := re.match(r"^(?:I )?(use|try|examine|inspect|study|show)\b", words, re.I):
        for item in scene.items(scene.actor["id"]):
            if "origin" in item["data"] and (item["name"].casefold() in words.casefold() or spoken(item, words)):
                order = re.search(r"\b(?:part|step|working) ([123])\b", words, re.I)
                return item, act[1].lower(), int(order[1]) if order else 1


def exposed(scene, item, marks):
    """The story that gets around is mistaken. A witness can still make a real enemy."""
    world, one, land = scene.world, scene.actor, scene.land["key"]
    tale = divine()[item["name"]]["hunt"]
    world.happened(f"{one['name']} showed {the(item['name'])}. People say: {tale}", place=scene.place["id"], region=land, reach="town", about=[one["id"], item["id"]])
    marks.append({"type": "done", "text": "Word has got out. " + tale})
    data = item["data"]
    if recognized(one, item) == 3:
        data["appraised"] = True
    if rival := max(scene.people(), key=mind.level, default=None):
        why = f"wants {the(item['name'])} that {one['name']} showed"
        world.feels(rival["id"], one["id"], -4, why)
        world.note(rival["id"], why)
        data["sought"] = rival["id"]
        marks.append({"type": "done", "text": f"{rival['name']} {why}."})
    world.change(item["id"], data=data)


def reclaimed(world, land):
    """When the world moves on, a seeker can take an abandoned thing or take it from a weaker keeper."""
    for key in world.setting("bequests", []):
        item = world.thing(key)
        if item["region"] != land or "sought" not in item["data"]:
            continue
        seeker, keeper = world.thing(item["data"]["sought"]), world.thing(item["holder"])
        if seeker["state"] or keeper["kind"] == "player" or keeper["id"] == seeker["id"]:
            continue
        outside = keeper["kind"] == "place"
        if seeker["place"] == (keeper["id"] if outside else keeper["place"]) and (outside or keeper["state"] or mind.level(seeker) > mind.level(keeper)):
            data = item["data"] if outside else {**item["data"], "last": keeper["id"]}
            world.change(key, f"{seeker['name']} took it from {keeper['name']}", holder=seeker["id"], data=data)

def _price(scene, item, marks, cost):
    one, world = scene.actor, scene.world
    data = one["data"]
    if cost in ("hour", "night"):
        scene.on_time(marks, "1 hour" if cost == "hour" else "12 hours")
    elif cost == "silver":
        if not data["coin"]:
            return "You have no money to give it."
        data["coin"] //= 2
    elif cost == "qi":
        if not any(arts.left(one).values()):
            return "There is no breath left to give."
        data["spent"] = dict(one["body"]["pools"])
    elif cost == "bond":
        friend = world.one("SELECT b.* FROM bond b JOIN thing p ON p.id=b.person WHERE b.toward=? AND b.score>0 AND p.kind='person' AND p.state='' ORDER BY b.score DESC,b.person", one["id"])
        if not friend:
            return "Nobody's goodwill remains to give away."
        world.feels(friend["person"], one["id"], -friend["score"], "can no longer recall what drew them together")
        marks.append({"type": "done", "text": f"{world.thing(friend['person'])['name']} has lost all fondness for you."})
    elif cost == "insight":
        if not data.get("light"):
            return "You have no lasting insight to surrender."
        marks.append({"type": "done", "text": "Lost for good: " + data["light"].pop(0)["name"]})
    elif cost == "fame":
        exposed(scene, item, marks)
    else:
        data.setdefault("unrest", []).append(f"What have I let in through {the(item['name'])}?")


def _where(scene, item, effect):
    """Truth already in this world. No price comes due for an empty answer."""
    world, place, one = scene.world, scene.place["id"], scene.actor
    if effect == "echo":
        return world.one("SELECT * FROM event WHERE place=? AND reach!='here' ORDER BY at DESC,id DESC", place)
    if effect == "read":
        return world.one("""SELECT p.name, q.name AS other, b.why FROM bond b JOIN thing p ON p.id=b.person JOIN thing q ON q.id=b.toward
                            WHERE p.place=? AND p.kind='person' AND p.state='' AND q.kind='person' AND b.score>0 ORDER BY b.score DESC,b.person,b.toward""", place)
    if effect == "forget":
        return world.one("SELECT p.name,b.* FROM bond b JOIN thing p ON p.id=b.person WHERE p.place=? AND p.kind='person' AND p.state='' AND b.toward=? AND b.score<0 ORDER BY b.score,b.person", place, one["id"])
    if effect in ("cross", "trail", "home"):
        last = world.thing(item["data"]["last"])
        return world.thing(item["data"]["origin"] if effect == "home" or not last["place"] else last["place"]) | {"keeper": last["name"]}
    if effect == "study":
        return world.one("""SELECT i.id,i.name,p.id AS site,p.name AS there FROM thing i JOIN thing p ON p.id=i.holder
                            WHERE i.kind='item' AND i.state='' AND p.kind='place' AND p.region=? AND json_extract(i.data,'$.treasure') IS NOT NULL
                            AND NOT EXISTS (SELECT 1 FROM knows WHERE who=? AND thing=i.id) ORDER BY i.id""", scene.land["key"], one["id"])
    if effect == "cure":
        return next((scar for scar in one["data"].get("marks", []) if scar["weight"] > 1 or not scar.get("permanent")), None)
    return True

def _working(scene, item, marks, effect, price, depth):
    from . import insight, scars
    world, one, data = scene.world, scene.actor, scene.actor["data"]
    target = _where(scene, item, effect)
    if not target or effect == "still" and not data.get("unrest") or effect == "restore" and not any(data.get("spent", {}).values()):
        return "There is nothing here it can change."
    if effect == "teach" and data.get("lesson"):
        return "You are still working on an earlier lesson."
    if effect == "inherit" and item["data"].get("inherited"):
        return "That moment of understanding can pass to one person only."
    if effect in ("cross", "home") and (target["id"] == scene.place["id"] or target["region"] != scene.land["key"]):
        return "It can only carry you elsewhere in this land."
    if short := _price(scene, item, marks, price):
        return short
    marks.append({"type": "done", "text": divine()[item["name"]]["layers"][depth - 1][2]})
    rank = mortal.realm(one["body"]["level"]) + len(data.get("light", [])) // 2
    if depth == recognized(one, item) and depth < 3 and rank >= depth:
        data["opened_things"][item["name"]] += 1
        marks.append({"type": "got", "text": "Something else has opened. Look at " + the(item["name"]) + " again."})
    if effect == "teach":
        data["lesson"] = "to follow the movement of " + the(item["name"])
        return "Advantage on your next art practice."
    if effect == "still":
        data["unrest"].clear()
        return "Your mind is quiet again."
    if effect == "echo":
        world.db.execute("INSERT OR IGNORE INTO heard VALUES(?,?)", (one["id"], target["id"]))
        return target["text"]
    if effect == "read":
        return f"{target['name']} cares most for {target['other']}: {target['why']}."
    if effect == "forget":
        world.feels(target["person"], one["id"], -target["score"], "no longer remembers the grievance")
        return f"{target['name']} bears you no grudge now."
    if effect == "study":
        scene.learns(target["site"])
        scene.learns(target["id"])
        return f"The {target['name']} lies at {target['there']}."
    if effect == "trail":
        scene.learns(target["id"])
        return f"The last keeper was {target['keeper']}. The trail ends at {target['name']}."
    if effect in ("home", "cross"):
        scene.place = target
        scene.learns(target["id"])
        marks.append({"type": "go", "text": target["name"]})
        return f"You arrive at {target['name']}."
    if effect == "restore":
        data["spent"] = {}
        return "Your inner reserves are full."
    if effect == "shelter":
        data.update(seems=0, peered={})
        return "To a passing glance you are mortal."
    if effect == "cure":
        marks.extend(scars.eases(one, target))
        return ""
    world.change(item["id"], data={**world.thing(item["id"])["data"], "inherited": True})
    marks.extend(insight.gains(one, divine()[item["name"]]["title"], "understood a former keeper's breakthrough", "1d4"))
    return ""

def use(scene, marks, request):
    item, act, depth = request
    one, name = scene.actor, item["name"]
    story, n = divine()[name], recognized(one, item)
    if act == "show":
        exposed(scene, item, marks)
    elif not n or act in ("examine", "study", "inspect"):
        one["data"].setdefault("opened_things", {}).setdefault(name, 1)
        marks.append({"type": "got", "text": story["voice"] + " " + story["layers"][0][2] + f" Price: {TOLL[story['layers'][0][1]]}. Try it or let it be."})
    elif depth <= n:
        effect, cost, _ = story["layers"][depth - 1]
        if result := _working(scene, item, marks, effect, cost, depth):
            marks.append({"type": "done", "text": result})
    else:
        return "(Nothing else opens.)"
    return f"({one['name']}, {the(name)}. {' '.join(mark['text'] for mark in marks)} Describe only this in two sentences. No other effect or bystanders.)"


def there(world) -> set[str]:
    """What the world has already. Of a wonder or a weapon there is only one."""
    from . import slips
    return set(slips.counts(world))


def made(spec: dict, uses: int = 0, **more) -> dict:
    """This one: what it is called, what it does, what it is worth, how much of it there is, and what else is so of it."""
    data = {"treasure": spec, **({"uses": uses} if uses else {}), **more}
    name, about = (manuals.name(spec), manuals.about(data)) if spec["kind"] == "manual" else (_record(json.dumps(spec))["name"], _about(spec))
    return {"name": name, "about": about, "worth": price({"data": data}), "data": data}


def rolled(draft: dict, catalog: dict) -> list[dict]:
    """Move the rolled treasures out of the permanent starting kit. Only bears puts them on a sheet."""
    choices, out = draft["choices"], []
    if draft["level"] < 2:
        return out
    draft["found_gear"] = True  # their gear and money are things of the world, no starting budget
    plan = treasure_catalog.treasure_plan(draft["level"], choices["background"][0], choices["path"][0])
    for slot, kind, extra in (("weapon", "weapon", "enchantment"), ("armor", "armour", "enhancement")):
        key = f"treasure_{slot}"
        if chassis := choices.pop(key, []):
            spec = {"kind": kind, "grade": choices.pop(f"{key}_grade", [plan[f"{slot}_grade"]])[0], "chassis_id": chassis[0], "material_id": choices.pop(key + "_material")[0],
                    extra + "_ids": choices.pop(f"{key}_{extra}s", [])}
            if kind == "weapon":
                spec["name"] = _english(_record(json.dumps(spec)))
            out.append(made(spec, outfit=True))
    for slot, kind in (("wondrous", "wondrous"), ("consumables", "consumable")):
        for choice in choices.pop(slot, []):
            row = catalog[choice]
            out.append(made({"kind": kind, "item_name": row["name"]}, row.get("batch_quantity", 0), outfit=True))
    return out


def sort(item: dict) -> str:
    """What it is to somebody who buys: something from "beasts" or "plants", one of the "books" or one of the "relics"."""
    spec = item["data"]["treasure"]
    return {"lot": "plants" if "plant" in spec else "beasts", "slip": "books", "manual": "books", "tongue": "books", "consumable": "", "map": ""}.get(spec["kind"], "relics")


def tradable(item):
    return not item["data"].get("treasure", {}).get("forbidden")


def carried(level: int) -> int:
    """The grade of what somebody at this level comes by in their life: mortals what mortals make and dread, and every realm its own."""
    return min(4, level // 5 + (level > 0))


def draw(dice: random.Random, grade: int, kind: str = "", taken=(), luck: float = LUCK, land="", place="field") -> dict:
    """Any one of them, sooner one that is not ``taken``. The ``grade`` is that of the place or the person it comes from, whoever finds it, and
    once in a long while it is far better. Nobody forges a weapon of the Mortal grade."""
    while grade < 4 and dice.random() < luck:
        grade, luck = grade + 1, FURTHER
    kind = kind or dice.choices(list(KINDS), (KINDS if grade else {**KINDS, "weapon": 0}).values())[0]
    if kind == "manual":
        spec = manuals.draw(dice, grade, land, place)
        if grade == 1 and place in ("shop", "field") and spec["copy"] != "Loose Sheet" and dice.randrange(3) == 0:
            from . import slips
            return made(slips.ordinary(manuals.written(spec["teaches"], spec["id"], "whole", copy="Jade Slip")))
        return made(spec)
    grade = GRADES[max(grade, kind == "weapon")]
    if kind == "armour":
        chassis = dice.choice(owner_items.catalog()["armour"]["chassis"])["item_id"]
        choices = owner_items.armour_choices(chassis, grade, None, [])
        stuff = dice.choice(choices["materials"])["material_id"]
        fits = owner_items.armour_choices(chassis, grade, stuff, [])["enhancements"]
        spec = {"kind": kind, "chassis_id": chassis, "grade": grade, "material_id": stuff, "enhancement_ids": [dice.choice(fits)["enhancement_id"]] if fits else []}
    elif kind == "weapon":
        weapon = dice.choice(owner_items.catalog()["weapon"]["chassis"])["item_id"]
        stuff = dice.choice([row for row in owner_items.weapon_choices(weapon, grade, None, [])["materials"] if row["grade"] in ("Mortal", grade)])["material_id"]
        spec = {"kind": kind, "chassis_id": weapon, "grade": grade, "material_id": stuff,
                "enchantment_ids": [dice.choice(owner_items.weapon_choices(weapon, grade, stuff, [])["enchantments"])["enchantment_id"]]}
        spec["name"] = _english(_record(json.dumps(spec)))
    else:
        every = list(strange()) if kind == "strange" else [row["name"] for row in treasure_catalog.first_met("consumables" if kind == "consumable" else kind) if row["grade"] == grade]
        every = sorted(every, key=lambda name: dice.expovariate(strange()[name]["value_gt"] ** -0.5)) if kind == "strange" else dice.sample(every, len(every))  # what is worth more is met with less
        spec = {"kind": kind, "item_name": next((name for name in every if name not in taken), every[0])}  # the same one for the same dice, whatever else has been found since
    return made(spec, min(_record(json.dumps(spec))["batch_quantity"], dice.randint(1, 3)) if kind == "consumable" else 0)


def price(item: dict) -> int:
    """In copper cash, for as much of it as there is."""
    if item["data"].get("appraised"):
        return divine()[item["name"]]["worth"] * mortal.COINS["ST"]
    if "dose" in item["data"]["treasure"]:
        return round(100 * record(item)["value_gt"]) * item["data"]["uses"]
    if item["data"]["treasure"]["kind"] == "manual":
        return manuals.price(item)
    has = record(item)
    return round(100 * has["value_gt"]) if "value_gt" in has else max(1, round(100 * has["batch_price_gt"] / has["batch_quantity"] * item["data"]["uses"]))


def keepsake(world) -> dict:
    """The odd thing that somebody brings from home."""
    one = draw(mortal.chance, 0, "wondrous", there(world))
    return {"name": one["name"], "text": text(one)}


def lay(world, one: dict, holder: int | None, region: str) -> int:
    """Put this one into the world, in somebody's hands or in a place."""
    if "consigned" in one:
        world.change(one["consigned"], holder=holder)
        return one["consigned"]
    return world.add("item", one["name"], one["about"], holder=holder, region=region, data=one["data"], hidden=one.get("hidden", ""))


def perhaps(world, chance: float, grade: int, holder: int, region: str) -> int | None:
    """Somebody new, or a new place, may have one."""
    if mortal.chance.random() >= chance:
        return None
    if re.search(r"\b(library|archive|bookshop|school|caravan|scriptorium)\b", world.thing(holder)["name"], re.I):
        from . import tongues
        return lay(world, tongues.item(mortal.chance.choice(mortal.region(region)["speech"]), jade=bool(grade)), holder, region)
    return lay(world, draw(mortal.chance, int(not grade) if mortal.chance.random() < STRAY else grade, taken=there(world), land=region), holder, region)


def pocket(world, one, holder):
    """A passer-by sometimes carries a keepsake of mortal make."""
    from . import slips
    if mortal.chance.randrange(10) == 0 and (jade := slips.draw(world, mortal.chance, one["region"], "person" if holder == one["id"] else "road")):
        return lay(world, jade, holder, one["region"])
    if mortal.chance.random() < OWNED[False]:
        return lay(world, draw(mortal.chance, 0, "wondrous", there(world), luck=0), holder, one["region"])


def label(item: dict) -> str:
    return item["name"] + (f" ({item['data']['uses']} left)" if "uses" in item["data"] else "")


def told(items: list[dict], keeper=None) -> str:
    """For the game master: what they are called, and what they do."""
    shown = " ".join(f"{label(item)}: {text(item, keeper) if keeper and recognized(keeper, item) else item['about']}" for item in items)
    if any(item["data"].get("treasure", {}).get("kind") == "slip" for item in items):
        shown += " The claims about jade may be wrong. Do not hint at what is inside."
    return shown


def among(items: list[dict]) -> list[dict]:
    return [item for item in items if "treasure" in item["data"]]


def unknown(scene, items: list[dict]) -> list[dict]:
    """Those that the character has never heard of."""
    known = {row["thing"] for row in scene.world.rows("SELECT thing FROM knows WHERE who=?", scene.actor["id"])}
    return [item for item in items if item["id"] not in known]


def prizes(scene, site):
    """What an errand can point out. A bequest has to be found without help."""
    return [item for item in unknown(scene, among(scene.items(site))) if "origin" not in item["data"]]


def fallen(scene) -> list[dict]:
    """Only those still lying here. What the dead carried lies beside them."""
    return scene.world.things("kind='person' AND place=? AND state IN ('','dead') AND json_extract(data,'$.lies')>?", scene.place["id"], scene.world.now)


def spoils(scene, one: dict) -> list[dict]:
    holder = scene.place["id"] if one["state"] else one["id"]
    return [item for item in among(scene.items(holder)) if item["data"].get("taken", {}).get("who") == one["id"]]


def search(scene, marks, who):
    one = next((one for one in fallen(scene) if str(one["id"]) == who), None)
    if not one or not (items := spoils(scene, one)):
        return ""
    for item in items:
        scene.hand(marks, item, scene.actor)
    return f"({scene.actor['name']} searches {one['name']} and takes {', '.join(map(label, items))}. Show what they find and who sees it.)"


def found(scene, words: str, ask) -> str:
    """What the character's search brings to light: where something is hidden, or on somebody who lies there beaten or dead. Of a passer-by nobody has asked until now what they had on them."""
    world, place, hidden = scene.world, scene.place["id"], lambda holder: unknown(scene, among(scene.items(holder)))
    lie = {one["name"]: one for one in fallen(scene)}
    if not lie and not hidden(place):
        return ""
    where = ask(SEARCHES, f"Lying there: {'; '.join(f'{name} ({one['about'].rstrip('.')})' for name, one in lie.items()) or 'nobody'}\nWhat they do: {words}\nAnswer:",
                "root ::= " + " | ".join(json.dumps(name, ensure_ascii=False) for name in ("NO", "THE PLACE", *lie)))
    one = lie.get(where)
    holder = one["id"] if one and not one["state"] else place  # what the dead had lies beside them
    if one and not mind.level(one) and not {"being", "searched"} & one["data"].keys():
        with world.saving():
            world.change(one["id"], data={**one["data"], "searched": True})
            if key := pocket(world, one, holder):
                from . import purse
                purse.wear(scene, one, world.thing(key))
    if one and (items := spoils(scene, one)):
        with world.saving():
            for item in items:
                scene.learns(item["id"])
        return f"({scene.actor['name']} sees what {where} carries. They may search the body to take it. {told(items)})"
    if where == "NO" or not (here := hidden(holder)):
        return ""
    with world.saving():
        scene.learns(here[0]["id"])
    return f"({scene.actor['name']} searches{f' {where}' * bool(one)} and finds it. {told(here[:1])} Name it and show how it looks where it lies. End at first sight, before anyone touches it.)"


# Using them

def called(scene, words: str, ask) -> tuple[str, dict | None]:
    """A treasure in the character's hands that the player's words name: what the game master is told of it, and what it leaves behind if some of it is used up."""
    one, said = scene.actor, set(re.findall(r"\w+", words.lower()))
    if not (mine := [item for item in among(scene.items(one["id"])) if spoken(item, words)]):
        return "", None
    once = {item["name"]: item for item in mine if "uses" in item["data"]}
    there = {other["name"]: other for other in (*scene.living, *scene.in_view(words)) if other["id"] != one["id"]}
    names = lambda some: " | ".join(json.dumps(name, ensure_ascii=False) for name in some)
    used, _, whom = ask(USED, f"There: {'; '.join(there) or 'nobody'}\nThe things: {'; '.join(once)}\nBefore: {' '.join(scene.last.split()[-60:])}\nWhat they do: {words}\nAnswer:",
                        f'root ::= "NOTHING" | ({names(once)}) " | " ({names(("me", *there))})').partition(" | ") if once else ("", "", "")
    item = once.get(used) or max(mine, key=lambda item: len(said & set(re.findall(r"\w+", item["name"].lower()))))
    says = text(item)
    if item["data"]["treasure"]["kind"] == "slip":
        return "(" + told([item]) + ")", None
    if used != item["name"]:
        return f"({one['name']} has the {item['name']}. What it does, and no more: {says})", None
    on = there.get(whom, one)
    use = {"item": item["id"], "name": item["name"], "on": on["id"], "heals": 0}
    if heals := HEALS.search(says):
        use["heals"] = mortal.roll(heals[1].replace(" ", ""))[0]
    left = item["data"]["uses"] - 1
    came = f" It gives {on['name']} back {use['heals']} hit points." * bool(use["heals"])
    return f"({one['name']} uses the {item['name']}{f' on {whom}' if on is not one else ''} now, and has {left or 'none'} left. It works, and there is nothing to roll for.{came} What it does, and no more: {says})", use


def gone(world, item: dict) -> dict:
    return _leave(world, item, 0)


def _leave(world, item: dict, left: int) -> dict:
    world.change(item["id"], "" if left else "Used up", data={**item["data"], "uses": left}, state="" if left else "gone")
    return {"type": "gone", "text": f"{item['name']}: {f'{left} left' if left else 'used up'}"}


def fought(scene, one: dict, pieces: dict[str, int]) -> list[dict]:
    """What a fight has left of the pills and charms that somebody took into it."""
    marks, has = [], [item for item in among(scene.items(one["id"])) if "uses" in item["data"]]
    for kind, left in pieces.items():
        same = [item for item in has if record(item).get("consumable_id", "").endswith("." + kind)]
        gone = sum(item["data"]["uses"] for item in same) - left
        for item in same:
            if took := min(gone, item["data"]["uses"]):
                marks.append(_leave(scene.world, item, item["data"]["uses"] - took))
                gone -= took
    return marks


def swallow(one: dict, item: dict, heals: int) -> list[dict]:
    """What a pill does for the body outside a fight."""
    data, marks = one["data"], []
    if item["name"] == "Nine-Revolution Restoration Pill":
        if data.get("restored"):
            return marks
        data["restored"] = True
    if heals:
        mortal.heal(one, heals)
        marks.append({"type": "heal", "text": f"{one['name']} recovers {heals}: {mortal.hp(one)} of {one['body']['hp']} HP"})
    if item["name"] == "Imperial Feast of Returning Spring":
        data["feast"] = True
    if (returns := RETURNS.search(text(item))) and (spent := data.get("spent")):
        key = "elixir" if returns[1] else "returned"
        if data.get(key):
            return marks
        data[key] = True
        pool = max(spent, key=spent.get)
        back = min(spent[pool], one["body"]["pb"] * (2 if returns[1] else 1))
        spent[pool] -= back
        marks += [{"type": "heal", "text": f"+{back} {pool}"}] * (back > 0)
    return marks


def spend(scene, use: dict) -> list[dict]:
    """One use of it is gone, and what it did for the body of a player's character counts."""
    one, item = next((one for one in scene.living if one["id"] == use["on"]), None), scene.world.thing(use["item"])
    marks = [_leave(scene.world, item, item["data"]["uses"] - 1)]
    if one and (dose := item["data"]["treasure"].get("dose")):
        from . import scars, standing
        data, amount = one["data"], record(item)["amount"]
        if dose == "Gather attainment":
            if roll := standing.digest(one, marks, amount):
                marks.append({"type": "odds", "text": roll["text"]})
        elif dose == "Break through":
            data["draught"] = amount
            marks.append({"type": "got", "text": f"+{amount} on the next breakthrough"})
        elif dose == "Clear the dregs":
            data["pills"] = max(0, data.get("pills", 0) - 1)
            if mark := next((mark for mark in data.get("marks", []) if mark["from"] == "pill"), None):
                marks += scars.eases(one, mark)
    if one:
        marks += swallow(one, item, use["heals"])
    if one and item["name"] == "Clear-Mind Study Incense":
        one["data"]["incense"] = scene.world.now + 60
    return marks
