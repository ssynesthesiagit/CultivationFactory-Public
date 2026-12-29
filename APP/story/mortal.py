"""Level 0: a random mortal drawn from the Bible's own backgrounds and Origin Insights, and the dice they live by."""
from __future__ import annotations

from bisect import bisect
from functools import lru_cache
import itertools
import json
from pathlib import Path
import random
import re

from combat import realm_bands
from factory_authoring import names, starting_kits
from weapon_requirements import owned_weapon_requirements

from . import houses, peoples

APP = Path(__file__).resolve().parents[1]
BOOK = APP / "authority" / "bible" / "01_cultivators_handbook"
REGIONS = Path(__file__).parent / "regions"


LANDS = ("empire", "ladder", "yamato", "jambudvipa", "steppe", "ocean", "desert", "jungle")  # where somebody can be born; everybody counts the years by the first of them
ABILITIES = {"STR": "Strength", "DEX": "Dexterity", "CON": "Constitution", "INT": "Intelligence", "WIS": "Wisdom", "CHA": "Charisma"}
SKILLS = {
    "Athletics": "STR", "Acrobatics": "DEX", "Sleight of Hand": "DEX", "Stealth": "DEX", "Arcana": "INT", "History": "INT",
    "Investigation": "INT", "Nature": "INT", "Religion": "INT", "Animal Handling": "WIS", "Insight": "WIS", "Medicine": "WIS",
    "Perception": "WIS", "Survival": "WIS", "Deception": "CHA", "Intimidation": "CHA", "Performance": "CHA", "Persuasion": "CHA"}
SPREADS = ((15, 14, 13, 12, 10, 8), (15, 15, 13, 10, 10, 8), (14, 14, 14, 12, 10, 8), (15, 13, 13, 12, 10, 10),
           (13, 13, 13, 12, 12, 12), (15, 15, 15, 8, 8, 8))  # 27 points each
COST = {8: 0, 9: 1, 10: 2, 11: 3, 12: 4, 13: 5, 14: 7, 15: 9}
COINS = {"CC": 1, "ST": 10, "GT": 100}
BACK = {"short rest": 60, "long rest": 24 * 60, "week": 7 * 24 * 60}  # what brings a power back that has a limit, and the minutes that it takes
PURSE = {"Destitute": (1, 6, 1), "Poor": (2, 6, 1), "Modest": (1, 4, 10), "Comfortable": (2, 6, 10), "Wealthy": (4, 6, 10), "Rich": (1, 4, 100)}
CRAFTS = ("Alchemist's Supplies", "Calligrapher's Supplies", "Carpenter's Tools", "Cartographer's Tools", "Cook's Utensils", "Jeweler's Tools",
          "Leatherworker's Tools", "Mason's Tools", "Painter's Supplies", "Smith's Tools", "Tinker's Tools", "Weaver's Tools", "Woodcarver's Tools")
LOOSE = (  # what the backgrounds leave open, and what it can turn out to be
    (r"artisan's tool|practical trade", CRAFTS), (r"service trade", ("Cook's Utensils", "Cleaning Tools")), (r"labor tool", ("Miner's Tools", "Farmer's Tools")),
    (r"hunting trade", ("Trapper's Tools", "Leatherworker's Tools")), (r"river trade", ("Fisher's Tools", "Navigator's Tools")), (r"^vehicle", ("Land Vehicles", "Water Vehicles")),
    (r"courtly tool|gaming set", ("Tile games", "Weiqi", "Dice")), (r"instrument", ("Bamboo flute", "Two-string fiddle", "Hand drum", "Zither", "Temple bells")),
    (r"cant|argot", ("Lock-gang cant",)), (r"tribal", ("Steppe speech",)), (r"yamato", ("Yamato speech",)), (r"jambudvipan", ("Jambu speech",)), (r"sacred|ancestral|scholarly", ("Old Sutra script", "Grave script")),
    (r"trade language|trade pidgin", ("Harbour pidgin",)), (r"court language", ("Court speech",)), (r"language", ("Canal dialect", "Yamato speech", "Steppe speech", "Jambu speech", "Hand-sign of the deaf")),
    (r"ritual|divin|funer|practice|occult", ("Reading the lots", "Funeral rites", "Shrine keeping", "Dream reading", "Spirit offerings", "Breath practice")))
