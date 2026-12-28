"""Inside the great cities: their markets, people, games and the powers that live under the ruling house (regions/cities/<land>/<town>.md)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import re

from . import houses

FOLDER = houses.FOLDER.parent / "cities"


def read(file: Path) -> dict:
    """One page, with places and people as in a land's file and schemes as in its book of plots."""
    parts = houses.parts(file)
    rich, people, games = {}, [], []
    for name, rows, _ in houses.blocks(parts["Powers"]):
        line, about, secret, against, friend = rows
        kind, trade, head, level = line.split(" | ")
        rich[name] = {"kind": kind, "trade": trade, "head": head, "level": int(level), "about": about, "secret": secret.removeprefix("Secret: "),
                      "against": against.removeprefix("Against: ").split(" | "), "with": friend.removeprefix("With: ").split(" | ")}
    for name, place, about, wants, *more in houses._rows(parts["People"]):
        person = {"name": name, "at": place, "about": about, "wants": wants}
        for word, _, rest in (each.partition(" ") for each in more):
            if word == "wares":
                person["wares"], person["grade"] = map(int, rest.split())
            else:
                person["is"] = rest  # which people of creatures/peoples.json they belong to
        people.append(person)
    for title, (line, how), bets in houses.blocks(parts.get("Tables", "")):
        place, low, high = line.split(" | ")
        games.append({"title": title, "at": place, "low": int(low), "high": int(high), "how": how,
                      "bets": [(what, float(pay), float(chance)) for what, pay, chance in (bet.split(" | ") for bet in bets)]})
    return houses.said(parts["City"]) | {"places": dict(houses._rows(parts["Places"])), "people": people, "powers": rich, "tables": games,
            "goings": [line for line, in houses._rows(parts["Goings"])], "schemes": [houses.scheme(*block) for block in houses.blocks(parts["Schemes"])],
            "matters": {text: ways for text, _, ways in houses.blocks(parts["Matters"])}, "road": [line for line, in houses._rows(parts.get("Road", ""))]}


@lru_cache(maxsize=1024)
def key(name: str) -> str:
    """Match The Khan's Tents to khans-tents, with or without the apostrophe."""
    return re.sub(r"\W+", "", name.removeprefix("The ").lower())


@lru_cache(maxsize=None)
def files(region: str) -> dict[str, Path]:
    """Which towns can have a scheme of their own, without reading their pages."""
    return {key(file.stem): file for file in (FOLDER / region).glob("*.md")}


@lru_cache(maxsize=None)
def _page(file: Path) -> dict:
    return read(file)


def get(region: str, town: str) -> dict:
    file = files(region).get(key(town))
    return _page(file) if file else {}


def here(scene) -> dict:
    """The school and its town are separate places in the world, but share a city page."""
    land = scene.land
    town = scene.world.thing(scene.world.town(scene.place["id"]))["name"]
    return get(land["key"], land["map"]["town"] if town == land["sect"] else town)


def roots(scene, city: dict) -> tuple[int, int | None]:
    """The places under which to find this town's people, streets and news."""
    if city and city["name"] == scene.land["map"]["town"]:
        town, school = city["name"], scene.land["sect"]
        ids = {row["name"]: row["id"] for row in scene.world.rows("SELECT name,id FROM thing WHERE kind='place' AND region=? AND name IN (?,?)", scene.land["key"], town, school)}
        return ids[town], ids[school]
    return scene.world.town(scene.place["id"]), None


def today(world, region: str, town: str) -> dict[str, dict]:
    """Each power, with whoever heads it and all the trades it still holds."""
    rich = get(region, town)["powers"]
    now = world.setting(f"city {region} {town}", {})
    out = {name: one | now.get(name, {}) | {"holds": []} for name, one in rich.items()}
    for name, one in out.items():
        out[one.get("owner", name)]["holds"].append(one["trade"])
    return out


def changes(world, region: str, data: dict, head: str = "") -> None:
    key, other = f"city {region} {data['town']}", data["other"]
    now = world.setting(key, {})
    now[other] = now.get(other, {}) | ({"head": head} if head else {"owner": data["one"]})
    world.set(key, now)


def people(world, region: str, town: str) -> list[dict]:
    """A new head takes the old one's seat, even when nobody has been there yet."""
    city = get(region, town)
    people = {one["name"]: one for one in city["people"]}
    for name, one in today(world, region, town).items():
        old, head = city["powers"][name]["head"], one["head"]
        people[old] = people[old] | {"level": one["level"]}
        if old != head:
            known, now = people.get(head, {"name": head, "about": ""}), f"Now at the head of the {name.removeprefix('The ')}."
            people[head] = known | {"at": people[old]["at"], "about": f"{known['about']} {now}".strip(), "level": one["level"]}
    return list(people.values())


def trades(rich: dict) -> dict[str, str]:
    return {name: ", ".join(one["holds"]) or f"lost {one['trade']}" for name, one in rich.items()}


def card(world, region: str, town: str) -> dict:
    city = get(region, town)
    return {"trades": city["trades"], "holds": trades(today(world, region, town))} if city else {}


def page(scene, town: str, plots: list[dict]) -> str:
    """Who matters here: those whose people are present and those whose schemes are showing."""
    region = scene.land["key"]
    if not get(region, town):
        return ""
    rich = today(scene.world, region, town)
    here = {one["name"] for one in scene.people()}
    near = [name for name, one in rich.items() if one["head"] in here]
    near += [plot["data"][side] for plot in plots if plot["data"]["home"] == town for side in ("one", "other")]
    if not near:
        near.append(next(iter(rich)))
    near.append(rich[near[0]]["against"][0])
    short = f"THE RICH OF {town}. " + "; ".join(f"{name}: {trade}" for name, trade in trades(rich).items()) + "."

    def detail(name: str, why: bool, brief: bool) -> str:
        one = rich[name]
        past = f"Poorer now and angry with {one['owner']}. Before they lost {one['trade']}: " if "owner" in one else ""
        terms = " ".join(f"{side.title()}: {one[side][0]}." + (f" {one[side][1]}" if why else "") for side in ("against", "with"))
        about = one["about"].partition(". ")[0].rstrip(".") + "." if brief else one["about"]
        return f"{name} ({one['kind']}, headed by {one['head']}). {past}{about} {terms} Secret: {one['secret']}"

    two = list(dict.fromkeys(near))[:2]
    for why, brief in ((True, False), (False, False), (False, True)):
        full = "\n" + "\n".join([short, *(detail(name, why, brief) for name in two)])
        if len(full.split()) <= 300:
            break
    return full
