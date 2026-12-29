"""A title may travel far. Even its broken copies count against the original carving."""
from functools import lru_cache
import random
import re

from . import atlas, dao, hidden, houses, insight, manuals, mind, mortal, roads, tongues, treasures

WORDS = {"thought", "lesson", "word", "place", "person", "tongue", "idle"}
COMMON = "stall inn shrine library road person".split()
PLACES = {1: COMMON, 2: COMMON + ["clan", "sect", "auction"], 3: "clan hidden deep ruin auction".split()}


@lru_cache(None)
def subjects(kind):
    rows = {"art": manuals.teachable, "method": dao.methods, "version": dao.versions}[kind]()
    return {row["name"]: key for key, row in rows.items()}


@lru_cache(1)
def every():
    out = {}
    for file in sorted((manuals.HERE / "slips").glob("*.md")):
        for title, (line, outside, inside, gives), _ in houses.blocks(file.read_text()):
            kind, copies, uses, price, places = line.split(" | ")
            out[title] = dict(title=title, land=file.stem, kind=kind, copies=int(copies), uses=None if uses == "-" else int(uses),
                              price=int(price), places=places.split(", "), outside=outside.removeprefix("Outside: "),
                              inside=inside.removeprefix("Inside: "), gives=gives.removeprefix("Gives: "))
    for key, book in manuals.library.books().items():
        if book.get("form") == "slip":
            grade = manuals.subject("techniques", key)["grade"]
            out[book["name"]] = dict(title=book["name"], land=book["land"], kind="techniques", copies=book["copies"],
                                     uses=book.get("uses"), price=manuals.VALUE["techniques"][grade] // 3,
                                     places=PLACES[min(3, grade)], outside=book["outside"], inside=book["about"], gives=key)
    return out


def counts(world):
    if not hasattr(world, "jade_stock") or world.jade_stock[0] != world.db.total_changes:
        rows = world.rows("SELECT name, count(*) n FROM thing WHERE kind='item' GROUP BY name")
        world.jade_stock = world.db.total_changes, {row["name"]: row["n"] for row in rows}
    return world.jade_stock[1]


def draw(world, dice, land, place, stock=None, cheap=False):
    stock = counts(world) if stock is None else stock
    pool = [row for row in every().values() if place in row["places"] and stock.get(row["title"], 0) < row["copies"]]
    home = dice.randrange(5) != 0
    pool = [row for row in pool if (row["land"] == land) == home] or pool
    if not pool:
        return
    row = dice.choice(([r for r in pool if r["price"] <= 10] if cheap else []) or pool)
    return treasures.made(dict(kind="slip", title=row["title"], n=row["uses"]))


def ordinary(spec):
    title = manuals.name(spec)
    return dict(kind="slip", title=title, n=1, original_text=spec)


def story(spec):
    if "original_text" in spec:
        book = spec["original_text"]
        return dict(kind=book["teaches"], gives=book["id"], outside="The seller swears it is a faithful copy.",
                    inside=manuals.teaching(book)["says"], price=manuals._worth(book) / 3)
    return every()[spec["title"]]


def outside(spec):
    return story(spec)["outside"] + (" A hair crack runs across it." if spec["n"] == 1 else "")


def book(spec):
    if "original_text" in spec:
        return spec["original_text"]
    row = story(spec)
    kind, key = row["kind"], row["gives"]
    if kind != "techniques":
        key = subjects(kind)[key]
    if manuals.subject(kind, key)["grade"] <= 1:
        return manuals.written(kind, key, "whole", copy="Jade Slip")
    return manuals.copy_of(random.Random(spec["title"]), kind, key, jade=True)


def held(scene):
    return [item for item in scene.items(scene.actor["id"]) if item["data"].get("treasure", {}).get("kind") == "slip"]


def card(one, item):
    spec = item["data"]["treasure"]
    row = story(spec)
    text = f"{outside(spec)} · {mortal.coins(treasures.price(item))}"
    if item["name"] in one["data"].get("jade", ()):
        text += f"\n{row['kind'].capitalize()} · {row['inside']}"
    return text


def meant(scene):
    return {f"Read {item['name']}": ("train", f"read jade slip {item['name']}", "qi at the brow") for item in held(scene)}


