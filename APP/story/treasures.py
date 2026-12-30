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
from . import arts, book, manuals, mind, mortal

GRADES = ("Mortal", "Spiritual", "Saint", "Sovereign", "Imperial")
LUCK, FURTHER = 1 / 25, 1 / 5  # that something is a grade better than its like, wherever it is, and then still a grade better
KINDS = {"consumable": 4, "wondrous": 4, "weapon": 2, "strange": 2, "manual": 2}
WORLD = {"name": "Painted Map of Tianxia", "value_gt": 300, "text": "All the lands on one silk sheet, with the seas between them and the days that a ship needs. Along the edges the painter has written what is said to live there, and has crossed half of it out."}
OWNED = {False: 1 / 4}  # a mortal's keepsake
RARE = " It is of the {grade} grade: people here know such things from stories, and there are some who would kill for one."
STRAY = 1 / 5  # now and then a mortal has something of the sects, and a cultivator some old curio
LIES = 1 / 6  # a place nobody has been to before has one that nobody knows of
FOUND = {1: (0.1, 0), 2: (0.25, 1), 3: (0.5, 1)}  # an errand leads to one, and of which grade, by how dangerous it is
USED = """You read what a player says their character does, and which things the character has that can be used only once. Which one do they use here, and on whom: on "me", or on somebody who is there? Taking or swallowing a pill, burning, breaking, throwing, putting on somebody and giving to somebody who needs it now is use. Showing, giving to keep, selling, holding ready and asking about it is none. Answer with its name and theirs, or NOTHING.

""" + "\n\n".join(f"There: {there}\nThe things: {things}\nBefore: {before}\nWhat they do: {does}\nAnswer: {answer}" for there, things, before, does, answer in (
    ("Hu Lan", "Nine-Breath Recovery Pill", "The cut has opened again, and your sleeve is wet to the elbow.", "I take the pill and wait for my hands to stop shaking", "Nine-Breath Recovery Pill | me"),
    ("Hu Lan; Old Fei", "Nine-Breath Recovery Pill", "\"What have you got there?\" says Old Fei.", "I show him the Recovery Pill and ask what it is worth", "NOTHING"),
    ("Hu Lan; Old Fei", "Nine-Breath Recovery Pill", "Old Fei lies where the beam has left him. Hu Lan looks at you, and at your hands.", "I give the old man the pill. Breathe", "Nine-Breath Recovery Pill | Old Fei"),
    ("nobody", "Smoke-Step Escape Bead", "The boots stop outside the door.", "I crush the bead and run for the stair", "Smoke-Step Escape Bead | me"),
    ("Old Fei", "Smoke-Step Escape Bead", "Old Fei counts his coins a second time.", "I keep my thumb on the bead, ready", "NOTHING"),
    ("Old Fei; Hu Lan", "Water-Breathing Talisman", "The rope creaks. Hu Lan is already up to her knees in the well.", "I stick the talisman on her back before she goes under", "Water-Breathing Talisman | Hu Lan"),
    ("Old Fei; Hu Lan", "Water-Breathing Talisman", "\"And if I have to go down there again?\" says Hu Lan.", "I give her the talisman to keep", "NOTHING"),
    ("Hu Lan", "Smoke-Step Escape Bead; Moon-Dew Clarity Tea", "Hu Lan puts the kettle back on the coals.", "I pour myself a cup of the clarity tea and leave the bead with Hu Lan", "Moon-Dew Clarity Tea | me")))
