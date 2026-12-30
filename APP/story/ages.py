"""What has survived in the ground, and who can read it."""
from functools import lru_cache
from random import Random
import re

from . import atlas, country, mortal, roads, tongues

SECRET = "For you alone, until they learn to read it: {name}. {meaning} Who can teach them: {teacher}"
LESSON = "{name}. {who} {wanted} People say: {told} What the signs mean: {signs} The trail ends at {last}."


@lru_cache(None)
def every(land):
    out = {}
    for name, line, *rows in country.blocks(land, "ages"):
        key, start, end, path = line.split(" | ")
        age = dict(name=name, key=key, start=int(start), end=int(end), path=path, signs=[], below={})
        for row in rows:
            if row.startswith("- "):
                fields = row[2:].split(" | ")
                if len(fields) == 2:
                    age["signs"].append(fields)
                else:
                    levels, under, see, danger, find = fields
                    age["below"][under] = (list(map(int, levels.split())), see, danger, find)
            elif ": " in row:
                field, text = row.split(": ", 1)
                age["rule" if field == "Key" else field.lower()] = text
        out[key] = age
    return out


def layers(seed, site):
    ages, out = every(site["land"]), []
    dice = Random(f"{seed} {site['land']} {site['ground']} {site['site']}")
    for under in site["under"]:
        possible = [age for age in ages.values() if under in age["below"] and all(one["key"] != age["key"] for one in out)]
        if possible:
            age = dice.choice(possible)
            sign = dice.randrange(len(age["signs"]))
            levels, *_ = age["below"][under]
            out.append(dict(key=age["key"], name=age["name"], under=under, level=dice.randint(*levels), sign=sign, see=age["signs"][sign][0]))
    return out


def discovery(hero, land, key):
    """A trace, a lesson and the leads found at a site belong to the same age."""
    return hero["data"].setdefault("stones", {}).setdefault(land, {}).setdefault(key, {})


def known(hero, land, key):
    return hero["data"].get("stones", {}).get(land, {}).get(key, {}).get("read", False)


def trace(hero, land, key, title, gate):
    """One way to a vast place can be known before the whole age is understood."""
    ways = discovery(hero, land, key).setdefault("trails", {}).setdefault(title, [])
    if gate not in ways:
        ways.append(gate)


def lesson(hero, land, age):
    discovery(hero, land, age["key"])["read"] = True
    return LESSON.format(**(age | {"signs": " ".join(f"{see} {sense}" for see, sense in age["signs"])}))


def study(scene, words):
    """A question at the library can name an age, describe its sign or ask for local history."""
    land, hero = scene.land["key"], scene.actor
    ages = list(every(land).values())
    low = words.lower()
    match = next((age for age in ages if age["name"].lower() in low or any(see.lower().rstrip(".") in low for see, _ in age["signs"])), None)
    if not match and re.search(r"\b(history|old stones|past of|old ages|ruins)\b", low):
        seen = hero["data"].get("stones", {}).get(land, {})
        match = next((age for age in sorted(ages, key=lambda a: a["key"] not in seen) if not known(hero, land, age["key"])), None)
    return lesson(hero, land, match) if match else ""


