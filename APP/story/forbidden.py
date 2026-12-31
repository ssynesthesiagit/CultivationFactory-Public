"""The lands everybody knows. The edge belongs to a crew, or opens on certain days.
Each depth is a place in the world. What has been taken and who died there stay there between lives.
"""
from __future__ import annotations

from functools import lru_cache
from random import Random
import re

from . import atlas, bands, herbs, hidden, mortal, pace, roads, scars, treasures, wilds
from .world import DAY, HOUR, clock_label, listed

MONTH, YEAR = 2 * atlas.SEASON, atlas.SEASON * atlas.YEAR
STAGES = ((MONTH * DAY, "a month"), (3 * DAY, "three days"), (DAY, "a day"), (HOUR, "an hour"), (0, "less than an hour"))
SOON = "People talk of it in every town. The houses are choosing their juniors. Tell who wants a place and what has grown dear for the journey."
INSIDE = """In {title}, depth {part}. Known to you alone, to show only in what happens:
Law: {law}
Price: {price} So far: {times}. Show only what has come over each of them by now.
Breath for {path}: {air} What grows here and what guards it: {grows}"""
OUT = "({who} turned back from depth {part} of {title}. They came through without further trouble and kept what they had. They are back at {where}. It is {when}.)"


def _rows(lines):
    return {key.lower(): value for key, value in (line.split(": ", 1) for line in lines if line)}


@lru_cache(maxsize=None)
def every(land: str) -> dict[str, dict]:
    out, dates = {}, []
    for kind in ("forbidden", "closed"):
        file = mortal.REGIONS / f"{land}_{kind}.md"
        if not file.exists():
            continue
        for block in re.split(r"^## ", file.read_text(encoding="utf-8"), flags=re.M)[1:]:
            head, *rooms = block.split("### ")
            title, way, *lines = head.splitlines()
            town, country, by = way.split(" | ")
            at = atlas.beside(land, atlas.towns(land)[town]["at"], Random(title), (60, 160), away=True)
            one = out[title] = _rows(lines) | {"title": title, "town": town, "country": country, "by": by, "at": at, "rooms": []}
            one["breath"] = one["breath"].split(" | ")
            one["clan"], one["edge"] = one["edge"].split(" | ")
            if "opens" in one:
                years, length, limit, one["opens"] = one["opens"].split(" | ")
                dice = Random(title)
                first = dice.choice([day for day in range(60, 401) if all(abs(day - other) > 30 for other in dates)])
                dates.append(first)
                one.update(first=first, period=int(years) * YEAR, length=int(length), limit=int(limit))
            for room in rooms:
                name, *rows = room.splitlines()
                name, level = name.split(" | ")
                one["rooms"].append(_rows(rows) | {"title": name, "level": int(level)})
    return out


def gate(one, world):
    """Days left including today, or minus the days until it opens."""
    day = world.now // DAY - world.setting("began", 0) - one["first"]
    if day < 0:
        return day
    day %= one["period"]
    return one["length"] - day if day < one["length"] else day - one["period"]


def calendar(one, world):
    left = gate(one, world)
    when = f"Open for {atlas.label(left)} more" if left > 0 else f"Opens on day {world.now // DAY + 1 - left}, in {atlas.label(-left) if -left < 2 * YEAR else f'{round(-left / YEAR)} years'}, for {atlas.label(one['length'])}"
    return f"{when}. Nobody above level {one['limit']} can go in."


def inside(scene):
    if scene.leads and "price" in (on := scene.leads["data"]["errand"])["is"]:
        return on


def edge(scene):
    if (crew := bands.here(scene)) and crew["rim"]:
        return next((one for one in every(scene.land["key"]).values() if one["clan"] == crew["title"]), None)
    one = every(scene.land["key"]).get(scene.place["name"])
    return one if one and "opens" in one else None


def allowed(scene, one):
    return "opens" not in one or gate(one, scene.world) > 0 and all(each["body"]["level"] <= one["limit"] for each in scene.living)


def _said(scene, one):
    return scene.world.setting("lost in " + one["title"], "") + one["said"]


def view(scene):
    here = edge(scene)
    cards = []
    for one in every(scene.land["key"]).values():
        cards.append({key: one[key] for key in ("title", "at", "town", "by")} | atlas.told(scene, one) |
                     {"forbidden": True, "been": False, "about": one["see"], "said": _said(scene, one), "here": one is here, "enter": one is here and allowed(scene, one),
                      "gate": calendar(one, scene.world) if "opens" in one else "", "wait": one is here and "opens" in one and gate(one, scene.world) < 0})
    return wilds.cards(scene, cards)


