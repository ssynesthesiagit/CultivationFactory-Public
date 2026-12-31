"""A Dao is what somebody finds out about themselves. The game keeps only what they did when it counted, and in which of eight ways, one for each trigram.

The ways are never named to the player. Whoever keeps to their own comes to rest and is ready one day to say what they have understood; whoever
goes against it is at odds with themselves, and that shows in the body, in the night and before the next level. The words are the player's own.
An Aspect from the Bible gives a Dao its truth and its shadow.
"""
from __future__ import annotations

from functools import lru_cache
import random
import re

from path_keys import ASPECTS as ACCESS, PATHS as PATH_TABLE
from combat import aspect_versions, table_method
from factory_authoring import aspect_dao
from . import arts, mortal, signs

BIBLE = mortal.APP / "authority" / "bible"
ASPECTS = BIBLE / "02_aspects_of_the_dao"
PATHS = {row["name"]: row["points"] for row in PATH_TABLE.values()}  # and what fills a body on each of them


def walks(person: dict) -> str:
    """A path for somebody new, by how many of a hundred cultivators in their land walk it."""
    share = mortal.region(person["region"])["walks"]
    return mortal.chance.choices(list(share), share.values())[0]


WAYS = {  # how somebody answers when it counts, by the trigram that this is the nature of
    "LEAD": ((1, 1, 1), "takes it in hand, decides it for everybody there and answers for it"),
    "GIVE": ((1, 1, 0), "opens up to the others, with something shared, a joke, the truth about themselves or a bargain that leaves both glad"),
    "SHOW": ((1, 0, 1), "brings what is hidden to light, before those who ought to see it"),
    "RUSH": ((1, 0, 0), "strikes, grabs or runs at once, before anybody is ready for it"),
    "BEND": ((0, 1, 1), "goes round it, with a quiet word, a small lie or patience, and gets there by the side door"),
    "DARE": ((0, 1, 0), "goes into the danger itself, with their own skin or something dear to them at stake"),
    "HOLD": ((0, 0, 1), "stays where they stand and gives nothing up, with a refusal, a shut door or somebody guarded"),
    "BEAR": ((0, 0, 0), "takes it on their own shoulders, the work, the loss or the blame")}
OF = {lines: way for way, (lines, _) in WAYS.items()}
ACROSS = {way: OF[tuple(1 - line for line in lines)] for way, (lines, _) in WAYS.items()}  # what is as far from each of them as can be
FADES, PLAIN, AHEAD = .9, 1.8, .5  # an old deed counts for less with each new one; how much makes a nature plain, and how far it stands before the next
KEPT = 12  # deeds that are remembered in the player's own words
RIPE = 4  # how much coming to rest it takes to understand something, and 2 more each time
NEAR = 2.5  # so many times as often as elsewhere, and a theme belongs to an Aspect
FOLLOWS = 1 / 3  # so many of the people with qi walk a version of their Way
ASTRAY = 3  # so much at odds with themselves, and their qi may go the wrong way in the night

CHOICES = """
{ways}. These words are for you alone: write the deed itself, as plain and concrete as what stands before the character, and never name its way."""
AWAY = """
AWAY leaves this scene. Say where {name} goes and what for. Destination and reason: {work}."""
FLEES = """
AWAY gets {name} clear of whoever is at them here: which way they run, and how."""

ANSWERED = "What goes on: {before}\nWhat they do: {does}\nAnswer:"
JUDGE = """You read what somebody does at a moment that counts, and say in which of these ways they do it. Go by the deed, not by how it is put.
""" + "\n".join(f"{way}: {means}" for way, (_, means) in WAYS.items()) + """
NONE: it settles nothing, or it only asks something.

""" + "\n\n".join(f"{ANSWERED.format(before=before, does=does)} {way}" for before, does, way in (
    ("The clerk lays the list before you. One name on it is wrong, and he knows it.", "I read the wrong name out loud so that the whole hall hears it", "SHOW"),
    ("The clerk lays the list before you. One name on it is wrong, and he knows it.", "I sign it and say that the mistake was mine", "BEAR"),
    ("The clerk lays the list before you. One name on it is wrong, and he knows it.", "I ask him quietly what it would cost to lose this page", "BEND"),
    ("Two brothers pull at one rope, and the boat is drifting off.", "I shout at both of them to let go and tell each what to do", "LEAD"),
    ("Two brothers pull at one rope, and the boat is drifting off.", "I jump after the boat", "RUSH"),
    ("Two brothers pull at one rope, and the boat is drifting off.", "Which of them is the older?", "NONE"),
    ("\"Give me the girl,\" says the man at the gate, \"and the rest of you can go.\"", "I tell him no", "HOLD"),
    ("\"Give me the girl,\" says the man at the gate, \"and the rest of you can go.\"", "I offer to go with him in her place", "DARE"),
    ("The widow has cooked for nine, and nobody has come.", "I sit down, eat for three and tell her about my own mother", "GIVE"),
    ("The widow has cooked for nine, and nobody has come.", "I carry the pots to the neighbours for her and wash up until midnight", "BEAR")))
