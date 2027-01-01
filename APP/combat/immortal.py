"""Immortal Arts (Bible 07 "Immortal Arts and the Great Path").

An Immortal Art is a design: abilities its owner already has, Dao Divinities, factors and burdens. This module
prices the design as printed (``price``), says what does not fit (``why_not``), says in plain words what it does (``lines``) and
writes it as one more ability of the character (``mechanic_for``), in the shape of the typed mechanics authority, so that a fight,
a sheet and the computer fighter treat it like any other. Everything printed is data in combat/rules/immortal_arts.json.

A factor's ``does`` says what it changes: rows the source's victim (``foe``), its beneficiary (``friend``), the user (``self``, ``first``:
before all else) or allies (``allies``, ``ally``) receive; how far it spreads (``targets``, ``friends``, ``area``, ``field``, ``wall``,
``range_times``); ``pierce``, ``types``, ``die_step``; ``economy``; ``again``; ``answer`` (it becomes a Reaction). In those rows
"package" is the Art's own dice (Proficiency Bonus times the Divinity's die, or the source's own where the Divinity has "source_die") and "source" the source's damage types.
"""
from __future__ import annotations

from path_keys import CORE_IDS
import copy
import hashlib
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterator

from factory_authoring.typed_mechanics import dice_for_cl
from rule_files import rule_json
from .effect_harm import classify_effect
from .forged import _LASTS, _walk, known_as, mechanic_for as forged_mechanic, payload
from .reaction_triggers import classify_mechanic_all

RULES = Path(__file__).resolve().parent / "rules" / "immortal_arts.json"
RESTRICTED = {"FATE", "TIME", "SOUL", "HEAVEN"}
OPTIONAL = {"second_dao": "", "second_source": ""}
KINDS = {"base_ability", "talent", "path_feature", "subpath_feature", "cultivation_insight", "origin_insight", "foundation_feature", "method_feature", "treasure", "forged_technique"}
CP = {"cp", *CORE_IDS}
NOT_ITS_OWN = {"same_aspect", "second_functions", "options", "upgrades", "answers", "granted_with", "split_into", "modifier", "source", "evidence", "min_cl", "dice_by_cl", "loadout", "augments"}
ASKS = ("requires_state", "needs", "needs_target", "requires_armor", "requires_shield", "requires_sight", "requirement")
RARER = ("turn", "round", "scene", "short", "long", "week")
NEVER = {"summon", "command_summons", "on_event", "aspect_check", "toggle_augment", "choose_effects", "manual", "spend_resource"}
SHORT, MINUTE = "until_start_of_your_next_turn", {"kind": "minutes", "amount": 1, "concentration": False}


def rules() -> dict[str, Any]:
    return rule_json(RULES)


@lru_cache(maxsize=1)
def divinities() -> dict[str, dict[str, Any]]:
    """Each Dao Divinity with its factors (the general ones too) and burdens by id. A factor for role play does nothing in a fight."""
    table = rules()
    story = lambda part: {**part, "does": {}, "says": part["roleplay"], "jobs": []} if "roleplay" in part else part
    return {row["id"]: {**row, "factors": {part["id"]: {**story(part), "function": part.get("function") or row["function"], "die": row["die"], "source_die": row.get("source_die"), "dao": row["id"]}
                                             for part in [*row["factors"], *({**part, "general": True} for part in table["general"])]},
                        "burdens": {part["id"]: part for part in row["burdens"]}} for row in table["divinities"]}


def art_slots(sheet):
    from factory_authoring.path_access import lessons_only
    identity = sheet["identity"]
    places = max(0, identity["cultivation_level"] - 14)
    return (0, places) if lessons_only(identity.get("path_ids")) else (places + sheet.get("immortal_art_slots", 0), 0)


def partners(key: str, cl: int) -> set[str]:
    return divinities().keys() - RESTRICTED - {key} if cl >= 21 and key not in RESTRICTED else set()


@lru_cache(maxsize=None)
def _fused(key: str, other: str) -> dict[str, Any]:
    a, b = divinities()[key], divinities()[other]
    return {**a, "name": f"{a['name']} and {b['name']}", "seen": f"{a['seen']} and {b['seen']}",
            "mandate": max(2, a["mandate"] + b["mandate"] - 1), "cp": a["cp"] + b["cp"],
            **{kind: {**b.get(kind, {}), **a.get(kind, {})} for kind in ("factors", "burdens", "chassis")}}


