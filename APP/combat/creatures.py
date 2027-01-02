"""A creature of the bestiary (APP/creatures) as a fighter.

``beast.build`` makes the creature: its body, its Core, its practice and every number. Here it gets the shape of a character's sheet, so that
one compiler makes both, and its printed abilities as records. Every number (an attack's bonus, dice and reach, a DC, damage) is read from the
printed text; what the text means is a row of rules/creatures/*.json, by body ("sky_dragon.adult": once it is grown; or "any", "core", "imprint", "practice", "template") and
printed name. A plain attack needs no row. A row is the parts of an ability record (range, area, target, cost, effects, blocks ...) and:
  "then": [...]           what a hit does besides the printed damage; in an art, what its one melee attack does ("$strike")
  "or": "bloodied"        the state in which the second printed damage is dealt instead of the first
  "strike": "Bite"      use its printed attack as "$strike" with extra "then" effects
  "strikes": ["Bite", ...]  what it does in this one Action, one after the other: each attack after the first may go to another enemy in its reach
  "economy", "needs", "when", "button"  its activation: what it costs when the section does not say it, a state its user must be in, the trigger of a Reaction, a free
                          act of its own turn ("no_action")
  "summon": {...}         its starting companions, as a source in summons.json, with an optional steed
  "uses": "breath"        the use it shares with its other abilities that name the same one
  "story": true           nothing that happens in a fight
"$hurt", "$hurt2" ... stand for the printed damages in their order, as damage effects; "$dice" and "$flat" for the first dice it prints; "$hit_die" for one of its Hit Dice (their pool: "hit_dice"); "$me" for the
ability's own id; "$Bite" for another ability of the creature, done now; "$reach", "$push", "$pb" ... for the number that the pack put into this place of the text. In a Divine beast's rows ("divine": "refusal", "<Aspect>.law", "<Aspect>.miracle"): "$stroke" for
its divine stroke, "$another_stroke" for one more at any enemy in range, "$opening" ... for the words of its page.
"""
from __future__ import annotations

from bisect import bisect
from fractions import Fraction
from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Any, Iterator

from creatures import beast
from path_keys import BODY_REFINING, BY_SHORT_NAME, QI_CULTIVATION

from .gate2_runtime_models import DiceSpec
from .summons import ABILITIES, _mod

ROWS = Path(__file__).resolve().parent / "rules" / "creatures"
PREFIX = "beast."  # a creature's id among the fighters: the prefix, its kind, what tells it from the others of its kind
FIGHTER = re.compile(r"beast\.(.+)\.[0-9a-f]{12}")
GUEST = re.compile(rf"guest-({'|'.join([*beast.ANIMALS, *beast.BODIES])})-")
SECTIONS = {"traits": "passive", "actions": "action", "bonus_actions": "bonus_action", "reactions": "reaction"}
SPEEDS = {"": "walking_ft", "Climb ": "climbing_ft", "Swim ": "swimming_ft", "Fly ": "flying_ft", "Burrow ": "burrowing_ft"}
SKILL_ABILITY = {skill: ability for ability, skills in beast.SKILLS.items() for skill in skills}
FEATURES = {  # what a wild cultivator has of its Path, from which Cultivation Level on
    "Body": {"iron_fist": 1, "stomping_step": 1, "stamina_guard": 2, "extra_attack": 5, "body_tempering": 5, "refined_iron_fist": 5, "core_tempering_expression": 10,
             "extra_attack_improvement": 11, "blood_pump": 15, "heavenly_fist": 17, "perfected_core_tempering": 17, "immortal_body": 20},
    "Qi": {"qi_sensing": 1, "qi_technique_potency": 1, "qi_armor": 5, "golden_core_form": 10, "golden_core_efficiency": 11, "nascent_soul": 15, "perfected_golden_core": 17, "immortal_of_qi": 20},
    "Spirit": {"spiritual_sense": 1, "soulward_response": 1, "the_mark_goes_deeper": 1, "slip_the_flesh": 2, "domain_pressure": 5, "the_soul_leaves_last": 5, "half_out_of_the_world": 7, "soul_armor": 11,
               "immortal_spirit": 20}}
