"""The crews outside the towns, their camps, their people and their work."""
from __future__ import annotations

from functools import lru_cache
from random import Random
import re

from . import atlas, houses, jungle, mortal
from .world import DAY

AGAIN = 10
SHARES = {"new hand": .5, "hand": 1, "old hand": 1.5, "second": 2, "boss": 3}
NEXT = {"new hand": (3, "hand"), "hand": (8, "old hand"), "old hand": (15, "second")}
PAGE = """THE CAMP OF {title}, {kind}. {they} Their law: {law}
{heads}{secret}"""
BREWS = "After the work {name} has done for the crew, {boss} and {second} have come to words before the whole crew. {now} They want to know which side {name} is on."
BOUT = "({name} calls {boss} out before all of {title}. They agree to one bout until one of them goes down. Whoever wins leads the crew. {fight})"
LEFT = "({name} has left {title}. Tell how the others hear of it and what they make of it.{enemy})"


@lru_cache(maxsize=None)
def every(land: str) -> dict[str, dict]:
    from . import forbidden
    out = {}
    edges = {one["clan"]: one["at"] for one in forbidden.every(land).values() if "opens" not in one}
    for block in re.split(r"^## ", (mortal.REGIONS / f"{land}_bands.md").read_text(encoding="utf-8"), flags=re.M)[1:]:
        head, *work = block.split("### ")
        title, what, *lines = head.strip().splitlines()
        kind, how, town, country, levels, boss = what.split(" | ")
        level, path = boss.split()
        one = {key.lower(): value for key, value in (line.split(": ", 1) for line in lines if line)}
        jobs = {}
        for name, (where, about), wrongs in houses.blocks("## " + "## ".join(work)):
            place, hours, danger = where.split(" | ")
            jobs[name] = {"title": name, "place": place, "hours": int(hours), "danger": int(danger), "about": about, "wrongs": wrongs, "who": ""}
        at = edges.get(title) or atlas.beside(land, atlas.towns(land)[town]["at"], Random(title), (40, 160))
        out[title] = one | {"title": title, "kind": kind, "force": how == "force", "town": town, "country": country, "levels": list(map(int, levels.split())), "level": int(level),
                            "rim": title in edges, "path": {"body": "Body Refining", "qi": "Qi Cultivation", "spirit": "Spirit Awakening", "chakra": "Chakra"}[path], "at": at, "jobs": jobs}
    return out


def here(scene) -> dict | None:
    place = scene.world.thing(scene.world.town(scene.place["id"]))
    if title := place["data"].get("band"):
        return every(scene.land["key"])[title]


def of(one: dict) -> str:
    return one["data"].get("crew", {}).get("title", "")


def heads(world, title: str) -> dict:
    return world.setting("crews")[title]


def lost(world, who: int) -> None:
    """Death anywhere, or a hand walking out. The old second stands in if the one named over them goes."""
    crews = world.setting("crews", {})
    for title, row in crews.items():
        if who not in (row["boss"], row["second"], row["deputy"]):
            continue
        if who == row["deputy"]:
            row["deputy"] = None
        if who == row["boss"]:
            row.update(boss=row["second"], second=None, since=world.now)
            if (boss := world.thing(row["boss"])) and boss["kind"] == "player":
                boss["data"]["crew"]["rank"] = "boss"
                world.change(boss["id"], data=boss["data"])
            world.happened(f"{boss['name']} leads {title} now." if boss else f"{title} have broken up.", place=row["camp"], region=row["land"], reach="region", about=[who])
        if not row["second"] or row["second"] == who:
            row["second"] = row["deputy"] if row["deputy"] != row["boss"] else None
        world.set("crews", crews)


def page(scene) -> str:
    if not (crew := here(scene)):
        return ""
    row = heads(scene.world, crew["title"])
    if not row["boss"]:
        return f"{crew['title']} have broken up. They give no work here any more."
    lines = []
    for rank in ("boss", "second"):
        if one := scene.world.thing(row[rank]):
            lines.append(f"{rank.capitalize()}: {one['name']}, a player's character." if one["kind"] == "player" else f"{rank.capitalize()}: {one['name']}. {one['about']} Secret: {one['hidden']}")
    if bandsman := scene.actor["data"].get("crew"):
        lines.append(f"{scene.actor['name']} is {bandsman['rank']} of {bandsman['title']}.")
    return PAGE.format(**crew, heads="\n".join(lines), secret=f"\nSecret: {crew['now']}" if not row.get("told") and row["second"] == row["deputy"] and row["second"] else "")


