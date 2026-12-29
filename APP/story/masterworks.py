"""Four pieces of a founder's teaching. The jade travels like any other treasure; what was learned stays with the reader."""
from __future__ import annotations

from functools import lru_cache
import random
import re

from . import arts, atlas, dao, houses, manuals, mortal, sect, treasures

FILE = manuals.HERE / "masterworks.md"
PLACES = ("hidden", "deep", "grave")


@lru_cache(maxsize=None)
def way(name):
    short = name.removeprefix("Way of ").removeprefix("the ")
    short = {"Blade": "Sword"}.get(short, short)
    return next((key for key in dao.every() if key.endswith(f" of {short}") or key.endswith(f" of the {short}")), name)


@lru_cache(maxsize=1)
def every():
    out = {}
    for title, (line, founder, broken, voice, whole), parts in houses.blocks(FILE.read_text() if FILE.exists() else ""):
        land, school, grade = line.split(" | ")
        out[title] = dict(land=land, way=way(school), grade=int(grade), founder=founder, broken=broken, voice=voice, whole=whole, parts=[part.split(" | ") for part in parts])
    return out


def _spots(kind, land):
    from . import libraries
    if kind in ("library", "clan"):
        all_ = list(libraries.every(land).values())
        places = [row for row in all_ if row["kind"] == kind or kind == "library" and row["kind"] == "house" and mortal.region(row["house"])["order"] != "clan"]
        if not places and kind == "clan":
            places = [row for row in all_ if row["house"] and mortal.region(row["house"])["order"] == "clan"]
        return [(row["title"], row["town"]) for row in places]
    if kind == "person":
        return [(master["name"], town) for town, row in atlas.seats(land).items() for master in sect.texts(row["house"])["masters"]]
    if kind == "auction":
        return [(mortal.region(land)["standing"]["sectless"]["sale"]["at"], mortal.region(land)["map"]["town"])]
    return [(title, "") for title, road in atlas.read(land, "deep" if kind == "deep" else "hidden").items()
            if kind != "grave" or re.search(r"grave|tomb|burial|cemetery|coffin|buried|graveyard", title + " " + road["about"], re.I)]


@lru_cache(maxsize=8)
def drawn(reign):
    """The same four pieces in the same four lands, whatever order somebody goes looking in."""
    out, used = {}, set()
    for title, work in every().items():
        dice = random.Random(f"{reign} {title}")
        school, home = work["way"], work["land"]
        keys = [key for key, row in manuals.teachable().items() if row["of"] == school]
        dice.shuffle(keys)
        keys.sort(key=lambda key: abs(manuals.teachable()[key]["grade"] - work["grade"]))
        books = [key for key in manuals._every("techniques", work["grade"]) if manuals.subject("techniques", key)["of"] == school]
        keys = books + keys
        lands = [home, *dice.sample([key for key in mortal.LANDS if key != home], len(mortal.LANDS) - 1)]
        # Only some lands have clan repositories. Set those pieces first.
        for i, (kind, text) in sorted(enumerate(work["parts"]), key=lambda part: part[1][0] != "clan"):
            for land in lands:
                if places := [(spot, town) for spot, town in _spots(kind, land) if kind not in PLACES or (land, spot) not in used]:
                    break
            spot, town = dice.choice(places)
            lands.remove(land)
            used.add((land, spot))
            spec = manuals.written(manuals.kind_of(keys[i]), keys[i], "whole", copy="Jade Tablet", work=title, part=i + 1)
            out[title, i + 1] = dict(land=land, town=town, spot=spot, kind=kind, text=text, spec=spec)
    return out


def at(world, land, spot):
    return [row["spec"] for row in drawn(world.reign).values() if row["land"] == land and row["spot"] == spot]


def carried(world, land, who):
    """A master first enters the world with the fragment in hand."""
    for spec in at(world, land, who["name"]):
        if not world.one("SELECT id FROM thing WHERE kind='item' AND name=?", manuals.name(spec)):
            treasures.lay(world, treasures.made(spec, known=True), who["id"], land)


