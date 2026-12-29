"""Blind stones: what people bet on in this land when they have three coppers left, or a house.

Six of them are for sale every day, one from each bed, and what is in them is settled before anybody looks: gravel, spirit crystal,
a thing from before (or one of the Bible's treasures), or something alive. The player sees a skin and two signs, which tell the truth two times
in three; a third sign, a true one, is found out only by a roll. Whoever pays has the first cut made and sees what shows. Somebody who is
there offers for the stone as it lies. Then it is cut further, or sold and cut before everybody's eyes. What wakes in one is a
matter like any other (pace.py), and whoever was turned down may come after what was in it (great.py). The story does not move on while
the player looks at stones: they may take as long over it as they like.

``one["data"]["stone"]`` is the stone that a character has under the saw. The skins, signs and first cuts are in ``regions/*_stones.md``.
"""
from __future__ import annotations

from functools import lru_cache
import random
import re

from . import book, great, mortal, pace, treasures
from .world import DAY, clock_label

INSIDE = ("thing", "alive", "light", "grey")
BEDS = ((.04, .05, 0), (.06, .05, 0), (.1, .06, 0), (.14, .07, 0), (.18, .08, 0), (.22, .1, 1))  # from the cheapest to the dearest: how often there is a thing in a stone, how often something alive, and the grade of the things
LIGHT = .3
TRUE = 2 / 3  # how often a sign or the listener is right
VEIN = 1 / 20  # one light in twenty is a vein that makes its owner rich
OFFERED = (.5, .8)  # of what the first cut makes of a stone, for whoever does not dare to go on
MADE = 9 / 10  # what somebody made is from before, most of the time; the rest is of the Bible's kinds, and may be anything
LUCK = 1 / 10  # that it is a grade better than what else comes from there
FEE = "1 ST"
HEARS = {"thing": "something that has edges", "alive": "something that holds its breath", "light": "water, far off", "grey": "gravel"}

COMES = """({name} has come to {at}: {about} It is {clock}. {goes} Write how {name} comes in among the people there, what the place is like, and {then}. Stop before {name} does anything.)"""
THEIRS = "Somebody else's stone is just under the saw: {who} ({looks}) has paid {price} for {stone}, {bed}, and {came}"
OWN = "{stone}, which is {name}'s, still lies under the saw as they left it, cut a hand deep, and nobody else has got their turn. {window}"
BARE = "The blocks are nearly bare: most of today's stones have been bought and cut, and the next cart comes tomorrow."
OTHERS = {"grey": "it is gravel all the way through.", "light": "there is spirit crystal in it, about as much as was paid for it.", "thing": "something falls out of it that somebody has made; {who} puts it under their coat and is gone before anybody has seen it well.",
          "alive": "something in it breathes out, once. {keeper} has it nailed into a crate, and nobody says a word."}
LOOKS = """{name} is still choosing. This passage answers what they just did or asked, and nothing else happens: what they see, feel or hear on the stones they turn to, or what somebody there says to them about these, right or wrong. Nobody pays for a stone here, and none is cut. 70 to 110 words, in one or two paragraphs."""
STONY = re.compile(r"\b(?:stones?|blocks?|saw|signs?|reads?|listens?)\b", re.I)

BENCH = """ON THE BLOCKS AT {at} today: blind stones, uncut, and no others are for sale. Nobody knows what is in them, and neither do you. {name} buys one by saying so, and then the game settles what comes of it; in this passage nobody pays for a stone, and none is cut.
{stones}"""
STONE = "- {name} ({price}), {bed}: {look}. {seen}. Only a roll that succeeds finds out this as well: {hidden}."
LISTENS = " For {fee} {listener} says that he hears {hears} in it."
UNDER = """UNDER THE SAW AT {at} lies {stone}, which is {name}'s and was cut a hand deep. {window} {offer}It stays like that in this passage: nobody cuts further, and nobody sells it."""
OFFERS = "{by} has offered {offer} for it as it lies. "
DEAR = """({name} wants {stone}, which costs {price}, and has {coin}. {keeper} gives nobody anything on trust. Write how {name} asks for it and what they get to hear, from him and from those who stand around, in 50 to 70 words. Nobody pays it for them, and the stone stays on its block, uncut.)"""
BUYS = """({name} has paid {price} for a blind stone at {at}, {bed}: {stone}, {look}. {seen}. {keeper} has made the first cut, a hand deep. {window} {offer}It is {clock}. Write how the stone comes under the saw and who crowds around it, the cut, and then what shows, close up, and what people make of it{speaks}. What is inside nobody knows, and neither do you: promise nothing. Stop there, before {name} has it cut further, sells it or walks away.)"""
OPENS = """({how}, and {stone} falls apart under the saw. {came} It is {clock}. Write the last of the cut and the breath that everybody holds, what lies there then, close up, and what the yard does: {crowd}.{after})"""
CAME = {
    "grey": "It is gravel, grey all the way through, and worth nothing.",
    "light": "There is spirit crystal in it. The yard weighs it, takes off the tenth for the Audit and pays {owner} {worth} for it.",
    "vein": "There is a vein of spirit crystal in it as thick as an arm, the best in years. The yard weighs it twice, takes off the tenth for the Audit and pays {owner} {worth} for it. Lanterns are hung out.",
    "thing": "In it lies this, and it is {owner}'s now: {what}"}
