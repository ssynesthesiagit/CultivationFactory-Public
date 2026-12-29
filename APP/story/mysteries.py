"""What nobody can explain: something that has happened in a town, with a true answer that is fixed from its first day.

The game begins one now and then where players are, or in some other city of their land (days.py). Three people are suspected and one of them did
it. What can be found out about it is written down as well, so that it adds up. The game leads whoever looks into it from one thing to the next, and
a roll decides whether that goes unnoticed. Whoever knows enough can say before everybody who it was, once: the people of a town listen to nobody a
second time. If nobody finds out, it comes to an end of its own. The texts are in ``regions/everywhere_mysteries.md``, and new ones are written as
the world goes on (fresh.py).
"""
from __future__ import annotations

import re

from . import atlas, danger, fight, heaven, insight, mind, mortal, pace, powers, roads, standing, treasures
from .world import DAY, clock_label

MOST, BEGINS, AWAY = 2, 1 / 6, 1 / 3  # so many are open in a land at a time, so often a day brings one if there are fewer, and so often it is in a city where nobody plays
LASTS = (20, 40)  # days until it comes to its end by itself
ENOUGH = 2  # how much somebody has to have found out before anybody listens to them
FIRST, NEXT = 10, 2  # what it takes to find out the first thing without being noticed, and how much more each one after it
PAYS = 5  # gold taels from the town, and as much again for every level of whoever did it
WARNED = 5  # days that are left at most, once the wrong one has been accused
BRINGS = 1 / 4  # how often the next matter is that one of those whom people suspect asks for help
LOOKS = re.compile(r"\b(investigat\w*|clues?|traces?|myster(?:y|ies)|look into|find out|get to the bottom)\b", re.I)
SAYS = re.compile(r"\b(accus\w+|it was|did (?:it|this|that)|guilty|murderer|killer|thief|culprit|behind (?:it|this|that|all)|confess\w*)\b", re.I)

PAGE = """WHAT NOBODY HERE CAN EXPLAIN, and people talk of it every day: {title}, for {since} now. {about} The town pays {pays} to whoever finds out.
Three are suspected. {who} {knows} Whoever is asked about it speaks out of fear or for their own good, each something else. You do not know who it was either, and only the game says what else comes to light: nobody confesses, and nobody else has seen anything."""
ASKS = "{who} is one of the three whom people suspect of this: {title}. {about} {who} says to have had nothing to do with it, and wants {name} to find out who it was before somebody comes with a rope. The town pays {pays} for that. {who} knows where one would have to begin: {where}."
FINDS = """({name} looks into what nobody here can explain, {title}: {about} After {hours} it is {when}. Write how {name} gets to the bottom of one thing in it, at this place: {place}. What it is like there, whom they have to talk to or get past, and then what they find out. This is it, and the reader has to learn all of it, plainly enough to draw a conclusion of their own: {clue}
Whoever left this behind is "somebody" and "they" to everybody who speaks of it, for nobody can say whether it was a man or a woman. Nobody says what it means or who did it, and neither do you.{more} Stop before {name}, who is "you", says or does anything about it.)"""
NOTICED = " But somebody has heard of all the questions. Outside waits {who}, {is_}, who has been paid not to say by whom. {name} is to swear that they will leave it alone, or be made to. It is plain how strong this one is. Nobody strikes yet."
WANTS = "{who} wants {name} to swear that they will ask no more questions about this: {title}."
RIGHT = """({name} says before everybody who was behind {title}: {who}. {looks}. And {name} is right. {truth} This is what they know, and they lay it out: {known}
Write how {name} says it, how it goes quiet, and how the last piece falls into place, so that the reader understands who did what, how and why. Then what {who} does, who is {is_}: they {how}. The town pays {pays}. Stop before {name}, who is "you", says what is to become of {who}.{force})"""
WRONG = """({name} says before everybody who was behind {title}: {who}. {looks}. And {name} is wrong. {known}, but none of it was this one's doing, and {who} can prove that here and now, with one thing that everybody can check. Somebody in the crowd breathes out, and nobody could say who.
Write how {name} says it, how it falls apart, and how people look at {name} afterwards. Nobody will listen to them about this again. Then what {who} does, who is {is_}: they {how}. Stop before {name}, who is "you", answers.{force})"""
STRIKES = " Nobody strikes yet. Two things have to be plain to the reader: that {who} is about to, and how strong {who} is."