def clue(world, title, part):
    row = drawn(world.reign)[title, part]
    land, spot, town = row["land"], row["spot"], row["town"]
    if item := world.one("SELECT holder FROM thing WHERE kind='item' AND name=? AND state=''", manuals.name(row["spec"])):
        if holder := world.thing(item["holder"]):
            return f"Piece {part} is with {holder['name']}."
    where = {"auction": "the sale at ", "library": "the top floor of ", "clan": "the repository at "}.get(row["kind"], "")
    return f"Piece {part} went to {where}{spot}{', ' + town if town else ''} ({mortal.region(land)['name']})."


def study(scene, marks, spec):
    """Read the founder's words. Each reader earns the two awards once, in any order."""
    from . import hidden, roads, souls, standing
    one, world = scene.actor, scene.world
    title, part = spec["work"], spec["part"]
    work, pieces = every()[title], drawn(world.reign)
    read = one["data"].setdefault("fragments", {}).setdefault(title, [])
    if part not in read:
        read.append(part)
    learned = one["data"].setdefault("tablets", {}).setdefault(title, [])
    text = f"{work['founder']} {work['broken']} {work['voice']} {pieces[title, part]['text']}"
    other = part % 4 + 1
    row = pieces[title, other]
    if row["kind"] in PLACES:
        land, spot = row["land"], row["spot"]
        if spot not in world.setting("found", {}):
            road = atlas.read(land, "deep" if row["kind"] == "deep" else "hidden")[spot]
            near = next((town for town in atlas.towns(land) if town in road["by"]), mortal.region(land)["map"]["town"])
            hidden.lies(scene, road | {"who": scene.strangers()[0].rpartition(", ")[0]}, atlas.beside(land, atlas.stands(atlas.towns(land)[near]["at"], world.now), random.Random(spot), atlas.WILD), land=land)
        world.learns([one["id"]], roads._same(world, "place", land, spot)["id"])
    text += " " + clue(world, title, other)
    knows = any(move["learned"] for move in manuals.moves(one, spec)) if spec["teaches"] == "techniques" else spec["id"] in arts.held(one)
    if part in learned or not knows:
        return text
    learned.append(part)
    marks.append({"type": "got", "text": f"{title}, piece {part}. {clue(world, title, other)}"})
    if len(learned) in (2, 4):
        marks += standing.gain(one, mortal.roll(souls.TABLET[len(learned) // 2 - 1][1])[0])
    if len(learned) == 4:
        versions = [key for key, row in dao.versions().items() if row["of"] == work["way"]]
        if versions:
            key = random.Random(title).choice(versions)
            world.bodies.meets(one, key, "slip", title)
            text += f" The {dao.versions()[key]['name']} stands open to them."
        else:
            key = random.Random(title).choice(manuals._every("method", work["grade"]))
            book = treasures.made(manuals.written("method", key, "whole", copy="Jade Slip"), known=True)
            world.learns([one["id"]], treasures.lay(world, book, one["id"], scene.land["key"]))
            text += f" They have the {book['name']}."
        text += " " + work["whole"]
        marks.append({"type": "got", "text": f"{title}, complete: {manuals.subject(manuals.kind_of(key) if versions else 'method', key)['name']}"})
    return text


def journal(scene):
    held = {}
    for item in manuals.books(scene):
        if "work" in (spec := item["data"]["treasure"]):
            held.setdefault(spec["work"], []).append(spec["part"])
    known, read = scene.actor["data"].get("tablets", {}), scene.actor["data"].get("fragments", {})
    return [dict(name=title, held=sorted(held.get(title, [])), learned=sorted(known.get(title, [])),
                 clues=[clue(scene.world, title, i % 4 + 1) for i in read.get(title, []) if i % 4 + 1 not in known[title]])
            for title in sorted(held.keys() | known.keys())]
