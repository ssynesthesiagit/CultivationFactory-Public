"""Roads learned by heart. Hearing the name of a town and knowing the turns to it are two different things."""
from __future__ import annotations

from functools import lru_cache
import re

from . import atlas, bands, houses, jungle, mortal, walls
from .world import DAY, HOUR

LOSS = {
    "jungle": " They lifted the nets last night and took the fire with them. Show whose load they have been given and where the dogs are pointing.",
    "ocean": " The sea took the ship and all they owned. Show how they came out of the water with only their clothes and the one treasure they held on to.",
    "desert": " The loss came in a single night. Raiders took the herd and everyone else at Rush Well. A bearer found {name} with the cut end of the well rope still in one hand."}
RECORD = """LANE | town at the end of the road | pupil's name (or guide's for escort) | pilot, other or escort. Only when the whole verse has just been taught (pilot for the agreed price, other for another source or a friend), or somebody who knows it has agreed to guide them once (escort). A name, an offer or a scrap of verse teaches nothing."""
LEARN = """ROADS LEARNED BY HEART. A town's name gives away no turns. The guide needs both the money and what else they ask, in hand or promised if it is a service. Count the price only when the lesson is given. Whoever finds the other source can learn from it instead. When someone learns or recites a road give the verse word for word. A person who knows it can teach or sell it. Never give away a verse on request alone. Keep secrets and other sources to yourself until found."""
TURN = """They have reached the last turn for {title}. {guide} Give this verse in full, word for word: {road}
Make the last warning real and immediate: {warning}. Show the marks and what the fatal mistake would do. Leave the choice to {name}. Stop before the turn. They have not arrived."""
JUDGE = """At the last turn of a journey, compare what the player does with the directions. SAFE if they follow the verse or avoid the danger another sound way. FATAL only if they deliberately do the very thing they were plainly warned could kill them. Otherwise OTHER."""
SAND = """In Aras a skin of water lasts a day and a fill costs one copper or work at the rope. Walk in the cool from dusk to first light and shelter from the heat by day. A caravan carries water under guard. A well song gives the turns to water. A thief can take the water skins like any other load. Record a loss as GONE or a new holder as ITEM. When a wind starts calling names, show it coming before it takes hold. Keep hidden wells out of public directions."""
SCREAM = """The wind sounds like shouting a street away. Now the bones are starting to call a name. Lips move of their own accord. Anyone who listens until the words are clear will answer and walk towards the voice, into running sand or lightning."""
QUIET = """Stop on firm ground. Take a partner's wrist. Ease one wax plug for the direction alone, close it before the words come clear, squeeze once and point the quiet way. Never answer."""
ROCK = "Keep to rock and dig in the damp gravel. Stepping on the moving dune can bury the whole train."
THIRST = """The sand pours away at the foot of the dune. Their mouths are dry. A shaded line of rock leads round to damp gravel. The bright pool ahead has no reflection."""
BOAT = re.compile(r"\b(boat|skiff|dinghy|sampan|canoe|rowboat|cutter|outrigger)\b", re.I)


@lru_cache(maxsize=None)
def every(land: str) -> dict:
    file = mortal.REGIONS / f"{land}_lanes.md"
    out = {}
    if file.exists():
        for title, rows, _ in houses.blocks(file.read_text(encoding="utf-8")):
            lane = dict(row.split(": ", 1) for row in rows)
            pilot, looks, secret, town = lane["Pilot"].split(" | ")
            if land == "jungle" and town not in jungle.EDGE:
                price = "0"
            else:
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
    if key == "jungle" and (walker := jungle.guide(scene, title)):
        return walker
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
        if lane["price"]:
            scene.party["data"]["unrecorded"]["settled"].append("COIN")
            scene.on_coin(marks, one["name"], f"-{lane['price']} CC", f"to {lane['pilot']} for the road to {title}")
        else:
            scene.on_time(marks, "2 hours")
            marks.append({"type": "done", "text": f"Two hours helping {lane['pilot']} for the song."})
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
    if jungle.inside(scene):
        return "\n".join(["A song gives the last safe turn. Sing it word for word only after the promised service and two hours helping the singer. Keep other sources and secrets private.", f"They know the turns to {', '.join(known) or 'nowhere yet'}.", *out])
    return "\n".join([LEARN + (" " + SAND if key == "desert" else ""), f"The party can follow the roads to {', '.join(known) or 'nowhere yet'}.", *out])


