"""Level 0: a random mortal drawn from the Bible's own backgrounds and Origin Insights, and the dice they live by."""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import random
import re

from factory_authoring import names

APP = Path(__file__).resolve().parents[1]
BOOK = APP / "authority" / "bible" / "01_cultivators_handbook"
REGIONS = Path(__file__).parent / "regions"
ABILITIES = ("STR", "DEX", "CON", "INT", "WIS", "CHA")
SKILLS = {
    "Athletics": "STR", "Acrobatics": "DEX", "Sleight of Hand": "DEX", "Stealth": "DEX", "Arcana": "INT", "History": "INT",
    "Investigation": "INT", "Nature": "INT", "Religion": "INT", "Animal Handling": "WIS", "Insight": "WIS", "Medicine": "WIS",
    "Perception": "WIS", "Survival": "WIS", "Deception": "CHA", "Intimidation": "CHA", "Performance": "CHA", "Persuasion": "CHA"}
SPREADS = ((15, 14, 13, 12, 10, 8), (15, 15, 13, 10, 10, 8), (14, 14, 14, 12, 10, 8), (15, 13, 13, 12, 10, 10),
           (13, 13, 13, 12, 12, 12), (15, 15, 15, 8, 8, 8))  # 27 points each
COINS = {"CC": 1, "ST": 10, "GT": 100}
PURSE = {"Destitute": (1, 6, 1), "Poor": (2, 6, 1), "Modest": (1, 4, 10), "Comfortable": (2, 6, 10), "Wealthy": (4, 6, 10), "Rich": (1, 4, 100)}
SIMPLE = ("short spear", "hatchet", "iron-shod staff", "belt knife", "club", "sickle", "light hammer")
CRAFTS = ("Alchemist's Supplies", "Calligrapher's Supplies", "Carpenter's Tools", "Cartographer's Tools", "Cook's Utensils", "Jeweler's Tools",
          "Leatherworker's Tools", "Mason's Tools", "Painter's Supplies", "Smith's Tools", "Tinker's Tools", "Weaver's Tools", "Woodcarver's Tools")
LOOSE = (  # what the backgrounds leave open, and what it can turn out to be
    (r"artisan's tool|practical trade", CRAFTS), (r"service trade", ("Cook's Utensils", "Cleaning Tools")), (r"labor tool", ("Miner's Tools", "Farmer's Tools")),
    (r"hunting trade", ("Trapper's Tools", "Leatherworker's Tools")), (r"river trade", ("Fisher's Tools", "Navigator's Tools")), (r"^vehicle", ("Land Vehicles", "Water Vehicles")),
    (r"courtly tool|gaming set", ("Tile games", "Weiqi", "Dice")), (r"instrument", ("Bamboo flute", "Two-string fiddle", "Hand drum", "Zither", "Temple bells")),
    (r"cant|argot", ("Lock-gang cant",)), (r"tribal", ("Steppe speech",)), (r"yamato", ("Yamato speech",)), (r"jambudvipan", ("Jambu speech",)), (r"sacred|ancestral|scholarly", ("Old Sutra script", "Grave script")),
    (r"trade language", ("Harbour pidgin",)), (r"court language", ("Court speech",)), (r"language", ("Canal dialect", "Yamato speech", "Steppe speech", "Jambu speech", "Hand-sign of the deaf")),
    (r"ritual|divin|funer|practice|occult", ("Reading the lots", "Funeral rites", "Shrine keeping", "Dream reading", "Spirit offerings", "Breath practice")))
EASE = {"very hard": 19, "hard": 16, "fair": 13, "medium": 13, "moderate": 13, "easy": 10}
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
            "equipment": [part.strip() for part in re.split(r",\s*(?![^(]*\))", re.sub(r"[`*]", "", line["Equipment"]))],
            "origins": [part.strip() for part in line["Suggested Origins"].split(",")]})
    return rows


def raised(past: dict) -> str:
    """A background in one sentence and what it marks a person with."""
    return f"{past['name']}, {past['wealth'].lower()}, good at {' and '.join(past['skills'])}. Marked by: {', '.join(past['origins'])}."


@lru_cache(maxsize=1)
def insights() -> dict[str, dict]:
    text = (BOOK / "14_origin_insights.md").read_text(encoding="utf-8")
    return {name: {"name": name, "training": re.split(r",\s*(?:or\s+)?|\s+or\s+", training.strip(" .")), "text": re.sub(r"[*]", "", body).strip()}
            for name, training, body in re.findall(r"^### \d+\. (.+?)\n\*\*Proficiency:\*\* (.+?)\n(.*?)(?=^###|^---|\Z)", text, re.M | re.S)}


@lru_cache(maxsize=8)
def region(key: str) -> dict:
    return json.loads((REGIONS / f"{key}.json").read_text(encoding="utf-8"))


def regions() -> list[dict]:
    empire = region("empire")
    shown = {key: empire[key] for key in ("key", "name", "native", "hanzi", "line", "open", "sect")}
    return [shown, *json.loads((REGIONS / "others.json").read_text(encoding="utf-8"))]