CROWD = {"grey": "who laughs, who looks away, and who is already buying the next one", "light": "who counts along, and who has lost on the same day", "vein": "who shouts, who weeps, and who has begun to look at {owner} differently",
         "thing": "who wants to touch it, who wants to buy it, and who goes away quickly to tell somebody"}
WAKES = """({how}, and {stone} opens under the saw. It is {clock}. What was in it is alive. {matter} Open with the last of the cut: the two halves, the breath that everybody holds, and how it comes out, close up. Then write the rest of this just as it stands here, with all of it said outright, in speech: who wants what, what {name} gets for it, and what happens otherwise. 100 to 160 words, in short paragraphs. Stop before {name} answers.)"""


@lru_cache(maxsize=None)
def _written(key: str) -> dict[str, dict[str, list[str]]]:
    """The beds, skins, signs and first cuts of this land's stones."""
    parts: dict[str, dict[str, list[str]]] = {}
    for part, name, rows in book.cases(mortal.REGIONS / f"{key}_stones.md"):
        parts.setdefault(part, {})[name] = rows
    return parts


def bench(scene) -> list[dict]:
    """The stones on the blocks today, dearer and dearer, without those that have been sold."""
    world, has, today = scene.world, _written(scene.land["key"]), scene.world.now // DAY
    dice, signs, out = random.Random(f"{world.reign} stones {today}"), has["Signs"], []
    for skin, bed, (thing, alive, grade) in zip(dice.sample(list(has["Skins"]), len(BEDS)), has["Beds"], BEDS):
        inside = dice.choices(INSIDE, (thing, alive, LIGHT, 1 - thing - alive - LIGHT))[0]
        others = [each for each in INSIDE if each != inside]
        true, lies, (name, cost) = dice.sample(signs[inside], 3), dice.sample([sign for each in others for sign in signs[each]], 2), bed.split(" | ")
        seen = [sign if dice.random() < TRUE else lie for sign, lie in zip(true, lies)]
        out.append({"name": skin, "look": has["Skins"][skin][0], "bed": name, "about": has["Beds"][bed][0], "inside": inside, "grade": grade, "price": int(float(f"{int(cost) * dice.uniform(.8, 1.3):.1g}")),
                    "seen": ". ".join(sign[0].upper() + sign[1:] for sign in seen), "hidden": true[2], "hears": HEARS[inside if dice.random() < TRUE else dice.choice(others)]})
    return [stone for stone in out if stone["name"] not in _sold(world, today)]


def _sold(world, day: int) -> list[str]:
    on, names = world.setting("stones") or [day, []]
    return names if on == day else []


def _here(scene) -> bool:
    return scene.place["name"] == scene.land.get("stones", {}).get("at")


def _near(scene) -> bool:
    """Is the yard in the same town, for somebody who has nothing else to do?"""
    world = scene.world
    return "stones" in scene.land and not scene.leads and world.town(scene.place["id"]) == world.town(world.named(scene.land["stones"]["at"], "place")["id"])


def _folk(scene) -> list[dict]:
    """Those who are at the yard every day, wherever a story has taken them in between."""
    there = [scene.world.named(one["name"], "person") for one in scene.land["people"] if one["at"] == scene.land["stones"]["at"]]
    return [one for one in there if not one["state"]]


def _bidder(scene) -> dict | None:
    """Whoever has offered for the stone under the saw, as long as they are there."""
    by = scene.world.thing(scene.actor["data"]["stone"].get("by"))
    return by if by and not by["state"] and by["place"] == scene.place["id"] else None


def page(scene) -> str:
    """At the yard, what is on the blocks and under the saw, for the game master."""
    if not _here(scene):
        return ""
    world, land, one, out = scene.world, scene.land["stones"], scene.actor, []
    if stone := one["data"].get("stone"):
        by = _bidder(scene)
        out.append(UNDER.format(at=land["at"], stone=stone["name"], name=one["name"], window=stone["window"], offer=by and OFFERS.format(by=by["name"], offer=mortal.coins(stone["offer"])) or ""))
    listens = "" if world.named(land["listener"], "person")["state"] else LISTENS
    stones = "\n".join(STONE.format(**{**each, "price": mortal.coins(each["price"])}) + listens.format(fee=FEE, listener=land["listener"], hears=each["hears"]) for each in bench(scene))
    return "\n\n".join([*out, BENCH.format(at=land["at"], name=one["name"], stones=stones)])