def takes(scene, title: str) -> bool:
    """Nobody is tried twice within a few days, nor by a boss who hates them."""
    from . import fight
    world, one = scene.world, scene.actor
    boss = heads(world, title)["boss"]
    return bool(boss) and one["data"].get("tried", {}).get(title, 0) <= world.now and world.bond(boss, one["id"]) > fight.HATE


def test(scene, crew: dict) -> dict:
    title = crew["title"]
    return {"title": f"Join {title}", "own": "crew", "what": title, "place": crew["camp"].partition(" | ")[0], "danger": 2, "hours": 4, "who": "",
            "about": crew["in"].format(name=scene.actor["name"]), "wrongs": [wrong for job in crew["jobs"].values() for wrong in job["wrongs"]]}


def mate(scene, title: str, joining: bool) -> dict:
    """The second tries a new hand. For the work they go out in pairs, the same few faces."""
    world, row, crew = scene.world, heads(scene.world, title), every(scene.land["key"])[title]
    if joining and (second := world.thing(row["second"])) and second["kind"] == "person":
        return second
    hands = world.things("kind='person' AND place=? AND state='' AND json_extract(data,'$.hand')=?", row["camp"], title)
    if len(hands) >= 3 or hands and mortal.chance.random() < .5:
        return mortal.chance.choice(hands)
    return scene.stranger(crew["they"], mortal.chance.randint(*crew["levels"]), mortal.chance.randint(18, 50), row["camp"], band=title, hand=title)


def leaves(scene, marks: list[dict], _="") -> str:
    world, one = scene.world, scene.actor
    title = one["data"].pop("crew")["title"]
    one["data"].setdefault("tried", {})[title] = world.now + AGAIN * DAY
    lost(world, one["id"])
    row, enemy = heads(world, title), ""
    if every(row["land"])[title]["force"] and (boss := world.thing(row["boss"])):
        world.feels(boss["id"], one["id"], -13, f"walked out on {title}")
        enemy = f" {boss['name']} is their enemy now."
    marks.append({"type": "gone", "text": f"{one['name']} has left {title}.{enemy}"})
    return LEFT.format(name=one["name"], title=title, enemy=enemy)


def joined(scene, title: str, done: bool) -> list[dict]:
    one, world, marks = scene.actor, scene.world, []
    if not done:
        one["data"].setdefault("tried", {})[title] = world.now + AGAIN * DAY
        return [{"type": "gone", "text": f"{title} will try you again in {AGAIN} days"}]
    if of(one):
        leaves(scene, marks)
    one["data"]["crew"] = {"title": title, "rank": "new hand", "jobs": 0}
    return marks + [{"type": "got", "text": f"{one['name']} is one of {title} now"}]


def served(scene, marks: list[dict], job: str) -> None:
    world, one = scene.world, scene.actor
    has, crews = one["data"]["crew"], world.setting("crews")
    row = crews[has["title"]]
    has["jobs"] += 1
    if job not in row["done"] and len(row["done"]) < 5:
        row["done"].append(job)
        world.set("crews", crews)
    marks += rises(scene)


def rises(scene) -> list[dict]:
    """Some have done the work before they have the strength for it."""
    world, one = scene.world, scene.actor
    if one["state"] or not (has := one["data"].get("crew")) or has["rank"] not in NEXT or scene.leads:
        return []
    needed, rank = NEXT[has["rank"]]
    if has["jobs"] < needed:
        return []
    crews = world.setting("crews")
    row = crews[has["title"]]
    if not row["boss"]:
        return []
    if rank == "second":
        old = world.thing(row["second"])
        if old and (old["kind"] == "player" or one["body"]["level"] < old["data"]["level"]):
            return []
        if old:
            world.feels(old["id"], one["id"], -2, f"took their place as second of {has['title']}")
            world.note(old["id"], f"{one['name']} took their place as second of {has['title']}")
        row["second"] = one["id"]
        world.set("crews", crews)
    has["rank"] = rank
    return [{"type": "got", "text": f"{world.thing(row['boss'])['name']} names {one['name']} {rank} of {has['title']}"}]