SHAPE = "root ::= " + " | ".join(f'"{way}"' for way in (*WAYS, "NONE"))

WITH = " The hour is with {name} in this, which only you know: one small thing falls their way by itself that they had no right to count on, and nobody remarks on it."
TRUE = " What {name} does here is what they have been all along, which only you know: in one short sentence something in the body comes to rest over it, and you do not say why."
AGAINST = " What {name} does here goes against everything they have been until now, which only you know: in one short sentence something in the body balks at it, a hand, the breath or the qi, and you do not say why."
ODDS = ("", "sleeps badly", "has a hand now and then that is slow to do what it is told", "has qi that catches at the breastbone", "hears their own steps a moment late")  # by how much somebody is at odds with themselves

CLAIM = "What they did when it counted:\n{deeds}\nWhat they say they have understood: {words}\nAnswer:"
BEARS, RUSHES = "- I tell the elder that it was my lamp\n- I pay for the boy's bowl and go without\n- I carry the drowned man up myself\n- I ask the ferryman for my change", \
    "- I open the letter before she can stop me\n- I run at the one with the axe\n- I sell the horse and say it ran off\n- I jump"
HOLDS = """You are old and exact, and you take no side. Somebody says what they have understood about themselves, and you hold it against what they did when it counted.
CARRIED: most of the deeds bear it out, and one or two may go against it. It may be clumsy, short, dark or unflattering.
HOLLOW: most of the deeds speak against it, or it is so general that it would fit anybody, or it says nothing about themselves.

""" + "\n\n".join(f"{CLAIM.format(deeds=deeds, words=words)} {verdict}" for deeds, words, verdict in (
    (BEARS, "I can't watch somebody else pay for a thing", "CARRIED"),
    (BEARS, "I am a wolf and take what I want", "HOLLOW"), (BEARS, "everything flows", "HOLLOW"), (BEARS, "i think i do it so nobody can say i owe them", "CARRIED"),
    (RUSHES, "I would rather be wrong than wait", "CARRIED"),
    (RUSHES, "Patience is my way", "HOLLOW"), (RUSHES, "I want to be strong and protect my friends", "HOLLOW")))
VERDICT = 'root ::= "CARRIED" | "HOLLOW"'
KNOWN = """({name} sat down where it was quiet and saw what they are. In their own words: "{words}" What they did bears it out, this above all: {deeds}. Write how that goes through them, in the image of {nature}: what stops fighting in the body, what the qi does now that nothing holds it back, their wounds closing, and what somebody or something nearby notices of it. Do not explain their words and add nothing to them.)"""
HOLLOW = """({name} sat down where it was quiet and said this of themselves: "{words}" The qi does not answer it. This stands against it: {deed}. Write how the words come apart in the mouth and how that deed comes back to them instead, close up, and leave it to {name} what it means.)"""


def whole(hexagram: dict) -> list[int]:
    """The six lines from the bottom up."""
    trigrams = aspect_dao.authority()["trigrams"]
    return [*trigrams[hexagram["lower"]]["lines"], *trigrams[hexagram["upper"]]["lines"]]