SEARCHES = """Is the player actually searching for hidden belongings? Answer THE PLACE for going through a room or probing a hiding place. Give a person's name for searching their clothes or possessions. NO for passing through, looking for a way or seat, touching an object, using it or simply looking around.

""" + "\n\n".join(f"Lying there: {lie}\nWhat they do: {does}\nAnswer: {answer}" for lie, does, answer in (
    ("nobody", "I look under the floorboards", "THE PLACE"),
    ("nobody", "I look for a quiet corner to set down my kit", "NO"),
    ("nobody", "I go through his room while he sleeps", "THE PLACE"),
    ("Captain Ru (a gate captain); Ma Shi (a hired knife)", "I turn the captain over and go through his coat", "Captain Ru"),
    ("Captain Ru (a gate captain)", "I look at the captain and wait until he can speak", "NO"),
    ("Captain Ru (a gate captain)", "I let him live and walk away", "NO"),
    ("Deng (an old porter)", "I check whether he had anything on him worth dying for", "Deng"),
    ("Deng (an old porter)", "I run my hand along the wall behind the shelf", "THE PLACE"),
    ("Deng (an old porter)", "I close his eyes and say a few words over him", "NO"),
    ("Captain Ru (a gate captain); Ma Shi (a hired knife)", "I end it. Then I take whatever the woman with the knife has in her boots", "Ma Shi"),
    ("nobody", "I read the notice on the board", "NO"),
    ("Deng (an old porter)", "I look around for anything that has been left here", "THE PLACE")))
REST = re.compile(r" (?:of|for|that|who|you|with|without|on|in|from|off|to|the|nobody|everyone|heard|looking|fed|cut|signed|dated|broken in)\b.*", re.I)
WHOSE = """You read a passage of a story that is told to "you" and answer one question about a thing in it: does it pass into other hands? Say in a few words where it still is or where it is now, when the passage ends, and then who has it. That is NO if nothing has changed: as long as it is only touched, shown, offered, named or priced, as long as it lies where it lay, and if the passage is about another thing. It is NOBODY if it is left behind.

""" + "\n\n".join(f"The thing: {thing}\nWho has it so far: {has}\nBefore: {before}\nPassage: {passage}\nAnswer: {answer}" for thing, has, before, passage, answer in (
    ("Sect-Signal Lantern", "NOBODY", "I take the lantern off its hook", "The hook gives with a small complaint, and the lantern is heavier than it looks. Behind you the old man goes on snoring.", "now in your hand | YOU"),
    ("Sect-Signal Lantern", "Old Fei", "I ask what he wants for the lantern", "Old Fei turns the lantern so that the light runs up his sleeve. \"For this? More than you have,\" he says.", "still in Old Fei's hands | NO"),
    ("Hidden-Sheath Jian", "NOBODY", "I look under the boards", "Under the third board, in oiled cloth, lies a sword: the Hidden-Sheath Jian. Nobody has touched it for years.", "still under the board | NO"),
    ("Hidden-Sheath Jian", "NOBODY", "I leave it where it is", "Deng has seen it too. He is on his knees before you can speak, and when he stands up the jian is under his arm.", "now under Deng's arm | Deng"),
    ("Hidden-Sheath Jian", "Deng", "I tell him to listen", "Something scrapes along the outside of the door. Deng's hand goes to the jian, and he looks at you.", "still at Deng's side | NO"),
    ("Hidden-Sheath Jian", "Deng", "I slide it out from under his arm", "Deng turns over and goes on breathing. The jian is colder than the room, and it pulls to the left. Nobody has moved.", "now in your hand while Deng sleeps | YOU"),
    ("Horn Comb of the Second Wife", "Widow Tan", "I ask what she has and what it costs", "Widow Tan goes along the row with one finger. \"The lamp, two silver. Horn Comb of the Second Wife, nine copper.\" By the door the porter puts down his load. \"What does this one want?\" he says.", "still for sale in Widow Tan's row | NO"),
    ("Horn Comb of the Second Wife", "YOU", "I ask her what she would give me for the comb", "Widow Tan holds it to the light, turns it over and lays it down between you. \"Four copper,\" she says. \"Three, if you go on looking at me like that.\"", "still yours and not sold | NO"),
    ("Horn Comb of the Second Wife", "YOU", "I sell her the comb for the four copper", "Four coins go down on the wood, one after another, and the comb goes into the row beside the lamp. The porter has come closer. \"That comb,\" he says to you. \"I saw it first. Half of what she paid is mine.\"", "now sold and in Widow Tan's row | Widow Tan"),
    ("Sect-Signal Lantern", "YOU", "I set it down by the gate and run", "Behind you the lantern burns on beside the gate, small, and then smaller. The boatman has already cast off.", "now by the gate without you | NOBODY"),
    ("Folded-Sleeve Satchel", "Hu Lan", "I hold out my hand for the satchel", "Hu Lan looks at your hand. Then she passes the satchel over your head to Old Fei. \"He carried me when I was sick,\" she says.", "now given to Old Fei | Old Fei"),
    ("Folded-Sleeve Satchel", "YOU", "I give the satchel to Old Fei and tell him to keep it", "For a while Old Fei says nothing. His thumb goes back and forth over the buckle. Hu Lan stares at the place on your shoulder where the strap was.", "now given to Old Fei | Old Fei"),
    ("Folded-Sleeve Satchel", "Hu Lan", "I pay her what she asks", "Hu Lan counts twice. Then she pushes the satchel across the table with one finger and looks at something else.", "now in front of you and paid for | YOU")))
