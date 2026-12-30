"""The beasts of the lands: where they live, what they do there while nobody looks, how one reads their trails, and what comes of going after them.

A beast is the keeper of its own ground, a far place (roads.py) a day or more outside some town. What it is, is thrown when it comes: an
ordinary animal, one that has eaten something it should not have and carries a Core, one that has come to a practice of its own, or a Spirit
Beast. How many live in a land at a time stands on its page (``beasts``), and a new world begins with two thirds of them. Beside them every land has room for one great one, a dragon or an animal in which an Aspect has become flesh. What each of those can do stands in ``creatures/``, and what the Story adds to it in ``beasts.md``. How strong it is has nothing to do with any
character. While it lives there it does things that people talk about; whoever has heard of it finds its ground on their map, can read
its trail (``track``) to learn what it is, what it does and what breaks it, and can go in after it (standing.py). Nobody tells them any of that unasked.
"""
from __future__ import annotations

from fractions import Fraction
from functools import lru_cache
import json
from pathlib import Path
from random import Random
import re

from creatures import beast

from . import afar, atlas, mind, mortal, roads, spirits, treasures
from .world import DAY, HOUR, clock_label

STAYS, STIRS, NEXT = (30, 80), (5, 14), (3, 9)  # days: how long one stays, how often it does something that people talk about, and how soon the next one comes
OUTSIDE = (60, 200)  # kilometres from the town to its ground
PLAIN, SPIRIT, PRACTISES, MADE = .45, .12, .6, .3  # how often one is an ordinary animal, or a Spirit Beast; how often one with a Core practises; how often one is more than its kind
WEIGHS = {"0": 1, "1/8": 1, "1/4": 1, "1/2": 1, "1": 2, "2": 3, "3": 4, "4": 5, "5": 6, "6": 7, "7": 8, "8": 9}  # the level of somebody who is as strong as such a body
BORN = {3: (5, 8), 4: (9, 12), 5: (13, 16)}  # the same for a Spirit Beast, by its proficiency
AGES = 5  # a great one takes its time: so many times as long it stays, sleeps after everything it does, and is missing before the next one comes
GROWN, DIVINE = 30, 35  # beyond which level of its practice a dragon has its full size, and how strong whatever is Divine is, measured in fights against people
SPEAKS = 10  # from this level on it has words for what it wants
PAYS, MORE, MOST = 10, 2, 5  # GT for being rid of it: for each of its levels, for each level and deed, and so many deeds at most
WORTH = 100  # attainment points for it, for each of its levels
FRIEND = 3  # as much as that it has to think of somebody to stay without doing harm
WATCH, NOTICED, HIDES = 4, 5, 20  # hours for reading a trail, by how much one has to fail for it to come and look, and up to which level a stronger one is harder to read. What is greater hides nothing
LEVELS = ((1, 3), (1, 6), (4, 12), (9, 20), (18, 20))  # what a hunter comes upon in the wild, by how bad the country is
READS = ("Survival", "Nature", "Animal Handling", "Perception")
WAYS = {"water": "along the water, on paths that cattle have made", "sea": "along the shore, between the tides", "wood": "by the timber road, and then under the trees", "height": "up the goat paths", "snow": "over the snow, from pole to pole",
        "open": "over open country, where there is no road", "stone": "by the old quarry road", "sand": "from well to well"}
FINDS = {"sea": r"sea|harbour|port|ships?|tide|coast|bay", "snow": r"snow|ice|frozen|glacier", "sand": r"sand|desert|dunes?", "water": r"river|lake|canal|marsh|ferry|reeds?", "height": r"mountains?|pass|peaks?|cliffs?|gorge",
         "wood": r"woods?|forest|bamboo|jungle|timber|pines?|cedars?", "stone": r"quarry|ruins?|caves?|mines?|rocks?", "open": r"plains?|fields?|grass|barley|rice|millet|herds?"}  # what a town's page says of the country around it
LANDS = {"empire": ("wood", "water", "open", "height", "stone"), "yamato": ("wood", "water", "height", "open", "snow"), "jambudvipa": ("wood", "water", "open", "stone", "sand"), "steppe": ("open", "stone", "snow", "height", "water"), "ladder": ("height", "snow", "wood", "stone", "water"), "ocean": ("sea", "sea", "sea", "stone", "sand"), "desert": ("sand", "sand", "stone", "height", "open"), "jungle": ("wood", "water", "wood", "height", "open")}
LOTS = ((0, 12, "Common", 2.5), (1, 15, "Uncommon", 10), (5, 18, "Rare", 50), (10, 22, "Very Rare", 250), (15, 28, "Legendary", 1000))  # from which level on a Core is of which grade: what it takes to get it out whole, and what it brings. The first is what an ordinary animal leaves
CLEAN = 5  # by so much more, and it is worth a quarter more

PARTS = ("what it is", "what it does", "what breaks it")
LIVES = "{look}. It keeps to {ground}, outside {town}"
SPOKEN = "At {town} they speak of {beast}, {kind}, which keeps to {ground}. {deed}"
AGAIN = "{beast} again, near {town}. {deed}"
PRICE = " The people of {town} pay {pay} to whoever brings them peace from it."
MOVED = "Nobody has seen {beast} near {town} for many days. Its tracks lead out of {ground}, and none lead back."
TAKEN = "{who} of {town} has gone after {beast} to {ground} and brought home {lot}."
ENDED = "{who} of {town} went to {ground} after {beast} and should have been back long ago. Nobody expects them any more."
NEITHER = "{who} of {town} went to {ground} after {beast} and came home with torn clothes and nothing else. It is still there."
RID = "{who} went to {ground} after {beast}, and {town} is rid of it."
PEACE = "{who} went to {ground} after {beast} and came back with empty hands. It has touched nothing at {town} since then."