def arrive(scene, marks, one, far, by, how):
    scene.passes(scene.world.now + far * DAY)
    if "opens" not in one:
        name = wilds._camp(scene, bands.every(scene.land["key"])[one["clan"]])
        return wilds.arrives(scene, marks, {"title": name, "band": one["clan"], "about": scene.world.named(name, "place")["about"]}, far, by, how)
    wilds._place(scene, one["title"], one["see"], one["at"], one["by"])
    scene.on_go(marks, one["title"])
    pace.begins(scene, {})
    return f"({listed(scene.living)} came to the gate of {one['title']}, {atlas.label(far)} away, {by}. {how} It is {clock_label(scene.world.now)}. Stop outside.)"


def page(scene, words):
    now, here, on = scene.world.now, edge(scene), inside(scene)
    lines, spot = [], atlas.spot(scene)
    for title, one in every(scene.land["key"]).items():
        said = _said(scene, one)
        near = one is here or atlas.way(scene.land["key"], one["at"], spot) <= atlas.RIDE or roads.called(title, words)
        heard = f"{one['see']} {said}" if near else said.partition(". ")[0] + "."
        lines.append(f"{title}, outside {one['town']}, {one['by']}: {heard}")
        if "opens" in one:
            left = gate(one, scene.world)
            if left >= -21 or near:
                lines.append(calendar(one, scene.world))
                if -21 <= left < 0:
                    lines.append(f"{one['clan']}. {SOON}")
            if one is here:
                lines.append(f"{one['opens']} {one['clan']} have their juniors here. {one['edge']}" if left > 0 else "The gate is shut. Nobody is here and nobody can get in.")
        elif one is here:
            lines.append(f"Here at the edge: {one['clan']}. {one['edge']}")
    if on:
        one, part = on["is"], on["part"]
        times = ", ".join(f"{each['name']}: {next(stage for minutes, stage in STAGES if _time(each, one, now) >= minutes)}" for each in scene.living)
        lines.append(INSIDE.format(**one, part=part, times=times, path=one["breath"][0], air=one["breath"][1]))
        if part >= 4:
            lines.append("At the heart, for you alone: " + one["heart"])
        if "opens" in one:
            lines.append(calendar(one, scene.world))
            if gate(one, scene.world) < 0:
                lines.append("They are shut inside until it opens again unless they find a way out by the law.")
        if rivals := [who for who in scene.people() if who["id"] in on.get("rivals", ())]:
            lines.append(f"{listed(rivals)} are juniors of {on['house']}. They want the same thing.")
    return "\n".join(lines)


def juniors(scene):
    """Only while the gate is open, the two houses have people there to speak to."""
    if not (one := edge(scene)) or "opens" not in one:
        return
    here = [who for who in scene.people() if "junior" in who["data"]]
    if gate(one, scene.world) < 0:
        for who in here:
            scene.world.change(who["id"], place=None)
    elif not here:
        for house in one["clan"].split(" and "):
            scene.stranger(f"Sent to the gate by {house}", mortal.chance.randint(1, one["limit"]), mortal.chance.randrange(17, 24), junior=house)


def taught(scene):
    on = inside(scene)
    return on and on["part"] == 1 and on["title"] in scene.actor["data"].get("walked", ())


def enter(scene, marks, one):
    if scene.leads or not allowed(scene, one):
        return ""
    title = one["title"]
    on = scene.actor["data"]["errand"] = {"title": title, "is": one, "part": 1, "failed": 0, "back": scene.world.thing(scene.world.town(scene.place["id"]))["name"]}
    for each in scene.living:
        each["data"]["entered"] = scene.world.now
        if "opens" not in one and title not in each["data"].get("walked", []):
            boss = bands.heads(scene.world, one["clan"])["boss"]
            if bands.of(each) == one["clan"] or boss and scene.world.bond(boss, each["id"]) > 0:
                each["data"].setdefault("walked", []).append(title)
                marks.append({"type": "got", "text": f"{one['clan']} taught {each['name']} the way through the first depth"})
    scene.passes(scene.world.now + DAY)
    _depth(scene, marks, on)
    taught = [mark["text"] for mark in marks if mark["type"] == "got"]
    return f"({' '.join(taught)} {listed(scene.living)} walked a day into {title}. {hidden.SEE.format(**one['rooms'][0])})"