def meant(scene) -> dict[str, tuple[str, str, str]]:
    """What the player's own words may do there: its name, the kind of turn it is, by which words one knows it, and what it costs or brings."""
    if not _here(scene):
        return {f"Go to {(at := scene.land['stones']['at'])}": ("yard", "yard blind stones luck gamble gambling bet", "")} if _near(scene) else {}
    if stone := scene.actor["data"].get("stone"):
        by = _bidder(scene)
        return {"Cut on": ("cut", "cut saw open further deeper through rest whole finish risk yes", ""),
                **({f"Sell it to {by['name']}": ("deal", f"{by['name']} sell offer take accept deal money hand", f"brings {mortal.coins(stone['offer'])}")} if by else {})}
    there = sorted(bench(scene), key=lambda each: each["price"])
    tells = lambda each: f"{'cheapest: ' * (each is there[0])}{'dearest: ' * (each is there[-1])}costs {mortal.coins(each['price'])}"
    return {each["name"]: ("stone", f"{each['name']} stone buy pay cheapest dearest most expensive block cut saw", tells(each)) for each in there}


def looks(scene, words: str) -> dict:
    """What this passage is, if the player is only looking at the stones, or asks about them or the people of the yard: the scene has as many moves left as before."""
    if not _here(scene):
        return {}
    names = [each["name"].removeprefix("The ") for each in bench(scene)] + ([] if scene.party["data"].get("scene") else [part for one in _folk(scene) for part in one["name"].split()])
    if not (STONY.search(words) or re.search(rf"\b(?:{'|'.join(names)})\b", words, re.I)):
        return {}
    return {"order": LOOKS.format(name=scene.actor["name"]), "left": scene.party["data"].get("scene", 0)}


