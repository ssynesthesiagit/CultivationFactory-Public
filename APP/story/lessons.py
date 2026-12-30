"""What somebody happens to see, and what comes of staying with it."""
from functools import lru_cache
import random
import re

from . import arts, atlas, days, forbidden, great, houses, insight, jungle, manuals, mortal, slips
from .world import DAY, HOUR

OUT = {"road", "wild", "water", "forbidden"}
COMMON = set("that this with them they from what when where then have your into over there their about some will look back down just like here want would could around take make more goes tell asks away before after hand hands ".split())
FOLLOW = re.compile(r"\b(ask about|look closer|(ask|approach|follow|greet|help|speak to|talk to|go over to) (him|her|them|it))\b", re.I)
JUDGE = """Does the player attend to one of these sights? Answer NO for an unrelated deed or just passing by.
Answer LOOK and its number for staying, asking about it, looking closer, trying or helping there.
Only where a Way is given, accept any deed that meets it in spirit. Answer DO and its number, the ability the deed uses,
the hours it takes (24 per day), and 17 for a terrible ordeal or 13 otherwise. Never require particular words."""


@lru_cache(1)
def every():
    out = {}
    for file in sorted((manuals.HERE / "lessons").glob("*.md")):
        for name, (line, *rows), _ in houses.blocks(file.read_text()):
            form, where, when, gives = line.split(" | ")
            kind, _, what = gives.partition(" ")
            out[name] = dict(land=file.stem, where=where, when=when, kind=kind, what=what,
                             **dict(row.split(": ", 1) for row in rows))
    return out


@lru_cache(32)
def homes(seed, land):
    towns = atlas.towns(land)
    by = {"sect": list(atlas.seats(land)), "forbidden": sorted({r["town"] for r in forbidden.every(land).values()}),
          "water": [t for t, r in towns.items() if re.search("river|lake|sea|fishing|harbour|ferry|canal", t + " " + r["lives"], re.I)]}
    out = {}
    for name, row in every().items():
        if row["land"] == land:
            words = row["See"] + " " + row["Closer"]
            named = [t for t in towns if re.search(rf"\b{re.escape(t)}\b", words)]
            out[name] = max(named, key=len) if named else random.Random(f"{seed} {name}").choice(by.get(row["where"]) or list(towns))
    return out


def times(land, now):
    hour = now % DAY // HOUR
    sky = days.season(land, now)
    quarter = now // DAY // days.SEASON % atlas.YEAR // (atlas.YEAR // 4)
    out = {"any": 1, "once": 2, ("spring", "summer", "autumn", "winter")[quarter]: 4}
    if hour < 5 or hour > 20:
        out["night"] = 3
    elif hour < 7:
        out["dawn"] = 12
    if re.search("storm|gale|hail|lightning|thunderstorm|white fork|waves over|rain like thrown gravel", sky["weather"] + " " + sky["sky"]):
        out["storm"] = 12
    return out


def town(scene):
    if not scene.out:
        return scene.city.get("title", scene.land["map"]["town"])
    land, at = scene.land["key"], atlas.spot(scene)
    towns = atlas.towns(land)
    return min(towns, key=lambda t: atlas.way(land, at, atlas.position(scene.world, towns[t])))


def nearby(scene, road=()):
    here, land = town(scene), scene.land["key"]
    outside = set(road)
    if scene.out or road:
        outside.add(here)
    return [name for name, home in homes(scene.world.seed, land).items()
            if (home in outside if every()[name]["where"] in OUT else not scene.out and home == here)]


def page(scene, road, room):
    world, data = scene.world, scene.actor["data"]
    near = nearby(scene, [scene.departed] if road else ())
    changed = world.setting("changed places", {})
    lines = [f"(Since somebody's deed, for whoever comes by there: {changed[name]})" for name in near if name in changed]
    if road:
        data["wayside"] = [scene.place["id"], [n for n in near if every()[n]["where"] in OUT]]
    elif "wayside" in data and data["wayside"][0] != scene.place["id"]:
        del data["wayside"]
    if not room or scene.leads or great.busy(scene) or {"fight", "threat", "market", "prey"} & scene.party["data"].keys():
        return lines
    if world.now - data.get("glimpsed", -7 * DAY) < 7 * DAY or mortal.chance.randrange(2):
        return lines
    weights = times(scene.land, world.now)
    pool = {name: weights[r["when"]] for name in near if (r := every()[name])["when"] in weights
            and name not in data.get("noticed", []) and not (r["when"] == "once" and name in changed)}
    if pool:
        name = mortal.chance.choices(list(pool), list(pool.values()))[0]
        data.setdefault("noticed", []).append(name)
        data["glimpsed"] = world.now
        lines.append("Give this one sentence in passing. Give no hint that anything can be had here. Never offer it as a choice. " + every()[name]["See"])
    return lines


