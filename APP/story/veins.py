"""Places rich in qi. The page belongs to the land, the hours to the whole world and the secret to whoever heard it."""
from __future__ import annotations

from functools import lru_cache
from random import Random
import json
import re

from . import atlas, caves, days, great, groves, houses, jungle, mortal, pace, roads, standing, treasures, wilds
from .world import DAY, HOUR, listed

CONTEST = """Which roll decides this contest for a seat? Answer bout only for a fight between the contestants, wager for betting money, Athletics for a race or a feat of strength, or the skill or ability that most helps somebody do what it asks."""
RULE = "root ::= " + " | ".join(map(json.dumps, ("bout", "wager", "Cultivation", *mortal.SKILLS, *mortal.ABILITIES.values())))
RICH = ("", "A thin thread", "A steady flow", "A deep current", "A flood")
PATH = {"qi": "Qi Cultivation", "body": "Body Refining", "soul": "Spirit Awakening", "chakra": "Chakra", "any": "every path"}
FLAGS = (0, 18, 24, 30, 37)
TRACE = ("A wet footprint lies under the ledge.", "Somebody cut a branch here and fitted it back.", "There is cold ash under the stones.")
ARRIVE = "({who} came to {title}, {by}. {about} {met} Show what they find.)"
GUEST = "Somebody else has found it and is sitting here. {trouble} Show who it is and why they came. Let them speak for themselves."
CAUGHT = "Caught before sitting down. Permit no more attempts today. Show the consequence the guard exacts. {seat}"


@lru_cache(maxsize=None)
def every(land):
    file, out = mortal.REGIONS / f"{land}_veins.md", {}
    for title, (line, where, *rows), _ in houses.blocks(file.read_text() if file.exists() else ""):
        strength, path, kind = line.split(" | ")
        town, km, by = where.split(" | ")
        at = atlas.beside(land, atlas.towns(land)[town]["at"], Random(title), (int(km), int(km)), away=True)
        one = out[title] = {key.lower(): value for key, value in (row.split(": ", 1) for row in rows)}
        one.update(title=title, strength=int(strength), path=path, kind=kind, town=town, by=by, at=at)
        if kind == "held":
            host, group, level, guard = one["host"].split(" | ")
            how, seat = one["seat"].split(" | ")
            # The beasts set feats of strength against their own, without entering a cultivator's ring.
            one.update(host=host, level=int(level), guard=guard, how="Athletics" if group == "beast" and how == "bout" else how, seat=seat)
        elif kind == "open":
            length, when = one["days"].split(" | ")
            count, contest = one["seats"].split(" | ")
            season = max((len(row["name"]), i) for i, row in enumerate(mortal.region(land)["year"]) if row["name"].lower() in when.lower())[1]
            start = season * days.SEASON + (days.SEASON - int(length) if "last evening" in when else 0)
            one.update(start=start, length=int(length), count=int(count), contest=contest, when=when)
        else:
            one["signs"] = one["signs"].split(" | ")
    return out


def here(scene):
    return every(scene.land["key"]).get(scene.place["name"])


def known(scene):
    sites = every(scene.land["key"])
    if not sites:
        return {}
    heard = wilds._heard(scene)
    return {title: one for title, one in sites.items() if one["kind"] != "hidden" or title in heard}


def state(world, title):
    return world.setting("veins", {}).get(title, {})


