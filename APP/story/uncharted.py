"""Draw a dungeon for the game master. The world keeps the drawn floor and the ordinary cave record of play."""
from random import Random

import dungeons
from . import atlas, beasts, dao, treasures

NEW = dict(title="an uncharted dungeon", Told="There is a passage under the town.", Mouth="Steps lead out of the light.", jobs=[], floors=[{}])


def generate(scene, style="", *, seed=None, size=10, difficulty=None):
    """Open an entrance here and return the entire private plan. No choices are required from the GM."""
    land, world = scene.land["key"], scene.world
    at, place = atlas.where(scene), world.town(scene.place["id"])
    town = at.get("title", scene.land["map"]["town"])
    level = scene.place["data"].get("level", at.get("level", 1))
    seed = str(seed if seed is not None else f"{world.seed}/{land}/{place}")
    styles = dungeons.STYLES
    if style and style not in styles:
        words = style.casefold()
        style = next(k for k, v in styles.items() if k in words or v["name"].casefold().removeprefix("the ") in words)
    elif not style:
        style = Random(seed).choice([k for k in dungeons.WRITTEN if styles[k]["land"] == land])
    difficulty = difficulty or scene.place["data"].get("difficulty", "standard")
    plan = dungeons.generate(style, seed, level, size, difficulty, plot="slay_the_keeper",
                             heroes=len(scene.living), challenges=styles[style]["challenges"])
    base = title = f"{plan['title']} at {town}"
    site = dict(place=place, town=town, floor=plan)
    with world.saving():
        sites = world.setting("dungeons", {})
        number = 1
        while title in sites and sites[title] != site:
            number += 1
            title = f"{base} ({number})"
        sites[title] = site
        world.set("dungeons", sites)
    return plan | {"title": title}


def sites(scene):
    now = scene.world.setting("dungeons", {})
    if not now:
        return []
    here = scene.world.town(scene.place["id"])
    return [entrance(title, site) for title, site in now.items() if site["place"] == here]


def entrance(title, site):
    plan = site["floor"]
    here = dict(name=plan["title"], level=plan["level"], Feel=plan["about"], Breath="any | The air draws steadily inwards.")
    return dict(title=title, town=site["town"], Told=plan["about"], Mouth=NEW["Mouth"], jobs=[], floors=[here],
                Law="Keep unsearched places and answers to yourself.", plan=plan)


def net(plan):
    rooms, rounds, all_rooms = {}, {}, plan["rooms"]
    first = plan["entrance"]
    for key in sorted(all_rooms, key=lambda k: k != first):
        room = all_rooms[key]
        name = room["name"]
        ways = {all_rooms[to]["name"]: (direction, f"They go {direction.lower()}.", 10, "secret" if direction in room["hidden"] else "")
                for direction, to in room["exits"].items()}
        through = room["challenge"]
        here = rooms[name] = dict(floor=1, ways=ways, goods=[], See=room["text"], Look="", source=room,
                                  ground=room["plan"] | {"dungeon_style": plan["style"]}, stash=room["stash"], find=room["find"], x=room["x"], y=room["y"])
        if through:
            here.update(Stop=through["text"], Through=through["answer"] + " (" + " or ".join(through["skills"]) + ")",
                        Take=room["find"] or f"A token from {plan['title']}.")
        for i, foe in enumerate(room["foes"]):
            aim = "Defend the feeding ground." if foe["role"] == "hunter" else "Sworn to " + plan["aim"] + "."
            rounds[f"{key}/{i}"] = dict(about=aim, trace="Movement carries through the passage.", level=foe["level"],
                                        animal=foe.get("animal", ""), floor=1, route=[name], foe=foe)
    return rooms, rounds


def outfit(world, foe, data):
    from dungeons import tokens
    data["dungeon_token"] = tokens.key(foe)
    if "animal" in foe:
        data.update(beast=foe["build"], eats=beasts.kind(foe["animal"])["eats"])
        return []
    from . import body
    rules = world.bodies.state.creation.rules()
    draft = dungeons.draft(rules, foe)
    path = next(path for path in dao.PATHS if body._id(path) == draft["choices"]["path"][0])
    data.update(dao=foe["aspect"], path=path, draft=draft)
    return treasures.rolled(draft, rules.menus.treasures)


def facts(crawl, paths):
    """Private notes for this room. Unseen exits never go in the list of ways."""
    room, name = crawl.room, crawl.name
    if name not in crawl.state["searched"]:
        secret = [f"{way[0]} to {to}" for to, way in room["ways"].items() if to not in paths]
        if room["stash"]:
            secret.append(room["stash"])
        if secret:
            yield "Secret until searched: " + ", ".join(secret) + "."
    if "Stop" in room and name not in crawl.state["opened"]:
        yield "Answer for you alone: " + room["Through"]
    if room["find"] and name not in crawl.state["searched"] and name not in crawl.state["opened"]:
        yield "Find after success: " + room["find"] + "."
