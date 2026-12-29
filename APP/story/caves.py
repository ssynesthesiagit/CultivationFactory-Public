"""The good rooms of a house: each has one who holds it, for as long as nobody takes it from them.

On a mountain that breathes they are caves, elsewhere belfries, kite lofts or the suites of a bank. Whoever sleeps in one comes on by that,
more in a deep one than in a shallow one, and lives under its rule. How one asks for a room is the custom of the house: a bout, one roll
against whoever holds it, or merit laid down for a season. In the same way others come for the character's own. When it is settled nobody may
ask for that room for a season. Which rooms there are stands in the land's file, ``regions/*_caves.md``, and for the other houses on their own
page (houses.py). The bouts are fought like any other (fight.py).
"""
from __future__ import annotations

from functools import lru_cache
import re

from . import days, great, houses, mortal, roads, standing
from .world import DAY

WARMTH = 20  # attainment points for a night in such a room, times its level
COMES = 1 / 8  # how likely it is on a night that somebody asks for the character's room
HARD = 11  # what the roll for a room is against, and the level of whoever stands against the character on top of it
PRICE = 60  # merit for a room where merit decides, times its level
PAGE = """THE GOOD ROOMS of the {sect} are {are}, and who holds them: {names}. {custom} Nobody comes by one in any other way, and for each only once in a season. {own}"""
NONE = "{name} has none, and sleeps where all the new ones sleep, in {mat}."
OWN = "{name} holds {room}: {about} {lives}"
ASKS = "({name} asks for {room}, one of {are} of the {sect}, which {foe} ({known}) has held until now. {about} {lives} The custom: {custom}"
BOUT = "\nTell how {name} does what the custom asks for, what one notices of the room from outside, how {foe} takes it, and who else has stopped to watch. No blow falls yet.)"
ROLLED = "\nThis is settled within this passage. {roll}. Tell how the two of them settle it by the custom, step by step, with whoever has come to watch.{end})"
PAID = "\n{name} has laid down {price} merit, which is more than {foe} gives. Tell how that is counted and written down, and what {foe} makes of it.{end})"
STANDS = "({foe} waits for {name} at {room}, for the bout that the custom asks for. Nobody strikes in this passage; the bout begins when {name} steps in.)"
WINS = " With that {room} belongs to {name}. {foe} carries their things out past them, a load at a time. Then {name} goes in for the first time. {about} {lives} They meet that rule, or whoever lives by it, within the first minute."
LOSES = " With that {room} stays with {foe}. {name} may ask for it again when a season has gone by."
KEEPS = " With that {name} keeps {room}, and {foe} goes. Nobody may ask for it again for a season."
LOST = " With that {room} belongs to {foe}, who begins to carry things in. {name} takes theirs out, and has only a place in {mat} again."
SLEPT = " They have slept in their own room, {room}. {about} {lives}"
CALLED = "This passage begins with somebody before the door of {room}. It is {foe} ({known}), who wants the room and says so, politely or not. The custom: {custom} "
COMES_OUT = "Tell how {name} comes out to them. No blow falls yet."
OUTBID = "{foe} has laid down more merit for it than {name} did."


@lru_cache(maxsize=None)
def _file(house: str) -> str:
    if "/" in house:
        return houses.page(house)["Rooms"]
    file = mortal.REGIONS / f"{house}_caves.md"
    return file.read_text(encoding="utf-8") if file.exists() else ""


@lru_cache(maxsize=None)
def ways(house: str) -> dict[str, str]:
    """What the rooms of a house are, and how one asks for one: ``how`` is a bout, merit, or what is rolled."""
    said = houses.said(_file(house))
    return {"are": said["is"], "custom": said["custom"], "how": said["contest"].split(",")[0]} if said else {}


@lru_cache(maxsize=None)
def every(house: str) -> dict[str, dict]:
    keys = ("title", "level", "dao", "keeper", "holder", "about", "lives")
    return {row[0]: dict(zip(keys, row)) | {"level": int(row[1])} for row in re.findall(r"^## (.+)\n(\d+) \| (.+)\n((.+?) \| .+)\n(.+)\n(.+)", _file(house), re.M)}


def _taken(world) -> dict[str, dict]:
    """The rooms that have changed hands: who has each now, and since which day."""
    return world.setting("caves", {})


def held(world, one: dict) -> str:
    """The room that this character holds."""
    return next((title for title, row in _taken(world).items() if row["who"] == one["id"]), "")


def _holder(scene, room: dict) -> dict:
    """Whoever has the room. The first of them have been there all along, and nobody leaves the room of a dead one empty."""
    world, own = scene.world, {"level": room["level"], "dao": room["dao"]}
    place = roads.kept(world, scene.land["key"], room["title"], room["about"], room["keeper"], own)
    if not place["place"]:
        world.change(place["id"], place=world.named(scene.land["sect"], "place")["id"])
    who = world.thing(_taken(world).get(room["title"], {"who": place["data"]["keeper"]})["who"])
    if who["state"]:
        who = _comer(scene, room["level"])
        world.change(who["id"], data=own | who["data"], place=place["id"])
        _passes(world, room["title"], who)
    return who