CHOICES = {BODY_REFINING + ".feature.core_tempering_expression": {"choice": "blood_furnace"}, QI_CULTIVATION + ".feature.golden_core_form": {"choice": "stable"}}
HEAD = re.compile(r"(?:(?:^|(?<=\n))([^.\n(—]{2,60}?)|(?<=[.!”] )([A-Z][\w’'-]*(?: (?:of|the|under|and|to|in|for|from|with|a|[A-Z][\w’'-]*))*))(?: \(([^)]*)\))?(?:\.| —) ")
ROLL = re.compile(r"(Melee|Ranged|Melee or Ranged) Attack Roll: \+(\d+)[^,]*, (?:reach (\d+))?(?:[^:]*?range (\d+)(?:/(\d+))?)?[^:]*Hit: ")
TYPES = "Acid|Bludgeoning|Cold|Fire|Force|Lightning|Necrotic|Piercing|Poison|Psychic|Radiant|Slashing|Thunder"
DICE = r"(\d+)d(\d+)(?: ?([+−–-]) ?(\d+))?"
HURT = re.compile(rf"(?:(?:\d+ \()?{DICE}\)?|(\d+)(?= \w+ damage)) ({TYPES})\b(?: damage)?")  # "7 (1d8 + 3) Slashing", "11d8 Bludgeoning", "1 Piercing damage"


CR = ["0", "1/8", "1/4", "1/2", *map(str, range(1, 61))]
CR_HP = [3.5, 21, 42.5, 60, *(78 + 15 * n for n in range(19)), *(378 + 45 * n for n in range(41))]  # the middle of each rating's Hit Points
CR_DAMAGE = [.5, 2.5, 4.5, 7, *(11.5 + 6 * n for n in range(19)), *(131.5 + 18 * n for n in range(41))]  # and of its damage in a round


def _place(row: list[float], value: float) -> float:
    """Where a number stands in a row of the ratings, between two of them as well."""
    at = max(1, min(bisect(row, value), len(row) - 1))
    return at - 1 + (value - row[at - 1]) / (row[at] - row[at - 1])


def _strength(body: dict[str, Any], template: dict[str, Any] | None) -> tuple[int, str]:
    """The Cultivation Level a creature is a match for, and its strength in words. The bodies of the first pages have a Challenge Rating, the
    others the strength of a Cultivation Level. A template moves it by the mean of what it adds in defence (Hit Points, 2 Armor Class a step) and in damage."""
    level = body.get("level", 4 * body["pb"] - 7) if body["cr"] == "—" else 0
    at = CR.index(str(level) if level else body["cr"])
    if template:
        count, sides = map(int, template["extra_damage"].split("d"))
        tougher = _place(CR_HP, body["hp"]) - _place(CR_HP, body["hp"] - template["extra_hp"]) + template["ac"] / 2
        harder = _place(CR_DAMAGE, CR_DAMAGE[at] + count * (sides + 1) / 2) - at
        at += max(1, round((tougher + harder) / 2))
    least = max(1, int(Fraction(CR[at])))
    return least, f"CL {least}" if "level" in body else f"CL {least}–{least + 3}" if level else f"CR {CR[at]}"


def _card(animal: str, body: dict[str, Any], cl: int = 0, divine: dict[str, Any] | None = None, template: dict[str, Any] | None = None, great: bool = False) -> dict[str, Any]:
    """What the fighter picker shows of a creature."""
    group = "Dragon" if animal in beast.DRAGONS else "Spirit Beast" if animal in beast.SPIRITS else "People" if animal in beast.PEOPLES else "Animal"
    least, strength = _strength(body, template)
    if great:
        group = "Great beast"
    elif animal in beast.GUN_WILDS:
        group = "Gun Wilds"
    elif animal in beast.DESERT:
        group = "Desert dead"
    if divine:
        group, least, strength = f"Divine beast of {divine['aspect']}", divine["source_cl"], f"CL {divine['source_cl']}"
    return {"path": group, "paths": [group], "cultivation_level": max(cl + beast.worth(template), least),
            "line": " · ".join([strength, group, *([template["name"]] if template else []), body["size"], f"{body['hp']}\u00a0HP", *([f"cultivates at CL {cl}"] if cl else [])])}


def _picture(kind: str) -> str:
    kind = beast.BODIES.get(kind, {}).get("icon", kind)
    return f"/static/tabletop/creature_icons/{kind}.webp"