def pieces(design: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    dao = _fused(design["dao"], other) if (other := design.get("second_dao")) else divinities()[design["dao"]]
    return dao, [dao["factors"][key] for key in design["factors"]], [dao["burdens"][key] for key in design["burdens"]]


# ---------------------------------------------------------------- the source
def source_ways(mechanic: dict[str, Any]) -> list[str]:
    """The ids an Art can be built on: the ability itself, or each choice of a "Choose one" ability."""
    key = mechanic["mechanic_id"]
    return [f"{key}@{option['label']}" for option in mechanic["options"]] if mechanic.get("options") else [key]


def source_of(key: str, mechanics: dict[str, Any]) -> dict[str, Any] | None:
    """The source as one plain ability, a chosen option folded in; None for what the owner does not have."""
    key, _, label = key.partition("@")
    mechanic = mechanics.get(key)
    if not mechanic or not (options := mechanic.get("options")):
        return mechanic
    option = next((each for each in options if each["label"] == label), None) if label else options[0]  # it has learned a second choice since
    if not option:
        return None
    own = {name: option[name] for name in ("range", "duration", "target", "cost", "use_limit", "effects") if option.get(name)}
    if "area" in option:
        own["area"] = option["area"]
    if option.get("economy"):
        own["activation"] = {**mechanic["activation"], "economy": option["economy"]}
    return {**mechanic, **own, "name": f"{mechanic['name']}: {option['label']}", "options": []}


def _lead(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The attack or save by which an ability reaches its foe."""
    for row in rows:
        if row.get("type") in ("attack", "save") and row.get("applies_to") not in ("self", "ally", "allies"):
            return row
        if row.get("type") == "extra_targets" and row.get("who") == "hostile" and (inner := _lead(row.get("effects") or [])):
            return inner
    return None


def _help(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What an ability gives its user or a friend outright."""
    return [row for row in rows if row.get("type") not in ("attack", "save", "zone", "teleport", "movement", "extra_targets", "ignore_resistance")
            and row.get("applies_to") in ("self", "ally", "target", "allies", "allies_in_area", None) and classify_effect(row, source_id="") is False]


def carries(source: dict[str, Any]) -> bool:
    """Whether an Art can stand on this ability: it is used on purpose, for CP or free, and does something of its own."""
    rows = source.get("effects") or []
    activation = source["activation"]
    zones = [row for row in rows if row["type"] == "zone"]
    return (source["kind"] in KINDS and activation["economy"] in ("action", "bonus_action", "reaction") and not activation.get("modifies") and not source.get("free") and not source.get("state")
            and _base_cp(source) is not None and not any(row["type"] in NEVER for row in rows)
            and all(row.get("triggers") or row.get("inside") or row.get("zone_spec") for row in zones)
            and bool(_lead(rows) or _help(rows) or zones or any(row["type"] == "if_creature_kind" and _damages(row) for row in rows))
            and (activation["economy"] != "reaction" or any(match.kind != "unsupported" for match in classify_mechanic_all(source))))


def source_for(design: dict[str, Any], mechanics: dict[str, Any]) -> dict[str, Any] | None:
    """Both abilities on the first one's attack or save, with its choice of beneficiary; what either asks (a state, a rest, Concentration) the Art asks."""
    first = source_of(design["source"], mechanics)
    if not first or not (key := design.get("second_source")):
        return first
    second = source_of(key, mechanics)
    if not second or not carries(second) or first["mechanic_id"].partition("#")[0] == second["mechanic_id"].partition("#")[0]:
        return None
    extra, asks = payload(second), {word: second["activation"][word] for word in ASKS if second["activation"].get(word)}
    if extra.get("rejected") or extra.get("success") or not (extra["effects"] or extra["own"]) or any((first["activation"].get(word) or ask) != ask for word, ask in asks.items()):
        return None
    if first["activation"]["economy"] == "bonus_action" and second["activation"]["economy"] == "action":
        asks["economy"] = "action"
    limits, lasts = [each["use_limit"] for each in (first, second) if each.get("use_limit")], second.get("duration") or {"kind": "instant"}
    for row in _walk([*extra["effects"], *extra["own"]]):
        if row.get("type") in _LASTS and lasts["kind"] != "instant" and not (row.get("duration") or row.get("expires_on")):
            row["duration"] = "concentration" if lasts.get("concentration") else lasts
    rows = copy.deepcopy(first["effects"])
    lead, gifts = _lead(rows), _help(extra["effects"])
    friends = [row for row in extra["effects"] if row.get("type") == "extra_targets" and row.get("who") != "hostile"]
    if hits := [row for row in extra["effects"] if row not in gifts and row not in friends]:
        if not lead:
            return None
        lead.setdefault("on_hit" if lead["type"] == "attack" else "on_fail", []).extend(_aimed(hits, "target"))
    at = "target" if not lead and any(row.get("applies_to") in ("target", "ally") for row in _help(rows)) else "self"
    rows += [*extra["own"], *({**row, "applies_to": at} for row in gifts), *({**row, "exclude_self": at == "self"} for row in friends)]
    return {**first, "name": f"{first['name']} and {second['name']}", "effects": rows, "second_functions": functions(second),
            "same_aspect": bool(first.get("aspect_id")) and first["aspect_id"] == second.get("aspect_id"),
            "activation": {**first["activation"], **asks},
            "use_limit": max(limits, key=lambda limit: max((at for at, word in enumerate(RARER) if word in limit.lower()), default=-1), default=None),
            "cost": [[part for source in (first, second) for part in (source.get("cost") or [[]])[0]]]}


def focus(source: dict[str, Any]) -> int:
    return sum(part["amount"] for part in (source.get("cost") or [[]])[0] if part["resource"] == "martial_focus")


def _base_cp(source: dict[str, Any]) -> int | None:
    parts = (source.get("cost") or [[]])[0]
    return sum(part["amount"] for part in parts if part["resource"] in CP) if all(isinstance(part.get("amount"), int) and part["resource"] in {*CP, "martial_focus"} for part in parts) else None


def _all(rows: Any) -> Iterator[dict[str, Any]]:
    for row in _walk(rows):
        yield row
        for trigger in row.get("triggers") or []:
            yield from _all(trigger.get("effects"))


def _damages(source: dict[str, Any]) -> bool:
    return any(row["type"] in ("damage", "extra_damage") and row.get("applies_to") != "self" for row in _all(source.get("effects")))


def _typed_damage(source: dict[str, Any]) -> dict[str, Any] | None:
    return next((row for row in _all(source["effects"]) if row["type"] in ("damage", "extra_damage") and row.get("damage_types")), None)


def functions(source: dict[str, Any]) -> set[str]:
    """What the ability is about, in the words the Dao Divinities use: from what it does and from its Aspect."""
    table = rules()
    found = {table["function_of"].get(f"condition.{row.get('condition')}" if row["type"] == "condition" else row["type"]) for row in _all(source.get("effects"))}
    for key in table["aspects"].get(source.get("aspect_id") or "", ()):
        found.update(divinities()[key]["function"])
    return (found - {None}) | source.get("second_functions", set())


def bridge(factor: dict[str, Any], source: set[str]) -> int:
    """How far the source is from what the factor asks of it: 0 direct, 1 adjacent, 2 unlike (each one Mandate and one CP)."""
    if factor.get("general"):
        return 0
    wanted, near = set(factor["function"]), rules()["near"]
    if wanted & source:
        return 0
    return 1 if any(source & set(near.get(word, ())) for word in wanted) else 2


# ---------------------------------------------------------------- the price
def mandate(dao: dict[str, Any], source: dict[str, Any], who: dict[str, Any]) -> int:
    discount = dao["id"] in RESTRICTED and who["cl"] >= 26 and source.get("aspect_id") in who["major"]
    return max(1, dao["mandate"] - discount)


def price(design: dict[str, Any], source: dict[str, Any], who: dict[str, Any]) -> dict[str, Any]:
    """The printed sums. ``who``: cl, pb, mod (the Path's ability), pool (the most CP it can hold)."""
    dao, factors, burdens = pieces(design)
    table, words = rules(), functions(source)
    bridges = sum(bridge(factor, words) for factor in factors)
    complexity = mandate(dao, source, who) + bool(design.get("second_source") and not source.get("same_aspect")) + sum(row["mandate"] for row in factors) + bridges
    threshold = max(value for level, value in table["threshold"].items() if int(level) <= who["cl"])
    pressure = 2 * max(0, complexity - threshold)
    ladder = table["escalation"]
    escalation = ladder[min(len(factors) + bridges, len(ladder) - 1)]
    floor = 10 + complexity + 2 + sum(bool(design.get(key)) for key in OPTIONAL)
    dc = max(floor, floor + escalation + pressure - sum(row["stability"] for row in burdens))
    return {"complexity": complexity, "threshold": threshold, "bridges": bridges, "pressure": pressure, "escalation": escalation, "dc": dc, "bonus": who["pb"] + who["mod"],
            "cp": max(1, _base_cp(source) + dao["cp"] + sum(row["cp"] for row in factors) + bridges - sum(row["cp"] for row in burdens)),
            "days": 5 * complexity, "gold": 25 * complexity * complexity}


def _merged(factors: list[dict[str, Any]], dao: dict[str, Any], word: str) -> list[Any]:
    """What the pieces say under one word, without the pieces another one replaces."""
    replaced = {row["does"]["instead"] for row in factors if "instead" in row["does"]}
    return [row["does"][word] for row in [{"id": None, "does": dao.get("chassis") or {}}, *factors] if row["id"] not in replaced and word in row["does"]]


def _nested(node, *kinds):
    """Effect rows even inside choices, ongoing effects and margin branches."""
    if isinstance(node, list):
        for child in node:
            yield from _nested(child, *kinds)
    elif isinstance(node, dict):
        if node.get("type") in kinds:
            yield node
        for child in node.values():
            yield from _nested(child, *kinds)


def _omit(node, kinds):
    if isinstance(node, list):
        return [_omit(row, kinds) for row in node if not (isinstance(row, dict) and row.get("type") in kinds)]
    if isinstance(node, dict):
        return {key: _omit(value, kinds) for key, value in node.items()}
    return node


def why_not(design: dict[str, Any], source: dict[str, Any] | None, who: dict[str, Any]) -> list[str]:
    """Why these pieces do not make an Art for this character, in plain words; empty when they do."""
    if who["cl"] < 15:
        return ["Immortal Arts begin at Cultivation Level 15."]
    if design.get("second_dao") and design["second_dao"] not in partners(design["dao"], who["cl"]):
        return ["Only two different Common Divinities can be joined, from Cultivation Level 21."]
    if source is None:
        return ["You do not have the ability it is built on."]
    if not carries(source):
        return [f"{source['name']} cannot carry an Immortal Art."]
    dao, factors, burdens = pieces(design)
    if not factors:
        return ["Choose at least one factor: it is what the Divinity adds."]
    if not any(row["does"] for row in factors):
        return ["Everything it adds is for role play: give it something for a fight as well."]
    rows, words = source["effects"], functions(source)
    lead, helps, zones = _lead(rows), _help(rows), [row for row in rows if row["type"] == "zone"]
    reacts = source["activation"]["economy"] == "reaction"
    single = not (source.get("area") or {}).get("size_ft") and bool(lead) and lead in rows and not zones
    chosen, why = {row["id"] for row in factors}, []
    fields, answers = _merged(factors, dao, "field"), [row for row in factors if "answer" in row["does"]]
    laid, gives = bool(fields) or bool(_merged(factors, dao, "wall")), any("friend" in row["does"] for row in factors)
    for row in factors:
        does, name = row["does"], row["name"]
        needs = does.get("needs", ())
        if "damage" in needs and not (_damages(source) or lead and lead["type"] == "attack"):
            why.append(f"{name}: {source['name']} deals no damage.")
        if "objects" in does and not ((source.get("area") or {}).get("size_ft") or lead and lead["type"] == "attack" or "area" in does):
            why.append(f"{name}: choose an attack or area that can strike objects.")
        if "types" in does and not _typed_damage(source):
            why.append(f"{name}: {source['name']} deals its weapon's own damage.")
        if "single" in needs and not (single or not lead and any("foe" in other["does"] for other in factors) or helps and gives):
            why.append(f"{name}: {source['name']} is not aimed at one creature.")
        if "friend" in needs and not (helps or gives):
            why.append(f"{name}: nothing in it helps a friend.")
        if "ranged" in needs and ((source.get("range") or {}).get("feet") or 0) <= 5:
            why.append(f"{name}: {source['name']} has no range.")
        if "action" in needs and source["activation"]["economy"] != "action":
            why.append(f"{name}: {source['name']} is not an Action.")
        if does.get("after") and not chosen & set(does["after"]):
            why.append(f"{name}: it builds on {' or '.join(dao['factors'][key]['name'] for key in does['after'])}.")
        if set(row["function"]) == {"heal"} and words and words <= {"harm", "decay"}:
            why.append(f"{name}: an ability that only harms cannot heal.")
        if (does.get("field", {}).get("repeat") or "area" in does) and not lead:
            why.append(f"{name}: {source['name']} has nothing that could fill a place.")
        if "area" in does and not single and not (source.get("area") or {}).get("size_ft"):
            why.append(f"{name}: {source['name']} already reaches more than one.")
        if "first" in does and ((source.get("area") or {}).get("size_ft") or _merged(factors, dao, "area")):
            why.append(f"{name}: the landing and the area cannot share an aim.")
        if "wall" in does and zones:
            why.append(f"{name}: {source['name']} fills a place of its own.")
        if "again" in does and not lead:
            why.append(f"{name}: {source['name']} strikes nobody.")
        if "targets" in does and does["targets"] and "area" in {key for other in factors for key in other["does"]}:
            why.append(f"{name}: a sphere already takes everyone in it.")
        if ("foe" in does or "first" in does or "field" in does or "wall" in does) and (reacts or answers) and not ("foe" in does and lead):
            why.append(f"{name}: a Reaction has no room for it.")
    delays = [row for row in [*factors, *burdens] if "delay" in row.get("does", {})]
    if delays and (reacts or answers or len(delays) > 1):
        why.append("Delay an Action or Bonus Action once, not a Reaction.")
    if sum("on" in row["does"]["answer"] for row in answers) > 1:
        why.append("It can answer only one thing.")
    if answers and reacts:
        why.append(f"{source['name']} is a Reaction already.")
    if sum("economy" in row["does"] or "on" in row["does"].get("answer", {}) for row in factors) > 1:
        why.append("It is used in one way only.")
    lasting = laid or "one_minute" in str(factors) or "'minutes'" in str(factors) or "'rounds'" in str(factors)
    near = (source.get("range") or {}).get("feet") or 0
    for row in burdens:
        does = row.get("does") or {}
        if "requires" in does and not chosen.intersection(does["requires"]):
            why.append(f"{row['name']}: choose {' or '.join(dao['factors'][key]['name'] for key in does['requires'])}.")
        if barred := [other["name"] for other in (*factors, *burdens) if other["id"] in does.get("excludes", ())]:
            why.append(f"{row['name']}: incompatible with {', '.join(barred)}.")
        if "react_when" in does and (answers or reacts or laid or not helps or lead or zones or source.get("area")):
            why.append(f"{row['name']}: choose help for yourself, not an attack, field or existing Reaction.")
        if "concentration" in does and ((source.get("duration") or {}).get("concentration") or any(
                effect.get("duration") == "concentration" for effect in _all(source["effects"]))):
            why.append(f"{row['name']}: the source already requires Concentration.")
        if ("concentration" in does or "short" in does) and not lasting:
            why.append(f"{row['name']}: nothing in it lasts.")
        if "concentration" in does and "short" in {key for other in burdens for key in other.get("does") or {}}:
            why.append(f"{row['name']}: what is gone in a moment needs no Concentration.")
        if "once" in does and source.get("use_limit") in ("once_per_long_rest", f"once_per_{does['once']}"):
            why.append(f"{row['name']}: {source['name']} comes no more often as it is.")
        if "range" in does and (near <= 5 or "area" in {key for other in factors for key in other["does"]} or answers):
            why.append(f"{row['name']}: it asks for touch where there is no distance to give up.")
        if ("anchor" in does or "knot" in does) and not ("anchor" in does and laid or any(
                effect["type"] == "condition" for part in factors for effect in _all(part["does"].get("foe")))):
            why.append(f"{row['name']}: choose a binding that can be broken.")
        if "one_fact" in does and len({fact for e in _nested(factors, "read_creature") for fact in e.get("facts", ())}) < 2:
            why.append(f"{row['name']}: choose a reading with more than one fact.")
        if "notify_target" in does and not _merged(factors, dao, "foe"):
            why.append(f"{row['name']}: choose a reading aimed at a creature.")
        if "omit" in does and not any(e["type"] in does["omit"] for e in _all(rows)):
            why.append(f"{row['name']}: the source must give this up.")
        if "suppress_only" in does and not any(e.get("on_success") != "suppress" or e.get("by_margin")
                                              for p in factors for e in _nested(p["does"].get("friend"), "remove_condition", "end_effect")):
            why.append(f"{row['name']}: choose a removable harm.")
        if "delay_collapse" in does and not any(effect.get("clock_only") for part in factors for effect in _all(part["does"].get("foe"))):
            why.append(f"{row['name']}: choose a collapse clock.")
        if need := does.get("needs_target"):
            if reacts or answers or laid or zones or not (lead or any(r.get("applies_to") in ("target", "ally", "allies_in_area") for r in helps)):
                why.append(f"{row['name']}: choose a creature or a group, not a field, Reaction or self-only ability.")
            if need == "self" and (lead or any({"foe", "ally", "allies", "friends", "again"} & p["does"].keys() or
                                               any(e["type"] == "extra_targets" for e in p["does"].get("self", ())) for p in factors)):
                why.append(f"{row['name']}: choose a benefit for one creature.")
            if need == "team" and (lead or any("foe" in other["does"] for other in factors)):
                why.append(f"{row['name']}: it cannot strike foes.")
            if need == "not self" and (lead and gives or any("self" in other["does"] for other in factors)):
                why.append(f"{row['name']}: it cannot grant you a benefit.")
        if "on_broken" in does and not any("anchor" in p.get("does", {}) for p in burdens):
            why.append(f"{row['name']}: choose a breakable witness.")
        if "attack_only" in does and not any((e.get("condition_data", {}).get("rule", {}).get("on_act") or {}).get("act") == "technique"
                                              for e in _nested(factors, "condition")):
            why.append(f"{row['name']}: choose a rule triggered by using a technique.")
        if "event_only" in does:
            kinds = {e["kind"] for p in answers for e in p["does"]["answer"].get("on", ())}
            if does["event_only"] not in kinds or len(kinds) == 1:
                why.append(f"{row['name']}: choose a Reaction to this event that also protects an ally.")
        if "where" in does or "window" in does:
            events = [event for part in answers for event in part["does"]["answer"].get("on", ())]
            if not events or any("window" in does and e["kind"] not in does["window"] or
                                 (e.get("where") or {}).keys() & does.get("where", {}).keys() for e in events):
                why.append(f"{row['name']}: choose a compatible Reaction.")
        if "bar_family" in does and not _merged(factors, dao, "window"):
            why.append(f"{row['name']}: choose a speed surge or extra turn.")
        if "only_kind" in does and not lead:
            why.append(f"{row['name']}: choose an ability aimed at creatures.")
        if "backlash" in does and not lead and not _merged(factors, dao, "foe"):
            why.append(f"{row['name']}: nobody resists it.")
    sums = price(design, source, who)
    if len(factors) + sums["bridges"] >= len(rules()["escalation"]):
        why.append("Too many pieces for one Art.")
    if sums["dc"] > 20 + sums["bonus"]:
        why.append(f"Its refinement asks for {sums['dc']}, and {20 + sums['bonus']} is the most you can reach.")
    if sums["cp"] > who["pool"]:
        why.append(f"It costs {sums['cp']} CP and you never hold more than {who['pool']}.")
    return list(dict.fromkeys(why))


# ---------------------------------------------------------------- the ability
def _die(part: dict[str, Any], factors: list[dict[str, Any]], source: dict[str, Any], cl: int) -> int:
    """The die of this Divinity, or of the source ability where the Divinity borrows it."""
    dice = (dice_for_cl(row.get("dice_by_cl"), cl) or row.get("dice") or {} for row in _all(source["effects"]) if part.get("source_die"))
    return next((each["sides"] for each in dice if each.get("sides")), part["die"]) + 2 * sum(row["does"].get("die_step", 0) for row in factors if row["dao"] == part.get("dao"))


def _amounts(who: dict[str, Any], die: int) -> dict[str, int]:
    pb = who["pb"]
    return {"pb": pb, "-pb": -pb, "pb+mod": pb + who["mod"], "5*pb": 5 * pb, "10*pb": 10 * pb, "30*pb": 30 * pb, "double_pb": 2 * pb, "+1die": f"1d{die}", "-1die": f"-1d{die}"}


def _filled(node: Any, who: dict[str, Any], die: int, types: list[str]) -> Any:
    """A factor's rows with the Art's own numbers in them."""
    if isinstance(node, list):
        return [_filled(row, who, die, types) for row in node]
    if not isinstance(node, dict):
        return node
    out = {}
    for key, value in node.items():
        if key in ("dice", "ruin") and value == "package":
            value = {"count": who["pb"], "sides": die}
        elif key == "damage_types" and value == "source":
            value = list(types)
        elif key in ("flat", "amount", "distance_ft", "bonus", "reduce", "reduce_threshold", "retry_cp", "ac", "dc", "traverse", "resist_first", "contest_bonus"):
            value = _amounts(who, die).get(value, value)
        out[key] = _filled(value, who, die, types)
    return out


def _brief(node: Any) -> Any:
    """The same rows, over at the start of the user's next turn instead of after a minute."""
    if isinstance(node, list):
        return [_brief(row) for row in node]
    if not isinstance(node, dict):
        return node
    out = {key: _brief(value) for key, value in node.items()}
    if out.get("duration") == "one_minute" or isinstance(out.get("duration"), dict) and out["duration"].get("kind") in ("minutes", "rounds"):
        out["duration"] = SHORT if out["duration"] == "one_minute" else {"kind": SHORT}
        out.pop("repeat_save", None)
    return out


def _aimed(node: Any, at: str) -> Any:
    if isinstance(node, list):
        return [_aimed(row, at) for row in node]
    if not isinstance(node, dict):
        return node
    out = {key: _aimed(value, at) for key, value in node.items()}
    return {**out, "applies_to": at} if out.get("applies_to") in ("target", "enemies_in_area", "creatures_in_area", "other_creatures_in_area", "chosen_enemies_in_area", "ally") else out


def _struck(hits: list[dict[str, Any]], ability: str, who: str = "target") -> dict[str, Any]:
    harms = any(row["type"] in ("damage", "extra_damage") for row in hits)
    return {"type": "save", "applies_to": who, "ability": ability.lower(), "dc": "technique_save_dc", "on_fail": hits,
            "on_success": [{"type": "half_damage", "applies_to": "target"}] if harms else []}


def mechanic_for(design: dict[str, Any], mechanics: dict[str, Any], who: dict[str, Any], key: str) -> dict[str, Any] | None:
    """The Art as one ability of its owner, or None when it does not have the source (any more)."""
    source = source_for(design, mechanics)
    if source is None or why_not(design, source, who):
        return None
    dao, factors, burdens = pieces(design)
    effects = [copy.deepcopy(row) for row in source["effects"]]
    lead, helps = _lead(effects), _help(effects)
    dealt = _typed_damage({"effects": effects})
    types = list((dealt or {}).get("damage_types") or dao["damage"])
    fields = [row for row in factors if {"burn", "shield"} & row["does"].get("field", {}).keys()]
    die = _die(fields[0] if fields else dao, factors, source, who["cl"])
    say = lambda rows: _filled(rows, who, die, types)
    factors = [{**part, "does": _filled(part["does"], who, _die(part, factors, source, who["cl"]), types)} for part in factors]
    # Amend the earlier piece before it is attached to an attack, a save or a Reaction.
    for part in factors:
        for effect in part["does"].get("foe", ()):
            if clock := effect.get("clock"):
                effect["clock"] = say(dao["factors"][clock]["does"]["foe"][0])
        if changes := part["does"].get("change"):
            for base in factors:
                if base["id"] in part["does"]["after"]:
                    rows = base["does"]
                    for effect in _all(rows.get("foe") or rows["answer"]["effects"]):
                        effect.update(changes.get(effect["type"], {}))
    take = lambda word: [row for rows in _merged(factors, dao, word) for row in rows]
    of_burdens = {word: value for row in burdens for word, value in (row.get("does") or {}).items()}

    if broken := of_burdens.get("on_broken"):
        of_burdens["anchor"] = {**of_burdens["anchor"], "on_destroyed": say(broken)}
    if of_burdens.get("attack_only") or of_burdens.get("within_die"):
        for row in _nested(factors, "condition"):
            data = row.get("condition_data", {})
            if of_burdens.get("within_die") and data.get("on_roll", {}).get("branches"):
                data["on_roll"]["within_die"] = True
            watch = data.get("rule", {}).get("on_act", {})
            if of_burdens.get("attack_only") and watch.get("act") == "technique":
                watch["attack_only"] = True
    if sense := of_burdens.get("veil_sense"):
        for row in _nested(factors, "state"):
            if row.get("rule", {}).get("veil"):
                row["rule"]["veil_sense"] = sense
    if of_burdens.get("one_fact"):
        reads = [row for row in _nested(factors, "read_creature") if row.get("facts")]
        first = reads[0]["facts"][0]
        for row in reads:
            row["facts"] = [first] if first in row["facts"] else []
    if family := of_burdens.get("bar_family"):
        for part in factors:
            if window := part["does"].get("window"):
                rows = part["does"][window]
                rows.append({"type": "condition", "condition": "limited_window", "applies_to": "self" if window == "self" else "target",
                             "duration": rows[0].get("duration", "until_end_of_turn"),
                             "condition_data": {"label": f"No {family.title()} Arts", "rule": {"bars_family": family}}})

    # A PB group includes the original recipient; a numeric increase is additional.
    def extra(word: str) -> int:
        return sum(who["pb"] - 1 if row["does"][word] == "pb" else row["does"][word] for row in factors
                   if word in row["does"] and (word == "targets" or not lead or "targets" not in row["does"]))

    # A source save decides all riders. On a hit, damage and unsaved riders land before one shared save.
    foe = sorted(take("foe"), key=lambda row: (row["type"] != "damage", row["type"] == "deny_teleport"))  # what holds it in place comes after what moves it
    if "delay_collapse" in of_burdens:
        for row in foe:
            if row.get("clock_only"):
                row["delay_collapse"] = True
    if upkeep := _merged(factors, dao, "upkeep"):
        for row in foe:
            if change := row.get("condition_data", {}).get("on_roll"):
                row["duration"] = {"kind": "minutes", "amount": 10}
                change.update(limit="round", upkeep=upkeep[0])
    through = [{"type": "ignore_resistance", "applies_to": "target", "damage_types": types}] if _merged(factors, dao, "pierce") else []
    if more := [kind for kinds in _merged(factors, dao, "types") for kind in kinds]:
        dealt["damage_types"] = list(dict.fromkeys([*types, *more]))
    aimed = bool(lead)
    more_targets = extra("targets")
    success = take("success")

    def bind(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Give the layers on this branch their break route, after the roll that actually applied them."""
        layers = [row for row in _all(rows) if row["type"] == "condition" and not row.get("parent_condition")]
        if knot := of_burdens.get("knot"):
            for row in layers:
                row["action_escape"] = knot
        if layers and (anchor := of_burdens.get("anchor")):
            return [*rows, {**anchor, "guards": list(dict.fromkeys(row["condition"] for row in layers))}]
        return rows

    if lead and lead["type"] == "attack":
        direct, resisted = [], []
        for row in foe:
            (direct if row["type"] in ("damage", "extra_damage") or row.get("with_hit") else resisted).append(row)
        direct = bind(direct)
        if resisted:
            saving = next(part["dao"] for part in factors if any(row in resisted for row in part["does"].get("foe", ())))
            save = _struck(bind(resisted), next(iter(_merged(factors, dao, "save")), divinities()[saving]["save"]))
            save["on_success"].extend(success)
            if "backlash" in of_burdens:
                save["on_success_by_5"] = of_burdens["backlash"]
            direct.append(save)
        lead["on_hit"] = [*through, *(lead.get("on_hit") or []), *direct]
    elif lead:
        lead["on_fail"] = [*through, *(lead.get("on_fail") or []), *bind(foe)]
        if success:
            lead["on_success"] = [*(lead.get("on_success") or []), *success]
    elif foe:
        lead = _struck(bind(foe), next(iter(_merged(factors, dao, "save")), dao["save"]))
        lead["on_success"].extend(success)
        effects.append({"type": "extra_targets", "who": "hostile", "count": 1 + more_targets, "range_ft": 60, "effects": [lead]})
    if noticed := take("resisted_by_5"):
        contest = save if lead["type"] == "attack" else lead
        contest.setdefault("on_success_by_5", []).extend(noticed)
    if breaches := _merged(factors, dao, "breach"):  # damage reads it from the ability's own rows
        effects[0]["breach"] = breaches
    if "only_kind" in of_burdens:
        lead["only_kind"] = of_burdens["only_kind"]
    if backlash := of_burdens.get("backlash"):
        if lead["type"] == "attack":
            lead.setdefault("on_miss", []).append({"type": "if_missed_by", "min": 5, "effects": backlash})
        else:
            lead.setdefault("on_success_by_5", []).extend(backlash)
    reach, area, duration = copy.deepcopy(source.get("range")), copy.deepcopy(source.get("area")), copy.deepcopy(source.get("duration") or {"kind": "instant"})
    activation, target = source["activation"], source.get("target")
    answers, sizes = _merged(factors, dao, "answer"), _merged(factors, dao, "area")
    if answers:
        activation = {**activation, "economy": "reaction", "trigger": None, "source": "immortal", "trigger_reading": copy.deepcopy(next(row["on"] for row in answers if "on" in row))}
        activation["trigger_reading"] += [{"kind": f"ally_{row['kind']}", "range_ft": wide["allies"]} for wide in answers if "allies" in wide
                                          for row in activation["trigger_reading"] if not row["kind"].startswith("ally_") and row["kind"] in ("attacked", "hit", "damaged", "condition_gained")]
        if event := of_burdens.get("event_only"):
            activation["trigger_reading"] = [row for row in activation["trigger_reading"] if row["kind"] == event]
        if where := of_burdens.get("where"):
            if where.get("types") == "source":
                where = {**where, "types": types}
            for event in activation["trigger_reading"]:
                event.setdefault("where", {}).update(where)
        effects = [*(row for answer in answers for row in answer["effects"]), *([{**lead, "applies_to": "attacker"}] if lead else []), *_aimed(helps, "self")]
        reach, area, target, duration = {"kind": "feet", "feet": 60}, None, None, {"kind": "instant"}
    elif sizes and not (area or {}).get("size_ft"):
        area, reach = {"shape": "sphere", "size_ft": max(sizes), "centered_on_self": False}, {"kind": "feet", "feet": max(60, int((reach or {}).get("feet") or 0))}
        lead["applies_to"], target = "enemies_in_area", None

    if event := of_burdens.get("react_when"):
        activation = {**activation, "economy": "reaction", "trigger": None, "source": "immortal", "trigger_reading": [{"kind": event}]}
        effects = _aimed(effects, "self")
        target = "self"
    if _merged(factors, dao, "all_creatures"):
        lead["applies_to"] = "creatures_in_area"
    if objects := _merged(factors, dao, "objects"):
        lead["object_damage"] = objects[0]
        if not area:
            lead["object_target"] = "any"

    # what its user and friends get
    reaches = "react_when" not in of_burdens and bool(helps) and any(row.get("applies_to") in ("target", "ally") for row in helps) and not aimed
    if reaches and not (target or answers or area or _merged(factors, dao, "wall")):
        target = {"kind": "ally_or_self"}  # hostile extras and marks do not retarget the healing
    friend = [{**row, "applies_to": "target" if reaches else "self"} for row in take("friend")]
    for gift in friend:
        if gift["type"] == "damage_reduction":
            if "narrow" in of_burdens:
                gift["damage_types"] = types[:1]
            if "ablative" in of_burdens:
                gift["ablative"] = of_burdens["ablative"]
    if guard := of_burdens.get("guard_gift"):
        friend.append({**guard, "applies_to": "target" if reaches else "self"})
    effects += friend
    for row in take("self"):
        if isinstance(row.get("effects"), str):  # what the named factor does to a foe
            row["effects"] = say(dao["factors"][row["effects"]]["does"]["friend" if row.pop("benefit", False) else "foe"])
        if row.pop("before_source", False):
            effects.insert(0, row)
        else:
            effects.append(row)
    given = [{**row, "applies_to": "target"} for row in [*copy.deepcopy(helps), *friend]]
    if given and (wide := extra("friends")):
        effects.append({"type": "extra_targets", "who": "ally", "count": wide, "range_ft": 60, "exclude_self": not reaches, "exclude_first": reaches, "effects": given})
    if rows := take("allies"):
        effects.append({"type": "extra_targets", "who": "ally", "count": "pb", "range_ft": 60, "exclude_self": True, "effects": rows})
    if rows := take("ally"):
        effects.append({"type": "extra_targets", "who": "ally", "count": 1, "range_ft": 60, "exclude_self": True, "effects": rows})

    for order in _merged(factors, dao, "unit"):
        effects.append({"type": "extra_targets", "who": "ally", "count": "any", "range_ft": 60, "choose": False,
                        "exclude_self": True, "willing": True, "effects": say(dao["factors"][order]["does"]["ally"])})

    # how far it goes
    if aimed and more_targets:
        effects.append({"type": "extra_targets", "who": "hostile", "count": more_targets, "exclude_first": True, "action_reach": True, "effects": [copy.deepcopy(lead)]})
    if _merged(factors, dao, "again"):
        effects.append({"type": "aspect_check", "applies_to": "target", "harmful": True, "name": "Cultivation Check", "dc_of": "target_save_dc", "on_success": [copy.deepcopy(lead)]})
    if times := _merged(factors, dao, "range_times"):
        reach = {**reach, "feet": reach["feet"] * times[0]}
    if fields := _merged(factors, dao, "field"):
        effects.append(_field(design, fields, lead, say, dao, bool(reach and reach.get("feet")) and target != "self"))
        if anchor := of_burdens.get("anchor"):
            effects.append({**anchor, "guards_zone": True})
    for origin in _merged(factors, dao, "origin"):
        source_id, _, option = design["source"].partition("@")
        installed = source_id + ("#" + option.lower().replace(" ", "_") if option else "")
        effects.append({"type": "state", "applies_to": "self", "name": key + "." + str(len(effects)), "label": design["name"], "duration": MINUTE,
                        "lends_origin": {**origin, "area": design["name"], "of": [installed]}})
    if walls := _merged(factors, dao, "wall"):
        longer = _merged(factors, dao, "longer")
        # the wall is what is aimed: what the source gives still goes to a friend, not to whoever stands where the wall rises
        if gifts := [row for row in effects if reaches and row.get("applies_to") == "target"]:
            effects = [row for row in effects if row not in gifts]
            if more := next((row for row in effects if row["type"] == "extra_targets" and row["who"] == "ally" and isinstance(row["count"], int)), None):
                more.update(count=more["count"] + 1, exclude_first=False, exclude_self=False, prefer="all")
            else:
                effects.append({"type": "extra_targets", "who": "ally", "count": 1, "range_ft": int((reach or {}).get("feet") or 5), "prefer": "all", "effects": gifts})
        effects.append({"type": "zone", "applies_to": "self", "duration": MINUTE, "wall": {**copy.deepcopy(walls[0]), "length_ft": max([walls[0]["length_ft"], *longer])}})
    if routes := _merged(factors, dao, "route"):
        for row in effects:
            if row["type"] == "open_route":
                for route in routes:
                    row["profile"].update(route)
    if omit := of_burdens.get("omit"):
        effects = _omit(effects, omit)
    if "suppress_only" in of_burdens:
        for row in _nested(effects, "remove_condition", "end_effect"):
            if row["type"] == "remove_condition":
                row.update(type="end_effect", conditions=[row.pop("condition")], select="any")
            row.pop("by_margin", None)
            row.update(on_success="suppress", until="actor_start")
    if any(row["type"] == "healing" for row in helps) and "healing" not in of_burdens.get("omit", ()):
        for row in _all(effects):
            if row["type"] == "restore_maximum":
                row["heal"] = True

    # what it costs its user
    effects += [row for burden in burdens for row in say((burden.get("does") or {}).get("self") or [])]
    if minutes := _merged(factors, dao, "minutes"):
        for row in _all(effects):
            spec = row.get("zone_spec", row)
            if spec.get("duration") in ("one_minute", MINUTE, {"kind": "minutes", "amount": 1}):
                spec["duration"] = {**MINUTE, "amount": max(minutes)}
    if upgrades := _merged(factors, dao, "improve"):
        for row in _all(effects):
            if row["type"] == "bound_object":
                row["improve"] = upgrades
            if row.get("wall", {}).get("object"):
                row["wall"]["object"]["improve"] = upgrades
    effects = [*take("first"), *effects]
    activation = {**activation, "economy": "bonus_action"} if _merged(factors, dao, "economy") else activation

    if asked := [row["does"]["needs"] for row in burdens if "needs" in row.get("does", {})]:
        prior = activation.get("needs") or []
        activation = {**activation, "needs": [*([prior] if isinstance(prior, str) else prior), *asked]}
    for row in effects:
        if row.get("arrival"):
            for burden in burdens:
                row.update(burden.get("does", {}).get("landing", {}))
        if "one_way" in of_burdens and row.get("zone_spec", {}).get("ask_place"):
            row["zone_spec"]["triggers"] = [trigger for trigger in row["zone_spec"]["triggers"]
                                             if not any(effect.get("through") for effect in trigger["effects"])]
        if row["type"] == "size_change" and "fixed_size" in of_burdens:
            row["size"] = of_burdens["fixed_size"]
        if row.get("material") and "materials" in of_burdens:
            row["materials"] = of_burdens["materials"]
    if of_burdens.keys() & {"check_failure", "single_trigger", "known_only"}:
        for row in _all(effects):
            if row["type"] == "aspect_check" and "check_failure" in of_burdens:
                row.setdefault("on_failure_by_5", []).extend(say(of_burdens["check_failure"]))
            if row["type"] == "zone" and "single_trigger" in of_burdens:
                for trigger in row.get("zone_spec", row).get("triggers", []):
                    trigger["spend_area"] = True
            if row.get("copy_to") and "known_only" in of_burdens:
                row["known_only"] = True
    if needs := [row["does"]["needs_target"] for row in burdens if "needs_target" in row.get("does", {})]:
        if "treatable" in needs:
            injury = next(row for row in foe if row.get("on_success") == "aggravate")
            needs[needs.index("treatable")] = "effect " + " ".join(injury["conditions"])
        if not (area or {}).get("size_ft"):
            activation = {**activation, "needs_target": [*needs, activation.get("needs_target", [])]}
        for row in effects:
            if row["type"] == "extra_targets":
                row["needs_target"] = needs
            elif area and row.get("applies_to") != "self":
                row.setdefault("target_select", {})["needs_target"] = needs
    if delays := _merged(factors, dao, "delay"):
        state = "stored_" + key.rsplit(".", 1)[-1]
        activation = {**activation, "delay": {**delays[0], "state": state} if isinstance(delays[0], dict) else state}
    elif "delay" in of_burdens:
        activation = {**activation, "delay": of_burdens["delay"]}
    if lead and aimed and not area and not answers and "range" not in of_burdens:
        activation = {**activation, "routes": list(dict.fromkeys(row["dao"] for row in factors if "foe" in row["does"]))}
    if "charge" in of_burdens:
        state = "charge_" + key.rsplit(".", 1)[-1]
        asked = activation.get("needs") or []
        activation = {**activation, "needs": [*([asked] if isinstance(asked, str) else asked), state]}
        effects.insert(0, {"type": "remove_condition", "condition": "state." + state, "applies_to": "self"})
    if "range" in of_burdens:
        reach = {"kind": "touch", "feet": of_burdens["range"]}
        for row in _all(effects):
            if row["type"] == "extra_targets":
                row.pop("action_reach", None)
                row["range_ft"] = reach["feet"]
    held = any(row.get("duration") == "concentration" for row in _walk(effects)) and not (duration or {}).get("concentration")
    if "concentration" in of_burdens or held:  # what holds while you concentrate asks it of you here too
        duration = {**MINUTE, "amount": max(_merged(factors, dao, "minutes") or [1]), "concentration": True}
        if of_burdens.get("fragile"):
            activation = {**activation, "fragile": True}
        for row in effects:
            if row["type"] == "zone":
                spec = row.get("zone_spec", row)
                spec["duration"] = duration
                for trigger in spec.get("triggers", []):
                    for effect in _all(trigger.get("effects")):
                        if effect.get("duration") in ("one_minute", MINUTE):
                            effect["duration"] = "concentration"
    if of_burdens.get("notify_target"):
        notice = {"type": "read_creature", "applies_to": "target", "inspect": "scanned"}
        if aimed:
            effects.insert(0, notice)
        else:
            next(e for e in effects if e["type"] == "extra_targets" and e["who"] == "hostile")["effects"].insert(0, notice)
    if families := of_burdens.get("disclose"):
        effects.insert(0, {"type": "read_creature", "applies_to": "self", "inspect": "broadcast", "families": families,
                           "text": " ".join(spoken(row, design, source, who) for row in factors)})
    if of_burdens.get("announce"):
        activation = {**activation, "announcement": " ".join(spoken(row, design, source, who) for row in factors)}
    activation = {**activation, "family": dao["id"]}
    sums = price(design, source, who)
    other_costs = [{"resource": "martial_focus", "amount": points}] if (points := focus(source)) else []
    once = next((row["does"]["once"] for row in [*factors, *burdens] if "once" in (row.get("does") or {})), None)
    limit = f"once_per_{once}" if once else source.get("use_limit")
    return {**{name: value for name, value in source.items() if name not in NOT_ITS_OWN}, "mechanic_id": key, "kind": "immortal_art", "name": design["name"],
            "activation": activation, "cost": [[{"resource": "cp", "amount": sums["cp"], "amount_formula": None}, *other_costs]], "range": reach, "area": area, "target": target,
            "duration": duration, "use_limit": limit, "effects": _brief(effects) if "short" in of_burdens else effects, "options": [],
            "text": told(design, source, who), "immortal_from": source["mechanic_id"]}


def key_of(design: dict[str, Any]) -> str:
    """The Art's id: its pieces and its name, so that the same design is the same ability everywhere."""
    told = [design["name"], design["source"], design["dao"], *(design[k] for k in OPTIONAL if design.get(k)), *design["factors"], *design["burdens"]]
    return "tianxia.immortal_art." + hashlib.sha256("|".join(told).encode()).hexdigest()[:12]


def techniques(sheet: dict[str, Any]) -> list[dict[str, Any]]:
    """The Forged Techniques of a sheet, with the ids they are known by."""
    held = sheet.get("forged_techniques")
    return [{**row, "technique_id": known_as(row)} for row in held] if isinstance(held, list) else []


def held(sheet: dict[str, Any], mechanics: dict[str, Any]) -> dict[str, Any]:
    """The Forged Techniques of a sheet as abilities an Art can be built on."""
    made = {}
    for technique in techniques(sheet):
        if mechanic := forged_mechanic(technique, mechanics):
            made[technique["technique_id"]] = mechanic
    return made


def designs(sheet: dict[str, Any]) -> list[dict[str, Any]]:
    """The Immortal Arts a character has; a built sheet without any says so in words."""
    return [{**OPTIONAL, **art} for art in arts] if isinstance(arts := sheet.get("immortal_arts"), list) else []


def arts(sheet: dict[str, Any], mechanics: dict[str, Any], who: dict[str, Any], owned: list[str]) -> dict[str, dict[str, Any]]:
    """The Immortal Arts of a sheet as abilities, by id. One whose source its owner no longer has is not there."""
    if not designs(sheet):
        return {}
    have = {**{key: mechanics[key] for key in owned if key in mechanics}, **held(sheet, mechanics)}
    made = {}
    for design in designs(sheet):
        key = key_of(design)
        if not (art := mechanic_for(design, have, who, key)):
            continue
        made[key] = art
        dao, factors, burdens = pieces(design)
        releases = _merged(factors, dao, "release")
        if _merged(factors, dao, "delay") and isinstance(art["activation"]["delay"], str):
            state = art["activation"]["delay"]
            releases.append({"name": "Release", "activation": {"economy": art["activation"]["economy"], "family": dao["id"], "requires_state": state},
                             "range": {"kind": "self"}, "target": {"kind": "self"}, "effects": [{"type": "release_delayed", "state": state}]})
        for release in releases:
            name = f"{release['name']}: {art['name']}"
            made[key + ".release"] = {**release, "mechanic_id": key + ".release", "kind": "immortal_art", "name": name, "text": name,
                                      "cost": [], "options": [], "duration": {"kind": "instant"}}
        if any(row.get("does", {}).get("charge") for row in burdens):
            name = f"Charge {art['name']}"
            made[key + ".charge"] = {"mechanic_id": key + ".charge", "kind": "immortal_art", "name": name, "text": name,
                "activation": {"economy": "action"}, "range": {"kind": "self"}, "target": {"kind": "self"}, "cost": [], "options": [],
                "duration": {"kind": "until_end_of_your_next_turn"}, "effects": [{"type": "state", "applies_to": "self",
                    "name": art["activation"]["needs"][-1], "label": name, "duration": "until_end_of_your_next_turn"}]}
    return made


def _field(design: dict[str, Any], fields: list[dict[str, Any]], lead: dict[str, Any], say: Any, dao: dict[str, Any], aimed: bool) -> dict[str, Any]:
    """The place an Art lays on the map: all its field pieces are one area."""
    rule = {word: value for row in fields for word, value in row.items()}
    own = bool(rule.get("self") or rule.get("follows")) or not aimed
    scope = "other_creatures_in_area" if rule.get("who") == "any" else "enemies_in_area"
    triggers = []
    if rule.get("repeat"):
        triggers.append({"id": "source", "name": design["name"], "on": ["enter", "start"], "effects": [{**copy.deepcopy(lead), "applies_to": scope}]})
    if rule.get("burn"):
        damage = say({"type": "damage", "applies_to": "target", "dice": "package", "damage_types": rule.get("types") or "source"})
        triggers.append({"id": "burn", "name": design["name"], "on": rule.get("on") or ["enter", "start"], "effects": [_struck([damage], dao["save"], scope)]})
    if rule.get("shield"):
        triggers.append({"id": "shield", "name": design["name"], "on": ["start"], "who": "self", "effects": [say({"type": "temp_hp", "applies_to": "target", "dice": "package"})]})
    for trigger in triggers:
        trigger["per_round"] = True
    triggers += [copy.deepcopy(trigger) for row in fields for trigger in row.get("triggers") or []]
    if rule.get("spare"):  # what would touch everyone leaves its maker's side alone
        for trigger in triggers:
            for effect in trigger["effects"]:
                if effect.get("applies_to") in ("creatures_in_area", "other_creatures_in_area"):
                    effect["applies_to"] = "enemies_in_area"
        rule = {**rule, "difficult": "hostile"} if "difficult" in rule else rule
    inside = [part for row in fields for part in row.get("inside") or []]
    spec = {"name": design["name"], "mark": design["name"], "shape": "sphere", "size_ft": rule.get("feet", 20) + rule.get("wider", 0), "duration": dict(MINUTE), "triggers": triggers, "inside": copy.deepcopy(inside),
            **({"centered_on_self": True} if own else {"center": "impact"}), **{word: rule[word] for word in ("difficult", "obscured", "becomes") if word in rule},
            **({"follows_owner": True} if rule.get("follows") else {})}
    if "domain" in rule:
        spec["domain"] = {**say(rule["domain"]), "bonus": rule.get("contest_bonus", 0)}
    return {"type": "zone", "applies_to": "self" if own else "target", "zone_spec": spec}


# ---------------------------------------------------------------- its words
def told(design: dict[str, Any], source: dict[str, Any], who: dict[str, Any]) -> str:
    """What a fight button and the sheet say about it."""
    return "\n".join(part for part in (design["idea"], *lines(design, source, who), design["picture"]) if part)


def spoken(part: dict[str, Any], design: dict[str, Any], source: dict[str, Any], who: dict[str, Any]) -> str:
    dao, factors, _ = pieces(design)
    die, pb = _die(part if "die" in part else dao, factors, source, who["cl"]), who["pb"]
    dealt = _typed_damage(source)
    helped = any(row.get("applies_to") in ("target", "ally") for row in _help(source["effects"])) and not _lead(source["effects"])
    words = {"package": f"{pb}d{die}", "pb": pb, "double_pb": 2 * pb, "five_pb": 5 * pb, "ten_pb": 10 * pb, "thirty_pb": 30 * pb, "pb_mod": pb + who["mod"],
             "threshold": 5 + pb, "anchor_ac": 10 + pb + who["mod"], "anchor_hp": 5 * (pb + who["mod"]), "domain_hp": 6 * pb + 5 * who["mod"],
             "block_hp": 10 * pb + 5 * who["mod"], "frame_hp": 15 * pb + 5 * who["mod"],
             "first_type": ((dealt or {}).get("damage_types") or dao["damage"])[0],
             "types": " or ".join((dealt or {}).get("damage_types") or dao["damage"]), "friend": "the one it helps" if helped else "you", "Friend": "The one it helps" if helped else "You"}
    text = part["says"].format(**words)
    return text if helped else text.replace("You gains", "You gain").replace("You adds", "You add").replace("You has", "You have").replace("You saves", "You save").replace(
        "You moves", "You move").replace("You regains", "You regain").replace("their Speed", "your Speed").replace("unless they attack", "unless you attack").replace("you takes", "you take").replace(
        "makes you Invisible", "makes you Invisible").replace("turn you regains", "turn you regain")


def lines(design: dict[str, Any], source: dict[str, Any], who: dict[str, Any]) -> list[str]:
    """What it does, a sentence for each piece: the source, the factors, the burdens."""
    dao, factors, burdens = pieces(design)
    said = [f"It is {source['name']}, raised by the Dao of {dao['name']}.", *(spoken(row, design, source, who) for row in [*factors, *burdens])]
    target = source.get("target")
    if who["cl"] >= 36 and (source.get("area") or isinstance(target, dict) and target.get("count", 1) != 1
                            or any(row["type"] in ("zone", "extra_targets") or row.get("applies_to") in ("allies", "self_and_allies", "allies_in_area", "enemies_in_area", "creatures_in_area", "other_creatures_in_area", "chosen_enemies_in_area") for row in source["effects"])
                            or any({"area", "field", "wall", "targets", "friends", "allies"} & row["does"].keys() for row in factors)):
        said.append("As a one-minute ritual, you can spread it over a radius of up to one mile at no extra Mandate, with the usual CP cost and saves.")
    return said