KNOWN = "BEASTS that {name} has heard of, each on its own ground, with the time it takes: {all}. Nobody meets one of them on the way. Whoever wants to go there says so, and then the game takes them there."
EDGE = """{name} STANDS AT THE EDGE OF {ground}, the ground of {beast}. {read} It is not to be seen from here, only what it leaves behind. Nobody gets in within a passage: whoever wants to go in after it says so, and then the game takes them in; and whoever reads its trail says that, and then the game reads it."""
KEEPS = """This is the ground of {beast}, {about}. {does}{speaks} What breaks it: {breaks} Whatever of this {name} has not found out is known to you alone: show what it does before anybody can explain it, and never use the words of the rules. {mercy}"""
DEAD = "{beast}, whose ground this was, is dead."
STILL = "{beast} was {about}. What had become flesh in it has gone out of it for good, and nothing around it holds any more that does not hold elsewhere. It is an ordinary animal now, hungry and tired, and does not remember. {mercy}"
STILLED = ". With that it goes out of {beast} for good, before everybody's eyes. What held there holds no more, and what is left is {look}, hungry and tired, that looks for the way out"
WILD = "It is a beast and wants what a beast wants: to eat, to sleep, to be left alone, to keep what is its own. It is not wicked and it does not wait to be killed. "
MERCY = {"m": WILD + "It kills to eat, and it stops for nothing but fear, a full belly or something better.", "p": WILD + "It eats no meat. It hurts whoever comes too close and lets go of whoever leaves.",
         "d": "It is a dragon, older than the town, and it has seen many come. It hears people out, forgets nothing, and keeps its word to the letter. Lies, theft and blades it answers once, and nobody there could stop it.",
         "h": "It is an animal and does not know what it is. It has never asked for it. It hurts nobody on purpose who leaves it alone, but what holds around it holds for everybody, and people come to harm by that. Nobody there could stop it. As soon as somebody does on purpose, before its eyes, what breaks it, all of that is over, and it is an animal like any other."}
SAYS = {False: " It understands people and speaks, seldom and briefly. {wants} {rules}", True: " It speaks better than most people, slowly, and likes to be asked. Whoever is honest with it and has manners may leave as they came, also with empty hands. {wants} {rules}"}
OVER = {"won": "{beast} is dead, or it leaves this ground for good, or it has made its peace: whichever it has come to by now, and you invent nothing else. Somebody from {town} has come to see it with their own eyes, and counts out {pay}",
        "lost": "{beast} keeps its ground. Somebody from {town} has waited for them and puts the purse away again"}
USES = "\nOne of the four turns to their own use what breaks {beast}: {breaks}"
TRACKED = "({name} has gone to read the trail of {beast} at the edge of {ground}. {how}{about} It takes {hours} hours, and it is {when}{came}"
CAME = (". What they have read by then is {part}: {says} Tell what lay there to be seen, one thing after another, and how it came together. They have not seen {beast} itself. Stop there.)",
        ", and the trail has told them nothing: it has rained into it, or something has gone over it, or it goes round in a circle and ends. Tell what they looked at, and what made them give up. Of what {beast} is or does you say nothing.)",
        ", and the trail has told them nothing, because somebody has been reading theirs. {beast}, {kind}, has come. Tell how they notice it, and how near it is by then. {wants} Nothing has happened yet: stop with {name}, who is \"you\", before they do anything.)")
WANTS = {"m": "{beast} wants to eat {name}.", "p": "{beast} wants {name} off its ground at once, and lets go of whoever backs away from it slowly.",
         "d": "{beast} wants to know from {name} who has sent them to spy on it, and lets go of whoever tells it the truth.",
         "h": "{beast} has come to look at {name}, as an animal does, and everything around it goes by its law. It lets go of whoever leaves."}
EASED = """Somebody in a story has gone to the ground of a creature that is much stronger than they are. You read what breaks it, what else is known of it, and what they do now.
BREAKS: they do what breaks it, or what matters in that.
SUITS: they give it what it wants, or they leave it alone, or they deal with it in the way that it lets people go for.
NO: anything else, such as coming too close, taking something, lying to it or going at it in another way.

""" + "\n\n".join(f"What breaks it: {breaks}\nWhat else is known: {known}\nWhat they do: {does}\nAnswer: {answer}" for breaks, known, does, answer in (
    ("It needs a long run. A ditch or a rock in front of you takes that from it.", "It eats no meat. It hurts whoever comes too close and lets go of whoever leaves.", "I put the big rock between us and wait", "BREAKS"),
    ("It needs a long run. A ditch or a rock in front of you takes that from it.", "It eats no meat. It hurts whoever comes too close and lets go of whoever leaves.", "I run at it with my spear", "NO"),
    ("It needs a long run. A ditch or a rock in front of you takes that from it.", "It eats no meat. It hurts whoever comes too close and lets go of whoever leaves.", "I walk backwards out of the meadow, one step at a time", "SUITS"),
    ("Carry warm bread to somebody who has gone hungry for its sake.", "It hurts nobody on purpose who leaves it alone.", "I wake the old herdsman whom it has eaten out of house and home, and put the loaf from my coat into his hands", "BREAKS"),
    ("Carry warm bread to somebody who has gone hungry for its sake.", "It hurts nobody on purpose who leaves it alone.", "I throw a stone at it", "NO"),
    ("Carry warm bread to somebody who has gone hungry for its sake.", "It hurts nobody on purpose who leaves it alone.", "I sit down by the fence and see what it does", "SUITS"),
    ("It hears nothing while it sings.", "It kills to eat, and it stops for nothing but fear, a full belly or something better.", "I creep past it to the chest", "NO"),
    ("It hears nothing while it sings.", "It kills to eat, and it stops for nothing but fear, a full belly or something better.", "I cut the goat loose and let it run", "SUITS"),
    ("It hears nothing while it sings.", "It speaks, and likes to be asked. Whoever is honest with it and has manners may leave as they came. It wants a boat broad enough to turn round in.", "I bow, and tell it that the ferryman has sent me and that I am afraid", "SUITS"),
    ("It hears nothing while it sings.", "It speaks, and likes to be asked. Whoever is honest with it and has manners may leave as they came. It wants a boat broad enough to turn round in.", "I tell it that a thousand soldiers stand behind the hill", "NO"),
    ("It hears nothing while it sings.", "It speaks, and likes to be asked. Whoever is honest with it and has manners may leave as they came. It wants a boat broad enough to turn round in.", "I offer it the salt barge, and show it with my steps how broad that is", "SUITS"),
    ("It hears nothing while it sings.", "It speaks, and likes to be asked. Whoever is honest with it and has manners may leave as they came. It wants a boat broad enough to turn round in.", "I wait for its song, and walk behind its back to the gate", "BREAKS"))) + "\n"