def brews(scene) -> dict | None:
    if (has := scene.actor["data"].get("crew")) and has["jobs"] >= 3 and (crew := here(scene)) and crew["title"] == has["title"]:
        row = heads(scene.world, has["title"])
        if not row.get("told") and row["second"] and row["second"] == row["deputy"]:
            return {"crew": has["title"], "text": BREWS.format(name=scene.actor["name"], now=crew["now"], **{rank: scene.world.thing(row[rank])["name"] for rank in ("boss", "second")})}


def rival(scene, title: str) -> dict | None:
    """The boss, for their second to call out. One who is played has to be there."""
    row = heads(scene.world, title)
    if row["second"] == scene.actor["id"] and row["boss"]:
        boss = scene.world.thing(row["boss"])
        return boss if boss["kind"] == "person" else next((each for each in scene.living if each["id"] == boss["id"]), None)


def challenge(scene, marks, _) -> str:
    from . import fight
    one, title = scene.actor, of(scene.actor)
    if not (crew := here(scene)) or crew["title"] != title or not (boss := rival(scene, title)):
        return ""
    told = fight.begins(scene, [[one], [boss]], "bout", True)
    if now := scene.party["data"].get("fight"):
        now["crew"] = title
    return BOUT.format(name=one["name"], boss=boss["name"], title=title, fight=told)


def won(scene, marks, title: str, winner: dict) -> str:
    world, crews = scene.world, scene.world.setting("crews")
    row = crews[title]
    if row["second"] != winner["id"]:
        return ""
    if old := next((one for one in scene.living if one["id"] == row["boss"]), None):
        old["data"]["crew"]["rank"] = "old hand"
    row.update(boss=winner["id"], second=row["deputy"], since=world.now)
    world.set("crews", crews)
    winner["data"]["crew"]["rank"] = "boss"
    text = f"{winner['name']} leads {title} now."
    marks.append({"type": "got", "text": text})
    world.happened(text, place=row["camp"], region=row["land"], reach="region", about=scene.ids)
    return " " + text


def shares(scene) -> list[dict]:
    """The same weeks pass for a boss whose player is away."""
    from . import purse
    world, marks = scene.world, []
    crews = world.setting("crews", {})
    for title, row in crews.items():
        if not row["boss"] or "since" not in row or (weeks := (world.now - row["since"]) // (7 * DAY)) < 1:
            continue
        boss = world.thing(row["boss"])
        if boss["kind"] != "player":
            continue
        crew = every(row["land"])[title]
        pay = purse.wages(crew["levels"][-1], purse.PAY)
        gold = weeks * sum(pay[job["danger"]] for job in crew["jobs"].values()) / 10  # each of their jobs once a week
        if row["land"] == "jungle":
            jungle.share(scene, marks, boss, f"as leader of {title}")
        elif boss["id"] in scene.ids:
            scene.on_coin(marks, boss["name"], f"+{gold:g} GT", f"as boss of {title}")
        else:
            boss["data"]["coin"] += round(gold * mortal.COINS["GT"])
            world.change(boss["id"], data=boss["data"])
        row["since"] += weeks * 7 * DAY
        world.set("crews", crews)
    return marks


def view(scene) -> dict | None:
    if not (has := scene.actor["data"].get("crew")):
        return None
    rank, row = has["rank"], heads(scene.world, has["title"])
    next_ = ""
    if not row["boss"]:
        next_ = "The crew has broken up."
    elif rank in NEXT:
        count, ahead = NEXT[rank]
        left = max(0, count - has["jobs"])
        next_ = f"Next rank: {ahead}, after {left} more job{'s' * (left != 1)}."
        if ahead == "second" and (old := scene.world.thing(row["second"])):
            next_ += f" You must reach level {old['data']['level']}." if old["kind"] == "person" else f" {old['name']} holds the place."
    elif rank == "second":
        next_ = "Call the boss out before the crew. Win one bout and you lead." if rival(scene, has["title"]) else f"{scene.world.thing(row['boss'])['name']} leads, and has to be here to be called out."
    else:
        next_ = "You have a tenth of the crew's earnings every week."
    return has | {"share": SHARES[rank], "next": next_, "rival": rank == "second" and bool(rival(scene, has["title"]))}
