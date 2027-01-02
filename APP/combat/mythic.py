"""The realm gifts of Cultivation Levels 21 to 40, as abilities of their owner.

The rules are printed in authority/bible/07_immortal_arts_and_mythic/04_mythic_realms_cl21_40.md and in the "Mythic Realms" part of every
Aspect's chapter. Damage types, names and texts are read from there; what the gifts do is data in rules/mythic_realms.json:

  "aspects": {"<aspect>": {
     "mark":      effect rows on a creature that is hit, or fails a save against the Territory or the Decree
     "marked":    what the owner has for as long as its Mark works: rows of its own ("whenever a marked creature ...")
     "body":      {"moves": {"fly": 90}, "blocks": [...], "effects": [...], "aura": what the area around the owner has ("inside", "triggers", ...)}
     "domain":    the ability the Territory makes permanent; without it the Territory is only what stands here
     "territory": {"save": the ability its enemies save with, "fail": effect rows besides the damage, and what an area has}
     "decree":    {"on": the events that break it, as limits of an on_event row; the enemy in the Territory is whoever did it, or with "of": "subject"
                   whom it happened to; "effects": rows besides the damage, "save": only where the book prints one}
     "origin":    {"of": [the Aspect's Secret Inheritance], and what the book gives it besides its free use and its higher damage}, an upgrade
     "world":     what the area has besides at level 40}}
  "realm": {"<name in the book>": what everybody has from a level on}

Every gift but the Mark may have "acts": abilities of their own that come with it (a free step on one's turn, an answer to an event), as rows with a "name". The Territory and the
World may have "always": rows of the owner's own beside the area ("whenever an ally inside takes damage ...").
In a row "$territory" stands for the name of the Territory, "$reach" for how far it reaches, "$body" and "$origin" for the names of its Dao Body and of the
Inheritance it unbinds, "$aura" for the radius of the Dao Body and "$types" for the damage types of all of the owner's Dao. Nothing a gift does sets off another gift (typed_reactions.on_event).
"""
from __future__ import annotations

import json
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterator

from .immortal import designs

ROOT = Path(__file__).resolve().parents[1]
KEY = "mythic."
TELEPORT = "tianxia.talent.space.immortal_technique_true_teleport_post_20_immortal_realm_only"
GIFTS = ("Mark", "Dao Body", "Dao Territory", "Decree", "Origin", "Dao World")
PART = dict(zip(GIFTS, ("mark", "body", "territory", "decree", "origin", "world")))  # their names in rules/mythic_realms.json
LEVELS = (21, 26, 31, 36, 40)
DICE = dict(zip(GIFTS[1:], (26, 15, 34, 38, 44)))
FOREVER = "until_end_of_scene"
WEAKER = "lower 3"  # whom a Dao Territory crushes: the gap at which harm is doubled; to others it is the Domain it was
LASTING = {"zone", "state", "on_event", "speed", "ac_bonus", "advantage", "resistance", "general_flight", "path_passive", "rider_damage_state"}
OWN_GROUND = {"type", "name", "area", "distance_ft", "duration", "applies_to", "follows_owner", "centered_on_self"}  # what _area says itself
BODY, QI, SPIRIT = ("tianxia.path." + path for path in ("body_refining", "qi_cultivation", "spirit_awakening"))


@lru_cache(maxsize=1)
def rules() -> dict[str, Any]:
    data = json.loads((ROOT / "combat/rules/mythic_realms.json").read_text(encoding="utf-8"))
    image = data["image"]
    for i, level in enumerate(image["levels"]):
        for stat in ("hp", "hand"):
            level[stat] = image[stat]["first"] + i * image[stat]["step"]
    return data


@lru_cache(maxsize=None)
def printed(aspect: str) -> dict[str, str]:
    """The Aspect's six gifts as the book prints them."""
    page = next((ROOT / "authority/bible/02_aspects_of_the_dao").glob(f"[0-9][0-9]_{aspect.rpartition('.')[2]}.md")).read_text(encoding="utf-8")
    return dict(re.findall(r"^- \*\*(?:[^*]*— )?(Mark|Dao Body|Dao Territory|Decree|Origin|Dao World):\*\* (.+)$", page.partition("\n## Mythic Realms")[2], re.M))


