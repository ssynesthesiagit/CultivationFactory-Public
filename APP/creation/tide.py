"""The short life of a Brimming keeper. The tide in a rare body pushes its keeper up one level every half year, wanted or not, until
it bursts them or they live past the last gate and have tamed it. Here is its clock, and every way to win time from it.

It stands with what the person is (``being``): ``tide`` holds the months ``until`` the next level, the levels let ``out`` and the
months still ``sealed``. A body that sleeps is kept there, and the sheet has none of its powers meanwhile. The Story moves the
clock with ``passes`` and asks ``rising`` before a level of GATES; the Gun page does the same with ``act``."""
from random import randint

from combat.inner_land import DEPTHS
from combat.sheet_fields import saving_throw_totals
from combat.spiritual_bodies import BODIES
from combat.table_advance import ability_modifier, current_scores
from proficiency_bonus import proficiency_bonus

from . import gun

GATES = (5, 10, 15, 21)
PUSH, SEAL = 6, 12  # months
CLASPS = {"tianxia.gun.dusk_clasp": [], "tianxia.gun.dawn_clasp": [], "tianxia.gun.double_clasp": ["tianxia.gun.dawn_clasp"]}  # what turns a body, and what is left of it


def of(being):
    """The tide of this person, or None for everybody without a rare body of the Gun."""
    body = being.get("spiritual_body") or being.get("tide", {}).get("body")
    return {"until": PUSH, "out": 0, "sealed": 0, **being.get("tide", {}), "body": body} if body and BODIES[body].get("kin") else None


def moves(being):
    """Whether the clock runs: not in a body that was turned."""
    return "spiritual_body" in being or being["tide"]["sealed"]


def holds(sheet):
    """Whether new levels have to wait: for those let out, or for the end of a seal."""
    tide = of(sheet.get("being", {}))
    return tide and (tide["out"] or tide["sealed"])


def asleep(being, sealed=0):
    """The body sleeps, and the dantian is one step shallower. Behind a seal it wakes again, a turned body sleeps for good."""
    depth = DEPTHS[max(0, DEPTHS.index(being.get("depth", "Brimming")) - 1)]
    return {**{key: value for key, value in being.items() if key != "spiritual_body"}, "depth": depth, "tide": {**of(being), "sealed": sealed}}


def passes(being, months):
    """Time goes by: the person after it, and how many times the tide pushed."""
    if not of(being) or not moves(being):
        return being, 0
    tide = of(being)
    under, was = min(months, tide["sealed"]), tide["sealed"]
    tide["sealed"] -= under
    tide["until"] -= months - under
    pushes = max(0, 1 + -tide["until"] // PUSH)
    tide["until"] += pushes * PUSH
    being = {**being, "tide": tide}
    if was and not tide["sealed"]:
        being.update(spiritual_body=tide["body"], depth="Brimming")
    return being, pushes


def rising(sheet, level, helped=False):
    """The night before a gate. ``helped``: a keeper of a higher realm holds the wrists."""
    kin = BODIES[sheet["being"]["spiritual_body"]]["kin"]
    dc = 10 + (level + 1) // 2
    helped = helped or any(row["heart"] and not row.get("aspect") and gun.KINDS[row["kind"]]["family"] == kin for row in sheet["gun"])
    save = saving_throw_totals(sheet["ability_scores_and_statistics"], {key: ability_modifier(score) for key, score in current_scores(sheet).items()},
                               proficiency_bonus(sheet["identity"]["cultivation_level"]))["CON"]
    totals = [max(randint(1, 20) for _ in range(1 + helped)) + save for _ in range(3)]
    return {"dc": dc, "totals": totals, "lives": sum(total >= dc for total in totals) >= 2}


def years(months):
    return f"{months} months" if months < 12 else "a year" if months == 12 else f"{months / 12:g} years"


def page(sheet):
    """What the Gun page says about the tide, and what can be done about it now."""
    being, level = sheet.get("being", {}), gun.level_of(sheet)
    if not (tide := of(being)):
        return None
    shown = {"name": BODIES[tide["body"]]["name"], "ways": []}
    if level >= GATES[-1]:
        return {**shown, "line": "You lived past the last gate. The tide is yours now."}
    turn = {"do": "turn", "label": "Turn the body", "line": "With a Dusk Clasp, a Dawn Clasp or both in a Double Clasp: a man wakes as a woman, a woman as a man. The tide lies still for good, your "
            "dantian is a step shallower, and the rare body sleeps.", "of": [{"id": i, "name": gun.KINDS[row["kind"]]["name"]} for i, row in enumerate(sheet["gun"]) if row["kind"] in CLASPS]}
    if not moves(being):
        return {**shown, "line": "The body was turned. It sleeps, and the tide lies still.", "ways": [turn]}
    gate = next(at for at in GATES if at > level)
    left = tide["sealed"] + tide["until"]
    line = f"The tide brings level {level + 1} in {years(left)}, wanted or not. The Rising of level {gate} is {years(left + PUSH * (gate - 1 - level))} away."
    if tide["out"]:
        line += f" Levels let out: {tide['out']}."
    if tide["sealed"]:
        return {**shown, "line": f"Sealed for {years(tide['sealed'])} more: the body sleeps, and you cannot grow. {line}", "ways": [WAIT]}
    feed = [{"id": i, "name": f"{gun.KINDS[row['kind']]['name']}, rank {row['rank']}"} for i, row in enumerate(sheet["gun"])
            if not row["heart"] and row["rank"] >= min(gun.rank_at(level), gun.MORTAL) and gun.KINDS[row["kind"]]["manner"] != "Grown in"]
    return {**shown, "line": line, "ways": [
        *([{"do": "out", "label": "Let a level out", "line": "A month of work at a spirit spring. You lose a level, and Gun too strong for you sleep. It comes back in half a year."}] if level > 1 else []),
        {"do": "feed", "label": "Feed it a Gun", "line": "A Gun of your own rank or above, for good. The next level comes half a year later.", "of": feed},
        turn,
        {"do": "seal", "label": "Have it sealed", "line": "A keeper a whole realm above you holds it down for a year. The rare body sleeps, and you cannot grow."}, WAIT]}


WAIT = {"do": "wait", "label": "Half a year passes", "line": "The tide does what it does."}


def act(sheet, saved, way, pick=None):
    """One of the ways on the growth record ``saved``; returns what there is to tell, and whether a new level waits to be chosen."""
    being = {**sheet["being"], "tide": of(sheet["being"])}
    tide, told, rises = being["tide"], "", False
    if way == "out":
        tide.update(out=tide["out"] + 1, until=PUSH)
    elif way == "seal":
        being = asleep(being, SEAL)
    elif way in ("feed", "turn"):
        kind = sheet["gun"][pick]["kind"]
        saved["gun"], saved["joined_moves"] = gun.change(sheet, "spend", [pick])
        if way == "feed":
            tide["until"] += PUSH
        else:
            saved["gun"] += [gun.jar(key, gun.choice) for key in CLASPS[kind]]
            being = asleep(being)
    else:
        being, pushes = passes(being, PUSH)
        level = gun.level_of(sheet) + 1
        if pushes and level in GATES:
            night = rising(sheet, level)
            told = f"The Rising of level {level}: {', '.join(map(str, night['totals']))} against DC {night['dc']}. "
            if not night["lives"]:
                return told + "The tide bursts you. In a Story this is the end; here nothing is changed.", False
        if pushes:
            told += f"The tide carries you to level {level}."
            if being["tide"]["out"]:
                being["tide"]["out"] -= 1
            else:
                rises = True
    saved["being"] = being
    return told, rises