def _depth(scene, marks, on):
    one, part = on["is"], on["part"]
    room = one["rooms"][part - 1]
    on["level"] = room["level"]
    wilds._place(scene, room["title"], room["see"], one["at"], one["by"])
    scene.on_go(marks, room["title"])
    if "opens" in one and hidden.falls(.5):
        on["house"] = mortal.chance.choice(one["clan"].split(" and "))
        on["rivals"] = [scene.stranger(f"A junior of {on['house']} after the same prize", level, mortal.chance.randrange(17, 24))["id"] for level in (on["level"], max(1, on["level"] - 1))]


def parted(scene, on):
    for who in on.pop("rivals", []):
        if not scene.world.thing(who)["state"]:
            scene.world.change(who, place=None)


def _time(each, one, now):
    data = each["data"]
    return data.get("exposure", {}).get(one["title"], 0) + now - data.get("entered", now)


def charge(scene, leaving=False):
    on = inside(scene)
    if not on:
        return []
    one, marks, now = on["is"], [], scene.world.now
    for each in scene.living:
        data = each["data"]
        times = data.setdefault("exposure", {})
        before, after = times.get(on["title"], 0), _time(each, one, now)
        times[on["title"]] = after
        if leaving:
            data.pop("entered", None)
        else:
            data["entered"] = now
        for days, grade in ((3, 2), (MONTH, 3)):
            if before < days * DAY <= after:
                stays = one["price"].rstrip(".").rsplit(". ", 1)[-1]
                marks += scars.leave(each, on["title"], grade, name=on["title"], feels=stays + ".", kind="injury", path="any", touches=["Constitution"], flares="-",
                                     treats="Ease what the place has done to the body. The last trace stays for life.", worse=stays + ".", permanent=True)
    return marks


def clear(scene):
    on = inside(scene)
    return on and not on.get("rivals") and scene.place["data"].get("passed") == scene.world.notes(scene.place["id"], "fact", 1)


def beyond(scene, on, held):
    room, part = on["is"]["rooms"][on["part"] - 1], on["part"]
    if held:
        return hidden.HELD.format(**room)
    prize = "What was here is gone." if scene.place["data"].get("taken") else f"They win this and only this: {room['take']}"
    end = "A day farther in: " + hidden.SEE.format(**on["is"]["rooms"][part]) if part < 5 else "They have come through the heart. Tell how it ends. They may still turn back."
    return f"They come through {room['title']}. {prize} {end}"


def after(scene, on, look):
    if look:
        scene.world.set("clock", scene.world.now + HOUR)
        return charge(scene)
    world, part, place = scene.world, on["part"], scene.place
    marks = []
    if not place["data"].get("taken"):
        marks.append({"type": "got", "text": on["is"]["rooms"][part - 1]["take"]})
    world.change(place["id"], data=place["data"] | {"passed": world.notes(place["id"], "fact", 1), "taken": True})
    parted(scene, on)
    if part < 5:
        on["part"] += 1
        scene.passes(world.now + DAY)
        _depth(scene, marks, on)
    else:
        from . import masterworks
        masterworks.claim(scene, on["title"], marks)
        on["heart"] = True
        world.happened(f"{listed(scene.living)} came through the heart of {on['title']}.", place=place["id"], region=scene.land["key"], reach="world", about=scene.ids)
    return marks + charge(scene)


def back(scene, marks, on, escape=False):
    world, one, part = scene.world, on["is"], on["part"]
    if not escape:
        if "opens" in one and (left := gate(one, world)) <= part:
            if left > 0:
                scene.passes(world.now + left * DAY)
            return "(The gate has shut before they could get out. They are still inside.)"
        scene.passes(world.now + part * DAY)
    marks += charge(scene, leaving=True)
    parted(scene, on)
    del scene.leads["data"]["errand"]
    scene.on_go(marks, on["back"])
    if part >= 3:
        world.happened(f"{listed(scene.living)} came back from depth {part} of {on['title']}.", place=scene.place["id"], region=scene.land["key"], reach="region", about=scene.ids)
    if escape:
        return f"({listed(scene.living)} have escaped by the law of {on['title']}. Show how it worked. They stand outside the shut gate.)"
    return OUT.format(who=listed(scene.living), part=part, title=on["title"], where=on["back"], when=clock_label(world.now))


def lost(scene, each):
    on = inside(scene)
    if not on:
        return
    world = scene.world
    for item in scene.items(each["id"]):
        world.change(item["id"], holder=scene.place["id"])
    key = "lost in " + on["title"]
    world.set(key, f"{each['name']} died in {scene.place['name']}. " + world.setting(key, ""))
    world.note(scene.place["id"], f"{each['name']} died here. What they carried lies with them.")
    if "errand" in each["data"]:
        del each["data"]["errand"]
        if other := next((person for person in scene.living if person is not each and not person["state"]), None):
            other["data"]["errand"] = on
        else:
            parted(scene, on)


