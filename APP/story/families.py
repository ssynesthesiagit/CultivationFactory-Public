"""The small houses of a town and the people who cultivate there alone."""
from __future__ import annotations

from functools import lru_cache

from . import atlas, dao, houses, mortal, roads
from .world import DAY, plain

PAGE = """SMALL HOUSES AND LONE CULTIVATORS IN {town}. Bring them in by name where they have business.
{names}
{full}"""
HOUSE = """{title}, {path}. {house} Head at level {high}: {head} Other at level {low}: {other} The last part of each is a secret.
What they hold: {holds} {when}"""
PRESSES = "What presses them, one step further each season ({step} of {year} have passed). Let a neighbour speak of it. The end is still to come: {presses}"
OVER = "This has happened. Tell what remains, not the old life: {presses}"
TALK = ("What trouble has come to {title}?", "{title} are in trouble, and it is getting worse.", "{title} cannot hold out much longer.", "It may be the last season for {title}.", "What people feared for {title} has come to pass.")
ASK = "{title} trust {name}. In private they offer this errand and say what they will give: {wants}"
RECORD = "HELPED | name of the small house or lone cultivator | what actually changed their fortunes (only if somebody put a stop to what pressed them, not for agreeing to help)"


@lru_cache(maxsize=None)
def every(land: str) -> dict[str, dict]:
    file = mortal.REGIONS / f"{land}_families.md"
    out = {}
    for title, (line, *rows), _ in houses.blocks(file.read_text(encoding="utf-8") if file.exists() else ""):
        town, levels, path, trade = line.split(" | ")
        one = {key.lower(): value for key, value in (row.split(": ", 1) for row in rows)}
        out[title] = one | {"title": title, "town": town, "trade": trade, "levels": list(map(int, levels.split())),
                            "path": {"qi": "Qi Cultivation", "body": "Body Refining", "spirit": "Spirit Awakening", "chakra": "Chakra"}[path]}
    return out


def town(scene) -> str:
    name = scene.city.get("title") or ("" if scene.out else scene.land["map"]["town"])
    return "" if name in scene.world.setting("ruins", []) else name


def here(scene) -> list[dict]:
    at = town(scene)
    return [one for one in every(scene.land["key"]).values() if one["town"] == at]


def season(world, day: int) -> int:
    """The first places date from the afternoon the world began, whatever season that was."""
    start = world.one("SELECT at FROM thing WHERE kind='place' ORDER BY id LIMIT 1")["at"] // DAY
    return (day - start) // atlas.SEASON


def goes_on(world, land: dict, lived: int, today: int) -> None:
    """Time runs even in towns nobody has visited. Where people have met them the news travels too."""
    key, step = land["key"], min(atlas.YEAR, season(world, today))
    if step <= 0 or season(world, lived) >= step:
        return
    helped = world.setting("helped", {})
    for title, ids in _people(world, key).items():
        if title in helped:
            continue
        one = every(key)[title]
        text = TALK[step * 4 // atlas.YEAR].format(title=title)
        world.happened(text, place=roads._same(world, "place", key, one["town"])["id"], region=key, reach="town", about=ids, at=today * DAY)


def _people(world, key: str) -> dict[str, list[int]]:
    out = {}
    for row in world.rows("SELECT id, json_extract(data,'$.family') AS family FROM thing WHERE kind='person' AND region=? AND family IS NOT NULL", key):
        out.setdefault(row["family"], []).append(row["id"])
    return out


def _detail(scene, one: dict) -> str:
    world, title = scene.world, one["title"]
    step = season(world, world.now // DAY)
    if change := world.setting("helped", {}).get(title):
        when = f"What changed: {change}"
    else:
        when = (OVER if step >= atlas.YEAR else PRESSES).format(step=step, year=atlas.YEAR, **one)
    return HOUSE.format(**one, when=when, low=one["levels"][0], high=one["levels"][1])


def page(scene) -> str:
    if not (local := here(scene)):
        return ""
    week = scene.world.now // DAY // 7
    names = "\n".join(f"{one['title']}: {one['trade']}" for one in local)
    offers = [ASK.format(title=title, name=scene.actor["name"], wants=job["about"]) for title, job in asks(scene).items()]
    return PAGE.format(town=local[0]["town"], names=names, full="\n".join([_detail(scene, local[week % len(local)]), *offers]))


def asked(scene, words: str) -> list[str]:
    """Whoever asks after somebody else gets their page too."""
    local, said = here(scene), plain(words + " " + scene.last)
    return [_detail(scene, one) for i, one in enumerate(local) if i != scene.world.now // DAY // 7 % len(local)
            and any(plain(one[key].partition(" | ")[0]) in said for key in ("title", "head", "other"))]


def met(scene, prose: str) -> None:
    """When either appears, both live here. Hearing of one does not give away the other."""
    world, key, said = scene.world, scene.land["key"], plain(prose)
    for one in here(scene):
        pair = [one[who].split(" | ") for who in ("head", "other")]
        if not any(plain(name) in said for name, *_ in pair):
            continue
        for (name, looks, secret), level in zip(pair, reversed(one["levels"])):
            old = roads._same(world, "person", key, name)
            if old and "family" in old["data"]:
                continue
            place = scene.place if plain(name) in said else roads._same(world, "place", key, one["town"])
            data = {"family": one["title"], "level": level, "path": one["path"], "dao": mortal.chance.choice(dao.common(key))}
            if old:
                world.change(old["id"], about=looks, hidden=secret, data=old["data"] | data)
            else:
                world.add("person", name, looks, hidden=secret, region=key, place=place["id"], data=data)


def asks(scene) -> dict[str, dict]:
    """An errand offered in person, for real help or trust earned over time."""
    world, one = scene.world, scene.actor
    near = [each for each in scene.people() if "family" in each["data"]]
    if not near or scene.leads or season(world, world.now // DAY) >= atlas.YEAR:
        return {}
    out, helped = {}, world.setting("helped", {})
    for each in near:
        title = each["data"]["family"]
        bond = world.bond(each["id"], one["id"])
        if title in helped or title in one["data"].get("served", []) or bond < 2:
            continue
        family = every(scene.land["key"])[title]
        out[title] = {"title": title, "own": "family", "what": title, "who": each["name"], "place": scene.place["name"], "hours": 4, "danger": 1,
                      "about": family["wants"], "how": family["wants"], "wrongs": [family["presses"]]}
    return out


def changed(scene, title: str, what: str) -> None:
    world, key = scene.world, scene.land["key"]
    helped = world.setting("helped", {})
    if title not in helped and season(world, world.now // DAY) < atlas.YEAR:
        world.set("helped", helped | {title: what})
        ids = _people(world, key).get(title, [])
        for person in ids:
            world.feels(person, scene.actor["id"], 2, what)
        world.happened(f"{title}: {what}", place=scene.place["id"], region=key, reach="town", about=[*scene.ids, *ids])


def done(scene, title: str, won: bool) -> list[dict]:
    if won:
        changed(scene, title, f"{scene.actor['name']} did what they asked and saw them through their trouble.")
    return [{"type": "done" if won else "gone", "text": f"{title}: {'you did what they asked' if won else 'the errand came to nothing'}"}]