@lru_cache(maxsize=1)
def every() -> dict[str, dict]:
    """The Aspects that can be cultivated, by name. ``grade`` says how far out of reach one is: 1 for those open to a new disciple, and 2 to 4 for Restricted, Secret and Forbidden ones, which have to be found in the story."""
    out = {}
    for file in sorted(ASPECTS.glob("*_*.md")):
        text = file.read_text(encoding="utf-8")
        kind = re.search(r"\*\*Type\*\* \| (.+?) \|", text)
        if not kind or "Non-Combat" in kind[1]:
            continue
        name = re.sub(r"\s*\*.*", "", re.search(r"^# (.+)", text, re.M)[1])
        key = file.stem.split("_", 1)[1]
        record = "tianxia.aspect." + key
        access = ACCESS[record].get("access_category", kind[1])
        dao = aspect_dao.character_dao({record: 0})
        layer, posture = dao["layers"][0], dao["posture"]
        out[name] = {
            "name": name, "key": key, "file": file.name, "record": record, "grade": next((at for at, word in ((4, "Forbidden"), (3, "Secret"), (2, "Restricted")) if word in access), 1), "principle": layer["reality_principle"], "shadow": layer["shadow"],
            "lines": whole(dao["hexagram"]),
            "nature": posture["natural"]["image"], "tested": posture["testing"]["image"]}
    return out


@lru_cache(maxsize=1)
def aspects() -> dict[str, dict]:
    """Those that a new disciple can wake to."""
    return {name: way for name, way in every().items() if way["grade"] == 1}


@lru_cache(None)
def common(land: str) -> list[str]:
    """Those that people of a land walk in the open."""
    register = mortal.region(land)["register"]
    if not register:
        return list(aspects())
    shares = {"proper": 12, "trade": 4, "lower": 3, "watched": 1, "sealed": 0, "foreign": 0}
    return [name for name in aspects() for _ in range(shares[register[name]["standing"]])]


@lru_cache(maxsize=1)
def versions() -> dict[str, dict]:
    """The versions of the Ways that somebody can follow, by key."""
    ways = {way["record"]: way for way in every().values()}
    return {key: {"name": row["name"], "aspect": row["aspect_id"], "of": way["name"], "grade": way["grade"]} for key, row in aspect_versions.every().items() if (way := ways.get(row["aspect_id"]))}


def follows(person: dict) -> str:
    """The version of their Way that somebody in the world follows, if any. Whoever has a character of their own follows what that one does."""
    own, dice = person["data"], random.Random(f"version {person['id']}")
    if "project" in own:
        return own.get("version", "")
    return dice.choice([key for key, row in versions().items() if row["of"] == own["dao"]] or [""]) if dice.random() < FOLLOWS else ""


@lru_cache(maxsize=1)
def methods() -> dict[str, dict]:
    """The Methods, by id. ``paths`` are those that one feeds, ``shares`` its rule for what each of them gets and ``first`` the one that gets most by it (standing.shares), ``takes`` how many times as much a level takes by it.
    ``grade`` is how hard one is to come by, ``holds`` what it does to the qi in a body, ``rises`` how it is on the way up, ``more`` what it makes a body hold beyond the rest, in proficiency bonuses, and ``does`` what else comes with it."""
    grades = ((0, "OPEN|COMMON"), (4, "FORBIDDEN|SOVEREIGN"), (3, "RESTRICTED"), (2, "SPECIALIST|RARE"), (1, ""))
    out = {}
    for key, row in table_method._source().methods.items():
        called = {each: each.replace("_", " ").title() for each in (each["path_id"] for each in row["explicit_ap_grants"] if each["grants_attainment_points"])}
        paths, tier = list(called.values()), row["acquisition"]["access_tier"]
        said = lambda part: "; ".join(f"{called[each['path_id']]}: {each['source_text']}" for each in row[part]) if len({each["source_text"] for each in row[part]}) > 1 else row[part][0]["source_text"]
        out[key] = {"id": key, "name": row["name"], "paths": paths, "shares": row["allocation_rule"], "first": next((path for path in paths if f"For every 2 AP to {path}" in str(row["explicit_ap_grants"])), paths[0]), "takes": row["ap_cost_multiplier"],
                    "tier": tier, "grade": next(at for at, words in grades if re.match(words, tier)), "holds": said("per_path_resource_profiles"), "rises": said("per_path_breakthrough_profiles"),
                    "more": {called[each["path_id"]]: each["delta_proficiency_bonus_units"] for each in row["per_path_resource_profiles"]}, "themes": re.split(r", | and ", row["foundation_shape"].partition(" — ")[2].partition(";")[0].lower().strip(". ")),
                    "text": row["text"].partition("\n\n")[2].partition("\n")[0], "does": [{"name": each["name"], "text": arts.plain(each["text"]), "from": each["cl"]} for each in row["features"]]}
    return out


