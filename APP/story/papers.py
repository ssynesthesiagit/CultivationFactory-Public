"""Loose papers, their readers and the places their words lead to."""
from collections import Counter
from functools import cache, lru_cache
from random import Random
import re

from . import atlas, families, insight, lessons, libraries, manuals, mortal, purse, treasures
from .world import DAY, named

HERE = manuals.HERE

JUDGE = """Which one of these things does the player actually do? NO if none. Answer the verb and number shown.
READ reads it, CLOSE examines its making or small details, COPY transcribes it, SELL sells it, GIVE hands it to the named person, LOSE discards it.
For GIVE, match the recipient the player specifies. If a named recipient isn't listed, answer NO.
Use the last passage to resolve pronouns, never to substitute another person.
END only for doing what the description asks in substance, never for speculation or mentioning it."""
SPOTS = dict(library="librar|shel[fv]", stall="stall|market|counter", inn=r"\binn\b|lodging", house="house|kitchen",
             office="office|clerk|registry", temple="temple|shrine", grave="grave|tomb", body=r"corpse|\bbody\b|the dead",
             wreck="wreck|flotsam", wall="wall|posters?|notice")
WEEK = 7 * DAY


@cache
def every():
    sheets = {}
    for path in sorted((HERE / "papers").glob("*.md")):
        head, *pieces = re.split("^## ", path.read_text(), flags=re.M)
        story = dict(line.split(": ", 1) for line in head.splitlines()[1:] if line)
        story["Ends"] = story["Ends"].split(" | ", 3)
        for piece in pieces:
            top, text = piece.split("Text:\n", 1)
            title, lies, looks = top.strip().splitlines()
            name, kind = title.split(" | ")
            where, spot = lies.removeprefix("Lies: ").split(" | ")
            land, town = where.split(", ", 1)
            body, _, close = text.rstrip("\n").partition("\nClose: ")
            sheets[name] = dict(name=name, kind=kind, land=land, town=town, spot=spot, looks=looks.removeprefix("Looks: "),
                                text=body.rstrip("\n"), close=close, story=story, key=path.stem)
    return sheets


@lru_cache(32)
def homes(seed, land):
    return {name: Random(f"{seed} {name}").choice(list(atlas.towns(land))) if p["town"] in ("any town", "road") else p["town"]
            for name, p in every().items() if p["land"] == land}


def sheet(name, place):
    p = every()[name]
    return dict(name=name, place=place, about=p["text"], looks=p["looks"])


def view(one):
    return [sheet(name, place) for name, place in one["data"].get("read_papers", {}).items()]


def first(p):
    return f"{p['name']}. {p['looks']} Quote only its own words: {p['text']}"


