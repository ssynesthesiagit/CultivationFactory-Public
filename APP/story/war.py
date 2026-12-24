"""A war: two crowds go at each other, and the character stands in the middle of one of them.

The land's file says who comes to blows, where and over what (regions/*_wars.md); one breaks out in every second season. Of the whole
crowd the game fights out what is near the character, blow by blow like any other fight (fight.py): the knot they stand in, and the
one on either side of it. The rest is counted. Every push costs both sides people, and it costs them more or less by how it goes near
the character. After three pushes it is decided, and everybody hears of it. Whoever goes down or walks off has the rest of it go on
without them, as it does when no player goes out at all.
"""
from __future__ import annotations

from functools import lru_cache
import random
import re

from . import days, mind, mortal, standing, treasures
from .world import DAY, HOUR, clock_label, listed

PUSHES = 3
STAYS = 4 * HOUR  # how long the next push waits for somebody who has other things to do
NEAR = ((0, 0, -1), (0, -1), (0, -1))  # who fights in each knot, on either side, by how far they are from the character's level
COSTS = (.1, .2)  # for each of the others who comes at them, so much of one goes down in a push
WITHOUT = (-.4, .8)  # how it goes near a character who is not there, from -1 to 1
DIES = (1 / 3, 1 / 2)  # of those who go down further along, on this side and on the other

GOES = """({name} has gone out with the others: {event}, at {at}. It is {clock}. {about} {ours} stand on this side, and {theirs} come against them. What is behind it, known to you alone: {why}
Beside {name} stand {beside}.
Straight at them come {foes}.
Further along, {along}.
Write how {name} comes in among all these people and finds a place, what the others there carry and say to each other while they wait, and how those who come against them get into sight. No blow falls yet.)"""
WON = " Further along, {winners} have brought down {beaten}."
OPEN = " Further along, {winners} and {beaten} are still at each other."
DEAD = " {dead} {are} dead."
COUNT = " Of the {ours[0]} on this side {ours[1]} are still standing, and of the {theirs[0]} who came against them {theirs[1]}."
QUIET = " Then the others draw back a little, and for an hour it is quiet: people drink, tie cloth around what bleeds and call names. Next {foes} will come at {name}.{leads} Tell in a few sentences what else {name} sees of all this from where they stand, and end the passage in that quiet. Nobody comes on yet."
LEADS = " {who} leads them all, and carries this: {prize}"
ENDS = " That was the last push, and this side has {how}. What people will say of it: {result} What was behind it all comes out now, in one thing that {name} sees or hears: {why}{paid} Tell how it ends all around {name}, and stop among those who are left."
PAID = " {clerk} has {pay} written down for {name}."
WITHOUT_THEM = " The rest of it goes over them and on, without {name}."
NOW = "({event}, at {at}: it is quiet between two pushes. {ours} are still standing on this side and {theirs} on the other. {foes} are over there, will come at {name} next, and wait for the sign; nobody comes on in this passage. What is behind it, known to you alone until it is over: {why})"


@lru_cache(maxsize=8)
def wars(region: str) -> list[dict]:
    text = (mortal.REGIONS / f"{region}_wars.md").read_text(encoding="utf-8")
    return [{"event": event, "place": place, "hour": int(hour), "strong": [int(ours), int(theirs)], "kind": kind, "leads": leads, "about": about, "whys": re.findall(r"^- (.+)$", whys, re.M), "before": before, "ends": [lost, held]}
            for event, place, hour, ours, theirs, kind, leads, before, about, whys, held, lost in
            re.findall(r"^## (.+)\n(.+?) \| (\d+) \| (\d+) \| (\d+) \| (.+?) \| (.+)\nBefore: (.+)\n(.+)\n((?:- .+\n)+)Held: (.+)\nLost: (.+)", text, re.M)]