chance = random.SystemRandom()


@lru_cache(maxsize=1)
def backgrounds() -> list[dict]:
    text = (BOOK / "13_backgrounds.md").read_text(encoding="utf-8")
    rows = []
    for name, wealth, body in re.findall(r"^### \d+\. (.+?) \*\((\w+).*?\)\*\n(.*?)(?=^###|^---|\Z)", text, re.M | re.S):
        line = {key: value.strip() for key, value in re.findall(r"\*\*([^*]+?)(?: \([^)]*\))?:\*\* ([^|\n]+)", body)}
        rows.append({
            "name": name, "wealth": wealth, "abilities": re.findall(r"[A-Z]{3}", line["Abilities"]),
            "skills": [part.strip() for part in line["Skills"].split(",")], "trades": line.get("Tools/Languages", ""),
            "equipment": [part.strip() for part in re.split(r",\s*(?![^(]*\))", re.sub(r"[`*]", "", line["Equipment"]).replace("Gun (staff)", "staff"))],  # nobody who reads of a charred gun thinks of a staff
            "origins": [part.strip() for part in line["Suggested Origins"].split(",")]})
    return rows


def slug(name: str) -> str:
    """How the game's records spell a name."""
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def raised(past: dict) -> str:
    """A background in one sentence and what it marks a person with."""
    return f"{past['name']}, {past['wealth'].lower()}, good at {' and '.join(past['skills'])}. Marked by: {', '.join(past['origins'])}."


@lru_cache(maxsize=1)
def insights() -> dict[str, dict]:
    text = (BOOK / "14_origin_insights.md").read_text(encoding="utf-8")
    return {name: {"name": name, "training": re.split(r",\s*(?:or\s+)?|\s+or\s+", training.strip(" .")), "text": re.sub(r"[*]", "", body).strip()}
            for name, training, body in re.findall(r"^### \d+\. (.+?)\n\*\*Proficiency:\*\* (.+?)\n(.*?)(?=^###|^---|\Z)", text, re.M | re.S)}


@lru_cache(maxsize=None)
def region(key: str) -> dict:
    """A land as its file has it, with the house that the file tells of, or, by the key of another of its ``houses``, as whoever belongs to that one has it.
    One that lies ``within`` another has everything from there that it does not have itself."""
    land, _, house = key.partition("/")
    if house:
        return houses.over(region(land), key)
    own = json.loads((REGIONS / f"{key}.json").read_text(encoding="utf-8")) | {"house": key, "head": houses.head(key)}
    return region(own["within"]) | own if "within" in own else own


def lands(key: str) -> list[str]:
    """The land, after the one that it lies within, if there is one."""
    land = region(key)
    return [*filter(None, [land.get("within")]), land["key"]]


@lru_cache(maxsize=None)
def _births(key: str, own: str = "") -> dict[str, dict[str, list[list[str]]]]:
    """``own``: the house whose name no reason may have, because they go to another one."""
    text, out = (REGIONS / f"{key}_births.md").read_text(encoding="utf-8"), {}
    for title, body in re.findall(r"^## (.+)\n((?:.+\n?)+)", text, re.M):
        for line in body.splitlines():
            part, _, words = line.partition(" | ")
            if not (own and part == "reason" and own in words):
                out.setdefault(title, {}).setdefault(part, []).append(words.split(" || "))
    return out


def births(key: str, background: str) -> dict[str, list[list[str]]]:
    """The homes, the reasons to take the trial and the families that fit a background. A home or a reason that tells of kin has them behind it."""
    own, common, land = {}, {}, region(key)
    for every in (_births(each, "" if land["house"] == land["key"] else region(land["key"])["sect"].split()[-1]) for each in lands(key)):  # what a land within another says of anybody goes before what the other says of a background
        common |= every["Anybody"]
        own = {part: rows for part, rows in own.items() if part not in every["Anybody"]} | every.get(background, {})
    return {**common, **own, **({"reason": [one for one in common["reason"] if len(one) == 1]} if "kin" in own and "reason" not in own else {})}


