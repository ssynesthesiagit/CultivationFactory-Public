"""Life after the trial: as a disciple of the sect, without a sect, or turned away and looking for another way to qi.

All three run on errands, which the game draws from lists: a disciple has duties, somebody without a sect has jobs, and whoever was
turned away hears of ways to wake without the sect. The game counts what is paid and rolls the breakthrough; none of it costs the
game master a question. An errand runs over four passages: it begins, what is wrong with it comes out, it comes to a head, it is
settled. The game master gets one line of that at a time and writes what happens, and whoever goes along acts by their own mind.
"""
from __future__ import annotations

from functools import lru_cache
import random
import re

from . import arts, dao, mind, mortal, realm, trial
from .world import DAY, HOUR, clock_label

PASSAGES, SPOILT = 4, 2  # how long an errand is, and the failed rolls that spoil it
ATTAINED = {1: 0, 2: 50, 3: 100}  # attainment points for coming through it, by how dangerous it is, times the level
PILL_GAIN = 50  # a common cultivation pill
TOP = 9  # the next level is the Core Formation Realm, and nobody has written down yet what that takes
HUNTED = 60  # one in so many free turns, for every point of heat, brings somebody who hunts those without papers

KINDS = {
    "disciple": {"unit": "merit", "pay": {1: 3, 2: 5, 3: 9}, "costs": {"pill": 12, "reading": 4, "chamber": 8},
                 "took": "has taken a duty from the board", "along": "is sent along",
                 "won": "the way back to the {at}, where {clerk} asks one dry question and writes down {pay}. If {name} left it undone, {clerk} writes nothing",
                 "lost": "the way back to the {at}, where {clerk} asks one dry question and writes nothing"},
    "sectless": {"unit": "GT", "pay": {1: 8, 2: 20, 3: 45}, "costs": {"pill": 50, "reading": 5, "chamber": 20},
                 "took": "has taken a job from {clerk}", "along": "comes along for a share of their own",
                 "won": "the way back to {at}, where {clerk} asks one dry question and counts out {pay}. If {name} left it undone, {clerk} pays nothing",
                 "lost": "the way back to {at}, where {clerk} asks one dry question and pays nothing"},
    "refused": {"took": "will try this way to qi, now that the sect has turned them away", "along": "is the one who knows it",
                "won": "the body opens. For the first time a heat in {name} moves when told; it hurts, and nobody could mistake it. If {name} left it undone, the body stays shut instead, and this way closes for good",
                "lost": "the body stays shut, and this way closes for {name} for good"},
}
FRAME = "WHAT {name} IS DOING, together with {mate}: {title}. {about} What is wrong with it, known to you alone: {wrong} "
PARTS = (
    "This passage lets it come out, close and concrete, and it wants something of {name} that costs them whichever way they go.",
    "This passage brings it to a head. {mate} has a will of their own, and they {how}. Stop at the moment before {name} decides.",
    "This passage settles it: what comes of what {name} does now, for whoever is in it. Stop there; you will be asked for the rest.")
THEN = "Now the end of it, 60 words at most: {end}."
SCHOOL = " From now on they belong to a school, {name}: {about} Show who or what brought them to it. {comes}"
RECORDS = """{name} was in the middle of this: {title}. Only if {name} gave it up, ran off from it or betrayed it, one more line:
LEFT | why"""


def of(scene) -> dict | None:
    """What the land and the game have for somebody of this standing: the places, the people, the words and the prices."""
    trial = scene.actor["data"]["trial"]
    return {**KINDS[trial], **scene.land["standing"][trial]} if trial in KINDS else None


# The errands on offer

@lru_cache(maxsize=8)
def errands(region: str, kind: str) -> dict[str, dict]:
    text = (mortal.REGIONS / f"{region}_{kind}.md").read_text(encoding="utf-8")
    return {title: {"title": title, "place": place, "hours": int(hours), "danger": int(danger), "who": who, "about": about, "wrongs": re.findall(r"^- (.+)$", wrongs, re.M)}
            for title, place, hours, danger, who, about, wrongs in re.findall(r"^## (.+)\n(.+?) \| (\d+) \| (\d)(?: \| (.+))?\n(.+)\n((?:- .+\n?)+)", text, re.M)}