def breaks(world, land: dict, at: int) -> dict:
    """The war of these two seasons."""
    every = list(wars(land["key"]))
    random.Random(world.reign).shuffle(every)
    return every[at // DAY // (2 * days.SEASON) % len(every)]


# The ranks

def _near(scene, step: int) -> int:
    """A level near the character's own, in the same realm: nobody stands against a whole realm."""
    level = scene.actor["body"]["level"]
    low = max(1, level // 5 * 5)
    return min(low // 5 * 5 + 4, max(low, level + step))


def _close(scene, war: dict) -> list[dict]:
    """Whoever has gone down is replaced, on both sides. Returns who is new near the character. In the last push the one who leads the others comes too."""
    world, one, new = scene.world, scene.actor, []
    for number, steps in enumerate(NEAR):
        ours, foes = war["knots"][number]
        if len(ours) <= (number == 0):  # nobody but the character
            for each in standing.company(scene, [_near(scene, step) for step in steps], but=[who for knot in war["knots"] for who in knot[0]], friends=True):
                ours.append(each["id"])
                war["homes"][str(each["id"])] = each["place"]
                new += [each] * (not number)
        if not foes:
            for at, step in enumerate(steps):
                leads = not number and not at and war["push"] == PUSHES - 1
                level = _near(scene, 1 if leads else step)
                each = scene.stranger(war["leads" if leads else "kind"], level, 14 + 4 * level + mortal.chance.randrange(8))
                if leads:
                    war["leader"] = each["id"]
                    treasures.lay(world, treasures.draw(mortal.chance, level, taken=treasures.there(world)), each["id"], scene.land["key"])
                foes.append(each["id"])
                war["homes"][str(each["id"])] = None
                new += [each] * (not number)
    for each in new:
        world.change(each["id"], place=scene.place["id"])
        world.learns(scene.ids, each["id"])
    for each in sum((foes for _, foes in war["knots"][1:]), []):  # they are in the crowd, and nobody whom the character could speak to
        world.change(each, place=None)
    war["until"] = world.now + STAYS
    scene.party["data"]["fight"] = {"who": one["id"], "sides": [list(side) for side in war["knots"][0]], "bout": False}
    return new


def off(world, one: dict) -> None:
    """Somebody who came with the others is gone with them, and nobody fights them again."""
    world.bodies.end(one)
    world.change(one["id"], place=None, data={key: value for key, value in one["data"].items() if key not in ("project", "path", "bears")})


def _names(world, ids: list[int]) -> str:
    return listed([world.thing(each) for each in ids])


def _known(people: list[dict]) -> str:
    return "; ".join(f"{each['name']} ({each['about'].rstrip('.')})" for each in people)


# Going out, and each push

def goes(scene, marks: list[dict]) -> str:
    """The character goes out with the others, to where it will come to blows."""
    world, one = scene.world, scene.actor
    war = {**breaks(world, scene.land, world.now)}
    world.set("clock", max(world.now, world.now // DAY * DAY + war["hour"] * HOUR))
    days.over(world, war["place"], world.now // DAY)
    scene.on_go(marks, war["place"])
    one["data"]["war"] = war = war | {"why": mortal.chance.choice(war["whys"]), "at": scene.place["id"], "left": list(war["strong"]), "push": 0, "homes": {}, "knots": [[[one["id"]], []], [[], []], [[], []]]}
    new, foes = _close(scene, war), war["knots"][0][1]
    return GOES.format(name=one["name"], event=war["event"], at=war["place"], clock=clock_label(world.now), about=war["about"], why=war["why"], ours=war["strong"][0], theirs=war["strong"][1],
                       beside=_known([each for each in new if each["id"] not in foes]), foes=_known([each for each in new if each["id"] in foes]),
                       along="; ".join(f"{_names(world, ours)} of this side stand against {_names(world, theirs)}" for ours, theirs in war["knots"][1:]))


def fought(scene, marks: list[dict], fights: list[dict]) -> str:
    """One push is over, in each knot as the game has fought it, the character's own first. Returns what the game master is told of all but that one."""
    world, one, war, kind, told = scene.world, scene.actor, scene.actor["data"]["war"], standing.of(scene), ""
    name, downs = one["name"], [0, 0]
    foes = sum((foes for _, foes in war["knots"]), [])
    for each, home in war["homes"].items():
        if home is None and int(each) not in foes and (lies := world.thing(int(each)))["place"] == war["at"] and not lies["state"]:
            off(world, lies)  # those of the push before are carried away
    for number, (knot, how) in enumerate(zip(war["knots"], fights)):
        for side, ids in enumerate(knot):
            downs[side] += sum(how["each"][each]["hp"] <= 0 for each in ids)
        if number:
            told += _along(scene, knot, how["won"])
    edge = downs[1] / sum(len(foes) for _, foes in war["knots"]) - downs[0] / sum(len(ours) for ours, _ in war["knots"])
    for knot, how in zip(war["knots"], fights):
        if how["won"] is not None:
            knot[not how["won"]] = []
    _push(war, edge, downs)
    if fights[0]["won"] == 1:
        ends(scene)
        return told + WITHOUT_THEM.format(name=name)
    told += COUNT.format(ours=(war["strong"][0], war["left"][0]), theirs=(war["strong"][1], war["left"][1]))
    if war["push"] == PUSHES:
        held = _held(war)
        for each in war["knots"][0][0][1:]:
            if not world.thing(each)["state"]:
                world.feels(each, one["id"], 2, f"stood beside them at {war['place']}")
        pay = kind["pay"][2 + held]
        standing.pay(scene, marks, pay, war["event"])
        marks.append({"type": "got" if held else "gone", "text": war["ends"][held]})
        ends(scene, scene.ids)
        return told + ENDS.format(how="held" if held else "lost", result=war["ends"][held], name=name, why=war["why"], paid=PAID.format(clerk=kind["clerk"], pay=f"{pay} {kind['unit']}", name=name))
    mortal.rest(one, False)
    world.set("clock", world.now + HOUR)
    new, (leader, *_) = _close(scene, war), war["knots"][0][1]
    leads = LEADS.format(who=world.thing(leader)["name"], prize=treasures.told(treasures.among(scene.items(leader)))) if leader == war.get("leader") else ""
    return told + QUIET.format(name=name, foes=_known(new) or _names(world, war["knots"][0][1]), leads=leads)


def _along(scene, knot: list[list[int]], won: int | None) -> str:
    """How it went in a knot further along, for everybody in it."""
    world = scene.world
    winners, beaten = ([world.thing(each) for each in side] for side in (knot if won != 1 else knot[::-1]))
    for each in (*winners, *beaten):
        world.change(each["id"], data={**each["data"], "fought": world.now})
    if won is None:
        return OPEN.format(winners=listed(winners), beaten=listed(beaten))
    dead = [each for each in beaten if mortal.chance.random() < DIES[not won] and not days.needed(world, scene.land, each)]
    for each in dead:
        scene.on_gone([], each["name"], f"killed by {winners[0]['name']}")
        if won:
            world.happened(f"{each['name']} was killed in {scene.actor['data']['war']['event']}.", place=scene.place["id"], region=scene.land["key"], reach="town", about=(*scene.ids, each["id"]))
    for each in beaten:
        if each not in dead and won == 0:
            off(world, each)
        elif each not in dead:
            world.change(each["id"], data={**each["data"], "fought": world.now, "lies": world.now + DAY})
    return WON.format(winners=listed(winners), beaten=listed(beaten)) + (DEAD.format(dead=listed(dead), are="is" if len(dead) == 1 else "are") if dead else "")


# What becomes of it

def _push(war: dict, edge: float, downs=(0, 0)) -> None:
    """What it costs the two crowds. ``edge`` is how much better it went for this side near the character, from -1 to 1, and ``downs`` who went down there."""
    (ours, theirs), costs = war["left"], mortal.chance.uniform
    war["left"] = [max(0, ours - downs[0] - round(theirs * costs(*COSTS) * (1 - edge))), max(0, theirs - downs[1] - round(ours * costs(*COSTS) * (1 + edge)))]
    war["push"] += 1


def _held(war: dict) -> bool:
    """Whoever has kept more of what they came with has the day."""
    ours, theirs = (left / strong for left, strong in zip(war["left"], war["strong"]))
    return ours >= theirs


def passes(world, land: dict, war: dict, at: int, about=()) -> None:
    """It goes on to its end by itself, and people hear of it. Somebody from here may not come home."""
    spot = world.named(war["place"], "place")
    if war["push"] < PUSHES:
        went = [one for kind in land["standing"].values() if "clerk" in kind for one in days.able(world, land, world.named(kind["at"], "place")["id"]) if not days.needed(world, land, one)]
        if went and mortal.chance.random() < DIES[0]:
            one = mortal.chance.choice(went)
            world.change(one["id"], f"Killed in {war['event']}", state="dead")
            world.bodies.end(one)
            world.happened(f"{one['name']} went out to {war['event']} and was killed at {war['place']}.", place=spot["id"], region=land["key"], reach="town", about=(one["id"],), at=at)
        while war["push"] < PUSHES:
            _push(war, mortal.chance.uniform(*WITHOUT))
    result = war["ends"][_held(war)]
    world.happened(result, place=spot["id"], region=land["key"], reach="region", about=about, at=at)
    world.note(spot["id"], result.rstrip("."))


def ends(scene, about=()) -> None:
    """It is over for the character. Whoever stood there with them stays until they go."""
    war = scene.actor["data"].pop("war")
    scene.party["data"].pop("fight", None)
    for each in sum((foes for _, foes in war["knots"][1:]), []):
        off(scene.world, scene.world.thing(each))
    passes(scene.world, scene.land, war, scene.world.now, about)
    scene.actor["data"]["field"] = {"at": war["at"], "until": scene.world.now + STAYS, "homes": war["homes"]}


# Between two pushes

def now(world, one: dict) -> str:
    war = one["data"]["war"]
    return NOW.format(event=war["event"], at=war["place"], ours=war["left"][0], theirs=war["left"][1], foes=_names(world, war["knots"][0][1]), name=one["name"], why=war["why"])


def view(war: dict) -> dict:
    return {"name": war["event"], "number": war["push"] + 1, "of": PUSHES, "left": war["left"], "strong": war["strong"]}