def save(world, title, **more):
    all = world.setting("veins", {})
    all.setdefault(title, {"season": world.now // DAY // days.SEASON}).update(more)
    world.set("veins", all)


def left(world, title, strength):
    row = state(world, title)
    return 40 * strength - (row.get("used", 0) if row.get("season") == world.now // DAY // days.SEASON else 0)


def turns(row):
    """A first breach leaves a trace. A second brings whoever followed it."""
    if row.get("owner") and not row.get("held"):
        if row.get("breaches", 0) < 2 and mortal.chance.randint(1, 20) + row["strength"] + row.get("traffic", 0) + len(row.get("told", [])) >= row.get("veil", 0):
            row["breaches"] = row.get("breaches", 0) + 1
        row.update(veil=max(0, row.get("veil", 0) - 1), traffic=0)
    row.update(season=row["season"] + 1, used=0)


def seasons(world):
    now, all = world.now // DAY // days.SEASON, world.setting("veins", {})
    changed = False
    for row in all.values():
        while row["season"] < now:
            turns(row)
            changed = True
    if changed:
        world.set("veins", all)


def window(scene, site):
    """Days left including today, or minus the days until the next opening."""
    year = len(scene.land["year"]) * days.SEASON
    day = (scene.world.now // DAY - site["start"]) % year
    return site["length"] - day if day < site["length"] else day - year


def admitted(scene, one, site):
    row, who = state(scene.world, site["title"]), one["id"]
    if site["kind"] == "hidden" and not row.get("held"):
        return not row.get("visitor") and who in [row.get("owner"), *row.get("friends", [])]
    return row.get("seats", {}).get(str(who), 0) > scene.world.now


def terms(scene, site, row):
    if row.get("held"):
        return f"{scene.world.thing(row['held'])['name']} holds it. A bout decides who keeps it."
    if site["kind"] == "held":
        return f"{site['host']} holds it. {site['guard']} {site['how'][:1].upper() + site['how'][1:]}. {site['seat']}"
    if site["kind"] == "open":
        left = window(scene, site)
        when = f"Open for {atlas.label(left)} more" if left > 0 else f"Opens in {atlas.label(-left)}"
        return f"{when}, {site['when']}. {site['count']} seats. {site['contest']}"
    if row.get("visitor"):
        return f"{scene.world.thing(row['visitor'])['name']} is here and wants it."
    return f"{scene.world.thing(row['owner'])['name']} keeps it." if row.get("owner") else "They know the way, and have not been there."


def helps(scene, site):
    """What the place does for whoever has come. A host takes nothing from somebody it can do nothing for, and says so."""
    out = f"It helps {PATH[site['path']]}."
    if not standing.suits(scene.actor["body"]["paths"], site["path"]):
        out += f" It does nothing for the path of {scene.actor['name']}" + (": they feel nothing here." if site["kind"] == "hidden" else ", and nobody here would sell them a seat: say so in plain words.")
    return out


def view(scene):
    all = scene.world.setting("veins", {})
    for title, site in known(scene).items():
        row, strength = all.get(title, {}), site["strength"]
        own = row.get("owner") == scene.actor["id"] and not row.get("held")
        hours = groves.walk(scene, site)
        yield {key: site[key] for key in ("title", "town", "by", "at", "about")} | {
            "rich": f"{RICH[strength]} of qi. It helps {PATH[site['path']]}",
            "terms": terms(scene, site, row), "here": site is here(scene), "walk": groves.took(hours) if hours else "",
            "veil": row.get("veil", 0) if own else None, "hours": left(scene.world, title, strength) if own else None}


def page(scene):
    if site := here(scene):
        row = state(scene.world, site["title"])
        seat = "They have a seat." if admitted(scene, scene.actor, site) else "They have no seat yet."
        hours = left(scene.world, site["title"], site["strength"])
        air = f"{helps(scene, site)} There are {hours} hours of rich qi left this season." if hours else "The qi here is spent until the next season."
        return f"{site['title']}. {terms(scene, site, row)} {seat} {air} " + (site["trouble"] if row.get("visitor") else "")
    if scene.leads:
        return ""
    near = atlas.near(scene)
    return " ".join(f"Near {one['town']}, {one['title']}, {one['by']}. {terms(scene, one, state(scene.world, one['title']))}" for one in every(scene.land["key"]).values() if one["town"] in near and one["kind"] != "hidden")


def arrive(scene, marks, site, hours=0):
    world, title, who = scene.world, site["title"], scene.actor["id"]
    if hours >= 24:
        scene.passes(world.now + hours * HOUR)
    elif hours:
        scene.on_time(marks, f"{hours} hours")
    seasons(world)
    place = wilds._place(scene, title, site["about"], site["at"], site["by"], vein=True)
    world.learns(scene.ids, place)
    scene.on_go(marks, title)
    pace.begins(scene, {})
    row, met = state(world, title), ""
    if site["kind"] == "hidden" and not row.get("held"):
        if not row.get("owner"):
            row.update(owner=who, strength=site["strength"], friends=[i for i in scene.ids if i != who])
            met = "They have found it first. Nobody else knows the way."
        row["traffic"] = row.get("traffic", 0) + len(scene.ids)
        row["told"] = sorted({*row.get("told", []), *scene.ids} - {row["owner"]})
        if row.get("breaches") and not row.get("trace"):
            row["trace"], met = True, mortal.chance.choice(TRACE)
        elif row.get("breaches") == 2:
            if not row.get("visitor"):
                name = re.match(r"[A-Z][\w’'-]*(?: [A-Z][\w’'-]*)*", site["trouble"])[0]
                row["visitor"] = world.add("person", name, site["trouble"].split(". ")[0] + ".", hidden=site["trouble"], place=place, region=scene.land["key"], data={"level": mortal.BEGIN[site["strength"] - 1]})
            world.learns(scene.ids, row["visitor"])
            world.learns([row["visitor"]], place)
            row["told"] = sorted({*row["told"], row["visitor"]})
            met = GUEST.format(**site)
        save(world, title, **row)
    return ARRIVE.format(**site, who=listed(scene.living), met=f"{met or terms(scene, site, row)} {helps(scene, site)}")


def goods():
    for grade, price in enumerate((50, 500, 5000, 25000), 1):
        yield treasures.made({"kind": "flags", "flags": grade, "name": f"{treasures.GRADES[grade]} Veiling Flags", "value_gt": price,
                              "text": "A set to hide a place rich in qi. Plant them round its edge. They stay there."})


def choices(scene):
    site, actor, world = here(scene), scene.actor, scene.world
    if not site or great.busy(scene):
        return {}
    title, who, coin = site["title"], actor["id"], actor["data"]["coin"] // 100
    if jungle.inside(scene):
        coin = 0
    row = state(world, title)
    if row.get("visitor"):
        return {"Talk them round": "Persuasion", "Frighten them off": "Intimidation", "Share it": "share", "Fight for it": "bout",
                "Let them keep it": "yield"} | ({f"Pay them {site['strength'] * 10} GT": "pay"} if coin >= site["strength"] * 10 else {})
    if site["kind"] == "hidden" and not row.get("held"):
        if row.get("owner") != who:
            return {}
        out = {"Hide it with brushwood": "Survival"}
        if "tianxia.aspect.formations" in actor["body"]["learned"]:
            out["Lay a formation"] = "Cultivation"
        for item in scene.items(who):
            if item["data"].get("treasure", {}).get("flags"):
                out["Plant " + item["name"]] = item
        if row.get("best", 0) > row.get("veil", 0) and coin >= site["strength"]:
            out[f"Renew with spirit-stone dust, {site['strength']} GT"] = "renew"
        return out
    if admitted(scene, actor, site) or not standing.suits(actor["body"]["paths"], site["path"]) or row.get("caught", {}).get(str(who)) == world.now // DAY:
        return {}
    if site["kind"] == "open":
        seats = sum(end > world.now for end in row.get("seats", {}).values())
        if window(scene, site) < 0 or seats >= site["count"]:
            return {}
        return {"Compete for a seat": "contest"}
    how = "bout" if row.get("held") else site["how"]
    out = {"Slip in unseen": "Stealth"}
    if not how.startswith("rent") or coin >= int(re.search(r"\d+", how)[0]):
        out[how[:1].upper() + how[1:]] = how
    return out


def deals(scene, words):
    """A secret changes hands where the two people meet. Knowing the way and having leave to sit are different things."""
    if not re.search(r"\b(tell|show|sell|give|allow|invite|share|let)\b", words, re.I):
        return {}
    out = {}
    for title, site in known(scene).items():
        if site["kind"] != "hidden" or not (site is here(scene) or roads.called(title, words)):
            continue
        row = state(scene.world, title)
        for other in [*scene.people(), *scene.living]:
            if other is scene.actor or other["id"] in row.get("told", []) and row.get("owner") != scene.actor["id"]:
                continue
            how = ["Tell"]
            if row.get("owner") == scene.actor["id"] and not (row.get("held") or row.get("visitor")):
                how += ["Invite", "Give"]
                if other["kind"] == "person" and other["id"] not in row.get("told", []):
                    how += ["Offer to sell to"]
            for verb in how:
                out[f"{verb} {other['name']} " + {"Tell": "the way to", "Invite": "to", "Give": "the keeping of", "Offer to sell to": "the keeping of"}[verb] + f" {title}"] = (site, other, verb)
    return out


def meant(scene, words):
    return {name: ("vein", f"{name} veil flags seat sneak hide share", "") for name in choices(scene)} | {
        name: ("vein", "tell show sell give allow invite share let", "") for name in deals(scene, words)}


def settle(scene, site, won, share=False):
    world, actor, title = scene.world, scene.actor, site["title"]
    row, who = state(world, title), actor["id"]
    if visitor := row.get("visitor") or row.get("held"):
        if won:
            save(world, title, owner=who, held=None, visitor=None, trace=False, breaches=0, friends=row.get("friends", []) + ([visitor] if share else []))
            if not share:
                world.change(visitor, place=None)
            return f"{actor['name']} keeps {title}. " + ("They share it." if share else "The other leaves.")
        save(world, title, held=visitor, visitor=None, seats={})
        return f"{world.thing(visitor)['name']} keeps {title}. It can be won back in a bout."
    if not won:
        return f"{actor['name']} has no seat."
    until = (world.now // DAY + window(scene, site)) * DAY if site["kind"] == "open" else world.now + DAY
    save(world, title, seats=row.get("seats", {}) | {str(who): until})
    return f"{actor['name']} has a seat " + ("until the place closes." if site["kind"] == "open" else "for a day.")


def act(scene, marks, choice, ask):
    world, actor, site = scene.world, scene.actor, here(scene)
    if deal := deals(scene, choice).get(choice):
        spot, other, verb = deal
        title, who = spot["title"], other["id"]
        row = state(world, title)
        world.learns([who], world.named(title, "place")["id"])
        row["told"] = sorted({*row.get("told", []), who})
        if verb == "Invite":
            row["friends"] = sorted({*row.get("friends", []), who})
        if verb in ("Give", "Offer to sell to"):
            row.update(owner=who, held=who if other["kind"] == "person" else None, friends=[], seats={})
            if row["held"]:
                world.change(who, place=world.named(title, "place")["id"])
        if verb == "Offer to sell to":
            standing.pay(scene, marks, 50 * spot["strength"], title, "GT")
        save(world, title, **row)
        return None, f"({choice}. It is done. They know the way from now on.)"
    how = choices(scene).get(choice)
    if not how:
        return None, ""
    title, who, roll = site["title"], actor["id"], None
    row, price = state(world, title), site["strength"]
    if site["kind"] == "hidden" and not (row.get("held") or row.get("visitor")):
        if isinstance(how, dict):
            marks.append(treasures.gone(world, how))
            veil = FLAGS[how["data"]["treasure"]["flags"]]
        elif how == "renew":
            standing.pay(scene, marks, -price, "spirit-stone dust", "GT")
            veil = row["best"]
        else:
            roll = mortal.staked(mortal.check(actor, how, 12), f"to hide {title}")
            veil = min(16, roll["total"]) if how == "Survival" else roll["total"] + 2 * actor["body"]["learned"]["tianxia.aspect.formations"]
        save(world, title, veil=veil, best=veil)
        scene.on_time(marks, "10 minutes")
        return roll, f"({actor['name']} worked for ten minutes to hide {title}. {choice}. Show how the way in looks to a passer-by now. The veil stands at {veil}.)"
    level = site.get("level", mortal.BEGIN[price - 1])
    if how == "contest":
        how = ask(CONTEST, site["contest"], RULE)
        if how == "wager" and actor["data"]["coin"] < price * 100:
            return None, f"(The wager is {price} GT. They cannot cover it.)"
    if how == "bout":
        foe = row.get("visitor") or row.get("held") or row.get("guard")
        if not foe:
            foe = world.add("person", site["host"], site["guard"], place=scene.place["id"], region=scene.land["key"], data={"level": level}) if site["kind"] == "held" else scene.stranger("a rival for the last seat", level, 18 + level)["id"]
            save(world, title, guard=foe)
        world.learns(scene.ids, foe)
        caves._faces(scene, title, scene.place["id"], world.thing(foe), False, "seat")
        return None, f"({actor['name']} faces {world.thing(foe)['name']} for {title}. A bout decides it. No blow falls yet.)"
    if how.startswith("rent"):
        standing.pay(scene, marks, -int(re.search(r"\d+", how)[0]), title, "GT")
    elif how == "service":
        scene.on_time(marks, "8 hours")
    elif how == "pay":
        standing.pay(scene, marks, -price * 10, title, "GT")
    elif how not in ("share", "yield"):
        roll = mortal.staked(scene.check("Insight" if how == "wager" else how, caves.HARD + level), f"a seat at {title}")
        if how == "wager":
            standing.pay(scene, marks, price if roll["passed"] else -price, "the wager", "GT")
        if how == "Stealth" and choice == "Slip in unseen" and not roll["passed"]:
            save(world, title, caught=row.get("caught", {}) | {str(who): world.now // DAY})
            return roll, CAUGHT.format(seat=site.get("seat", "They are put outside."))
    if choice == "Slip in unseen":
        save(world, title, seats=row.get("seats", {}) | {str(who): world.now + DAY})
        return roll, f"({actor['name']} slipped in unseen and has a day at {title}. The guard still holds it.)"
    end = settle(scene, site, roll["passed"] if roll else how != "yield", how == "share")
    deed = "They put in eight hours of work." if how == "service" else ""
    return roll, f"({actor['name']} at {title}. {choice}. {deed} {site.get('contest', site.get('seat', site['trouble']))} {end})"