def plain(rows: list[list[str]]) -> str:
    """One of them that leaves the kin open."""
    return chance.choice([one[0] for one in rows if len(one) == 1])


def outside(land: dict) -> list[str]:
    """The places of a land that lie outside its town and its sect, out on the road."""
    town = next(place["in"] for place in land["places"] if place["name"] == land["start"])
    return [place["name"] for place in land["places"] if not place.get("in") and place["name"] not in (town, land["sect"])]


def rank(one: dict, land: dict) -> str:
    """What somebody is in this land. The robe of another land's sect counts for nothing here, and whoever was turned away there may still take the trial."""
    stands = one["data"]["trial"]
    return stands if one["data"]["sect"].partition("/")[0] == land["key"] else {"disciple": "sectless", "refused": "waiting"}.get(stands, stands)


def mod(score: int) -> int:
    return (score - 10) // 2


def signed(number: int) -> str:
    return f"+{number}" if number >= 0 else str(number)


def draw(region_key: str, background: str | None = None, taken=()) -> dict:
    """One random life. The same rules as normal creation: 27 points, the background's increase, its skills and gear."""
    past = next((row for row in backgrounds() if row["name"] == background), None) or chance.choice(backgrounds())
    first = chance.sample(past["abilities"], 2)
    order = first + chance.sample([key for key in ABILITIES if key not in first], 4)
    bought = dict(zip(order, chance.choice(SPREADS)))
    scores = {key: bought[key] + 2 * (key == first[0]) for key in ABILITIES}
    known = insights()
    insight = known[chance.choice([name for name in past["origins"] if name in known] or list(known))]
    land = region(region_key)
    trades = [land["learned"] if one in land["speech"] and "learned" in land else one for one in _trades(past["trades"])]  # nobody has to learn what they were born to
    trained = [*past["skills"], *trades]
    trained.append(_settled(chance.choice([one for one in insight["training"] if one not in trained] or insight["training"])))
    lean = chance.choice("fm")
    name = called(land, chance, lean, taken, ("classic", "double", "double", "compound"))
    count, sides, worth = PURSE[past["wealth"]]
    printed = re.search(r"purse.*?\((\S+) (\w+)\)", "; ".join(past["equipment"]))  # two backgrounds bring a purse of their own
    return {
        "region": land["key"], "sect": land["house"], "name": name["name"], "hanzi": name["hanzi"], "meaning": name["meaning"], "lean": lean,
        "age": chance.randint(16, 20), **_born(land, births(region_key, past["name"]), name["name"].split()[-1]),
        "background": past["name"], "wealth": past["wealth"], "abilities": scores,
        "bought": bought, "rise": first[0], "rises": past["abilities"],  # what the birth page needs to spend the points anew
        "trained": list(dict.fromkeys(trained)),
        "insight": {"name": insight["name"], "text": insight["text"]}, "equipment": land.get("remains") or _gear(past["name"], trades),
        "coin": 0 if "remains" in land else roll(printed[1])[0] * COINS[printed[2]] if printed else roll(f"{count}d{sides}")[0] * worth}


def called(land: dict, dice: random.Random, lean: str, taken=(), styles=("double",)) -> dict:
    """A name as people in this land have it, the family's first."""
    if "names" not in land:
        return names.generate(dice.randrange(2**40), style=dice.choice(styles), lean=lean, avoid=taken)
    house, given = next(pair for pair in iter(lambda: (dice.choice(land["names"]["houses"]), dice.choice(land["names"][lean])), None) if f"{pair[0][0]} {pair[1][0]}" not in taken)
    return {key: join.join((house[at], given[at])) for at, (key, join) in enumerate((("name", " "), ("hanzi", ""), ("meaning", ", ")))}