def picture(project_id: str) -> str | None:
    """The picture of its kind, for its token; None for whoever is no creature of the bestiary. A dungeon's beast shows it until its own is painted."""
    found = FIGHTER.fullmatch(project_id) or GUEST.match(project_id)
    return _picture(found[1]) if found else None


def kind_of(animal: str, adult: bool) -> str:
    return f"{animal}.adult" if adult else animal


@lru_cache(maxsize=1)
def kinds() -> list[dict[str, Any]]:
    """Every body of the bestiary, for the fighter picker."""
    bodies = [*((animal, False, body) for animal, body in beast.ANIMALS.items()), *((animal, False, beast.spirit_body(animal)) for animal in beast.BODIES),
              *((animal, adult, beast.dragon_body(animal, adult=adult)) for animal in beast.DRAGONS for adult in (False, True))]
    cards = [{"kind": kind_of(animal, adult), "animal": animal, "adult": adult, "display_name": body["name"], "token_url": _picture(kind_of(animal, adult)),
             "most_cl": 40 if animal in beast.DRAGONS else 20, **_card(animal, body)}
             for animal, adult, body in bodies]
    for key, rule in beast.GREAT.items():
        animal = rule["animal"]
        body = beast.build(**beast.great_build(key))["body"]
        cards.append({"kind": f"great.{key}", "great": key, "animal": animal, "adult": False,
                      "display_name": rule["name"], "token_url": _picture(animal), **_card(animal, body, great=True)})
    return sorted(cards, key=lambda card: card["display_name"])


def bodies() -> dict[str, str]:
    """The stronger bodies any creature can have, for the fighter picker."""
    return {key: row["name"] for key, row in beast.TEMPLATES.items()}


def forms(animal: str, adult: bool) -> list[dict[str, Any]]:
    """What each stronger body makes of this animal, for the fighter picker."""
    grown = {key: beast.build(animal, adult=adult, core="base", template=key) for key in (None, *beast.TEMPLATES)}
    return [{"template": key, "name": age["name"], "strength": _strength(made["body"], made.get("template"))[1], "hp": made["body"]["hp"], "ac": made["body"]["ac"], "damage": age.get("extra_damage"),
             "power": age.get("trait"), "text": age.get("rule"), "story": bool(key) and bool((rows()["template"].get(age["trait"]) or {}).get("story"))}
            for key, made in grown.items() for age in [made.get("template") or {"name": "Ordinary"}]]


def divinities() -> dict[str, str]:
    """The Aspects a Divine beast can be of, for the fighter picker."""
    return {aspect: row["aspect"] for aspect, row in sorted(beast.DIVINE["aspects"].items(), key=lambda one: one[1]["aspect"])}


def _built_card(creature: dict[str, Any]) -> dict[str, Any]:
    card = _card(creature["animal"], creature["body"], (creature.get("cultivation") or {}).get("cl", 0), creature.get("divine"), creature.get("template"), "great" in creature)
    if "divinity" in creature:
        card["cultivation_level"] = max(card["cultivation_level"], creature.get("source_cl", 0))
        card["line"] += " · " + creature["body"]["sign"]
    if nest := creature.get("infestation"):
        card["cultivation_level"] = nest["level"]
        card["line"] = card["line"].replace(" · ", f" · {nest['stage'].title()}, Gun of CL {nest['level']} · ", 1)
    return card


@lru_cache(maxsize=512)
def made(project_id: str, written: str) -> dict[str, Any]:
    """A creature among the fighters, for the fighter picker."""
    creature = beast.build(**json.loads(written)["beast"])
    return {"project_id": project_id, "display_name": creature["name"], "creature": True, "token_url": picture(project_id), **_built_card(creature)}


@lru_cache(maxsize=None)
def rows() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for path in sorted(ROWS.glob("*.json")):
        for owner, abilities in json.loads(path.read_text(encoding="utf-8")).items():
            out.setdefault(owner, {}).update(abilities)
    return out


def _amount(count: str, sides: str, sign: str, more: str) -> dict[str, Any]:
    return {"dice": {"count": int(count), "sides": int(sides)}, "flat": int(more or 0) * (1 if sign in ("", "+") else -1)}