def observe(scene, marks, one):
    land = one["land"]
    for hero in scene.living:
        for layer in one["ages"]:
            age, sign = every(land)[layer["key"]], str(layer["sign"])
            seen = discovery(hero, land, age["key"])
            places = seen.setdefault(sign, [])
            if one["site"] in places:
                continue
            places.append(one["site"])
            if not seen.get("read") and len(places) >= (1 if tongues.known(hero).get(mortal.region(land)["script"], 0) >= 60 else 3):
                skill = max(("History", "Investigation"), key=lambda name: mortal.able(hero, name)[2])
                roll = mortal.staked(mortal.check(hero, skill, 10 + min(10, age["start"] // 500)), "to read the old stones")
                marks.append({"type": "done", "text": f"{hero['name']}: {roll['text']}"})
                if roll["passed"]:
                    lesson(hero, land, age)


def journal(hero):
    out = []
    for land, entries in hero["data"].get("stones", {}).items():
        for key, seen in entries.items():
            age, read = every(land)[key], seen.get("read")
            signs = [f"{see} {meaning}" if read else see for n, (see, meaning) in enumerate(age["signs"]) if read or str(n) in seen]
            if trails := [age["last"]] * bool(read) + [title for title in seen.get("trails", ()) if not read or title != age["last"]]:
                signs.append("The trail leads to " + " and ".join(trails) + ".")
            out.append(dict(name=age["name"] if read else "Unknown builders", land=mortal.region(land)["name"], about=" ".join(signs)))
    return out


def teacher(one, age):
    words = lambda text: set(re.findall(r"[a-z]{4,}", text.lower())) - {"their", "where", "here", "they", "that", "with", "from", "have", "still", "people", "those", "what", "them", "know", "when", "into"}
    return one["souls"] and words(age["teacher"]) & words(f"{one['kind']} {one['lives']} {one['looks']}")


def page(scene, one):
    out = []
    for layer in one["ages"]:
        age = every(one["land"])[layer["key"]]
        see, meaning = age["signs"][layer["sign"]]
        read = known(scene.actor, one["land"], layer["key"])
        out.append(f"{see} " + (f"{scene.actor['name']} recognises {age['name']}. {meaning} These signs lead to {age['last']}." if read else SECRET.format(**age, meaning=meaning)))
    script = mortal.region(one["land"])["script"]
    if out and scene.actor["data"]["region"] != one["land"] and tongues.known(scene.actor).get(script, 0) >= 60:
        out.append(f"They can read {script}. One sign here: {Random(str(one['site'])).choice(tongues.pages()[script]['Words'])}.")
    return " ".join(out)


def ways(scene, one):
    land = one["land"]
    found = atlas.found(scene)
    out = {}
    for n, layer in enumerate(one["ages"]):
        age = every(land)[layer["key"]]
        title = f"The {layer['under']} under {one['title']}"
        read = known(scene.actor, land, layer["key"])
        if not read and teacher(one, age):
            out[f"teach {n}"] = "Ask a local about the mark"
        if title not in found or "shut" not in found[title] and not scene.world.one("SELECT 1 FROM knows WHERE who=? AND thing=?", scene.actor["id"], found[title]["mouth"]):
            out[f"search {n}"] = "Follow the mark" if read else f"Search around {('the ' + ('first', 'second', 'third')[n] + ' of these') if len(one['ages']) > 1 else 'this'} for {roads.WATCH} hours"
    return out


def find(scene, marks, one, choice):
    action, n = choice.split()
    layer, land = one["ages"][int(n)], one["land"]
    age = every(land)[layer["key"]]
    if action == "teach":
        scene.on_time(marks, "2 hours")
        return f"{age['teacher']} {lesson(scene.actor, land, age)}"
    read = known(scene.actor, land, layer["key"])
    scene.on_time(marks, "1 hour" if read else f"{roads.WATCH} hours")
    title = f"The {layer['under']} under {one['title']}"
    world = scene.world
    if title not in atlas.found(scene):
        _, see, danger, find = age["below"][layer["under"]]
        road = dict(title=title, land=land, at=one["at"], by=f"down through the {layer['under']}", about=see, lines=[danger], level=layer["level"],
                    keeper=f"Keeper of {one['title']} | Watches the way down. | {age['true']}", teaches=find, rule=age["rule"], whose=age["who"])
        place = roads.there(world, land, road)
        world.set("found", world.setting("found", {}) | {title: road | {"mouth": place["id"]}})
    road = atlas.found(scene)[title]
    world.learns(scene.ids, road["mouth"])
    for hero in scene.living:
        trace(hero, land, age["key"], age["last"], layer["sign"] % 3)
    return f"They have found {title}. {road['about']} A mark points the way to {age['last']}. They are still outside. " + ("It has been stripped already." if "shut" in road else "Show the way down. Stop at the entrance.")