def _born(land: dict, fits: dict, own: str) -> dict:
    """Where they come from, why they came for the trial, what would keep them from it, and everybody they have, alive or dead, by name, so that nobody has to make them up later."""
    home, *here = chance.choice(fits["home"])
    reason, *told = chance.choice([one for one in fits["reason"] if not here or len(one) == 1])
    text = chance.choice(told or here or [one for one, in fits["kin"]])
    given = {}
    for key, lean in (("man", "m"), ("woman", "f"), ("boy", "m"), ("girl", "f")):  # no two of a family have the same
        given[key] = next(name for name in iter(lambda: called(land, chance, lean)["name"].split()[-1], None) if name not in (own, *given.values()))
    return {"home": home, "reason": reason, **({"place": plain(fits["place"])} if "place" in fits else {}), "kin": text.format(**given), "kin_names": [name for key, name in given.items() if f"{{{key}}}" in text], "against": chance.choice(fits["against"])[0]}


@lru_cache(maxsize=1)
def tables() -> dict[str, list[str]]:
    """What new events and strangers are made of."""
    return {title: rows.split("\n") for title, rows in re.findall(r"^# ([^\n]+)\n(.+?)(?=\n\n|\s*\Z)", Path(__file__).with_name("fresh.md").read_text(encoding="utf-8"), re.M | re.S)}


def any_of(*names: str) -> str:
    return "; ".join(chance.choice(tables()[name]) for name in names)


def stranger(dice: random.Random, land: dict, taken: list[str], age: int, town: str = "") -> tuple[str, str]:
    """Somebody nobody has met: a name, and what one sees of them and what they want."""
    lean, kin = dice.choice("fm"), {name.split()[0] for name in taken[-12:]}  # those who come together are not all of one family
    name = next(name for name in iter(lambda: called(land, dice, lean, taken, ("classic", "double", "double"))["name"], None) if name.split()[0] not in kin)
    who, shows = peoples.drawn(dice, land["key"], town, "woman" if lean == "f" else "man")
    return name, f"{who}, aged {age}, {shows}{dice.choice(land['quirks'] + tables()['Quirks'])}, {dice.choice(land['wants'] + tables()['Wants'])}"


def raised_by(data: dict) -> dict[str, int]:
    """What the background raised, one ability by 2 or two by 1: without it, the scores are what 27 points buy."""
    past = next(row for row in backgrounds() if row["name"] == data["background"])
    ways = [*({key: 2} for key in past["abilities"]), *(dict.fromkeys(pair, 1) for pair in itertools.combinations(past["abilities"], 2))]
    return next(way for way in ways if sum(COST.get(score - way.get(key, 0), 99) for key, score in data["abilities"].items()) == 27)


def kits(path: str) -> dict[str, str]:
    """What the path lets a new disciple choose from: its gear, or the coin to buy their own."""
    return {option: starting_kits.path_kit_summary("tianxia.path." + slug(path), option).replace(" or any listed weapon", " or another weapon, whichever suits your arts") for option in starting_kits.PATH_OPTIONS}


def kit(background: str, path: str, option: str, held: list[str], talents: list[str], aspects: list[str]) -> tuple[list[str], str, dict[str, int]]:
    """The gear and the coin of the path, a weapon among it that suits the arts, and what was picked at each of the choices in it and in the background's gear."""
    path_id = "tianxia.path." + slug(path)
    gear, picks = starting_kits.path_kit_summary(path_id, option).split("; "), {}
    ask = lambda: starting_kits.choice_menus("tianxia.background." + slug(background), path_id, option, requirements=owned_weapon_requirements(talents, aspects), picks=picks)
    for number in range(len(ask())):
        menu = ask()[number]
        mine = [index for index in menu["allowed_indices"] if menu["options"][index] in held]
        pick = picks[menu["choice_id"]] = mine[0] if mine else chance.choice(menu["allowed_indices"])
        whose, _, at = menu["choice_id"].partition(":")
        if whose == "path":
            gear[int(at)] = menu["options"][pick]
    return gear[:-1], gear[-1].split(" to ")[0], picks