def finished(scene):
    return (on := inside(scene)) and on.get("heart")


def now(on, look):
    room = on["is"]["rooms"][on["part"] - 1]
    return f"({hidden.HERE.format(**room)} {hidden.LOOK if look else ''})"


def can_search(scene, on):
    return on["part"] >= 3 or scene.world.setting("picked " + on["title"], 0) <= scene.world.now


def status(scene, on, room):
    one, world = on["is"], scene.world
    left = gate(one, world) if "opens" in one else None
    return {"title": on["title"], "room": room, "depth": True, "about": one["rooms"][on["part"] - 1]["see"],
            "clear": bool(clear(scene)), "heart": bool(on.get("heart")), "gather": can_search(scene, on), "left": left,
            "gate": calendar(one, world) if left else "", "try": max(0, (on.get("tried", 0) - world.now + DAY - 1) // DAY)}


def entries(scene, words):
    from .nearby import Entry
    on = inside(scene)
    yield Entry("depth", "Turn back", "back leave retrace outside", value="back",
                direct=bool(re.search(r"\b(turn back|head back|go back outside|retrace my steps|leave this place)\b", words, re.I)))
    yield Entry("depth", "Gather plants", "gather harvest forage herbs plants", value="gather",
                direct=bool(re.search(r"\b(gather|harvest|forage|search for (plants|herbs))\b", words, re.I)))
    if "opens" in on["is"] and gate(on["is"], scene.world) < 0 and re.search(r"\b(escape|way out|slip out|break out|get out)\b", words, re.I):
        yield Entry("depth", "Escape by the law of the place", terms=on["is"]["law"], value="escape")
        yield Entry("depth", "Try to escape without using the law of the place", value="shut")


def act(scene, marks, choice):
    on, world, who = inside(scene), scene.world, scene.actor
    if not on:
        one = edge(scene)
        if not one or "opens" not in one or gate(one, world) > 0:
            return None, ""
        scene.passes(world.now - gate(one, world) * DAY)
        return None, f"({listed(scene.living)} waited at the gate. It is {clock_label(world.now)} and the gate opens today.)"
    one = on["is"]
    if choice == "back":
        return None, back(scene, marks, on)
    if choice == "gather":
        if not can_search(scene, on):
            return None, "(There is nothing more to gather here yet.)"
        world.set("clock", world.now + herbs.TAKES * HOUR)
        skill = max(herbs.SKILLS, key=lambda name: mortal.able(who, name)[2])
        roll = mortal.staked(mortal.check(who, skill, roads.hard(scene.far, who), "advantage" if taught(scene) else ""), f"to gather {one['find']}")
        if roll["passed"]:
            lot = treasures.made({"kind": "lot", "name": one["find"], "text": one["grows"], "value_gt": herbs.WORTH * scene.far, "level": scene.far, "plant": on["title"], "core": False})
            item = treasures.lay(world, lot, who["id"], scene.land["key"])
            scene.learns(item)
            marks.append({"type": "got", "text": f"{who['name']} has gathered {one['find']}"})
            if on["part"] < 3:
                world.set("picked " + on["title"], world.now + MONTH * DAY)
        elif harm := roads.harm(scene.far, who):
            roll["text"] += ". " + scene.wound(who, harm)
            scene.cause = "gathering " + one["find"]
        return roll, f"({roll['text']}. {herbs.TAKES} hours went by. {one['grows']} Show how the guards met them. They are still here.)"
    left = gate(one, world)
    if choice == "wait":
        days = -left if left < 0 else left
        if left < 0 and on.get("tried", 0) > world.now:
            days = min(days, (on["tried"] - world.now + DAY - 1) // DAY)
        scene.passes(world.now + days * DAY)
        return None, f"({atlas.label(days)} went by here. It is {clock_label(world.now)}. {calendar(one, world)})"
    if choice != "escape" or left > 0 or on.get("tried", 0) > world.now:
        return None, "(That does not get them out. They stay where they are.)"
    on["tried"] = world.now + 10 * DAY
    roll = mortal.staked(mortal.check(who, "Survival", roads.hard(one["rooms"][-1]["level"], who)), "to find a way out through the shut gate")
    return roll, back(scene, marks, on, True) if roll["passed"] else "(They have failed to get out. They must wait ten days to try again.)"