def _damages(text: str) -> list[dict[str, Any]]:
    """Each printed damage in its order."""
    return [{"type": "damage", "applies_to": "target", "damage_types": [kind.lower()], **({"flat": int(flat)} if flat else _amount(*dice))}
            for *dice, flat, kind in HURT.findall(text)]


def _said(rule: str, text: str) -> dict[str, int]:
    """The whole numbers the pack filled its rule with, by the names it gives them: "{reach} ft" said as "60 ft"."""
    found = re.fullmatch(re.sub(r"\\{\w+\\}", "(.+?)", re.escape(rule)), text, re.DOTALL)
    return {name: int(number) for name, number in zip(re.findall(r"{(\w+)}", rule), found.groups()) if number.isdigit()}


def _filled(part: Any, words: dict[str, Any]) -> Any:
    if isinstance(part, dict):
        return {key: _filled(value, words) for key, value in part.items()}
    if isinstance(part, list):
        return [_filled(value, words) for value in part]
    return words[part[1:]] if isinstance(part, str) and part[:1] == "$" else part


def _until_undone(row: dict[str, Any]) -> dict[str, Any]:
    """Law, Refusal and Miracle of a Divine beast hold until somebody fulfils its opening, which can be done once."""
    def bound(line: dict[str, Any]) -> dict[str, Any]:
        own = line.get("self") or []
        return {**line, "self": [*([own] if isinstance(own, str) else own), "not undone"]} if "block" in line or line["type"] == "on_event" else line

    return {"needs": "not undone", **row, **{part: [bound(line) for line in row[part]] for part in ("blocks", "effects") if part in row}}


def _with_strokes(row: dict[str, Any]) -> dict[str, Any]:
    if "options" in row:
        return {**row, "options": [_with_strokes(option) for option in row["options"]]}
    return {**row, "effects": [*row["effects"], "$another_stroke", "$another_stroke"]}


def _another(effect: dict[str, Any], range_ft: int, asked: str | None = None) -> dict[str, Any]:
    """A later part of the same Action: at whom the first was aimed, or at another enemy in this range ("asked": a state it must be in)."""
    return {"type": "extra_targets", "who": "hostile", "count": 1, "range_ft": range_ft, "sight": False, **({"requires_state": asked} if asked else {}), "effects": [effect]}


def _speed(text: str) -> dict[str, Any]:
    return {**{SPEEDS[mode or ""]: int(feet) for mode, feet in re.findall(r"(Climb |Swim |Fly |Burrow )?(\d+) ft", text)}, **({"hover": True} if "hover" in text else {})}


def printed(text: str) -> Iterator[tuple[str, str, str]]:
    """Each ability of one section of a stat block: its name, what stands in brackets behind it, and what it says."""
    starts = []
    for head in HEAD.finditer(text):  # "Breath (Recharge 5–6). Part the Sky. ...": a name right behind a name is its subtitle
        if not starts or head.start() > starts[-1].end():
            starts.append(head)
    for found, end in zip(starts, [*(row.start() for row in starts[1:]), len(text)]):
        yield found[1] or found[2], found[3] or "", text[found.end():end].strip()