def _settled(named: str) -> str:
    """A loose entry such as "1 Artisan's Tool" made into one real thing."""
    return next((chance.choice(kinds) for words, kinds in LOOSE if re.search(words, named.lower())), named)


def _trades(listed: str) -> list[str]:
    """The background's tools and languages with its choices made: "A, B, or C" is one of them, "A, B or C" is A and one of the others."""
    out = []
    for group in listed.replace(" + ", ", ").split(";"):
        parts = [part.strip() for part in re.split(r",\s*(?:or\s+)?", group)]
        for choices in [parts] if ", or " in group else [part.split(" or ") for part in parts]:
            out.append(_settled(chance.choice(choices)))
    return list(dict.fromkeys(out))


def _gear(background: str, trades: list[str]) -> list[str]:
    """The background's equipment with its choices made. Its purse is counted in the coin instead."""
    key = "tianxia.background." + slug(background)
    open_ = {menu["choice_id"]: menu["options"] for menu in starting_kits.choice_menus(key, "tianxia.path.body_refining")}
    out = []
    for index, entry in enumerate(starting_kits.background_kit(key)["entries"]):
        if entry["kind"] == "coin":
            continue
        if options := open_.get(f"background:{index}"):
            item = next((one for one in options if one.replace("’", "'") in trades), None) or chance.choice(options)
        else:
            item = re.sub(r"([\w']+)/([\w']+)", lambda pair: chance.choice(pair.groups()), chance.choice(re.sub(r"^(1|an?) ", "", entry["printed"]).split(" or ")))
        out.append(item[0].upper() + item[1:])
    return out


def roll(dice: str) -> tuple[int, str]:
    """``2d6+1`` -> its total and how it fell."""
    count, sides, extra = re.match(r"(\d*)d(\d+)\s*([+-]\s*\d+)?", dice).groups()
    fell = [chance.randint(1, int(sides)) for _ in range(int(count or 1))]
    extra = int((extra or "0").replace(" ", ""))
    return max(0, sum(fell) + extra), " + ".join(map(str, fell)) + (f" {extra:+d}" if extra else "")


# The body

REALMS = tuple("Realm of Transcendence" if name == "Transcendence" else f"{name} Realm" for name, _ in realm_bands.REALMS)
BEGIN = [least for _, least in realm_bands.REALMS]  # the first level of each
RUNGS = ("first", "second", "third", "fourth", "fifth")


def realm(level: int) -> int:
    """How many realms somebody has gone past."""
    return max(0, bisect(BEGIN, level) - 1)


def within(level: int) -> range:
    """The levels of the realm that this one belongs to."""
    at = realm(level)
    return range(BEGIN[at], (*BEGIN, realm_bands.TOP + 1)[at + 1])


def gate(level: int) -> bool:
    """Does a new realm begin after this level?"""
    return level + 1 in BEGIN[1:]


def rung(level: int) -> str:
    """How people say a level: the second level of the Mortal Realm. Two realms have only one."""
    stands = within(level)
    return f"the {RUNGS[level - stands[0]] if len(stands) > 1 else 'only'} level of the {REALMS[realm(level)]}"


def key(data: dict) -> str:
    """The ability that somebody's path will rest on when they wake; of several, the best."""
    from path_keys import BY_NAME, key_options
    return max(key_options(BY_NAME[data["path"]]), key=data["abilities"].get)


def body(data: dict) -> dict:
    """What somebody without qi is."""
    return {"level": 0, "pb": 0, "hp": max(1, 6 + mod(data["abilities"]["CON"])), "die": 6, "paths": {}, "pools": {}, "key": "", "scores": data["abilities"], "skills": {}, "learned": {}, "versions": [], "arts": [], "own": [], "raised": [], "open": [], "asks": {}, "met": {}}


def trained(one: dict) -> list[str]:
    """The skills, as the sheet of a cultivator has them, and the trades and languages."""
    return [*(one["body"]["skills"] or [skill for skill in one["data"]["trained"] if skill in SKILLS]), *(trade for trade in one["data"]["trained"] if trade not in SKILLS)]