def _comer(scene, level: int) -> dict:
    return scene.stranger(standing.of(scene)["bouts"]["comer"], level, mortal.chance.randrange(17, 20 + 6 * level))


def _passes(world, title: str, who: dict) -> None:
    world.set("caves", _taken(world) | {title: {"who": who["id"], "since": world.now // DAY}})


def _rest(world, title: str) -> int:
    """How many days nobody may ask for it."""
    return max(0, _taken(world)[title]["since"] + days.SEASON - world.now // DAY) if title in _taken(world) else 0


def _shut(scene, room: dict) -> str:
    """Why the character cannot ask for this room, if so."""
    world, one = scene.world, scene.actor
    asked = one["data"].get("asked", {}).get(room["title"], -days.SEASON) + days.SEASON - world.now // DAY
    who = _taken(world).get(room["title"], {}).get("who")
    if who and world.thing(who)["kind"] == "player" and not world.thing(who)["state"]:
        return "It is yours." if who == one["id"] else f"{world.thing(who)['name']} holds it."
    if held(world, one):
        return "Nobody holds two of them."
    if (left := max(asked, _rest(world, room["title"]))) > 0:
        return f"Nobody may ask for it for another {left} day{'s' * (left > 1)}."
    if mortal.realm(room["level"]) > mortal.realm(one["body"]["level"]):
        return "Whoever holds it is a whole realm above you, and would not get up for you."
    if ways(scene.land["house"])["how"] == "merit" and standing.has(scene) < PRICE * room["level"]:
        return f"It takes {PRICE * room['level']} merit."
    return great.FIRST if great.waits(scene) else ""


def _open(scene) -> dict[str, dict]:
    """The rooms, for whoever belongs to the house and is there."""
    return every(scene.land["house"]) if scene.rank == "disciple" and standing.home(scene) else {}


def _words(scene, title: str, foe: dict | None = None) -> dict:
    return ways(scene.land["house"]) | every(scene.land["house"])[title] | {"name": scene.actor["name"], "room": title, "mat": standing.of(scene)["mat"], "sect": scene.land["sect"]} | (
        {"foe": foe["name"], "known": foe["about"].rstrip(".")} if foe else {})


def _faces(scene, title: str, place: int, foe: dict, mine: bool, kind="cave") -> None:
    scene.actor["data"][kind] = {"event": title, "at": place, "until": scene.world.now + DAY, "mine": mine}
    scene.party["data"]["fight"] = {"who": scene.actor["id"], "sides": [[scene.actor["id"]], [foe["id"]]], "bout": True}


def _roll(scene, title: str, level: int) -> dict:
    return mortal.staked(mortal.check(scene.actor, ways(scene.land["house"])["how"], HARD + level), f"who has {title}")


def goes(scene, marks: list[dict], title: str) -> tuple[dict | None, str]:
    """The character asks for a room, as the custom of the house is."""
    world, room, how, roll = scene.world, every(scene.land["house"])[title], ways(scene.land["house"])["how"], None
    foe = _holder(scene, room)
    scene.on_go(marks, title)
    world.change(foe["id"], place=scene.place["id"])
    world.learns(scene.ids, foe["id"])
    words = _words(scene, title, foe)
    if how == "bout":
        _faces(scene, title, scene.place["id"], foe, False)
        return None, (ASKS + BOUT).format(**words)
    if how == "merit":
        standing.pay(scene, marks, -PRICE * room["level"], title)
        return None, (ASKS + PAID).format(**words, price=PRICE * room["level"], end=_settled(scene, marks, title, scene.place["id"], False, foe, True))
    roll = _roll(scene, title, room["level"])
    return roll, (ASKS + ROLLED).format(**words, roll=roll["text"], end=_settled(scene, marks, title, scene.place["id"], False, foe, roll["passed"]))


def fought(scene, marks: list[dict], foe: dict, won: bool) -> str:
    """After the bout."""
    now = scene.actor["data"].pop("cave")
    return _settled(scene, marks, now["event"], now["at"], now["mine"], foe, won)


def _settled(scene, marks: list[dict], title: str, place: int, mine: bool, foe: dict, won: bool) -> str:
    """Whose the room is now."""
    world, one, words = scene.world, scene.actor, _words(scene, title, foe)
    if mine:
        if won:
            _passes(world, title, one)
        else:
            marks.append(_lost(scene, title, place, foe))
        return (KEEPS if won else LOST).format(**words)
    if not won:
        one["data"]["asked"] = one["data"].get("asked", {}) | {title: world.now // DAY}
        return LOSES.format(**words)
    _passes(world, title, one)
    marks.append({"type": "got", "text": f"{title} is yours"})
    world.happened(f"{one['name']} took {title} from {foe['name']}.", place=place, region=scene.land["key"], reach="town", about=(*scene.ids, foe["id"]))
    great.envies(scene, foe, f"room called {title}")
    return WINS.format(**words)


def _lost(scene, title: str, place: int, foe: dict) -> dict:
    """The character's own room is somebody else's."""
    _passes(scene.world, title, foe)
    scene.world.happened(f"{foe['name']} took {title} from {scene.actor['name']}.", place=place, region=scene.land["key"], reach="town", about=(*scene.ids, foe["id"]))
    return {"type": "gone", "text": f"{title} belongs to {foe['name']} now"}


def leaves(scene) -> dict:
    """Whoever walks off from a bout for a room has lost."""
    one, now = scene.actor, scene.actor["data"].pop("cave")
    foe = scene.world.thing(scene.party["data"].pop("fight")["sides"][1][0])
    if now["mine"]:
        return _lost(scene, now["event"], now["at"], foe)
    one["data"]["asked"] = one["data"].get("asked", {}) | {now["event"]: scene.world.now // DAY}
    return {"type": "gone", "text": f"{foe['name']} keeps {now['event']}"}


def slept(scene, marks: list[dict]) -> str:
    """A night in one's own room, for whoever has one and is near it."""
    if not (title := held(scene.world, scene.actor)) or not _open(scene):
        return ""
    scene.on_go(marks, title)
    marks += standing.gain(scene.actor, WARMTH * every(scene.land["house"])[title]["level"])
    return SLEPT.format(**_words(scene, title))


def called(scene, marks: list[dict]) -> tuple[dict | None, str]:
    """Now and then somebody else wants the room that the character has woken in."""
    title = held(scene.world, scene.actor)
    if scene.place["name"] != title or great.busy(scene) or great.waits(scene) or _rest(scene.world, title) or mortal.chance.random() >= COMES:
        return None, ""
    how, level = ways(scene.land["house"])["how"], max(1, every(scene.land["house"])[title]["level"] + mortal.chance.choice((-1, 0, 0, 1)))
    foe = _comer(scene, level)
    scene.world.learns(scene.ids, foe["id"])
    words = _words(scene, title, foe)
    if how == "bout":
        _faces(scene, title, scene.place["id"], foe, True)
        return None, (CALLED + COMES_OUT).format(**words)
    roll = _roll(scene, title, level) if how != "merit" else None
    return roll, (CALLED + (f"{roll['text']}." if roll else OUTBID)).format(**words) + _settled(scene, marks, title, scene.place["id"], True, foe, bool(roll and roll["passed"]))


def meant(scene, words: str) -> dict[str, tuple[str, str, str]]:
    """What the player's own words may ask for."""
    return {} if great.busy(scene) else {title: ("cave", title, "to ask for it, so that it becomes theirs to live in") for title, room in _open(scene).items() if roads.called(title, words) and not _shut(scene, room)}


def now(scene, one: dict) -> str:
    """What the game master has to know while the player does something else there."""
    (foe,) = scene.party["data"]["fight"]["sides"][1]
    return STANDS.format(name=one["name"], room=one["data"]["cave"]["event"], foe=scene.world.thing(foe)["name"])


def page(scene) -> str:
    """The rooms and who holds them, for the game master."""
    if not (rooms := view(scene)["rooms"]):
        return ""
    title, name, way = held(scene.world, scene.actor), scene.actor["name"], ways(scene.land["house"])
    return PAGE.format(sect=scene.land["sect"], are=way["are"], custom=way["custom"], names=", ".join(f"{one['title']} ({one['holder']}, {one['rung']})" for one in rooms),
                       own=OWN.format(**_words(scene, title)) if title else NONE.format(name=name, mat=standing.of(scene)["mat"]))


def known(world, one: dict) -> list[str]:
    return [f"lives in a good room of their own, {title}"] if (title := held(world, one)) else []


def view(scene) -> dict:
    """For the page of the house."""
    world, taken, own, way, rooms = scene.world, _taken(scene.world), held(scene.world, scene.actor), ways(scene.land["house"]), _open(scene)
    who = lambda room: world.thing(taken[room["title"]]["who"]) if room["title"] in taken else {"name": room["holder"]}
    by = lambda level: {"bout": "a bout", "merit": f"{PRICE * level} merit"}.get(way["how"], f"{mortal.ABILITIES.get(way['how'], way['how'])} against {HARD + level}")
    return (way if rooms else {}) | {"rooms": [{key: room[key] for key in ("title", "level", "about")} | {
        "holder": who(room)["name"], "rung": mortal.rung(room["level"]), "gives": WARMTH * room["level"], "mine": room["title"] == own, "lives": room["lives"] if room["title"] == own else "",
        "by": by(room["level"]), "shut": _shut(scene, room)} for room in rooms.values()]}