def mod(score: int) -> int:
    return (score - 10) // 2


def signed(number: int) -> str:
    return f"+{number}" if number >= 0 else str(number)


def draw(region_key: str, background: str | None = None, taken=()) -> dict:
    """One random life. The same rules as normal creation: 27 points, the background's increase, its skills and gear."""
    land = region(region_key)
    past = next((row for row in backgrounds() if row["name"] == background), None) or chance.choice(backgrounds())
    first = chance.sample(past["abilities"], 2)
    order = first + chance.sample([key for key in ABILITIES if key not in first], 4)
    bought = dict(zip(order, chance.choice(SPREADS)))
    rise = chance.choice(({first[0]: 2}, {first[0]: 1, first[1]: 1}))
    scores = {key: bought[key] + rise.get(key, 0) for key in ABILITIES}
    known = insights()
    insight = known[chance.choice([name for name in past["origins"] if name in known] or list(known))]
    trades = _trades(past["trades"])
    trained = [*past["skills"], *trades]
    trained.append(_settled(chance.choice([one for one in insight["training"] if one not in trained] or insight["training"])))
    lean = chance.choice("fm")
    name = names.generate(chance.randrange(2**40), style=chance.choice(("classic", "double", "double", "compound")), lean=lean, avoid=taken)
    count, sides, worth = PURSE[past["wealth"]]
    printed = re.search(r"purse.*?\((\S+) (\w+)\)", "; ".join(past["equipment"]))  # two backgrounds bring a purse of their own
    hp = max(1, 6 + mod(scores["CON"]))
    return {
        "region": region_key, "name": name["name"], "hanzi": name["hanzi"], "meaning": name["meaning"], "lean": lean,
        "age": chance.randint(16, 24), "home": chance.choice(land["homes"]), "reason": chance.choice(land["reasons"]),
        "background": past["name"], "wealth": past["wealth"], "abilities": scores,
        "bought": bought, "rise": rise, "rises": past["abilities"],  # what the birth page needs to spend the points anew
        "trained": list(dict.fromkeys(trained)),
        "insight": {"name": insight["name"], "text": insight["text"]}, "equipment": _gear(past["equipment"], trades),
        "coin": roll(printed[1])[0] * COINS[printed[2]] if printed else roll(f"{count}d{sides}")[0] * worth, "hp": hp, "max_hp": hp, "level": 0}


@lru_cache(maxsize=1)
def kits() -> dict[str, tuple[str, str]]:
    """The Path Starting Kits as the Bible prints them: the gear bundle and the coin of each path."""
    text = (BOOK / "12_economy_equipment_and_treasures.md").read_text(encoding="utf-8").split("## Path Starting Kits", 1)[1].split("\n---", 1)[0]
    return {path: (gear, coin) for path, gear, coin in re.findall(r"^\| \*\*(.+?)\*\* \| (.+) \| \*\*(.+?)\*\* \|$", text, re.M)}


def kit(path: str) -> dict:
    """What a new disciple may take: the gear bundle with its choices made and the purse that belongs to it, or the coin."""
    printed, coin = kits()[path]
    parts = printed.replace("*", "").split("; ")
    arms = [re.split(r",\s*(?:or\s+)?", listed) for listed in re.findall(r"weapon \((.+?)\)", "; ".join(parts))]
    gear = [chance.choice(re.split(r" or (?![^(]*\))", part)) for part in parts[:-1]]  # an "or" inside brackets belongs to the brackets
    gear = [chance.choice(arms[0]) if "weapon" in item else re.sub(r"^1 ", "", item) for item in gear]
    return {"gear": [item[0].upper() + item[1:] for item in gear], "purse": parts[-1], "coin": coin}


def _settled(named: str) -> str:
    """A loose entry such as "1 Artisan's Tool" made into one real thing."""
    return next((chance.choice(kinds) for words, kinds in LOOSE if re.search(words, named.lower())), named)


def _trades(listed: str) -> list[str]:
    """The background's tools and languages with its choices made: "A, B, or C" is one of them, "A, B or C" is A and one of the others."""
    out = []
    for group in listed.split(";"):
        parts = [part.strip() for part in re.split(r",\s*(?:or\s+)?", group)]
        for choices in [parts] if ", or " in group else [part.split(" or ") for part in parts]:
            out.append(_settled(chance.choice(choices)))
    return list(dict.fromkeys(out))


def _gear(listed: list[str], trades: list[str]) -> list[str]:
    """The background's equipment with its choices made. Its purse is counted in the coin instead."""
    out = []
    for item in listed:
        last = item.split()[-1]
        item = re.sub(r"^1 ", "", chance.choice(item.split(" or ")))
        item = re.sub(r"([\w']+)/([\w']+)", lambda pair: chance.choice(pair.groups()), item)
        if item.endswith("'s"):
            item += f" {last}"
        if "weapon" in item:
            item = chance.choice(SIMPLE)
        if item == "Artisan's Tool":
            item = next((one for one in trades if one in CRAFTS), CRAFTS[0])
        if not item.startswith("purse"):
            out.append(item[0].upper() + item[1:])
    return out