def hp(one: dict) -> int:
    return one["body"]["hp"] - one["data"].get("hurt", 0)


def able(one: dict, skill: str) -> tuple[str | None, str, int]:
    """What somebody rolls on: the skill by its right name, the ability under it, and what they add to the die."""
    has = one["body"]
    named = "Cultivation" if skill == "Cultivation" and has["level"] else next((name for name in SKILLS if name.lower() == skill.strip().lower()), None)
    ability = has["key"] if named == "Cultivation" else SKILLS.get(named) or next((each for each in ABILITIES if skill.strip().upper().startswith(each)), "WIS")
    return named, ability, has["skills"].get(named, mod(has["scores"][ability]) + (has["pb"] if named == "Cultivation" else 0)) - off(one, named, ABILITIES[ability])


def off(one: dict, *on: str) -> int:
    """What a body that has gone too far takes from a roll on something: its exhaustion, and the heaviest of its marks that touches this (scars.py)."""
    data = one["data"]
    return 2 * data.get("worn", 0) + max((mark["weight"] if mark["weight"] < 3 else max(3, one["body"]["pb"]) for mark in data.get("marks", []) if {*on} & {*mark["touches"]} and not astray(mark, *on)), default=0)


def astray(mark: dict, *on: str) -> bool:
    """Whether this is qi that has gone the wrong way and is in the way of a breakthrough. It takes nothing off that roll: it is thrown twice, and the worse one counts."""
    return mark["kind"] == "deviation" and "Breakthrough" in on and "Breakthrough" in mark["touches"]


def check(one: dict, skill: str, dc: int, edge: str = "") -> dict:
    """A d20 test. ``skill`` is a skill or an ability. A 20 always does it, so that nothing is quite out of reach."""
    named, ability, bonus = able(one, skill)
    tilt = "advantage" if edge.lower().startswith("adv") else "disadvantage" if edge.lower().startswith("dis") else ""
    fell = [chance.randint(1, 20) for _ in range(2 if tilt else 1)]
    kept = (max if tilt == "advantage" else min)(fell)
    return lifted(one, {"skill": named or ability, "ability": ability, "dc": dc, "dice": fell, "kept": kept, "bonus": bonus,
                        "total": kept + bonus, "edge": tilt, "passed": kept == 20 or kept + bonus >= dc}, named, ABILITIES[ability])


def lifted(one: dict, fell: dict, *on: str) -> dict:
    """What Heaven has left in somebody (realm.py) helps a roll that misses by little, once between two nights."""
    gift = next((each for each in one["data"].get("boons", []) if {*on} & {*each["touches"]} and not each.get("used")), None)
    if gift and not fell["passed"] and fell["dc"] - fell["total"] <= 4:
        gift["used"], more = True, roll("1d4")[0]
        fell.update(total=fell["total"] + more, passed=fell["total"] + more >= fell["dc"], gift=f"{gift['name']} gave {more} more")
    return fell


def staked(fell: dict, stake: str) -> dict:
    """A roll with what was at stake in it, as the player and the game master read it."""
    return fell.update(stake=stake, text=f"{fell['skill']} {fell['total']} against {fell['dc']}: {'success' if fell['passed'] else 'failure'}. At stake: {stake}" + (f". {fell['gift']}" if "gift" in fell else "")) or fell


def hurt(one: dict, amount: int) -> str:
    """Take damage. Returns what became of them: "", "dying" or "dead"."""
    data, most, left = one["data"], one["body"]["hp"], hp(one) - amount
    data["hurt"] = most - max(0, left)
    if left > 0:
        return ""
    if data.get("dying") or -left >= most:
        bad = data.get("dying", {}).get("bad", 0) + 1
        if -left >= most or bad >= 3:
            data.pop("dying", None)
            return "dead"
        data["dying"]["bad"] = bad
        return "dying"
    data["dying"] = {"good": 0, "bad": 0}
    return "dying"