def open_(world, region: str) -> list[dict]:
    return world.things("kind='mystery' AND state='' AND region=?", region)


# In the world

def goes_on(world, land: dict, at: int) -> None:
    """A day of it: one that nobody has got to the bottom of ends by itself, and now and then there is a new one."""
    now = open_(world, land["key"])
    for one in now:
        if one["data"]["until"] <= at:
            _closes(world, one, "over")
            world.happened(one["data"]["end"], place=one["place"], region=land["key"], reach="region", about=(one["id"],), at=at)
    there = world.things("kind='player' AND state='' AND region=?", land["key"])
    if not there or len(now) >= MOST or mortal.chance.random() >= BEGINS:
        return
    town = atlas.called(land["key"], world.thing(world.town(mortal.chance.choice(there)["place"]))["name"])
    if mortal.chance.random() < AWAY:
        town = mortal.chance.choice(list(atlas.read(land["key"], "cities").values()))
    if town and town["title"] in world.setting("ruins", []):
        return
    place = roads.there(world, land["key"], town)["id"] if town else world.town(world.named(land["start"], "place")["id"])
    if place not in [one["place"] for one in now]:
        begins(world, land, place, at)


def begins(world, land: dict, place: int, at: int) -> int:
    one, taken, who = world.fresh.take(land["key"], "mystery"), [row["name"] for row in world.rows("SELECT name FROM thing WHERE kind IN ('person','player')")], {}
    for key, (does, *known, why) in one["who"].items():
        name, words = mortal.stranger(mortal.chance, land, taken, mortal.chance.choice((34, 39, 46, 54, 61)), world.thing(world.town(place))["name"])
        taken.append(name)
        looks = " ".join(words.split(", ")[:2])
        who[key] = {"name": name, "about": f"{does[0].upper()}{does[1:]}, {'an' if looks[0] in 'AEIOUaeiou' else 'a'} {looks}. {name} {known[0]}. {'She' if 'woman' in looks else 'He'} {known[1]}. {why}"}  # nothing more, or it would look like a trace
    said = lambda text: text.format(**{key: each["name"] for key, each in who.items()})
    level = mortal.chance.choices(*danger.FORCED)[0]
    mystery = world.add("mystery", one["title"], one["about"], hidden=said(one["truth"]), place=place, region=land["key"])
    for key, each in who.items():
        each["id"] = world.add("person", each["name"], said(each["about"]), place=place, region=land["key"], data={"riddle": mystery},
                               hidden=f"Is suspected of this: {one['title']}. Whether they did it, nobody knows.")  # not even the game master, who would let it slip
    everybody = [each["id"] for each in who.values()]
    mortal.chance.shuffle(everybody)
    world.change(mystery, data={"who": everybody, "did": who["did"]["id"], "clues": [[where, what] for _, where, what in one["clues"]], "end": one["end"], "since": at, "until": at + mortal.chance.randint(*LASTS) * DAY, "pays": PAYS * (level + 1)})
    world.happened(f"{world.thing(place)['name']}: {one['about']}", place=place, region=land["key"], reach="region", about=(mystery, *everybody), at=at)
    return mystery


def _closes(world, one: dict, how: str) -> None:
    world.change(one["id"], state=how)
    for each in map(world.thing, one["data"]["who"]):
        world.change(each["id"], data={key: value for key, value in each["data"].items() if key != "riddle"})


# For the character

def found(one: dict, mystery: dict) -> int:
    """How much of it they know. Below nothing: they have accused the wrong one, and nobody listens to them any more."""
    return one["data"].get("clues", {}).get(str(mystery["id"]), 0)


def keeps(scene, mystery: dict, many: int) -> None:
    for one in scene.living:
        one["data"]["clues"] = one["data"].get("clues", {}) | {str(mystery["id"]): many}