def _open(scene) -> dict[str, dict]:
    return errands(scene.land["key"], of(scene)["errands"])


def home(scene) -> bool:
    """Is the character in the town where such errands are given out?"""
    world = scene.world
    return world.town(scene.place["id"]) == world.town(world.named(of(scene)["at"], "place")["id"])


def board(scene) -> list[dict]:
    """The three errands on offer. Duties and jobs are new every day; the ways stay until they have been tried, or whoever knows one is gone."""
    data, world, every = scene.actor["data"], scene.world, list(_open(scene).values())
    random.Random(f"{scene.actor['id']} {world.now // DAY if of(scene).get('pay') else ''}").shuffle(every)
    return [one for one in every if one["title"] not in data.get("served", []) and (not one["who"] or not world.named(one["who"], "person")["state"])][:3]


# An errand

def take(scene, marks: list[dict], title: str) -> str:
    """Send the character off with somebody. Returns what the game master is told."""
    world, one, kind, every = scene.world, scene.actor, of(scene), _open(scene)
    errand, town = every[title], world.town(scene.place["id"])
    if errand["who"]:
        mate = world.named(errand["who"], "person")
    else:
        able = [other for other in world.things("kind='person' AND state='' AND place IS NOT NULL AND region=?", scene.land["key"])
                if world.town(other["place"]) == town and "being" in other["data"] and other["data"]["age"] < 50]
        mate = mortal.chance.choice([other for other in able if other["name"] in kind.get("mates", ())] or able)
    wrong = mortal.chance.choice(errand["wrongs"])
    one["data"]["errand"] = {"title": title, "mate": mate["id"], "from": mate["place"], "wrong": wrong, "part": 0, "failed": 0, "until": world.now + errand["hours"] * HOUR}
    one["data"]["served"] = [*one["data"].get("served", []), title][-len(every) // (2 if "pay" in kind else 1):]
    scene.on_go(marks, errand["place"])
    world.change(mate["id"], place=scene.place["id"])
    pay = f" It pays {_worth(kind, errand)}." if "pay" in kind else ""
    return (f"({one['name']} {kind['took'].format(**kind)}: {title}. {errand['about']} {mate['name']} {kind['along']}.{pay} It is {clock_label(world.now)}. Write how the two of them come to "
            f"{errand['place']} and begin, what it is like, and at the end the first small sign that something is wrong. What is wrong, known to you alone: {wrong})")


def now(scene) -> str:
    """What the game master has to know of the errand for the passage it is about to write, or of who has come for somebody without papers."""
    one, world = scene.actor, scene.world
    if not (on := one["data"].get("errand")):
        return _hunted(scene)
    mate = world.thing(on["mate"])
    how = mind.HOW[mind.does(mate, mortal.chance.choice(mind.PRESSED), world.bond(mate["id"], one["id"]))]
    return "(" + (FRAME + PARTS[on["part"] - 1]).format(**on | {"name": one["name"], "mate": mate["name"], "about": _open(scene)[on["title"]]["about"], "how": how}) + ")"


def then(scene, rolls: list[dict]) -> str:
    """What the game master is asked for after the last passage of an errand, to be told as one with it. Asked for together, it was often left out."""
    on, kind = scene.actor["data"].get("errand"), of(scene)
    if not on or on["part"] < PASSAGES - 1:
        return ""
    end = kind["won" if on["failed"] + trial.failed(rolls) < SPOILT else "lost"]
    return THEN.format(end=end.format(**kind | {"name": scene.actor["name"], "pay": _worth(kind, _open(scene)[on["title"]])}))


def _worth(kind: dict, errand: dict) -> str:
    return f"{kind['pay'][errand['danger']]} {kind['unit']}" if "pay" in kind else ""


def _hunted(scene) -> str:
    data = scene.actor["data"]
    if mortal.chance.random() >= data.get("heat", 0) / HUNTED:
        return ""
    data["heat"] //= 2
    return (f"(Somebody has talked about {scene.actor['name']}, who cultivates without papers. This passage brings {mortal.chance.choice(scene.land['hunters'])}. "
            f"Close and concrete, with what they want and what they know. Stop at the moment before {scene.actor['name']} decides.)")


def pays(on: dict) -> bool:
    """Is the pay spoken of in the passage now being told, at the start of an errand or at its end? The game counts it, and no record may."""
    return on["part"] in (0, PASSAGES - 1)


def teacher(scene) -> str:
    """Who knew the way that woke them."""
    return errands(scene.land["key"], scene.land["standing"]["refused"]["errands"])[scene.actor["data"]["way"]]["who"]


def after(scene, called: list[list[str]], stumbles: int) -> list[dict]:
    """Move the errand on by the passage just recorded, and settle it after the last."""
    one, world, marks, kind = scene.actor, scene.world, [], of(scene)
    data, on = one["data"], one["data"]["errand"]
    on["part"] += 1
    on["failed"] += stumbles
    left = any(row[0] == "LEFT" for row in called)
    if on["part"] < PASSAGES and not left and one["state"] != "dead":
        return marks
    errand = _open(scene)[on["title"]]
    del data["errand"]
    world.change(on["mate"], place=on["from"])
    if one["state"] == "dead":
        return marks
    world.set("clock", max(world.now, on["until"]))
    done = not left and on["failed"] < SPOILT
    if "pay" not in kind:
        if done:
            data.update(trial="weighing", way=on["title"])
        else:
            marks.append({"type": "gone", "text": f"This way is closed: {on['title']}"})
        return marks
    if not left:
        scene.on_go(marks, kind["at"])
    if kind["unit"] != "merit":
        data["heat"] = data.get("heat", 0) + errand["danger"]
    if not done:
        marks.append({"type": "gone", "text": f"Unpaid: {on['title']}"})
        return marks
    pay(scene, marks, kind["pay"][errand["danger"]], on["title"])
    return marks + gain(one, ATTAINED[errand["danger"]] * one["body"]["level"])


# What merit and money buy

def pay(scene, marks: list[dict], amount: int, what: str) -> None:
    """Merit for a disciple, coin for anybody else; what they pay is below 0."""
    kind = of(scene)
    (scene.on_merit if kind["unit"] == "merit" else scene.on_coin)(marks, scene.actor["name"], f"{amount:+d} {kind['unit']}", what)


def swallow(scene, marks: list[dict]) -> str:
    """A cultivation pill."""
    one, kind, way = scene.actor, of(scene), dao.aspects()[scene.actor["data"]["aspect"]]
    pay(scene, marks, -kind["costs"]["pill"], "a cultivation pill")
    marks += gain(one, PILL_GAIN)
    scene.on_time(marks, "2 hours")
    return (f"({one['name']} bought a cultivation pill at {kind['at']} for {kind['costs']['pill']} {kind['unit']}, found a quiet corner, swallowed it and sat with it for two hours. It is {clock_label(scene.world.now)}. "
            f"Write what it tastes of, what it does in the body, in the image of {way['nature']}, and who has been watching.)")


def study(scene, marks: list[dict], question: str, meaning) -> str:
    """Two hours with old paper: this once, what is hidden comes out. The game finds the page that has the answer."""
    kind, pages = of(scene), list(scene.pages(scene.world.recall(question, meaning, scene.books), 3).values())
    held = next((page for page in pages if "Secret:" in page), None)
    pay(scene, marks, -kind["costs"]["reading"], f"two hours in {kind['books']}: {question}")
    scene.on_go(marks, kind["books"])
    scene.on_time(marks, "2 hours")
    found = (f"This is what there is to find. This once what follows Secret: comes out as well, as a fact:\n{held}\nWrite where it stands, in an old ledger, a margin, a letter filed in the wrong year, and quote it, "
             "plain enough to act on. If it has nothing to do with the question, write instead what has been cut out or burned, and who had it last." if held else
             f"This is all that anybody has written down:\n{pages[0]}\nIt gives no answer beyond that. Write what is there, and the gap beside it where something has been cut out or burned, and who had it last.")
    return f"({scene.actor['name']} has paid {kind['costs']['reading']} {kind['unit']} for two hours in {kind['books']}, to find out: {question} {found})"


# Attainment and the next level

@lru_cache(maxsize=1)
def thresholds() -> dict[int, int]:
    """The attainment points each level needs for the next, as the Bible prints them."""
    text = (mortal.BOOK / "03_paths_and_multipathing.md").read_text(encoding="utf-8")
    return {int(level): int(points.replace(",", "")) for level, points in re.findall(r"\*\*(\d+) → \d+\*\*[^|]*\| ([\d,]+)", text)}


def gain(one: dict, points: int) -> list[dict]:
    """Attainment points, up to what the next level needs."""
    data, level = one["data"], one["body"]["level"]
    got = min(points, thresholds()[level] - data.get("attained", 0)) if 0 < level < TOP else 0
    data["attained"] = data.get("attained", 0) + got
    return [{"type": "got", "text": f"+{got} attainment"}] if got else []


def ripe(one: dict) -> bool:
    level = one["body"]["level"]
    return 0 < level < TOP and one["data"].get("attained", 0) >= thresholds()[level]


def breakthrough(one: dict, calm: bool) -> dict:
    """The roll for the next level. Ten undisturbed hours give advantage, and a new realm is much harder to reach."""
    data, has = one["data"], one["body"]
    level, key = has["level"], has["key"]
    fell = [mortal.chance.randint(1, 20) for _ in range(2 if calm else 1)]
    light = sum(mortal.roll(die)[0] for die in data.get("light", []))
    bonus, dc = mortal.mod(has["scores"][key]) + has["pb"] + light, 10 + (level + 1) * (2 if mortal.gate(level) else 1)
    total = max(fell) + bonus
    roll = {"skill": "Breakthrough", "ability": key, "dc": dc, "dice": fell, "kept": max(fell), "bonus": bonus, "total": total, "edge": "advantage" if calm else "", "passed": total >= dc, "left": "", "stake": ""}
    if not roll["passed"]:
        data["attained"] //= 2
        if dc - total < 5:
            data["light"] = [*data.get("light", []), "1d4"]
            roll["stake"] = "half of what was gathered is lost, and something was understood: 1d4 more on every later breakthrough"
        else:
            data["hurt"] = min(has["hp"] - 1, data.get("hurt", 0) + mortal.roll("2d6")[0])
            roll["stake"] = "half of what was gathered is lost, and the qi tore something on its way out"
    return roll


def climb(scene, marks: list[dict], chosen: str) -> tuple[dict, str]:
    """Ten hours of sitting, and then the attempt. A disciple has a mat in the dormitory; anybody else sits where they are.
    ``chosen`` is where they sit, and what they reach for: an art, a school, an insight, a score. Before a new realm there is nothing to reach for yet."""
    one, kind, way = scene.actor, of(scene), dao.aspects()[scene.actor["data"]["aspect"]]
    where, *reach = (part.strip() for part in chosen.split("|"))
    calm = where == "chamber"
    if calm:
        pay(scene, marks, -kind["costs"]["chamber"], f"ten hours in {kind['chamber']}")
    if spot := kind["chamber"] if calm else kind.get("mat"):
        scene.on_go(marks, spot)
    scene.on_time(marks, "10 hours")
    level, roll = one["body"]["level"], breakthrough(one, calm)
    if not roll["passed"]:
        came = f"failed. Write it in the image of {way['tested']}: how near it was, what it cost the body, and what they understand now that they did not before"
    elif mortal.gate(level):
        one["data"]["storm"] = realm.storm(scene)
        roll["stake"], came = f"the gate of the {mortal.REALMS[(level + 1) // 5]} is open, and Heaven has seen it", "and the wall gave way"
    else:
        roll["stake"], new = _grown(scene, reach)
        came = f"broke through to {mortal.rung(level + 1)}. Write it in the image of {way['nature']}: what had to give way, what opened, and the first thing that is different when they stand up. {new}"
    roll["text"] = f"Breakthrough {roll['total']} against {roll['dc']}: {'success' if roll['passed'] else 'failure'}. At stake: {roll['stake']}"
    return roll, f"({one['name']} sat for ten hours in {scene.place['name']}, {'alone and undisturbed' if calm else 'with others breathing and coughing around them'}, went for the next {'realm' if mortal.gate(level) else 'level'}, and {came}.)"


def settle(scene, marks: list[dict], chosen: str) -> str:
    """After the storm, what is open in the character takes the form that the player chose, and with it comes the new realm."""
    one, reach = scene.actor, [part.strip() for part in chosen.split("|")]
    del one["data"]["open"]
    stake, new = _grown(scene, reach, "region")
    form = one["body"]["foundation"]
    marks.append({"type": "got", "text": f"{one['name']} stands at {stake}"})
    return (f"(What is open in {one['name']} takes its form, and they stand at {mortal.rung(one['body']['level'])}. The form is their Foundation, the {form['name']}. {form['about']} {form['saying']} "
            f"Write how it settles into the body, what it looks like from inside and what somebody standing near would see, and the first thing that is different when they stand up. {new})")


def _grown(scene, reach: list[str], word: str = "town") -> tuple[str, str]:
    """The next level, with what was chosen for it. ``word`` is how far people hear of it. Returns what it brought, for the player and for the game master."""
    one, has, had = scene.actor, scene.actor["body"], {each["key"] for each in arts.known(scene.actor)}
    school = next((each for each in scene.world.bodies.ahead(one)["schools"] if each["id"] in reach), None)
    scene.world.bodies.rise(one, *reach)
    one["data"]["attained"] = 0
    mortal.rest(one, True)
    if of(scene)["unit"] != "merit":
        one["data"]["heat"] = one["data"].get("heat", 0) + 3
    rung = mortal.rung(one["body"]["level"])
    scene.world.happened(f"{one['name']} broke through to {rung}.", place=scene.place["id"], region=scene.party["region"], reach=word, about=scene.ids)
    new = " ".join(f"{each['name']}: {each['about']}" for each in arts.known(one) if each["key"] not in had)
    return f"{rung}, with {one['body']['hp'] - has['hp']} more hit points", f"This has come with it. {new}{SCHOOL.format(**school) if school else ''}"


# What the player sees

def view(scene) -> dict | None:
    if not (kind := of(scene)):
        return None
    one, data, level = scene.actor, scene.actor["data"], scene.actor["body"]["level"]
    on, here, unit, able = data.get("errand"), home(scene), kind.get("unit"), ripe(one)
    shown = lambda errand: {key: errand[key] for key in ("title", "about", "place", "hours", "danger", "who")} | {"pay": _worth(kind, errand)}
    return {"kind": data["trial"], "at": kind["at"], "home": here, "merit": data.get("merit", 0), "heat": data.get("heat", 0), "light": data.get("light", []), "ripe": able and ({"gate": mortal.REALMS[(level + 1) // 5]} if mortal.gate(level) and "open" not in data else scene.world.bodies.ahead(one)),
            "attained": data.get("attained", 0), "needed": thresholds()[level] if 0 < level < TOP else 0,
            "errand": on and {"title": on["title"], "about": _open(scene)[on["title"]]["about"], "mate": scene.world.thing(on["mate"])["name"]},
            "board": [shown(errand) for errand in board(scene)] if here and not on else [], "books": kind.get("books"), "chamber": kind.get("chamber"),
            "costs": {what: {"text": f"{cost} {unit}", "can": (data.get("merit", 0) if unit == "merit" else data["coin"] // mortal.COINS[unit]) >= cost} for what, cost in kind.get("costs", {}).items()}}