HEALS = re.compile(r"regains? `?(\d+d\d+(?: \+ \d+)?)`? Hit Points")
RETURNS = re.compile(r"Regain expended CP, Stamina, or Resonance equal to (twice )?your Proficiency Bonus")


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
    return strange()[asked["item_name"]] if asked["kind"] == "strange" else owner_items.make_item(asked)["record"]


def the(name: str) -> str:
    """What it is called in the middle of a sentence. Some have an article of their own."""
    return name if name.startswith(("The ", "A ", "An ")) else f"the {name}"


def record(item: dict) -> dict:
    return _record(json.dumps(item["data"]["treasure"]))


def text(item: dict) -> str:
    """Everything that it does, in the Bible's words."""
    if item["data"]["treasure"]["kind"] == "manual":
        return item["about"]
    has = record(item)
    if "grade" not in has:
        return has["text"]
    if "chassis" not in has:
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
    if "chassis" not in has:
        return arts.short(arts.plain(has["text"]), has["name"]) + rare
    if "enhancements" in has:
        return f"Armour of {has['material']['name']}. " + " ".join(row["text"] for row in has["enhancements"]) + rare
    return f"A weapon, made of {has['material']['name']}. " + " ".join(arts.short(arts.plain(one["text"]), one["name"]) for one in has["enchantments"]) + rare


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
    plan = treasure_catalog.treasure_plan(draft["level"], choices["background"][0], choices["path"][0])
    for slot, kind, extra in (("weapon", "weapon", "enchantment"), ("armor", "armour", "enhancement")):
        key = f"treasure_{slot}"
        if chassis := choices.pop(key, []):
            spec = {"kind": kind, "grade": plan[f"{slot}_grade"], "chassis_id": chassis[0], "material_id": choices.pop(key + "_material")[0],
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
        every = list(strange()) if kind == "strange" else [row["name"] for row in owner_items.catalog()["consumables" if kind == "consumable" else kind] if row["grade"] == grade]
        every = sorted(every, key=lambda name: dice.expovariate(strange()[name]["value_gt"] ** -0.5)) if kind == "strange" else dice.sample(every, len(every))  # what is worth more is met with less
        spec = {"kind": kind, "item_name": next((name for name in every if name not in taken), every[0])}  # the same one for the same dice, whatever else has been found since
    return made(spec, min(_record(json.dumps(spec))["batch_quantity"], dice.randint(1, 3)) if kind == "consumable" else 0)


def price(item: dict) -> int:
    """In copper cash, for as much of it as there is."""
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


def told(items: list[dict]) -> str:
    """For the game master: what they are called, and what they do."""
    text = " ".join(f"{label(item)}: {item['about']}" for item in items)
    if any(item["data"].get("treasure", {}).get("kind") == "slip" for item in items):
        text += " The claims about jade may be wrong. Do not hint at what is inside."
    return text


def among(items: list[dict]) -> list[dict]:
    return [item for item in items if "treasure" in item["data"]]


def unknown(scene, items: list[dict]) -> list[dict]:
    """Those that the character has never heard of."""
    known = {row["thing"] for row in scene.world.rows("SELECT thing FROM knows WHERE who=?", scene.actor["id"])}
    return [item for item in items if item["id"] not in known]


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
        return f"({scene.actor['name']} searches {where} and finds it all. They can take any of it without a roll. Name what they take. {told(items)})"
    if where == "NO" or not (here := hidden(holder)):
        return ""
    return f"({scene.actor['name']} searches{f' {where}' * bool(one)} and finds it, and there is nothing to roll for. Show where it was and what it looks like up close, and call it by its name. {told(here[:1])})"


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
    if one and item["name"] == "Nine-Revolution Restoration Pill":
        if one["data"].get("restored"):
            return marks
        one["data"]["restored"] = True
    if one and use["heals"]:
        mortal.heal(one, use["heals"])
        marks.append({"type": "heal", "text": f"{one['name']} recovers {use['heals']}: {mortal.hp(one)} of {one['body']['hp']} HP"})
    if one and item["name"] == "Imperial Feast of Returning Spring":
        one["data"]["feast"] = True
    if one and item["name"] == "Clear-Mind Study Incense":
        one["data"]["incense"] = scene.world.now + 60
    if one and (returns := RETURNS.search(text(item))) and (spent := one["data"].get("spent")):
        key = "elixir" if returns[1] else "returned"
        if one["data"].get(key):
            return marks
        one["data"][key] = True
        pool = max(spent, key=spent.get)
        back = min(spent[pool], one["body"]["pb"] * (2 if returns[1] else 1))
        spent[pool] -= back
        marks += [{"type": "heal", "text": f"+{back} {pool}"}] * (back > 0)
    return marks


def passed(scene, passage: str, ask, counted) -> list[dict]:
    """A treasure that comes up in a passage may be in other hands when it ends. If the records name them, the question is only whether that is so.
    What an errand leads to is asked about by whatever name: "the rolled road" is a yard of old road too.
    A pill or charm that has just been used comes up because of that, and what is left of it is counted already."""
    marks: list[dict] = []
    before = scene.before()[1]
    around = scene.hands()
    called = lambda one: ["NOBODY"] if one["kind"] == "place" else ["YOU"] if one["id"] == scene.actor["id"] else [one["name"], one["name"].split()[-1]]
    near = [item for item in among([item for where in around for item in scene.items(where["id"])]) if not counted(item)]
    hidden = {item["id"] for item in unknown(scene, near)}
    for item in near:
        if item["id"] in scene.moved or item["id"] == scene.sought or item["id"] not in hidden | scene.given and spoken(item, passage):
            has = scene.world.thing(item["holder"])
            hands = {name: one for one in ([has, scene.moved[item["id"]]] if item["id"] in scene.moved else around) for name in called(one)}  # it may come back to whoever had it
            who = ask(WHOSE, f"The thing: {item['name']}\nWho has it so far: {called(has)[0]}\nBefore: {before}\nPassage: {passage}\nAnswer:",
                      "root ::= (\"still \" | \"now \") [^|\\n.,:;?()—]+ \" | \" (" + " | ".join(json.dumps(name, ensure_ascii=False) for name in ("NO", *hands)) + ")").rpartition(" | ")[2]
            if who in hands and hands[who]["id"] != has["id"]:  # a game master who is not held to the shape may name somebody else
                with scene.world.saving():
                    scene.hand(marks, item, hands[who])
    return marks