def damage_types(aspect: str) -> list[str]:
    return [word for word in re.findall("[a-z]+", re.search(r"`Damage Types:` ([^|]*)", printed(aspect)["Mark"])[1].lower()) if word not in ("or", "and")]


def weights(sheet, mechanics):
    learned = dict.fromkeys((sheet.get("aspects_and_talents") or {}).get("learned_talent_record_ids") or [])
    return (+Counter(sheet["nature"]) if "nature" in sheet else Counter(mechanics[key]["aspect_id"] for key in learned if key in mechanics and mechanics[key].get("aspect_id") and not mechanics[key].get("family"))).most_common()


def daos(sheet: dict[str, Any], mechanics: dict[str, Any], cl: int) -> dict[str, tuple[str, ...]]:
    """The gifts each Aspect brings, the leading one first: all of the realm for it, one realm less for an Aspect with a quarter of
    the talents, the Mark alone for one with a tenth. A creature has the practice of its body instead of talents."""
    if "gun" in sheet:
        from .living_sources import PATH
        if sheet.get("land", {}).get("open") != "Dao" or not any(
                k != PATH and v >= 21 for k, v in sheet["identity"].get("path_levels", {}).items()):
            return {}
    weight = weights(sheet, mechanics)
    total, reached = sum(count for _, count in weight), realm(cl)
    return {aspect: GIFTS[:1 + (reached if place == 0 else reached - 1 if 4 * count >= total else 0)]
            for place, (aspect, count) in enumerate(weight) if place == 0 or 10 * count >= total} if reached else {}


def _plain(text: str) -> str:
    return text.replace("`", "").replace("*", "")


def _ability(key: str, name: str, text: str, **parts: Any) -> dict[str, Any]:
    return {"mechanic_id": key, "kind": "mythic_gift", "name": name, "aspect_id": None, "activation": {"economy": "passive"}, "cost": [], "range": {"kind": "self"},
            "duration": {"kind": "instant"}, "effects": [], "text": _plain(text), **parts}


def _damage(gift: str, types: list[str]) -> dict[str, Any]:
    return {"type": "damage", "applies_to": "target", "dice": {"count": DICE[gift], "sides": 10}, "damage_types": types}


def _area(name: str, size: int, **parts: Any) -> dict[str, Any]:
    """An area around the owner from the start of the fight on."""
    ground = {"terrain": parts.pop("terrain")} if parts.get("terrain") else {}
    if parts.get("difficult") == "hostile":
        parts["difficult"] = {"who": "hostile", "unless": "dao_image"}
    for rule in [*parts.get("triggers", ()), *parts.get("inside", ())]:
        if rule.get("who", "hostile") in ("hostile", "enemy"):
            rule["while"] = [*_listed(rule.get("while")), "not dao_image"]
    return {"type": "zone", "applies_to": "creatures_in_area", "name": name, "duration": FOREVER, "follows_owner": True, "centered_on_self": True,
            "area": {"shape": "emanation", "size_ft": size, "centered_on_self": True, **ground}, **parts}


def _at_start(*effects: dict[str, Any]) -> dict[str, Any]:
    return {"type": "on_event", "event": "initiative", "by": "self", "effects": list(effects)}