def view(one: dict) -> list:
    return [{"name": title, "about": verse} for book in one["data"].get("lanes", {}).values() for title, verse in book.items()]


def hand(one):
    return max(("Survival", "Sleight of Hand"), key=lambda key: mortal.able(one, key)[2])


def follows(key, how):
    return how in ("", atlas.WALKS) if key in ("desert", "jungle") else how == atlas.BOAT


def blocked(scene, title, how, has_boat, fare):
    if jungle.barred(scene, title):
        return "A host there must send a guide with a knot for each guest."
    if how == atlas.CONVOY and any(one["data"]["coin"] < fare for one in scene.living):
        return "The convoy wants the full fare in advance."
    lane = every(scene.land["key"]).get(title, {})
    if "Hidden" in lane:
        if not guide(scene, title):
            return "You need the verse or somebody who knows it."
        if not follows(scene.land["key"], how):
            return "Only the remembered road leads there. Nobody sells passage."
    if how in (atlas.BOAT, atlas.OPEN) and not has_boat:
        return "You need a boat. Buy one, build one or win one."
    return ""


def turn(scene, town, how):
    key, title = scene.land["key"], town["title"]
    if title not in every(key) or not follows(key, how):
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


def skins(scene, one):
    return next((item for item in scene.items(one["id"]) if "water" in item["data"]), None)


def well(scene):
    return here(scene) in every("desert") or bool(scene.place["data"].get("country", {}).get("souls"))


def water(scene, marks, many, planned, how):
    """Fill for the whole road. After a stop the remaining skins can be shared or stolen."""
    fill = well(scene) or how == atlas.CARAVAN
    out = []
    for one in scene.living:
        item = skins(scene, one)
        held = item["data"]["water"] if item else 0
        need = max(0, (planned or many) + 1 - held) if fill else 0
        paid = min(need, one["data"]["coin"])
        scene.on_coin(marks, one["name"], f"-{paid} CC", "for water")
        if paid < need:
            out.append(f"{one['name']} worked at the rope for {need - paid} skins of water.")
        left = max(0, held + need - many)
        fields = {"about": f"{atlas.label(left)} of water", "data": {"water": left}}
        if item:
            scene.world.change(item["id"], **fields, state="" if left else "gone")
        elif left:
            who = scene.world.add("item", f"Water skins of {one['name']}", holder=one["id"], region="desert", **fields)
            scene.world.learns(scene.ids, who)
        used = min(many, held + need)
        out.append(f"{one['name']} drank {used} {'skin' if used == 1 else 'skins'} of water and has {left} left." if used else f"{one['name']} had no water.")
        if many > held + need:
            one["data"]["worn"] = one["data"].get("worn", 0) + many - held - need
            out.append(f"Thirst has exhausted {one['name']}.")
    return " ".join(out)


def sand(scene, marks, hours, planned):
    """Walk eight hours to a day's skin. Wait out the heat if the next stretch would run past dawn."""
    now = scene.world.now
    nights, last = divmod(hours - 1, 8)
    dusk, dawn = walls.DUSK * HOUR, walls.LIGHT * HOUR
    wait = dusk - now % DAY if dawn <= now % DAY < dusk else 0
    until = now + wait + nights * DAY + (last + 1) * HOUR
    if (now + wait - dusk) % DAY + min(8, hours) * HOUR > DAY - dusk + dawn:
        until += dusk - dawn
    if until - now - hours * HOUR >= 8 * HOUR:
        scene.passes(until)
    else:
        scene.world.set("clock", until)
    shade = "They rested in the shade through the heat and walked by night. " if until - now > hours * HOUR else ""
    return shade + water(scene, marks, nights + 1, max(planned, nights + 1), atlas.WALKS)


def wind(scene, many):
    from . import days
    season = days.season(scene.land, scene.world.now + (many - 1) * DAY)
    if season["name"] in ("First Thunder", "Deep Shade", "Little Water", "Pear Picking", "Long Dark") and ("wind" in season["sky"] or season["weather"] == "storm" or "grit" in season["sky"]):
        return f"{season['name']}, {season['sky']}. {SCREAM}"
    return ""
