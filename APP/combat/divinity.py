"""Permanent divinity. A scene and a meal each return a fresh record and their result."""
from copy import deepcopy
import json
from pathlib import Path
from random import Random

from path_keys import CP_POOLS
from rule_files import rule_json
from .gate2_runtime_models import ActionDefinition
from .typed_executor import slug

DATA = rule_json(Path(__file__).with_name("rules") / "divinity.json")
PARTS, SIZES, RUINS = (DATA[k] for k in ("parts", "sizes", "ruins"))
GIFTS = {name: dict(row, part=part) for part, place in PARTS.items() for name, row in place["gifts"].items()}
POOLS = (*CP_POOLS, "resource:core.nectar", "resource:core.honey", "resource:named.nectar", "resource:named.honey")
# Where the chapter prints each of them (authority/typed_mechanics/rules_text.json).
RECORD = "tianxia.divinity."
CLOSED = "condition:typed.closed_gates"
for kind, rows in (("gift", GIFTS), ("ruin", RUINS), ("beat", {p["beat"]["name"]: p["beat"] for p in PARTS.values()})):
    for name, row in rows.items():
        row["record"] = f"{RECORD}{kind}.{slug(name)}"
DAMAGE = "ACID BLUDGEONING COLD FIRE FORCE LIGHTNING NECROTIC PIERCING POISON PSYCHIC RADIANT SLASHING THUNDER".split()


def new(**more):
    return dict(stain=0, breaks=[], closed=False, gifts=[], ruins=[], hollow=False, native=False) | more


def _action(actor_id, name, economy, record, variant="", typed=(), target_kind="SELF", **params):
    from .factory_compiler import short_key
    return ActionDefinition(source_definition_id=f"action:typed.{short_key(actor_id)}.{record}{variant}", display_name=name, owner_id=actor_id,
                            economy=economy, resolution_kind="DIVINITY", target_kind=target_kind,
                            range_ft=params.get("range"), parameters=dict(params, typed={"source": record, **dict(typed)}))


def around(row):
    """A Gift that begins with its user names no target."""
    return "range" not in row or row.get("area") in ("self", "others", "allies", "enemies") and not row.get("fall")


def gift_actions(actor_id, record):
    out = {}
    for item in record["gifts"]:
        name, size = item["gift"], item["size"]
        row = GIFTS[name] | SIZES[size]
        params = dict(gift=row, size=size, range=row.get("range"))
        if row.get("damage"):
            params.update(delivers_strike=True, expected_damage=int(row["dice"] * 5.5 / (2 if row.get("half") else 1)))
        typed = {"inward_line": f"{size}: it acts as CL {row['cl']}, with save DC {row['dc']}, a Blow of {row['dice']}d10 and Hold {row['hold']}."}
        if row.get("revive"):
            typed["effects"] = [{"type": "soul_return", "within": "scene"}]
        made = _action(actor_id, name, "REACTION" if "reaction" in row else "ACTION", row["record"], "#" + size.lower(), typed,
                       "SELF" if around(row) else "ANY_CREATURE", **params)
        out[made.source_definition_id] = made
    return list(out.values())


def gate_actions(actor_id):
    return [_action(actor_id, "Close the gates", "BONUS_ACTION", RECORD + "close_the_gates", close=True, player_only=True),
            _action(actor_id, "Open the gates", "ACTION", RECORD + "open_the_gates", close=False, player_only=True,
                    requires_condition=CLOSED, requirement_text="Your gates are open.")]


def rib_action(actor_id):
    record = next(row["record"] for row in GIFTS.values() if "escape" in row)
    return _action(actor_id, "Break the ribs", "ACTION", record, "#escape", escape=True)


def has_gates(record, resources):
    return not record["hollow"] and any(r.resource_id in POOLS and r.maximum for r in resources)


def settle(record, gained, rng):
    """gained is the total admitted while open, even if the gates have since closed."""
    out = deepcopy(record)
    result = {"gained": gained, "roll": None, "break": None}
    if not gained or out["hollow"]:
        return out, result
    out["stain"] += gained
    result["roll"] = rng.randint(1, 20)
    if result["roll"] <= out["stain"]:
        roll = rng.randint(1, 12) + 2 * len(out["breaks"])
        loss = ("Cracked Sea" if roll <= 4 else "Dead Way" if roll <= 7 else
                "Fallen Stone" if roll <= 9 else "Low Ceiling" if roll <= 11 else "Hollow")
        if loss == "Fallen Stone" and not out.get("foundation"):
            loss = "Cracked Sea"
        if loss == "Dead Way":
            ways = out.get("families") or out.get("aspects")
            if ways:
                way = rng.choice(ways)
                out.setdefault("silent", []).append(way)
                ways.remove(way)
                result["silent"] = way
        if loss == "Fallen Stone":
            out["foundation"] = False
        if loss == "Hollow":
            out.update(hollow=True, foundation=False, aspects=[], families=[])
        out["breaks"].append(loss)
        result.update({"break": loss, "break_total": roll})
    return out, result


def draw_ruins(existing, count, rng):
    """One draw may yield a pair. Each option for a good Answer is a whole draw."""
    taken, result = set(existing), []
    while count and len(taken) < len(RUINS) - 1:
        name = rng.choice(tuple(RUINS))
        if name in taken:
            continue
        count -= 1
        if "draw" in RUINS[name]:
            count += RUINS[name]["draw"]
        else:
            taken.add(name)
            result.append(name)
    return result


def keep(record, ruins, rng):
    out = deepcopy(record)
    out["ruins"].extend(ruins)
    if any(RUINS[r].get("vulnerability") for r in ruins):
        out["vulnerability"] = rng.choice(DAMAGE)
    return out


