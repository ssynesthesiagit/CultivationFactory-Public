"""The gate of a house, for whoever belongs to none and has come to its village.

Whoever has no power is written down there for its trial, like anybody else (trial.py). Whoever has woken by another way is past that kind of
trial: one of the house's own, who has come as far as they have, meets them in its ring, and whoever wins that bout is taken in. It is fought
like any other (fight.py), and whoever loses may ask there again after a while.
"""
from __future__ import annotations

from . import atlas, great, mortal, sect
from .world import DAY

AGAIN = 30  # days until whoever lost there may ask once more
PAGE = "THE GATE OF THE {sect} stands open to {name}, who belongs to no {order}: {line} {way} Nobody comes into the {order} in any other way. Whoever wants that says so, and then the game sees to it."
WAYS = {True: "Whoever has no power yet is written down there for its trial.", False: "Whoever has qi already has to win a bout there against one of its own."}
WRITES = """({name} has gone to the gate of the {sect} at {town} and asked for its trial, and has been written down for it. What it tells everybody who asks to come in: {creed} Their one law: {law} The bell for the trial is struck at dawn, at {gate}, and it is {trial}.
Tell how {name} comes to where names are written down, who has the brush, what {name} is asked and what two others who want the same say in the queue. Whoever writes says when the bell is struck, and that nobody waits for sleepers. The trial does not begin in this passage.)"""
ASKS = """({name} has gone up to the {sect} at {town} and asked to be taken in. What it tells everybody who asks to come in: {creed} Their one law: {law} {name} has qi already and is no candidate for the trial, so the custom is a bout in the ring, against one of theirs who has come as far as {name}: {foe} ({known}).
Tell how {name} is let in, what somebody at the gate wants to know about where the qi comes from, how word goes round, and how {foe} takes off the outer coat at {ring}. No blow falls yet.)"""
STANDS = "({foe} stands at {ring} and waits for {name}, for the bout that decides whether the {sect} takes {name} in. Nobody strikes in this passage; the bout begins when {name} steps in.)"
TAKEN = " With that {name} is taken in and belongs to the {sect} from now on. {host}, gives them {gives}, {enters}, and says their one law aloud once: {law} Then somebody shows {name} the way to {mat}, and {name} stands there in {wears}."
SENT = " With that {name} stays outside. They are seen to first, properly, and then led to the gate by the same people who let them in. Whoever has lost there may ask again after {again} days."


def _house(scene) -> dict | None:
    """The house in whose village somebody stands who belongs to none, as the land is for its people."""
    if sect.of(scene.actor) or scene.rank not in ("waiting", "refused", "sectless"):
        return None
    name = scene.world.thing(scene.world.town(scene.place["id"]))["name"]
    house = next((town["house"] for town in atlas.seats(scene.land["key"]).values() if name in (town["title"], town["sect"])), "")
    return mortal.region(house) if house and (scene.rank, house) != ("waiting", scene.land["house"]) else None


