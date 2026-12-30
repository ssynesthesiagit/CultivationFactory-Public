"""Life after the trial: as a disciple of the sect, without a sect, or without any power and looking for a way to it that needs no sect.

All three run on errands, which the game draws from lists: a disciple has duties, somebody without a sect has jobs, and whoever was
turned away hears of ways to wake without the sect. The game counts what is paid and rolls the breakthrough; none of it costs the
game master a question. An ordinary errand runs over four passages: it begins, what is wrong with it comes out, it comes to a head, it is
settled. The game master gets one line of that at a time and writes what happens, and whoever goes along acts by their own mind.
"""
from __future__ import annotations

from functools import lru_cache
import json
import random
import re

from combat import realm_bands

from . import arts, atlas, bands, beasts, book, cargo, caves, cores, dao, days, families, forbidden, forming, groves, heaven, heights, herbs, hidden, inns, insight, jungle, manuals, meets, mind, mortal, purse, realm, roads, sagas, scars, sect, signs, slips, springs, treasures, trial, veins
from .world import DAY, HOUR, clock_label, listed

PASSAGES, SPOILT = 4, 2  # how long an errand is, and the failed rolls that spoil it
ATTAINED = {1: 0, 2: 50, 3: 100}  # attainment points for coming through it, by how dangerous it is, times the level
PILL_GAIN = 50  # a common cultivation pill
WARD = 50  # what a ward against Heaven's storm is laid with, in copper cash
READIES = {
    "ward": {"by": ("Arcana", "Cultivation"), "takes": "8 hours", "stake": "a ward that takes half of the first blow", "done": "A ward lies ready for Heaven's storm",
             "does": "spent eight hours on a ward for the place where they will sit: salt, ash, cinnabar, knotted cord, and every line laid twice", "came": "It is closed, and it hums a little when a hand comes near.", "fails": "It does not close. Somewhere in it is a mistake, and what it was laid with is used up."},
    "read": {"by": ("Nature", "Religion", "Perception"), "takes": "2 hours", "stake": "to know what Heaven is getting ready", "done": "You know what Heaven is getting ready for you",
             "does": "sat for two hours under the open sky and read it for what waits behind the next wall", "came": "The signs agree. Heaven is getting two trials ready for {name}: {forms}. This is what it holds against them: {held} Let {name} understand both from what they see, plainly enough that they could tell a friend what is coming. A first hint of it is this: {omen}", "fails": "One sign says one thing and the next another, and it comes to nothing."}}
TOP = realm_bands.TOP
MANY, FRESH = 3, 5  # so many errands are on offer in a place, and after so many days others have done those that nobody takes
PAY = purse.PAY
HUNTED = 60  # one in so many free turns, for every point of heat, brings somebody who hunts those without papers

KINDS = {
    "disciple": {"offers": "ON THE DUTY BOARD at the {at}, and there are no other duties today", "unit": "merit", "pay": PAY,
                 "took": "has taken a duty from the board", "along": "is sent along",
                 "won": "{name} stands before {clerk} at the {at}, who asks one dry question and, whatever they make of it, writes down {pay}. If {name} left it undone, {clerk} writes nothing",
                 "lost": "{name} stands before {clerk} at the {at}, who asks one dry question and writes nothing"},
    "sectless": {"offers": "JOBS THAT {clerk} HAS at {at}, and there are no others today", "unit": "GT", "pay": PAY, "costs": {"pill": 50, "reading": 5, "chamber": 20},
                 "took": "has taken a job from {clerk}", "along": "comes along for a share of their own",
                 "won": "{name} stands before {clerk} at {at}, who asks one dry question and, whatever they make of it, counts out {pay}. If {name} left it undone, {clerk} pays nothing",
                 "lost": "{name} stands before {clerk} at {at}, who asks one dry question and pays nothing"},
    "refused": {"offers": "WAYS TO WAKE A BODY WITHOUT A SECT THAT PEOPLE IN {at} KNOW OF, and nobody there has heard of any more", "took": "will try this way to wake, which needs no sect", "along": "is the one who knows it",
                "won": "the body opens. For the first time a heat in {name} moves when told; it hurts, and nobody could mistake it. If {name} left it undone, the body stays shut instead, and this way closes for good",
                "lost": "the body stays shut, and this way closes for {name} for good"},
}
CREW = {"took": "has taken a job with {band}", "along": "goes along for a share",
        "won": "at {at} the crew divide what they got out of it. {name} gets {pay}, unless they left it undone",
        "lost": "back at {at} the crew hear how it went. There is nothing to divide"}
FRAME = "WHAT {all} ARE DOING: {title}. {about} What is wrong with it, known to you alone: {wrong} "
ROAD = {"took": "has set out for a far place", "along": "goes along, for reasons of their own", "won": "somebody at {at} sees at once that {name} has changed, and asks what it was like there",
        "lost": "somebody at {at} asks what it was like there, and sees the answer before anybody gives one"}
DEEP = {"won": "the last thing before the way out is what somebody has left there for whoever comes this far. It is a thing, and it is {name}'s now. Show it up close and call it by its name: {what} And it is something that no master teaches, and {name} tries it until it comes right for the first time: {teaches}. Show how that feels in the body. Then they are outside, and where the mouth was there is nothing any more",
        "lost": "they are outside again, and the mouth is still there behind them and looks just as it did before"}
FAR = "WHERE {all} ARE, far from any help: {title}. {about} Whatever lives there has come as far as {rung}{beneath}. {keeps} What is wrong there, known to you alone: {wrong} "
OWN = {  # errands for one person only, for which nobody pays: what is told of them, and what the player reads above them and of giving them up
    "family": {"took": "has agreed to a private errand for {what}", "along": "goes along to help",
               "won": "{name} has done what {what} asked. Show them giving exactly what they promised: {how}",
               "lost": "{name} could not help {what}. What pressed them still does",
               "head": "For {what}", "else": "they must do without your help"},
    "crew": {"took": "asks to join {what}", "along": "goes along to see how they do",
             "won": "{name} is taken in. Show how {what} make one of their own welcome, and what they expect in return",
             "lost": "{what} turn {name} away. They may try again in ten days",
             "head": "To be taken in", "else": "they will not try you again for ten days"},
    "proof": {"took": "will find out whether what is forming in them holds", "along": "goes along, and has reasons of their own to want to see it",
              "won": "it has held, and {name} feels in the body what is different from now on. It has a name, {what}, and somebody there says it aloud",
              "lost": "it has not held, and {name} feels in the body exactly where it gave way. Somebody who has watched says what they think of it",
              "head": "To prove {what}", "else": "this way of proving it is gone"},
    "rank": {"took": "has been sent out to be tried for the next rank, {what}", "along": "is sent along, and will be asked afterwards what they have seen",
             "won": "{name} is {what} from now on. How that is done there: {how}",
             "lost": "{name} stands before {clerk} at the {at}, who has heard it already, and says how long it will be before anybody tries them again",
             "head": "The test for {what}", "else": f"it will be {sect.AGAIN} days before they try you again"},
    "master": {"took": "has been asked for something by {what}, whose pupil they are", "along": "goes along, and knows who has asked for it",
               "won": "{name} stands before {what} at {at}, who looks at what has come of it for longer than it needs and is content. {what} says so in very few words, or does something instead of saying it",
               "lost": "{name} stands before {what} at {at} and has to say how it went. {what} will do without it, and thinks the less of them",
               "head": "For {what}", "else": "{what} does without it and thinks the less of you"}}
BENEATH = ", and {name} is far beneath that: nothing there holds back, and {mate} knows it too"
KEEPS = ("The place is kept by {keeper}.", "{keeper}, who kept the place, is dead, and it has not been kept since.")
PARTS = (
    "This passage lets it come out, close and concrete, and it wants something of {name} that costs them whichever way they go.",
    "This passage brings it to a head: {turn}. {mate} has a will of their own, and they {how}. Stop at the moment before {name} decides.",
    "This passage settles it: whatever {name} does now, tell it through to its end, with what each of them has won or lost by it. Stop there; you will be asked for the rest.")
