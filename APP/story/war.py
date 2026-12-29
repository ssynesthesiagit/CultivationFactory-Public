"""A war: two crowds go at each other, and the character stands in the middle of one of them.

The land's file (regions/*_wars.md) and whoever writes new ones (fresh.py) say who comes to blows, where and over what; one breaks out in every second season. To
any other house of the land (houses.py) comes one of its neighbours instead (regions/everywhere_wars.md). It is a war as well when anywhere in the story a crowd comes at the character. Of the whole crowd the game fights out what is near the character, blow by
blow like any other fight (fight.py): the knot they stand in, and the one on either side of it. The rest is counted. Every push costs both
sides people, and it costs them more or less by how it goes near the character. After three pushes it is decided, and everybody hears of
it. Whoever goes down or walks off has the rest of it go on without them, as it does when no player goes out at all: one knot is fought for
every push that is left (afar.py), and the crowds go by that.
"""
from __future__ import annotations

from functools import lru_cache
import re

from . import afar, days, fight, houses, insight, mind, mortal, powers, standing, treasures
from .world import DAY, HOUR, clock_label, listed

PUSHES = 3
STAYS = 4 * HOUR  # how long the next push waits for somebody who has other things to do
NEAR = (3, 2, 2)  # how many fight in each knot, on either side
COSTS = (.1, .2)  # for each of the others who comes at them, so much of one goes down in a push
KNOT = 2  # how many fight on either side where no character is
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
ENDS = " That was the last push, and this side has {how}. What people will say of it: {result}{behind} Tell how it ends all around {name}, and stop among those who are left."
BEHIND = " What was behind it all comes out now, in one thing that {name} sees or hears: {why} {paid}."
PAID = "{clerk} has {pay} written down for {name}"
WITHOUT_THEM = " The rest of it goes over them and on, without {name}."
NOW = "({event}, at {at}: {when}. {ours} are still standing on this side and {theirs} on the other. {foes} are over there, will come at {name} next, and wait for the sign; nobody comes on in this passage.{beside}{behind})"
BESIDE = " {names} will meet them at the side of {name}."
YET = " What is behind it, known to you alone until it is over: {why}"
CAME = ("At {place}, {ours} had to give way to {theirs}.", "At {place}, {theirs} had to give way to {ours}.")


@lru_cache(maxsize=None)
def wars(region: str) -> list[dict]:
    text = (mortal.REGIONS / f"{region}_wars.md").read_text(encoding="utf-8")
    return [{"event": event, "place": place, "hour": int(hour), "strong": [int(ours), int(theirs)], "kind": kind, "leads": leads, "about": about, "whys": re.findall(r"^- (.+)$", whys, re.M), "before": before, "ends": [lost, held]}
            for event, place, hour, ours, theirs, kind, leads, before, about, whys, held, lost in
            re.findall(r"^## (.+)\n(.+?) \| (\d+) \| (\d+) \| (\d+) \| (.+?) \| (.+)\nBefore: (.+)\n(.+)\n((?:- .+\n)+)Held: (.+)\nLost: (.+)", text, re.M)]