def method(one: dict) -> dict:
    """The one that carries somebody."""
    return next(row for row in methods().values() if row["name"] == one["body"]["method"])


def feeds(one: dict) -> list[str]:
    """The paths of theirs that their Method feeds, the one that they work on first."""
    walks, works = one["body"]["paths"], one["data"].get("works", one["data"].get("path"))
    return sorted((path for path in method(one)["paths"] if path in walks), key=lambda path: path != works) if walks else []


@lru_cache(maxsize=1)
def scriptures() -> list[dict]:
    """Those that a teacher has to give to somebody new, each for one path. One that makes a body hold less qi leaves a beginner with none."""
    return [one for one in methods().values() if len(one["paths"]) == 1 and re.match("OPEN_SECT|COMMON|SECT|MAJOR_ORTHODOX_SECT", one["tier"]) and "decrease" not in one["holds"]]


@lru_cache(maxsize=None)
def _page(aspect: str) -> str:
    """The words of an Aspect's page."""
    return f" {' '.join(re.findall(r'[a-z-]+', (ASPECTS / every()[aspect]['file']).read_text(encoding='utf-8').lower()))} "


@lru_cache(maxsize=1)
def _pages() -> list[str]:
    """What a page is compared with: those of the Aspects that a new disciple can wake to."""
    return [_page(name) for name in aspects()]


@lru_cache(maxsize=None)
def suited(aspect: str, path: str, alone: bool = False) -> list[dict]:
    """The three scriptures of a path closest to an Aspect: those whose themes stand on its page oftener than on the others'. Whoever wakes ``alone`` gets one that wandering people have, and no sect's."""
    often, pages = lambda page, theme: page.count(f" {theme} ") / len(page), _pages()
    close = lambda one: sum(often(_page(aspect), theme) / (sum(often(page, theme) for page in pages) or 1) for theme in one["themes"])
    return sorted((one for one in scriptures() if one["paths"] == [path] and not (alone and one["grade"])), key=close, reverse=True)[:3]


@lru_cache(maxsize=1)
def _shapes() -> dict[tuple[str, str], tuple[str, list[str], list[str]]]:
    """How every Method is on the way up, for a path of its own or for all: its kind, and the themes that it helps and hinders."""
    text, out = (BIBLE / "04_methods_and_foundations" / "01_cultivation_methods_catalog.md").read_text(encoding="utf-8"), {}
    themes = lambda found: [one for one in re.split(r",\s*(?:or )?|\s+or ", found[1].lower())] if found else []
    for entry in text.split("\n### METHOD-")[1:]:
        for path, kind, said in re.findall(r"- \*\*(?:(.+?) )?Breakthrough Shape:\*\* (\w+(?: Stable)?)(.*)", entry):
            out[entry.partition(" — ")[2].partition("\n")[0], path] = kind, themes(re.search(r"\bcompatible (.+?) breakthrough", said)), themes(re.search(r"\bincompatible (.+?) breakthrough", said))
    return out


@lru_cache(maxsize=None)
def _near(aspect: str, themes: tuple[str, ...]) -> bool:
    """Whether one of the themes stands on the page of an Aspect much oftener than on the others'."""
    often, pages = lambda page, theme: page.count(f" {theme} ") / len(page), _pages()
    return any(often(_page(aspect), theme) >= NEAR * (sum(often(page, theme) for page in pages) or 1) / len(pages) for theme in themes)


def carries(one: dict, path: str = "", mends: bool = False) -> int:
    """What somebody's Method adds to a breakthrough on a path, or takes from it, as the Way that leads them lies close to what it helps or hinders. The ``mends`` ones help only to heal what has gone wrong on the way. A mortal follows none."""
    if not one["body"]["level"]:
        return 0
    named = one["body"]["method"]
    kind, helps, hinders = _shapes().get((named, path)) or _shapes().get((named, ""), ("", [], []))
    much = {"Stable": (1, 0), "Profoundly Stable": (2, 0), "Harsh": (1, 1), "Severe": (2, 2)}.get(kind, (0, 0))
    return one["body"]["pb"] * ((kind == "Corrective") if mends else much[0] * _near(leads(one), tuple(helps)) - much[1] * _near(leads(one), tuple(hinders)))