RIVAL = " {rival} has come for it as well, by another way, and they {act}."
FIND = " In the middle of it something comes to light that nobody has written down yet, and {mate} sees it too. Show it up close and call it by its name: {what}"
GLIMPSE = " They see it, but it stays out of reach until the end of the way."
AGAIN = """({name} tries a way to wake once more that has shut to them for good: {title}, at {place}. {about} Take up exactly what {name} does now, and tell how they do it with all they have left. The body stays shut, plainly and for good, and nobody is hurt by it.)"""
THEN = "Now the end of it, 50 to 70 words: {end}."
BACK = "Now the end of it, {room} words. It is {when}, and {all} are {back} {place}. Say in two sentences how it came out there, and for whom; no more money changes hands there. Then {end}."
SCHOOL = " From now on they belong to a school, {name}: {about} Show who or what brought them to it. {comes}"
TAKES = """You read what a player says their character does and answer one question: which of these things does the character take on, buy or do by it? NOTHING if they only ask about it, look at it, think about it, steal it, or do something else.

""" + "\n\n".join(f"The things: {things}\nWhat they do: {does}\nAnswer: {answer}" for things, does, answer in (
    ("Count the lamps on Reed Street (pays 3 merit); Sit with the widow until morning (pays 9 merit); Copper Weather Vane (costs 12 merit)", "I tell the clerk I'll count the lamps", "Count the lamps on Reed Street"),
    ("Count the lamps on Reed Street (pays 3 merit); Sit with the widow until morning (pays 9 merit); Copper Weather Vane (costs 12 merit)", "I ask what happened to the widow", "NOTHING"),
    ("Count the lamps on Reed Street (pays 3 merit); Sit with the widow until morning (pays 9 merit); Copper Weather Vane (costs 12 merit)", "I put the money down and take the vane", "Copper Weather Vane"),
    ("Count the lamps on Reed Street (pays 3 merit); Sit with the widow until morning (pays 9 merit); Copper Weather Vane (costs 12 merit)", "I sign for the night with the widow", "Sit with the widow until morning"),
    ("Count the lamps on Reed Street (pays 3 merit); Sit with the widow until morning (pays 9 merit); Copper Weather Vane (costs 12 merit)", "I look at the board and take the duty that brings the most", "Sit with the widow until morning"),
    ("Count the lamps on Reed Street (pays 3 merit); Sit with the widow until morning (pays 9 merit); Copper Weather Vane (costs 12 merit)", "I read what is on the duty board", "NOTHING"),
    ("Count the lamps on Reed Street (pays 3 merit); Sit with the widow until morning (pays 9 merit); Copper Weather Vane (costs 12 merit)", "I walk to Reed Street to look at the lamps", "NOTHING"),
    ("Count the lamps on Reed Street (pays 3 merit); Sit with the widow until morning (pays 9 merit); Copper Weather Vane (costs 12 merit)", "I ask who bought the last weather vane", "NOTHING"),
    ("Count the lamps on Reed Street (pays 3 merit); Sit with the widow until morning (pays 9 merit); Copper Weather Vane (costs 12 merit)", "I slip the vane up my sleeve while nobody looks", "NOTHING"),
    ("Count the lamps on Reed Street (pays 3 merit); Sit with the widow until morning (pays 9 merit); Copper Weather Vane (costs 12 merit)", "I run at the bailiff who shouts at the widow", "NOTHING"),
    ("Count the lamps on Reed Street (pays 3 merit); Copper Weather Vane (costs 12 merit); The Lantern Races", "I go to the races", "The Lantern Races"),
    ("Count the lamps on Reed Street (pays 3 merit); Fight in The Pole Day; Watch The Pole Day", "I find a place by the rope at the Pole Day", "Watch The Pole Day"),
    ("Count the lamps on Reed Street (pays 3 merit); Fight in The Pole Day; Watch The Pole Day", "I sign up for the Pole Day", "Fight in The Pole Day"),
    ("Count the lamps on Reed Street (pays 8 GT); Copper Weather Vane (costs 30 GT); Sell Jade Comb (brings 4 GT); Sell Horn Lantern (brings 6 GT)", "I sell the comb for whatever it brings", "Sell Jade Comb"),
    ("Count the lamps on Reed Street (pays 8 GT); Copper Weather Vane (costs 30 GT); Sell Jade Comb (brings 4 GT); Sell Horn Lantern (brings 6 GT)", "I ask what it would bring if I sold the lantern", "NOTHING"),
    ("Count the lamps on Reed Street (pays 3 merit); Look into The Bell With Five Guesses; Accuse Pang Dali; Accuse Wen Daiyu", "I go through the lanes and ask who has heard the bell at night", "Look into The Bell With Five Guesses"),
    ("Count the lamps on Reed Street (pays 3 merit); Look into The Bell With Five Guesses; Accuse Pang Dali; Accuse Wen Daiyu", "I get up on the well and say before everybody that it was Pang Dali", "Accuse Pang Dali"),
    ("Count the lamps on Reed Street (pays 3 merit); Look into The Bell With Five Guesses; Accuse Pang Dali; Accuse Wen Daiyu", "I ask Wen Daiyu if they had anything to do with it", "NOTHING"),
    ("Count the lamps on Reed Street (pays 3 merit); Look into Geese on the Wrong Pond (Somebody has painted the feet of the magistrate's geese yellow)", "Why does anybody paint a goose? I ask the boy who feeds them", "Look into Geese on the Wrong Pond"),
    ("Count the lamps on Reed Street (pays 3 merit); Look into Geese on the Wrong Pond (Somebody has painted the feet of the magistrate's geese yellow)", "I look for the magistrate and ask about my papers", "NOTHING"),
    ("The One Lid (cheap inn); The Dry Cuff (dear inn with a quiet chamber); The Two Mats (good shop with pills)", "I want the best inn in town", "The Dry Cuff"),
    ("The One Lid (cheap inn); The Dry Cuff (dear inn with a quiet chamber); The Two Mats (good shop with pills)", "I look for somebody who sells pills", "The Two Mats"),
    ("The One Lid (cheap inn); The Dry Cuff (dear inn with a quiet chamber); The Two Mats (good shop with pills)", "I ask the porter which inn he would choose", "NOTHING"),
    ("The Barrel (cheapest: costs 4 CC); The Sleeping Cat (costs 7 ST); The Priest (dearest: costs 2 GT)", "Seven silver for the cat. Put it under the saw", "The Sleeping Cat"),
    ("The Barrel (cheapest: costs 4 CC); The Sleeping Cat (costs 7 ST); The Priest (dearest: costs 2 GT)", "I buy the cheapest one", "The Barrel"),
    ("The Barrel (cheapest: costs 4 CC); The Sleeping Cat (costs 7 ST); The Priest (dearest: costs 2 GT)", "I buy the most expensive one", "The Priest"),
    ("The Barrel (cheapest: costs 4 CC); The Sleeping Cat (costs 7 ST); The Priest (dearest: costs 2 GT)", "Cat or Barrel, which would you buy, I ask the woman with the pipe", "NOTHING"),
    ("The Barrel (cheapest: costs 4 CC); The Sleeping Cat (costs 7 ST); The Priest (dearest: costs 2 GT)", "I take the Barrel in both hands. How heavy is it?", "NOTHING"),
    ("The Glass Marsh (4 days away); The Hanged Bridge (9 days away)", "I run down to the bridge and hide under it", "NOTHING"),
    ("The Hanged Bridge (9 days away)", "I wait on the bridge until they open", "NOTHING"),
    ("The Glass Marsh (4 days away); The Hanged Bridge (9 days away)", "I pack rice for a week and set out for the marsh", "The Glass Marsh"),
    ("The Glass Marsh (4 days away); The Hanged Bridge (9 days away)", "Has anybody ever come back from the bridge, I ask", "NOTHING"),
    ("The Well That Hums (right here, to go in)", "I throw a pebble in and listen", "NOTHING"),
    ("The Well That Hums (right here, to go in)", "I tie the rope round my waist and climb down", "The Well That Hums"),
    ("Go to the Stone Yard", "I want to try my luck with a stone", "Go to the Stone Yard"),
    ("Drink what the river leaves (The Mud Landing: A ferrywoman boils river mud, and whoever keeps it down for three days wakes up hot.); Be counted among the dead (The Lime House: Some who lie a night in the pit there get up able to feel qi.)", "I crawl back to the pit and lie down in it again", "Be counted among the dead"),
    ("Drink what the river leaves (The Mud Landing: A ferrywoman boils river mud, and whoever keeps it down for three days wakes up hot.); Be counted among the dead (The Lime House: Some who lie a night in the pit there get up able to feel qi.)", "I drag my dead leg to the window and push at the shutter again", "NOTHING"),
    ("Drink what the river leaves (The Mud Landing: A ferrywoman boils river mud, and whoever keeps it down for three days wakes up hot.); Be counted among the dead (The Lime House: Some who lie a night in the pit there get up able to feel qi.)", "I ask the ferrywoman whom the mud has killed", "NOTHING"),
    ("Go to the Stone Yard", "I ask the porter who has made money at the Stone Yard", "NOTHING"),
    ("The Hans of Lantern Lane (Han Yi wants the key back)", "I tell him I'll fetch his key", "The Hans of Lantern Lane"),
    ("The Salt Meeting (go there tonight)", "I ask who trades at the Salt Meeting", "NOTHING"),
    ("The Salt Meeting (in 4 nights: wait for it and go there)", "I haul sacks at the harbour until the night of the market", "The Salt Meeting"),
    ("The Salt Meeting (in 4 nights: wait for it and go there)", "I sleep in a barn tonight and look for work in the morning", "NOTHING"),
    ("Go home (leave the night market)", "I go out the back and change coats before I go home", "Go home"),
    ("Go with the Hill Dogs (they take you to their boss)", "Will you take me along? I want to join you", "Go with the Hill Dogs"),
    ("Go with the Hill Dogs (they take you to their boss)", "I ask what their boss is like", "NOTHING"),
    ("Join the Hill Dogs (their test)", "I ask to be taken in", "Join the Hill Dogs"),
    ("Leave the Hill Dogs (for good)", "I leave the camp to buy food", "NOTHING"),
    ("Leave the Hill Dogs (for good)", "I'm through with this crew. I quit", "Leave the Hill Dogs"),
    ("Challenge the boss (one bout for the crew)", "I call the boss out in front of everyone", "Challenge the boss"),
    ("Cut on; Sell it to Fat Qian (brings 9 ST)", "Open it. All the way through", "Cut on"),
    ("Cut on; Sell it to Fat Qian (brings 9 ST)", "I take the nine silver", "Sell it to Fat Qian"),
    ("Cut on; Sell it to Fat Qian (brings 9 ST)", "I ask Qian what he sees in it that I don't", "NOTHING"),
    ("Win Old Ru's leave to read (Give him a verse he has not heard. Then two floors are open.); Go into The Salt Shelves", "I ask Old Ru if a rowing song counts as a verse, and sing him the one my mother had", "Win Old Ru's leave to read"),
    ("Win Old Ru's leave to read (Give him a verse he has not heard. Then two floors are open.); Go into The Salt Shelves", "I ask Old Ru what kind of verse he likes", "NOTHING"),
    ("Work a shift (eight hours for the dyers, 4 CC. Carry water to the vats.)", "I take the hauling job", "Work a shift"),
    ("Work a shift (eight hours for the dyers, 4 CC); Fish Floor (Down the ramp behind the net menders.); Rope Stair (Up past the vats.)", "I ask a net mender what they do down there", "NOTHING"),
    ("Work a shift (eight hours for the dyers, 4 CC); Fish Floor (Down the ramp behind the net menders.); Rope Stair (Up past the vats.)", "I stir the vats for them until dark and hold out my hand", "Work a shift"),
    ("Work a shift (eight hours for the dyers, 4 CC); Fish Floor (Down the ramp behind the net menders.); Rope Stair (Up past the vats.)", "I go further in, wherever most people are going", "Fish Floor")))
SELLS = re.compile(r"\b(?:sell|sold|trade|pawn|barter)", re.I)
RECORDS = """{name} was in the middle of this: {title}. Only if {name} gave it up, ran off from it or betrayed it, one more line:
LEFT | why"""


def of(scene) -> dict | None:
    """What the land and the game have for somebody of this standing: the places, the people, the words and the prices."""
    if (rank := scene.rank) not in KINDS:
        return None
    kind = {**KINDS[rank], **scene.land["standing"][rank]}
    if rank == "disciple":
        kind |= sect.stands(scene.actor) | {"pay": PAY | kind["pay"]}
    if "pay" in kind:
        kind["pay"] = purse.wages(scene.actor["body"]["level"], kind["pay"])
    if "pay" in kind and jungle.inside(scene):
        kind.update(offers="Work that {clerk} needs a hand with at {at}", took="has agreed to help {clerk}",
                    won="{clerk} remembers what {name} did and returns the favour with {pay}",
                    lost="{clerk} asks {name} where the work went wrong")
        if rank == "sectless":
            kind.update(unit="hours", costs=dict(pill=6, reading=2, chamber=4))
    return kind


def gives(scene, town: str = "", crew: dict | None = None) -> dict:
    """Whoever has work for the character: at home those of their own standing, and in any other ``town`` of the land the one whom everybody there knows,
    who asks for no papers and pays in gold."""
    if crew := crew or bands.here(scene):
        title, has = crew["title"], scene.actor["data"].get("crew")
        boss = scene.world.thing(bands.heads(scene.world, title)["boss"])
        share = bands.SHARES[has["rank"]] if has and has["title"] == title else 0
        return CREW | {"unit": "hours" if jungle.inside(scene) else "GT", "band": title, "clerk": boss and boss["name"], "at": crew["camp"].partition(" | ")[0], "errands": title,
                                   "pay": {danger: pay * share for danger, pay in purse.wages(crew["levels"][-1], PAY).items()}, "offers": "JOBS FOR {band}" if share else "HOW TO JOIN {band}"}
    if not town or "pay" not in of(scene):
        return of(scene) | ({"at": town} if town else {})
    keeper = atlas.cities(scene.land["house"])[town]["keeper"].partition(" | ")[0]
    gone = (scene.world.named(keeper, "person") or {"state": ""})["state"]
    if jungle.inside(scene):
        return of(scene) | dict(unit="hours", at=town, town=town, clerk=keeper)
    return {**KINDS["sectless"], "pay": purse.wages(scene.actor["body"]["level"], PAY), "at": town, "town": town, "clerk": f"whoever has taken over from {keeper}" if gone else keeper}


def _terms(scene, errand: dict, town: str = "") -> dict:
    """The same for one errand. A far place has nobody who pays, and nobody pays for what somebody does for themselves or for their master."""
    kind = gives(scene, town, bands.every(scene.land["key"])[errand["band"]] if "band" in errand else None)
    if "own" in errand:
        return {key: kind[key] for key in kind if key != "pay"} | OWN[errand["own"]] | {"what": errand["what"], "how": errand.get("how", ""), "at": errand.get("back", kind["at"])}
    return kind | ROAD if "at" in errand else kind


def away(scene) -> str:
    """The town where the character is, if it is any other than home. It has work for them, or knows of ways to wake."""
    return atlas.here(scene).get("title", "")


def hires(scene) -> str:
    """Who has work for the character, and where."""
    kind = gives(scene, away(scene))
    return kind["clerk"] + (f", whom everybody in {kind['town']} knows" if "town" in kind else f", at {kind['at']}, in {scene.world.thing(scene.world.town(scene.world.named(kind['at'], 'place')['id']))['name']}")


def rungs(scene) -> range:
    """The levels of the character's realm. Nobody stands against a whole realm, so they meet their like in it, from its first level to its last."""
    return mortal.within(scene.actor["body"]["level"])


def levels(scene, many: int) -> list[int]:
    """How far as many people have come as one happens to meet there: the further, the fewer, whatever the character's own level."""
    return days.met(rungs(scene), many)


def company(scene, levels: list[int], but=(), friends: bool = False) -> list[dict]:
    """For each of these levels somebody from where such people live who is in one piece, or a stranger. ``friends`` of the character come first, whatever their level."""
    world, one, kind = scene.world, scene.actor, of(scene)
    here = [each for each in days.able(world, scene.land, world.named(kind["at"], "place")["id"], rungs(scene)[0], rungs(scene)[-1]) if each["id"] not in but and world.now - each["data"].get("fought", -DAY) >= DAY]
    mortal.chance.shuffle(here)
    likes = {each["id"]: friends and world.bond(each["id"], one["id"]) for each in here}
    here, out = sorted(here, key=lambda each: -likes[each["id"]]), []
    for level in levels:
        fit = next((each for each in here if mind.level(each) == level or likes[each["id"]] > 0), None)
        if fit:
            here.remove(fit)
            world.change(fit["id"], data={**fit["data"], "level": mind.level(fit)})
        out.append(fit or scene.stranger(kind["bouts"]["comer"], level, 13 + 4 * level + mortal.chance.randrange(4), world.named(kind.get("mat") or kind["at"], "place")["id"]))
    return out


# The errands on offer