def _listed(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [value] if value else []


def _joined(area: dict[str, Any], more: dict[str, Any]) -> dict[str, Any]:
    return {**area, **{part: [*area.get(part, []), *value] if isinstance(value, list) else value for part, value in more.items()}}


def _filled(rows: Any, **words: Any) -> Any:
    text = json.dumps(rows)
    for word, value in words.items():
        text = text.replace(f"${word}", value) if isinstance(value, str) else text.replace(f'"${word}"', json.dumps(value))
    return json.loads(text)


class Dao:
    """What a character's Aspects make of it from Cultivation Level 21 on."""

    def __init__(self, sheet: dict[str, Any], ids: list[str], mechanics: dict[str, Any], cl: int, names: dict[str, str]):
        self.sheet = sheet
        self.ids, self.mechanics, self.cl, self.names, self.daos = ids, mechanics, cl, names, daos(sheet, mechanics, cl)
        self.paths = set((sheet.get("identity") or {}).get("path_ids") or [])
        ways = (sheet.get("aspects_and_talents") or {}).get("aspect_record_ids", [])
        self.travel = ("gun" not in sheet or bool(self.daos)) and cl >= 21 and (bool({"tianxia.aspect.space", "tianxia.aspect.stars"}.intersection(ways))
                                    or any("TRANSPORT" in (art["dao"], art["second_dao"]) for art in designs(sheet)))
        self.texts = {}
        aspects = list(self.daos)
        if extra := sheet.get("extra_dao_aspect"):
            aspects.append(extra)
        self.types = list(dict.fromkeys(kind for aspect in aspects for kind in damage_types(aspect)))
        self.leading = next(iter(self.daos), None)
        self.decree_move = None
        self.aura = 40 if BODY in self.paths else 30
        self.gift_rows = dict(rules()["aspects"])
        for key in ids if self.daos else ():
            if custom := mechanics.get(key, {}).get("realm_gifts"):
                self.gift_rows[mechanics[key]["aspect_id"].rpartition(".")[2]] = custom
        self.rows = {}
        for aspect in self.daos:
            rows = self.gift_rows[aspect.rpartition(".")[2]]
            self.rows[aspect] = _filled(rows, types=self.types, aura=self.aura, reach=self.reach_of(aspect), territory=self.territory_of(aspect)[1],
                                        body=f"{names[aspect]}: Dao Body", origin=next((self.mechanics[key]["name"] for key in rows["origin"]["of"] if key in self.mechanics), ""))
        self.marks = [row for rows in self.rows.values() for row in rows["mark"]]

    def territory_of(self, aspect: str) -> tuple[str, str]:
        """The id and the name of its Territory: those of the Domain it makes permanent."""
        key = self.gift_rows[aspect.rpartition(".")[2]].get("domain")
        return (key, self.mechanics[key]["name"]) if key else (f"{KEY}{aspect}.dao_territory", re.search(r"`Domain:` \*([^*]+)\*", printed(aspect)["Dao Territory"])[1])

    def reach_of(self, aspect: str) -> int:
        """How many feet its Territory reaches: twice as far as the Domain, at least 120, and for a Qi Cultivator twice that."""
        domain = self.mechanics.get(self.territory_of(aspect)[0]) or {}
        return max(120, 2 * int((domain.get("area") or {}).get("size_ft") or 0)) * (2 if QI in self.paths else 1)

    def gifts(self) -> Iterator[dict[str, Any]]:
        """Every gift but the Territories, which are made of the finished Domains (territories)."""
        if self.cl >= LEVELS[0] and "nature" not in self.sheet:
            from .dao_image import gifts
            yield from gifts(self)
        for aspect, held in self.daos.items():
            make = {"Mark": self._mark, "Dao Body": self._body, "Decree": self._decree, "Origin": self._origin}
            for gift in held:
                rows, key = self.rows[aspect].get(PART[gift], {}), f"{KEY}{aspect}.{gift.lower().replace(' ', '_')}"
                if gift in make:
                    yield _ability(key, f"{self.names[aspect]}: {gift}", printed(aspect)[gift], aspect_id=aspect, **make[gift](aspect, rows, key))
                for act in rows.get("acts", ()) if isinstance(rows, dict) else ():
                    yield _ability(f"{key}.{act['name'].lower().replace(' ', '_')}", **{"text": printed(aspect)[gift], "aspect_id": aspect, **act})
        book = (ROOT / "authority/bible/07_immortal_arts_and_mythic/04_mythic_realms_cl21_40.md").read_text(encoding="utf-8")
        if self.travel:
            text = re.search(r"\*\*True Teleport .+(?:\n  - .+)+", book)[0]
            if TELEPORT in self.ids:
                self.texts[TELEPORT] = _plain(text)
            else:
                yield _ability(KEY + "true_teleport", "True Teleport", text)
        for name, row in rules()["realm"].items():
            if self.daos and self.cl >= row["from_cl"]:
                yield _ability(KEY + name.lower().replace(" ", "_"), name, re.search(rf"\*\*{name}:\*\* (.+)", book)[1],
                               **_filled(row["parts"], types=self.types))
        gifts = {BODY: self._wears, QI: self._projects, SPIRIT: self._shares}
        for path in self.paths if self.daos else ():
            if path not in gifts:
                continue
            page = next((ROOT / "authority/bible/01_cultivators_handbook").glob(f"[0-9][0-9]_{path.rpartition('.')[2]}.md")).read_text(encoding="utf-8")
            name, text = re.search(r"Mythic Path Rule: (.+)\n(?:.+\n)((?:- .+\n)+)", page).groups()
            yield _ability(KEY + path, name, text, **gifts[path]())

    def shown(self, gifts: Any) -> list[dict[str, str]]:
        """For the character sheet: every gift in the book's own words, the Aspects' first, then what the realm and the Path give."""
        rows = [(f"{KEY}{aspect}.{PART[gift]}", f"{self.names[aspect]}: {gift}", printed(aspect)[gift]) for aspect, held in self.daos.items() for gift in held]
        rows += [(gift["mechanic_id"], gift["name"], gift["text"]) for gift in gifts if not gift["aspect_id"]]
        return [{"record_id": key, "display_name": name, "full_description": _plain(text)} for key, name, text in rows]

    def _mark(self, aspect: str, rows: list[dict[str, Any]], key: str) -> dict[str, Any]:
        once = {"type": "on_event", "by": "self", "on": "enemy", "limit": "once_per_turn", "once_group": key, "effects": rows}
        return {"effects": [{**once, "event": "own_hit"}, {**once, "event": "creature_save_failed", "technique": True}, *self.rows[aspect].get("marked", [])]}

    def _body(self, aspect: str, rows: dict[str, Any], key: str) -> dict[str, Any]:
        speeds = {mode: feet * (2 if BODY in self.paths else 1) for mode, feet in rows.get("moves", {}).items()}
        faster = [{"block": "motion", "rules": [{"kind": "speed_bonus", "ft": speeds.pop("walk")}]}] if "walk" in speeds else []
        moves = [{"kind": "movement_speed_grant", "mode": mode, "basis": feet, "numerator": 1, "denominator": 1, **({"hover": True} if mode == "fly" else {})}
                 for mode, feet in speeds.items()]
        effects = [*rows.get("effects", [])]
        if aspect == self.leading:
            effects.append({"type": "path_passive", "kind": "dao_body", "dice": {"count": DICE["Dao Body"] + 2 * (BODY in self.paths), "sides": 10}, "damage_types": self.types,
                            "worn": BODY in self.paths, "territories": [self.territory_of(own)[0] for own, held in self.daos.items() if "Dao Territory" in held]})
        if rows.get("aura"):
            effects.append(_at_start(_area(f"{self.names[aspect]}: Dao Body", self.aura, **rows["aura"])))
        return {"effects": effects, "blocks": [*rows.get("blocks", []), *faster, *([{"block": "passive_traits", "keeps_compiling": True, "passive_traits": moves}] if moves else [])]}

    def _decree(self, aspect: str, rows: dict[str, Any], key: str) -> dict[str, Any]:
        effects = []
        for on in rows["on"]:  # each act of an enemy breaks it once, whatever the act does (the row's group is the Decree)
            if on.get("course") == "against":
                effects.append({"type": "on_event", "event": "turn_start", "by": "enemy", "to": "actor",
                                "actor": [f"inside {self.territory_of(aspect)[1]}"], "effects": [{"type": "choose_heading"}]})
            punishment = self._punishment(aspect, on)
            if self.decree_move:
                punishment.append({"type": "decree_move"})
            limits = {word: value for word, value in on.items() if word not in ("of", "effects")}
            who, side = ("subject", {"on": "enemy"}) if on.get("of") == "subject" else ("actor", {"by": "enemy", "to": "actor"})
            effects.append({"type": "on_event", **side, "limit": "once_per_use", **limits, who: [f"inside {self.territory_of(aspect)[1]}", *_listed(on.get(who))], "effects": punishment, "unless": "dao_image"})
            if aid := rows.get("per_patient"):
                effects.append({**effects[-1], "each_target": True, "to": "subject", "effects": aid})
        return {"effects": effects}

    def _punishment(self, aspect: str, on: dict[str, Any]) -> list[dict[str, Any]]:
        """What a creature suffers that breaks this Aspect's Decree by ``on``."""
        rows, world = self.rows[aspect]["decree"], self.cl >= LEVELS[-1] and aspect == self.leading
        damage = _damage("Dao World" if world else "Decree", rows.get("damage_types", self.types))
        if states := rows.get("damage_when"):
            damage = {"type": "if_target_state", "states": states, "effects": [damage]}
        harm = [damage, *rows.get("effects", []), *on.get("effects", [])]
        return [self._save(rows["save"], harm)] if rows.get("save") and not world else harm

    def path_gifts(self) -> dict[str, Any]:
        """The Path's own gifts that speak of the leading Dao, with its words: its Territory and how far it reaches, its damage types and its Decree."""
        if len(self.daos.get(self.leading, ())) < 3:
            return {}
        ground, name = self.territory_of(self.leading)
        words = {"territory": name, "ground": ground, "reach": self.reach_of(self.leading), "leading": damage_types(self.leading), "decrees": [f"{KEY}{aspect}.decree" for aspect, held in self.daos.items() if "Decree" in held],
                 "decree": self._punishment(self.leading, self.rows[self.leading]["decree"]["on"][0])}
        return {key: _filled(self.mechanics[key], **words) for key in self.ids if key.startswith(tuple(f"{path}.feature." for path in self.paths)) and key in self.mechanics}

    def _origin(self, aspect: str, rows: dict[str, Any], key: str) -> dict[str, Any]:
        types = [kind.upper() for kind in damage_types(aspect)]
        free = {"set": {"use_limit": None}, "damage": {"at_least": {"count": DICE["Origin"], "sides": 10}}}
        return {"upgrades": [{**free, **{word: value for word, value in rows.items() if word != "acts"}}], "blocks": [{"block": "defense", "keeps_compiling": True, "defenses": [
            {"kind": "immunity", "damage_types": types}, {"kind": "ignore_resistance", "damage_types": types, "immunity_as_resistance": True}]}]}

    def _wears(self) -> dict[str, Any]:
        return {"blocks": [{"block": "defense", "keeps_compiling": True, "defenses": [
                    {"kind": "save_advantage", "against": ["forced_movement", "prone", "grappled", "restrained"]}]}],
                "effects": [{"type": "on_event", "event": "damaged", "by": "enemy", "on": "self", "actor": "lower_realm", "melee": True, "effects": self.rows[self.leading]["mark"]}]}

    def _projects(self) -> dict[str, Any]:
        """Twice the range of every Aspect technique (its Territory's size: territories)."""
        reach = {key: max((part.get("range") or {}).get("feet") or 0 for part in (row, *(row.get("options") or []))) for key in self.ids if (row := self.mechanics.get(key) or {}).get("aspect_id")}
        return {"blocks": [{"block": "defense", "keeps_compiling": True, "defenses": [{"kind": "ignore_cover", "amount": 5, "where": {"technique": True}}]}],
                "upgrades": [{"of": [key], "plus_range_ft": feet} for key, feet in reach.items() if feet > 5]}

    def _shares(self) -> dict[str, Any]:
        """Allies near it, or in its Territory, share its Resistances and its way of moving."""
        size = 120 if "Dao Territory" in self.daos[self.leading] else 60
        fully = [kind for place, aspect in enumerate(self.daos) if self.cl >= LEVELS[-1 if place else -2] and len(self.daos[aspect]) > 1 for kind in damage_types(aspect)]
        half = [kind for aspect, held in self.daos.items() if len(held) > 1 or aspect == self.leading for kind in damage_types(aspect) if kind not in fully]
        moves = dict(self.rows[self.leading]["body"].get("moves", {}))
        faster = [{"field": "speed_ft", "operation": "ADD", "value": moves.pop("walk")}] if "walk" in moves else []
        return {"effects": [_at_start(_area("Shared Dao Mantle", size, inside=[
            {"id": "dao_mantle", "who": "ally", "name": "Shared Dao Mantle", "speeds": {f"{mode}_speed_ft": feet for mode, feet in moves.items()}, "modifiers": faster,
             "rule": {"damage_resistances": half, **({"damage_immunities": fully} if fully else {})}}]))]}

    def _save(self, ability: str, fail: list[dict[str, Any]], success: tuple = ()) -> dict[str, Any]:
        return {"type": "save", "applies_to": "target", "ability": ability, "dc": "technique_save_dc", "on_fail": [*fail, *self.marks],
                "on_success": [{"type": "half_damage", "applies_to": "target"}, *success]}

    def territories(self, mechanics: dict[str, Any]) -> Iterator[dict[str, Any]]:
        """The Domains, open around their owner for good: everything of them that lasts, and what the realm adds."""
        for aspect, held in self.daos.items():
            if "Dao Territory" not in held:
                continue
            key, name = self.territory_of(aspect)
            domain, rows, text = mechanics.get(key) or {}, _crushing(self.rows[aspect]["territory"]), printed(aspect)["Dao Territory"]
            if world := "Dao World" in held and self.rows[aspect]["world"]:
                rows, text = _joined(rows, world), f"{text}\n{printed(aspect)['Dao World']}"
            size = self.reach_of(aspect)
            ability, fail, always, _ = rows.pop("save"), rows.pop("fail", []), rows.pop("always", []), rows.pop("acts", [])
            types = rows.pop("damage_types", self.types)
            starts, answers = [], always  # an answer to an event always listens; what it waits for ("while") is the Territory's own state
            # Economy-only options share one permanent Domain.
            options = domain.get("options") or []
            if not any("effects" in option for option in options):
                options = [domain]
            for option in options:
                lasting = option.get("effects", domain.get("effects")) or []
                kept = [_forever(row) for row in lasting if row["type"] in LASTING and row.get("applies_to") != "target"]
                own = next((row for row in kept if row["type"] == "zone"), {})
                answers = [*answers, *(row for row in kept if row["type"] == "on_event")]
                kept = [row for row in kept if row["type"] not in ("zone", "on_event")]
                triggers = [*own.get("triggers", []), *rows.get("triggers", [])]
                printed_save = {"on_fail": []}  # against far weaker enemies the Domain's own save becomes the Territory's
                if struck := next(((trigger, row) for trigger in triggers if trigger.get("who") == "hostile" for row in trigger["effects"] if _saves(row)), None):
                    struck[0]["effects"].remove(struck[1])
                    triggers.append({**struck[0], "is": "not " + WEAKER, "effects": [struck[1]]})
                    printed_save = struck[1] if struck[1]["type"] == "save" else printed_save
                harm = [_damage("Dao Territory", types)] if aspect == self.leading else []
                more = {(row["type"], row.get("condition")) for row in fail}  # the greater push, not both
                also = [row for row in printed_save["on_fail"] if row["type"] not in ("damage", "extra_damage") and (row["type"], row.get("condition")) not in more]
                blow = {"who": "hostile", "is": WEAKER, "on": ["enter", "start"], "voluntary": True, "effects": [
                    self._save(ability, [*harm, *also, *fail], tuple(row for row in printed_save.get("on_success") or () if row["type"] != "half_damage"))]}
                parts = {part: value for part, value in _joined(own, rows).items() if part not in OWN_GROUND}
                parts["triggers"] = [blow, *(trigger for trigger in triggers if trigger["effects"])]
                parts["profile"] = {**parts.get("profile", {}), "territory": True}
                area = _area(name, size, **parts)
                starts.append([area, *kept])
            start = _at_start(*starts[0]) if len(starts) == 1 else _at_start({"type": "choose_effects", "name": name, "count": 1, "options": [
                {"label": option["label"], "effects": effects} for option, effects in zip(domain["options"], starts)]})
            yield {**domain, **_ability(key, name, text, aspect_id=aspect, effects=[start, *answers]), "area": None, "options": [], "use_limit": None}


def _crushing(rows: dict[str, Any]) -> dict[str, Any]:
    """What a Territory adds to its Domain, with everything it does to enemies kept for the far weaker ones."""
    def only(row: dict[str, Any]) -> dict[str, Any]:
        return {**row, "is": [*_listed(row.get("is")), WEAKER]} if row.get("who") == "hostile" and "leave" not in row.get("on", ()) else row
    return {**rows, **{part: [only(row) for row in rows[part]] for part in ("triggers", "inside") if part in rows}}


def _saves(row: dict[str, Any]) -> bool:
    return row["type"] == "save" or any(map(_saves, [*row.get("effects", ()), *row.get("else", ())]))


def _forever(node: Any) -> Any:
    """The rows without an end: a Territory needs no Concentration and is never let go."""
    if isinstance(node, list):
        return [_forever(row) for row in node]
    if not isinstance(node, dict):
        return node
    return {key: FOREVER if key == "duration" and "concentration" in str(value) else _forever(value) for key, value in node.items() if key != "ends_if_incapacitated"}


# ---------------------------------------------------------------- in the fight
def _body_of(engine: Any, actor: Any) -> dict[str, Any] | None:
    return next((row for row in engine.typed_passive_rows.get(actor.entity_id, ()) if row.get("kind") == "dao_body"), None)


def dao_types(ctx: Any, kinds: list[str]) -> list[str]:
    """``kinds`` and those the Dao Body lets every attack and Aspect technique of its owner deal."""
    body = _body_of(ctx.engine, ctx.actor)
    return [*kinds, *(kind.upper() for kind in body["damage_types"] if kind.upper() not in kinds)] if body and "UNTYPED" not in kinds else kinds


def at_least(ctx: Any, dice: Any, *, strike: bool) -> Any:
    """The damage dice of a hit with the Dao Body behind it: once per turn no fewer than its own; every other strike of a Body Refiner
    has the Proficiency Bonus on top. A strike with ``floor_again`` does it although it was done this turn."""
    from .effect_eligibility import once_gate

    bearer = ctx.actor
    if strike and (bearer.summon or {}).get("form"):
        bearer = ctx.engine.state.actors[bearer.owner_id]
    body = _body_of(ctx.engine, bearer)
    if not body or dice.count * (dice.sides + 1) >= body["dice"]["count"] * (body["dice"]["sides"] + 1) \
            or not ctx.typed.get("floor_again") and once_gate(ctx.engine, bearer, "once_per_turn:dao_body", "turn"):
        return dice.model_copy(update={"modifier": dice.modifier + ctx.numbers["pb"]}) if body and strike and body["worn"] else dice
    once_gate(ctx.engine, bearer, "once_per_turn:dao_body", "turn", spend=True)
    return dice.model_copy(update=body["dice"])


def answers_itself(engine: Any, row: dict[str, Any], event: dict[str, Any]) -> bool:
    """Whether a realm gift is asked to answer what a realm gift did: none ever does (the book's "No Recursive Triggers")."""
    source = str(event.get("source_id") or "")
    action = engine.action_catalog.get(source)
    return str(row["feature_id"]).startswith(KEY) and bool(source) and (source.startswith(KEY)
        or action and "image_deed" in ((action.parameters.get("typed") or {}).get("tags") or ()) or any(
        source in (_body_of(engine, actor) or {}).get("territories", ()) for actor in engine.state.actors.values()))


def realm(cl: int) -> int:
    """How many Mythic Realms a Cultivation Level has reached: none up to 20, five at 40."""
    return sum(cl >= level for level in LEVELS)