def _place(scene, kind):
    world, land = scene.world, scene.land["key"]
    words = dict(cave="cave|cavern|hollow|tunnel", grove="grove|wood|tree|forest", spring="spring|well|pool",
                 vein="vein|mine|ore", tomb="tomb|grave|burial|coffin", ruin="ruin|fallen|broken|abandoned")[kind]
    sites = atlas.read(land, "hidden") | atlas.read(land, "deep") | atlas.read(land, "springs")
    choices = [r for r in sites.values() if re.search(words, r["title"] + " " + r["about"], re.I)]
    found = world.setting("found", {})
    site = mortal.chance.choice([r for r in choices if r["title"] not in found] or choices)
    if site["title"] in found:
        place = roads._same(world, "place", land, site["title"])["id"]
    else:
        place = hidden.lies(scene, site | {"who": scene.strangers()[0].rpartition(", ")[0]},
                            atlas.beside(land, atlas.spot(scene), mortal.chance, atlas.WILD))
    world.learns([scene.actor["id"]], place)
    return site["title"]


def _person(scene, gives):
    who, want = gives.split(" | ")
    name, pronoun, rest = who.split(", ", 2)
    role, town = rest.rsplit(", ", 1)
    world = scene.world
    land = next(key for key in mortal.LANDS if town in atlas.towns(key))
    if not (person := roads._same(world, "person", land, name)):
        home = roads._same(world, "place", land, town)
        place = home["id"] if home else world.add("place", town, region=land)
        person = world.thing(world.add("person", name, f"{role} ({pronoun})", place=place, region=land, data={"wants": want, "level": 0}))
    world.learns([scene.actor["id"]], person["id"])
    return f"{who} — {want}"


def banned(item, land):
    spec = item["data"].get("treasure", {})
    if spec.get("kind") == "slip":
        row = story(spec)
        return row["kind"] == "word" and land in row["gives"].split(" | ")[2].split(", ")


def read(scene, marks, item):
    one, world, spec = scene.actor, scene.world, item["data"]["treasure"]
    row, title = story(spec), item["name"]
    kind, gives, data = row["kind"], row["gives"], one["data"]
    reader = one["name"]
    if not one["body"]["level"]:
        helper = next((p for p in [*scene.living, *scene.people()] if p is not one and (p["body"]["level"] if "body" in p else mind.level(p))), None)
        if not helper or kind not in WORDS:
            return None, "(It takes qi to read jade.)"
        reader = helper["name"]
    roll, lead = None, ""
    heard = data.setdefault("jade", [])
    if kind in manuals.KINDS:
        written = book(spec)
        copy = treasures.made(written, known=True)
        if manuals.locked(one, written):
            copy["name"] = title
            return manuals.unseal(scene, marks, copy)
        move = next((m["key"] for m in manuals.moves(one, written) if not m["wait"] and not m["learned"]), "")
        if manuals._shut(scene, copy) or kind == "techniques" and not move:
            roll, lead = manuals.read(scene, marks, copy, duration="1 hour")
        else:
            roll, lead = manuals.train(scene, marks, title + "=" + move, copy)
    else:
        scene.on_time(marks, "1 day" if kind == "tongue" else "1 hour")
        if kind == "thought":
            marks += insight.keeps(one, "jade " + title, gives, 0)
        elif kind == "lesson":
            lead = gives
            if title not in heard:
                data["lesson"] = gives
        elif kind == "word":
            source, truth, _ = gives.split(" | ")
            if mortal.check(one, manuals.best(one, ("Insight", "History")), 13)["passed"]:
                lead = f"{source} — {truth}"
        elif kind == "place":
            lead = data.get("jade_notes", {}).get(title) or _place(scene, gives)
        elif kind == "person":
            lead = _person(scene, gives)
        elif kind == "tongue":
            tongues.learn(one, gives, 3)
        elif kind == "false":
            manuals._harms(one, marks, item, 1, gives)
            lead = f"It seems to work. {gives} Only now do they know it was false."
        if lead and kind != "false":
            data.setdefault("jade_notes", {})[title] = lead
            marks.append({"type": "got", "text": f"{title}: {lead}"})
    if title not in heard:
        heard.append(title)
    if spec["n"] is not None:
        spec["n"] -= 1
        if spec["n"]:
            world.change(item["id"], about=outside(spec), data=item["data"])
        else:
            world.change(item["id"], state="cracked", holder=None, data=item["data"])
            marks.append({"type": "gone", "text": f"{title} breaks."})
            lead += " The jade breaks."
    aloud = "" if reader == one["name"] else f" aloud to {one['name']}"
    return roll, f"({reader} reads {title}{aloud}. What they live through: {row['inside']} {lead})"