@lru_cache(maxsize=1)
def _book() -> dict[str, str]:
    """The chapters of beasts.md."""
    return {name: text for name, text in re.findall(r"^# ([^\n]+)\n(.*?)(?=^# |\Z)", Path(__file__).with_name("beasts.md").read_text(encoding="utf-8"), re.M | re.S)}


@lru_cache(maxsize=None)
def _lists(chapter: str) -> dict[str, list[str]]:
    return {key: re.findall(r"^- (.+)$", rows, re.M) for key, rows in re.findall(r"^## (.+)\n((?:- .+\n?)+)", _book()[chapter], re.M)}


@lru_cache(maxsize=None)
def _lines(chapter: str) -> list[str]:
    return re.findall(r"^- (.+)$", _book()[chapter], re.M)


@lru_cache(maxsize=None)
def _rows(chapter: str) -> dict[str, str]:
    return dict(line.split(" | ", 1) for line in _lines(chapter))


@lru_cache(maxsize=1)
def kinds() -> dict[str, dict]:
    """Every beast there is: what people call it, what country it needs, in which lands it is found, whether it eats meat, and what its kind does and is broken by."""
    row = lambda line: dict(zip(("key", "kind", "needs", "lands"), line.split(" | ")))
    out = {one["key"]: one | {"eats": eats, "does": does, "breaks": breaks} for eats, does, breaks, rows in re.findall(r"^## \w+ ([mp])\n(.+)\n(.+)\n((?:- .+\n?)+)", _book()["Kinds"], re.M) for one in map(row, re.findall(r"^- (.+)$", rows, re.M))}
    meat = lambda key: "p" if key in ("qilin", "heavenly_stag", "great_spirit_ox", "dragon_horse", "spirit_silkworm", "great_spirit_ape", "stone_monkey", "xuanwu") else "m"
    out |= {one["key"]: one | {"eats": meat(one["key"])} for one in map(row, _lines("Spirit Beasts"))}
    return out | {(cells := line.split(" | "))[0]: dict(zip(("key", "kind", "needs", "lands", "does"), cells)) | {"eats": "d"} for line in _lines("Dragons")}


@lru_cache(maxsize=256)
def _sheet(built: str) -> dict:
    return beast.build(**json.loads(built))


def sheet(build: dict) -> dict:
    """Everything that it can do (creatures/beast.py)."""
    return _sheet(json.dumps(build, sort_keys=True))


# When one comes

def _size(key: str) -> int:
    return WEIGHS[beast.ANIMALS[key]["cr"]]


def _living(land: str, country: str, among: dict) -> list[str]:
    """Whatever of these is at home in such country there."""
    return [key for key, kind in kinds().items() if key in among and country in kind["needs"].split() and (kind["lands"] == "all" or land in kind["lands"].split())]


@lru_cache(maxsize=None)
def _grounds(land: str) -> list[str]:
    """The country in this land where animals live that a town would speak of: there is no sea in the desert."""
    return [country for country in FINDS if any(Fraction(beast.ANIMALS[key]["cr"]) >= Fraction(1, 4) for key in _living(land, country, beast.ANIMALS))]


def _own(animal: str) -> dict:
    """What its core has made of it, thrown once and then kept."""
    core = beast.build(animal, seed=mortal.chance.randrange(10 ** 6))["imprint"]
    return {"row": core["row"], "column": core["column"]}


def _thrown(land: str, country: str) -> tuple[dict, int]:
    """What has come: what ``beast.build`` needs to make it, and how strong it is. The stronger, the rarer."""
    dice = mortal.chance
    whole = _living(land, country, beast.SPIRITS)
    if whole and dice.random() < SPIRIT:
        key = dice.choice(whole)
        return {"animal": key}, dice.randint(*BORN[beast.SPIRITS[key]["pb"]])
    plain = dice.random() < PLAIN / (1 - SPIRIT)
    every = [key for key in _living(land, country, beast.ANIMALS) if not plain or Fraction(beast.ANIMALS[key]["cr"]) >= Fraction(1, 4)]
    key = dice.choices(every, [1 / _size(key) for key in every])[0]
    build, level = {"animal": key}, _size(key) + (not plain)
    if plain:
        build["core"] = "base"
    else:
        build |= _own(key)
        if dice.random() < PRACTISES:
            build |= {"cl": atlas.deep(20), "dao": dice.choice(beast.choices_for(key))}
            level = max(level, build["cl"])
    if dice.random() < MADE and not build.get("cl"):
        build["template"] = dice.choice(list(beast.TEMPLATES))
        level += 1 + beast.TEMPLATES[build["template"]]["hd"] // 4  # what its many hit points are worth, measured in fights against people
    return build, level