def breaks(world, land: dict, at: int) -> dict:
    """The war of these two seasons. It is settled when somebody first asks for it."""
    this, known = str(at // DAY // (2 * days.SEASON)), world.setting(f"war {land['house']}", {})
    if this not in known:
        last = dict([*known.items()][-1:])
        known = last | {this: world.fresh.take(land["key"], "war") if land["house"] == land["key"] else _feud(world, land, [one["event"] for one in last.values()])}
        with world.saving():  # a page only looks, and what it was shown has to hold
            world.set(f"war {land['house']}", known)
    return known[this]


def _feud(world, land: dict, last: list[str]) -> dict:
    """Another house of the land comes against this one: the one with which it is at war (powers.py), or whichever it is this time."""
    one = mortal.chance.choice([one for one in wars("everywhere") if one["event"] not in last])
    foe = mortal.region(mortal.chance.choice([house for house in (land["key"], *houses.every(land["key"])) if house != land["house"]]))
    names = {"house": land["sect"], "tribe": land["tribe"], "town": land["map"]["town"], "foe": foe["sect"], "foetown": foe["map"]["town"], "colours": foe["standing"]["disciple"]["wears"]} | (strife := powers.against(world, land))
    said = lambda text: text.format(**names)
    return one | {key: strife[key] for key in ("strife", "side") if strife} | {"place": land["spots"][one["place"]], **{part: said(one[part]) for part in ("kind", "leads", "about", "before")}, **{part: [*map(said, one[part])] for part in ("whys", "ends")}}


def _homes(land: dict) -> list[dict]:
    """Where those are at home who go out here: everybody of the land's own town, and from another house nobody but its disciples."""
    return [kind for rank, kind in land["standing"].items() if "clerk" in kind and (rank == "disciple" or land["house"] == land["key"])]


# The ranks

def _close(scene, war: dict) -> list[dict]:
    """Whoever has gone down is replaced, on both sides, as long as somebody is left. Returns who is new near the character. In the last push the one who leads the others comes too."""
    world, one, new = scene.world, scene.actor, []
    knots = war["knots"] = war["knots"] + [[[], []] for _ in NEAR[len(war["knots"]):]]
    there = lambda side: sum((knot[side] for knot in knots), [])
    for number, many in enumerate(NEAR):
        ours, foes = knots[number]
        if (short := min(many + (not number) - len(ours), war["left"][0] - len(there(0)))) > 0:
            for each in _beside(scene, war, standing.levels(scene, short), there(0)):
                ours.append(each["id"])
                war["homes"][str(each["id"])] = each["place"]
                new += [each] * (not number)
        if ours and len(foes) < many:
            leads = not number and not foes and war["push"] == PUSHES - 1
            for at, level in enumerate(standing.levels(scene, max(not foes, min(many - len(foes), war["left"][1] - len(there(1)))))):
                each = _leader(scene, war) if leads and not at else _come(scene, war["kind"], level)
                foes.append(each["id"])
                war["homes"].setdefault(str(each["id"]), None)
                new += [each] * (not number)
    knots[:] = [knot for knot in knots if all(knot)]
    for each in new:
        world.change(each["id"], place=scene.place["id"])
        world.learns(scene.ids, each["id"])
    for each in sum((foes + ("mine" in war) * ours for ours, foes in knots[1:]), []):  # they are in the crowd, and nobody whom the character could speak to
        world.change(each, place=None)
    war["until"] = world.now + STAYS
    scene.party["data"]["fight"] = {"who": one["id"], "sides": [list(side) for side in war["knots"][0]], "bout": False}
    return new


def _beside(scene, war: dict, levels: list[int], but: list[int]) -> list[dict]:
    """Whoever steps up on this side: from the town, or from the crowd that the character came with."""
    if "why" in war and scene.land.get("hosts") == "dead":
        return [_come(scene, f"Soldier of the {scene.land['sect']}", level) for level in levels]
    if "why" in war:
        return standing.company(scene, levels, but=but, friends=True)
    return [_come(scene, war["mine"], level) for level in levels if war["mine"]]


def _come(scene, what: str, level: int) -> dict:
    """One of many, and they fight like it (``crowd``)."""
    return scene.stranger(what, *_like(level), host=powers.host(scene.land["key"], what, ranks=True), crowd=True)


def _like(level: int) -> tuple[int, int]:
    """Somebody who has come this far, and the age for it."""
    return level, 14 + 4 * level + mortal.chance.randrange(8)


def _leader(scene, war: dict) -> dict:
    """The one who leads the others, as far as anybody comes in this realm, and carries something."""
    world, level = scene.world, standing.rungs(scene)[-1]
    each = world.thing(war["leader"]) if "leader" in war else scene.stranger(war["leads"], *_like(level))
    war["leader"] = each["id"]
    if not treasures.among(scene.items(each["id"])):
        treasures.lay(world, treasures.draw(mortal.chance, treasures.carried(level), taken=treasures.there(world), land=scene.land['key']), each["id"], scene.land["key"])
    return each


def off(world, one: dict) -> None:
    """Somebody who came with the others is gone with them, and nobody fights them again."""
    world.bodies.end(one)
    world.change(one["id"], place=None, data={key: value for key, value in one["data"].items() if key not in ("project", "path", "version", "bears")})


def _names(world, ids: list[int]) -> str:
    return listed([world.thing(each) for each in ids])


def _known(people: list[dict]) -> str:
    return "; ".join(f"{each['name']} ({each['about'].rstrip('.')})" for each in people)


# How it begins, and each push

def begins(scene, ours: list[str], theirs: list[str]) -> str:
    """Somewhere in the story more people come at the character than can be fought one by one. It is no war if they are only a few, or have no qi, or stand in another realm."""
    world, one, place = scene.world, scene.actor, scene.place
    few = lambda side: [part for part in side if fight.count(part) <= fight.SIDE]
    crowd = lambda side: next((fight.CROWD.match(part)[2] for part in side if part not in few(side)), "")
    def rank(what):
        if powers.host(scene.land["key"], what, powers._here(scene), True):
            return one["body"]["level"]
        return mind.level({"name": "", "about": f"{fight.one_of(what)}, aged 20", "data": {}})
    if not (they := crowd(theirs)) or not (level := rank(they)) or mortal.realm(level) != mortal.realm(one["body"]["level"]):
        return ""
    friends, known = ([each for each in fight.ready(scene, fight.side(scene, few(side))) if each is not one] for side in (ours, theirs))
    known = [each for each in known if mortal.realm(fight.level(each)) == mortal.realm(one["body"]["level"])]  # whoever stands a realm above has their like to look for in all this
    for each in (*friends, *known):
        world.change(each["id"], data={**each["data"], "level": mind.level(each)})
    strong = [sum(map(fight.count, side)) for side in (ours, theirs)]
    words = [listed([one if scene._who(part) is one else {"name": part} for part in side]) for side in (ours, theirs)]
    one["data"]["war"] = war = {"event": "The battle", "place": place["name"], "at": place["id"], "kind": fight.one_of(they), "leads": f"leader of the {they}", "mine": fight.one_of(mine) if (mine := crowd(ours)) and rank(mine) else "",
                                "ends": [end.format(place=place["name"], ours=words[0], theirs=words[1]) for end in CAME], "strong": strong, "left": list(strong), "push": 0, "homes": {str(each["id"]): each["place"] for each in known},
                                "knots": [[[one["id"], *(each["id"] for each in friends)], [each["id"] for each in known[1:]]]]} | ({"leader": known[0]["id"]} if known else {})
    _close(scene, war)
    return fight.BEGUN.format(name=one["name"], foe=_names(world, war["knots"][0][1]), sprung="", new=f" They are the first of {words[1]}.")


def goes(scene, marks: list[dict]) -> str:
    """The character goes out with the others, to where it will come to blows."""
    world, one = scene.world, scene.actor
    war = {**breaks(world, scene.land, world.now)}
    world.set("clock", max(world.now, world.now // DAY * DAY + war["hour"] * HOUR))
    days.over(world, war["place"], world.now // DAY)
    scene.on_go(marks, war["place"])
    one["data"]["war"] = war = war | {"why": mortal.chance.choice(war["whys"]), "at": scene.place["id"], "left": list(war["strong"]), "push": 0, "homes": {}, "knots": [[[one["id"]], []]]}
    new, foes = _close(scene, war), war["knots"][0][1]
    return GOES.format(name=one["name"], event=war["event"], at=war["place"], clock=clock_label(world.now), about=war["about"], why=war["why"], ours=war["strong"][0], theirs=war["strong"][1],
                       beside=_known([each for each in new if each["id"] not in foes]), foes=_known([each for each in new if each["id"] in foes]),
                       along="; ".join(f"{_names(world, ours)} of this side stand against {_names(world, theirs)}" for ours, theirs in war["knots"][1:]))


def joins(scene, lead: dict) -> None:
    """A friend takes their place in the knot of whoever has gone out, and keeps it until it is over or they go."""
    lead["data"]["war"]["knots"][0][0].append(scene.actor["id"])
    scene.party["data"]["fight"]["sides"][0].append(scene.actor["id"])


def parts(scene) -> None:
    """Whoever leaves the others has left their knot as well."""
    one = scene.actor["id"]
    for war in (each["data"]["war"] for each in scene.players if each is not scene.actor and "war" in each["data"]):
        for side in (war["knots"][0][0], scene.party["data"]["fight"]["sides"][0]):
            side[:] = [each for each in side if each != one]


def _players(scene, war: dict) -> list:
    """The same scene for each of the players who stand in it."""
    return [scene.beside(one["id"]) for one in scene.players if one["id"] in war["knots"][0][0]]


def fought(scene, marks: list[dict], fights: list[dict]) -> str:
    """One push is over, in each knot as the game has fought it, the character's own first. Returns what the game master is told of all but that one."""
    world, one, war, told = scene.world, scene.actor, scene.actor["data"]["war"], ""
    name, downs, there = one["name"], [0, 0], _players(scene, war)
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
    war["left"] = [max(left, sum(len(knot[side]) for knot in war["knots"])) for side, left in enumerate(war["left"])]  # whoever still stands near the character has not fallen in the count
    if fights[0]["won"] == 1:
        ends(scene)
        return told + WITHOUT_THEM.format(name=name)
    told += COUNT.format(ours=(war["strong"][0], war["left"][0]), theirs=(war["strong"][1], war["left"][1]))
    if war["push"] == PUSHES or not war["left"][1]:
        held = _held(war)
        for each in map(world.thing, war["knots"][0][0]):
            for player in there if each["kind"] == "person" and not each["state"] else ():
                world.feels(each["id"], player.actor["id"], 2, f"stood beside them at {war['place']}")
        behind = ""
        if "why" in war:
            paid = []
            for player in there:
                kind = standing.of(player)
                standing.pay(player, marks, kind["pay"][2 + held], war["event"])
                paid.append(PAID.format(clerk=kind["clerk"], pay=f"{kind['pay'][2 + held]} {kind['unit']}", name=player.actor["name"]))
            behind = BEHIND.format(name=name, why=war["why"], paid=", and ".join(paid))
        marks.append({"type": "got" if held else "gone", "text": war["ends"][held]})
        for player in there:
            marks += insight.keeps(player.actor, f"war {mortal.realm(player.actor['body']['level'])}", f"fought at {war['place']} until it was over", 1)
        ends(scene, scene.ids)
        return told + ENDS.format(how="held" if held else "lost", result=war["ends"][held], name=name, behind=behind)
    for player in there:
        mortal.rest(player.actor, False)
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
    for each in beaten:  # before the deaths, because a death may shake whoever lies beside it
        if each not in dead and won == 0:
            off(world, each)
        elif each not in dead:
            world.change(each["id"], data={**each["data"], "fought": world.now, "lies": world.now + DAY})
    for each in dead:
        scene.on_gone([], each["name"], f"killed by {winners[0]['name']}")
        if won:
            world.happened(f"{each['name']} was killed in {scene.actor['data']['war']['event']}.", place=scene.place["id"], region=scene.land["key"], reach="town", about=(*scene.ids, each["id"]))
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


def passes(world, land: dict, war: dict, at: int, about=(), level: int = 1) -> None:
    """It goes on to its end without a character: for every push that is left one knot is fought, by people of the town and others of the realm of this ``level``."""
    pushes, ours = range(PUSHES - war["push"]) if all(war["left"]) else (), "whys" in war or war["mine"]
    if not (pushes and ours):
        return _settled(world, land, war, at, about)
    rungs = mortal.within(level)
    if "whys" not in war:
        went, comer = [], war["mine"]
    elif land.get("hosts") == "dead":
        went, comer = [], f"Soldier of the {land['sect']}"
    else:
        went = [one for kind in _homes(land) for one in days.able(world, land, world.named(kind["at"], "place")["id"], rungs[0], rungs[-1]) if not days.needed(world, land, one)]
        mortal.chance.shuffle(went)
        comer = next(kind["bouts"]["comer"] for kind in _homes(land) if "bouts" in kind)
    new = lambda what: days.stranger(world, land, what, *_like(days.met(rungs, 1)[0]), host=powers.host(land["key"], what, ranks=True))
    knots = [[[went.pop() if went else new(comer) for _ in range(KNOT)], [new(war["kind"]) for _ in range(KNOT)]] for _ in pushes]
    afar.begins(world, "war", land, world.named(war["place"], "place")["id"], knots, at, war=war, about=list(about))


def decided(world, land: dict, now: dict, fights: list[dict]) -> None:
    """The knots have been fought, and people hear of it. Somebody from here may not come home."""
    war, spot = now["war"], now["place"]
    for how in fights:
        downs = afar.down(how)
        _push(war, (len(downs[1]) - len(downs[0])) / KNOT, tuple(map(len, downs)))
        for each in sum(how["sides"], []):
            one = world.thing(each["id"])
            if not one["place"]:
                off(world, one)
            elif one["id"] in downs[0] and mortal.chance.random() < DIES[0]:
                world.change(one["id"], f"Killed in {war['event']}", state="dead")
                world.bodies.end(one)
                world.happened(f"{one['name']} went out to {war['event']} and was killed there.", place=spot, region=land["key"], reach="town", about=(one["id"],), at=now["at"])
    _settled(world, land, war, now["at"], now["about"])


def _settled(world, land: dict, war: dict, at: int, about) -> None:
    result, spot = war["ends"][_held(war)], world.named(war["place"], "place")["id"]
    world.happened(result, place=spot, region=land["key"], reach="region", about=about, at=at)
    world.note(spot, result.rstrip("."))
    if "strife" in war:
        powers.counts(world, land, war["strife"], war["side"] if _held(war) else 1 - war["side"], at)


def ends(scene, about=()) -> None:
    """It is over for the character. Whoever stood there with them stays until they go."""
    war = scene.actor["data"].pop("war")
    scene.party["data"].pop("fight", None)
    for each in sum((foes for _, foes in war["knots"][1:]), []):
        off(scene.world, scene.world.thing(each))
    passes(scene.world, scene.land, war, scene.world.now, about, scene.actor["body"]["level"])
    scene.actor["data"]["field"] = {"at": war["at"], "until": scene.world.now + STAYS, "homes": war["homes"]}


# Between two pushes

def now(scene, one: dict) -> str:
    world, war = scene.world, one["data"]["war"]
    friends = [each.actor for each in _players(scene, war) if each.actor is not one]
    return NOW.format(event=war["event"], at=war["place"], when="it is quiet between two pushes" if war["push"] else "nobody has struck yet", ours=war["left"][0], theirs=war["left"][1],
                      foes=_names(world, war["knots"][0][1]), name=one["name"], beside=BESIDE.format(names=listed(friends), name=one["name"]) if friends else "", behind=YET.format(why=war["why"]) if "why" in war else "")


def view(war: dict) -> dict:
    return {"name": war["event"], "number": war["push"] + 1, "of": PUSHES, "left": war["left"], "strong": war["strong"]}