def _shut(scene, land: dict) -> str:
    data = scene.actor["data"]
    if scene.rank == "refused" and data["sect"] == land["house"] and "against" not in data:
        return "They have turned you away here, and nobody is tried twice."
    if land["house"] in data.get("left", []):
        return "You belonged to them once, and nobody is taken in twice."
    if (left := data.get("doors", {}).get(land["house"], 0) - scene.world.now // DAY) > 0:
        return f"You lost there. You may ask again in {left} day{'s' * (left > 1)}."
    return scene.stays or (great.FIRST if great.waits(scene) else "")


def _words(scene, land: dict) -> dict:
    own = land["standing"]["disciple"]
    return {**{key: land[key] for key in ("sect", "order", "creed", "law", "gate", "host")}, **{key: own[key] for key in ("gives", "enters", "mat", "wears")},
            "name": scene.actor["name"], "town": land["map"]["town"], "ring": own["bouts"]["at"], "trial": land["trial"]["is"], "line": land["known"]}


def asks(scene, marks: list[dict], _) -> str:
    """They ask to be taken in."""
    world, one, land = scene.world, scene.actor, _house(scene)
    words = _words(scene, land)
    if scene.rank != "sectless":
        one["data"].update(trial="waiting", sect=land["house"])
        marks.append({"type": "trial", "text": f"{one['name']} is written down for the trial of the {land['sect']}"})
        return WRITES.format(**words)
    scene.on_go(marks, words["ring"])
    foe = scene.stranger(land["standing"]["disciple"]["bouts"]["comer"], one["body"]["level"], mortal.chance.randrange(17, 30))
    world.learns(scene.ids, foe["id"])
    one["data"]["door"] = {"event": f"The bout at the {land['sect']}", "house": land["house"], "at": scene.place["id"], "until": world.now + DAY}
    scene.party["data"]["fight"] = {"who": one["id"], "sides": [[one["id"]], [foe["id"]]], "bout": True}
    return ASKS.format(**words, foe=foe["name"], known=foe["about"].rstrip("."))


def fought(scene, marks: list[dict], foe: dict, won: bool) -> str:
    """After the bout."""
    world, one, data = scene.world, scene.actor, scene.actor["data"]
    land = mortal.region(data.pop("door")["house"])
    words = _words(scene, land)
    if not won:
        _waits(scene, land)
        return SENT.format(**words, again=AGAIN)
    data.update(trial="disciple", sect=land["house"], merit=0, house=sect.enters(world))
    data.pop("was", None)
    world.feels(foe["id"], one["id"], 1, "lost to them in the bout for which they were taken in")
    world.happened(f"{one['name']} won a bout at {words['ring']} and was taken in by the {land['sect']}.", place=scene.place["id"], region=land["key"], reach="region", about=(*scene.ids, foe["id"]))
    marks.append({"type": "trial", "text": f"{one['name']} belongs to the {land['sect']} now"})
    scene.on_go(marks, words["mat"])
    return TAKEN.format(**words)


def _waits(scene, land: dict) -> None:
    data = scene.actor["data"]
    data["doors"] = data.get("doors", {}) | {land["house"]: scene.world.now // DAY + AGAIN}


def leaves(scene) -> dict:
    """Whoever walks off from that bout has lost it."""
    now = scene.actor["data"].pop("door")
    del scene.party["data"]["fight"]
    _waits(scene, land := mortal.region(now["house"]))
    return {"type": "gone", "text": f"The {land['sect']} has not taken {scene.actor['name']} in"}


def now(scene, one: dict) -> str:
    """What the game master has to know while the player does something else there."""
    (foe,) = scene.party["data"]["fight"]["sides"][1]
    return STANDS.format(**_words(scene, mortal.region(one["data"]["door"]["house"])) | {"name": one["name"]}, foe=scene.world.thing(foe)["name"])


def _open(scene) -> dict | None:
    return None if great.busy(scene) or scene.leads else _house(scene)


def meant(scene) -> dict[str, tuple[str, str, str]]:
    """What the player's own words may ask for."""
    if not (land := _open(scene)) or _shut(scene, land):
        return {}
    return {f"Ask the {land['sect']} to be taken in": ("door", "ask join gate trial enter house horde disciple member student pupil taken take accept belong", "its trial" if scene.rank != "sectless" else "a bout against one of its own")}


def page(scene) -> str:
    """For the game master, where there is such a gate."""
    return PAGE.format(**_words(scene, land), way=WAYS[scene.rank != "sectless"]) if (land := _open(scene)) and not _shut(scene, land) else ""


def view(scene) -> dict | None:
    """For the player."""
    if not (land := _open(scene)):
        return None
    return {**{key: land[key] for key in ("sect", "order", "entry", "creed", "law")}, "line": land["known"], "trial": land["starts"]["trial"] if scene.rank != "sectless" else "", "shut": _shut(scene, land)}