def _woken(land: str, country: str) -> tuple[dict, int]:
    """Which great one has come: an animal in which an Aspect has become flesh, or a dragon, and of those the oldest are rare. The youngest of them is as strong as somebody at the twentieth level, and nobody is as strong as a grown one."""
    dice, dragons = mortal.chance, _living(land, country, beast.DRAGONS)
    if not dragons or dice.random() < 1 / 2:
        return {"animal": dice.choice([key for key in _living(land, country, beast.ANIMALS) if not swims(key)]), "core": "base", "divine": dice.choice([*beast.ASPECTS])}, DIVINE
    key, cl = dice.choice(dragons), min(dice.randint(1, 40), dice.randint(1, 40))
    return {"animal": key, "cl": cl, "dao": dice.choice(beast.choices_for(key))} | ({"adult": True} if cl > GROWN else {}), min(40, 20 + cl * 3 // 4)


def great(one: dict) -> bool:
    return one["build"]["animal"] in beast.DRAGONS or "divine" in one["build"]


def kind(key):
    """Cave fauna also include bodies that never roam the roads."""
    return kinds().get(key) or {"kind": beast.ANIMALS[key]["name"], "eats": "p"}


def _called(world, build: dict, ground: str, trait: str = "") -> str:
    """What people call it: after what it does, or after its ground."""
    is_, taken = sheet(build), {row["name"] for row in world.rows("SELECT name FROM thing WHERE kind='person'")}
    from_ = [("Imprints", is_["imprint"]["row"])] if "imprint" in is_ else []
    from_ += [("Practices", is_["cultivation"]["dao"]["id"])] if "cultivation" in is_ else []
    from_ += [("Makes", build["template"])] if "template" in build else []
    from_ += [("Dragon Names", build["animal"])] if build["animal"] in beast.DRAGONS else []
    names = [name for name in ([is_["divine"]["title"]] if "divine" in is_ else [name for chapter, key in from_ for name in _lists(chapter)[key]]) if name not in taken]
    noun = re.split(r",| that | with | as | which | on | who | in | without | like ", re.sub("^an? ", "", kind(build["animal"])["kind"]))[0]
    if names:
        return mortal.chance.choice(names)
    if trait and (name := f"The {trait} {noun.title()}") not in taken:
        return name
    return f"The {noun.title()} of {atlas_the(ground)}"


def atlas_the(name: str) -> str:
    """A name with an article of its own, in the middle of a sentence."""
    return re.sub(r"^The (?=[A-Z])", "the ", name)


def _said(words: str, **names) -> str:
    """With the names in it, and their articles as they are in the middle of a sentence."""
    return re.sub(r"(?<=[a-z,;:] )The (?=[A-Z])", "the ", words.format(**names))


def _doings(build: dict) -> tuple[str, str, str]:
    """What it does, with the rules of that for the game master and without them, and what breaks it."""
    is_, kind = sheet(build), kinds()[build["animal"]]
    does, by = [(is_["body"].get("sign") or kind["does"], "")], []
    if practised := is_.get("cultivation", {}).get("dao"):
        does.append((f"{practised['practice']} {practised['sign']}", f"{practised['name']}: {practised['rule']}"))
        by.append(practised["id"])
    if printed := is_.get("imprint"):
        does.append((_rows("Shows")[printed["row"]], f"{printed['name']}: {printed['rule']}"))
        by.append(f"{printed['row']} {printed['column']}")
    if made := beast.TEMPLATES.get(build.get("template")):
        does.append((made["cue"], f"{made['trait']}: {is_['template']['rule']}"))
        by.append(build["template"])
    breaks = [_rows("Breaks")[each] for each in by] + [kind.get("breaks") or _rows("Breaks")[build["animal"]]]
    if holy := is_.get("divine"):
        does, breaks = [(holy["sign"], f"What holds for everybody within a mile of it: {holy['law']} What it can do once: {holy['miracle']}")], [holy["opening"]]
    return " ".join(words + f" ({rule})" * bool(rule) for words, rule in does), " ".join(words for words, _ in does), " ".join(breaks)


def _talk(build: dict) -> list[str]:
    """What is told of this one and of no other."""
    is_ = sheet(build)
    own = [is_.get("deed"), is_.get("cultivation", {}).get("dao", {}).get("rumor"), "template" in build and beast.TEMPLATES[build["template"]]["sign"], is_.get("divine", {}).get("sign"), is_["body"].get("sign")]
    if build["animal"] in beast.DRAGONS:
        deeds = _lists("Dragon Deeds")[build["animal"]]
        own += mortal.chance.sample(deeds, len(deeds))
    return list(filter(None, own))


def _place(world, name: str, region: str) -> int:
    found = world.things("kind='place' AND region=? AND name=?", region, name)
    return found[0]["id"] if found else world.add("place", name, region=region)


def _days(span: tuple[int, int], old: bool) -> int:
    return mortal.chance.randint(*span) * (AGES if old else 1)


def _comes(world, land: dict, day: int, old: bool = False, wild: dict | None = None) -> dict | None:
    """One finds itself a ground outside some town, as often the home town as any other, and people begin to talk."""
    dice, key, sheet_ = mortal.chance, land["key"], land["map"]
    cities = atlas.read(key, "cities")
    if wild:
        town, at, country = wild["town"], wild["at"], wild["country"]
        low, high = LEVELS[wild["bad"] - 1]
        build, level = _thrown(key, country)
        if not low <= level <= high:
            animal = dice.choice([name for name in _living(key, country, beast.ANIMALS) if _size(name) <= high])
            level = dice.randint(max(_size(animal), low), high)
            build = {"animal": animal, "cl": level, "dao": dice.choice(beast.choices_for(animal))} | _own(animal)
    else:
        if dice.random() < 1 / 2:
            town, at, page = sheet_["town"], sheet_["home"], " ".join(one["about"] for one in world.things("kind='place' AND id=?", world.named(land["start"], "place")["place"]))
        else:
            town = dice.choice(list(cities))
            at, page = cities[town]["at"], f"{cities[town]['by']} {cities[town]['about']}"
        near = [each for each in _grounds(key) if re.search(rf"\b({FINDS[each]})\b", page.lower())]
        country = dice.choice(near if near and dice.random() < .6 else LANDS[key])
        build, level = _woken(key, country) if old else _thrown(key, country)
    kind, dragon = kinds()[build["animal"]], build["animal"] in beast.DRAGONS
    free = [line.split(" | ") for line in (_lists("Dragon Grounds")[build["animal"]] if dragon else _lists("Grounds")[country]) if line.partition(" | ")[0] not in world.setting("beasts", {})]
    if free:
        title, about = dice.choice(free)
    elif wild:
        title, about = f"The Den at {wild['title']} {day}", wild["about"]
    else:
        return
    trait, look = "", kind["kind"]
    if "adult" in build:
        look += ", grown to its full length"
    elif build["animal"] not in beast.SPIRITS and not build["animal"].startswith("swarm"):
        trait, detail = dice.choice(_lines("Odd")).split(" | ")
        look += ", " + detail
    name = _called(world, build, title, trait)
    (does, shows, breaks), eats = _doings(build), "h" if "divine" in build else kind["eats"]
    speaks, says = dragon or build["animal"] in beast.SPIRITS or build.get("cl", 0) >= SPEAKS, _lines("Dragon Speaks" if dragon else "Speaks")
    wants = SAYS[dragon].format(wants=world.fresh.unheard(says) or dice.choice(says), rules=" ".join(f"{start} {dice.choice(ends)}." for start, ends in dice.sample(spirits.rules(), 2))) if speaks else " It does not speak."
    site = {"title": title, "about": about, "by": WAYS[country], "town": town, "at": at if wild else atlas.beside(key, atlas.stands(at, world.now), dice, OUTSIDE, country == "sea")}
    one = _settle(world, land, site, name, build, level, look, eats, does, shows, breaks, wants)
    one.update(until=day + _days(STAYS, old), stirs=day, told=_talk(build))
    if wild:
        one["ground"] = wild["title"]
    world.set("beasts", world.setting("beasts", {}) | {title: one})
    return one


def _settle(world, land, site, name, build, level, look, eats, does, shows, breaks, wants):
    key, title, town = land["key"], site["title"], site["town"]
    place = roads.kept(world, key, title, site["about"], f"{name} | {look[0].upper()}{look[1:]} | {does}{wants} What breaks it: {breaks}", {"level": level, "beast": build, "eats": eats})
    world.change(place["data"]["keeper"], place=None, about=_said(LIVES, look=f"{look[0].upper()}{look[1:]}", ground=title, town=town))
    return site | {"land": key, "place": title, "level": level, "hours": 12, "danger": 3, "who": "",
                   "beast": place["data"]["keeper"], "build": build, "name": name, "kind": kinds()[build["animal"]]["kind"], "look": look, "eats": eats, "does": does, "shows": shows, "breaks": breaks, "speaks": wants,
                   "at_town": _place(world, town, key) if town != land["map"]["town"] else world.named(land["start"], "place")["place"], "deeds": 0, "read": {}}


def ranges(world, land):
    """A named beast keeps its ground even when its story has ended."""
    from . import wilds
    region, all_ = land["key"], world.setting("beasts", {})
    for key, row in beast.GREAT.items():
        if row["land"] != region and not (region == "jambudvipa" and row["land"] == "west"):
            continue
        ground, title, sign, tale = _rows("Ranges")[key].split(" | ")
        wild = wilds.every(region)[ground]
        site = {"title": title, "ground": ground, "about": sign, "by": wild["by"], "town": wild["town"], "at": atlas.beside(region, wild["at"], Random(key), (5, 35))}
        build = beast.great_build(key)
        kind = kinds()[build["animal"]]
        all_[title] = _settle(world, land, site, row["name"], build, 20, kind["kind"], kind["eats"], sign, wild["about"], tale, "")
    world.set("beasts", all_)


# What it does while nobody looks

def every(world, region: str) -> dict[str, dict]:
    return {title: one for title, one in world.setting("beasts", {}).items() if one["land"] == region}


def _marked(world, title: str, **more) -> None:
    now = world.setting("beasts")
    world.set("beasts", now | {title: now[title] | more})


def _pay(one: dict) -> int:
    """What the town gives for being rid of it."""
    return one["level"] * (PAYS + MORE * min(MOST, one["deeds"]))


def _happens(world, one: dict, words: str, day: int, about=(), reach: str = "region", **names) -> None:
    world.happened(_said(words, **{"beast": one["name"], "town": one["town"], "ground": one["title"], "kind": one["kind"], **names}), place=one["at_town"], region=one["land"], reach=reach, about=(one["beast"], *about), at=day * DAY)


def _goes(world, one: dict, state: str = "gone") -> None:
    if not dead(world, one):
        world.change(one["beast"], "Has left its ground" if state == "gone" else "Killed", state=state, place=None)
        world.bodies.end(world.thing(one["beast"]))


def _frees(world, one: dict, place: dict, day: int) -> None:
    """Its ground is there for another one."""
    if great(one):
        world.set(f"great {one['land']}", day + _days(NEXT, True))
    world.set("beasts", {title: each for title, each in world.setting("beasts").items() if title != one["title"]})
    world.change(place["id"], data={key: value for key, value in place["data"].items() if key != "keeper"})


def goes_on(world, land: dict, day: int, able) -> None:
    """One day of all of them. ``able()``: whoever of the people of the land might go after one."""
    key = f"beasts {land['key']}"
    due, old = world.setting(key), [great(one) for one in every(world, land["key"]).values() if "great" not in one["build"]]
    if due is None or day >= due:
        for _ in range(2 * land["beasts"] // 3 if due is None else old.count(False) < land["beasts"]):
            _comes(world, land, day)
        world.set(key, day + mortal.chance.randint(*NEXT))
    if not any(old) and day >= world.setting(f"great {land['key']}", 0):
        _comes(world, land, day, True)
    busy, there = roads.taken(world), {world.town(who["place"]) for who in world.things("kind='player' AND state=''")}
    for title, one in every(world, land["key"]).items():
        place = world.things("kind='place' AND region=? AND name=?", land["key"], title)[0]
        at = world.thing(one["beast"])["place"]
        if title in busy or place["id"] in there or at and world.town(at) in there:  # it still faces somebody
            continue
        if at:  # it had come to look at somebody who has left since
            world.change(one["beast"], place=None)
        if "great" in one["build"]:
            continue
        if dead(world, one) or "friend" in one and day >= one["until"]:
            _goes(world, one)
            _frees(world, one, place, day)
        elif "friend" in one:
            continue
        elif day >= one["until"]:
            _ends(world, one, day, able())
        elif day >= one["stirs"]:
            _stirs(world, one, day)


def _stirs(world, one: dict, day: int) -> None:
    """It has done something again. First what only this one does, and then whatever such a beast does."""
    own, past = one["told"], world.setting("beasts done", [])
    fits = "w" if swims(one["build"]["animal"]) else one["eats"]
    fit = [line for line in _lines("Done") if line.startswith(f"[{fits}]") or fits != "w" and not line.startswith("[")]
    if own:
        deed, own = own[0], own[1:]
    else:
        deed = mortal.chance.choice([line for line in fit if line not in past] or fit)
        world.set("beasts done", [*past, deed][-30:])
    one = one | {"deeds": one["deeds"] + 1}
    _happens(world, one, (AGAIN if one["deeds"] > 1 else SPOKEN) + PRICE, day, reach="town" if one["deeds"] > 1 else "region", deed=re.sub(r"^\[\w\] ", "", deed), pay=mortal.coins(_pay(one) * mortal.COINS["GT"]))
    _marked(world, one["title"], told=own, deeds=one["deeds"], stirs=day + _days(STIRS, great(one)), last=re.sub(r"^\[\w\] ", "", deed))


def _ends(world, one: dict, day: int, able: list[dict]) -> None:
    """Its time there is up: it moves on, or somebody of the land goes after it, and one of the two stays there."""
    who = mortal.chance.choice(able) if able else None
    if who and mortal.chance.random() < 1 / (2 + max(0, one["level"] - mind.level(who))):  # the stronger it is, the fewer try it
        _marked(world, one["title"], until=day + _days(STAYS, great(one)))
        return afar.begins(world, "hunt", mortal.region(one["land"]), _place(world, one["title"], one["land"]), [[[who], [world.thing(one["beast"])]]], day * DAY + 12 * HOUR, title=one["title"])
    _happens(world, one, MOVED, day)
    _goes(world, one)


def hunted(world, land: dict, now: dict, fights: list[dict]) -> None:
    """Somebody of the land has gone after it, and one of the two stays there, or neither."""
    one, who, day, [fought] = every(world, land["key"])[now["title"]], world.thing(now["rings"][0][0][0]), now["at"] // DAY, fights
    if fought["won"] == 0:
        lot = _lot(one)
        treasures.lay(world, lot, who["id"], one["land"])
        _happens(world, one, TAKEN, day, (who["id"],), who=who["name"], lot=treasures.the(lot["name"]))
        return _goes(world, one, "dead")
    _marked(world, one["title"], deeds=one["deeds"] + 2)
    if fought["won"] is None:
        return _happens(world, one, NEITHER, day, (who["id"],), who=who["name"])
    for item in world.things("kind='item' AND holder=? AND state=''", who["id"]):
        world.change(item["id"], f"{who['name']} died with it", holder=now["place"])
    world.change(who["id"], f"Went after {one['name']} and never came back", state="dead", place=now["place"])
    world.bodies.end(who)
    _happens(world, one, ENDED, day, (who["id"],), who=who["name"])


# Whoever has heard of it

def _local(scene, one: dict) -> bool:
    """Do the people here live beside the ground of this great beast?"""
    seat = atlas.called(scene.land["house"], one["town"]).get("at", scene.land["map"]["home"])
    return "great" in one["build"] and (atlas.where(scene).get("title") == one["title"] or atlas.way(scene.land["key"], seat, atlas.spot(scene)) < 3)


def known(scene) -> dict[str, dict]:
    """Those that this character has heard of, or has come upon."""
    world, one, here = scene.world, scene.actor, every(scene.world, scene.land["key"])
    if not here:
        return {}
    heard = {row["thing"] for row in world.rows("SELECT thing FROM knows WHERE who=?1 UNION SELECT thing FROM part JOIN heard ON heard.event=part.event WHERE who=?1", one["id"])}
    heard.update(each["beast"] for each in here.values() if "great" in each["build"] and each["town"] in one["data"].get("been", ()) or _local(scene, each))
    return {title: each for title, each in here.items() if (each["beast"] in heard or str(one["id"]) in each["read"] or title == scene.place["name"]) and not dead(world, each)}


def ways(scene) -> dict[str, dict]:
    """Every ground that they can go into, as an errand (standing.take). Nobody else is there."""
    busy = roads.taken(scene.world)
    return {title: one | {"wrongs": _lines("Dragon Wrongs" if one["eats"] == "d" else "Wrong"), "names": {"beast": one["name"], "town": one["town"]}} for title, one in known(scene).items() if title not in busy and "friend" not in one}


def _read(one: dict, who: dict) -> int:
    """How much of its trail somebody has read."""
    return one["read"].get(str(who["id"]), 0)


def _says(one: dict, part: int) -> str:
    if "great" in one["build"] and part == 2:
        return "The tracks turn back on themselves here. You find the spot where it loses sight of its own trail."
    return (f"{one['look'][0].upper()}{one['look'][1:]}, as strong as somebody at {mortal.rung(one['level'])}.", one["shows"], one["breaks"])[part]


def _trail(one: dict, who: dict) -> dict:
    """What it takes to read on in it."""
    return {"skill": max(READS, key=lambda each: mortal.able(who, each)[2]), "dc": 10 + (min(HIDES, one["level"]) + 1) // 2, "hours": WATCH, "next": PARTS[_read(one, who)]}


def notices(scene, one: dict) -> str:
    """It comes itself. There is no time to talk it over."""
    wants = _said(WANTS[one["eats"]], name=scene.actor["name"], beast=one["name"], kind=one["kind"], ground=one["title"])
    scene.world.change(one["beast"], place=scene.place["id"])
    scene.party["data"]["threat"] = {"who": one["beast"], "with": [], "now": True, "wants": wants}
    return wants


def reads(scene, marks, one: dict, many: int) -> str:
    says = _says(one, many)
    _marked(scene.world, one["title"], read=one["read"] | {str(each): max(many + 1, one["read"].get(str(each), 0)) for each in scene.ids})
    marks.append({"type": "done", "text": f"{one['name']}, {PARTS[many]}: {says}"})
    return says


def track(scene, marks: list[dict], chosen: str) -> tuple[dict | None, str]:
    """They go to the edge of its ground, if they are not there, and read what it has left behind."""
    title, foot = atlas.how(chosen.rpartition(": ")[2])
    who, world = scene.actor, scene.world
    if not (one := ways(scene).get(title)) or (many := _read(one, who)) == len(PARTS):
        return None, ""
    how, asked = "", _trail(one, who)
    if atlas.away(scene, one):
        far, by, went = atlas.sets_out(scene, marks, one, foot)
        scene.passes(world.now + far * DAY)
        how = f"It is {atlas.label(far)} away, {by}. {went} "
    scene.on_go(marks, title)
    world.set("clock", world.now + asked["hours"] * HOUR)
    roll = mortal.staked(mortal.check(who, asked["skill"], asked["dc"]), f"to read from its trail {asked['next']}")
    names, came = {"name": who["name"], "beast": one["name"], "ground": title, "kind": one["kind"]}, 1
    if roll["passed"]:
        came = 0
        names |= {"part": asked["next"], "says": reads(scene, marks, one, many)}
    elif asked["dc"] - roll["total"] >= NOTICED:
        came = 2
        names["wants"] = notices(scene, one)
    return roll, _said(TRACKED, **names, how=how, about=one["about"], hours=asked["hours"], when=clock_label(world.now), came=_said(CAME[came], **names))


def meant(scene, words: str) -> dict[str, tuple[str, str, str]]:
    """What the player's own words may be after: its ground, or its trail (standing.meant)."""
    out, here = {}, scene.place["name"]
    for title, one in ways(scene).items():
        far, walks = f", {atlas.long(atlas.away(scene, one), scene.land["key"])}" * (title != here), atlas.walks(words, scene.land["key"]) * (title != here)
        if _read(one, scene.actor) < len(PARTS):
            out[f"Read the trail of {one['name']}: {title}{walks}"] = ("track", f"{title} {one['name']} trail tracks track spoor signs footprints", f"at the edge of its ground, to find out {_trail(one, scene.actor)['next']}{far}")
        out[title + walks] = ("errand", f"{title} {one['name']} {one['kind']} hunt beast ground" * (title != here), f"to go in after {one['name']}, {one['kind']}{far}")
    return out


# When somebody goes in after it

def keeps(scene, one: dict, keeper: dict) -> str:
    """What the game master has to know of whoever lives there."""
    if keeper["state"]:
        return _said(DEAD, beast=one["name"])
    if _stilled(one, keeper):
        return _said(STILL, beast=one["name"], about=one["look"], mercy=MERCY[keeper["data"]["eats"]])
    if "great" in one["build"]:
        return f"{one['name']} holds this ground. {one['look'].capitalize()}. {one['does']} {MERCY[one['eats']]} Only a local who is asked would know this: {one['breaks']}"
    return _said(KEEPS, beast=one["name"], name=scene.actor["name"], mercy=MERCY[one["eats"]], **{key: one[key] for key in ("does", "breaks", "speaks")}, about=one["look"])


def ends(one: dict) -> dict:
    """How it is told, if they have come through, and if not."""
    return {how: _said(words, beast=one["name"], town=one["town"], pay=mortal.coins(_pay(one) * mortal.COINS["GT"])) for how, words in OVER.items()}


def swims(key: str) -> bool:
    """Whether it can do nothing on land."""
    speed = (beast.ANIMALS | beast.SPIRITS | beast.DRAGONS)[key]["speed"]
    return int(speed.split()[0]) <= 10 and "Swim" in speed and "Fly" not in speed


def vast(key: str) -> bool:
    """Whether it could not turn round in a river."""
    return (beast.ANIMALS | beast.SPIRITS | beast.DRAGONS)[key]["size"] in ("Huge", "Gargantuan")


def dead(world, one: dict) -> bool:
    return bool(world.thing(one["beast"])["state"])


def beaten(world, one: dict, since: int) -> bool:
    """Whether somebody has got the better of it since then. Let go, it is on its feet again after a day, and the hunt has succeeded all the same."""
    keeper = world.thing(one["beast"])
    return dead(world, one) or _stilled(one, keeper) or keeper["data"].get("lies", 0) > since


def unawares(scene, foes: list[dict]) -> list[dict]:
    """Those of them whose whole trail this character has read. They come at such a one from where it does not look."""
    return [each for each in foes if "beast" in each["data"] and _read(on(scene, each), scene.actor) == len(PARTS)]


def _after(scene) -> dict | None:
    """The errand on which they have gone in after a beast, whoever of them it was given to."""
    return on if scene.leads and "beast" in (on := scene.leads["data"]["errand"])["is"] else None


def _stilled(one: dict, keeper: dict) -> bool:
    return "divine" in one["build"] and "divine" not in keeper["data"]["beast"]


def eased(scene, does: str, ask) -> str:
    """Whether they do what breaks it (BREAKS), or what it lets people go for (SUITS). Then it counts how hard that is to do, and not how strong the beast is."""
    if not (on := _after(scene)):
        return "NO"
    one = on["is"]
    return "SUITS" if _stilled(one, scene.world.thing(one["beast"])) else ask(EASED, f"What breaks it: {one['breaks']}\nWhat else is known: {MERCY[one['eats']]}{one['speaks']}\nWhat they do: {does}\nAnswer:", 'root ::= "BREAKS" | "SUITS" | "NO"')


def broken(scene) -> dict:
    """What comes of it if they have. What had become flesh in an animal goes out of it."""
    one = _after(scene)["is"]
    return {"stills": one["beast"], "text": _said(STILLED, beast=one["name"], look=one["look"])} if "divine" in scene.world.thing(one["beast"])["data"]["beast"] else {"text": ""}


def stills(world, who: int) -> None:
    keeper = world.thing(who)
    animal = keeper["data"]["beast"]["animal"]
    world.change(who, data={key: value for key, value in keeper["data"].items() if key != "project"} | {"beast": {"animal": animal, "core": "base"}, "level": _size(animal), "eats": kinds()[animal]["eats"]})


def offers(scene) -> str:
    """One of the four choices, for whoever has read so far."""
    on = _after(scene)
    return _said(USES, beast=on["is"]["name"], breaks=on["is"]["breaks"]) if on and "great" not in on["is"]["build"] and on["part"] > 1 and _read(on["is"], scene.actor) == len(PARTS) else ""


def on(scene, found: dict) -> dict:
    """The record of this one."""
    if "patrol" in found["data"]:
        return {"read": {}, "look": found["about"]}
    return next(one for one in scene.world.setting("beasts").values() if one["beast"] == found["id"])


def over(scene, one: dict) -> int:
    """The town is rid of it, one way or another. Returns what the people there give for it, in GT."""
    world, who = scene.world, scene.actor
    one = world.setting("beasts")[one["title"]]
    kept = not dead(world, one) and world.bond(one["beast"], who["id"]) >= FRIEND
    _happens(world, one, PEACE if kept else RID, world.now // DAY, scene.ids, who=who["name"])
    if kept or "great" in one["build"] and not dead(world, one):
        _marked(world, one["title"], friend=who["name"])
    else:
        _goes(world, one)
    return _pay(one)


def _lot(one: dict, clean: bool = False) -> dict:
    """What there is to be had from a dead one: its Core, or what any animal leaves."""
    core = _cored(one)
    _, _, grade, worth = _grade(one)
    name = f"{'Clean ' * clean}{'Core' if core else 'Hide and Teeth'} of {atlas_the(one['name'])}"
    text = (f"{grade}. It is warm, and it beats when one holds it for long enough. Whoever makes a technique of their own pays with it instead of coin." if core else "Tanners, bone carvers and physicians take it.") + " Without a flaw." * clean
    return treasures.made({"kind": "lot", "name": name, "text": text, "value_gt": worth * (1.25 if clean else 1), "core": core})


def _cored(one: dict) -> bool:
    return "core" not in one["build"] or "divine" in one["build"] or "great" in one["build"]


def _grade(one: dict) -> tuple:
    return [row for row in LOTS if row[0] <= one["level"]][-1] if _cored(one) else LOTS[0]


def falls(scene, marks: list[dict], found: dict) -> None:
    """It is dead, and they stand over it. Whoever of them knows most of it takes out what it is worth."""
    one = {"name": found["name"], "level": found["data"]["level"], "build": found["data"]["beast"]}
    who = max(scene.living, key=lambda each: max(mortal.able(each, skill)[2] for skill in ("Survival", "Nature")))
    skill = max(("Survival", "Nature"), key=lambda each: mortal.able(who, each)[2])
    dc = _grade(one)[1]
    roll = mortal.check(who, skill, dc)
    if not roll["passed"]:
        return marks.append({"type": "gone", "text": f"{who['name']} cuts it open and spoils what it was worth ({skill} {roll['total']} against {dc})"})
    lot = _lot(one, roll["total"] - dc >= CLEAN)
    scene.hand(marks, scene.world.thing(treasures.lay(scene.world, lot, scene.place["id"], scene.party["region"])), who)


# What is shown

def page(scene) -> str:
    """For the game master."""
    if scene.leads or scene.stays or not (every_ := ways(scene)):
        return ""
    name, here = scene.actor["name"], every_.pop(atlas.where(scene).get("title"), None)
    has = lambda one: " ".join(_says(one, part) for part in range(_read(one, scene.actor)))
    near = sorted(every_.values(), key=lambda one: atlas.away(scene, one))[:4]
    tells = [f"{one['title']} ({atlas.long(atlas.away(scene, one), scene.land["key"])}), where {one['name']} is, {one['kind']}, for which the people of {one['town']} pay {mortal.coins(_pay(one) * mortal.COINS['GT'])}" for one in near]
    local = [f"If asked about {one['name']}, {one['kind']}, let somebody from {one['town']} tell this in their own words. {one['breaks']}" for one in (*every_.values(), *([here] if here else [])) if _local(scene, one)]
    return "\n".join([*local, *([_said(KNOWN, name=name, all="; ".join(tells))] if tells else []),
                      *([_said(EDGE, name=name, ground=here["title"], beast=here["name"], read=f"{name} has read this from its trail: {has(here)}" if has(here) else f"What it is {name} does not know, beyond that people call it {here['kind']}.")] if here else [])])


def view(scene) -> list[dict]:
    """For the map, beside the far places (roads.view)."""
    out, who = [], scene.actor
    for one in ways(scene).values():
        many = _read(one, who)
        out.append({key: one[key] for key in ("title", "about", "by", "at")} | atlas.told(scene, one, 2) | {"beast": {"name": one["name"], "kind": one["kind"], "town": one["town"], "pay": mortal.coins(_pay(one) * mortal.COINS["GT"]), "last": one.get("last", ""), "read": [_says(one, part) for part in range(many)]},
                   **({"trail": _trail(one, who)} if many < len(PARTS) else {}), **({"level": one["level"], "rung": mortal.rung(one["level"]), "hard": roads.hard(one["level"], who), "harm": roads.harm(one["level"], who)} if many else {"level": "?"})})
    return out