def dice(words: str) -> str:
    """The dice named in what the game master wrote, if any: "1d6, a knife" -> "1d6"."""
    return (re.search(r"\d*d\d+(?:\s*[+-]\s*\d+)?", words) or [""])[0]


def roll(dice: str) -> tuple[int, str]:
    """``2d6+1`` -> its total and how it fell."""
    count, sides, extra = re.match(r"(\d*)d(\d+)\s*([+-]\s*\d+)?", dice).groups()
    fell = [chance.randint(1, int(sides)) for _ in range(int(count or 1))]
    extra = int((extra or "0").replace(" ", ""))
    return max(0, sum(fell) + extra), " + ".join(map(str, fell)) + (f" {extra:+d}" if extra else "")


def key(who: dict) -> str:
    """The ability a cultivator's path rests on; of several, the best."""
    return max({"Body Refining": ("STR", "DEX", "CON"), "Qi Cultivation": ("INT", "CHA"), "Spirit Awakening": ("WIS",)}[who["path"]], key=who["abilities"].get)


def check(who: dict, skill: str, difficulty: str, edge: str = "") -> dict:
    """A d20 test. ``who`` is the character's sheet; ``skill`` is a skill or an ability."""
    number = re.search(r"\d+", difficulty)
    dc = int(number[0]) if number else next((value for word, value in EASE.items() if word in difficulty.lower()), 13)
    named = next((name for name in SKILLS if name.lower() == skill.strip().lower()), None)
    if skill == "Cultivation" and who["level"]:
        named = skill
    ability = key(who) if named == "Cultivation" else SKILLS.get(named) or next((each for each in ABILITIES if skill.strip().upper().startswith(each)), "WIS")
    bonus = mod(who["abilities"][ability]) + (2 if who["level"] and named in (*who["trained"], "Cultivation") else 0)  # a mortal's proficiency bonus is +0
    tilt = "advantage" if edge.lower().startswith("adv") else "disadvantage" if edge.lower().startswith("dis") else ""
    fell = [chance.randint(1, 20) for _ in range(2 if tilt else 1)]
    kept = (max if tilt == "advantage" else min)(fell)
    return {"skill": named or ability, "ability": ability, "dc": dc, "dice": fell, "kept": kept, "bonus": bonus,
            "total": kept + bonus, "edge": tilt, "passed": kept + bonus >= dc}


def hurt(who: dict, amount: int) -> str:
    """Take damage. Returns what became of them: "", "dying" or "dead"."""
    left = who["hp"] - amount
    who["hp"] = max(0, left)
    if left > 0:
        return ""
    if who.get("dying") or -left >= who["max_hp"]:
        bad = who.get("dying", {}).get("bad", 0) + 1
        if -left >= who["max_hp"] or bad >= 3:
            who.pop("dying", None)
            return "dead"
        who["dying"]["bad"] = bad
        return "dying"
    who["dying"] = {"good": 0, "bad": 0}
    return "dying"


def awaken(who: dict, path: str, aspect: str) -> None:
    """The first level: a path, an Aspect, its hit die and a proficiency bonus of +2."""
    die = 12 if path == "Body Refining" else 8
    hp = max(1, die + mod(who["abilities"]["CON"]))
    who.update(level=1, path=path, aspect=aspect, die=die, hit_die=1, hp=hp, max_hp=hp)


def heal(who: dict, amount: int) -> None:
    who["hp"] = min(who["max_hp"], who["hp"] + amount)
    who.pop("dying", None)


def cling(who: dict) -> dict:
    """One death saving throw."""
    fell, state = chance.randint(1, 20), who["dying"]
    if fell == 20:
        heal(who, 1)
        return {"die": fell, "end": "awake"}
    state["good" if fell >= 10 else "bad"] += 2 if fell == 1 else 1
    if state["bad"] >= 3:
        who.pop("dying")
        return {"die": fell, "end": "dead"}
    if state["good"] >= 3:
        who.pop("dying")
        return {"die": fell, "end": "stable"}
    return {"die": fell, "end": "", **state}


def rest(who: dict, long: bool) -> str:
    if long:
        who.update(hp=who["max_hp"], hit_die=1)
        return "all wounds"
    if who.get("hit_die", 1) and who["hp"] < who["max_hp"]:
        total, _ = roll(f"1d{who.get('die', 6)}{mod(who['abilities']['CON']):+d}")
        who["hit_die"] = 0
        heal(who, max(1, total))
        return f"{max(1, total)} hit points"
    return "nothing"


def coins(amount: int) -> str:
    """Copper cash in the largest coins that fit."""
    left, parts = abs(amount), []
    for name, worth in (("GT", 100), ("ST", 10), ("CC", 1)):
        if left // worth:
            parts.append(f"{left // worth} {name}")
            left %= worth
    return ("−" if amount < 0 else "") + (" ".join(parts) or "0 CC")