class _Body:
    """The abilities of one built creature as records, by id."""

    def __init__(self, made: dict[str, Any]) -> None:
        self.made, self.body, self.records, self.numbers = made, made["body"], {}, {}
        self.table = {**rows()["any"], **rows().get(made["animal"], {}), **(rows().get(f"{made['animal']}.adult", {}) if self.body.get("dragon_age") == "Adult" else {})}
        self.pools = {"Hit Dice": made["hit_dice_available"]} if "hit_dice_available" in made else {}
        scores, pb = self.body["scores"], self.body["pb"]
        strike, against = self.body["attack_key"] or "STR", self.body["dc_key"] or self.body["attack_key"] or "STR"
        self.own = {"pb": pb, "attack_bonus": pb + _mod(scores[strike]), "save_dc": 8 + pb + _mod(scores[against]), "key_mod": _mod(scores[strike])}
        found = [(economy, *ability) for section, economy in SECTIONS.items() for ability in printed(self.body.get(section) or "")]
        if twice := re.match(r"Multiattack\. It makes two (.+?) attacks\.", self.body.get("actions") or ""):
            self.table["Multiattack"] = {"strikes": [twice[1], twice[1]]}
        self.strikes, self.done = {}, {}
        self.sense_when = {}
        for _, name, _, text in found:
            if strike := self.strike(name, text):
                self.strikes[name] = strike
            self.done[name] = self.attack(name) if strike else {"type": "use_now", "of": self.key(name)}
        self.arm = max((strike["reach_ft"] for strike in self.strikes.values()), default=0) or 5
        for economy, name, limit, text in found:
            self.add(name, text, economy, self.table.get(name) or {}, limit)
            if other := self.table.get(name, {}).get("alternate"):
                self.add(other["name"], text, economy, {k: v for k, v in other.items() if k != "name"})
        self.rest()

    def rest(self) -> None:
        """What makes it more than an animal: its Core and Imprint, its practice, its great age and its divinity."""
        made, table = self.made, rows()
        if great := made.get("great"):
            blow, = self.strikes
            turn, defense = table["great"]["turn"], table["great"]["defense"]
            self.add(turn["name"], turn["text"].format(blow), "action", {"strikes": [blow, blow]})
            self.add(defense["name"], defense["text"], "reaction",
                     {**table["divine"]["refusal"], "use_limit": "once_per_scene"})
            self.add(great["title"], great["warning"] + ". " + great["rule"], "passive", table["great"]["warning"],
                     more={**great, "ended": "ended " + great["warning"].lower()})
        for name, text in (made.get("core_features") or {}).items():
            self.add(name, text, "passive", table["core"].get(name) or {}, rule=beast.GRAPH["features"][made["imprint"]["core"]][name])
        if gift := made.get("imprint"):
            self.add(gift["name"], gift["rule"], "passive", table["imprint"].get(f"{gift['row']}.{gift['column']}") or {})
            self.records[self.key(gift["name"])]["text"] = "\n".join([gift["rule"], *beast.bounds(gift)])
        if age := made.get("template"):
            blow = re.sub(r".*?(\+\d+) melee, reach (\d+) ft, ", r"Melee Attack Roll: \1, reach \2 ft. Hit: ", age["blow"])
            self.strikes["Body blow"] = self.strike("Body blow", blow)
            self.add("Body blow", blow, "action", {})
            self.add("Weight of years", age["weight"], "passive", table["template"]["Weight of years"])
            self.add(age["trait"], age["rule"], "passive", table["template"].get(age["trait"]) or {}, rule=beast.TEMPLATES[age["id"]]["rule"])
        if divine := made.get("divine"):
            self.own = {"cl": divine["source_cl"], "pb": self.own["pb"], "attack_bonus": divine["attack"], "save_dc": divine["dc"], "key_mod": divine["attack"] - self.own["pb"]}
            stroke = {"type": "attack", "attack_kind": "cultivation", "count": 1, "name": divine["stroke"], "reach_ft": 240, "on_hit": _damages(f"{divine['damage']} {divine['damage_type']}"), "on_miss": []}
            words = {**divine, "stroke": stroke, "another_stroke": _another(stroke, 240)}
            for part, name, economy in (("manifest", divine["stroke"], "action"), ("refusal", "Refusal", "reaction"), ("law", f"The Law: {divine['title']}", "passive"),
                                        ("miracle", f"The Miracle: {divine['title']}", "action"), ("break", "The opening", "passive")):
                row = {**table["divine"].get(part, {}), **table["divine"].get(f"{divine['id']}.{part}", {})}
                if part != "manifest":
                    row = _until_undone(row)
                if part == "miracle" and "story" not in row:  # it takes the place of one of the three strokes
                    row = _with_strokes(row)
                self.add(name, divine[part], economy, row, more=words)
        if practice := made.get("cultivation"):
            art = practice["dao"]
            self.own = {"pb": practice["pb"], "attack_bonus": practice["attack"], "save_dc": practice["dc"], "key_mod": practice["attack"] - practice["pb"]}
            self.add(art["name"], art["rule"], art["action"].lower(), table["practice"].get(art["id"]) or {}, rule=beast.DAOS[art["id"]]["rule"], cost=[[{"resource": "cp", "amount": art["cost"]}]])

    def key(self, name: str) -> str:
        return f"{PREFIX}{self.made['animal']}.{re.sub(r'[^a-z0-9]+', '_', name.lower()).strip('_')}"

    def strike(self, name: str, text: str) -> dict[str, Any] | None:
        """A printed attack: its roll, its reach or range, the weapon's own damage and what a hit does besides."""
        if not (roll := ROLL.match(text)):
            return None
        row, damages = self.table.get(name) or {}, _damages(text[roll.end():])
        words = {"me": self.key(name), **self.done, **{f"hurt{number or ''}": damage for number, damage in enumerate(damages, 1) if number > 1}}
        first = damages[0]
        dice, flat = first.get("dice"), first.get("flat", 0)
        weapon = {"damage": {**(dice or {"count": 1, "sides": 2}), "modifier": flat if dice else 0}, **({} if dice else {"fixed_damage": flat}),
                  "damage_type": first["damage_types"][0].upper(), "damage_types": [first["damage_types"][0].upper()]}
        if "or" in row:
            other = damages[1]
            weapon["in_state"] = [{"name": row["or"], "damage": {**other["dice"], "modifier": other.get("flat", 0)}}]
        plus = [damages[1]] if len(damages) > 1 and re.match(r"[^.]*? damage,? plus ", text[roll.end():]) else []
        return {"name": name, "bonus": int(roll[2]), "reach_ft": int(roll[3] or 0), "range_ft": int(roll[4] or 0), "long_range_ft": int(roll[5] or 0), "weapon": weapon, "average": flat + (dice["count"] * (dice["sides"] + 1) // 2 if dice else 0),
                "then": [*plus, *_filled(row.get("then") or [], words)], "dc": self.dc(text)}

    def dc(self, text: str) -> dict[str, int]:
        return {"save_dc": int(found[1])} if (found := re.search(r"DC (\d+)", text)) else {}

    def attack(self, name: str) -> dict[str, Any]:
        """This attack as a part of an ability: its damage and its DC spelled out, since the ability has no weapon of its own."""
        made = self.strikes[name]
        weapon = made["weapon"]
        then = json.loads(json.dumps(made["then"]).replace('"technique_save_dc"', str(made["dc"].get("save_dc", '"technique_save_dc"'))))
        damage = {"type": "damage", "applies_to": "target", "damage_types": [weapon["damage_type"].lower()],
                  **({"flat": weapon["fixed_damage"]} if "fixed_damage" in weapon else {"dice": {key: weapon["damage"][key] for key in ("count", "sides")}, "flat": weapon["damage"]["modifier"]})}
        return {"type": "attack", "attack_kind": "unarmed" if made["reach_ft"] else "ranged", "count": 1, "name": name, "reach_ft": made["reach_ft"] or made["range_ft"], "on_hit": [damage, *then], "on_miss": []}

    def again(self, name: str) -> dict[str, Any]:
        """A later attack of the same Action keeps its own targeting rule."""
        if name not in self.strikes:
            return self.done[name]
        target = self.table.get(name, {}).get("target") or {}
        return _another(self.done[name], self.strikes[name]["reach_ft"] or self.strikes[name]["range_ft"], target.get("requires_state"))

    def add(self, name: str, text: str, economy: str, row: dict[str, Any], limit: str = "", rule: str = "", cost: list[Any] = [], more: dict[str, Any] = {}) -> None:
        key, made = self.key(name), self.strikes.get(name)
        words = {"me": key, **self.done, **{f"hurt{number if number > 1 else ''}": damage for number, damage in enumerate(_damages(text), 1)}, **(_amount(*found[0]) if (found := re.findall(DICE, text)) else {}), **_said(rule or text, text), "hit_die": {"count": 1, "sides": int(self.body["hit_dice"].split("d")[1].split("+")[0].split("-")[0])}, **more}
        if base := row.get("strike"):
            blow = self.done[base]
            words["strike"] = {**blow, "on_hit": [*blow["on_hit"], *_filled(row["then"], words)]}
        elif "then" in row and not made:
            words["strike"] = {"type": "attack", "attack_kind": "cultivation_melee", "count": 1, "name": name, "reach_ft": self.arm, "on_hit": [words["hurt"], *_filled(row["then"], words)], "on_miss": []}
        parts = {word: value for word, value in _filled(row, words).items() if word not in ("then", "or", "strike", "strikes", "story", "alternate")}
        effects, blocks, use = list(parts.pop("effects", [])), list(parts.pop("blocks", [])), parts.pop("use_limit", None)
        self.sense_when.update(parts.pop("sense_when", {}))
        if "strike" in words:
            parts.setdefault("range", {"kind": "feet", "feet": words["strike"]["reach_ft"]})
        if made and made["reach_ft"] and not limit:
            economy = "passive"
            blocks.append({"block": "natural_weapon", **{word: made[word] for word in ("name", "reach_ft", "weapon", "average")}, "on_hit": made["then"]})
        elif made:
            effects.insert(0, self.done[name])
            parts.setdefault("range", {"kind": "feet", "feet": made["reach_ft"] or made["range_ft"], **({"long_feet": made["long_range_ft"]} if made["long_range_ft"] else {})})
        if row.get("strikes"):
            first, *more = row["strikes"]
            if target := self.table.get(first, {}).get("target"):
                parts.setdefault("target", target)
            parts["range"] = {"kind": "feet", "feet": self.strikes[first]["reach_ft"] or self.strikes[first]["range_ft"]}
            effects = [self.done[first], *(self.again(one) for one in more), *effects]
        activation = {"economy": parts.pop("economy", economy), "trigger": None, "requirement": None, **{word: parts.pop(name) for name, word in (("needs", "needs"), ("when", "trigger_reading"), ("button", "button"), ("summon", "summon")) if name in parts}}
        if shared := parts.pop("uses", None):
            count = re.search(rf"\b(one|two|three|four) {shared}\b", (self.body.get("traits") or "") + " " + text, re.I)
            self.pools[shared.title()] = ("one", "two", "three", "four").index(count[1].lower()) + 1 if count else 1
            cost = [[*(parts.pop("cost", None) or [[]])[0], {"resource": shared, "amount": 1}]]
        if recharge := re.search(r"Recharge (\d)", limit):
            use = None if shared else "once_per_scene"
            effects.append({"type": "on_event", "event": "turn_start", "by": "self", "effects": [{"type": "recharge", "of": shared or key, "on": int(recharge[1])}]})
        elif "/Day" in limit:
            use = "once_per_long_rest"
        self.numbers[key] = {**self.own, **({"attack_bonus": made["bonus"]} if made else {}), **self.dc(text)}
        self.records[key] = {
            "mechanic_id": key, "kind": "creature_ability", "name": name, "aspect_id": None, "activation": activation, "cost": cost,
            "duration": {"kind": "instant", "amount": None, "concentration": False}, "text": text, "target": {"kind": "one_creature", "text": "One creature"},
            **parts, "effects": effects, "use_limit": use, **({"blocks": blocks} if blocks else {})}


def _defenses(body: dict[str, Any]) -> list[dict[str, Any]]:
    """Its printed Resistances and Immunities, damage types and conditions alike."""
    out = []
    for kind, word in (("resistance", "resistances"), ("immunity", "immunities")):
        listed = re.split(r"[,;] ?", body.get(word) or "")
        types = [part.upper() for part in listed if re.fullmatch(TYPES, part)]
        out += [{"block": "defense", "defenses": [{"kind": kind, "damage_types": types}]}] if types else []
        out += [{"block": "condition_immunity", "conditions": conditions}] if (conditions := [part.lower() for part in listed if part and part.upper() not in types]) else []
    return out


def nature(animal: str, cultivation: dict[str, Any] | None) -> dict[str, int]:
    """The Aspects whose Dao it moves by, for the computer that plays it: those of the practices its body would find by itself, its own above all."""
    ways = {way: 0 for way in beast.choices_for(animal)}
    if cultivation:
        ways[cultivation["dao"]["id"]] = cultivation["cl"]
    return {f"tianxia.aspect.{beast.DAOS[way]['verb'].split('.')[0]}": talents for way, talents in ways.items()}


def sheet(build: dict[str, Any]) -> dict[str, Any]:
    """The creature in the shape of a character's sheet, its abilities and their numbers with it."""
    made = beast.build(**build)
    body, cultivation = made["body"], made.get("cultivation")
    scores, abilities = body["scores"], _Body(made)
    if hide := _defenses(body):
        abilities.add("Hide", "; ".join(f"{word.title()}: {body[word]}" for word in ("resistances", "immunities") if body.get(word)), "passive", {"blocks": hide})
    path, level = (BY_SHORT_NAME[cultivation["path"]], cultivation["cl"]) if cultivation else (None, body.get("level", 1))
    match = _built_card(made)["cultivation_level"]  # the level it is a match for: a beast that never cultivated is not a beginner
    if "infestation" in made or "divinity" in made and not cultivation:
        level = match
    key = cultivation["key"] if cultivation else body["attack_key"] or "STR"
    features = [f"{path}.feature.{name}" for name, since in FEATURES.get(cultivation["path"], {}).items() if level >= since] if cultivation else []
    page = {
        **({"gun": made.pop("gun")} if "gun" in made else {}),
        "identity": {"display_name": made["name"], "name": made["name"], "species": body["name"], "creature_types": made["creature_types"], "size": body["size"], "cultivation_level": level,
                     "realm": cultivation["realm"] if cultivation else None, "key_ability": key, "proficiency_bonus": body["pb"], "path_id": path, "path_ids": [path] if path else [],
                     "paths": [{"path_id": path, "effective_cl": level, "key_ability": key}] if path else []},
        "ability_scores_and_statistics": {
            "abilities": [{"ability": ability, "score": scores[ability], "modifier": _mod(scores[ability])} for ability in ABILITIES],
            "armor_class": {"value": body["ac"]}, "initiative": {"bonus": body["initiative"]}, "speed": _speed(body["speed"]), "hit_points": {"maximum": body["hp"]},
            "primary_resource": {"name": cultivation["pool"], "maximum": cultivation["maximum"]} if cultivation else None, "saving_throws": body["saves"],
            "skills": [{"skill": skill, "ability": SKILL_ABILITY[skill], "bonus": bonus, "proficiency": "proficient"} for skill, bonus in body["skills"].items()]},
        "path_and_subpath": {"path_feature_record_ids": features, "feature_build_choices": {feature: CHOICES[feature] for feature in features if feature in CHOICES}},
        "aspects_and_talents": {}, "equipment": [], "own_pools": abilities.pools, "own_abilities": abilities.records, "own_numbers": {ability: {"cl": match, **row} for ability, row in abilities.numbers.items()},
        "senses": [{"feature_id": "senses", "sense": sense.lower(), "range_ft": int(feet), "when": abilities.sense_when.get(sense.lower(), "always")} for sense, feet in re.findall(r"(Darkvision|Blindsight|Tremorsense|Truesight) (\d+) ft", body["senses"])],
        "nature": nature(made["animal"], cultivation), "instinct": made["animal"] in beast.ANIMALS and not cultivation, "creature": made}
    if "divinity" in made:
        from .divinity import project
        return project(page, made["divinity"])
    return page


def core_abilities(core: str, cl: int, pb: int, scores: dict[str, int], hit_die: int) -> dict[str, Any]:
    """What a Core ("flame.mend") gives a person: the abilities it gives a creature, with the person's own numbers."""
    power = beast.imprint(*core.split("."))
    held = _Body({"animal": "person", "body": {"scores": scores, "pb": pb, "attack_key": None, "dc_key": None, "hit_dice": f"{cl}d{hit_die}"}, "hit_dice_available": cl,
                  "imprint": power, "core_features": beast.core_features(power["core"], pb, hit_die, scores["CON"])})
    return {"own_abilities": held.records, "own_numbers": dict.fromkeys(held.records, {}), "own_pools": held.pools}


def recharge(ctx: Any, row: dict[str, Any]) -> None:
    """The start of its turn: a d6 for an ability it has used, back on the printed number or more."""
    actor, engine = ctx.actor, ctx.engine
    for counter, left in actor.resources.items():
        if row["of"] in counter and left < actor.resource_maximums[counter]:
            roll = engine.roller.roll(DiceSpec(count=1, sides=6, modifier=0), actor_id=actor.entity_id, reason=f"RECHARGE:{ctx.source}")
            engine._record_roll(roll)
            if roll.total >= row["on"]:
                engine._gain_resource(actor, counter, 1, ctx.source)
