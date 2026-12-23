"""Treasures: the Bible's own weapons, wonders and pills, lying about in the world.

A treasure is a thing like any other, so it can be found, bought, given away, stolen, or buried for the next life. Its ``treasure``
says which of the Bible's it is, and what it does stands there alone. Whoever holds it has it on their sheet, and with it in a fight.
What is used up has a number of ``uses``, and the game counts them.
"""
from __future__ import annotations

from functools import lru_cache
import json
import random
import re

from factory_authoring import owner_items
from . import arts, mortal

SAINT = 5  # the level from which on what is found is of the second grade
KINDS = {"consumable": 4, "wondrous": 4, "weapon": 2}
OWNED = {True: 1 / 3, False: 1 / 15}  # whether somebody new has one: with qi, and without
LIES = 1 / 6  # a place nobody has been to before has one that nobody knows of
FOUND = {1: 0.1, 2: 0.25, 3: 0.5}  # an errand leads to one, by how dangerous it is
YES = 'root ::= "YES" | "NO"'
USED = """You read what a player says their character does and answer one question about something that can be used only once: is it used in this, YES or NO?

""" + "\n\n".join(f"The thing: {thing}\nWhat they do: {does}\nAnswer: {answer}" for thing, does, answer in (
    ("Nine-Breath Recovery Pill", "I swallow the Nine-Breath Recovery Pill and wait for my hands to stop shaking", "YES"),
    ("Nine-Breath Recovery Pill", "I show him the Recovery Pill and ask what it is worth", "NO"),
    ("Smoke-Step Escape Bead", "I crush the bead and run for the stair", "YES"),
    ("Smoke-Step Escape Bead", "I keep my thumb on the bead, ready", "NO"),
    ("Water-Breathing Talisman", "I stick the talisman on Hu Lan's back before she goes under", "YES"),
    ("Water-Breathing Talisman", "I give Hu Lan the talisman to keep", "NO"),
    ("Moon-Dew Clarity Tea", "I pour us both a cup of the clarity tea", "YES")))
SEARCHES = """You read what a player says their character does and answer one question: do they search the place they are in, or look into, under or behind something there, YES or NO?

""" + "\n\n".join(f"What they do: {does}\nAnswer: {answer}" for does, answer in (
    ("I look under the floorboards", "YES"),
    ("I ask Hu Lan what she is looking for", "NO"),
    ("I go through his things while he sleeps", "YES"),
    ("I look at the clerk and wait", "NO"),
    ("I run my hand along the wall behind the shelf", "YES"),
    ("I read the notice on the board", "NO"),
    ("I look around for anything that has been left here", "YES")))
WHOSE = """You read a passage of a story that is told to "you" and answer one question about a thing in it: who has it when the passage ends? Whoever has it so far keeps it while they only touch, show, offer or name it, and until somebody else has it in their hands. If the passage is about another thing, nothing changes. NOBODY means that it lies there.

""" + "\n\n".join(f"The thing: {thing}\nWho has it so far: {has}\nBefore: {before}\nPassage: {passage}\nAnswer: {answer}" for thing, has, before, passage, answer in (
    ("Sect-Signal Lantern", "NOBODY", "I take the lantern off its hook", "The hook gives with a small complaint, and the lantern is heavier than it looks. Behind you the old man goes on snoring.", "YOU"),
    ("Sect-Signal Lantern", "Old Fei", "I ask what he wants for the lantern", "Old Fei turns the lantern so that the light runs up his sleeve. \"For this? More than you have,\" he says.", "Old Fei"),
    ("Hidden-Sheath Jian", "NOBODY", "I look under the boards", "Under the third board, in oiled cloth, lies a sword: the Hidden-Sheath Jian. Nobody has touched it for years.", "NOBODY"),
    ("Hidden-Sheath Jian", "NOBODY", "I leave it where it is", "Deng has seen it too. He is on his knees before you can speak, and when he stands up the jian is under his arm.", "Deng"),
    ("Hidden-Sheath Jian", "Deng", "I tell him to listen", "Something scrapes along the outside of the door. Deng's hand goes to the jian, and he looks at you.", "Deng"),
    ("Hidden-Sheath Jian", "Deng", "I slide it out from under his arm", "Deng turns over and goes on breathing. The jian is colder than the room, and it pulls to the left. Nobody has moved.", "YOU"),
    ("Folded-Sleeve Satchel", "Hu Lan", "I pay her what she asks", "Hu Lan counts twice. Then she pushes the satchel across the table with one finger and looks at something else.", "YOU")))