def find(scene, kind, words):
    world, data, land = scene.world, scene.party["data"], scene.land["key"]
    road = kind in ("walk", "travel", "roam")
    town, outside = lessons.town(scene), scene.out
    visit = [land, town, world.now // WEEK]
    if data.get("looked_for_paper") == visit or world.now - data.get("read_at", -WEEK) < WEEK:
        return ""
    taken = world.setting("loose papers", {})
    here = {"search": "body", "buy": "stall", "library": "library", "sleep": "inn"}.get(kind)
    spots = {spot for spot, pattern in SPOTS.items() if re.search(pattern, scene.place["name"] + " " + words, re.I)}
    spots.add(here)
    if libraries.here(scene):
        spots.add("library")
    if road or kind == "visit":
        spots.add("wall")
    pool = []
    for name, home in homes(world.seed, land).items():
        p = every()[name]
        if name in taken:
            continue
        if p["town"] == "road":
            if (road and home in (town, scene.departed)) or (outside and home == town):
                pool.append(name)
        elif not outside and home == town and p["spot"] in spots:
            pool.append(name)
    if not pool:
        return ""
    data["looked_for_paper"] = visit
    dice = Random(f"{world.seed} {visit}")
    if dice.randrange(3):
        return ""
    scene.paper = dice.choice(pool)
    p = every()[scene.paper]
    kept = "stays on the wall" if p["spot"] == "wall" else "is taken along"
    return f"(Among the things here ({p['spot']}) this is read and {kept}. Give it one sentence in passing. Its words appear separately. {first(p)})"


def read(scene, marks, name):
    place = scene.actor["data"].setdefault("read_papers", {}).setdefault(name, scene.place["name"])
    marks.append(dict(type="paper", who=scene.actor["id"], text=name, paper=sheet(name, place)))


def take(scene, name, copy=False):
    p, world, who = every()[name], scene.world, scene.actor["id"]
    item = world.add("item", ("Copy of " if copy else "") + name, p["looks"], holder=who, region=scene.land["key"], data=dict(paper=name))
    world.learns([who], item)


def found(scene):
    if name := getattr(scene, "paper", ""):
        scene.party["data"]["read_at"] = scene.world.now
        scene.world.set("loose papers", scene.world.setting("loose papers", {}) | {name: scene.place["id"]})
        if every()[name]["spot"] != "wall":
            take(scene, name)
        read(scene, scene.marks, name)
        del scene.paper


def posted(scene):
    return [name for name, at in scene.world.setting("loose papers", {}).items()
            if at == scene.place["id"] and every()[name]["spot"] == "wall"]


def matters(scene, words):
    said = lessons._nouns(words)
    for name in reversed(scene.actor["data"].get("read_papers", {})):
        p = every()[name]
        if name.lower() in words.lower() or len(said & lessons._nouns(p["text"])) >= 2:
            return "Secret: Let them reason about this without volunteering the answer. " + p["story"]["True"] + "\n"
    return ""


def meant(scene, words, ask):
    world, one, cases, lines = scene.world, scene.actor, {}, []
    said = lessons._nouns(words)

    def offer(verbs, value, desc):
        for verb in verbs:
            cases[f"{verb} {len(lines)}"] = value
        lines.append(f"{' or '.join(verbs)} {len(lines)}: {desc}")

    read = one["data"].get("read_papers", {})
    counts = Counter(every()[name]["key"] for name in read)
    ended = world.setting("paper ends", [])
    for key, count in counts.items():
        if count >= 2 and key not in ended:
            p = next(p for p in every().values() if p["key"] == key)
            at, how, *_ = p["story"]["Ends"]
            if said & lessons._nouns(how) and at == f"{scene.land['key']}, {families.town(scene)}":
                offer(["END"], (p, None, None), how)
    held = [(i["data"]["paper"], i) for i in scene.items(one["id"]) if "paper" in i["data"]]
    walls = [(name, None) for name in posted(scene)]
    about = re.search(r"paper|notice|sheet|letter|slip|copy|closely|handwriting|to the light|read it|give it|sell it|drop it|inspect it", words, re.I)
    for name, item in held + walls:
        p = every()[name]
        if not about and not said & lessons._nouns(name + " " + p["kind"] + " " + p["looks"]):
            continue
        desc = (item["name"] if item else name + " on the wall") + " " + p["looks"]
        verbs = ["READ", "COPY"] + ["CLOSE"] * bool(p["close"]) + ["SELL", "LOSE"] * bool(item)
        offer(verbs, (p, item, None), desc)
        if item and re.search("give|hand|pass|offer|show|leave", words, re.I):
            for other in [*scene.people(), *scene.living]:
                if other != one and named(other["name"], words + " " + scene.last):
                    offer(["GIVE"], (p, item, other), desc + " to " + other["name"])
    if cases:
        shape = "root ::= " + " | ".join(f'"{key}"' for key in ["NO", *cases])
        reply = ask(JUDGE, "\n".join([*lines, "Last: " + scene.last, "Player: " + words, "Answer:"]), shape)
        if (m := re.match(r"[A-Z]+ \d+\b", reply)) and m[0] in cases:
            return "paper", (m[0].split()[0], *cases[m[0]])


def finish(scene, marks, p):
    world, one, land = scene.world, scene.actor, scene.land["key"]
    _, _, text, gift = p["story"]["Ends"]
    world.set("paper ends", [*world.setting("paper ends", []), p["key"]])
    kind, _, what = gift.partition(" ")
    if kind == "coin":
        scene.on_coin(marks, one["name"], f"+{what} CC", "found")
    elif kind == "thought":
        marks += insight.keeps(one, p["name"], what, 0)
    else:
        if kind == "book":
            book = treasures.made(manuals.draw(Random(f"{world.seed} {p['key']}"), 1, land), known=True)
            ident = treasures.lay(world, book, one["id"], land)
            what = book["name"]
        elif kind == "person":
            name, role = what.split(", ", 1)
            ident = world.add("person", name, role, region=land, place=scene.place["id"], data=dict(level=0, age=int(role.rsplit(", ", 1)[1])))
        else:
            name, about = what.split(": ", 1)
            ident = world.add("item", name, about, region=land, holder=one["id"])
        world.learns([one["id"]], ident)
    return f"({text} They find {what}.)"


def act(scene, marks, choice):
    verb, p, item, other = choice
    name = p["name"]
    scene.on_time(marks, "1 hour" if verb == "COPY" else "10 minutes")
    if verb == "END":
        return None, finish(scene, marks, p)
    if verb == "GIVE":
        scene.hand(marks, item, other)
    if verb in ("SELL", "LOSE"):
        paid = purse.sold(scene, marks, item, 3) if verb == "SELL" else "nothing"
        scene.world.change(item["id"], state="gone", holder=None)
        return None, f"({name} is gone. They receive {paid}.)"
    if verb == "COPY":
        take(scene, name, True)
    if verb == "CLOSE":
        roll = mortal.staked(scene.check("Investigation", 13), "to examine the paper")
        return roll, "(" + (p["close"] if roll["passed"] else "They see nothing more.") + ")"
    if verb in ("READ", "COPY"):
        read(scene, marks, name)
    return None, f"({verb} done. {first(p)})"