def near(scene) -> list[dict]:
    """Those of the town where the character is, as long as people there listen to them."""
    if not standing.of(scene):
        return []
    world = scene.world
    towns = {world.town(scene.place["id"]), *([world.town(world.named(scene.land["start"], "place")["id"])] if standing.home(scene) else [])}
    return [one for one in open_(world, scene.land["key"]) if one["place"] in towns and found(scene.actor, one) >= 0]


def known(scene, one: dict) -> str:
    return " ".join(f"{where}: {what}" for where, what in one["data"]["clues"][:found(scene.actor, one)])


def _pays(one: dict) -> str:
    return f"{one['data']['pays']} GT"


def page(scene) -> str:
    """What the game master has to know of them."""
    world, name = scene.world, scene.actor["name"]
    return "\n".join(PAGE.format(title=one["name"], about=one["about"], since=atlas.label(max(1, (world.now - one["data"]["since"]) // DAY)), pays=_pays(one),
                                 who=" ".join(f"{each['name']}: {each['about']}." for each in map(world.thing, one["data"]["who"])),
                                 knows=f"{name} has found out this so far. {so_far}" if (so_far := known(scene, one)) else f"{name} has found out nothing yet.") for one in near(scene))


def brings(scene) -> tuple[dict, dict] | None:
    """Now and then one of the three comes to the character by themselves: who it is, and the matter (pace._matter)."""
    for one in near(scene):
        there = [each for each in map(scene.world.thing, one["data"]["who"]) if not each["state"] and "being" in each["data"]]
        if there and not found(scene.actor, one) and mortal.chance.random() < BRINGS:
            who = mortal.chance.choice(there)
            did = who["id"] == one["data"]["did"]
            return who, {"text": ASKS.format(who=who["name"], title=one["name"], about=one["about"], name=scene.actor["name"], pays=_pays(one), where=one["data"]["clues"][0][0]), "own": False,
                         "behind": f"{who['name']} {'has to hear how much can be found out, and asks after it once too often' if did else 'is afraid of being taken for whoever did it, and sleeps in another house every night'}"}
    return None


def meant(scene, words: str) -> dict[str, tuple[str, str, str]]:
    """For words that go after one of them, or name who it was (standing.meant)."""
    every = {}
    for one in near(scene):
        if len(one["data"]["clues"]) > found(scene.actor, one) and (LOOKS.search(words) or roads.called(one["name"], words)):
            every[f"Look into {one['name']}"] = ("trace", words, "")
        if found(scene.actor, one) >= ENOUGH and SAYS.search(words):
            every |= {f"Accuse {each['name']}": ("accuse", each["name"], "") for each in map(scene.world.thing, one["data"]["who"])}
    return every


def looks(scene, marks: list[dict], title: str) -> tuple[dict | None, str]:
    """The next thing that there is to find out, about one of these or about what the powerful are doing (powers.py). Returns the roll, whether anybody has noticed, and what the game master is told."""
    world, one = scene.world, scene.actor
    this = next((each for each in (*near(scene), *powers.near(scene)) if each["name"] == title.removeprefix("Look into ") and len(each["data"]["clues"]) > found(one, each)), None)
    if not this:
        return heaven.looks(scene, marks, title)
    many, hours = found(one, this), mortal.chance.randint(2, 5)
    where, clue = this["data"]["clues"][many]
    roll = mortal.staked(scene.check("Investigation", FIRST + NEXT * many, words="ask around"), "to ask without being noticed")
    scene.on_time(marks, f"{hours} hours")
    scene.on_go(marks, where, "", world.thing(this["place"])["name"])
    keeps(scene, this, many + 1)
    marks.append({"type": "got", "text": f"Found out: {title.removeprefix('Look into ')}, {many + 1} of {len(this['data']['clues'])}"})
    more, comes = "", {}
    if not roll["passed"]:
        new, level = mortal.chance.choice(scene.strangers()).rpartition(", ")[0], mortal.chance.choices(*danger.FORCED)[0]
        name = new.partition(",")[0]
        comes = {"threat": {"new": [[new, level]], "wants": WANTS.format(who=name, name=one["name"], title=this["name"])}}
        more = NOTICED.format(who=new, is_=danger.stands(level), name=one["name"])
    pace.begins(scene, comes)
    whole = powers.WHOLE.format(name=one["name"], truth=this["hidden"]) if many + 1 == len(this["data"]["clues"]) else ""
    return roll, (powers.FINDS if this["kind"] == "plot" else FINDS).format(name=one["name"], town=world.thing(this["place"])["name"], title=this["name"], about=this["about"], hours=f"{hours} hours", when=clock_label(world.now), place=where, clue=clue, more=more, whole=whole)


def accuses(scene, marks: list[dict], name: str) -> str:
    """The character says who it was. Returns what the game master is told."""
    world, one, name = scene.world, scene.actor, name.removeprefix("Accuse ")
    this, who = next(((each, who) for each in near(scene) if found(one, each) >= ENOUGH for who in map(world.thing, each["data"]["who"]) if who["name"] == name), (None, None))
    if not this:
        return ""
    told, title, right = known(scene, this), this["name"], who["id"] == this["data"]["did"]
    if right:  # only now does anybody see how strong they are and what they have, the game master too
        who["data"]["level"] = level = this["data"]["pays"] // PAYS - 1
        world.change(who["id"], data=who["data"])
        treasures.lay(world, treasures.draw(mortal.chance, treasures.carried(level), taken=treasures.there(world), land=scene.land['key']), who["id"], scene.land["key"])
    did = 0 if who["state"] else mind.toward(scene, who)
    strikes = did == 0 and not who["state"]
    keeps(scene, this, -1)
    scene.on_time(marks, "1 hour")
    if right:
        _closes(world, this, "solved")
        world.change(who["id"], hidden=this["hidden"])
        who = world.thing(who["id"])
        scene.on_coin(marks, one["name"], f"+{_pays(this)}", title)
        if "pay" in standing.of(scene):
            marks += standing.gain(one, standing.ATTAINED[3] * max(1, fight.level(who)))
        marks += insight.keeps(one, f"riddle {this['id']}", f"found out who was behind {title}", 1)
        world.happened(f"{one['name']} found out who was behind {title}: {who['name']}. {this['hidden']}", place=this["place"], region=scene.land["key"], reach="region", about=(this["id"], who["id"], *scene.ids))
    else:
        world.change(this["id"], data={**this["data"], "until": min(this["data"]["until"], world.now + WARNED * DAY)})
        world.feels(who["id"], one["id"], -5, f"was accused by them before everybody of being behind {title}, and was innocent")
        world.happened(f"{one['name']} said before everybody that {who['name']} was behind {title}, and was wrong.", place=this["place"], region=scene.land["key"], reach="town", about=(this["id"], who["id"], *scene.ids))
    marks.append({"type": "got" if right else "gone", "text": f"{'It was' if right else 'It was not'} {name}: {title}"})
    pace.begins(scene, {"threat": {"who": who["id"], "wants": f"{name} wants {'to get away from here, and nobody left who can say what they know' if right else one['name'] + ' to pay for the shame, with blood or on their knees'}."}} if strikes else {} if who["state"] else {"who": who["id"]})
    return (RIGHT if right else WRONG).format(name=one["name"], title=title, who=name, looks=who["about"], truth=this["hidden"], known=told, is_=danger.stands(fight.level(who)) if fight.level(who) else "a mortal", how="are dead, and answer nothing any more" if who["state"] else mind.HOW[did], pays=_pays(this), force=STRIKES.format(who=name) * strikes)


def view(scene) -> list[dict]:
    """For the player: those of this land, for people talk of them everywhere, and what they have found out."""
    world, here = scene.world, [one["id"] for one in near(scene)]
    return [{"title": one["name"], "about": one["about"], "town": world.thing(one["place"])["name"], "days": max(1, (world.now - one["data"]["since"]) // DAY), "pays": _pays(one), "here": one["id"] in here, "more": len(one["data"]["clues"]) > (many := found(scene.actor, one)),
             "found": [{"place": where, "text": what} for where, what in one["data"]["clues"][:many]], "who": [{"name": each["name"], "about": each["about"], "say": many >= ENOUGH} for each in map(world.thing, one["data"]["who"])]}
            for one in open_(world, scene.land["key"]) if standing.of(scene) and found(scene.actor, one) >= 0]