def halves(name: str) -> tuple[str, str]:
    """The two ways that an Aspect is made of, by its hexagram."""
    lines = aspects()[name]["lines"]
    return OF[tuple(lines[:3])], OF[tuple(lines[3:])]


# What somebody does when it counts

def nature(one: dict) -> str:
    """The way in which they have answered most, once that is plain."""
    (first, most), (_, next_) = sorted((one["data"].get("lived", {}) | {"": 0, " ": 0}).items(), key=lambda each: -each[1])[:2]
    return first if most >= PLAIN and most - next_ >= AHEAD else ""


def first(one: dict) -> list[str]:
    """The Ways of which somebody has learned the most arts, by the Dao Weight of the Handbook (chapter 7)."""
    learned = {name: one["body"]["learned"].get(way["record"], 0) for name, way in every().items()}  # what a past taught them of a craft leads nobody
    return [name for name, many in learned.items() if many == max(learned.values())]


def leads(one: dict) -> str:
    """The Way that leads them: of several with as many arts it is the one they have chosen, and until they choose, the one they woke to."""
    ways, chosen = first(one), one["data"].get("leads", one["data"]["aspect"])
    return chosen if chosen in ways else ways[0]


def fights(one: dict) -> dict:
    """What the computer needs to know of it to fight as they would: the trigram of their nature, once that is plain, and the Way that leads them."""
    lines = WAYS[nature(one)][0] if nature(one) else ()
    return {"nature": next((name for name, each in aspect_dao.authority()["trigrams"].items() if (*each["lines"],) == lines), ""), "lead": every()[leads(one)]["record"]}


def tried(scene) -> str:
    """The very opposite of their nature, if their day has it in it: that is a day that puts them to the test."""
    way, lines = ACROSS.get(nature(scene.actor)), signs.of(scene.world, scene.actor)["now"]["lines"]
    return way if way in (OF[lines[:3]], OF[lines[3:]]) else ""


def against(one: dict) -> str:
    """What they last did against all the rest of them and have not made up for, in their own words. ``unrest`` holds every deed of the kind until a deed of their own nature takes the last one back."""
    return next(reversed(one["data"].get("unrest", [])), "")


def words(one: dict) -> str:
    """What they have understood about themselves, or as long as they have said nothing of the kind, the last thing they did when it counted."""
    said = one["data"].get("dao") or next((deed["text"] for deed in reversed(one["data"].get("deeds", []))), "")
    return f"\"{said}\"" if said else "nothing they ever told anybody"


def four(scene, line: int, counts: bool, free: bool, started=False, work="") -> tuple[str, str]:
    """The choices to ask for under a line, each in a way of its own, and the shape of the answer. Where the answer counts, one of them is what they have been so far, one the very opposite, and one goes with the hour."""
    away = FLEES if {"threat", "fight"} & scene.party["data"].keys() else AWAY
    away = away.format(name=scene.actor["name"], work=work or "an outstanding promise, or somewhere of their own choosing if free")
    if not counts:
        kinds = ("NEXT", "SOMEBODY", "WONDER", "AWAY" if free else "SELF")
        moves = ["NEXT | The next part of the business at hand. The last step is done.",
                 "SOMEBODY | A question for the person here, or something to listen for.",
                 "WONDER | Another way to investigate this. Say what and how.",
                 "AWAY | I ..." if free else "SELF | Take a side and act on it."]
        return "\n".join(moves[started:]) + away * free, shape(kinds[started:])
    mine, draw = nature(scene.actor), random.Random(line)
    asked = [way for way in (mine, ACROSS.get(mine), OF[signs.hour(scene)[0]]) if way]
    kinds = list(dict.fromkeys([*asked, *draw.sample(list(WAYS), len(WAYS))]))[:4 - free]
    draw.shuffle(kinds)
    every = kinds + ["AWAY"] * free
    return ("\n".join(f"{kind} | I ..." for kind in every) + CHOICES.format(ways=". ".join(f"{way} {WAYS[way][1]}" for way in kinds)) + away * free,
            shape(every))


def shape(every) -> str:
    return "root ::= " + ' "\\n" '.join(f'"{kind} | I " deed' for kind in every) + "\ndeed ::= [^\\n.;:—]+ [.]"


