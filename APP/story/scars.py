"""What stays in a body that has gone too far: injuries, deviations, strain and burdens with names of their own, and the scars and gifts that Heaven leaves.

A night brings back hit points and qi. A mark stays until it has been treated for days. It takes something from every roll it touches (mortal.off), some flare
when much qi goes through them and some at night, and the same thing once more makes the old one worse. A grave one that touches the way up shuts it, and so does
whatever the storm has left between somebody and their new realm (realm.py). A grave one also strains the Foundation somebody stands on, and its powers are silent
until that is mended. The texts are in scars.md, by what they come from, and those of a strain in the Bible, under its Foundation.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from . import dao, insight, mortal
from .world import DAY, clock_label

GRADES = ((), ("slight", 1, 12), ("notable", 3, 15), ("grave", 7, 18))  # days of treatment, and what they are rolled against
MUCH = 3  # so much qi at once goes through a body like high water

TREATED = """({name} spent {days} on nothing but {mark}, {helped}. How it feels: {feels} What was done for it: {treats} {came} It is {when}. Write the days in passing, what the treatment was like and what it cost them, and then how the body is on the last morning.)"""


@lru_cache(maxsize=1)
def every() -> dict[str, list[dict]]:
    """All of them, by what they come from."""
    keys = ("name", "kind", "path", "touches", "flares", "feels", "treats", "worse")
    text = Path(__file__).with_name("scars.md").read_text(encoding="utf-8")
    rows = lambda part: [dict(zip(keys, (cell.strip() for cell in row[2:].split(" | ")))) for row in part.splitlines() if row.startswith("- ")]
    return {part.partition("\n")[0]: [row | {"touches": row["touches"].split(", ")} for row in rows(part)] for part in ("\n" + text).split("\n# ")[1:]}


def fits(one: dict, source: str, weight: int = 1) -> list[dict]:
    """Those that can stay in this body from that. A grave one always touches the way up."""
    return [mark for mark in every()[source] if mark["path"] in ("any", *(path.split()[0] for path in one["body"]["paths"])) and (weight < 3 or "Breakthrough" in mark["touches"])]


def leave(one: dict, source: str, weight: int = 1, **more) -> list[dict]:
    """Something has gone wrong with a body, and stays in it: one of those that come from that ``source``, or the one that is given. Returns what the player should be told."""
    data = one["data"]
    mine = data.setdefault("marks", [])
    if old := next((mark for mark in mine if mark["from"] == source), None):
        return _worse(one, old, weight)
    mark = {**({} if "name" in more else mortal.chance.choice(fits(one, source, weight))), "from": source, "weight": weight, "most": weight, **more}
    mine.append(mark)
    return [{"type": "odds", "text": f"This stays in {one['name']}, {GRADES[weight][0]}: {mark['name']}. {mark['feels']}"}, *_shakes(one, mark)]


def _worse(one: dict, mark: dict, weight: int = 1) -> list[dict]:
    if mark["weight"] == 3:
        return []
    now = max(mark["weight"] + 1, weight)
    mark.update(weight=now, most=max(now, mark["most"]))
    return [{"type": "odds", "text": f"{mark['name']} is worse, and {GRADES[now][0]} by now. {mark['worse']}"}, *_shakes(one, mark)]


def strain(one: dict) -> str:
    """What has silenced the Foundation that somebody stands on, if anything has."""
    return next((mark["name"] for mark in one["data"].get("marks", []) if mark["from"] == "foundation"), "")


def _shakes(one: dict, mark: dict) -> list[dict]:
    """What is grave goes through to the Foundation. One of its own practices mends that again."""
    form = one["body"].get("foundation")
    return leave(one, "foundation", 2, **form["strain"], kind="strain", path="any", touches=["Cultivation"], flares="-", treats=mortal.chance.choice(form["mends"]), worse="It goes deeper into what everything else stands on.") if mark["weight"] == 3 and form and not strain(one) else []


def owes(world, one: dict) -> list[dict]:
    """A promise that somebody with qi has broken lies down beside them in the first night after it. The dead (manuals.py) have said what comes of theirs."""
    marks = []
    for promise in [each for each in world.broke(one) if "weighed" not in each["data"]] if one["body"]["level"] else []:
        world.change(promise["id"], data={**promise["data"], "weighed": True})
        marks += leave(one, f"promise {promise['id']}", 2, name=f"Debt to {promise['name']}", kind="burden", path="any", touches=["Cultivation", "Breakthrough"], flares="-", feels=promise["data"]["else"],
                       treats="Sit up with what was promised, and say aloud each evening what has kept you from it.", worse="It comes by day as well.") if "else" in promise["data"] else leave(one, "burden")
    return marks


def shuts(one: dict) -> str:
    """The mark that keeps somebody from going up, if one does."""
    return next((mark["name"] for mark in one["data"].get("marks", []) if "holds" in mark or mark["weight"] == 3 and "Breakthrough" in mark["touches"]), "")


def flares(one: dict) -> list[dict]:
    """Much qi has gone through a body, and something in it could not bear that."""
    data, sore = one["data"], max((mark for mark in one["data"].get("marks", []) if mark["flares"] == "qi"), key=lambda mark: mark["weight"], default=None)
    lost = min(mortal.hp(one) - 1, one["body"]["pb"]) if sore else 0
    data["hurt"] = data.get("hurt", 0) + lost
    return [{"type": "odds", "text": f"{sore['name']} flares: {lost} hit points"}] if lost > 0 else []


def emptied(one: dict) -> list[dict]:
    """Nothing is left in a pool that had something in it. Whoever does that to a body which is still exhausted by the last time has something to carry away from it."""
    data = one["data"]
    again, data["worn"] = data.get("worn", 0), data.get("worn", 0) + 1
    return [{"type": "odds", "text": f"Nothing is left, and {one['name']} is exhausted: −{2 * data['worn']} on every roll. A night takes back 2 of it"}] + (leave(one, "empty") if again else [])


def treat(scene, marks: list[dict], name: str) -> tuple[dict, str]:
    """Days of treatment, by whoever knows most of it, and a roll whether it took. Each time that it does, the mark is one grade lighter, and what was grave has taught them something in the end."""
    one, data, helper = scene.actor, scene.actor["data"], scene.friend()
    mark = next(each for each in data["marks"] if each["name"] == name)
    grade, days, dc = GRADES[mark["weight"]]
    counted = "a day" if days == 1 else f"{days} days"
    scene.passes(scene.world.now + days * DAY)
    mends = dao.carries(one, mends=True)
    roll = mortal.check(one, max(("Medicine", "Cultivation"), key=lambda skill: mortal.able(one, skill)[2]), dc - mends, "advantage" if helper else "")
    if roll["passed"]:
        marks += eases(one, mark)
        came = marks[-1]["text"].partition(": ")[2]
    else:
        mark["after"], came = scene.world.now + DAY, "It has not taken, and the body needs a day before anybody tries again."
        if roll["dc"] - roll["total"] >= 5:
            marks += _worse(one, mark)
            came = f"It went wrong. {mark['worse']}"
    mortal.staked(roll, f"to be rid of {mark['name']}, after {counted} of treatment")
    return roll, TREATED.format(name=one["name"], days=counted, mark=mark["name"], helped=f"with {helper['name']} at their side" if helper else "alone", feels=mark["feels"], treats=mark["treats"], came=came, when=clock_label(scene.world.now))


def eases(one: dict, mark: dict) -> list[dict]:
    """It is one grade lighter now. Returns what the player should be told, how it stands last."""
    data, marks = one["data"], []
    if mark.get("permanent") and mark["weight"] == 1:
        return [{"type": "rest", "text": f"{mark['name']}: The last trace stays."}]
    mark["weight"] -= 1
    if not mark["weight"]:
        data["marks"].remove(mark)
        if mark["most"] == 3:
            marks += insight.gains(one, f"{mark['name']}, Healed", f"got over {mark['name']}", "1d4")
        elif mark["kind"] == "burden":
            marks += insight.keeps(one, f"burden {mark['name']}", f"laid down a burden, {mark['name']}", 0)
        if "holds" in mark:  # the realm that was open and would not settle
            data["open"], data["boons"] = 2, [*data.get("boons", []), mark["holds"]]
            marks.append({"type": "got", "text": "What the storm has opened is quiet at last, and waits for a form"})
    return [*marks, {"type": "rest", "text": f"{mark['name']}: " + (f"It is better, and {GRADES[mark['weight']][0]} now." if mark["weight"] else "It is gone.")}]


def sheet(one: dict) -> list[str]:
    """What the game master has to know."""
    data = one["data"]
    out = [f"{one['name']} is exhausted. Everything takes twice the effort, and it shows."] if data.get("worn") else []
    if mine := data.get("marks"):
        out.append("What stays in their body, which only days of treatment change, and which comes up when they do something it touches: " + " ".join(f"{mark['name']}, {mark['kind'] if mark['kind'] == 'scar' else GRADES[mark['weight']][0]} ({', '.join(mark['touches'])}): {mark['feels']}" for mark in mine))
    if gifts := data.get("boons"):
        out.append("What Heaven's storm has left them, to their good: " + " ".join(f"{gift['name']}: {gift['text']}" for gift in gifts))
    return out


def view(scene) -> dict:
    """What the player sees of it."""
    data = scene.actor["data"]

    def takes(mark: dict) -> str:
        off = " and ".join(each for each in mark["touches"] if not mortal.astray(mark, each))
        return " and ".join([f"−{mark['weight'] if mark['weight'] < 3 else max(3, scene.actor['body']['pb'])} on {off}"] * bool(off) + ["the worse of two rolls for a breakthrough"] * mortal.astray(mark, "Breakthrough"))

    return {"worn": 2 * data.get("worn", 0), "shuts": shuts(scene.actor), "gifts": [{key: gift[key] for key in ("name", "text", "touches")} | {"used": bool(gift.get("used"))} for gift in data.get("boons", [])],
            "marks": [{"name": mark["name"], "grade": mark["kind"] if mark["kind"] == "scar" else GRADES[mark["weight"]][0], "feels": mark["feels"], "takes": takes(mark), "flares": mark["flares"], "holds": "holds" in mark,
                       **({} if mark["kind"] == "scar" or mark.get("permanent") and mark["weight"] == 1 else {"days": GRADES[mark["weight"]][1], "dc": GRADES[mark["weight"]][2], "ready": mark.get("after", 0) <= scene.world.now, "treats": mark["treats"]})} for mark in data.get("marks", [])]}