HEALS = re.compile(r"regains? `?(\d+d\d+(?: \+ \d+)?)`? Hit Points")
RETURNS = re.compile(r"Regain expended CP, Stamina, or Resonance equal to (twice )?your Proficiency Bonus")


@lru_cache(maxsize=None)
def _record(spec: str) -> dict:
    return owner_items.make_item(json.loads(spec))["record"]


def record(item: dict) -> dict:
    return _record(json.dumps(item["data"]["treasure"]))


def text(item: dict) -> str:
    """Everything that it does, in the Bible's words."""
    has = record(item)
    if "chassis" not in has:
        return arts.plain(has["text"])
    parts = [has["material"]["property_text"], *(f"{one['name']}. {one['text']}" for one in has["enchantments"])]
    return arts.plain("\n".join([f"+{has['refinement_bonus']} to hit and to damage, {has['chassis']['damage']}. {has['chassis']['properties']}.", *parts]))


def _english(weapon: dict) -> str:
    """The Bible calls a sabre a Dao, which is something else in this story: Hidden-Sheath Dao +1 is a Hidden-Sheath Saber."""
    own, kind = re.match(r"(.+?) \((.+?)(?: / .+)?\)", weapon["chassis"]["name"]).groups()
    return weapon["name"].removesuffix(f"{own} +{weapon['refinement_bonus']}") + kind


def noun(item: dict) -> str:
    """What people call it for short: the lantern."""
    return item["name"].partition(" of ")[0].split()[-1].lower()


def spoken(item: dict, words: str) -> bool:
    """Do these words name it, as one or as several?"""
    return bool(re.search(rf"\b{re.escape(noun(item).removesuffix('s'))}s?\b", words.lower()))


def _about(spec: dict) -> str:
    """What it is and does, in a sentence or two, for the game master."""
    has = _record(json.dumps(spec))
    if "chassis" not in has:
        return arts.short(arts.plain(has["text"]), has["name"])
    return f"A weapon, made of {has['material']['name']}. " + " ".join(arts.short(arts.plain(one["text"]), one["name"]) for one in has["enchantments"])


def there(world) -> set[str]:
    """What the world has already. Of a wonder or a weapon there is only one."""
    return {row["name"] for row in world.rows("SELECT name FROM thing WHERE kind='item'")}


def draw(dice: random.Random, level: int, kind: str = "", taken=()) -> dict:
    """Any one of them: what it is called, what it is, its price in gold taels, and how much of it."""
    grade, kind = "Saint" if level >= SAINT else "Spiritual", kind or dice.choices(list(KINDS), KINDS.values())[0]
    if kind == "weapon":
        weapon = dice.choice(owner_items.catalog()["weapon"]["chassis"])["item_id"]
        stuff = dice.choice([row for row in owner_items.weapon_choices(weapon, grade, None, [])["materials"] if row["grade"] in ("Mortal", grade)])["material_id"]
        spec = {"kind": kind, "chassis_id": weapon, "grade": grade, "material_id": stuff,
                "enchantment_ids": [dice.choice(owner_items.weapon_choices(weapon, grade, stuff, [])["enchantments"])["enchantment_id"]]}
        spec["name"] = _english(_record(json.dumps(spec)))
    else:
        every = [row["name"] for row in owner_items.catalog()["consumables" if kind == "consumable" else kind] if row["grade"] == grade]
        spec = {"kind": kind, "item_name": dice.choice([name for name in every if kind == "consumable" or name not in taken] or every)}
    has = _record(json.dumps(spec))
    return {"name": has["name"], "about": _about(spec), "worth": has["value_gt"] if "value_gt" in has else has["batch_price_gt"] // has["batch_quantity"],
            "data": {"treasure": spec, **({"uses": min(has["batch_quantity"], dice.randint(1, 3))} if kind == "consumable" else {})}}


def price(item: dict) -> int:
    """In gold taels, for as much of it as there is."""
    has = record(item)
    return has["value_gt"] if "value_gt" in has else has["batch_price_gt"] // has["batch_quantity"] * item["data"]["uses"]


def lay(world, one: dict, holder: int, region: str) -> int:
    """Put this one into the world, in somebody's hands or in a place."""
    return world.add("item", one["name"], one["about"], holder=holder, region=region, data=one["data"])


def perhaps(world, chance: float, level: int, holder: int, region: str) -> int | None:
    """Somebody new, or a new place, may have one."""
    return lay(world, draw(mortal.chance, level, taken=there(world)), holder, region) if mortal.chance.random() < chance else None