def answers(scene, text: str, ask) -> dict:
    """Keep what somebody has done when it counted, and in which way. Returns what comes of it: whether the hour is with them, what the game master is told, and what the player sees."""
    one, data = scene.actor, scene.actor["data"]
    way = scene.offered().get("ways", {}).get(text)
    if not way or way == "NEXT":
        way = ask(JUDGE, ANSWERED.format(before=scene.last.rpartition("\n")[2], does=text), SHAPE).partition(" ")[0]
    if way not in WAYS:
        return {}
    mine, (hour, moves), marks, order = nature(one), signs.hour(scene), [], ""
    lived = {each: weight * FADES for each, weight in data.get("lived", {}).items()}
    data["lived"] = lived | {way: lived.get(way, 0) + 1}
    data["deeds"] = [*data.get("deeds", []), {"text": text, "way": way}][-KEPT:]
    if "path" in data and way == mine:
        data.update(calm=data.get("calm", 0) + 1 + (moves or bool(tried(scene))), unrest=data.get("unrest", [])[:-1])
        order = TRUE
        marks.append({"type": "rest", "text": "Put your insight into words. If your deeds bear it out, gain 1d4 on every breakthrough and a quarter of a level of attainment." if ripe(one) else "Something in you comes to rest"})
    elif "path" in data and way == ACROSS.get(mine):
        data["unrest"] = [*data.get("unrest", []), text]
        order = AGAINST
        marks.append({"type": "odds", "text": "Something in you pulls the other way"})
    return {"with": OF[hour] == way, "order": order.format(name=one["name"]), "marks": marks}


def night(one: dict) -> list[dict]:
    """What sleep does to somebody who is at odds with themselves: now and then their qi goes the wrong way."""
    data, unrest = one["data"], one["data"].get("unrest", [])
    if len(unrest) < ASTRAY or mortal.chance.random() >= len(unrest) / 10:
        return []
    lost = min(mortal.hp(one) - 1, mortal.roll("2d6")[0])
    data.update(hurt=data.get("hurt", 0) + lost, attained={path: points * 3 // 4 for path, points in data.get("attained", {}).items()}, unrest=unrest[:-2])
    return [{"type": "odds", "text": f"In the night {one['name']}'s qi went the wrong way: {lost} hit points and a quarter of what was gathered are lost"}]


def dream(one: dict) -> str:
    """What comes back at night to somebody who has gone against themselves."""
    deed = against(one)
    return f" In the night they did this once more, and could not stop: {deed} Begin with that dream, in two sentences, from inside and a little wrong." if deed else ""


# What they understand

def ripe(one: dict) -> bool:
    """Whether they are ready to say what they have understood about themselves."""
    data = one["data"]
    return "path" in data and bool(nature(one)) and data.get("calm", 0) >= RIPE + 2 * data.get("understood", 0)


def teachings():
    rows = (mortal.REGIONS / "questions.md").read_text().split("\n## ")[1:]
    return {title: [line.split(" | ") for line in body.strip().splitlines()] for title, _, body in (row.partition("\n") for row in rows)}


QUESTIONS = teachings()
WORDS = dict(QUESTIONS.pop("What I have understood"))


def reflect(one):
    way, data = leads(one), one["data"]
    rows = QUESTIONS.get(way, QUESTIONS["Other Ways"])
    seen = data.setdefault("considered", [])
    choices = [row for row in rows if row[0] not in seen]
    if not choices:
        return ""
    subject = data.get("lesson") or (data["deeds"][-1]["text"] if data.get("deeds") else way)
    words = set(re.findall(r"\w{5,}", subject.lower()))
    row = max(choices, key=lambda r: len(words.intersection(re.findall(r"\w{5,}", " ".join(r).lower()))))
    seen.append(row[0])
    data["reflection"] = [line.format(way=way) for line in row]
    return data["reflection"][0]


def claim(one: dict, said: str) -> str:
    return CLAIM.format(deeds="\n".join(f"- {deed['text']}" for deed in one["data"]["deeds"]), words=said)


def view(one: dict) -> dict:
    """What the player sees of all this: what they did, how it sits with them, and what they have said."""
    data = one["data"]
    odds = ODDS[min(len(data.get("unrest", [])), len(ODDS) - 1)]
    return {"words": data.get("dao", ""), "deeds": [deed["text"] for deed in reversed(data.get("deeds", []))],
            "odds": odds and f"{one['name']} {odds}.", "ripe": ripe(one)}