def eat(record, part, size, rng):
    """Story supplies con_mod and calls keep with the chosen draw on a 21+."""
    piece = SIZES[size]
    roll = rng.randint(1, 20)
    prior = record.get("pieces", 0)
    answer = roll + record.get("con_mod", 0) - 3 * prior - piece["penalty"]
    out = deepcopy(record)
    out["pieces"] = prior + 1
    result = dict(d20=roll, answer=answer)
    if answer <= 7:
        out["kept"] = True
    if answer >= 13:
        gift = dict(gift=rng.choice(tuple(PARTS[part]["gifts"])), size=size)
        out["gifts"] = (out["gifts"] + [gift])[-(3 if out["hollow"] else 1):]
        result["gift"] = gift
    drawn = draw_ruins(out["ruins"], 2 if 8 <= answer <= 12 else 1, rng)
    if answer >= 21:
        result["choose"] = [drawn, draw_ruins(out["ruins"] + drawn, 1, rng)]
    else:
        result["ruins"] = drawn
        out = keep(out, drawn, rng)
    if out["closed"] and not out["hollow"]:
        out.setdefault("settling", []).append(piece["stain"])
    elif not out["hollow"]:
        out, result["stain"] = settle(out, piece["stain"], rng)
    return out, result


def inhabitant(state, seed, part=None, size=None, hollow=True):
    rng = Random(seed)
    part = part or rng.choice(tuple(PARTS))
    count, wounds = {"Turning": (0, 2), "Grown": (1, rng.randint(1, 2)), "Great": (rng.randint(2, 3), 3)}[state]
    gifts = [dict(gift=name, size="Marrow" if state == "Great" and not i else size or rng.choice(("Crumb", "Mouthful")))
             for i, name in enumerate(rng.sample(list(PARTS[part]["gifts"]), count))]
    record = new(native=True, hollow=hollow, gifts=gifts, state=state, part=part)
    return keep(record, draw_ruins([], wounds, rng)[:wounds], rng)


def signs(record):
    return ". ".join(RUINS[name]["sign"] + (f" ({record['vulnerability'].lower()})" if RUINS[name].get("vulnerability") else "")
                     for name in record["ruins"])


def project(sheet, record):
    """Apply permanent losses to a fresh body. Keep physical statistics and training."""
    from canonical_catalog.service import talent_aspect_ids
    from .ability_scores import ability_modifiers
    from .table_advance import base_ability_index
    out = deepcopy(sheet)
    div = out["divinity"] = deepcopy(record)
    out["divinity_applied"] = True
    div["con_mod"] = ability_modifiers(sheet).get("CON", 0)
    stats, identity = out["ability_scores_and_statistics"], out["identity"]
    ways = out.setdefault("aspects_and_talents", {})
    hollow = div["hollow"]
    if hollow or "Fallen Stone" in div["breaks"]:
        out.pop("foundation", None)
    silent = set(div.get("silent", ()))
    if hollow:
        for key in ("being", "core", "forged_techniques", "immortal_arts", "methods", "lived", "nature"):
            out.pop(key, None)
        identity.update(realm=None, path_id=None, path_ids=[], paths=[], path_levels={})
        identity["creature_types"] = [t for t in identity.get("creature_types", []) if t.lower() not in ("demon", "tennin")]
        out["path_and_subpath"] = {}
        ways.clear()
    elif silent:
        owners = talent_aspect_ids()
        ways["aspect_record_ids"] = [a for a in ways["aspect_record_ids"] if a not in silent]
        ways["learned_talent_record_ids"] = [t for t in ways.get("learned_talent_record_ids", ()) if owners.get(t) not in silent]
        ways["automatic_aspect_component_record_ids"] = [t for a in ways["aspect_record_ids"] for t in base_ability_index().get(a, ())]
        if owners.get(ways.get("background_talent_record_id")) in silent:
            ways["background_talent_record_id"] = None
    div.update(aspects=list(ways.get("aspect_record_ids", ())), foundation=bool(out.get("foundation")))
    for key in ("primary_resource", "hit_points", "speed"):
        if isinstance(stats.get(key), str):
            stats[key] = json.loads(stats[key])
    pool = stats.get("primary_resource")
    if pool:
        cracks = div["breaks"].count("Cracked Sea")
        for row in [pool, *pool.get("definitions", [])]:
            field = "maximum" if "maximum" in row else "max"
            maximum = row[field]
            row[field] = 0 if hollow else max(0, maximum - cracks * (maximum // 4))
            if "build_state_current" in row:
                row["build_state_current"] = min(row["build_state_current"], row[field])
    for name in div["ruins"]:
        rule = RUINS[name]
        if "hp_divisor" in rule:
            hp = stats["hit_points"]
            hp["maximum"] = max(1, hp["maximum"] // rule["hp_divisor"])
            hp["build_state_current"] = min(hp.get("build_state_current", hp["maximum"]), hp["maximum"])
        if "speed_cap" in rule:
            stats["speed"] = {k: min(v, rule["speed_cap"]) if k.endswith("_ft") else v for k, v in stats["speed"].items()}
            stats["speed"]["walking_ft"] = rule["speed_cap"]
        if rule.get("empty_hands"):
            for entry in out.get("equipment", ()):
                if kit := entry.get("starting_kit"):
                    kit["items"] = [i for i in kit["items"] if ".weapon." not in i["item_id"]
                                    and ".shield" not in i["item_id"]]
                    kit.pop("treasure_weapon", None)
                    kit.pop("resolved_treasure_weapon", None)
    return out