def label(item: dict) -> str:
    return item["name"] + (f" ({item['data']['uses']} left)" if "uses" in item["data"] else "")


def told(items: list[dict]) -> str:
    """For the game master: what they are called, and what they do."""
    return " ".join(f"{label(item)}: {item['about']}" for item in items)


def among(items: list[dict]) -> list[dict]:
    return [item for item in items if "treasure" in item["data"]]


def unknown(scene, items: list[dict]) -> list[dict]:
    """Those that the character has never heard of."""
    known = {row["thing"] for row in scene.world.rows("SELECT thing FROM knows WHERE who=?", scene.actor["id"])}
    return [item for item in items if item["id"] not in known]


def found(scene, words: str, ask) -> str:
    """What the character's search brings to light, where something is hidden."""
    if not (here := unknown(scene, among(scene.items(scene.place["id"])))) or ask(SEARCHES, f"What they do: {words}\nAnswer:", YES) != "YES":
        return ""
    return f"({scene.actor['name']} searches and finds it, and there is nothing to roll for. Show where it was and what it looks like up close, and call it by its name. {told(here[:1])})"


# Using them

def called(scene, words: str, ask) -> tuple[str, dict | None]:
    """A treasure in the character's hands that the player's words name: what the game master is told of it, and what it leaves behind if some of it is used up."""
    one, said = scene.actor, set(re.findall(r"\w+", words.lower()))
    if not (mine := [item for item in among(scene.items(one["id"])) if spoken(item, words)]):
        return "", None
    item = max(mine, key=lambda item: len(said & set(re.findall(r"\w+", item["name"].lower()))))
    says = text(item)
    if "uses" not in item["data"] or ask(USED, f"The thing: {item['name']}\nWhat they do: {words}\nAnswer:", YES) != "YES":
        return f"({one['name']} has the {item['name']}. What it does, and no more: {says})", None
    use = {"item": item["id"], "heals": 0, "returns": 0}
    if heals := HEALS.search(says):
        use["heals"] = mortal.roll(heals[1].replace(" ", ""))[0]
    if returns := RETURNS.search(says):
        use["returns"] = min(one["data"].get("spent", 0), one["body"]["pb"] * (2 if returns[1] else 1))
    left = item["data"]["uses"] - 1
    came = f" It gives back {use['heals']} hit points." * bool(use["heals"])
    return f"({one['name']} uses the {item['name']} now, and has {left or 'none'} left. It works, and there is nothing to roll for.{came} What it does, and no more: {says})", use


def spend(scene, use: dict) -> list[dict]:
    """One use of it is gone, and what it did for the body counts."""
    world, one, item = scene.world, scene.actor, scene.world.thing(use["item"])
    left = item["data"]["uses"] - 1
    world.change(item["id"], "" if left else "Used up", data={**item["data"], "uses": left}, state="" if left else "gone")
    marks = [{"type": "gone", "text": f"{item['name']}: {f'{left} left' if left else 'used up'}"}]
    if use["heals"]:
        mortal.heal(one, use["heals"])
        marks.append({"type": "heal", "text": f"{one['name']} recovers {use['heals']}: {mortal.hp(one)} of {one['body']['hp']} HP"})
    if use["returns"]:
        one["data"]["spent"] -= use["returns"]
        marks.append({"type": "heal", "text": f"+{use['returns']} {one['body']['pool']}"})
    return marks


def passed(scene, passage: str, ask) -> list[dict]:
    """A treasure that comes up in a passage may be in other hands when it ends, also if no record says so. What the party has, it keeps, unless a record says otherwise."""
    marks: list[dict] = []
    around = [*(one for one in scene.living if one["id"] != scene.actor["id"]), *scene.people()]
    before = next((line["text"] for line in reversed(scene.lines) if line["kind"] == "you"), "")
    near = among([item for where in (scene.place, *scene.people()) for item in scene.items(where["id"])])
    hidden = {item["id"] for item in unknown(scene, near)}
    for item in near:
        if item["id"] not in hidden and spoken(item, passage):
            has = "NOBODY" if item["holder"] == scene.place["id"] else scene.world.thing(item["holder"])["name"]
            who = ask(WHOSE, f"The thing: {item['name']}\nWho has it so far: {has}\nBefore: {before}\nPassage: {passage}\nAnswer:",
                      "root ::= " + " | ".join(json.dumps(name, ensure_ascii=False) for name in ("YOU", "NOBODY", *(one["name"] for one in around))))
            if who not in ("NOBODY", has):
                with scene.world.saving():
                    scene.on_item(marks, item["name"], "", who)
    return marks