def _nouns(text):
    return set(re.findall(r"[a-z]{4,}", text.lower())) - COMMON


def meant(scene, words, ask):
    data, world = scene.actor["data"], scene.world
    if not data.get("noticed"):
        return
    place, road = data.get("wayside", (None, []))
    near = set(nearby(scene)) | (set(road) if place == scene.place["id"] else set())
    now, changed = times(scene.land, world.now), world.setting("changed places", {})
    choices, said, fresh = [], _nouns(words), world.now - data["glimpsed"] < DAY and FOLLOW.search(words)
    for name in reversed(data["noticed"]):
        row = every()[name]
        if name in near and row["when"] in now and name not in data.get("lived_here", ()) and not (row["when"] == "once" and name in changed) and (
                fresh or said & _nouns(row["See"] + " " + row["Closer"])):
            choices.append(name)
        fresh = False
    if not choices:
        return
    sights = []
    for i, name in enumerate(choices):
        row = every()[name]
        more = f" {row['Closer']} Way: {row['Way']}" if name in data.get("closer", ()) else ""
        sights.append(f"{i}: {row['See']}{more}")
    numbers = " | ".join(f'"{i}"' for i in range(len(choices)))
    skills = " | ".join(f'"{s}"' for s in mortal.ABILITIES)
    shape = f'root ::= "NO" | "LOOK " n | "DO " n " " ({skills}) " " [1-9] [0-9]? [0-9]? (" 13" | " 17")\nn ::= {numbers}'
    answer = ask(JUDGE, "\n".join([*sights, f"Last: {scene.last}", f"Player: {words}", "Answer:"]), shape)
    if answer != "NO":
        _, index, *cost = answer.split()
        return "attend", (choices[int(index)], cost)


def receive(scene, name, marks):
    one, world, row = scene.actor, scene.world, every()[name]
    kind, what = row["kind"], row["what"]
    if kind == "nothing":
        return True
    if kind == "body":
        one["data"].setdefault("knacks", []).append(what)
        return True
    if not one["body"]["level"]:
        return False
    if kind == "thought":
        marks += insight.keeps(one, "saw " + name, what, 0)
        return True
    source = homes(world.seed, row["land"])[name]
    if kind == "technique":
        move = random.Random(f"{world.seed} {name}").choice([m for m in manuals.library.techniques().values() if m["aspect"] == what])
        if move["id"] not in arts.held(one):
            if manuals.waits(one, move) or arts.spare(one) <= 0:
                return False
            world.bodies.studies(one, move["book"], move["id"])
            arts.counts(one)
        moves = one["data"].setdefault("movements", [])
        if move["id"] not in moves:
            moves.append(move["id"])
    else:
        key = slips.subjects(kind)[what]
        spec = manuals.written(kind, key, "whole")
        if manuals._has(one, spec):
            return True
        if manuals._shut(scene, {"data": {"treasure": spec}}):
            return False
        if kind == "method":
            world.bodies.turns(one, key, source)
        else:
            world.bodies.meets(one, key, "site", source)
            if kind == "art":
                manuals.gains(scene, kind, manuals.teaching(spec), key, "", "site", source)
    return True


def remembered(scene):
    waiting = scene.actor["data"].get("waiting_for", [])
    lines = []
    for name in waiting.copy():
        if receive(scene, name, scene.marks):
            waiting.remove(name)
            lines.append("In one line show what has just come back to the body and is theirs now: " + every()[name]["Inside"])
    return "\n".join(lines)


def attend(scene, marks, choice):
    (name, cost), data, world = choice, scene.actor["data"], scene.world
    row = every()[name]
    closer = data.setdefault("closer", [])
    if not cost or name not in closer:
        if name not in closer:
            closer.append(name)
        return None, f"(Show this and leave what could be done there to {scene.actor['name']}: {row['Closer']} For your judgement alone, never say or offer it outright: {row['Way']})"
    skill, hours, dc = cost
    scene.on_time(marks, hours + " hours")
    roll = mortal.staked(mortal.check(scene.actor, skill, int(dc)), "to see it through")
    if not roll["passed"]:
        if data["coin"] and not jungle.inside(scene):
            data["coin"] -= 1
            cost = "One copper is gone."
        else:
            data["worn"] = data.get("worn", 0) + 1
            cost = "They are worn out."
        return roll, f"({hours} hours pass. {cost} Show how it went wrong and why they might come back another time. {row['Closer']})"
    closer.remove(name)
    data.setdefault("lived_here", []).append(name)
    if not receive(scene, name, marks):
        data.setdefault("waiting_for", []).append(name)
    world.set("changed places", world.setting("changed places", {}) | {name: row["After"]})
    return roll, f"({hours} hours pass. Let them live through this: {row['Inside']} Then show what changes: {row['After']})"