def _work(scene, kind: dict) -> list[dict]:
    """What these people have to give, to everybody the same. Whatever somebody takes on is nobody else's."""
    world, house, town = scene.world, scene.land["house"], kind.get("town", "")
    if "band" in kind:
        house, title = scene.land["key"], kind["band"]
    whose = f"{scene.land['key']} {town}" if town else f"{house} {kind['errands']}"
    with world.saving():
        every = world.setting("work", {})
        since, rows = every.get(whose, [-FRESH, []])
        if world.now // DAY - since >= FRESH:
            since, rows = world.now // DAY, []
        if len(rows) < MANY:
            for _ in range(MANY - len(rows)):
                if "band" in kind:
                    taken = roads.taken(world) | {job["title"] for job in rows}
                    available = bands.every(house)[title]["jobs"].keys() - taken
                    if not available:
                        break
                    left = available - set(bands.heads(world, title)["done"])
                    one = world.fresh.take(house, title, lambda job: job["title"] in left if left else job["title"] not in taken)
                else:
                    one = world.fresh.take(house, "town" if town else kind["errands"])
                rows.append({**one, "place": one["place"].format(town=town.replace("The ", "the ", 1))})
            world.set("work", every | {whose: [since, rows]})
    return rows


def _taken(world, title: str) -> None:
    world.set("work", {whose: [since, [one for one in rows if one["title"] != title]] for whose, (since, rows) in world.setting("work", {}).items()})


def opening(scene, at: int) -> dict:
    """What opens for one day in this season."""
    world, land, season = scene.world, scene.land["key"], at // DAY // days.SEASON
    with world.saving():
        every = world.setting("opens", {})
        if f"{land} {season}" not in every:
            every = {when: one for when, one in every.items() if int(when.split()[1]) >= season - 1} | {f"{land} {season}": world.fresh.take(land, "openings")}
            world.set("opens", every)
    return every[f"{land} {season}"]


def home(scene) -> bool:
    """Is the character near enough to where such errands are given out? The land's town and the sect above it are one neighbourhood."""
    world = scene.world
    return world.town(scene.place["id"]) in {world.town(world.named(place, "place")["id"]) for place in (of(scene)["at"], scene.land["start"])}


def ways(scene) -> list[dict]:
    """The ways to wake without a sect that people know of where the character is: in the land's first town its own, and in any other three of those that are told of everywhere.
    Which three, and who there knows them, is settled when somebody first asks, and stays."""
    world, land, town = scene.world, scene.land, away(scene)
    if home(scene) and land["house"] != land["key"]:
        town = land["map"]["town"]
    elif home(scene):
        return list(book.errands(scene.land["key"], "ways").values())
    every, whose = world.setting("ways", {}), f"{scene.land['key']} {town}"
    if town and whose not in every:
        with world.saving():
            every[whose] = [{**one, "place": one["place"].format(town=town.replace("The ", "the ", 1)),
                             "who": scene.stranger(one["who"], mortal.chance.randrange(1, 5), mortal.chance.randrange(30, 70), world.town(scene.place["id"]))["name"]} for one in mortal.chance.sample(list(book.errands("town", "ways").values()), MANY)]
            world.set("ways", every)
    return every.get(whose, [])


def base(scene) -> str:
    """Where they set out from and come back to: the city they are in or the place on no map that they are at, or home."""
    return atlas.where(scene).get("title") or of(scene)["at"]


def camp(scene, crew: dict) -> list[dict]:
    title = crew["title"]
    if bands.of(scene.actor) != title:
        return [bands.test(scene, crew)] if bands.takes(scene, title) else []
    if not bands.heads(scene.world, title)["boss"]:
        return []
    return [job | {"band": title} for job in _work(scene, gives(scene, crew=crew))]


def board(scene) -> list[dict]:
    """The errands on offer where the character is. The ways to wake stay until they have been tried, or whoever knows one is gone."""
    if scene.city.get("title") in scene.world.setting("ruins", []):
        return []
    if crew := bands.here(scene):
        return camp(scene, crew)
    data, world, paid, town = scene.actor["data"], scene.world, "pay" in of(scene), away(scene)
    if not (town or home(scene)):
        return []
    every = _work(scene, gives(scene, town)) if paid else ways(scene)
    if not paid:
        random.Random(scene.actor["id"]).shuffle(every)
    today = [opening(scene, world.now)] if paid and not town and days.great(world.now) == "opening" else []
    return [one for one in today + every if one["title"] not in data.get("served", []) and (not one["who"] or not world.named(one["who"], "person")["state"])][:MANY + len(today)]


def offers(scene) -> str:
    """What is given out and sold where the character is, for the game master, whose people speak of these and of no others."""
    if "market" in scene.party["data"] or not of(scene) or scene.leads:
        return ""
    kind, every = gives(scene, away(scene)), board(scene)
    rows = [f"- {one['title']} ({one['place']}{', ' * ('pay' in kind and 'own' not in one) + _worth(kind, one)}): {one['about']}" for one in every]
    counter = inns.here(scene, "shops")
    if every and purse.place(scene) and "unit" in kind and "town" not in kind and "band" not in kind and not counter:
        if mine := list(filter(treasures.tradable, treasures.among(scene.items(scene.actor["id"])))):
            rows.append(f"{kind['clerk']} buys what {scene.actor['name']} has: " + ", ".join(f"{item['name']} ({_brings(scene, item)})" for item in mine))
        rows.append(f"{kind['clerk']} is out of {(want := herbs.wanted(scene))['plant']} this week, which grows near {want['town']}, and gives {_brings(scene, herbs.lot(want))} to whoever brings one.")
    if "unit" in kind and purse.place(scene):
        stock = shelf(scene)
        unit = shop(scene)["unit"]
        rows.append("For sale this week. Quote these prices: " + ", ".join(f"{one['name']} ({_says(unit, one['cost'])})" for one in stock))
        if jade := [item for item in stock if item["data"]["treasure"]["kind"] == "slip"]:
            rows.append(treasures.told(jade))
        if ripe(scene.actor) and (aids := [item for item in stock if item.get("use") == "Break through"]):
            rows.append("Have a teacher or apothecary point out what helps at the wall: " + ", ".join(f"{item['name']}: {item['about']}" for item in aids))
    return "\n".join(([kind["offers"].format(**kind)] if every else []) + rows)


def closed(scene) -> list[dict]:
    """The ways to wake that somebody has tried and that are shut to them for good."""
    return [one for one in ways(scene) if one["title"] in scene.actor["data"].get("served", [])] if scene.rank == "refused" else []


def _way(kind: str, one: dict) -> tuple[str, str, str]:
    """A way to wake has a riddle for a title: what it is, and which words mean it, stands in what people say of it."""
    return kind, f"{one['title'].partition(' ')[2]} {one['place']} {one['who']} {one['about']}", f"{one['place']}: {one['about']}"


def meant(scene, words: str, ask, more: dict) -> tuple[str, str] | None:
    """The errand that the player's own words take on, or what they buy or sell, or whatever ``more`` there is: the kind of turn it is, and its name.
    Told as a story alone, nothing would come of it."""
    kind, every = None if {"hall", "cave", "door"} & scene.actor["data"].keys() else of(scene), {}
    if scene.leads:
        return None
    if "threat" in scene.party["data"]:
        return _means(words, ask, more)
    if "market" in scene.party["data"]:
        return _means(words, ask, meets.meant(scene) | cargo.meant(scene))
    if not {"hall", "cave", "door"} & scene.actor["data"].keys():
        every |= inns.meant(scene, words)
    if kind:
        every |= meets.meant(scene)
        if (rim := forbidden.edge(scene)) and forbidden.allowed(scene, rim):
            every[rim["title"]] = ("errand", "", "go into the first depth")
        every |= {title: ("errand", f"{title} {job['who']} {job['about']} accept help yes agree", job["about"]) for title, job in families.asks(scene).items()}
        giver = gives(scene, away(scene))
        for one in board(scene):
            if one.get("own") == "crew":
                every[one["title"]] = ("errand", f"{one['what']} join crew take taken test try prove accept", one["about"])
            elif "pay" in giver:
                every[one["title"]] = ("errand", f"{one['title'].partition(' ')[2]} {one['place']} duty job errand board work", f"pays {_worth(giver, one)}")
            else:
                every[one["title"]] = _way("errand", one)
        if crew := scene.actor["data"].get("crew"):
            every[f"Leave {crew['title']}"] = ("leave", f"{crew['title']} leave quit walk done through crew gang band resign", "for good")
            if giver.get("band") == crew["title"] and crew["rank"] == "second":
                every["Challenge the boss"] = ("challenge", f"{giver['clerk']} challenge call boss fight duel bout lead", "one bout for the crew")
        every |= {one["title"]: _way("again", one) for one in closed(scene)}
    if hand := scene.party["data"].get("hand"):
        if hand["owner"] == scene.actor["id"]:
            every |= {how: ("claim", how, hand["who"]) for how in ("Pay", "Refuse", "Bargain", "Trick", "Fight", "Run")}
    every |= trades(scene, words) | more | cargo.meant(scene)
    if kind and not scene.stays:
        every |= {road["title"] + atlas.walks(words, scene.land["key"]): ("errand", road["title"], atlas.long(atlas.away(scene, road), scene.land["key"])) for road in roads.ways(scene).values() if roads.called(road["title"], words)}
    if kind and not scene.stays:
        every |= beasts.meant(scene, words)
    if kind and not scene.stays and (here := scene.place["name"]) in roads.ways(scene):
        every[here] = ("errand", "", "right here, to go in")  # it lies before them, and "in" is enough to name it
    return _means(words, ask, every)


def trades(scene, words: str) -> dict:
    """What they can buy where they stand, and what of theirs they can sell there."""
    if "unit" not in (shop(scene) or {}) or not purse.place(scene):
        return {}
    unit = "merit" if shop(scene)["unit"] == "merit" else "CC"
    money = purse.funds(scene, unit)
    return {one["name"]: ("buy", f"{one['name']} buy", f"costs {_says(unit, one['cost'])}") for one in shelf(scene) if (one["cost"] if unit == "merit" else one["worth"]) <= money} | {
        f"Sell {item['name']}": ("sell", item["name"], f"brings {_brings(scene, item)}") for item in treasures.among(scene.items(scene.actor["id"])) if treasures.tradable(item) and SELLS.search(words)}


def unheard(scene, name: str) -> str:
    """What is told instead when somebody comes in to buy a thing that costs more than a tenth of their money: nobody pays that before they have heard the price."""
    if (cost := inns.deals(scene).get(name)) is None:
        one, unit = shelved(scene, name), "merit" if shop(scene)["unit"] == "merit" else "CC"
        cost, price = one["cost" if unit == "merit" else "worth"], says(scene, one["cost"])
    else:
        name, unit, price = name.partition(" ")[2], "CC", mortal.coins(cost)
    if cost * 10 > purse.funds(scene, unit):
        return f"({name} costs {price}. Let whoever sells it show it and name the price. {scene.actor['name']} has not bought it yet.)"
    return ""


def _means(words, ask, every):
    said = {word for word in re.findall(r"\w+", words.lower()) if len(word) > 2} - {"the", "and", "with", "for", "from", "who", "that", "into", "until"}
    every = {one: row for one, row in every.items() if row[1].lower() in words.lower() or said & set(re.findall(r"\w+", row[1].lower()))}  # only what they have named can be meant, and "take" names nothing
    if not every:
        return None
    things = "; ".join(f"{one} ({worth})" if worth else one for one, (_, _, worth) in every.items())
    name = ask(TAKES, f"The things: {things}\nWhat they do: {words}\nAnswer:", "root ::= " + " | ".join(json.dumps(one, ensure_ascii=False) for one in ("NOTHING", *every)))
    return (every[name][0], name.removeprefix("Sell ")) if name in every else None


# An errand

def again(scene, marks: list[dict], title: str) -> str:
    """They try a way to wake once more that has shut to them. Returns what the game master is told."""
    name, way = scene.actor["name"], next(one for one in ways(scene) if one["title"] == title)
    scene.on_go(marks, way["place"])
    return AGAIN.format(name=name, **way)