def heal(one: dict, amount: int) -> None:
    one["data"]["hurt"] = max(0, one["data"].get("hurt", 0) - amount)
    one["data"].pop("dying", None)


def cling(one: dict) -> dict:
    """One death saving throw."""
    fell, state = chance.randint(1, 20), one["data"]["dying"]
    if fell == 20:
        heal(one, 1)
        return {"die": fell, "end": "awake"}
    state["good" if fell >= 10 else "bad"] += 2 if fell == 1 else 1
    if state["bad"] >= 3:
        del one["data"]["dying"]
        return {"die": fell, "end": "dead"}
    if state["good"] >= 3:
        heal(one, 1)
        return {"die": fell, "end": "stable"}
    return {"die": fell, "end": "", **state}


def drained(one: dict) -> bool:
    """Whether sleep alone leaves something open: it brings back half of what qi or resonance there is room for, and all the strength of the body and its Wheels."""
    return any(gone > one["body"]["pools"][pool] // 2 for pool, gone in one["data"].get("spent", {}).items() if pool not in ("Stamina", "Chakra Points"))


def sits(one: dict, hours: int) -> bool:
    """So many hours of cultivation. Two of them bring back all that a body works with, once between two nights. Returns whether they have."""
    data = one["data"]
    data["sat"] = data.get("sat", 0) + hours
    if hours < 2 or data.get("filled") or not any(data.get("spent", {}).values()):
        return False
    data.update(spent={}, filled=True)
    return True


def uses(one: dict, now: int) -> dict[str, list]:
    """The powers with a limit that somebody has used and that have not come back yet. A player's come back with their rests, everybody else's with the time that a rest takes, and a week is a week for all."""
    return {pool: use for pool, use in one["data"].get("used_up", {}).items() if one["kind"] == "player" and use[1] != "week" or now - use[-1] < BACK[use[1]]}


def rest(one: dict, long: bool) -> None:
    """A night, with the meditation that goes with it, brings everything back but one step of exhaustion, and what the marks take that hurt by night. An hour brings what the hit dice give, and half the strength of the body and its Wheels, twice a day, or a little qi, once."""
    data, has = one["data"], one["body"]
    data.pop("returned", None)
    data["used_up"] = {pool: use for pool, use in data.get("used_up", {}).items() if use[1] == "week" or use[1] == "long rest" and not long}
    if long:
        data.pop("elixir", None)
        data.pop("restored", None)
        if data.pop("feast", False):
            data["worn"] = max(0, data.get("worn", 0) - 2)
        sore = max((mark["weight"] for mark in data.get("marks", []) if mark["flares"] == "night"), default=0)
        data.update(hurt=min(has["hp"] - 1, sore * has["pb"]), dice=0, breaths=0, worn=max(0, data.get("worn", 0) - 1), sat=0, filled=drained(one) and data.get("filled", False), spent={})  # whoever has meditated that day already does it in the morning, out of the next one
        for gift in data.get("boons", []):
            gift["used"] = False
        data.pop("dying", None)
        data.pop("tended", None)
        return
    while data.get("hurt") and data.get("dice", 0) < max(1, has["level"]):
        data["dice"] = data.get("dice", 0) + 1
        heal(one, max(1, roll(f"1d{has['die']}{mod(has['scores']['CON']):+d}")[0]))
    spent, breath = data.get("spent", {}), data.get("breaths", 0)
    back = {row["pool"]: has["pools"][row["pool"]] // 2 if row["pool"] in ("Stamina", "Chakra Points") else 0 if breath else row["level"] for row in has["paths"].values()} if breath < 2 else {}
    data.update(spent={pool: max(0, gone - back.get(pool, 0)) for pool, gone in spent.items()}, breaths=breath + any(back.values()))


def coins(amount: int) -> str:
    """Copper cash in the largest coins that fit."""
    left, parts = abs(amount), []
    for name, worth in (("GT", 100), ("ST", 10), ("CC", 1)):
        if left // worth:
            parts.append(f"{left // worth} {name}")
            left %= worth
    return ("−" if amount < 0 else "") + (" ".join(parts) or "0 CC")
