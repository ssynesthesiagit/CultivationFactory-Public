"""Roads learned by heart. Hearing the name of a town and knowing the turns to it are two different things."""
from __future__ import annotations

from functools import lru_cache
import re

from . import atlas, bands, houses, mortal

LOSS = " The sea took the ship and all they owned. Show how they came out of the water with only their clothes and the one treasure they held on to."
RECORD = """LANE | town at the end of the road | pupil's name (or guide's for escort) | pilot, other or escort. Only when the whole verse has just been taught (pilot for the agreed price, other for another source or a friend), or somebody who knows it has agreed to guide them once (escort). A name, an offer or a scrap of verse teaches nothing."""
LEARN = """ROADS LEARNED BY HEART. A town's name gives away no turns. The pilot needs both the money and what else they ask, in hand or promised if it is a service. Count the price only when the lesson is given. Whoever finds the other source can learn from it instead. When someone learns or recites a road give the verse word for word. A person who knows it can teach or sell it. Never give away a verse on request alone. Keep secrets and other sources to yourself until found."""
TURN = """They have reached the last turn for {title}. {guide} Give this verse in full, word for word: {road}
Make the last warning real and immediate: {warning}. Show the marks and what the fatal mistake would do. Leave the choice to {name} at the helm. Stop before the turn. They have not arrived."""
JUDGE = """At the last turn of a journey, compare what the player does with the directions. SAFE if they follow the verse or avoid the danger another sound way. FATAL only if they deliberately do the very thing they were plainly warned could kill them. Otherwise OTHER."""
BOAT = re.compile(r"\b(boat|skiff|dinghy|sampan|canoe|rowboat|cutter|outrigger)\b", re.I)


@lru_cache(maxsize=None)
def every(land: str) -> dict:
    file = mortal.REGIONS / f"{land}_lanes.md"
    out = {}
    if file.exists():
        for title, rows, _ in houses.blocks(file.read_text(encoding="utf-8")):
            lane = dict(row.split(": ", 1) for row in rows)
            pilot, looks, secret, town = lane["Pilot"].split(" | ")
            price = re.search(r"(\w+) (?:GT|gold taels?)", lane["Asks"])[1]
            gold = int(price) if price.isdigit() else "zero one two three four five six seven eight nine ten".split().index(price)
            out[title] = lane | {"pilot": pilot, "looks": looks, "secret": secret, "town": town, "price": gold * mortal.COINS["GT"]}
    return out


def boat(scene) -> dict | None:
    return next((item for one in scene.living for item in scene.items(one["id"]) if BOAT.search(item["name"])), None)


def knows(one: dict, land: str, title: str) -> bool:
    data = one["data"]
    crew = bands.of(one) or data.get("band")
    return (title in data.get("lanes", {}).get(land, {}) or
            crew and bands.every(land).get(crew, {}).get("town") == title or
            data.get("house") and data["sect"].partition("/")[0] == land and mortal.region(data["sect"])["map"]["town"] == title or
            every(land).get(title, {}).get("pilot") == one["name"])


def guide(scene, title: str) -> str:
    key = scene.land["key"]
    return next((one["name"] for one in scene.living if knows(one, key, title)), scene.party["data"].get("guides", {}).get(title, ""))


def learn(one: dict, land: str, title: str, marks: list) -> None:
    known = one["data"].setdefault("lanes", {}).setdefault(land, {})
    if title not in known:
        known[title] = every(land)[title]["Road"]
        marks.append({"type": "done", "text": f"{one['name']} knows the road to {title}: {known[title]}"})


def belongs(scene, marks: list) -> None:
    land = scene.land["key"]
    if routes := every(land):
        for one in scene.living:
            for title in routes:
                if knows(one, land, title):
                    learn(one, land, title, marks)


def taught(scene, marks, title, pupil, source):
    land = scene.land["key"]
    lane = every(land).get(title)
    if not lane:
        return
    if source == "escort":
        scene.party["data"].setdefault("guides", {})[title] = pupil
        return
    one = scene._who(pupil)
    if not one or knows(one, land, title):
        return
    if source == "pilot":
        if here(scene) != lane["town"] or one["data"]["coin"] < lane["price"]:
            return
        scene.party["data"]["unrecorded"]["settled"].append("COIN")
        scene.on_coin(marks, one["name"], f"-{lane['price']} CC", f"to {lane['pilot']} for the road to {title}")
    learn(one, land, title, marks)


def here(scene) -> str:
    return atlas.where(scene).get("title", scene.land["map"]["town"])


def page(scene, words: str = "") -> str:
    key = scene.land["key"]
    if not (routes := every(key)):
        return ""
    now = here(scene)
    out = []
    for title, lane in routes.items():
        if words:
            if not any(name.lower() in words.lower() for name in (title, lane["pilot"])):
                continue
        elif lane["town"] != now:
            continue
        out.append(f"To {title}. {lane.get('Hidden', lane.get('Open'))} {lane['pilot']} at {lane['town']}: {lane['looks']} {lane['Asks']} Secret: {lane['secret']} Other source: {lane['Else']} Verse: {lane['Road']}")
    if words:
        return "\n".join(out)
    known = [title for title in routes if guide(scene, title)]
    return "\n".join([LEARN, f"The party can follow the roads to {', '.join(known) or 'nowhere yet'}.", *out])


def view(one: dict) -> list:
    return [{"name": title, "about": verse} for book in one["data"].get("lanes", {}).values() for title, verse in book.items()]


def hand(one):
    return max(("Survival", "Sleight of Hand"), key=lambda key: mortal.able(one, key)[2])


def blocked(scene, title, how, has_boat, fare):
    if how == atlas.CONVOY and any(one["data"]["coin"] < fare for one in scene.living):
        return "The convoy wants the full fare in advance."
    lane = every(scene.land["key"]).get(title, {})
    if "Hidden" in lane:
        if not guide(scene, title):
            return "You need the verse or somebody who knows it."
        if how != (atlas.BOAT if scene.land["key"] == "ocean" else atlas.WALKS):
            return "Only the remembered road leads there. Nobody sells passage."
    if how in (atlas.BOAT, atlas.OPEN) and not has_boat:
        return "You need a boat. Buy one, build one or win one."
    return ""


def turn(scene, town, how):
    key, title = scene.land["key"], town["title"]
    if title not in every(key) or how != (atlas.BOAT if key == "ocean" else atlas.WALKS):
        return ""
    pilot = guide(scene, title)
    if not pilot:
        return ""
    verse = every(key)[title]["Road"]
    return TURN.format(title=title, road=verse, warning=verse.split(" / ")[-1], name=scene.actor["name"],
                       guide=f"{pilot} knows the road.")


def answer(scene, words, ask):
    pending = scene.party["data"]["passage"]
    return ask(JUDGE, f"Directions: {pending['rule']}\nWhat was told: {scene.last}\nWhat they do: {words}\nAnswer:", 'root ::= "SAFE" | "OTHER" | "FATAL"')


def hazard(scene) -> tuple[str, str]:
    from . import days
    season = days.season(scene.land, scene.world.now)
    rows = houses.parts(mortal.REGIONS / "ocean_perils.md")
    likely = [name for name in rows if season["name"] in rows[name].splitlines()[0].split(" | ")]
    name = mortal.chance.choice(likely or list(rows))
    _, see, rule = rows[name].strip().splitlines()
    return f"{season['name']}, {season['sky']}. {see}", rule