def comes(scene, marks: list[dict]) -> str:
    """The character walks in while somebody else has a stone cut, or comes back to their own."""
    world, land, dice, one = scene.world, scene.land["stones"], mortal.chance, scene.actor
    scene.on_go(marks, land["at"])
    scene.on_time(marks, "20 minutes")
    for each in _folk(scene):
        world.change(each["id"], place=scene.place["id"])
    tells = lambda goes, then: COMES.format(name=one["name"], at=land["at"], about=scene.place["about"], clock=clock_label(world.now), goes=goes, then=then)
    if stone := one["data"].get("stone"):
        return tells(OWN.format(stone=stone["name"], name=one["name"], window=stone["window"]), "who has been waiting for them")
    who, _, looks = scene.strangers()[0].partition(", ")
    if not (dear := bench(scene)[1:]):  # the cheapest is left for whoever has three coppers
        return tells(BARE, f"what {land['keeper']} says to whoever comes this late")
    theirs = dice.choice(dear)
    world.set("stones", [world.now // DAY, [*_sold(world, world.now // DAY), theirs["name"]]])
    came = OTHERS[theirs["inside"]].format(who=who, keeper=land["keeper"])
    return tells(THEIRS.format(who=who, looks=looks, price=mortal.coins(theirs["price"]), stone=theirs["name"], bed=theirs["bed"], came=came), f"how that stone is cut and what {who} does then")


def buy(scene, marks: list[dict], name: str) -> str:
    """The character pays for a stone, and the first cut shows a little of it. Whoever thinks something of that offers for it."""
    world, one, land, stone, today = scene.world, scene.actor, scene.land["stones"], next(each for each in bench(scene) if each["name"] == name), scene.world.now // DAY
    if stone["price"] > one["data"]["coin"]:
        return DEAR.format(name=one["name"], stone=name, price=mortal.coins(stone["price"]), coin=mortal.coins(one["data"]["coin"]), keeper=land["keeper"])
    scene.on_go(marks, land["at"])
    scene.on_coin(marks, one["name"], f"-{stone['price']} CC", f"for {name}, a blind stone")
    world.set("stones", [today, [*_sold(world, today), name]])
    cuts = _written(scene.land["key"])["Windows"]
    shows = {cut: classes.count(stone["inside"]) / len(classes) for cut in cuts for classes in [cut.partition(" | ")[2].split()]}
    cut = mortal.chance.choices(list(shows), shows.values())[0]
    stone["window"] = mortal.chance.choice(cuts[cut])
    there = [each for each in _folk(scene) if each["name"] not in (land["keeper"], land["listener"]) and each["place"] == scene.place["id"]]
    if there:
        by = mortal.chance.choice(there)
        world.learns(scene.ids, by["id"])
        stone |= {"by": by["id"], "offer": max(1, int(float(f"{stone['price'] * float(cut.partition(' ')[0]) * mortal.chance.uniform(*OFFERED):.2g}")))}
    one["data"]["stone"] = stone
    scene.on_time(marks, "30 minutes")
    return BUYS.format(**{**stone, "name": one["name"], "stone": name, "price": mortal.coins(stone["price"]), "offer": OFFERS.format(by=by["name"], offer=mortal.coins(stone["offer"])) if there else ""},
                       at=land["at"], keeper=land["keeper"], clock=clock_label(world.now), speaks=f", and last {by['name']}'s offer, in their own words" if there else "")


def cut(scene, marks: list[dict], sold: bool = False) -> str:
    """The stone is cut through, for the character or for whoever has bought it from them."""
    world, one, land = scene.world, scene.actor, scene.land["stones"]
    by, stone = _bidder(scene), one["data"].pop("stone")
    scene.party["data"]["scene"] = 0  # whatever went on before this is over
    owner, inside, name = by if sold else one, stone["inside"], stone["name"]
    how = f"{land['keeper']} has set the saw to it again for {one['name']}"
    if sold:
        scene.on_coin(marks, one["name"], f"+{stone['offer']} CC", f"for {name}, sold as it lay")
        how = f"{one['name']} has sold {name} to {by['name']} for {mortal.coins(stone['offer'])}, and {by['name']} has it cut at once"
    scene.on_time(marks, "30 minutes")
    now = clock_label(world.now)
    if inside == "alive":
        matter = pace.drawn(world, scene.land["key"], one["name"], land["keeper"], "In a stone")
        pace.begins(scene, matter)
        scene.party["data"]["scene"] = pace.AFTER["open"] * len(scene.living)
        world.happened(f"Something alive came out of a blind stone at {land['at']}.", place=scene.place["id"], region=scene.land["key"], reach="town", about=scene.ids)
        return WAKES.format(how=how, stone=name, clock=now, matter=matter["text"], name=one["name"])
    worth, what, after = 0, None, ""
    if inside == "grey" and sold:
        world.feels(by["id"], one["id"], -1, f"bought {name} from them at {land['at']}, and it was gravel")
    if inside == "light":
        inside = "vein" if mortal.chance.random() < VEIN else inside
        worth = max(1, int(float(f"{stone['price'] * mortal.chance.uniform(*((12, 25) if inside == 'vein' else (.3, 1.6))):.2g}")))
        if not sold:
            scene.on_coin(marks, one["name"], f"+{worth} CC", f"for the crystal in {name}")
    if inside == "thing":
        there = treasures.there(world)
        what = treasures.draw(mortal.chance, 0, "strange", there) if mortal.chance.random() < MADE else treasures.draw(mortal.chance, stone["grade"], taken=there, luck=LUCK, land=scene.land['key'], place='ruin')
        world.learns(scene.ids, treasures.lay(world, what, owner["id"], scene.land["key"]))
        if not sold:
            marks.append({"type": "got", "text": f"{one['name']} now carries: {what['name']}"})
            if by:
                great.envies(scene, by, what["name"].removeprefix("The "))
                after = f" {by['name']} had wanted the stone, and says nothing now."
    if inside in ("vein", "thing"):
        world.happened(f"{owner['name']} had a blind stone cut at {land['at']}, and in it was {'a vein of crystal worth ' + mortal.coins(worth) if worth else 'the ' + what['name'].removeprefix('The ')}.", place=scene.place["id"], region=scene.land["key"], reach="town", about=(*scene.ids, owner["id"]))
    return OPENS.format(how=how, stone=name, clock=now, came=CAME[inside].format(owner=owner["name"], worth=mortal.coins(worth), what=what and treasures.told([what])), crowd=CROWD[inside].format(owner=owner["name"]), after=after)


def view(scene) -> dict | None:
    """What the page shows: the way there from anywhere in town, and at the yard the blocks and the saw."""
    if not _near(scene) or "fight" in scene.party["data"]:
        return None
    if not _here(scene):
        return {"at": scene.land["stones"]["at"]}
    has = scene.actor["data"]["coin"]
    if stone := scene.actor["data"].get("stone"):
        by = _bidder(scene)
        return {"under": {key: stone[key] for key in ("name", "window")} | {"paid": mortal.coins(stone["price"]), "by": by and by["name"], "offer": by and mortal.coins(stone["offer"])}}
    return {"bench": [{**{key: each[key] for key in ("name", "look", "bed", "about", "seen")}, "cost": {"text": mortal.coins(each["price"]), "can": each["price"] <= has}} for each in bench(scene)]}