def take(scene, marks: list[dict], title: str) -> str:
    """Send the character off with somebody. Returns what the game master is told, and nothing if somebody else was faster."""
    title, foot = atlas.how(title)
    if (rim := forbidden.edge(scene)) and title == rim["title"]:
        return forbidden.enter(scene, marks, rim)
    open_ = {one["title"]: one for one in board(scene)} | roads.ways(scene) | beasts.ways(scene) | forming.proofs(scene) | sect.tests(scene) | sect.asks(scene) | families.asks(scene)
    if title not in open_:
        return ""
    world, one, hired = scene.world, scene.actor, away(scene)
    errand, back = open_[title], base(scene)
    kind = _terms(scene, errand, hired)
    town = world.town(world.named(back, "place")["id"])
    if "at" in errand and jungle.barred(scene, title):
        return jungle.BACK
    if road := "at" in errand:
        far, by, how = atlas.sets_out(scene, marks, errand, foot, 1 if "breath" in errand else 2) if atlas.away(scene, errand) else (0, "", "")
        place = roads.there(world, scene.land["key"], errand)
        scene.passes(world.now + far * DAY)
    if "waits" in errand and not far and not (sits := world.thing(errand["waits"]))["state"]:
        mate = sits
    elif "band" in kind and "at" not in errand:
        mate = bands.mate(scene, kind["band"], errand.get("own") == "crew")
    elif errand["who"]:
        mate = world.named(errand["who"], "person")
    else:
        able = [other for other in world.things("kind='person' AND state='' AND place IS NOT NULL AND region=?", scene.land["key"])
                if world.town(other["place"]) == town and "being" in other["data"] and "keeps" not in other["data"] and other["data"]["age"] < 50 and other["name"] != errand.get("what")]
        if road or errand.get("own") in ("proof", "master"):  # whoever thinks the most of them
            mate = max((other for other in able if not days.needed(world, scene.land, other)), key=lambda other: (world.bond(other["id"], one["id"]), mortal.chance.random()), default=None) or scene.stranger(
                f"Knows every road around {back}", levels(scene, 1)[0], mortal.chance.randrange(19, 45), town)
        else:
            mate = mortal.chance.choice([other for other in able if other["name"] in kind.get("mates", ())] or able or [None]) or scene.stranger(
                f"Lives by odd jobs in {back}", levels(scene, 1)[0], mortal.chance.randrange(19, 45), town)
    wrong = roads.wrong(world, errand) if road else mortal.chance.choice(errand["wrongs"])
    if "own" in errand or "beast" in errand:
        names = {"name": one["name"], "mate": mate["name"]} | errand.get("names", {})
        errand, wrong = errand | {"about": errand["about"].format(**names)}, wrong.format(**names)
    one["data"]["errand"] = {"title": title, "is": errand, "mate": mate["id"], "from": mate["place"], "wrong": wrong, "part": 0, "failed": 0, "until": world.now + errand["hours"] * HOUR}
    if road:
        one["data"]["errand"] |= {"level": errand["level"], "days": far, "back": back, "find": roads.prize(scene, errand, place)}
        scene.on_go(marks, title)
        for each in (mate["id"], *([errand["beast"]] if "beast" in errand else [])):
            world.change(each, place=place["id"])
        if "teaches" in errand:
            roads.marked(scene, errand, left=one["data"]["errand"]["find"])
        if "rooms" in errand:
            way = f"They came {atlas.label(far)}, {by}. {how} " if far else ""
            return (f"({way}{one['name']} goes in {errand['by']}. {mate['name']} {kind['along']}. It is {clock_label(world.now)}. "
                    f"{_far(scene, errand, mate, wrong)}{hidden.passage(one['data']['errand'])})")
        if not far:
            return (f"({one['name']} goes in: {title}. {errand.get('entry') or f'''The way in goes {errand['by']}.'''} {errand['about']} {mate['name']} {kind['along']}. It is {clock_label(world.now)}. Tell in two or three sentences how {_all(scene, mate)} get in, and what becomes of the way behind them. "
                    f"Then what it is like in there, who or what is there, and at the end the first small sign that something is wrong. {_far(scene, errand, mate, wrong)})")
        return (f"({one['name']} {kind['took']}: {title}, {atlas.label(far)} away, {by}. {how} {errand['about']} {mate['name']} {kind['along']}. It is {clock_label(world.now)}. Tell the way there in two or three sentences: what it was like, and what "
                f"people said when they heard where {_all(scene, mate)} were going. Then how they come to it, what it looks like and who or what is there, and at the end the first small sign that something is wrong. {_far(scene, errand, mate, wrong)})")
    one["data"]["errand"] |= {"town": hired} if hired else {}
    scene.on_go(marks, errand["place"])
    world.change(mate["id"], place=scene.place["id"])
    opens = "pay" in kind and "band" not in kind and not hired and days.great(world.now) == "opening" and title == opening(scene, world.now)["title"]
    if opens or "pay" not in kind:
        one["data"]["served"] = [*one["data"].get("served", []), title]
    else:
        _taken(world, title)
        if kind["unit"] == "merit":
            one["data"]["errand"]["eased"], one["data"]["house"]["eased"] = one["data"]["house"]["eased"], 0
    if opens:
        days.over(world, kind["sale"]["at"], world.now // DAY)
    one["data"]["errand"]["find"] = treasures.perhaps(world, *((1, 1) if opens else treasures.FOUND[errand["danger"]]), scene.place["id"], scene.land["key"])
    if opens and (others := [other for other in days.able(world, scene.land, town) if other["id"] != mate["id"]]):
        rival = mortal.chance.choice(others)
        one["data"]["errand"]["rival"] = [rival["id"], rival["place"]]
    pay = f" It pays {_worth(kind, errand)}." if "pay" in kind else ""
    if hired:
        pay += f" What it is like in {hired}: {mortal.chance.choice(scene.city['lines'])}"
    return (f"({one['name']} {kind['took'].format(**kind)}: {title}. {errand['about']} {mate['name']} {kind['along']}.{pay} It is {clock_label(world.now)}. Write how {_all(scene, mate)} come to "
            f"{errand['place']} and begin, what it is like, and at the end the first small sign that something is wrong. What is wrong, known to you alone: {wrong})")


def _all(scene, mate: dict) -> str:
    """Everybody who is out on an errand: whoever plays here, and the one who goes along."""
    return listed([*scene.living, mate])


def _far(scene, road: dict, mate: dict, wrong: str) -> str:
    world, name = scene.world, scene.actor["name"]
    keeper = world.thing(roads.there(world, scene.land["key"], road)["data"]["keeper"])
    beneath = treasures.carried(road["level"]) > treasures.carried(scene.actor["body"]["level"])
    return (roads.WITHIN.format(**road) if "entry" in road else "") + FAR.format(all=_all(scene, mate), title=road["title"], about=road["about"], rung=mortal.rung(road["level"]), beneath=BENEATH.format(name=name, mate=mate["name"]) * beneath,
                      keeps=beasts.keeps(scene, road, keeper) if "beast" in road else KEEPS[bool(keeper["state"])].format(keeper=f"{keeper['name']}, {keeper['about'][:1].lower()}{keeper['about'][1:].rstrip('.')}"), wrong=wrong)


def now(scene, look: bool = False) -> str:
    """What the game master has to know of the errand for the passage it is about to write, or of who has come for somebody without papers."""
    one, world = scene.actor, scene.world
    if not (lead := scene.leads):
        return sect.tells(scene) or _hunted(scene)
    on = lead["data"]["errand"]
    if "price" in on["is"]:
        return forbidden.now(on, look)
    mate = world.thing(on["mate"])
    errand = on["is"]
    before_last = on["part"] == _steps(on) - 1
    if "rooms" in errand:
        return f"({_far(scene, errand, mate, on['wrong'])}{hidden.passage(on, look)})"
    how = mind.HOW[mind.toward(scene, mate, mortal.chance.choice(mind.PRESSED))]
    find = FIND if before_last and on.get("find") and "teaches" not in errand and treasures.unknown(scene, [there := world.thing(on["find"])]) else ""
    if find:  # it is where they are by now
        with world.saving():
            world.change(there["id"], holder=scene.place["id"])
            if "rival" in on:
                rival = world.thing(on["rival"][0])
                find += RIVAL.format(rival=rival["name"], act=mind.HOW[mind.toward(scene, rival, "weaker")])
                world.change(rival["id"], place=scene.place["id"])
    frame = _far(scene, errand, mate, on["wrong"]) if "at" in errand else FRAME
    return "(" + (frame + PARTS[on["part"] - 1] + find).format(**on | {"name": one["name"], "all": _all(scene, mate), "mate": mate["name"], "about": errand["about"], "how": how, "turn": signs.turn(scene), "what": find and treasures.told([there])}) + ")"


def beyond(scene, rolls: list[dict]) -> str:
    """In a place that goes room by room, where the roll has left them. Told only then, so that nothing of the next room slips out."""
    on = scene.leads and scene.leads["data"]["errand"]
    if not on or "rooms" not in on["is"]:
        return ""
    if "price" in on["is"]:
        return forbidden.beyond(scene, on, trial.failed(rolls) > 0)
    find = FIND.format(mate=scene.world.thing(on["mate"])["name"], what=treasures.told([scene.world.thing(on["find"])])) + GLIMPSE if on["part"] == _steps(on) - 1 else ""
    return f"\n({hidden.beyond(on, trial.failed(rolls) > 0, find)})"


def law(scene, errand: dict) -> str:
    """What holds in there, for whoever keeps the dice: a law of the place that somebody turns to their use makes it easier."""
    if "rooms" in errand and (part := scene.leads["data"]["errand"]["part"]):
        return f"{errand.get('law') or errand['rule']} What gets them on from here: {errand['rooms'][part - 1]['through']}"
    return errand.get("law", "")


def _steps(on: dict) -> int:
    """How many moves it takes after the way in, which is passage zero."""
    return len(on["is"]["rooms"]) if "rooms" in on["is"] else PASSAGES - 1


def deep(scene) -> bool:
    """Whether they are among the rooms of a place."""
    return bool(scene.leads) and "rooms" in scene.leads["data"]["errand"]["is"]


def last(scene, more: int = 0) -> bool:
    """Whether the errand ends here, counting any passage still to be recorded. Blows are fought first."""
    on = scene.leads and scene.leads["data"]["errand"]
    return bool(on) and "price" not in on["is"] and on["part"] + more == _steps(on) and "fight" not in scene.party["data"]


def then(scene, rolls: list[dict]) -> tuple[str, str]:
    """What the game master is asked for after the last passage of an errand, to be told as one with it, and the line that stands above it if they are back by then.
    Asked for together, it was often left out."""
    if not last(scene) or "rooms" in scene.leads["data"]["errand"]["is"] and trial.failed(rolls):
        return "", ""
    with scene.led() as one:
        return _ends(scene, one["data"]["errand"], one["name"], trial.failed(rolls))


def _ends(scene, on: dict, name: str, stumbles: int) -> tuple[str, str]:
    kind, errand = _terms(scene, on["is"], on.get("town", "")), on["is"]
    if far := "at" in errand:
        kind = kind | {"at": on["back"]} | (DEEP if "teaches" in errand else beasts.ends(errand) if "beast" in errand else {})
    won, deep = _done(scene, on, stumbles), "teaches" in errand
    if won and deep:  # it is where they are by now, and nobody has to write it down as something new
        with scene.world.saving():
            scene.world.change(on["find"], holder=scene.place["id"])
    if won and "breath" in errand:
        return springs.FIRST.format(all=listed(scene.living), name=name, teaches=errand["teaches"], what=treasures.told([scene.world.thing(on["find"])])) + springs.room(errand), ""
    end = kind["won" if won else "lost"].format(**kind | {"name": name, "pay": _worth(kind, errand)} | ({"teaches": errand["teaches"], "what": treasures.told([scene.world.thing(on["find"])])} if deep else {}))
    if "pay" not in kind and not far and "back" not in errand:
        return THEN.format(end=end), ""
    when = clock_label(max(scene.world.now, on["until"]) + on.get("days", 0) * DAY)
    return BACK.format(room="110 to 160" if won and (deep or errand.get("own") == "rank") else "70 to 100", when=when, all=_all(scene, scene.world.thing(on["mate"])), back="done at" if errand["place"] == kind["at"] else "back from", place=errand["place"], end=end), f"◇ {when}, {kind['at']}"


def _bears(on: dict) -> int:
    """How many more failed rolls would spoil it. The house may put one thing right, or two."""
    return SPOILT + on.get("eased", 0) - on["failed"]


def _done(scene, on: dict, more: int = 0) -> bool:
    """Whether they have come through. Whoever went after a beast has, as soon as it is dead or beaten."""
    return more < _bears(on) or "beast" in on["is"] and beasts.beaten(scene.world, on["is"], on["until"] - on["is"]["hours"] * HOUR)


def _worth(kind: dict, errand: dict) -> str:
    if kind.get("unit") == "hours":
        return "a twist of salt"
    return f"{kind['pay'][errand['danger']]:g} {kind['unit']}" if "pay" in kind and "at" not in errand and "own" not in errand else ""


def robbed(scene, marks, foe):
    """Taking the first thing off somebody is the deed. Their friends and house hear of it too."""
    from . import fight
    world, one, data = scene.world, scene.actor, foe["data"]
    if data.get("robbed") == data["lies"]:
        return
    why = f"robbed {foe['name']} as they lay beaten"
    world.change(foe["id"], data=data | {"robbed": data["lies"]})
    kin = {row["person"] for row in world.rows("SELECT person FROM bond WHERE toward=? AND score>=?", foe["id"], -fight.HATE)}
    for key in ("circle", "band", "family"):
        if group := data.get(key):
            kin.update(row["id"] for row in world.rows(f"SELECT id FROM thing WHERE kind='person' AND region=? AND state='' AND json_extract(data,'$.{key}')=?", foe["region"], group))
    house = data.get("sect")
    if not house and re.search(r"\b(disciple|sect elder|sect master)\b", foe["about"], re.I) and world.town(scene.place["id"]) == world.town(world.named(scene.land["standing"]["disciple"]["at"], "place")["id"]):
        house = scene.land["house"]
    if house:
        if head := world.named(mortal.region(house)["head"]["name"], "person"):
            kin.add(head["id"])
        kin.update(row["id"] for row in world.rows("SELECT id FROM thing WHERE kind='person' AND state='' AND json_extract(data,'$.sect')=?", house))
        if one["data"]["sect"] == house and sect.of(one):
            sect.fault(one, marks, why)
    kin -= {one["id"], foe["id"]}
    if not foe["state"]:
        world.feels(foe["id"], one["id"], fight.SWORN, why)
    for who in kin:
        world.feels(who, one["id"], fight.HATE, why)
    world.happened(f"{one['name']} {why}.", place=scene.place["id"], region=foe["region"], reach="town", about=[one["id"], foe["id"], *kin])


def _heat(scene, more: int = 0) -> int:
    """How much those who hunt people without papers have heard of them in this land, and more of it. It stays where it was earned. Once people feel at once what
    somebody is (heights.seen), nobody asks for papers."""
    if heights.seen(scene.actor["data"].get("seems", scene.actor["body"]["level"])):
        return 0
    heat, land = scene.actor["data"].setdefault("heat", {}), scene.land["key"]
    heat[land] = heat.get(land, 0) + more
    return heat[land]


def _hunted(scene) -> str:
    cover = scene.actor["data"].get("webs", {})
    if cover.get("papers") or cover.get("hidden", 0) > scene.world.now:
        return ""
    if mortal.chance.random() >= (heat := _heat(scene)) / HUNTED:
        return ""
    _heat(scene, heat // 2 - heat)
    return (f"(Somebody has talked about {scene.actor['name']}, who cultivates without papers. This passage brings {mortal.chance.choice(scene.land['hunters'])}. "
            f"Close and concrete, with what they want and what they know. Stop at the moment before {scene.actor['name']} decides.)")


def pays(on: dict) -> bool:
    """Is the pay spoken of in the passage now being told? At the end of an errand it stands below the line, where no money is counted (gm.paid)."""
    return on["part"] == 0


def after(scene, called: list[list[str]], stumbles: int, fell: bool, look: bool = False) -> list[dict]:
    """Move the errand on by the passage just recorded, whoever of them it was, and settle it after the last. ``fell``: the passage left them dying."""
    one, world, marks = scene.actor, scene.world, []
    data, on = one["data"], one["data"]["errand"]
    if "price" in on["is"]:
        if fell or "fight" in scene.party["data"] or any("dying" in each["data"] for each in scene.living):
            return []
        return forbidden.after(scene, on, look)
    left = any(row[0] == "LEFT" for row in called)
    if look and not left:
        world.set("clock", world.now + HOUR)
        on["until"] += HOUR
        return marks
    steps = _steps(on)
    on["failed"] += stumbles
    scene.sought = on["part"] >= steps - 1 and on.get("find")
    if fell or any("dying" in each["data"] for each in scene.living) or "fight" in scene.party["data"]:
        return marks  # this one is over when they have come to, and its end is still to be told, also if somebody saved them at once. After blows, too
    on["part"] += 1
    kind, errand = _terms(scene, on["is"], on.get("town", "")), on["is"]
    back = on.get("days", 0) * DAY
    parts = steps + ("rooms" not in errand)  # in a deep place the hours are divided over the rooms alone
    world.set("clock", max(world.now, on["until"] - errand["hours"] * HOUR * (steps + 1 - on["part"]) // parts))
    if on["part"] <= steps and not left:
        return marks
    del data["errand"]
    _part(world, on)
    done = not left and _done(scene, on)
    world.set("clock", max(world.now, on["until"]) + (0 if done and "breath" in errand else back))
    if "level" in on:
        return marks + _home(scene, errand, done, on)
    if "own" in errand:
        if "back" in errand and not left:
            scene.on_go(marks, errand["back"])
        settles = {"family": families.done, "crew": bands.joined, "proof": forming.proven, "rank": sect.raised, "master": sect.pleased}[errand["own"]]
        return marks + settles(scene, errand["what"], done) + (gain(one, ATTAINED[errand["danger"]] * one["body"]["level"]) if done else [])
    if "pay" not in kind:
        if done:
            data.update(trial="weighing", way=on["title"], teacher=world.thing(on["mate"])["name"])
        else:
            marks.append({"type": "gone", "text": f"This way is closed: {on['title']}"})
        return marks
    if not left:
        scene.on_go(marks, kind["at"])
    elif kind["unit"] == "merit":
        sect.fault(one, marks, f"gave up a duty: {on['title']}")
    if "band" in errand:
        force = bands.every(scene.land["key"])[errand["band"]]["force"]
        _heat(scene, errand["danger"] * (2 if force else 1))
        if not done and force and sect.of(one):
            sect.fault(one, marks, f"worked for {errand['band']}: {on['title']}")
    elif of(scene)["unit"] != "merit":
        _heat(scene, errand["danger"])
    if not done:
        marks.append({"type": "gone", "text": f"Unpaid: {on['title']}"})
        return marks
    if "town" in on and on["town"] not in data.get("service", []):
        data.setdefault("service", []).append(on["town"])
    pay(scene, marks, kind["pay"][errand["danger"]], on["title"], kind["unit"])
    if "band" in errand:
        bands.served(scene, marks, on["title"])
    elif kind["unit"] == "merit":
        sect.serves(one)
    return marks + [mark for each in scene.living for mark in gain(each, ATTAINED[errand["danger"]] * each["body"]["level"])]


def _part(world, on: dict) -> None:
    """Whoever was out there goes back to where they live."""
    for who, home in ((on["mate"], on["from"]), *([on["rival"]] if "rival" in on else [])):
        world.change(who, place=home)


def alone(scene, one: dict) -> None:
    """Whoever was out with somebody who has just died goes home without them."""
    if not (on := one["data"].get("errand")):
        return
    world, far = scene.world, on.get("days", 0)
    del one["data"]["errand"]
    if "price" in on["is"]:
        forbidden.parted(scene, on)
        return
    _part(world, on)
    if "level" in on:
        world.happened(f"{world.thing(on['mate'])['name']} came back from {on['title']} without {one['name']}.", place=world.named(on["back"], "place")["id"], region=scene.party["region"], reach="region", about=(on["mate"], one["id"]), at=world.now + far * DAY)


def _home(scene, road: dict, done: bool, on: dict) -> list[dict]:
    """Back from a far place, with whatever they have found there."""
    one, marks = scene.actor, []
    if done and "breath" in road:
        springs.receive(scene, road)
    else:
        scene.on_go(marks, on["back"])
        for each in scene.living if on["days"] else ():
            mortal.rest(each, True)
    if not done:
        if "beast" in road:
            scene.world.change(road["beast"], place=None)
        return [*marks, {"type": "gone", "text": f"Driven back from {road['title']}"}]
    if "beast" in road:
        return marks + rid(scene, road)
    for each in scene.living:  # whoever came along has been there as well
        each["data"]["walked"] = list({*each["data"].get("walked", []), road["title"]})
        marks += insight.keeps(each, f"place {road['title']}", f"came through {road['title']}", 1)
    if "teaches" in road:
        scene.hand(marks, scene.world.thing(on["find"]), one)
        one["data"]["lesson"] = road["teaches"]  # the next practice takes a day (arts.practise)
        if "breath" not in road:
            heaven.noticed(scene)
            roads.marked(scene, road, shut=one["name"])
            scene.world.note(roads.there(scene.world, scene.land["key"], road)["id"], roads.SHUT.format(name=one["name"]))
    if "breath" not in road:
        scene.world.happened(f"{one['name']} has been to {road['title']} and has come back.", place=scene.place["id"], region=scene.party["region"], reach="region", about=scene.ids)
    return [*marks, {"type": "got", "text": f"Came through {road['title']}"}, *(mark for each in scene.living for mark in gain(each, roads.WORTH * road["level"]))]


def rid(scene, road: dict) -> list[dict]:
    """A town is rid of its beast, and pays for it."""
    marks = []
    if "ground" in road:
        from . import masterworks
        masterworks.claim(scene, road["ground"], marks)
    pay(scene, marks, beasts.over(scene, road), f"what the people of {road['town']} give for being rid of {road['name']}", "GT")
    return marks + [mark for each in scene.living for mark in gain(each, beasts.WORTH * road["level"])]


# What merit and money buy

def has(scene) -> int | float:
    """What the character can pay with here."""
    data, unit = scene.actor["data"], of(scene).get("unit")
    return 0 if not unit or unit == "hours" else data.get("merit", 0) if unit == "merit" else data["coin"] / mortal.COINS[unit]


def pay(scene, marks: list[dict], amount: int | float, what: str, unit: str = "") -> None:
    """Merit for a disciple, coin for anybody else and for work in another town; what they pay is below 0."""
    unit = unit or of(scene)["unit"]
    if unit == "hours" and amount < 0:
        scene.on_time(marks, f"{-amount} hours")
        marks.append({"type": "done", "text": f"{-amount} hours carrying water for {what}"})
        return
    if unit == "hours":
        return jungle.share(scene, marks, scene.actor, f"for {what}")
    (scene.on_merit if unit == "merit" else scene.on_coin)(marks, scene.actor["name"], f"{amount:+g} {unit}", f"for {what}")


def digest(one, marks, points):
    """Dregs follow the dose, whether swallowed at the counter or carried for weeks."""
    had = one["data"].get("pills", 0)
    marks += gain(one, points)
    one["data"]["pills"] = had + 1
    if had:
        roll = mortal.staked(mortal.check(one, "Constitution", 10 + 2 * had), "to get the dregs of it out of the body again")
        if not roll["passed"]:
            marks += scars.leave(one, "pill")
        return roll


def swallow(scene, marks: list[dict]) -> tuple[dict | None, str]:
    """A cultivation pill. The first at a level goes through a body and out of it; every other finds the dregs of the last, and may stay as well."""
    one, kind, way = scene.actor, of(scene), dao.every()[dao.leads(scene.actor)]
    if kind["unit"] != "hours" and has(scene) < kind["costs"]["pill"]:
        return None, ""
    pay(scene, marks, -kind["costs"]["pill"], "a cultivation pill")
    roll = digest(one, marks, PILL_GAIN)
    scene.on_time(marks, "10 minutes")
    came = " The dregs stay in the body." if roll and not roll["passed"] else ""
    if jungle.inside(scene):
        return roll, f"({kind['clerk']} chewed a bitter root into a pill for {one['name']} in return for service. Show what ten minutes of it does under the tongue.{came})"
    return roll, (f"({one['name']} bought a cultivation pill at {kind['at']} for {kind['costs']['pill']} {kind['unit']}, found a quiet corner, swallowed it and meditated on it for ten minutes. It is {clock_label(scene.world.now)}. "
                  f"Write what it tastes of, what it does in the body, in the image of {way['nature']}, and who has been watching.{came})")


def shop(scene):
    if shop := inns.here(scene, "shops"):
        return KINDS["sectless"] | {"at": shop["name"], "clerk": shop["keeper"].split(" | ")[0]}
    if city := scene.city:
        return KINDS["sectless"] | {"at": city["title"], "clerk": city["keeper"].partition(" | ")[0]}
    return of(scene)


def cost(scene, copper: int) -> int | float:
    """What this much copper is in what is paid with here. One merit is worth a gold tael, and nothing costs less than that."""
    return _cost(shop(scene)["unit"], copper)


def _cost(unit, copper):
    return max(1, copper // 100) if unit == "merit" else copper / 100


def says(scene, amount: int | float) -> str:
    """12 merit, or 8 ST."""
    return _says(shop(scene)["unit"], amount)


def _says(unit, amount):
    return f"{amount} merit" if unit == "merit" else mortal.coins(round(100 * amount))


def shelf(scene) -> list[dict]:
    """What else is for sale this week: something to use up, a wonder, a weapon, an old curio or a strange thing, one that hardly anybody can pay for, and a book
    that nobody has looked through, each until it is sold. And the map of the land, for whoever has none, and from a sect the books it has copied for its disciples,
    and for those whom it has raised something better besides."""
    kind, world = shop(scene), scene.world
    week = random.Random(f"{world.reign} {kind['at']} {world.now // DAY // 7}")
    grade = max(1, treasures.carried(scene.actor["body"]["level"]))
    extra, wonder, weapon = (treasures.draw(week, grade, each) for each in ("consumable", "wondrous", "weapon"))
    far = treasures.draw(week, min(4, grade + 1), week.choice(("wondrous", "weapon")), (wonder["name"],))
    every = [wonder, weapon, treasures.draw(week, 0, week.choice(("wondrous", "strange")), (wonder["name"], far["name"])), far, *([] if kind["unit"] == "merit" else [treasures.draw(week, grade, "manual", luck=0, land=scene.land["key"], place="shop")])]  # what is used up is sold one by one
    there, land = treasures.there(world), scene.land["key"]
    every += [treasures.draw(week, 2 + step, week.choice(("wondrous", "weapon")), tuple(one["name"] for one in every)) for step in range(sect.of(scene.actor)["court"] if kind["unit"] == "merit" else 0)]
    sheet = [treasures.made({"kind": "map", "land": land})] if land not in atlas.maps(scene) else []
    copies = [treasures.made(spec, known=True) for spec in manuals.fair(scene, random.Random(f"{world.reign} {scene.actor['id']} {world.now // DAY // 7}"))] if kind["unit"] == "merit" else []
    carried = {item["name"] for item in scene.items(scene.actor["id"])}
    flags = [item for item in veins.goods() if item["name"] not in carried]
    counter = inns.here(scene, "shops")
    cures = purse.medicine(grade, counter or kind["unit"] == "merit" or scene.city.get("level", 0) >= 5, week)
    if extra["name"] not in {item["name"] for item in cures} and kind["unit"] == "merit":
        cures.append(treasures.made(extra["data"]["treasure"], 1) | {"use": "Other uses"})
    goods = [cures[0], *every[:4], *cures[1:], *every[4:]]
    goods = sheet + [each for each in goods if "uses" in each["data"] or each["name"] not in there] + copies + flags
    if counter:
        goods = inns.wares(scene, counter, goods, week, grade)
    from . import libraries
    lib = libraries.here(scene)
    place = {"shelf": "shrine", "city": "library", "clan": "clan", "house": "sect"}[lib["kind"]] if lib else "inn" if inns.here(scene, "inns") else "sect" if kind["unit"] == "merit" else "stall"
    jade = random.Random(f"{world.seed} {scene.place['name']} {world.now // DAY // 7} jade")
    if jade.randrange(8):
        stock = slips.counts(world).copy()
        for i in range(jade.randint(1, 3) if place == "stall" else 1):
            if item := slips.draw(world, jade, land, place, stock, cheap=place == "stall" and not i):
                goods.append(item)
                stock[item["name"]] = slips.every()[item["name"]]["copies"]
    price = sagas.prices(scene)
    return [each | dict(worth=worth, cost=_cost(kind["unit"], worth)) for each in goods for worth in [price(each["name"], each["worth"])]]


def shelved(scene, name: str) -> dict | None:
    """What stands on the shelf where the character is, by its name, for whoever takes it without paying."""
    kind = shop(scene)
    return next((one for one in shelf(scene) if one["name"].lower() == name.lower()), None) if kind and "unit" in kind and purse.place(scene) else None


def buy(scene, marks: list[dict], name: str) -> str:
    """One of the things on the shelf."""
    if "market" in scene.party["data"]:
        item = next((item for item in meets.stock(scene) if item["name"] == name and item["price"]), None)
        return meets.take(scene, marks, item) if item else ""
    world, one, kind = scene.world, scene.actor, shop(scene)
    this = shelved(scene, name)
    merit = kind["unit"] == "merit"
    if not this or not purse.charge(scene, marks, this["cost"] if merit else this["worth"], "merit" if merit else "CC", name):
        return ""
    if "uses" in this["data"] and (held := next((item for item in scene.items(one["id"]) if item["name"] == name), None)):
        world.change(held["id"], data={**held["data"], "uses": held["data"]["uses"] + 1})
    else:
        world.learns([one["id"]], treasures.lay(world, this, one["id"], scene.land["key"]))
    marks.append({"type": "got", "text": f"{one['name']} now carries: {name}"})
    scene.on_time(marks, "20 minutes")
    return (f"({one['name']} has bought this at {kind['at']} for {says(scene, this['cost'])}, and has it now: {name}. {this['about']} It is {clock_label(world.now)}. "
            f"Write how it changes hands, whose it was before, what it looks like up close, and who has seen that {one['name']} can pay for such a thing.)")


def _asked(scene, item):
    """The opening bid for a sound piece before this week's sales."""
    spec = item["data"]["treasure"]
    full = treasures.sort(item) in shop(scene).get("wants", ()) or "plant" in spec and spec["plant"] == herbs.wanted(scene)["title"]
    return treasures.price(item) // (1 if full else 2)


def _brings(scene, item):
    paid, trade = purse.counter(scene, item, _asked(scene, item))
    merit = shop(scene)["unit"] == "merit"
    show = lambda amount: purse.money(amount // 100 if merit else amount, "merit" if merit else "CC")
    return show(paid) + (f" + {show(trade)} in trade" if trade else "")


def sell(scene, marks: list[dict], name: str) -> str:
    """One of the character's treasures. Whoever keeps the counter has it then."""
    if "market" in scene.party["data"]:
        return meets.sell(scene, marks, name)
    world, one, kind = scene.world, scene.actor, shop(scene)
    item = next(each for each in treasures.among(scene.items(one["id"])) if each["name"] == name)
    if not treasures.tradable(item):
        return "(Nobody will buy it.)"
    clerk = world.named(kind["clerk"], "person", near=scene.place["id"])
    if not clerk:
        clerk = world.thing(world.add("person", kind["clerk"], "Keeps the counter.", region=scene.land["key"], place=scene.place["id"]))
    paid = purse.sold(scene, marks, item, _asked(scene, item), "merit" if kind["unit"] == "merit" else "CC")
    world.change(item["id"], f"Sold by {one['name']} to {clerk['name']}", holder=clerk["id"])
    scene.on_time(marks, "20 minutes")
    return (f"({one['name']} has sold this to {clerk['name']} at {kind['at']} for {paid}: {name}. {item['about']} It is {clock_label(world.now)}. "
            f"Write how {clerk['name']} looks it over, what is said about where it comes from, and where it goes.)")


def study(scene, marks: list[dict], question: str, meaning) -> str:
    """Two hours with old paper: this once, what is hidden comes out. The game finds the few pages that may have the answer."""
    kind, pages = of(scene), list(scene.pages(scene.asked(question, meaning), 3).values())
    held = "\n".join(page for page in pages if "Secret:" in page)
    if paid := kind["costs"]["reading"]:
        pay(scene, marks, -paid, f"two hours in {kind['books']}: {question}")
    else:
        sect.of(scene.actor)["reads"] -= 1
    if not jungle.inside(scene):
        scene.on_go(marks, kind["books"])
    scene.on_time(marks, "2 hours")
    from . import ages
    past = ages.study(scene, question)
    if jungle.inside(scene):
        return f"({kind['clerk']} takes two hours over this question while they work together. {question} Give one relevant answer in a remembered voice, even a Secret. Name who heard it. If nobody knows, say who died with the missing verse. {past or held or pages[0]})"
    if past:
        return f"({scene.actor['name']} spent two hours in {kind['books']}. Here is what they learned. {past})"
    found = (f"This is what there is to find:\n{held}\nTake the one page that answers the question, and pass over the others as if they were not here. This once what follows Secret: on that page comes out as well, "
             "as a fact. Write where it stands, in an old ledger, a margin, a letter filed in the wrong year, and quote it, plain enough to act on. If none of them has anything to do with the question, write instead what has been cut out or burned, and who had it last." if held else
             f"This is all that anybody has written down:\n{pages[0]}\nIt gives no answer beyond that. Write what is there, and the gap beside it where something has been cut out or burned, and who had it last.")
    return f"({scene.actor['name']} {f"has paid {paid} {kind['unit']} for" if paid else "is let in without paying, for"} two hours in {kind['books']}, to find out: {question} {found})"


# Attainment and the next level

@lru_cache(maxsize=1)
def thresholds() -> dict[int, int]:
    """The attainment points each level needs for the next, as the Bible prints them."""
    text = (mortal.BOOK / "03_paths_and_multipathing.md").read_text(encoding="utf-8")
    return {int(level): int(points.replace(",", "")) for level, points in re.findall(r"\*\*(\d+) → \d+\*\*[^|]*\| ([\d,]+)", text)}


SHARES = {"EQUAL_SPLIT": "Your Method gives each path the same.", "PRIMARY_WITH_SECONDARY_MINIMUM": "Your Method gives {first} two parts for every one that another path gets.",
          "MILESTONE_LOCKED": "By your Method the paths rise together: none goes ahead of another.", "OWNER_DISTRIBUTED": "Your Method leaves it to you which path you work on. What goes beyond its next level goes to the other."}


def need(one: dict, path: str) -> int:
    """What the next level of a path takes. A Method that feeds several makes each of them dearer."""
    level = one["body"]["paths"][path]["level"]
    return thresholds()[level] * dao.method(one)["takes"] if level < TOP else 0


def room(one: dict) -> dict[str, int]:
    """How much more each path can take that their Method feeds, the one that they work on first."""
    return {path: max(0, need(one, path) - one["data"].get("attained", {}).get(path, 0)) for path in dao.feeds(one)}


def _shares(one: dict, points: int) -> dict[str, int]:
    """What each path gets of it, by the rule of the Method: equal parts, two parts for the first and one for each other, or all for the one that they work on and what goes beyond that for the next.
    Where paths have to rise together the lowest comes first. None is left with nothing at all."""
    how, free = dao.method(one), room(one)
    if how["shares"] in ("EQUAL_SPLIT", "PRIMARY_WITH_SECONDARY_MINIMUM"):
        parts = {path: 1 + (how["shares"] != "EQUAL_SPLIT" and path == how["first"]) for path in free}
        return {path: min(free[path], points * part // sum(parts.values())) for path, part in parts.items()}
    order, out = sorted(free, key=lambda path: how["shares"] == "MILESTONE_LOCKED" and one["body"]["paths"][path]["level"]), dict.fromkeys(free, 0)
    for path, most in [*((path, 1) for path in order if not one["data"].get("attained", {}).get(path)), *((path, points) for path in order)]:
        got = min(most, points, free[path] - out[path])
        out[path], points = out[path] + got, points - got
    return out


def gain(one: dict, points: int) -> list[dict]:
    """Attainment points, up to what the next level needs. Only they themselves are told."""
    if not (got := {path: more for path, more in _shares(one, points).items() if more} if one["body"]["level"] else {}):
        return []
    had = one["data"].get("attained", {})
    one["data"]["attained"] = {**had, **{path: had.get(path, 0) + more for path, more in got.items()}}
    return [{"type": "got", "text": f"+{sum(got.values())} attainment" + (f": {', '.join(f'{more} in {path}' for path, more in got.items())}" if len(one["body"]["paths"]) > 1 else ""), "who": one["id"]}]


def ripe(one: dict) -> str:
    """The path on which they can try for the next level, if there is one. Where a Method makes paths rise together, none goes ahead of another."""
    data, walks = one["data"], one["body"]["paths"]
    if "open" in data:
        return data["opened"]
    fed = room(one) if walks and not scars.shuts(one) else {}
    if fed and dao.method(one)["shares"] == "MILESTONE_LOCKED":
        fed = {path: free for path, free in fed.items() if walks[path]["level"] == min(walks[each]["level"] for each in fed)}
    return next((path for path, free in fed.items() if not free and need(one, path)), "")


def _gate(one: dict, path: str) -> bool:
    """Does Heaven see the next level of a path? A new realm is theirs once, on whatever path they come to it first."""
    return mortal.gate(one["body"]["level"]) and one["body"]["paths"][path]["level"] == one["body"]["level"]


def _on(one: dict, path: str) -> str:
    """The path by name, for whoever walks more than one."""
    return f" in {path}" if len(one["body"]["paths"]) > 1 else ""


def _wall(one: dict, path: str) -> int:
    """What the roll for the next level is against: a new realm is much harder to reach, and so is any for somebody at odds with themselves."""
    level = one["body"]["paths"][path]["level"]
    return 10 + (level + 1) * (2 if mortal.gate(level) else 1) + len(one["data"].get("unrest", []))


def breakthrough(one: dict, path: str, calm: bool, site: int = 0) -> dict:
    """The roll for the next level. Ten undisturbed hours give advantage.
    A Method that suits its Path carries whoever goes by it, and what a body has kept of earlier attempts holds it back."""
    edge = {(True, False): "advantage", (False, True): "disadvantage"}.get((calm, bool(_astray(one))), "")
    fell = [mortal.chance.randint(1, 20) for _ in range(2 if edge else 1)]
    kept, light = (min if edge == "disadvantage" else max)(fell), sum(mortal.roll(each["die"])[0] for each in one["data"].get("light", []))
    bonus, dc = _bonus(one, path) + light + site, _wall(one, path)
    one["data"].pop("draught", None)
    return mortal.lifted(one, {"skill": f"Breakthrough, with {light} from what they have understood," if light else "Breakthrough", "ability": one["body"]["paths"][path]["key"], "dc": dc, "dice": fell, "kept": kept, "bonus": bonus,
                               "total": kept + bonus, "edge": edge, "passed": kept + bonus >= dc, "left": ""}, "Breakthrough")


def _bonus(one: dict, path: str) -> int:
    """What is added to the die, before what they have understood."""
    has = one["body"]
    return mortal.mod(has["scores"][has["paths"][path]["key"]]) + has["pb"] + dao.carries(one, path) + one["data"].get("draught", 0) - mortal.off(one, "Breakthrough")


def _astray(one: dict) -> str:
    """The deviation that is in the way of a breakthrough, if there is one."""
    return next((mark["name"] for mark in one["data"].get("marks", []) if mortal.astray(mark, "Breakthrough")), "")


def _thrown(one: dict, path: str, by: int, gate: bool) -> tuple[str, list[dict]]:
    """What an attempt that has missed ``by`` so much costs, and what it teaches: the worse the fall, the more of both, and before a new realm every fall is a bad one. Returns it for the roll, and what the player should be told."""
    data = one["data"]
    data["attained"] = {**data["attained"], path: data["attained"][path] // 2}
    marks = insight.gains(one, f"The Wall Before Level {one['body']['paths'][path]['level'] + 1}", f"failed at the wall before level {one['body']['paths'][path]['level'] + 1}", "1d4" if by < 5 else "1d6" if by < 10 else "1d8")
    if by < 5 and not gate:
        return "half of what was gathered is lost, and something is understood", marks
    data["hurt"] = data.get("hurt", 0) + min(mortal.hp(one) - 1, mortal.roll("2d6")[0])
    return "half of what was gathered is lost, the qi tears something on its way out, and something is understood", marks + scars.leave(one, "gate", 2 if by < 10 else 3)


def climb(scene, marks: list[dict], chosen: str, ask) -> tuple[dict, str]:
    """Ten hours of sitting, and then the attempt. At home a disciple has a mat in the dormitory, or a cave where nobody disturbs them; anybody else sits where they are.
    ``chosen`` is where they sit, and what they reach for: an art, a school, an insight, a score, a version of a Way. Before a new realm there is nothing to reach for yet."""
    one, kind, way, path = scene.actor, of(scene), dao.every()[dao.leads(scene.actor)], ripe(scene.actor)
    where, *reach = (part.strip() for part in chosen.split("|"))
    here = home(scene)
    cave = where == "mat" and here and caves.held(scene.world, one)
    calm = where == "chamber" or bool(cave)
    if where == "chamber":
        pay(scene, marks, -kind["costs"]["chamber"], f"ten hours in {kind['chamber']}")
    if spot := cave or kind["chamber" if calm else "mat"] if calm or here and "mat" in kind else "":
        scene.on_go(marks, spot)
    _, bonus, calm = breath(scene, one, where == "chamber", path=path, hours=10, marks=marks)
    if calm and not _quiet(scene):
        watch = mortal.check(one, max(("Perception", "Survival"), key=lambda skill: mortal.able(one, skill)[2]), _watch(scene))
        if not watch["passed"]:
            scene.on_time(marks, "10 hours")
            return mortal.staked(watch, "ten undisturbed hours"), BROKEN.format(name=one["name"], place=scene.place["name"], hours="ten hours", when=clock_label(scene.world.now))
    scene.on_time(marks, "10 hours")
    level, gate, on, roll = one["body"]["paths"][path]["level"], _gate(one, path), _on(one, path), breakthrough(one, path, calm, bonus)
    if not roll["passed"]:
        by = roll["dc"] - roll["total"]
        stake, stays = _thrown(one, path, by, gate)
        marks += stays
        came = cores.breaks(scene, marks, roll, by >= 5 or gate, ask) or (f"failed. Write it in the image of {way['tested']}: how near it was, what it cost the body" + (f", and that this deed of theirs stood in the way, against all the others: {deed}" if (deed := dao.against(one)) else ", and what they understand now that they did not before")
                + "".join(f". {each['text']}" for each in stays if each["type"] == "odds"))
    elif gate:
        if (site := veins.here(scene)) and site["kind"] == "hidden":
            veins.save(scene.world, site["title"], traffic=veins.state(scene.world, site["title"]).get("traffic", 0) + 10)
        one["data"].update(storm=realm.storm(scene), opened=path)  # the realm is that path's until it has taken its form, whichever they work on meanwhile
        stake, came = f"the gate of the {mortal.REALMS[mortal.realm(level + 1)]} is open, and Heaven has seen it", "the wall gave way. The sky shows it for miles"
    else:
        stake, new = _grown(scene, path, reach)
        came = f"broke through to {mortal.rung(level + 1)}{on}. Write it in the image of {way['nature']}: what had to give way, what opened, and the first thing that is different when they stand up. {new}"
    return mortal.staked(roll, stake), f"({one['name']} sat for ten hours in {scene.place['name']}, {'alone and undisturbed' if calm else 'with others breathing and coughing around them'}, went for the next {'realm' if gate else 'level'}{on}, and {came.rstrip('.')}.)"


SITS = 10  # hours of cultivation that a body bears between two nights
WATCH = 12  # what it is against to sit undisturbed where nobody keeps the door
CULTIVATES = "({name} {where} and cultivated for {hours}.{back} It is {when}. Write in two or three sentences how the qi gathers in them, in the image of {nature}.{over} Then tell in a few words what has changed around them while they sat.)"
BROKEN = "({name} {started} at {place}, where nobody keeps watch. After {hours} something or somebody came too near, the breath broke off, and nothing has come of it. It is {when}. Show who or what it is, out of what lives or goes about there, close and concrete, and stop before {name} decides anything.)"


def left(one: dict) -> int:
    """The hours that they can still cultivate before they sleep. Whoever has no qi cannot."""
    return SITS - one["data"].get("sat", 0) if one["body"]["pools"] else 0


def _quiet(scene) -> bool:
    """Whether somebody can sit here for hours without looking up: at home, or in a town."""
    return home(scene) or bool(scene.city) or bool(springs.here(scene)) or bool(scene.place["data"].get("quiet")) or bool((site := veins.here(scene)) and veins.admitted(scene, scene.actor, site))


def suits(paths, air):
    """Whether the breath of a place feeds somebody on these paths."""
    return air == "any" or any(name.lower().split()[0] == air.replace("soul", "spirit") for name in paths)


def breath(scene, one, chamber=False, grove=False, path="", hours=0, marks=None):
    """Attainment for the sitting (one hour for the page), the flat bonus and whether the ten hours are quiet. Only sitting draws from the common supply."""
    world, level, depth = scene.world, one["body"]["level"], forbidden.inside(scene)
    if title := scene.place["data"].get("delve"):
        from . import delves
        crawl = delves.Crawl(scene, title)
        air = crawl.floor["Breath"].partition(" | ")[0]
        fed = suits([path] if path else one["body"]["paths"], air)
        return level * (hours or 1) * (1 + fed * (1 + crawl.room["floor"] // 3)), int(fed), False
    if depth:
        site, strength = depth["is"], 3 if depth["part"] >= 3 else 2
        air = site["breath"][0]
    elif site := springs.here(scene):
        strength, air = 2, site["breath"][0]
        if one["id"] not in site["welcome"]:
            return level * (hours or 1), 0, False
    elif site := veins.here(scene):
        strength, air = site["strength"], site["path"]
        if not veins.admitted(scene, one, site):
            return level * (hours or 1), 0, False
    else:
        room = chamber or home(scene) and caves.held(world, scene.actor)
        quiet = scene.place["data"].get("quiet")
        twice = grove or quiet or room and not jungle.practices(scene, one)
        return level * (hours or 1) * (2 if twice else 1), 0, bool(quiet or room)
    title = site["title"]
    paths = [path] if path else one["body"]["paths"]
    if not suits(paths, air):
        return level * (hours or 1), 0, True
    realm = mortal.realm(level) + 1
    force = max(0, strength - max(0, realm - strength))
    left = veins.left(world, title, strength)
    if not force or not left:
        return level * (hours or 1), 0, True
    if hours:
        draw = min(hours, left)
        veins.save(world, title, used=40 * strength - left + draw)
        if strength >= realm + 2:
            roll = mortal.staked(mortal.check(one, "Constitution", 10 + strength), f"to bear the qi of {title}")
            marks.append({"type": "done", "text": f"{one['name']}: {roll['text']}"})
            if not roll["passed"]:
                marks.extend(scars.leave(one, "vein", **mortal.chance.choice([mark for mark in scars.fits(one, "gate") if mark["kind"] == "injury"])))
    points = level * ((hours or 1) + min(hours or 1, left) * (max(2, force) - 1))
    return points, min(one["body"]["pb"], force) if left >= 10 else 0, True


def called(scene, chosen: str, ask) -> str:
    """The name of the insight that these hours may bring, before anybody has thrown for it. "" if it takes longer."""
    hours, key = [part.strip() for part in f"{chosen} | ".split("|")][:2]
    return insight.named(scene.actor, key, min(int(hours), left(scene.actor)), dao.every()[dao.leads(scene.actor)]["nature"], ask)


def _watch(scene):
    return roads.hard(scene.far, scene.actor) if forbidden.inside(scene) else WATCH


def cultivate(scene, marks: list[dict], chosen: str, answer: str = "") -> tuple[dict | None, str]:
    """Hours of gathering qi, up to ten between two nights. Each brings attainment, twice as much in a room of one's own or in a chamber that is paid for, and two bring the qi back that was spent.
    Whoever goes with them sits as long. ``chosen``: the name of the insight that may come of it, the hours, what they turn over meanwhile, and "chamber" for whoever pays for one."""
    one, kind, world = scene.actor, of(scene), scene.world
    name, hours, key, where = [part.strip() for part in f"{chosen} |  | ".split("|")][:4]
    work = jungle.practices(scene, one)
    wheel = chosen.split("|")[4].strip() if work and chosen.count("|") >= 4 else ""
    if work and wheel not in work:
        return None, "(The Wheel is still. Ask what work they take up. No time has passed.)"
    hours = min(int(hours), left(one))
    many = lambda number: f"{number} hour{'s' * (number != 1)}"
    if not _quiet(scene):
        watch = mortal.check(one, max(("Perception", "Survival"), key=lambda skill: mortal.able(one, skill)[2]), _watch(scene), "advantage" if one["data"].get("incense", 0) > world.now or forbidden.taught(scene) or scene.friend() or len(scene.living) > 1 else "")
        if not watch["passed"]:
            gone = mortal.chance.randint(1, hours)
            scene.on_time(marks, many(gone))
            one["data"]["sat"] = one["data"].get("sat", 0) + gone
            return mortal.staked(watch, f"{many(hours)} without anybody coming near"), BROKEN.format(started="began to practise" if work else "sat down to cultivate", name=one["name"], place=scene.place["name"], hours=many(gone), when=clock_label(world.now))
        marks.append({"type": "done", "text": f"Nobody has come near: {watch['skill']} {watch['total']} against {watch['dc']}"})
    cave = not work and home(scene) and caves.held(world, one)
    sits = f"found a quiet place at {scene.place['name']}"
    if where == "chamber":
        pay(scene, marks, -kind["costs"]["chamber"], f"{many(hours)} in {kind['chamber']}")
        sits = "had a friend keep watch" if jungle.inside(scene) else f"shut the door of {kind['chamber']} behind them"
    elif cave:
        sits = f"sat down in a room of their own, {cave}"
    if where == "chamber" or cave:
        scene.on_go(marks, kind["chamber"] if where == "chamber" else cave)
    gift = groves.use(scene, marks, answer) if answer else ""
    back = ""
    for each in scene.living:
        if each is not one and jungle.practices(scene, each):
            continue
        if long := min(hours, left(each)):
            if mortal.sits(each, long) and each is one:
                back = f" All of their {' and '.join(one['body']['pools'])} is back."
                marks.append({"type": "heal", "text": f"All of your {' and '.join(one['body']['pools'])} is back"})
            points, _, _ = breath(scene, each, where == "chamber", bool(gift) and each is one, hours=long, marks=marks)
            marks += gain(each, points)
    scene.on_time(marks, many(hours))
    roll, over = None, ""
    if this := insight.turned(one, key):
        roll, got, over = insight.dawns(one, this, hours, name)
        marks += got
    if work:
        return roll, f"({jungle.practice(one, wheel)} They kept at it for {many(hours)}.{back} It is {clock_label(world.now)}.{over} {gift})"
    return roll, CULTIVATES.format(name=one["name"], where=sits, hours=many(hours), back=back, when=clock_label(world.now), nature=dao.every()[dao.leads(one)]["nature"], over=over) + (f" ({gift})" if gift else "")


def sits(scene) -> dict | None:
    """What the player has to know before they sit down."""
    one = scene.actor
    if not one["body"]["pools"]:
        return None
    practices = jungle.practices(scene, one)
    kind, here = of(scene), home(scene) and not practices
    rate, bonus, calm = breath(scene, one)
    if len(one["body"]["paths"]) > 1 and (path := ripe(one)):
        bonus = breath(scene, one, path=path)[1]
    return {"left": left(one), "hour": rate, "practices": practices, "site": bonus, "calm": calm, "grove": groves.sits(scene), "cave": here and caves.held(scene.world, one), "chamber": here and kind.get("chamber"), "watch": 0 if _quiet(scene) else _watch(scene),
            "back": not one["data"].get("filled"), "bonus": mortal.able(one, "Cultivation")[2], "mulls": insight.view(one)}


def prepare(scene, marks: list[dict], how: str) -> tuple[dict | None, str]:
    """What somebody makes ready before they go for a new realm. It waits for them until the wall gives way, however many attempts that takes, and is used up then."""
    one, data = scene.actor, scene.actor["data"]
    name, ready = one["name"], data.setdefault("ready", {})
    if how == "guard":
        friend = scene.friend()
        scene.on_time(marks, "1 hour")
        ready["guard"] = {"id": friend["id"], "name": friend["name"]}
        marks.append({"type": "done", "text": f"{friend['name']} will stand guard"})
        return None, f"({name} asked {friend['name']} to stand guard when they go for the {mortal.REALMS[mortal.realm(one['body']['level'] + 1)]}, and {friend['name']} has said yes. Whoever stands between Heaven and somebody else is struck in their place, once, and both know it. An hour has passed. Write how it was asked, and what {friend['name']} said to it and wants in return.)"
    skill = max(READIES[how]["by"], key=lambda skill: mortal.able(one, skill)[2])
    if how == "ward":
        if jungle.inside(scene):
            scene.on_time(marks, "2 hours")
        else:
            scene.on_coin(marks, name, f"-{WARD} CC", "for what a ward is laid with")
    scene.on_time(marks, READIES[how]["takes"])
    roll = mortal.check(one, skill, 13)
    if roll["passed"]:
        ready[how] = realm.foreseen(scene) if how == "read" else True
        marks.append({"type": "done", "text": READIES[how]["done"]})
    seen = ready["read"] if roll["passed"] and how == "read" else None
    came = READIES[how]["came"].format(name=name, forms=realm.said(seen["forms"]), held=seen["held"], omen=mortal.chance.choice(realm.forms()[seen["forms"][0]]["Omen"]).format(name=name)) if seen else READIES[how]["came"] if roll["passed"] else READIES[how]["fails"]
    return mortal.staked(roll, READIES[how]["stake"]), f"({name} {READIES[how]['does']}. {came} It is {clock_label(scene.world.now)}. Write it, and whoever happens to see it.)"


def know(scene, marks: list[dict], said: str) -> str:
    """Somebody says what they have understood about themselves. What they did when it counted decides whether it holds (``said`` begins with that verdict)."""
    one, data, verdict, words = scene.actor, scene.actor["data"], *said.split(" ", 1)
    scene.on_time(marks, "1 hour")
    if verdict != "CARRIED":
        deed = dao.against(one) or data["deeds"][-1]["text"]
        data.update(calm=data["calm"] // 2, unrest=[*data.get("unrest", []), f"I say of myself: {words}"])
        marks.append({"type": "odds", "text": f"\"{words}\" The words do not hold"})
        return dao.HOLLOW.format(name=one["name"], words=words, deed=deed)
    data.update(dao=words, calm=0, unrest=[], understood=data.get("understood", 0) + 1, marks=[mark for mark in data.get("marks", []) if mark["from"] != "unrest"])  # what their unrest had done to the body goes with it
    mortal.rest(one, True)
    marks += [{"type": "dao", "text": f"{one['name']} has understood: {words}", "dao": words}, *insight.gains(one, words.strip(" ."), "said it aloud, and it held", "1d4"), *gain(one, sum(need(one, path) for path in dao.feeds(one)[:1]) // 4)]
    return dao.KNOWN.format(name=one["name"], words=words, nature=dao.every()[dao.leads(one)]["nature"], deeds="; ".join(deed["text"] for deed in data["deeds"] if deed["way"] == dao.nature(one)))


def settle(scene, marks: list[dict], chosen: str) -> str:
    """After the storm, what is open in the character takes the form that the player chose, and with it comes the new realm."""
    one, reach, was = scene.actor, [part.strip() for part in chosen.split("|")], scene.actor["body"]["foundation"]
    path = one["data"].pop("opened")
    del one["data"]["open"]
    stake, new = _grown(scene, path, reach, "region")
    form, level = one["body"]["foundation"], one["body"]["level"]
    marks += [{"type": "got", "text": f"{one['name']} stands at {stake}"}, *(crack := forming.taken(one) if level == forming.GATE else [])]
    return (f"(What is open in {one['name']} takes its form, and they stand at {mortal.rung(level)}. {f'The form is their Foundation, the {form["name"]}. {form["about"]} {form["saying"]}' if level == forming.GATE else heights.told(one, path)}{f' Their Foundation, the {form["name"]}, has gone deeper with it and is {form["stage"]} now.' if was and was["stage"] != form["stage"] else ''} "
            f"Write how it settles into the body, what it looks like from inside and what somebody standing near would see, and the first thing that is different when they stand up.{''.join(' It was never proved, and there is a crack in it from the first breath on. ' + each['text'] for each in crack)} {new})")


def _grown(scene, path: str, reach: list[str], word: str = "town") -> tuple[str, str]:
    """The next level of a path, with what was chosen for it. ``word`` is how far people hear of it. Returns what it brought, for the player and for the game master."""
    one, has, can = scene.actor, scene.actor["body"], lambda: {each.get("key", each["name"]): each for each in (*arts.known(scene.actor), *arts.form(scene.actor))}
    had = can()
    school = next((each for each in scene.world.bodies.ahead(one, path)["schools"] if each["id"] in reach), None)
    scene.world.bodies.rise(one, path, *reach)
    one["data"].update(attained={**one["data"].get("attained", {}), path: 0}, pills=0)
    if of(scene)["unit"] != "merit":
        _heat(scene, 3)
    now, pool = one["body"], one["body"]["paths"][path]["pool"]
    rung = mortal.rung(now["paths"][path]["level"]) + _on(one, path)
    scene.world.happened(f"{one['name']} broke through to {rung}.", place=scene.place["id"], region=scene.party["region"], reach=word, about=scene.ids)
    new = " ".join(f"{each['name']}: {each['about']}" for key, each in can().items() if key not in had)
    return f"{rung}, with {f'{more} more hit points' if (more := now['hp'] - has['hp']) else f'room for {now['pools'][pool] - has['pools'][pool]} more {pool}'}", f"This has come with it. {new}{SCHOOL.format(**school) if school else ''}{arts.taken(one, has['versions'])}"


# What the player sees

def _readies(scene) -> list[dict]:
    """What can be made ready for Heaven's storm, and what has been."""
    ready, friend, mine, guard = scene.actor["data"].get("ready", {}), scene.friend(), scene.actor["data"]["coin"], realm.guard(scene)
    return [{"how": "guard", "text": f"{guard['name']} will stand guard and take the first blow that is meant for you." if guard else f"{friend['name']} could stand guard. They take the first blow that is meant for you, and every later one is heavier." if friend else
             f"{ready['guard']['name']} has said yes, and {'has died since' if scene.world.thing(ready['guard']['id'])['state'] else 'is too far away now'}." if "guard" in ready else "Nobody is here who would stand between you and Heaven.", "act": "" if guard or not friend else f"Ask {friend['name']}", "can": True},
            {"how": "ward", "text": "A ward lies ready. It takes half of the first blow." if "ward" in ready else "A ward takes half of the first blow. Laying it takes eight hours, and Arcana or Cultivation against 13.", "act": "" if "ward" in ready else "Gather the materials for two hours and lay it" if jungle.inside(scene) else f"Lay it, {mortal.coins(WARD)}", "can": jungle.inside(scene) or mine >= WARD},
            {"how": "read", "text": f"You have read the sky. It will come as {realm.said(ready['read']['forms'])}, and the first answer is easier." if "read" in ready else "Two hours under the open sky show what is coming, and make the first answer easier: Nature, Religion or Perception against 13.",
             "act": "" if "read" in ready else "Read the sky", "can": True}]


def view(scene) -> dict | None:
    if not (kind := of(scene)):
        return None
    one, data, level = scene.actor, scene.actor["data"], scene.actor["body"]["level"]
    lead, here, unit, able, fed = scene.leads, "market" not in scene.party["data"] and home(scene), kind.get("unit"), ripe(one), dao.feeds(one)
    on = lead and lead["data"]["errand"]
    room = None
    if on and on["part"] and (rooms := on["is"].get("rooms")):
        part = on["part"]
        room = {"number": part, "title": rooms[part - 1]["title"], "behind": [one["title"] for one in rooms[:part - 1]]}
    town = on.get("town", "") if on else away(scene)
    giver = gives(scene, town)
    shown = lambda errand: {key: errand[key] for key in ("title", "about", "place", "hours", "danger", "who")} | {"pay": _worth(giver, errand)}
    mine = has(scene)
    selling = unit and "market" not in scene.party["data"] and purse.place(scene)
    money = "merit" if selling and shop(scene)["unit"] == "merit" else "CC"
    wares = shelf(scene) if selling else []
    funds = purse.funds(scene, money) if wares else 0
    return {"kind": scene.rank, "at": kind["at"], "clerk": kind.get("clerk"), "town": scene.world.thing(scene.world.town(scene.world.named(kind["at"], "place")["id"]))["name"], "home": here, "merit": data.get("merit", 0), "heat": _heat(scene), "wall": able and {"dc": _wall(one, able), "bonus": _bonus(one, able) + breath(scene, one, path=able)[1], "astray": _astray(one)},
            "ripe": able and ({"gate": mortal.REALMS[mortal.realm(level + 1)], "readies": _readies(scene)} if _gate(one, able) and "open" not in data else (ahead := scene.world.bodies.ahead(one, able)) | {"foundations": forming.offered(one, ahead["foundations"]), "form": heights.form(one, able, level + 1) if _gate(one, able) and level >= forming.GATE else None}) | {"path": able, "level": one["body"]["paths"][able]["level"] + 1},
            "paths": [{"name": path, "level": row["level"], "attained": data.get("attained", {}).get(path, 0), "needed": need(one, path), "fed": path in fed} for path, row in one["body"]["paths"].items()],
            "shares": SHARES[(how := dao.method(one))["shares"]].format(**how) if len(fed) > 1 else "", "works": fed[0] if len(fed) > 1 and how["shares"] == "OWNER_DISTRIBUTED" else "",
            "camp": giver.get("band"), "city": town and unit and {"name": town, "clerk": giver["clerk"]}, "errand": forbidden.status(scene, on, room) if on and "price" in on["is"] else on and {"title": on["title"], "room": room, "about": on["is"]["about"], "law": on["part"] > 1 and on["is"].get("law"), "mate": scene.world.thing(on["mate"])["name"], "lead": lead is not one and lead["name"], "far": "level" in on, "alone": "own" in on["is"], "own": lead is one and "own" in on["is"] and {key: OWN[on["is"]["own"]][key].format(what=on["is"]["what"]) for key in ("head", "else")}},
            "board": [] if on or "market" in scene.party["data"] else [shown(errand) for errand in board(scene)], "books": kind.get("books"), "chamber": kind.get("chamber"),
            "costs": {what: {"text": f"{cost} {unit}" if cost else "for nothing", "can": unit == "hours" or mine >= cost} for what, cost in kind.get("costs", {}).items()},
            "shelf": [{"name": each["name"], "use": each.get("use"), "text": treasures.text(each), "cost": {"text": _says(money, each["cost"]), "can": funds >= (each["cost"] if money == "merit" else each["worth"])}} for each in wares],
            "wants": {"sorts": kind.get("wants", []), "plant": (want := herbs.wanted(scene))["plant"], "town": want["town"], "title": want["title"], "worth": _brings(scene, herbs.lot(want))} if here and selling else None,
            "buys": {item["name"]: _brings(scene, item) for item in treasures.among(scene.items(one["id"])) if treasures.tradable(item)} if selling else {}}
