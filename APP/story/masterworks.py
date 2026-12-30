"""Four pieces of a founder's teaching. The jade travels like any other treasure; what was learned stays with the reader."""
from __future__ import annotations

from functools import lru_cache
import random
import re

from . import arts, atlas, dao, houses, manuals, mortal, sect, treasures
from .world import DAY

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
    for title, (line, founder, broken, voice, price, sign, whole), parts in houses.blocks(FILE.with_name("forbidden_tablets.md").read_text()):
        land, school, grade, *scripture = line.split(" | ")
        out[title] = dict(land=land, way=way(school), grade=int(grade), founder=founder, broken=broken, voice=voice,
                          price=price.removeprefix("Price: "), sign=sign.removeprefix("Sign: "), scripture=next(iter(scripture), ""),
                          whole=whole.removeprefix("Whole: "), parts=[part.split(" | ") for part in parts])
    return out


@lru_cache(None)
def _spots(kind, land):
    from . import forbidden, libraries, vast, wilds
    if land == "jungle" and kind in ("clan", "library", "auction"):
        return []
    if kind == "ruler":
        who, town = ruler(land)
        return [(who["name"], town)]
    if kind == "vast":
        return [(site["title"] + " / " + room["name"], nearest(land, site["at"]))
                for site in vast.every(land).values() for room in sorted(site["rooms"].values(), key=lambda r: -r["depth"])[:max(1, len(site["rooms"]) // 4)] if not room["quiet"]]
    if kind == "forbidden":
        return [(name, nearest(land, one["at"])) for name, one in forbidden.every(land).items()]
    if kind == "beast":
        return [(name, nearest(land, one["at"])) for name, one in wilds.every(land).items() if one["bad"] >= 4]
    if kind in ("library", "clan"):
        all_ = list(libraries._houses(land).values())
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


@lru_cache(None)
def ruler(land):
    return max(((who, town) for town, seat in atlas.seats(land).items()
                for who in [mortal.region(seat["house"])["head"], *sect.texts(seat["house"])["masters"]]),
               key=lambda pair: pair[0]["level"])


def nearest(land, at):
    return min(atlas.towns(land), key=lambda town: atlas.way(land, at[:2], atlas.towns(land)[town]["at"][:2]))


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
                if places := [(spot, town) for spot, town in _spots(kind, land) if kind in ("person", "ruler", "auction", "library", "clan") or (land, spot) not in used]:
                    break
            spot, town = dice.choice(places)
            lands.remove(land)
            used.add((land, spot))
            spec = manuals.written(manuals.kind_of(keys[i]), keys[i], "whole", copy="Jade Tablet", work=title, part=i + 1)
            if "price" in work:
                spec.update(forbidden=True, seal="level 15")
                if not town:
                    road = atlas.read(land, "deep" if kind == "deep" else "hidden")[spot]
                    town = next((name for name in atlas.towns(land) if name in road["by"]), mortal.region(land)["map"]["town"])
            out[title, i + 1] = dict(land=land, town=town, spot=spot, kind=kind, text=text, spec=spec)
    return out


def at(world, land, spot):
    return [row["spec"] for row in drawn(world.reign).values() if row["land"] == land and row["spot"] == spot]


def claim(scene, spot, marks):
    world, land, who = scene.world, scene.land["key"], scene.actor
    for spec in at(world, land, spot):
        if spec.get("forbidden") and not world.one("SELECT id FROM thing WHERE kind='item' AND name=?", manuals.name(spec)):
            item = treasures.made(spec, known=True)
            world.learns([who["id"]], treasures.lay(world, item, who["id"], land))
            marks.append({"type": "got", "text": f"{who['name']} found {item['name']}"})


def carried(world, land, who):
    """A master first enters the world with the fragment in hand."""
    for spec in at(world, land, who["name"]):
        if not world.one("SELECT id FROM thing WHERE kind='item' AND name=?", manuals.name(spec)):
            treasures.lay(world, treasures.made(spec, known=True), who["id"], land)


def clue(world, title, part):
    row = drawn(world.reign)[title, part]
    if row["spec"].get("forbidden"):
        previous = drawn(world.reign)[title, (part - 2) % 4 + 1]["text"]
        return re.split(r"(?<=[.!?]) +", previous)[-1]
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
        if "price" in work:
            from . import scars
            roll = mortal.staked(scene.check("Cultivation", 20), "to bear the founder's memory")
            marks.append({"type": "odds", "text": roll["text"]})
            if not roll["passed"]:
                marks += scars.leave(one, f"{title} {part}", name=title, kind="deviation", path="any", touches=["Cultivation"],
                                     flares="-", feels=work["price"], treats="Follow the memory back to its beginning.", worse=work["price"])
    learned = one["data"].setdefault("tablets", {}).setdefault(title, [])
    text = f"{work['founder']} {work['broken']} {work['voice']} {pieces[title, part]['text']}"
    other = part % 4 + 1
    row = pieces[title, other]
    if "price" not in work and row["kind"] in PLACES:
        land, spot = row["land"], row["spot"]
        if spot not in world.setting("found", {}):
            road = atlas.read(land, "deep" if row["kind"] == "deep" else "hidden")[spot]
            near = next((town for town in atlas.towns(land) if town in road["by"]), mortal.region(land)["map"]["town"])
            hidden.lies(scene, road | {"who": scene.strangers()[0].rpartition(", ")[0]}, atlas.beside(land, atlas.stands(atlas.towns(land)[near]["at"], world.now), random.Random(spot), atlas.WILD), land=land)
        world.learns([one["id"]], roads._same(world, "place", land, spot)["id"])
    if "price" not in work:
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
        if "price" in work:
            from . import fight
            hunter = scene.stranger(f"seeking the heir to {title}. {work['whole']}", ruler(work["land"])[0]["level"], 36,
                                    tablet_hunter=True, seeks=world.now + mortal.chance.randint(3, 7) * 7 * DAY)
            world.feels(hunter["id"], one["id"], fight.SWORN, f"seeks the heir to {title}")
        if versions and not work.get("scripture"):
            key = random.Random(title).choice(versions)
            world.bodies.meets(one, key, "slip", title)
            text += f" The {dao.versions()[key]['name']} stands open to them."
        else:
            key = next(k for k, row in dao.methods().items() if row["name"] == work["scripture"]) if work.get("scripture") else random.Random(title).choice(manuals._every("method", work["grade"]))
            book = treasures.made(manuals.written("method", key, "whole", copy="Jade Slip"), known=True)
            world.learns([one["id"]], treasures.lay(world, book, one["id"], scene.land["key"]))
            text += f" They have the {book['name']}."
        text += " " + work["whole"]
        marks.append({"type": "got", "text": f"{title}, complete: {manuals.subject('version' if key in dao.versions() else 'method', key)['name']}"})
    return text


def picture(scene, title, part):
    notes = scene.actor["data"].get("pictures", {}).get(f"{title}={part}", [])
    return " ".join([clue(scene.world, title, part), *notes[1:]])


def research(scene, lib):
    out = {}
    one = scene.actor["data"]
    for title, read in one.get("fragments", {}).items():
        if "price" not in every()[title]:
            continue
        for i in read:
            part = i % 4 + 1
            key = f"{title}={part}"
            notes = one.get("pictures", {}).get(key, [])
            if part not in read and (not notes or len(notes) == 2 and notes[0] != lib["land"]):
                words = picture(scene, title, part)
                out["Research the picture: " + words] = ("picture | " + key, "research picture jade tablet " + words, "one day")
    return out


def trace(scene, marks, lib, key):
    title, _, part = key.rpartition("=")
    row = drawn(scene.world.reign)[title, int(part)]
    notes = scene.actor["data"].setdefault("pictures", {}).setdefault(key, [])
    roll = mortal.staked(scene.check(manuals.best(scene.actor, ("History", "Arcana")), 20), "to place the picture")
    scene.on_time(marks, "1 day")
    if not roll["passed"]:
        return roll, "(A day with the picture and the books gives them nothing.)"
    if not notes:
        notes.extend([lib["land"], mortal.region(row["land"])["name"]])
    else:
        site = scene.world.setting("found", {}).get(row["spot"])
        notes.append(nearest(row["land"], site["at"]) if site else row["town"])
    marks.append({"type": "got", "text": notes[-1]})
    return roll, f"(After a day with the picture they can place it this far and no further: {notes[-1]}.)"


def sign(scene):
    """Speak only of what happens within two days of a piece still in its hiding place."""
    world, land = scene.world, scene.land["key"]
    town = scene.city.get("title", scene.land["map"]["town"])
    dice = random.Random(f"{world.reign} {town} {world.now // DAY} sign")
    if scene.out or dice.randrange(2):
        return ""
    from . import forbidden, vast, wilds
    found, near, here = world.setting("found", {}), [], atlas.spot(scene)
    for (title, _), row in drawn(world.reign).items():
        if row["land"] != land or not row["spec"].get("forbidden"):
            continue
        spot, kind = row["spot"], row["kind"]
        if kind == "vast":
            at = vast.every(land)[spot.partition(" / ")[0]]["at"]
        elif kind == "forbidden":
            at = forbidden.every(land)[spot]["at"]
        elif kind == "beast":
            at = wilds.every(land)[spot]["at"]
        elif spot in found:
            at = found[spot]["at"]
        else:
            at = atlas.position(world, atlas.towns(land)[row["town"]])
        if atlas.days(atlas.way(land, at, here)) <= 2:
            near.append((title, row))
    if near:
        title, row = dice.choice(near)
        item = world.one("SELECT holder FROM thing WHERE kind='item' AND name=?", manuals.name(row["spec"]))
        if not item or not item["holder"] or world.thing(item["holder"])["name"] == row["spot"]:
            return "Local talk, with no explanation: " + every()[title]["sign"]
    return ""


def journal(scene):
    held = {}
    for item in manuals.books(scene):
        if "work" in (spec := item["data"]["treasure"]):
            held.setdefault(spec["work"], []).append(spec["part"])
    known, read = scene.actor["data"].get("tablets", {}), scene.actor["data"].get("fragments", {})
    return [dict(name=title, held=sorted(held.get(title, [])), learned=sorted(known.get(title, [])),
                 clues=[picture(scene, title, i % 4 + 1) for i in read.get(title, []) if i % 4 + 1 not in known[title]])
            for title in sorted(held.keys() | known.keys())]
