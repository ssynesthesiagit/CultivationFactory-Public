"""Passive and reaction building blocks for Factory characters (combat must fight at level).

Which feature uses which block, and its numbers, live in the owner-editable
``combat/rules/feature_blocks.json`` (a number written "typed" is read from the feature's typed record,
combat/typed_numbers.py).  The compiler resolves them per character
into the bundle (``typed_reactions`` and ``typed_passives``); the engine calls the
three checkpoint hooks below for Factory fighters only.  Every state change goes
through engine events (RESOURCE_SPENT, MODIFIER_APPLIED, REACTION_RESOLVED,
DAMAGE_COMMITTED), so saved fights replay unchanged.

The reaction policy is deliberately simple: react when it is affordable and
changes the outcome (a save turns into a success, a hit into a miss) or, for
damage soak and parries, when the hit is big enough to matter.  A free parry is
tried before a paid soak.

Passive blocks change the compiled actions (extra_attack, on_hit_damage) or are
checked when damage lands (resistance); already_applied marks features whose
effect is already in the sheet or the compiled actions (e.g. Unarmored Defense in the AC).
"""

from __future__ import annotations

from . import wheel_moves

from .relation_models import opposed
from .roll_mode_semantics import require_roll_target

import copy
import hashlib
import json
import logging
import math
import re
from contextlib import ContextDecorator, contextmanager
from contextvars import ContextVar
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from typing import Any

from . import resource_costs, chosen_system, motion, unmaking
from .resource_costs import as_dict as cost_dict
from .effect_harm import classify_effect, children as effect_children
from .typed_amounts import kept_hp, static_bonus
from .critical_attacks import hits as critical_hits
from .attack_delivery import reaches_out
from .creature_passage import protection as passage_protection, returning
from .granted_movement import exempt as granted_movement_exempt
from .item_uses import destroyed_opportunity
from .reaction_plan import player_decision
from .read_queries import pure, shared_query
from .relations import opportunity as charm_opportunity
from .typed_executor import (
    condition_rules, opportunity as absence_opportunity, passage_no_opportunity, _mark_slug, bears_mark, opened_before)
from .control_flow import CheckpointError, response_failure_pending
from .action_availability import is_sealed

RULES_PATH = Path(__file__).resolve().parent / "rules" / "feature_blocks.json"


def rules() -> dict[str, Any]:
    """combat/rules/feature_blocks.json, with every combat/rules/feature_blocks.d/*.json's features merged in."""
    return _merged_rules(RULES_PATH)


@lru_cache(maxsize=None)
def _merged_rules(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    for extra in sorted((path.parent / "feature_blocks.d").glob("*.json")):
        data["features"].update(json.loads(extra.read_text(encoding="utf-8")).get("features") or {})
    return data


# A typed ``on_event`` row is a passive declaration read by :func:`on_event`, not an effect of using an
# ability (combat/typed_executor.py maps its type to a no-op). It names one engine event and the effects
# that run after it; the field names are the ones combat/reaction_triggers.py already reads for a trigger
# (event, mark, range_ft, once) plus ``watcher`` and the existing effect list.
_ON_EVENT_LIMITS = {"once_per_turn": "turn", "once_per_round": "round", "once_per_scene": "scene", "fight": "scene",
                    # No rest happens inside a fight, so once per rest is once per fight here.
                    "once_per_short_rest": "scene", "once_per_long_rest": "scene",
                    "once_per_turn_per_target": "turn", "once_per_turn_per_weapon": "turn", "once_per_use": "use"}


def _on_event_rows(effects: list[Any]) -> list[dict[str, Any]]:
    """Every ``on_event`` declaration in ``effects`` (nested on_hit/on_miss/on_fail/on_success branches included),
    normalized once."""
    rows: list[dict[str, Any]] = []
    for effect in _walk_effects(effects):
        if effect.get("type") != "on_event":
            continue
        row = {key: copy.deepcopy(value) for key, value in effect.items() if key != "type"}
        limit = str(row.pop("limit", "") or "")
        once = _ON_EVENT_LIMITS.get(limit)
        if once is not None:
            row["once"] = once
        if limit == "once_per_turn_per_target":
            row["each_target"] = True
        if limit == "once_per_turn_per_weapon":
            row["each_weapon"] = True
        rows.append(row)
    return rows


def _number(value: Any, *, pb: int, key_mod: int) -> int:
    if value == "pb":
        return pb
    if value == "key_mod":
        return key_mod
    if str(value).startswith("pb+"):
        return pb + int(value[3:])
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


# ---------------------------------------------------------------- compile time
def _dice(text: Any) -> tuple[int, int]:
    parts = str(text or "").lower().split("d")
    if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
        return int(parts[0]), int(parts[1])
    return 0, 0


def attacks_for_cl(table: dict[str, Any], cl: int) -> int:
    attacks = 1
    for level, count in sorted((int(level), int(count)) for level, count in (table or {}).items()):
        if level <= cl:
            attacks = count
    return attacks


def _block_number(spec: dict[str, Any], field: str, default: Any, record: dict[str, Any] | None, *, pb: int, key_mod: int) -> int | None:
    """A block's number: an integer, "pb", "key_mod", or "typed" -- read from the feature's typed record (combat/typed_numbers.py,
    Qi Armor: an owner edit of the printed number reaches the table without a second copy here). None when a
    "typed" number is not stated once in the record: the block is then left out and the feature compiles from its record."""
    value = spec.get(field, default)
    if value == "typed":
        from .typed_numbers import typed_number

        return typed_number(record, field, resource=str(spec.get("resource") or ""))
    return _number(value, pb=pb, key_mod=key_mod)


def block_specs(record: Any, primary: Any) -> Any:
    """One ability's feature blocks: those it brings itself (an item part bound to its item), else the rules file's row and its "also"."""
    if record and "blocks" in record:
        return record["blocks"]
    return (primary, *(primary.get("also") or ())) if isinstance(primary, dict) else ()


def compile_blocks(mechanic_ids: list[str], *, pb: int, key_mod: int, saves: dict[str, int], resource_ids: dict[str, str], cl: int = 1,
                   armor: str | None = None, shield: bool = False, mechanics: dict[str, dict[str, Any]] | None = None,
                   build_choices: dict[str, Any] | None = None,
                   numbers_by_source: dict[str, dict[str, Any]] | None = None,
                   character_numbers: dict[str, Any] | None = None) -> dict[str, Any]:
    """Resolve the character's features into reaction and passive rows for the bundle.

    ``armor`` is the worn body armour's category ("light", "medium", "heavy"), None when unarmoured. ``mechanics`` is the typed
    authority's records ("typed" block numbers read them); None reads the built authority file.
    Optional ``numbers_by_source`` overrides CL/PB/key modifier for each feature,
    including compile_block plug-ins; unlisted sources keep the character defaults.
    ``character_numbers`` is the character's sealed number set (Save DC, technique attack
    bonus, key and Constitution modifiers): a passive row that runs effects later (on_event)
    carries them, exactly as the compiled action rows do.
    ``build_choices`` is the sheet's recorded build picks in the grant shape
    (path_and_subpath.feature_build_choices): a ``choose_one`` save_rescue row reads its own feature's pick and
    those of its ``pick_sources``, and a feature listed in the row's ``complete_with`` covers every printed ability."""
    features = rules().get("features") or {}
    if mechanics is None and any(isinstance(spec, dict) and "typed" in spec.values() for spec in map(features.get, mechanic_ids)):
        from .typed_numbers import authority_mechanics

        mechanics = authority_mechanics()
    mechanics = mechanics or {}
    reactions: list[dict[str, Any]] = []
    passives: list[dict[str, Any]] = []
    automated: list[str] = []
    defended: list[str] = []
    default_pb, default_key_mod, default_cl = pb, key_mod, cl
    expanded = [(mechanic_id, spec) for mechanic_id in dict.fromkeys(mechanic_ids)
                for spec in block_specs(mechanics.get(mechanic_id), features.get(mechanic_id)) if isinstance(spec, dict)]
    for mechanic_id, spec in expanded:
        source_numbers = (numbers_by_source or {}).get(mechanic_id, {})
        pb = int(source_numbers.get("pb", default_pb))
        key_mod = int(source_numbers.get("key_mod", default_key_mod))
        cl = int(source_numbers.get("cl", default_cl))
        if cl < int(spec.get("min_cl") or 0):
            continue
        block = spec.get("block")
        resource = str(spec.get("resource") or "")
        resource = resource if resource.startswith("resource:") else resource_ids.get(resource, "")
        row = {"feature_id": mechanic_id, "block": block, "resource_id": resource}
        # General feature-block opt-in: paid choices without a Reaction can use
        # the existing Auto / Ask me plan. Absent metadata preserves saved rows.
        if spec.get("optional"):
            row["optional"] = True
        if spec.get("source_below_cl"):  # Immortal Spirit: only a lower-CL source is refused
            row["below_cl"] = cl
        record = mechanics.get(mechanic_id)
        if record and record.get("picked"):  # what the character chose for this ability (factory_compiler.with_picks)
            from character_creation.feature_choices import fill

            chosen = fill([spec], record["picked"])
            if not chosen:
                continue  # what another choice would have given
            spec = chosen[0]
        if block == "damage_soak":
            row.update(max_spend=_number(spec.get("max_spend", "pb"), pb=pb, key_mod=key_mod), die=int(spec.get("die") or 10),
                       minimum_damage=int(spec.get("minimum_damage") or 1))
            reactions.append(row)
        elif block == "hit_ac":
            cheaper = spec.get("cost_from_cl")  # Qi Armor: "At CL10, Qi Armor costs 1 Qi"
            cost = int(cheaper[1]) if cheaper and cl >= int(cheaper[0]) else _block_number(spec, "cost", 1, record, pb=pb, key_mod=key_mod)
            ac = _block_number(spec, "ac", 2, record, pb=pb, key_mod=key_mod)
            if cost is None or ac is None:
                continue  # a "typed" number the record does not state
            row.update(cost=cost, ac=ac, ranged_only=bool(spec.get("ranged_only")))
            reactions.append(row)
        elif block == "save_rescue":
            if spec.get("reuse_concentration"):
                row["reuse_concentration"] = True
            if spec.get("success"):
                row.update(success=True, once=spec["once"])
            if spec.get("assist_ft"):
                row.update(assist_ft=spec["assist_ft"], once="round", borrow_die=spec.get("borrow_die"), seated=record.get("seated"), spare=spec.get("spare"))
                if record.get("assist_die"):
                    row.update(assist_die=record["assist_die"], assist_success=record["assist_success"])
            abilities = [str(value).upper() for value in spec.get("abilities") or []]
            choose_one = bool(spec.get("choose_one")) and len(abilities) > 1
            if choose_one:
                # The printed "Choose one Defensive Discipline" is a build choice recorded on the sheet
                # (rules/feature_build_choices.json; the grant "defensive_discipline" holds the save code). The
                # recorded picks of this feature and of its pick_sources (later Disciplines) cover their saves. A
                # character with no recorded pick (built before the choice existed) keeps the weakest listed save,
                # while the sheet offers the missing build pick.
                row["choose_one"] = True
                row["choices"] = list(abilities)
                picked = [str(((build_choices or {}).get(source) or {}).get("defensive_discipline") or "").upper()
                          for source in [mechanic_id, *(spec.get("pick_sources") or [])]]
                picked = [code for code in dict.fromkeys(picked) if code in abilities]
                # complete_with (feature_blocks.json): the owned feature that grants every listed ability at once, e.g.
                # the printed "At CL20, learn all three". The rule stays in the data, not in an id spelled out here.
                complete = any(source in mechanic_ids for source in spec.get("complete_with") or [])
                abilities = list(abilities) if complete else (picked or [min(abilities, key=lambda ability: (saves.get(ability, 0), ability))])
            cost = _block_number(spec, "cost", 1, record, pb=pb, key_mod=key_mod)
            if cost is None:
                continue  # a "typed" number the record does not state
            row.update(abilities=abilities, cost=cost, unless_proficient=bool(spec.get("unless_proficient")),
                       bonus=_number(spec.get("bonus", "pb"), pb=pb, key_mod=key_mod), reaction=bool(spec.get("reaction", True)),
                       sources=list(spec.get("sources") or []))  # only these saves (Nascent Soul: Concentration)
            spare = spec.get("spare_if_owned")  # Soul Armor: a save this rescue turns into a success deals no Psychic damage
            if isinstance(spare, dict) and spare.get("feature") in mechanic_ids:
                row["spare_damage"] = [str(kind).lower() for kind in spare.get("damage_types") or []]
                row["spared"] = list(spare.get("then") or [])
            if (record or {}).get("shared"):  # One Will Under One Sky: allies it covers ("where"), a free use each round, and what follows for an ally
                row["shared"] = record["shared"]
            reactions.append(row)
        elif block == "damage_reduction":
            cost = _block_number(spec, "cost", 0, record, pb=pb, key_mod=key_mod)
            if cost is None:
                continue  # a "typed" number the record does not state
            from factory_authoring.typed_mechanics import dice_for_cl

            dice = dice_for_cl(spec["dice_by_cl"], cl)
            row.update(dice="{count}d{sides}".format(**dice), bonus=_number(spec.get("bonus", 0), pb=pb, key_mod=key_mod),
                       cost=cost, minimum_damage=int(spec.get("minimum_damage") or 1),
                       trigger=str(spec.get("trigger") or "melee_weapon_hit"))
            move = spec.get("zero_damage_move")
            if move is not None:
                if (not isinstance(move, dict) or set(move) != {"distance_ft", "no_oa_from"} or type(move["distance_ft"]) is not int
                        or move["distance_ft"] <= 0 or move["distance_ft"] % 5 or move["no_oa_from"] != "attacker"):
                    raise ValueError(f"{row['feature_id']}: zero_damage_move needs distance_ft (a positive multiple of 5) and no_oa_from 'attacker'")
                row["zero_damage_move"] = {**move, "name": str((record or {}).get("name") or mechanic_id)}
            reactions.append(row)
        elif block in {"natural_weapon", "technique_potency", "magical_strikes"}:
            passives.append({**row, **{key: value for key, value in spec.items() if key not in {"block", "resource"}},
                             "bonus_value": _number(spec.get("bonus", 0), pb=pb, key_mod=key_mod)})
        elif block == "extra_attack":
            passives.append({**row, "attacks": attacks_for_cl(spec.get("attacks_by_cl") or {}, cl)})
        elif block == "breath_multiplier":
            passives.append({**row, "multiplier": int(spec["multiplier"])})
        elif block == "resistance":
            passives.append({**row, "damage_types": [str(kind).upper() for kind in spec.get("damage_types") or []],
                             "mundane_only": bool(spec.get("mundane_only"))})
        elif block == "defense":
            # Always-on damage defences.
            # Only the defence is automated: the feature's other parts (a trigger, a resource) still compile.
            for entry in spec.get("defenses") or []:
                needs = set(entry.get("requires") or [])
                if cl < int(entry.get("min_cl") or 0):
                    continue
                if ("unarmored" in needs and armor) or ("no_heavy_armor" in needs and armor == "heavy"):
                    continue  # "while benefiting from Unarmored Defense" / "not wearing Heavy armor"
                if ("armored" in needs and not armor) or ("armored_or_shielded" in needs and not (armor or shield)) or ("medium_or_heavy_armor" in needs and armor not in ("medium", "heavy")) \
                        or ("no_shield" in needs and shield):
                    continue  # "while wearing armor", "medium or heavy armor", "not wielding a Shield"
                passives.append({**row, "kind": str(entry.get("kind") or "resistance"),
                                 "damage_types": [str(kind).upper() for kind in entry.get("damage_types") or []],
                                 "amount": _number(entry.get("amount", 0), pb=pb, key_mod=key_mod),
                                 "mundane_only": bool(entry.get("mundane_only")), "attacks_only": bool(entry.get("attacks_only")), "where": entry.get("where"),
                                 **({"bypass_materials": list(entry["bypass_materials"])} if entry.get("bypass_materials") else {}),
                                 "martial_focus": "martial_focus" in needs,
                                 # A dynamic, runtime "while <condition>" gate (Berserk: "while
                                 # Adrenaline is active"), unlike the compile-time armor/shield requires above --
                                 # the condition can come and go within one fight, checked in _defense_applies.
                                 "requires_condition": entry.get("requires_condition"),
                                 "requires_self": entry.get("requires_self"),
                                 "immunity_as_resistance": entry.get("immunity_as_resistance"),
                                 "innate_only": entry.get("innate_only"),  # true: every innate defense; "resistance": Resistances only
                                 "split_type": str(entry["split_type"]).upper() if entry.get("split_type") else None,
                                 "immune_below_cl": cl if entry.get("immune_below_source_cl") else 0,
                                 "attack_kinds": list(entry.get("attack_kinds") or []), "melee_only": bool(entry.get("melee_only")),
                                 "once_per_round": bool(entry.get("once_per_round")), "beside_resistance": bool(entry.get("beside_resistance")),
                                 "floor": int(entry.get("floor") or 0),  # "cannot reduce damage below 1"
                                 # An alternate Armor Class calculation -- a feature that prints "your Armor Class
                                 # equals 10 + your Dexterity modifier + ...", which replaces a calculation instead of
                                 # adding to it -- carries the constant it starts from and the
                                 # ability modifier it reads. combat/armour.alternate_ac_calculations resolves those into
                                 # whole numbers; no defense row ever adds one to a bonus.
                                 "ac_base": _number(entry.get("base", 0), pb=pb, key_mod=key_mod),
                                 "ac_ability": str(entry.get("ability") or "DEX").upper()[:3],
                                 "abilities": [str(value).upper()[:3] for value in entry.get("abilities") or []],
                                 "against": [str(value).lower() for value in entry.get("against") or []]})
            defended.append(mechanic_id)
            continue
        elif block == "on_hit_damage":
            passives.append({**row, "dice": str(spec.get("dice") or ""), "bonus_value": _number(spec.get("bonus", 0), pb=pb, key_mod=key_mod),
                             "damage_type": str(spec.get("damage_type") or "UNTYPED").upper(),
                             "damage_types": [str(kind).upper() for kind in spec.get("damage_types") or []],
                             "requires_self": spec.get("requires_self"),
                             "owner_chooses_type": bool(spec.get("owner_chooses_type")),
                             "once_per_turn": bool(spec.get("once_per_turn", True)),
                             "attack_kinds": list(spec.get("attack_kinds") or ["weapon", "unarmed"])})
        elif block == "generate":
            # A Foundation's or Subpath's pool: combat/pressure.py reads the row.
            if resource or spec["resource"] != "foundation":
                from non_aspect_authority.foundation_mechanics import verified_foundation_records

                # The techniques it draws on: the Foundation's printed Legal Aspects, unless the row names others.
                printed = verified_foundation_records().get(mechanic_id.split(".")[1]) or {}
                scope = {"aspects": printed.get("affinity_aspect_ids") or [], **(spec.get("scope") or {})}
                own = resource or "resource:named." + re.sub(r"[^a-z0-9]+", "_", spec["resource"].lower())
                passives.append({**row, "resource_id": own, "per": "round", "refresh": False,
                                 "expires": "end_of_next_turn" if resource else None,
                                 **{key: value for key, value in spec.items() if key not in ("block", "resource")}, "scope": scope,
                                 "max": 0 if spec.get("max") == "all" else _number(spec.get("max", 1), pb=pb, key_mod=key_mod),  # "all": as much as the pool holds
                                 "on": [{**line, "least": _number(line["least"], pb=pb, key_mod=key_mod)} if "least" in line else line
                                        for line in spec["on"]]})
        elif block == "save_bonus":
            passives.append({**row, "abilities": list(spec.get("abilities") or []), "against": list(spec.get("against") or []),
                             "bonus": _number(spec.get("bonus", "pb"), pb=pb, key_mod=key_mod)})
        elif block == "unmaking":
            passives.append({**row, "kind": spec.get("kind")})  # combat/unmaking.py (Execution Through the Fault, Crack the Name)
        elif block == "granted_action":
            passives.append({**row, "action": spec.get("action") or {}})  # combat/factory_compiler.py builds it
        elif block == "d20_rewrite":
            from .d20_rewrite import compile_rows

            passives.extend(compile_rows(spec, row, {**(character_numbers or {}), **source_numbers, "pb": pb, "half_pb": pb // 2, "key_mod": key_mod, "cl": cl},
                                         record or {}))
        elif block == "held_harm":
            passives.append({**row, **spec, "cl": cl, "pb": pb})  # combat/deferred_damage.py
        elif block in ("follow_up_attack", "paired_strike", "pair_weapons", "magical_attacks", "soak_for_ally"):
            passives.append({**row, **spec})  # one more attack, or another use of the Paired Strike (combat/factory_compiler.py)
        elif block == "weapon_method":
            passives.append({**row, "grants": spec["grants"]})  # Weapon Methods any weapon may use (combat/factory_compiler.py)
        elif block == "weapon_training":
            passives.append({**row, **spec, "cl": cl})  # better dice or hits with a kind of weapon (combat/factory_compiler.py _trained)
        elif block == "initiative":
            # Advantage on Initiative, or a "bonus" to it for the owner or for as many "allies", which may take the owner's
            # Reaction ("reaction"), an ally within "ally_within_ft", or a resource in hand ("holding") (combat/gate2_engine.py)
            passives.append({**row, "where": spec.get("where"), "reaction": spec.get("reaction"), "holding": spec.get("holding"),
                             **{key: _number(spec[key], pb=pb, key_mod=key_mod) for key in ("bonus", "allies", "ally_within_ft") if key in spec}})
        elif block == "trap_rules":
            passives.append({**row, **spec})  # combat/traps.py
        elif block == "condition_immunity":
            passives.append({**row, "while": spec.get("while"), "conditions": [str(name).lower() for name in spec["conditions"]],
                             **{key: spec.get(key) for key in ("self", "where", "with", "near_ft") if key == "self" or key in spec}})
        elif block == "opening":
            passives.append({**row, **({"instead": spec["instead"]} if spec.get("instead") else {})})  # Iron Fist's Opening and Open the Gate (combat/typed_executor.py open_guard)
        elif block == "made_weapon":
            passives.append({**row, **spec})  # a weapon an ability shapes (combat/factory_compiler.py)
        elif block == "motion":
            # Movement passives: combat/motion.py reads them.
            passives.extend({**row, "block": "motion", **{key: value for key, value in rule.items() if key != "block"}}
                            for rule in spec.get("rules") or [] if isinstance(rule, dict) and rule.get("kind"))
        elif block != "already_applied":
            from .attack_modes import compile_removal
            from .critical_attacks import _compile as critical_block
            from .terrain_materials import aura_block
            from .mark_limits import _compile_block as mark_caps_block
            from .life_state import _block as life_state_block
            from .mounts import compile_mount_block
            from .objects import _compile_block as object_block
            from .forced_movement_rules import _compile as push_lengthening_block

            # ``record`` is this feature's own typed record, from the same authority the caller supplied
            # (combat/factory_compiler.py compile_character's ``typed_authority``), so an injected or revised
            # authority compiles its own numbers instead of today's file on disk. Each engine block compiler
            # answers None for a block it does not own.
            numbers = {"pb": pb, "key_mod": key_mod, "cl": cl, "armor": armor, "shield": shield, "record": record}
            made = [rows for rows in (
                compile_removal(block, spec, row, numbers),
                critical_block(block, spec, row, numbers),
                aura_block(block, spec, row, numbers),
                mark_caps_block(block, spec, row, numbers),
                life_state_block(block, spec, row, numbers),
                compile_mount_block(block, spec, row, numbers),
                object_block(block, spec, row, numbers),
                push_lengthening_block(block, spec, row, numbers),
                _compile(block, spec, row, numbers),
                _vessel_compile(block, spec, row, numbers)) if rows]
            if not made:
                continue
            passives.extend(entry for rows in made for entry in rows)  # an engine block compiler's own rows
            if any(entry.get("keeps_compiling") for rows in made for entry in rows):
                continue
        # An Action, Bonus Action or Reaction keeps its own button beside its rows. A Reaction that a row takes ("reaction" in its
        # rules) is that row, and so is a passive; "keeps_compiling" says where a record differs.
        economy = ((record or {}).get("activation") or {}).get("economy")
        taken = economy == "reaction" and any(rule.get("reaction") for rule in spec.get("rules") or [] if isinstance(rule, dict))
        if spec.get("keeps_compiling", economy in ("action", "bonus_action", "reaction") and not taken):
            continue
        automated.append(mechanic_id)
    # One rider type for every non-Reaction "when X happens" rule. It is
    # compiled from the mechanic's own typed effects for every owned mechanic, whether or not a feature
    # block names it, so the seam is inert until a record carries an ``on_event`` row.
    # A hit modifier may also name ``also_on_event_cause`` (a fragment of a hit's source id): the same
    # modifier rows then answer hits from that differently-named strike -- a reaction that makes an
    # Unarmed Strike under its own name, such as Counter Palm, whose hit is not the Unarmed Strike
    # action the modifier attaches to. The passive reuses the modifier's one set of rows (an
    # ``if_marked`` wrapper becomes the declaration's mark gate); no second copy lives in the data.
    for mechanic_id in dict.fromkeys(mechanic_ids):
        record = mechanics.get(mechanic_id) or {}
        declarations = _on_event_rows(record.get("effects") or [])
        modifier = record.get("modifier") or {}
        cause = str(modifier.get("also_on_event_cause") or "")
        if cause and str(modifier.get("when") or "hit") == "hit":
            # An explicit declaration for the same cause+mark already in effects keeps its rows; the
            # derived one would register the same purpose twice.
            declared = {(str(row.get("event")), str(row.get("cause") or "").lower(), str(row.get("mark") or ""))
                        for row in declarations}
            plain: list[dict[str, Any]] = []
            for effect in modifier.get("effects") or []:
                if not isinstance(effect, dict):
                    continue
                if effect.get("type") == "if_marked":
                    if effect.get("applies_to") == "self":
                        continue  # a self-mark check reads the striker, not the hit's subject; the declaration gate cannot say that
                    from .typed_executor import _mark_names
                    for name in _mark_names(effect):  # one declaration per named mark ("bearing X or Y" is either row firing)
                        if ("hit", cause.lower(), name) not in declared:
                            row: dict[str, Any] = {"event": "hit", "watcher": "self", "mark": name,
                                                   "cause": cause, "effects": copy.deepcopy(effect.get("effects") or [])}
                            if effect.get("once"):
                                row["once"] = effect["once"]
                            declarations.append(row)
                else:
                    plain.append(copy.deepcopy(effect))
            if plain and ("hit", cause.lower(), "") not in declared:
                declarations.append({"event": "hit", "watcher": "self", "cause": cause, "effects": plain})
        if not declarations:
            continue
        source_numbers = {**(character_numbers or {}), **(numbers_by_source or {}).get(mechanic_id, {})}
        row_numbers = {**source_numbers,
                       "pb": int(source_numbers.get("pb", default_pb)),
                       "cl": int(source_numbers.get("cl", default_cl))}
        for declaration in declarations:
            passives.append({"feature_id": mechanic_id, "block": "on_event", "kind": "on_event",
                             "name": str(record.get("name") or mechanic_id), "free": True,
                             "numbers": dict(row_numbers),
                             **({"optional": True} if declaration.get("costs") else {}),  # paid: the player's plan decides
                             **{name: value for name, value in declaration.items() if name != "priority"},
                             **({"place": declaration["priority"]} if "priority" in declaration else {})})  # its rule's own, not the plan's rank
    return {"reactions": reactions, "passives": passives, "automated": automated, "defended": defended}


# ---------------------------------------------------------------- engine hooks


def _rows(engine: Any, actor_id: str, block: str) -> list[dict[str, Any]]:
    from .borrowed_abilities import loan_rows
    from .souls import soul
    if actor_id in engine.state.actors and soul(engine.state.actors[actor_id]):
        return []
    rows = [*(getattr(engine, "typed_reaction_rows", {}) or {}).get(actor_id, []), *(getattr(engine, "typed_passive_rows", {}) or {}).get(actor_id, [])]
    if actor_id in engine.state.actors:
        rows.extend(loan_rows(engine, engine.state.actors[actor_id]))
    # The character's reaction plan (combat/reaction_plan.py): a
    # reaction set to off never fires, and ranked ones are tried most important first (a stable sort, so
    # Auto -- no ranks -- keeps the compiled order).
    who = engine.state.actors.get(actor_id)
    sealed = who is not None and any("system_sealed_" in c.condition_id for c in who.conditions.values())
    rows = sorted((row for row in rows if row.get("block") == block and not row.get("held_back")
                   and not (sealed and is_sealed(who, str(row.get("feature_id") or "")))),
                  key=lambda row: (row.get("priority", 0), row.get("place", 0)))
    if closed := chosen_system.barred(engine.state.actors[actor_id]) if actor_id in engine.state.actors else ():
        rows = [row for row in rows if not chosen_system.closes(closed, str(row.get("feature_id") or ""))]

    # A manual (Ask me) reactor sees each compiled mode as its own row; an error unwinds, None keeps the rows.
    expanded = manual_modes(engine, actor_id, block, rows)
    return rows if expanded is None else expanded

# The attack sequence: declared (0) -> hit (1) -> damage (2).
_STAGE = {"attacked": 0, "hit": 1, "damaged": 2, "hit_ac": 1, "damage_reduction": 2, "damage_soak": 2}


def _stage(row: dict[str, Any]) -> int | None:
    return _STAGE.get(str(row.get("kind") if row.get("block") == "generic" else row.get("block")))


def _answer_ready(engine: Any, target: Any, attacker: Any | None, row: dict[str, Any], stage: int, info: dict[str, Any]) -> bool:
    """Whether ``row`` could still answer the attack now under way, at this moment or a later one; at
    this same moment it is checked exactly (would it turn this hit into a miss, is the damage above its
    minimum), since there it has either fired already or will be tried next."""
    at = _stage(row)
    if at is None or at < stage or not _can_react(engine, target, row) or _held_for_mark(engine, target, attacker, row):
        return False
    ranged, block = info.get("ranged"), row.get("block")
    if block == "hit_ac":
        if (row.get("ranged_only") and ranged is False) or not _holds(engine, target, row["resource_id"], row["cost"]):
            return False
        return not (at == stage and "total" in info and (info.get("natural", 0) >= int(info.get("critical_threshold", 20)) or info["total"] >= info["effective_ac"] + row["ac"]))
    if block in ("damage_reduction", "damage_soak"):
        if not _holds(engine, target, row["resource_id"], row["cost"] if block == "damage_reduction" else 1):
            return False
        if block == "damage_reduction" and row["trigger"] == "melee_weapon_hit" and ranged is True:
            return False
        return not (at == stage and "pending" in info and info["pending"] < row["minimum_damage"])
    if block != "generic" or not _can_trigger(engine, target, row) or not _generic_affordable(engine, target, row):
        return False
    # The same critical rule the offer path uses: a
    # row that cannot act against a natural 20 -- AC only, or AC plus a rider that waits for the miss --
    # is not "ready", so it must not make a lower-ranked reaction that CAN act (Parry) wait for it.
    if _skipped_by_critical(info.get("natural"), row, int(info.get("critical_threshold", 20))):
        return False
    if ranged is not None and not _generic_kind_ok(row, ranged=ranged, melee=not ranged):
        return False
    if not _generic_in_range(engine, target, attacker, row, subject=target, source=attacker) or not _subject_ok(engine, target, attacker, row):
        return False
    return not (at == stage == 2 and not _damage_ok(engine, target, row, attacker, target))


def _damage_rank(row: dict[str, Any], *, mortal: bool) -> tuple[bool, bool]:
    """How good an answer to damage it is: an item is kept for the blow that would fell its owner."""
    item = row.get("resource_id", "").startswith("resource:item.") or any(
        pool.startswith("resource:item.") and amount for pool, amount in _listed_costs(row))
    immunity = any(isinstance(e, dict) and e.get("type") == "immunity" for e in row.get("effects") or [])
    survival = mortal and any(e.get("type") == "hold_at_1hp" for e in row.get("effects") or [])
    return mortal or not item, immunity or survival


def _outranked(engine: Any, target: Any, attacker: Any | None, row: dict[str, Any], stage: int, info: dict[str, Any]) -> bool:
    """The owner's order of importance: a ranked reaction waits while a more important one can still answer
    the same attack (e.g. Cloud-Sleeve Guard, ranked under Stamina Guard, is not spent before the roll while
    Stamina Guard is ready for the damage). With no order of its own (Auto), an item waits for an answer that comes
    back by itself, unless the blow would fell its owner; then the one that stops all the damage comes first."""
    if row.get("free") or _asking(engine, target, row):
        return False
    rows = (getattr(engine, "typed_reaction_rows", {}) or {}).get(target.entity_id, [])
    if "priority" not in row:
        if stage != 2:
            return False
        mortal = info["pending"] >= target.current_hp
        rank = _damage_rank(row, mortal=mortal)
        return any(_stage(other) == stage and not other.get("held_back") and _damage_rank(other, mortal=mortal) > rank
                   and _answer_ready(engine, target, attacker, other, stage, info) for other in rows)
    return any(other is not row and not other.get("held_back") and not other.get("free") and other.get("priority", 10**6) < row["priority"]
               and _answer_ready(engine, target, attacker, other, stage, info) for other in rows)


def _damage_answer_ready(engine: Any, target: Any, attacker: Any | None) -> bool:
    """Auto: a damage soak or reduction this character could still
    use on the coming damage (Stamina Guard, a "when you take damage" reduction). An earlier reaction that
    cannot see the roll (Cloud-Sleeve Guard's -1d6 when the attack is declared) or only answers the hit
    (Spines Answer Violence) waits for it, instead of spending the Reaction first."""
    if not _can_react(engine, target):
        return False
    if any(_holds(engine, target, row["resource_id"], row["cost"]) and not _held_for_mark(engine, target, attacker, row)
           for row in _rows(engine, target.entity_id, "damage_reduction")):
        return True
    if any(_holds(engine, target, row["resource_id"], 1) and not _held_for_mark(engine, target, attacker, row)
           for row in _rows(engine, target.entity_id, "damage_soak")):
        return True
    # The full gate (a held resource, a once-per limit, a required mark), not only cost and range: Auto waited for a
    # guard that could never fire and lost both reactions.
    return any(not row.get("free") and _can_trigger(engine, target, row) and _generic_affordable(engine, target, row)
               and _generic_in_range(engine, target, attacker, row, subject=target, source=attacker) and _subject_ok(engine, target, attacker, row)
               and any(isinstance(e, dict) and e.get("type") in ("damage_modifier", "half_damage") for e in row.get("effects") or [])
               for row in _generic_rows(engine, target.entity_id, "damaged"))


def declaration_priority_ok(engine: Any, target: Any, attacker: Any, row: dict[str, Any], *, ranged: bool) -> bool:
    """Shared pre-consent priority gate for typed and extension native declarations.

    My order reserves the Reaction for any higher-ranked available answer to
    this attack. Auto reserves it for an available damage guard; Ask me and
    free triggers retain their existing choice/economy policy. Consumers are
    on_attacked and flowing_river.native_response_declared. No payment occurs.
    """
    if "priority" in row:
        return not _outranked(engine, target, attacker, row, 0, {"ranged": ranged})
    return bool(row.get("free") or _asking(engine, target, row)
                or not _damage_answer_ready(engine, target, attacker))


def _typed(engine: Any, source_definition_id: str | None) -> dict[str, Any]:
    """The source action's typed packet, or its declared native-wield provenance.

    A legacy native stat block has no typed packet. When its action names the
    physical weapon it delivers, that one declaration is the packet's weapon
    provenance, read by the same identity, material and magical queries as a
    typed weapon. Nothing else is inferred: a native attack never borrows the
    bearer's held gear.
    """
    catalog = getattr(engine, "action_catalog", {}) or {}
    action = catalog.get(source_definition_id or "")
    if action is None:
        return {}
    typed = (action.parameters or {}).get("typed") or {}
    delivered = (action.parameters or {}).get("delivered_by")
    return typed or ({"delivered_by": delivered} if delivered else {})


def melee_weapon_source(engine: Any, source_definition_id: str | None) -> bool:
    """A Factory weapon or unarmed attack made in melee (not thrown)."""
    typed = _typed(engine, source_definition_id)
    kinds = {effect.get("attack_kind") for effect in typed.get("effects") or [] if effect.get("type") == "attack"}
    return bool(kinds & {"weapon", "unarmed"}) and not typed.get("range_ft")


# ---------------------------------------------------------------- opportunity attacks
# The compiler gives every Factory fighter an "Opportunity Attack" reaction row (block "opportunity") that names a
# catalog-only action: one attack with its best melee weapon. It shows in the Reactions panel like any other.
def _opportunity_row(engine: Any, actor: Any) -> dict[str, Any] | None:
    return next(iter(_rows(engine, actor.entity_id, "opportunity")), None)


def _opportunity_action(engine: Any, actor: Any, row: dict[str, Any]) -> Any | None:
    """The attack an Opportunity Attack is made with now: the compiled one (the fighter's best melee weapon), or, while
    that weapon is stowed, lost or has no hands free, the strongest melee attack it can make. None without any."""
    from .carry import weapon_allowed
    from .weapon_delivery import triggered_melee_weapon, weapon_disabled, weapon_identity

    bound = engine.action_catalog[row["action_id"]]
    weapon = weapon_identity(engine, bound.source_definition_id, bound.parameters.get("typed") or {}, bound.parameters,
                             owner_id=actor.entity_id)
    from .typed_executor import condition_rule_instances

    barred = {c.data["weapon"] for c, rule in condition_rule_instances(actor) if rule.get("no_opportunity_attacks") and c.data.get("weapon")}
    if weapon not in barred and not weapon_disabled(actor, weapon) and weapon_allowed(engine, actor, bound) is not False:
        return bound
    spare = triggered_melee_weapon(engine, actor, exclude=barred)
    if spare is None:
        return None
    typed = {**spare.parameters["typed"], "opportunity_of": spare.source_definition_id}
    typed["effects"] = [{**typed["effects"][0], "count": 1}, *typed["effects"][1:]]
    typed.pop("opens", None)
    return bound.model_copy(update={"range_ft": int(spare.range_ft or 5), "parameters": {**spare.parameters, "typed": typed}})


def _opportunity_profile(engine: Any, actor: Any, row: dict[str, Any]) -> tuple[Any, int]:
    """The attack made now and its reach, without changing saved rows or the catalog; (None, 0) without a melee attack."""
    return shared_query(engine, ("opportunity_profile", id(actor), row["action_id"]),
                        lambda: _opportunity_profile_now(engine, actor, row), refs=(actor,))


@pure
def _opportunity_profile_now(engine: Any, actor: Any, row: dict[str, Any]) -> tuple[Any, int]:
    from .attack_reach import opportunity

    action = _opportunity_action(engine, actor, row)
    if action is None:
        return None, 0
    if row.get("made"):  # a weapon a technique made is in the fighter's hands now
        from .weapon_delivery import available_weapons

        held = available_weapons(engine, actor)
        made = next((held[key] for key in row["made"] if key in held), None)
        if made is not None:
            typed = {**made.parameters["typed"], "effects": [{**made.parameters["typed"]["effects"][0], "count": 1}], "opportunity_of": made.source_definition_id}
            action = action.model_copy(update={"range_ft": made.range_ft, "parameters": {**action.parameters, "typed": typed}})
    action = opportunity(engine, actor, action) or action  # a condition-bound reach bonus for the opportunity attack
    reach = int(action.range_ft or 5)
    # Legacy profile hooks express melee reach in range_ft. Native attack
    # validation reads reach_ft; keep the transient profile consistent without
    # rewriting the saved action or adding a condition-bound bonus twice.
    return action.model_copy(update={"reach_ft": reach}), reach


def physical_melee_reach(engine: Any, actor: Any) -> int | None:
    """Melee profile reach, independent of spent/disabled Reactions or reaction plans.

    Geometry consumers reuse the attack the creature can make now, pure
    opportunity profile hooks, and current condition-bound attack-reach
    bonuses without asking whether an opportunity attack can fire. None means
    there is no melee profile.
    """
    rows = (getattr(engine, "typed_reaction_rows", {}) or {}).get(actor.entity_id, [])
    row = next((r for r in rows if r.get("block") == "opportunity"), None)
    if row is None or row.get("action_id") not in (getattr(engine, "action_catalog", {}) or {}):
        return None
    action, base = _opportunity_profile(engine, actor, row)
    from .attack_reach import maximum
    return None if action is None else maximum(engine, actor, action, base=base, opportunity=True)


def opportunity_reaction_row(engine: Any, actor: Any) -> dict[str, Any]:
    """Native OA waiver context; preserve the compiled weapon action and feature."""
    row = _opportunity_row(engine, actor) if actor.entity_id in getattr(engine, "typed_actor_ids", set()) else None
    return {**(row or {"feature_id": "reaction:core.opportunity_attack", "name": "Opportunity Attack", "block": "opportunity"}),
            "reaction_kind": "opportunity_attack"}


def opportunity_reach(engine: Any, actor: Any) -> int | None:
    """How far this fighter threatens, or None when it will not make opportunity attacks (off in its plan, or it
    cannot take reactions)."""
    row = _opportunity_row(engine, actor)
    if row is None or not _can_react(engine, actor, opportunity_reaction_row(engine, actor)) or row.get("action_id") not in (getattr(engine, "action_catalog", {}) or {}):
        return None
    from .attack_reach import maximum
    action, base = _opportunity_profile(engine, actor, row)
    return None if action is None else maximum(engine, actor, action, base=base, opportunity=True)


def opportunity_permitted_against(engine: Any, reactor: Any, mover: Any, *, uses_reaction: bool = True) -> bool:
    """Pure OA-specific prohibitions, shared by movement and explicit grants.

    Honors target-specific/global no-OA conditions, Charmed, subject reaction
    denial, the engine's opportunity vetoes and unseen-movement restrictions. Does
    not require leaving reach, inspect Reaction economy/plans, ask for consent,
    or spend. Explicit consumers combine this with
    can_use_reaction and their own reach/target rules, before offering and paying.
    """
    from .dao_image import standing
    if standing(reactor):
        return False
    if any(c.condition_id == "condition:typed.charmed" and c.source_actor_id == mover.entity_id for c in reactor.conditions.values()):
        return False  # Charmed: it will not attack the charmer
    if any(c.condition_id == "condition:typed.no_opportunity_attacks" and (c.data or {}).get("against") in (None, mover.entity_id)
           for c in reactor.conditions.values()):
        return False  # Breath-Checking Strike, Hammer Rebuke ("against you": only that mover)
    from .event_filters import _in_state

    from .typed_executor import condition_rule_instances

    if any(barred is True or barred and _in_state(engine, reactor, mover, barred)
           for barred in (rule.get("no_opportunity_attacks") for c, rule in condition_rule_instances(reactor) if not c.data.get("weapon"))):
        return False  # a state that makes none at all (Astral Projection), or none against creatures in this other state

    if uses_reaction and unmaking.reactions_denied_against(reactor, mover):
        return False  # "cannot take Reactions against you"

    if any(reply is False for reply in (
            charm_opportunity(engine, reactor, mover),
            passage_protection(engine, reactor, mover),
            granted_movement_exempt(engine, reactor, mover),
            destroyed_opportunity(engine, reactor, mover),
            passage_no_opportunity(engine, reactor, mover),
            absence_opportunity(engine, reactor, mover))):
        return False

    return motion.allows_opportunity_attack(engine, reactor, mover)


def wants_opportunity_attack(engine: Any, reactor: Any, mover: Any, *, ask: bool = True, consent_display: dict[str, Any] | None = None, intent: Any = None) -> bool:
    """Reaction plan eligibility; ask=False is strictly observational."""
    row = _opportunity_row(engine, reactor)
    if row is None or not _can_react(engine, reactor, opportunity_reaction_row(engine, reactor)):
        return False
    if not opportunity_permitted_against(engine, reactor, mover):
        return False
    if _asking(engine, reactor, row):
        # Removing the Reaction payment must not remove a manually controlled
        # creature's Ask-me decision. Payment and consent are separate parts of
        # an Opportunity Attack, including attacks granted for free.
        return _consent(engine, row, reactor, "LEAVE_REACH", trigger=consent_display, intent=intent) if ask else True
    if _held_for_mark(engine, reactor, mover, row):
        return False  # the Reaction is kept for a marked creature
    if "priority" not in row:
        return True
    rows = [*(getattr(engine, "typed_reaction_rows", {}) or {}).get(reactor.entity_id, [])]
    return not any(other is not row and not other.get("held_back") and other.get("priority", 99) < row["priority"] for other in rows)


def opportunity_profile(engine: Any, actor: Any) -> tuple[dict[str, Any] | None, Any, int]:
    """Pure public profile for an explicitly granted Opportunity Attack.

    Factory actors return their owned reaction row and compiled attack. ``None`` means the actor has no supported melee profile. Explicit
    consumers still own target legality, consent and Reaction payment.
    """
    row = _opportunity_row(engine, actor)
    if row is None:
        return None, None, 0
    action, reach = _opportunity_profile(engine, actor, row)
    return (row, action, reach) if action is not None else (None, None, 0)


def opportunity_attack(engine: Any, reactor: Any, mover: Any, intent: Any, *, reach_ft: int | None = None,
                       reaction_opened: bool = False, trigger: str = "granted", uses_reaction: bool = True) -> None:
    """Resolve an explicitly granted OA using the fighter's melee profile.

    ``reach_ft`` (general seam) supports an attack the rule
    grants after forced movement took the target out of reach. ``reaction_opened``
    tells this resolver the caller already opened/published the paid Reaction.
    ``trigger`` names why this OA was granted: "movement" for a provoking step,
    "assistance" for a consensual grant, or "granted" by default for other rules.
    An immutable attack-completion notice captures this transient provenance
    before deferred delivery; native source identity alone is not a trigger.
    """
    from .paid_relocation import activation as relocation_activation

    row, profile, _ = opportunity_profile(engine, reactor)
    if row is None:
        return
    source, attack_source = row["action_id"], profile.source_definition_id
    with relocation_activation(engine, reactor, source, independent=False), \
            opportunity_scope(engine, reactor, mover, trigger, attack_source):
        _opportunity_attack_in_scope(engine, reactor, mover, intent, reach_ft=reach_ft,
                                     reaction_opened=reaction_opened, uses_reaction=uses_reaction)


def opportunity_step(engine: Any, reactor: Any, mover: Any, effect: dict[str, Any]) -> tuple[Any, ...] | None:
    """The shortest walk after which the reactor can make the opportunity attack its effect grants (a square alone: it
    stands there already), or None. ``move_ft`` is how far it may walk first: feet or "speed", all such walks until its
    next turn together. ``with`` names properties its weapon must have ("reach")."""
    from .event_filters import weapon_words
    from .typed_executor import movement_distance_ft, reaction_walks

    if mover.turn_flags.get("disengaged") or not opportunity_permitted_against(engine, reactor, mover, uses_reaction=False):
        return None
    reach = physical_melee_reach(engine, reactor)
    if reach is None:
        return None
    if effect.get("with") and not set(effect["with"]) <= weapon_words(
            opportunity_profile(engine, reactor)[1].parameters.get("typed") or {}):
        return None
    if engine._distance_actor_to_actor(reactor, mover) <= reach:
        return (reactor.position,)
    feet = movement_distance_ft(engine, reactor, effect.get("move_ft") or 0, {}) - int(reactor.turn_flags.get(OPPORTUNITY_FEET) or 0)
    if feet < engine._distance_actor_to_actor(reactor, mover) - reach:
        return None
    return next((path for square, path in reaction_walks(engine, reactor, feet).items()
                 if engine._distance_actor_to_actor(reactor, mover, actor_position=square) <= reach), None)


OPPORTUNITY_FEET = "opportunity_walk_ft"


def current_opportunity_attacker(engine: Any) -> Any:
    """The entity id of the creature whose Opportunity Attack the engine is rolling right now, else None.

    The documented seam for a plug-in that asks, while an attack is being rolled, "is this an Opportunity Attack,
    and whose?" It is set only around the reaction attack in opportunity_attack(). After the attack lands, read the
    immutable attack-completion notice (combat/attack_completion.py) instead.
    """
    return getattr(engine, "_typed_oa_attacker", None)


@contextmanager
def opportunity_scope(engine: Any, reactor: Any, target: Any, trigger: str, source: str):
    """Transient nested OA provenance; restores the parent on success or pause.

    Each frame names both participants and the attack source, so a different
    nested scope cannot inherit its trigger. Roll-mode consumers use the public
    opportunity_trigger query; deferred consumers read the completion notice.
    """
    previous = getattr(engine, "_opportunity_attack_provenance", None)
    engine._opportunity_attack_provenance = (reactor.entity_id, target.entity_id, trigger, source)
    try:
        yield
    finally:
        engine._opportunity_attack_provenance = previous


def opportunity_trigger(engine: Any, attacker: Any, target: Any, *, source: str | None = None) -> str | None:
    """Pure accepted-OA query shared by motion and attack-completion consumers.

    Return the explicit producer's trigger only for the scoped participants
    (and source, when supplied). No frame is inert. This neither spends a
    Reaction nor consumes protection; nested scopes restore their parent.
    """
    frame = getattr(engine, "_opportunity_attack_provenance", None)
    if (frame and frame[:2] == (attacker.entity_id, target.entity_id)
            and (source is None or frame[3] == source)):
        return frame[2]
    return None


def _opportunity_attack_in_scope(engine: Any, reactor: Any, mover: Any, intent: Any, *, reach_ft: int | None = None,
                                  reaction_opened: bool = False, uses_reaction: bool = True) -> None:
    row, profile, profiled_reach = opportunity_profile(engine, reactor)
    if row is None:
        return
    from .typed_executor import Context, run_effects
    action, profiled_reach = profile, profiled_reach
    if reach_ft is None and profiled_reach != int(row.get('reach_ft') or 5):
        # Dynamic opportunity-only reach must survive the shared reaction
        # attack check. Ordinary profiles retain their existing effect metadata.
        reach_ft = profiled_reach
    typed = dict(action.parameters.get("typed") or {})
    typed["reaction_attack"] = True
    if reach_ft is not None:
        action = action.model_copy(update={"reach_ft": int(reach_ft)})
        typed = {**typed, "reaction_attack": True,
                 "effects": [{**row, "reach_ft": int(reach_ft)} if isinstance(row, dict) and row.get("type") == "attack" else row
                             for row in typed.get("effects") or []]}
    previous, engine._typed_oa_attacker = getattr(engine, "_typed_oa_attacker", None), reactor.entity_id
    try:
        context = Context(engine, reactor, action, intent, typed, [mover], mover)
        # Gate2 already opened and paid for this Factory window. Publish its
        # accepted Reaction once, without adding another window or payment.
        if uses_reaction and not reaction_opened:
            publish_reaction_used(engine, reactor, {
                "feature_id": action.source_definition_id, "name": "Opportunity Attack",
                "effects": typed.get("effects") or [],
            })
        run_effects(context, typed.get("effects") or [])
    finally:
        engine._typed_oa_attacker = previous
    on_own_event(engine, reactor, mover, "own_action", action="opportunity_attack")


# ---------------------------------------------------------------- damage defences
# The Tianxia order (Stamina Guard, Orbital Body): Immunity, then Resistance, then Vulnerability, then flat
# reductions.  Sources: modifiers from abilities in use (damage_immunity / damage_resistance /
# damage_vulnerability[_next], resistance_suppressed) and always-on rows ("resistance" and "defense" blocks).
def _source_attack_kinds(typed: dict[str, Any]) -> set[str]:
    """The kinds of attack a power makes, its attacks on further targets included."""
    return {str(row.get("attack_kind") or "") for effect in typed.get("effects") or []
            for row in (effect.get("effects") or [] if effect.get("type") in ("extra_targets", "rider_targets") else [effect])
            if row.get("type") == "attack"}


def _delivered_as(engine: Any) -> set[str]:
    """How the damage being taken arrives: "cultivation_attack", "area"."""
    action = engine.action_catalog.get(getattr(engine, "_active_action_source_id", ""))
    typed = (getattr(action, "parameters", None) or {}).get("typed") or {}
    return ({"area"} if (typed.get("area") or {}).get("size_ft") else set()) \
        | ({"cultivation_attack"} if any(kind.startswith("cultivation") for kind in _source_attack_kinds(typed)) else set())


def _made_magical(engine: Any, typed: dict[str, Any], source_actor_id: str | None, target: Any) -> bool:
    """Whether a rule of the attacker makes this attack magical: a block "magical_attacks" {"ranged", "with": weapon words (as in
    event_filters), "subject": a state the target is in, "while": a state of the attacker's, "where": event_filters limits}."""
    from .condition_requirements import _ranged
    from .event_filters import _holds_state, _in_state, fits, suits

    attacker = engine.state.actors.get(source_actor_id)
    from .typed_executor import current_strike
    strike = current_strike(engine)
    if strike and strike["actor"] is attacker and strike["scratch"].get("magical"):
        return True

    return attacker is not None and (any(rule.get("magical_attacks") or rule.get("attacks_powered") for rule in condition_rules(attacker)) or any(
        row.get("block") == "magical_attacks" and (not row.get("with") or suits(typed, set(row["with"])))
        and (not row.get("ranged") or _ranged(typed))
        and (not row.get("subject") or target is not None and _in_state(engine, attacker, target, row["subject"]))
        and (not row.get("while") or _holds_state(engine, attacker, row["while"]))
        and (not row.get("where") or fits(engine, attacker, row["where"], {"actor": attacker, "subject": target, "typed": typed, "source_id": typed.get("source")}))
        for row in engine.typed_passive_rows.get(source_actor_id, ())))


def _counts_as_mundane(engine: Any, typed: dict[str, Any], source_actor_id: str | None,
                       source_definition_id: str | None = None, target: Any = None) -> bool:
    """Whether this packet comes from a nonmagical source, which is what a "nonmagical" defense is printed against.

    The saved action's own ``mundane`` flag answers (a plain weapon stamps it true, a refined or
    enchanted one false; a weapon-delivered technique copies its delivering weapon's flag, which
    is the printed answer for the blow it delivers). Absent that flag the packet is not
    nonmagical -- except falling damage, which commits from the system's own id with no action
    behind it: no cultivation empowered the fall, so it counts as mundane.
    """
    if "mundane" in typed:
        return bool(typed.get("mundane")) and not _made_magical(engine, typed, source_actor_id, target)
    from .falling import SOURCE as FALLING_SOURCE
    return source_definition_id == FALLING_SOURCE


def _defense_applies(engine: Any, target: Any, row: dict[str, Any], kind: str, typed: dict[str, Any],
                     source_actor_id: str | None = None, source_definition_id: str | None = None) -> bool:
    """``from_effects`` limits a defense to sources carrying one of those effects or movement modes."""
    if kind not in row["damage_types"]:
        return False
    if causes := row.get("from_effects"):
        if not any(e.get("type") in causes or e.get("effect_kind") in causes or e.get("type") == "movement" and e.get("mode") in causes
                   for e in _walk_effects(typed.get("effects") or [])):
            return False
    if row.get("mundane_only") and not _counts_as_mundane(engine, typed, source_actor_id, source_definition_id, target):
        return False
    if row.get("area") and not typed.get("area") or row.get("aspects") and typed.get("aspect") not in row["aspects"]:
        return False
    if row.get("supernatural_area") and (not typed.get("area") or _counts_as_mundane(engine, typed, source_actor_id, source_definition_id, target)):
        return False
    if row.get("bypass_materials"):
        materials = set(typed.get("materials") or ())
        if materials.intersection(row["bypass_materials"]):
            return False
    if row.get("attacks_only") and not _source_attack_kinds(typed):
        return False
    if row.get("from_kinds"):  # "all damage from Unclean foes"
        from .creature_types import matches

        if not matches(engine.state.actors.get(source_actor_id), row["from_kinds"], target):
            return False
    if row.get("attack_kinds") and not _source_attack_kinds(typed) & set(row["attack_kinds"]):
        return False
    if row.get("martial_focus") and target.resources.get("resource:core.martial_focus", 0) < 1:
        return False  # "while holding Martial Focus"
    if row.get("requires_condition") and not any(c.condition_id == row["requires_condition"] for c in target.conditions.values()):
        return False  # a generic "while <stance/condition>" gate (Berserk: "while Adrenaline is active")
    if row.get("requires_self"):  # "while wielding a maul": any live state of the owner
        from .event_filters import _in_state

        return _in_state(engine, target, target, row["requires_self"])
    return True


def _resistance_ignored(engine: Any, kind: str, typed: dict[str, Any], source_actor_id: str | None, target: Any = None,
                        *, ordinary: bool = False, source_id: str | None = None) -> bool:
    """The damage's own ability ignores it (Targeted Assault's "ignore the target's Resistance ... for that attack"),
    or the attacker always does (Folded Edge, Hidden Spine: "melee attacks ignore ordinary Resistance").
    An ``ignore_resistance`` effect with ``if_marked`` does so only against a target that bears that mark of the attacker
    (One-Inch Heavenquake: "ignoring Resistance to Bludgeoning and Force damage against an Opened target")."""
    for effect in _walk_effects(typed.get("effects") or []):
        if effect.get("type") != "ignore_resistance" or kind not in [str(t).upper() for t in effect.get("damage_types") or []]:
            continue
        if effect.get("if_marked"):
            was = opened_before(engine, source_actor_id, target.entity_id) if target is not None and source_actor_id and _mark_slug(effect["if_marked"]) == "opened" else None
            if not (target is not None and source_actor_id and (was if was is not None else bears_mark(target, source_actor_id, str(effect["if_marked"])))):
                continue
        return True
    if target is not None and any(rule.get("laid_open") for rule in condition_rules(target)):
        return True  # Sovereign Fault: the next hit ignores all Resistance
    if not source_actor_id:
        return False
    from .defense_conversion import ignores_chosen_creature_resistance
    # ``target`` is the creature taking this packet, so a bypass can be scoped to one chosen
    # creature and one source ("your Spear talents against it") instead of to everyone.
    # The immunity probe (target_immune) asks only whether the target is Immune: no bypass is consulted there.
    if (not engine.__dict__.get("_immunity_probe")
            and ignores_chosen_creature_resistance(engine, kind, typed, source_actor_id, target, ordinary=ordinary)):
        return True
    source = engine.state.actors.get(source_actor_id)
    if source is not None and any(rule.get("ignores_resistance") is True or kind.lower() in (rule.get("ignores_resistance") or ()) for rule in condition_rules(source)):
        return True
    return source is not None and any(not row.get("innate_only") and (kind in row["damage_types"] or "ALL" in row["damage_types"]) for row in
                                      attack_defenses(engine, source, target, "ignore_resistance", typed, typed.get("source") or source_id))


def attack_defenses(engine: Any, source: Any, target: Any, kind: str, typed: dict[str, Any], source_id: str | None,
                    mode: str | None = None) -> list[dict[str, Any]]:
    """The attacker's own "defense" rows of this kind that hold for this attack: what its attacks ignore, always or while in a stance.
    ``where`` holds limits of combat/event_filters.py; ``mode`` is how the attack is rolled, before the log has it."""
    from .event_filters import fits

    kinds = _source_attack_kinds(typed)
    return [row for row in _rows(engine, source.entity_id, "defense") if row["kind"] == kind
            and (not row["attack_kinds"] or kinds & set(row["attack_kinds"])) and not (row.get("melee_only") and typed.get("range_ft"))
            and (not row.get("requires_condition") or any(c.condition_id == row["requires_condition"] for c in source.conditions.values()))
            and (not row.get("where") or fits(engine, source, row["where"], {"actor": source, "subject": target, "source_id": source_id, "typed": typed, "mode": mode,
                                                                    "ranged": (typed.get("range_ft") or 0) > 5}))]


def _walk_effects(effects: list[Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for effect in effects:
        if isinstance(effect, dict):
            out.append(effect)
            for key in ("on_hit", "on_miss", "on_fail", "on_success"):
                out.extend(_walk_effects(effect.get(key) or []))
    return out


def additional_defenses(engine, target, damage_type, source_definition_id, source_actor_id):
    """Optional data defenses shared by Factory and native packet readers."""
    from .attack_provenance import packet_resistances
    from .zones import field_defenses
    from .condition_requirements import condition_defenses
    kind = str(damage_type).upper()
    typed = _typed(engine, source_definition_id)
    rows = []
    for answer in (packet_resistances(engine, target, kind, typed, source_actor_id),
                   field_defenses(engine, target, kind, typed, source_actor_id),
                   condition_defenses(engine, target, kind, typed, source_actor_id)):
        if answer is None:
            continue
        if not isinstance(answer, list) or any(not isinstance(row, dict) for row in answer):
            raise ValueError('damage_defenses requires a list of defense rows')
        rows.extend(row for row in answer if _defense_applies(engine, target, row, kind, typed, source_actor_id, source_definition_id))
    return rows


def _split_type(engine, source_actor_id, target, kind, source_id):
    attacker = engine.state.actors.get(source_actor_id) if source_actor_id else None
    return next((row["split_type"] for row in attack_defenses(
        engine, attacker, target, "ignore_resistance", _typed(engine, source_id), source_id)
        if row.get("split_type") and row["split_type"] != kind), None) if attacker else None


def immunity_as_resistance(engine, typed, target, kind, source_actor_id, source_id):
    """Whether Immunity to this damage counts as Resistance: the damaging ability says so on its
    ``ignore_resistance`` row, a condition on the target does (rule ``immunity_as_resistance``: true, or
    the damage types it is about), or all damage of this type
    that its owner deals does ("defense" row ``ignore_resistance`` with ``immunity_as_resistance``).
    ``immunity_as_resistance: "ignored"`` lets the same feature ignore that Resistance."""
    source = engine.state.actors.get(source_actor_id)
    if source is not None:
        for row in attack_defenses(engine, source, target, "ignore_resistance", typed, typed.get("source") or source_id):
            if row.get("immunity_as_resistance") and not row.get("innate_only") and (kind in row["damage_types"] or "ALL" in row["damage_types"]):
                return row["immunity_as_resistance"]
    return any(row.get("type") == "ignore_resistance" and row.get("immunity_as_resistance")
               and kind in [str(t).upper() for t in row.get("damage_types") or []] for row in _walk_effects(typed.get("effects") or [])) \
        or any(named is True or named and kind in named for named in (row.get("immunity_as_resistance") for row in condition_rules(target)))


def target_immune(engine: Any, target: Any, damage_type: str, typed: dict[str, Any]) -> bool:
    """Whether ``target`` is Immune to ``damage_type`` from this source, by the test defend() applies (Immunity rows, modifiers,
    Immunity-as-Resistance). Read-only: Resistance bypasses are switched off for the probe, so a plug-in asking whether its own
    bypass can change damage never answers for an Immune target (Immunity is never pierced)."""
    kind = str(damage_type).upper()
    previous = engine.__dict__.get("_immunity_probe", False)
    engine.__dict__["_immunity_probe"] = True
    try:
        found = _defenses(engine, target, kind, None, None, typed_profile=typed)
    finally:
        engine.__dict__["_immunity_probe"] = previous
    return bool(found["immune"])


def _defenses(engine: Any, target: Any, damage_type: str, source_definition_id: str | None, source_actor_id: str | None, *, native=False, typed_profile=None) -> dict[str, Any]:
    from .attack_provenance import packet_resistances
    from .zones import field_defenses
    from .condition_requirements import condition_defenses
    from .roll_modifiers import held_defenses

    kind = str(damage_type).upper()
    typed = _typed(engine, source_definition_id) if typed_profile is None else typed_profile
    extra_rows = [row for group in (packet_resistances(engine, target, kind, typed, source_actor_id),
                                    field_defenses(engine, target, kind, typed, source_actor_id),
                                    condition_defenses(engine, target, kind, typed, source_actor_id),
                                    held_defenses(engine, target, kind))
                  for row in (group or [])]
    src = engine.state.actors.get(source_actor_id)
    bypassed = {row["innate_only"] for row in (attack_defenses(engine, src, target, "ignore_resistance", typed, typed.get("source") or source_definition_id) if src else ())
                if row.get("innate_only") and (kind in row["damage_types"] or "ALL" in row["damage_types"])}
    base_rows = () if True in bypassed else (*_rows(engine, target.entity_id, "resistance"), *_rows(engine, target.entity_id, "defense"))
    if bypassed:
        base_rows = [row for row in base_rows if row.get("kind", "resistance") != "resistance" or row.get("immune_below_cl")]
    rows = [row for row in (*base_rows, *extra_rows)
            if row.get("kind", "resistance") not in ("ignore_resistance", "ac", "ac_in_state", "ac_calculation", "save_advantage") and _defense_applies(engine, target, row, kind, typed, source_actor_id, source_definition_id)
            and not (row.get("once_per_round") and target.turn_flags.get(f"defense_round_used:{row['feature_id']}") == engine.state.round_number)]
    modifiers = list(target.modifiers.items())
    # "If another feature already grants Resistance, ... instead": such a row holds beside a Resistance from elsewhere.
    lent = any(m.target_field == "damage_resistance" and str(m.value) == kind for _, m in modifiers)
    rows = [row for row in rows if not row.get("beside_resistance") or lent
            or any(other.get("kind", "resistance") == "resistance" and other.get("feature_id") != row["feature_id"] for other in rows)]
    source_cl = int((typed.get("numbers") or {}).get("cl") or 0)
    immunity_modifiers = [key for key, m in modifiers if m.target_field == 'damage_immunity' and str(m.value) == kind]
    immunity_features = [str(row.get('feature_id') or '') for row in rows if row.get('kind') == 'immunity'
                         or (row.get('immune_below_cl') and 0 < source_cl < row['immune_below_cl'])]
    immune = bool(immunity_modifiers or immunity_features) and not any(kind in rule.get("immunity_lost", ()) for rule in condition_rules(target))
    as_resistance = immune and immunity_as_resistance(engine, typed, target, kind, source_actor_id, source_definition_id)
    if as_resistance == "ignored":
        immune = as_resistance = False
    immune = immune and not as_resistance
    # Next-instance Resistance is one source-owned group, possibly covering several
    # damage types. Queries remain pure; defend consumes all types in a matching
    # group once the positive packet arrives. Ordinary Resistance is unchanged.
    next_groups = {(m.source_definition_id, m.source_actor_id) for _, m in modifiers
                   if m.target_field == "damage_resistance_next" and str(m.value) == kind and m.applies_to in ("ALWAYS", source_actor_id)}
    ordinary = as_resistance or any(m.target_field == "damage_resistance" and str(m.value) == kind for _, m in modifiers) or any(
        row.get("kind", "resistance") == "resistance" for row in rows)
    resist = ordinary or bool(next_groups)
    suppressed = any(m.target_field == "resistance_suppressed" and str(m.value) == kind for _, m in modifiers) or any(
        kind in rule.get("resistance_lost", ()) for rule in condition_rules(target))
    if resist and (packet := engine.damage_context()) and packet.target_id == target.entity_id:
        from .hit_settlement import current
        hit = current(engine, packet)
        suppressed = suppressed or packet.ignore_resistance or bool(hit and hit.bypass_type == kind)
    if not suppressed:
        # A plug-in bypass receives the ordinary-Resistance decision as the "ordinary" hook argument,
        # so it asks and claims (daemonic_augment) only where ordinary Resistance really exists.
        # Immunity is never pierced: the bypass is asked only where ordinary Resistance is what it would ignore.
        suppressed = _resistance_ignored(engine, kind, typed, source_actor_id, target, ordinary=ordinary and not immune, source_id=source_definition_id)
    suppressed = bool(suppressed or native and source_definition_id in getattr(engine, '_ignore_resistance_sources', set()))
    if resist and suppressed:
        ordinary = resist = as_resistance
    once = [mid for mid, m in modifiers if m.target_field == "damage_vulnerability_next" and str(m.value) == kind]
    vulnerable = bool(once) or any(m.target_field == "damage_vulnerability" and str(m.value) == kind for _, m in modifiers) or any(
        row.get("kind") == "vulnerability" for row in rows)
    vulnerable = vulnerable and not any(kind in (rule.get("no_vulnerability") or ()) for rule in condition_rules(target, engine=engine))
    reductions = [int(row.get("amount") or 0) for row in rows if row.get("kind") == "reduction"]
    cut = sum(max(reductions, default=0) if row.get("largest") else int(row.get("amount") or 0)
              for row in rows if row.get("kind") == "reduction_cut")  # what an enemy's condition takes off it: an amount, or one whole reduction
    reduction = max(0, sum(reductions) - cut)
    floored = min(reduction, sum(int(row.get("amount") or 0) for row in rows if row.get("kind") == "reduction" and row.get("floor")))
    reduction_sources = {}
    pre_reduction_sources = {}
    for index,row in enumerate(rows):
        key=str(row.get('feature_id') or row.get('source_id') or 'anonymous:'+str(index))
        if row.get('kind')=='reduction':
            reduction_sources[key]=reduction_sources.get(key,0)+int(row.get('amount') or 0)
        elif row.get('kind')=='reduction_before_resistance':
            pre_reduction_sources[key]=pre_reduction_sources.get(key,0)+int(row.get('amount') or 0)
    # "Apply this reduction before Resistance" (Berserk): a second, separate reduction kind
    # subtracted before the resist/vulnerable multiplication in defend() below, unlike the ordinary "reduction"
    # kind above (every already-shipped talent using it reduces after Resistance, so that ordering is unchanged).
    pre_reduction = sum(pre_reduction_sources.values())
    return {"immune": immune, "resist": resist, "resistance_suppressed": bool(suppressed), "resistance_ordinary": ordinary, "vulnerable": vulnerable, "once": once,
            "resistance_next": [mid for mid, m in modifiers if m.target_field == "damage_resistance_next"
                                and (m.source_definition_id, m.source_actor_id) in next_groups],
            "reduction": reduction, "floored": floored, "pre_reduction": pre_reduction,
            "grants": {row["feature_id"]: row for row in rows if row.get("grantor") and row["grantor"] != target.entity_id},
            "reduction_sources": reduction_sources, "pre_reduction_sources": pre_reduction_sources,
            "per_round": [row["feature_id"] for row in rows
                          if row.get("kind") in ("reduction", "reduction_before_resistance") and row.get("once_per_round")],
            "spends": [row["spends"] for row in rows if row.get("spends")]}


def damage_factor(engine: Any, target: Any, damage_type: str, source_definition_id: str | None, source_actor_id: str | None) -> float:
    """How much of a packet of this type lands (0, 0.5, 1, 2), for choosing among "Fire or Cold" damage."""
    found = _defenses(engine, target, damage_type, source_definition_id, source_actor_id)
    if found["immune"]:
        return 0.0
    return (0.5 if found["resist"] else 1.0) * (2.0 if found["vulnerable"] else 1.0)


# ---------------------------------------------------------------- damage defence display (RESIST)
# The character sheet's Defences & Conditions card lists what a creature
# resists, is vulnerable to and is immune to.  This is a read-only
# projection of the same rows and modifiers defend() and condition_immune()
# weigh, so the card cannot disagree with the fight.  What only a
# particular attack knows -- its own "ignore Resistance", an attacker's
# penetration, a low cultivation level -- is settled when that attack
# resolves, so a defence those could touch is still listed: the creature
# does have it.

_DAMAGE_DEFENSE_MODIFIERS = {
    "damage_resistance": "resistances",
    "damage_resistance_next": "resistances",
    "damage_immunity": "immunities",
    "damage_vulnerability": "vulnerabilities",
    "damage_vulnerability_next": "vulnerabilities",
}

_DAMAGE_DEFENSE_ROWS = {"resistance": "resistances", "immunity": "immunities", "vulnerability": "vulnerabilities"}
# Flat reductions (defend() subtracts them) are listed in their own "reductions" tier as "<type> damage reduced by N";
# the value is the extra words a row of that kind adds.
_REDUCTION_ROWS = {"reduction": None, "reduction_before_resistance": "applied before Resistance"}
_SUPPRESSED_NOTE = "suppressed: ignored while the creature's Resistance is suppressed"


def _shows_without_attack(target: Any, row: dict[str, Any], kind: str) -> bool:
    """Whether a compiled row applies to the creature's own state, ignoring the attack it would answer.

    The attack-only gates (attacks_only, attack_kinds, mundane_only) need a real packet, so the card lists those
    rows with a qualifier note (``_row_note``).  The state gates (martial_focus, requires_condition) still decide.
    """
    if kind not in row["damage_types"]:
        return False
    if row.get("martial_focus") and target.resources.get("resource:core.martial_focus", 0) < 1:
        return False
    if row.get("requires_condition") and not any(c.condition_id == row["requires_condition"] for c in target.conditions.values()):
        return False
    return True


def _row_note(row: dict[str, Any]) -> str | None:
    """The printed qualifier of a conditional row, in the words the card shows."""
    parts = []
    if row.get("immune_below_cl"):
        parts.append("against creatures of a lower cultivation level")
    if row.get("mundane_only"):
        parts.append("only against nonmagical attacks")
    if row.get("from_effects"):
        parts.append("only from " + " or ".join(kind.replace("_", " ") for kind in row["from_effects"]))
    if row.get("attacks_only"):
        parts.append("only against attacks")
    if row.get("attack_kinds"):
        parts.append("only against " + " or ".join(str(kind).lower() for kind in row["attack_kinds"]) + " attacks")
    if row.get("requires_condition"):
        from .presentation import condition_label
        parts.append(f"while {condition_label(row['requires_condition']).lower()} is active")
    if row.get("martial_focus"):
        parts.append("while holding Martial Focus")
    return ", ".join(parts) or None


def _reduction_row_text(kind: Any, amount: Any, row: dict[str, Any]) -> tuple[str, str | None]:
    """The sentence a flat reduction shows on the card, and its qualifier (the printed condition plus its once-a-round limit)."""
    named = "All damage types" if str(kind).upper() == "ALL" else f"{str(kind).title()} damage"
    text = f"{named} reduced by {int(amount or 0)}"
    if _REDUCTION_ROWS[row.get("kind")]:
        text += f", {_REDUCTION_ROWS[row['kind']]}"
    parts = [part for part in (_row_note(row), "once per round" if row.get("once_per_round") else None) if part]
    return text, ", ".join(parts) or None


def _hook_defense_rows(engine: Any, target: Any, kind: str, described: set[str] | None = None) -> list[dict[str, Any]]:
    """The engine's damage-defense rows the card can name for one damage type, with no attack in hand.

    The card asks the same providers damage resolution asks, and with the same empty packet (no source definition, so
    an empty attack profile), so the two cannot disagree about which providers answer.  It then keeps the rows whose
    remaining gates are about the creature itself (``_shows_without_attack``) and shows the attack-only gates as the
    printed qualifier (``_row_note``) instead of dropping a defence the creature really has: a row gated on
    ``mundane_only``, ``attacks_only`` or ``attack_kinds`` (Weatherproof Mantle's nonmagical ranged weapon Resistance)
    describes an attack that has not been rolled yet, not a benefit the creature lacks.  Display only: combat's own
    ``additional_defenses`` keeps filtering these rows for real packets.

    ``described`` holds the source ids already named by a defence description, so a defence that is described in its
    own words is listed once.
    """
    from .attack_provenance import packet_resistances
    from .zones import field_defenses
    from .condition_requirements import condition_defenses

    typed = _typed(engine, None)
    named_elsewhere = {str(feature) for feature in (described or set()) if feature}
    rows: list[dict[str, Any]] = []
    for answer in (packet_resistances(engine, target, kind, typed, None),
                   field_defenses(engine, target, kind, typed, None),
                   condition_defenses(engine, target, kind, typed, None)):
        if answer is None:
            continue
        if not isinstance(answer, list) or any(not isinstance(row, dict) for row in answer):
            raise ValueError('damage_defenses requires a list of defense rows')
        for row in answer:
            feature = str(row.get("feature_id") or row.get("name") or "")
            if feature and feature in named_elsewhere:
                continue  # already listed in its own words, from the defence description
            if _shows_without_attack(target, row, kind):
                rows.append(row)
    return rows


def _lifetime_text(expires_on: Any, duration_text: Any, source: str = "the effect", target: Any = None,
                   holders: dict[str, str] | None = None, engine: Any = None) -> str | None:
    """When a temporary defence ends in the words the card shows: a turn boundary, "until used or removed" for a
    one-use benefit (the ``CONSUMED`` expiry, via ``duration_text``), or None for one that lasts until removed."""
    if not expires_on or expires_on == "UNTIL_REMOVED":
        return None
    return duration_text(expires_on, {}, {}, source, getattr(target, "display_name", "") if target else "",
                         holders or {}, engine)


def _until_text(modifier: Any, target: Any, engine: Any, holders: dict[str, str], duration_text: Any) -> str | None:
    return _lifetime_text(modifier.expires_on, duration_text, holders.get(modifier.source_actor_id) or "the effect",
                          target, holders, engine)


def defense_display(engine: Any, target: Any, names: dict[str, str] | None = None) -> dict[str, list[dict[str, Any]]]:
    """The creature's current Resistances, Vulnerabilities and Immunities, each with its source.

    ``{"resistances": [...], "vulnerabilities": [...], "immunities": [...], "reductions": [...]}`` where each row
    is ``{"damage_type"|"condition": str, "source": str|None, "until": str|None, "note": str|None}``
    -- the damage type or condition in the words a player reads, the ability or condition that
    grants it, when a temporary one ends (``None`` for one that lasts until removed), and a
    printed qualifier where the defence is conditional.  ``names`` maps a source id to the
    words the table shows for it (the service's action and feature names); an id it does not
    know reads as an active effect.  Pure: reads the actor's modifiers, compiled rows,
    condition rules and the standing ``damage_defenses`` answers, and changes no fight state.
    ``reductions`` lists flat damage reductions (Body Conditioning) as
    ``{"damage_type": "Bludgeoning damage reduced by 4", "source", "until": None, "note"}``.  They are a
    separate tier: a Resistance-piercing attack does not bypass them.
    """
    from . import presentation
    from .factory_compiler import _DAMAGE_TYPES
    from .status_text import duration_text
    from .typed_executor import condition_rule_instances

    def words(identifier: Any) -> str:
        """A readable stand-in for a source id the caller's names do not cover."""
        tail = str(identifier).split(":")[-1].split(".")[-1]
        return " ".join(part.capitalize() for part in tail.replace("-", "_").split("_") if part) or "Active effect"

    def source_of(identifier: Any) -> str:
        if not identifier:
            return "Active effect"
        return (names or {}).get(str(identifier)) or words(identifier)

    listed: dict[str, dict[str, list[tuple[str, str | None, str | None]]]] = {
        "resistances": {}, "vulnerabilities": {}, "immunities": {}}
    condition_immunities: dict[str, list[tuple[str, str | None, str | None]]] = {}
    reductions: list[tuple[str, str, str | None]] = []  # (sentence, source, qualifier)

    def add_reduction(kind: Any, amount: Any, row: dict[str, Any], source: str) -> None:
        text, note = _reduction_row_text(kind, amount, row)
        if (text, source, note) not in reductions:
            reductions.append((text, source, note))

    def add(tier: str, kind: Any, source: str, until: str | None = None, note: str | None = None) -> None:
        kind = str(kind or "").upper().strip()
        if not kind:
            return
        # "ALL" (every damage type) is kept as one row, listed as "All damage types".
        if tier == "resistances" and kind in suppressed_kinds:
            note = _SUPPRESSED_NOTE
        rows = listed[tier].setdefault(kind, [])
        if (source, until, note) not in rows:
            rows.append((source, until, note))

    # Active-effect modifiers: the temporary ones ("Vulnerability to the next
    # Fire damage it takes", a granted Resistance that ends at a turn
    # boundary) included, exactly as defend() weighs them.
    holders = {actor.entity_id: actor.display_name for actor in engine.state.actors.values()}
    # defend() drops every Resistance of a kind the creature has "resistance_suppressed" for (typed_reactions.defend).
    # The card reads that same fact so a suppressed benefit reads as suppressed, not as active.
    suppressed_kinds = {str(m.value).upper() for m in target.modifiers.values() if m.target_field == "resistance_suppressed"}
    for modifier in target.modifiers.values():
        if modifier.target_field == "condition_immunity":
            # A reviewed "Immunity to Poisoned" and its like (condition_immune's modifier read).
            source = source_of(modifier.source_definition_id)
            until = _until_text(modifier, target, engine, holders, duration_text)
            rows = condition_immunities.setdefault(str(modifier.value).lower(), [])
            if (source, until, None) not in rows:
                rows.append((source, until, None))
            continue
        tier = _DAMAGE_DEFENSE_MODIFIERS.get(modifier.target_field)
        if not tier:
            continue
        until = _until_text(modifier, target, engine, holders, duration_text)
        # defend() spends a "_next" defence on the next damage of that type, whatever its listed expiry says.
        once = "next damage of that type only" if modifier.target_field.endswith("_next") else None
        add(tier, modifier.value, source_of(modifier.source_definition_id), until, once)

    # Compiled condition-immunity rows ("Immunity to Poisoned" passives: the
    # ``condition_immunity`` block condition_immune reads).
    for row in _rows(engine, target.entity_id, "condition_immunity"):
        source = source_of(row.get("feature_id"))
        for name in row.get("conditions") or ():
            key = str(name).lower()
            rows = condition_immunities.setdefault(key, [])
            if (source, None, None) not in rows:
                rows.append((source, None, None))

    # Compiled always-on rows ("resistance" and "defense" blocks), gated the
    # way damage resolution gates them: an empty packet is no attack and no
    # mundane one, so attack-only and nonmagical-only rows stay off the card,
    # while a "while <condition>" or "while holding Martial Focus" row shows
    # only while its gate really holds.
    for row in (*_rows(engine, target.entity_id, "resistance"), *_rows(engine, target.entity_id, "defense")):
        row_kind = row.get("kind", "resistance")
        tier = _DAMAGE_DEFENSE_ROWS.get(row_kind)
        if not tier and row_kind not in _REDUCTION_ROWS:
            continue
        source = row.get("source") or source_of(row.get("feature_id"))
        note = _row_note(row)
        for kind in row.get("damage_types") or ():
            if _shows_without_attack(target, row, str(kind).upper()):
                if tier:
                    add(tier, kind, source, note=note)
                else:
                    add_reduction(kind, row.get("amount"), row, source)

    # Described defences: the condition immunities compiled from the character's own Path/Subpath/Tradition riders
    # (combat/path_numbers.py), which the compiled rows above cannot show. Their source ids are remembered so the
    # standing defence rows below do not list the same defence a second time.
    from .path_numbers import condition_immunity_description
    described_features: set[str] = set()
    for row in condition_immunity_description(engine, target) or ():
        source = row.get("source") or source_of(row.get("feature_id"))
        if row.get("feature_id") or row.get("name"):
            described_features.add(str(row.get("feature_id") or row.get("name")))
        until = _lifetime_text(row.get("expires_on"), duration_text, source, target, holders, engine)
        for kind in row.get("damage_types") or ():
            add("resistances", kind, source, until, row.get("note"))
        conditions = row.get("conditions")
        for name in ([conditions] if isinstance(conditions, str) else conditions or ()):
            rows = condition_immunities.setdefault(str(name).lower(), [])
            if (source, until, row.get("note")) not in rows:
                rows.append((source, until, row.get("note")))

    # Conditions that carry their own defence rules (Petrified: Resistance to
    # every damage type and immunity to Poisoned), named as the condition
    # itself -- the pill the table already shows.
    every_kind: set[str] = set()
    for condition, row in condition_rule_instances(target, engine=engine):
        source = presentation.condition_label(condition.condition_id, condition.data)
        until = _lifetime_text(condition.expires_on, duration_text, source, target, holders, engine)
        resisted = [str(kind).upper() for kind in row.get("damage_resistances") or ()]
        if "ALL" in resisted:
            every_kind.update(_DAMAGE_TYPES)
            listed["resistances"].setdefault("ALL", []).append((source, until, None))
        else:
            for kind in resisted:
                add("resistances", kind, source, until)
        for name in row.get("condition_immunities") or ():
            key = str(name).lower()
            rows = condition_immunities.setdefault(key, [])
            if (source, until, None) not in rows:
                rows.append((source, until, None))

    def condition_source_of(kind: str) -> str | None:
        """The condition whose own rule names this damage type, if any."""
        for condition, row in condition_rule_instances(target, engine=engine):
            resisted = [str(named).upper() for named in row.get("damage_resistances") or ()]
            if kind in resisted or "ALL" in resisted:
                return presentation.condition_label(condition.condition_id, condition.data)
        return None

    # Standing answers from plug-ins (the ``damage_defenses`` hook): the same
    # rows damage resolution adds for a packet of each type, listed even when
    # they only answer for a kind of attack, with that attack named as the
    # qualifier (``_hook_defense_rows``).  A condition
    # that resists every damage type is listed once, as "All damage types",
    # so its per-type answers are not repeated type by type.
    for kind in _DAMAGE_TYPES:
        for row in _hook_defense_rows(engine, target, kind, described_features):
            row_kind = row.get("kind", "resistance")
            tier = _DAMAGE_DEFENSE_ROWS.get(row_kind)
            if not tier and row_kind not in _REDUCTION_ROWS:
                continue
            feature = row.get("feature_id") or row.get("name")
            if not feature:
                if kind in every_kind:
                    continue
                feature = condition_source_of(kind)
            source = source_of(feature) if feature else "Active effect"
            if not tier:
                for named in row.get("damage_types") or ():
                    add_reduction(named, row.get("amount"), row, source)
                continue
            note = _row_note(row)
            for named in row.get("damage_types") or ():
                add(tier, named, source, note=note)

    # A creature's own nature (a summon's form): no ability to name.
    for kind in target.damage_resistances:
        add("resistances", kind, None)

    def emitted(tier: str) -> list[dict[str, Any]]:
        out = []
        for kind in sorted(listed[tier]):
            if kind == "ALL":
                for source, until, note in listed[tier][kind]:
                    out.append({"damage_type": "All damage types", "source": source, "until": until, "note": note})
                continue
            for source, until, note in listed[tier][kind]:
                out.append({"damage_type": kind.title(), "source": source, "until": until, "note": note})
        return out

    return {
        "resistances": emitted("resistances"),
        "reductions": [{"damage_type": text, "source": source, "until": None, "note": note} for text, source, note in reductions],
        "vulnerabilities": emitted("vulnerabilities"),
        "immunities": [*emitted("immunities"), *(
            {"condition": name.title(), "source": source, "until": until, "note": note}
            for name in sorted(condition_immunities)
            for source, until, note in condition_immunities[name])],
    }


def _incoming_reduction(engine: Any, target: Any, amount: int, damage_type: str, source_definition_id: str | None,
                        source_actor_id: str | None) -> int:
    """Points taken off this component before Resistance, signed.

    A positive answer is points taken off this component; a NEGATIVE answer is
    points added to it (the "first damage roll against it gains a bonus" grant).
    The caller clamps the resulting damage at
    zero, so an addition survives a subtraction and vice versa instead of the
    bonus being eaten.
    """
    from .penalty_instances import add as first_roll_bonus

    return int(first_roll_bonus(engine, target, amount, damage_type, source_definition_id, source_actor_id) or 0)


def _whole_hit_reduction(engine: Any, target: Any, amount: int, damage_type: str, source_definition_id: str | None,
                         source_actor_id: str | None, found: dict[str, Any], ledger: dict) -> int:
    """Points this component loses before Resistance to the hit's whole-attack reductions.

    A compiled "apply this reduction before Resistance" row (Berserk) states one
    amount for the triggering attack rather than for one of its damage types, so
    these rows share one ledger per hit and each spends its unused amount only on
    damage the component still holds: when an earlier amount already emptied a
    small component, the rest carries to the components that still take damage
    instead of being lost. A single-component packet passes a fresh ledger, where
    every amount is charged in full.
    """
    remaining = max(0, int(amount))
    for key, capacity in (found.get("pre_reduction_sources") or {}).items():
        remaining -= _spend_whole_hit(ledger, ("before_resistance", key), int(capacity or 0), remaining)
    return max(0, int(amount) - remaining)


def _spend_whole_hit(ledger: dict, key: Any, capacity: int, remaining: int) -> int:
    """Spend one whole-attack amount's unused capacity on the damage this component still holds."""
    stated, spent = ledger.get(key, (0, 0))
    stated = max(stated, max(0, int(capacity or 0)))
    use = min(stated - spent, max(0, remaining))
    ledger[key] = (stated, spent + use)
    return max(0, use)


def _next_attack_damage_reduction(engine: Any, target: Any, amount: int, damage_type: str, source_definition_id: str | None, source_actor_id: str | None) -> int:
    """Damage the source actor's next attack loses to a softened-blows condition bound to this exact roll, or 0.

    The reduction is taken here, in ``defend``, before transfers or recipient defenses.
    """
    from .attack_provenance import current
    from .condition_requirements import remove_instance
    from .gate4_engine import NEXT_ATTACK_DAMAGE, NEXT_ATTACK_DAMAGE_SEEN

    holder = engine.state.actors.get(source_actor_id or "")
    if holder is None:
        return 0
    seen = set(str(holder.turn_flags.get(NEXT_ATTACK_DAMAGE_SEEN) or "").split("|"))
    held = [c for c in holder.conditions.values() if c.condition_id == NEXT_ATTACK_DAMAGE and c.instance_id in seen]
    if not held:
        return 0
    attack = current(engine)
    # Legacy engine attacks lack the typed scope. Retain their supported
    # non-recursive delivery using the holder's exact roll, never another
    # actor's latest roll or an arbitrary event window.
    roll_id = attack["roll_id"] if attack is not None else next(
        (e.payload.get("roll_id") for e in reversed(engine.events)
         if e.event_type == "ATTACK_ROLLED" and e.actor_id == holder.entity_id), "")
    held = [c for c in held if c.data.get("attack_source") == source_definition_id
            and c.data.get("attack_target") == target.entity_id
            and c.data.get("attack_roll_id") == roll_id]
    if not held:
        return 0
    # Preserve non-stacking magnitude while consuming every instance whose
    # printed next attack occurred. Never leave another caster's first-use
    # condition to penalize a later attack.
    cut = min(max(int(c.data.get("amount") or 0) for c in held), max(0, int(amount)))
    for c in held:
        remove_instance(engine, holder, c.instance_id, "system:next_attack_damage.consumed")
    holder.turn_flags.pop(NEXT_ATTACK_DAMAGE_SEEN, None)
    return cut


def _spend_reductions(engine: Any, target: Any, found: dict[str, Any]) -> None:
    """A reduction that applied: "once per round" is stamped, "the first instance" grant is gone."""
    from .roll_modifiers import remove_instance

    for feature in found["per_round"]:  # "once per round, when you take bludgeoning damage" (Padded Layers)
        target.turn_flags[f"defense_round_used:{feature}"] = engine.state.round_number
    for instance_id in found["spends"]:
        held = target.conditions[instance_id]
        data = held.data
        if data.get("ablative") and data["amount"] > data["ablative"]:
            amount = data["amount"] - data["ablative"]
            engine._update_condition_data(target, held, {**data, "amount": amount, "label": f"Damage reduced by {amount}"}, held.source_definition_id)
        else:
            remove_instance(engine, target, instance_id, "system:damage_reduction.spent")


def defend(engine: Any, target: Any, amount: int, damage_type: str, source_definition_id: str | None, source_actor_id: str | None, *, native=False, defer_flat=False, whole_hit=None, incoming_reduction_applied=False):
    """The damage a Factory fighter actually takes before reactions: called by the engine's damage commit.

    ``whole_hit``: the ledger defend_components shares between the per-component
    calls of one native mixed-type hit. Every reduction that states one amount for
    the triggering attack rather than one for a damage type -- the compiled
    "apply this reduction before Resistance" rows (Berserk) -- is paid once for
    the hit instead of once per damage type, and it spends only the damage a
    component still holds: what an amount cannot take off a small component
    carries to the components that still take damage. A single-component packet
    passes no ledger, so every amount applies in full.
    """
    if getattr(engine, "trial", None):
        if target.entity_id in engine.trial["eyes"] and source_actor_id != engine.trial["hero"]:
            return (0, {"once": (), "resistance_next": ()}) if defer_flat else 0
    positive_incoming_instance = amount > 0
    if amount > 1 and whole_hit is None and not defer_flat and _split_type(
            engine, source_actor_id, target, damage_type.upper(), source_definition_id):
        return defend_components(engine, target, ((amount, damage_type.upper()),),
                                 source_definition_id, source_actor_id, native=native)[0]

    if amount > 0 and transfers_allowed(engine, target):
        # Source-owned adjustments affect the original packet once, before it
        # can be split. Recipient-owned defenses remain below the transfer.
        amount = max(0, amount - int(_next_attack_damage_reduction(engine, target, amount, damage_type, source_definition_id,
                                                           source_actor_id) or 0))
    found = _defenses(engine, target, damage_type, source_definition_id, source_actor_id, native=native)
    if amount and (found["immune"] or found["resist"]):
        layer = "immune" if found["immune"] else "resist"
        typed = _typed(engine, source_definition_id)
        if any(layer in row.get("breach", ()) for row in typed.get("effects", ())):
            from . import effect_endings, zones
            from .on_hit_data import roll_aspect
            from .typed_executor import run_effects

            ctx = zones.context(engine, engine.state.actors[source_actor_id], source_definition_id, typed["numbers"], [target])
            field = "damage_immunity" if layer == "immune" else "damage_resistance"
            kind = damage_type.upper()
            ward = next((m for m in target.modifiers.values() if m.target_field == field and m.value == kind), None)
            dc = effect_endings._dc(ctx, ward, {}) if ward else effect_endings.cultivation_dc(engine, target)
            margin = roll_aspect(ctx, "Destruction Check", dc, against=target, foe=ward).total - dc
            if margin >= 0:
                found.update(immune=False, resist=layer == "immune")
            if margin >= 5:
                rule = "immunity_as_resistance" if layer == "immune" else "resistance_lost"
                run_effects(ctx, [{"type": "state", "applies_to": "target", "name": rule, "rule": {rule: [kind]},
                                   "duration": "until_start_of_your_next_turn"}])
    # A positive matching instance qualifies a one-use defense even when
    # Immunity or a later reduction prevents HP loss. Preserve that eligibility
    # before the defense callbacks settle, while leaving zero packets inert.
    consume_resistance_next = positive_incoming_instance and bool(found["resistance_next"])
    if found["immune"]:
        if amount > 0:
            on_amount(engine, {"kind": "immune", "actor": engine.state.actors.get(source_actor_id), "subject": target, "amount": amount,
                               "damage_type": damage_type, "source_id": source_definition_id})
        if defer_flat:
            return 0,found
        if consume_resistance_next and not defer_flat:
            _consume_resistance_next(engine, target, found["resistance_next"])
        return (0, found) if defer_flat else 0
    if amount > 0 and not incoming_reduction_applied:
        amount = max(0, amount - _incoming_reduction(engine, target, amount, damage_type, source_definition_id,
                                                     source_actor_id))
    # Whole-hit amounts (the "reduce before Resistance" rows) share the hit's ledger so a native mixed hit pays each once.
    amount = max(0, amount - _whole_hit_reduction(engine, target, amount, damage_type, source_definition_id,
                                                  source_actor_id, found, {} if whole_hit is None else whole_hit))
    from .pending_damage import packet_scratch
    depth = (packet_scratch(engine) or {}).get("before_resistance")
    if amount and depth is not None:
        amount = on_damage(engine, target, amount, depth, source_definition_id, source_actor_id,
                           damage_type=damage_type, before_resistance=True)
    if found["resist"]:
        amount //= 2
    if found["vulnerable"]:
        amount *= 2
    if defer_flat:
        return amount, found
    if (found["reduction"] or found.get("pre_reduction")) and amount > 0:
        _spend_reductions(engine, target, found)
        left = amount
        for key, cut in found["reduction_sources"].items() if found["grants"] else ():
            if left and cut and (row := found["grants"].get(key)):
                _damage_reduced(engine, engine.state.actors[row["grantor"]], engine.state.actors.get(source_actor_id), left, max(0, left - cut), source_definition_id, row, target)
            left = max(0, left - cut)
    for mid in found["once"]:  # "Vulnerability to the next ... damage it takes"
        modifier = target.modifiers.pop(mid, None)
        if modifier is not None:
            engine._append_event("MODIFIER_REMOVED", modifier.source_definition_id, actor_id=target.entity_id,
                                 target_ids=(target.entity_id,), payload={"modifier_id": mid, "reason": "CONSUMED"})
    # Settle one-instance Resistance after the defense set was read.
    if consume_resistance_next:
        _consume_resistance_next(engine, target, found["resistance_next"])
    floored = found.get("floored", 0)
    left = max(0, amount - (found["reduction"] - floored))
    return max(1, left - floored) if floored and left else left


def _consume_resistance_next(engine: Any, target: Any, modifier_ids: list[str]) -> None:
    """Consume a qualifying one-instance Resistance group after defense callbacks."""
    for mid in modifier_ids:
        modifier = target.modifiers.pop(mid, None)
        if modifier is not None:
            engine._append_event("MODIFIER_REMOVED", modifier.source_definition_id, actor_id=target.entity_id,
                                 target_ids=(target.entity_id,), payload={"modifier_id": mid, "reason": "CONSUMED"})


def _expire_marks(engine: Any) -> None:
    """Marks past their marker's printed deadline are removed before any mark is checked."""
    from .typed_executor import expire_marks

    expire_marks(engine)


def reaction_waived(engine: Any, actor: Any, row: dict[str, Any], *, commit: bool = False) -> bool:
    """Pure preview or one committed use of the first applicable Reaction grant."""
    if grant := row.get("free_economy"):
        from .turn_uses import _flag
        key = _flag(engine, grant)
        if not actor.turn_flags.get(key):
            if commit:
                actor.turn_flags[key] = True
            return True
    reply = dispatch(waive, engine, actor, row, commit)
    if reply is None:
        return False
    if reply != "free" or not isinstance(reply, str):
        raise ValueError("reaction_spend must return None or 'free'")
    return True


def spend_reaction(engine: Any, actor: Any, row: dict[str, Any], *, notify: bool = True) -> bool:
    """Reserve accepted economy, pay any native cost, then commit the Reaction.

    Use reaction_resolution around the response's entire effect block. Typed
    windows reserve before costs. Each response keeps its own reservation,
    even when the same power answers a counter. Free responses do not notify.
    """
    actor = engine.state.actors[row["reacting_for"]] if row.get("reacting_for") else actor
    if row.get("free"):
        return bool(actor.active)
    frame = _REACTION_RESOLUTION.get()
    if frame is None or frame.get("reserved") != (actor.entity_id, row["feature_id"]):
        if _row_refused(engine, actor, row):
            raise ValueError("This reaction is not available")
        if not actor.active or reaction_denied(actor) or any(rule.get("no_reactions") for rule in condition_rules(actor)):
            raise ValueError("This creature cannot take Reactions")
        if not reaction_waived(engine, actor, row, commit=True):
            if not actor.reaction_available:
                raise ValueError("This creature has already used its Reaction")
            actor.reaction_available = False
    return _notify_reaction_committed(engine, actor, row) if notify else bool(actor.active)


_REACTION_RESOLUTION = ContextVar("combat_reaction_resolution", default=None)


class _ReactionInterrupted(BaseException):
    """Unwind only the accepted Reaction whose payment prevented resolution."""

    def __init__(self, frame):
        self.frame = frame


def _discards(interrupted, parent):
    """The one boundary rule: an interruption belonging to the enclosing response (``parent``) passes through."""
    return interrupted.frame is not parent


def dispatch(function, *args, **kwargs):
    """Run one hook or native response; an interrupted response contributes nothing (None).

    Hook runners and native responder loops share this boundary. An interruption
    belonging to an enclosing response must pass through nested hook dispatches.
    Costs and events are already committed; ordinary errors still roll back.
    Hook runners call this once per hook, so it stays a plain function.
    """
    parent = _REACTION_RESOLUTION.get()
    try:
        return function(*args, **kwargs)
    except _ReactionInterrupted as interrupted:
        if not _discards(interrupted, parent):
            raise


class reaction_dispatch(ContextDecorator):
    """``dispatch`` for a block (``with``) or a whole function (decorator), by the same rule."""

    def __enter__(self):
        self.parent = _REACTION_RESOLUTION.get()

    def __exit__(self, kind, error, trace):
        return isinstance(error, _ReactionInterrupted) and _discards(error, self.parent)


@contextmanager
def reaction_resolution(engine, actor, source_id, *, independent=True, continuation=False):
    """Dispatch one accepted Reaction, from payment through its last effect.

    This scope tracks commitment but never catches interruption: the entire
    consumer must unwind to reaction_dispatch, including any return after this
    scope. Native responder loops dispatch each accepted response separately.
    Nested responses get independent frames, discarded on pause or rollback.
    """
    from .paid_relocation import activation

    frame = {"state": engine.state, "actor": actor}
    token = _REACTION_RESOLUTION.set(frame)
    try:
        with engine._response_consequence(actor, source_id, "accepted reaction"), \
                activation(engine, actor, source_id, independent=independent, continuation=continuation) as view:
            yield view
    finally:
        _REACTION_RESOLUTION.reset(token)


def interrupt_reaction(engine, actor):
    """Skip this payer's current response, retaining costs and later responders.

    activation_payments calls this only after recording failed post-payment
    eligibility. Without a dispatcher scope its legacy False result is kept.
    """
    frame = _REACTION_RESOLUTION.get()
    if frame is not None and frame["state"] is engine.state and frame["actor"] is actor:
        raise _ReactionInterrupted(frame)


def _notify_reaction_committed(engine: Any, actor: Any, row: dict[str, Any]) -> bool:
    """After costs, dispatch or interrupt this Reaction."""
    from .activation_payments import reaction_completed
    from .prepared_attack import act_begins

    if not reaction_completed(engine, actor, row["feature_id"], already_committed=True):
        return False
    frame = _REACTION_RESOLUTION.get() or {}
    if frame.get("begun") or act_begins(engine, actor, "REACTION", row["feature_id"]):
        frame["begun"] = True  # its limit and its Reaction are paid one after the other: it begins once
        return True
    interrupt_reaction(engine, actor)
    return False


def penalty_suppressed(actor: Any, instance_id: str, penalty_id: str) -> bool:
    """True when a SUPPRESS row (unconsumed) cancels the named penalty of this condition instance."""
    target_field = f"condition_penalty:{instance_id}:{penalty_id}"
    return any(row.target_field == target_field and row.operation == "SUPPRESS" and not row.consumed
               for row in actor.modifiers.values())


def reaction_denied(actor: Any) -> bool:
    """True while a condition forbids this creature's Reactions (core.reaction_denied or a reaction_denied datum), unless suppressed."""
    for condition in actor.conditions.values():
        if condition.condition_id == "condition:core.reaction_denied" or (condition.data or {}).get("reaction_denied"):
            if not penalty_suppressed(actor, condition.instance_id, "reaction_denied"):
                return True
    return False


def can_react(engine: Any, actor: Any, row: dict[str, Any] | None = None, *, free: bool = False) -> bool:
    """THE shared answer to "may ``actor`` take a Reaction now?" for every reaction path (engine, adapter, plug-ins).

    Checks: alive/active; not denied Reactions by any condition (see ``reaction_denied``); no disabling rule;
    and an unspent Reaction (``free`` waives only the spend, never a prohibition; a ``row`` may waive it by grant).
    ``engine`` may be None when no ``row`` is supplied.
    """
    return _can_react(engine, actor, row, free=free)


def _row_refused(engine: Any, actor: Any, row: dict[str, Any]) -> bool:
    """Whether the engine's admission rules refuse this reaction row now: its printed CL gate
    (activation_requirements), a printed use limit (response_limits) or an absent reactor (spatial_absence).
    Every rule is asked; any False refuses."""
    from .technique_interception import generic_row_below_printed_gate
    from .turn_uses import reaction_allowed as use_limit_allowed
    from .relations import silenced
    from .typed_executor import reactions as absent_reactions

    from .action_availability import family_barred

    return family_barred(actor, row) or silenced(engine, actor, row.get("feature_id") or "") or any(reply is False for reply in (
        generic_row_below_printed_gate(engine, actor, row),
        use_limit_allowed(engine, actor, row),
        absent_reactions(engine, actor, row)))


def _can_react(engine: Any, actor: Any, row: dict[str, Any] | None = None, *, free: bool = False) -> bool:
    actor = engine.state.actors[row["reacting_for"]] if row and row.get("reacting_for") else actor
    if row is not None and _row_refused(engine, actor, row):
        return False
    if row is not None and row.get("no_reaction"):  # it simply happens: nothing that forbids Reactions stops it
        return actor.active
    if not actor.active or reaction_denied(actor):
        return False
    if any(rule.get("no_reactions") for rule in condition_rules(actor)):
        return False
    return free or actor.reaction_available or (row is not None and reaction_waived(engine, actor, row))


def _uses_reaction(row: dict[str, Any]) -> bool:
    """Whether the row spends the Reaction (combat/reaction_plan.py player_decision): not a free trigger, nor a
    once-per-round save rescue that is no Reaction."""
    if row.get("block") == "save_rescue":
        return bool(row.get("reaction", True))
    return not row.get("free")


MAX_REACTION_USED_DEPTH = 16


def reaction_defense_amount(engine: Any, actor: Any, row: dict[str, Any], amount: int) -> int:
    """Resolve one accepted reaction's numeric defense after its counters.

    Frame-local numeric_reduction applies only to this actor/source. Call at
    consumption, after _open, including defenses calculated before consent.
    Ordinary reactions have no reduction and retain their exact amount.
    """
    frame = (getattr(engine, "_typed_reaction_frames", None) or {}).get((actor.entity_id, row["feature_id"])) or {}
    if amount <= 0 or not frame.get("numeric_reduction"):
        return amount
    return max(0, amount - int(frame.get("numeric_reduction") or 0))


def reaction_damage_after_counters(engine: Any, actor: Any, row: dict[str, Any], pending: int,
                                  reduced: int, budget: list, *, protected: Any = None,
                                  source_actor_id: str | None = None) -> int:
    """Adjust the full defense budget before capping it at the incoming hit.

    Reducing a 20-point ward by 5 still prevents a 3-point hit entirely. The
    budget also feeds the ordinary per-attack consumed-reduction ledger.

    ``_generic_damage_reduction`` already applied a printed "drops to 1 HP
    instead of 0" floor (hold_at_1hp) to ``reduced``. A countermeasure that then
    lowers the defense must not push the packet back past that floor, so the cap
    is re-read for the new amount -- the same ``keep`` and the same protected
    creature the base reduction used.
    """
    if reaction_defense_amount(engine, actor, row, 1) == 1:
        return reduced
    if not budget:
        return reduced  # resistance, immunity and last-HP replacements have no numeric DR value
    kind = str(getattr(engine, "_typed_pending_damage_type", "")).upper()
    amount = sum(n for n, types in budget if not types or kind in types)
    adjusted = reaction_defense_amount(engine, actor, row, amount)
    to_remove = amount - adjusted
    for index, (number, types) in enumerate(budget):
        if types and kind not in types:
            continue
        cut = min(number, to_remove)
        budget[index] = (number - cut, types)
        to_remove -= cut
    result = max(0, pending - adjusted)
    holds = [e for e in row.get("effects") or [] if isinstance(e, dict) and e.get("type") == "hold_at_1hp"]
    if holds:
        from .damage_allocation import maximum_packet_before_hp_floor
        who = protected if protected is not None else actor
        result = min(result, maximum_packet_before_hp_floor(
            engine, who, result, kept_hp(holds[0], row.get("numbers"), who), source_actor_id or getattr(actor, "entity_id", None)))
    return result


def publish_reaction_used(engine: Any, actor: Any, row: dict[str, Any]) -> None:
    """Notify answers to an already accepted/paid Reaction (including Factory OA).

    Each dispatch has its own answered-reaction and penalty frame. Restore the
    parent even on a transactional Ask-me pause. Spending before dispatch bounds
    ordinary chains; the explicit depth limit also bounds reaction refunds.
    Free triggers do not call this seam.
    """
    from .paid_relocation import preserve_pending
    preserve_pending(engine, "_typed_reaction_frames")
    depth = getattr(engine, "_typed_reaction_used_depth", 0)
    previous = getattr(engine, "_typed_answered_reaction", None)
    frame = {"actor_id": actor.entity_id, "row": row, "penalty": None}
    frames = getattr(engine, "_typed_reaction_frames", None)
    if frames is None:
        frames = engine._typed_reaction_frames = {}
    frames[(actor.entity_id, row["feature_id"])] = frame
    if depth >= MAX_REACTION_USED_DEPTH:
        return
    engine._typed_reaction_used_depth = depth + 1
    engine._typed_answered_reaction = frame
    try:
        from .reaction_trigger import trigger_scope
        with trigger_scope(engine, 'REACTION_USED', actor_id=actor.entity_id,
                           target_id=next(iter(row.get('target_ids') or ()), actor.entity_id),
                           source_id=row['feature_id'], roll_kind='reaction', action_name=row.get('name')):
            from .zones import on_moment
            on_moment(engine, actor, 'reaction')
            on_creature_event(engine, actor, 'reaction_used')
    finally:
        frames[(actor.entity_id, row['feature_id'])] = frame
        engine._typed_reaction_used_depth = depth
        engine._typed_answered_reaction = previous
    if frame.get("failed"):  # it is spent and does nothing ("reaction_fails")
        interrupt_reaction(engine, actor)


def _open(engine: Any, row: dict[str, Any], actor: Any, target_ids: tuple[str, ...], checkpoint: str,
          extra: dict[str, Any] | None = None) -> None:
    actor = engine.state.actors[row["reacting_for"]] if row.get("reacting_for") else actor
    if _row_refused(engine, actor, row):
        raise ValueError("This reaction is not available")
    uses = _uses_reaction(row)
    if uses:
        # Reserve before counters run. A nested use of the same power has its own resolution.
        if not (row.get("feature_id") and reaction_waived(engine, actor, row, commit=True)):
            actor.reaction_available = False
        if (frame := _REACTION_RESOLUTION.get()) is not None:
            frame.setdefault("reserved", (actor.entity_id, row["feature_id"]))
    engine._append_event("REACTION_WINDOW_OPENED", row["feature_id"], actor_id=actor.entity_id, target_ids=target_ids,
                         payload={"checkpoint": checkpoint, **(extra or {})})
    if uses:
        publish_reaction_used(engine, actor, {**row, "target_ids": target_ids})


# ---------------------------------------------------------------- generic reactions
# A generic row ("block": "generic", combat/factory_compiler.py) is an owned reaction that has a
# supported trigger kind (combat/reaction_triggers.py) but no hand-written block above. One best
# candidate fires per checkpoint per actor; reaction_available already caps it to one per round.
def _generic_rows(engine: Any, actor_id: str, kind: str) -> list[dict[str, Any]]:
    """The creature's own answers, and those an ally's bond lends it (``lent_to``: the state words of combat/event_filters.py
    the ally must be in towards the owner; it pays with its own Reaction and pools, or with the lender's price for a funded loan).
    ``stands_in_for``: the bearer answers for the giver on these marks, using the giver's Reaction."""
    from .event_filters import _in_state

    actor = engine.state.actors[actor_id]
    lent = []
    for ally in engine.state.actors.values():
        if ally.team_id != actor.team_id or ally is actor:
            continue
        for row in _rows(engine, ally.entity_id, "generic"):
            if row.get("shield_stamp"):
                lent.append({**row, "lent_by": ally.entity_id})
            terms = row.get("lent_to")
            if isinstance(terms, dict):
                price = terms["price"]
                if _listed_costs(row) == ((price["resource_id"], price["amount"]),):
                    lent.append({**row, "funded_by": ally.entity_id, "or_costs": []})
            elif terms and _in_state(engine, ally, actor, terms):
                lent.append({**row, "lent_by": ally.entity_id})
    from .prepared_actions import MOMENTS, READIED

    lent += [{**row, "reacting_for": held.source_actor_id} for held in actor.conditions.values()
             if (marks := held.data.get("rule", {}).get("stands_in_for")) for row in _rows(engine, held.source_actor_id, "generic") if row.get("requires_mark") in marks]
    if kind in MOMENTS:
        lent += [row for held in actor.conditions.values() if held.condition_id == READIED for row in held.data["answers"]]
    # A "you or an ally" row (includes_self) answers the reactor's own event too, not only an ally's.
    answers = []
    for row in [*_rows(engine, actor_id, "generic"), *lent]:
        if row.get("kind") != kind and not (row.get("includes_self") and row.get("kind") == f"ally_{kind}"):
            continue
        if pool := row.get("shield_stamp"):
            from .item_charges import stamps, held_possessions
            maker = engine.state.actors[row.get("lent_by", actor_id)]
            held = stamps(maker, pool)
            seal = next((held[i["object"]] for i in held_possessions(engine, actor) if i.get("shield") and i["object"] in held), None)
            if not seal:
                continue
            row = {**row, "stamp_instance": seal.instance_id, "stamp_owner": maker.entity_id}
        answers.append(_paid_as_able(engine, actor, row))
    return answers


def _paid_as_able(engine: Any, actor: Any, row: dict[str, Any]) -> dict[str, Any]:
    """"1 CP or Focus": the row at the first of its printed prices the creature can pay now."""
    if row.get("move") and actor.turn_flags.get(wheel_moves.CREDIT) == row["feature_id"]:
        return {**row, "costs": []}
    if row.get("move"):
        costs = engine.effective_costs(actor, row["feature_id"], _listed_costs(row))
        if options := wheel_moves.prices(engine, actor, row["feature_id"], costs):
            return {**row, "prices": options, "points": costs[0][1]}
    if credit := row.get("cost_credit"):
        from .typed_executor import held_in

        row = {**row, "costs": [{**cost, "amount": max(0, cost["amount"] - held_in(engine, actor, credit[cost["resource_id"]]))}
                                if cost["resource_id"] in credit else cost for cost in row["costs"]]}
    if row.get("or_costs"):
        once = row.get("or_cost_once") or [None] * len(row["or_costs"])
        for price, group in zip((row["costs"], *row["or_costs"]), (None, *once)):
            flag = f"typed_once_turn:{group}" if group else None
            if flag and actor.turn_flags.get(flag):
                continue
            if _generic_affordable(engine, actor, {**row, "costs": price}):
                return {**row, "costs": price, **({"_paid_once_flag": flag} if flag else {})}
    return row


def _holds(engine: Any, actor: Any, resource_id: str, amount: int = 1) -> bool:
    """Whether ``actor`` holds ``amount`` of ``resource_id`` that may be paid right now.

    The plain engine count, minus what the Foundation rule refuses: a Pulse generated by an event
    cannot pay for that same event. That rule is inert for
    every other pool, for any fighter without that rule's row, and for any fight saved before it existed.
    """
    from .typed_executor import CP_POOLS, condition_rules, cp_locked

    if resource_id == "movement":  # feet of its movement left this turn
        from .flight import budget
        return budget(engine, actor).available_ft >= amount
    if actor.resources.get(resource_id, 0) < amount or amount and cp_locked(actor, resource_id):
        return False
    if amount and resource_id in CP_POOLS and engine.state.current_actor_id != actor.entity_id \
            and any(rule.get("no_cp_reactions") for rule in condition_rules(actor)):
        return False
    from .activation_payments import prior_event_only

    answer = prior_event_only(engine, actor, resource_id, amount, {})
    return answer is None or bool(answer)


def _listed_costs(row: dict[str, Any]) -> tuple[tuple[str, int], ...]:
    return tuple((cost["resource_id"], int(cost.get("amount") or 0)) for cost in map(cost_dict, row.get("costs") or []))


def _generic_affordable(engine, actor: Any, row: dict[str, Any]) -> bool:
    from .deferred_damage import reservable
    from .mark_limits import payable

    if row.get("stamp_instance") or row.get("prices"):
        return True
    for grant in row.get("effects") or ():
        if grant.get("type") == "wheel_use" and grant.get("pay"):
            return any(t.get("move") == grant["position"] and t["paid_form"]
                       and (wheel_moves.fund(engine, actor, button, False) or engine._can_pay(actor, button.costs, source_id=button.source_definition_id))
                       for key in actor.action_ids for button in [engine.action_catalog[key]]
                       for t in [button.parameters.get("typed") or {}])
    if row.get("funded_by"):
        from .zones import owner_funded
        return owner_funded(engine, actor, row["funded_by"], row["feature_id"], row["lent_to"])
    return all(_holds(engine, actor, pool, amount) for pool, amount in engine.effective_costs(actor, row["feature_id"], _listed_costs(row))) \
        and all(payable(engine, actor, effect) for effect in row.get("effects") or [] if effect.get("type") == "spend_mark" and (effect.get("within_ft") or effect.get("applies_to") == "self")) \
        and reservable(engine, actor, row.get("effects") or [], row.get("numbers") or {})


def _generic_in_range(engine: Any, reactor: Any, other: Any | None, row: dict[str, Any], *,
                      subject: Any | None = None, source: Any | None = None) -> bool:
    """Check reach to the row's source/subject, distinct from effect recipients.

    Event hooks with two creatures supply both roles. Printed-Range rows
    select their compiled reference; sealed null-range rows infer the same
    contract without mutation. Explicit-trigger rows retain ``other``.
    Single-creature hooks already pass the triggering subject as ``other``.
    """
    if row.get("includes_self") and subject is reactor and str(row.get("kind")).startswith("ally_"):
        return True  # "you or an ally within 5 feet": the distance is to who is harmed, and that is the reactor
    if row.get("subject_relation") == "beast_ally_or_self":
        # The printed range is the reactor's Beast Ally within that beast's
        # reach, not a fixed distance to the subject or the attacker. Callers
        # that pass no subject have no beast measure to apply here; their own
        # subject checks (_ally_row_ok, _subject_ok_rest) already gate the row.
        if subject is None:
            return True
        return _beast_ally_partner_ok(engine, reactor, subject)
    range_ft = row.get("range_ft")
    if row.get("natural_reach"):
        from .attack_reach import natural_reach_ft

        range_ft = natural_reach_ft(engine, reactor)
    elif row.get("range_scale") == "speed":
        range_ft = engine._effective_speed(reactor)
    elif row.get("range_scale") == "ranged":
        from .weapon_delivery import own_strike
        weapon = own_strike(engine, reactor, "ranged")
        if weapon is None:
            return False
        range_ft = weapon.parameters["typed"]["range_ft"]
    elif row.get("range_scale") == "subject_reach":
        # "While within one Beast Ally's reach" (Defensive Teamwork): the
        # printed distance is the subject creature's own melee reach, not
        # the reactor's and not a fixed 5 feet, so a beast whose reach is
        # longer than 5 feet still counts (and a shorter one stops counting
        # past its reach). No compiled melee profile for the subject reads
        # as the ordinary 5-foot reach.
        reach_actor = subject if subject is not None else other
        range_ft = physical_melee_reach(engine, reach_actor) if reach_actor is not None else None
        if range_ft is None:
            range_ft = 5
    reference = row.get("range_reference")
    if range_ft is None:
        # Older saved bundles predate the compiler's Range-header contract.
        # Read their printed reach without rewriting the bundle or its journal.
        from .factory_compiler import _reaction_range_ft, _reaction_range_reference

        range_ft = _reaction_range_ft(str(row.get("feature_id") or ""), {}, None, int((row.get("numbers") or {}).get("cl") or 1))
        reference = _reaction_range_reference(str(row.get("kind") or ""), row.get("requires_mark"), row.get("mark_on"))
    if reference == "source":
        other = source if source is not None else other
    elif reference == "subject":
        other = subject if subject is not None else other
    if range_ft is None or other is None:
        return True
    range_ft = reach(engine, reactor, str(row.get("feature_id") or ""), range_ft)
    if row.get("kind") == "starts_falling" and any(e.get("intercept_path") for e in row["effects"]):
        from .falling import landing
        return engine._distance_actor_to_cell(reactor, landing(engine, other)) <= range_ft or engine._distance_actor_to_actor(reactor, other) <= range_ft
    return engine._distance_actor_to_actor(reactor, other) <= range_ft


def _generic_kind_ok(row: dict[str, Any], *, ranged: bool, melee: bool) -> bool:
    if row.get("ranged_only") and not ranged:
        return False
    if row.get("melee_only") and not melee:
        # Parry Anything lets Parry and Riposte answer a ranged attack that hit: the modifier hangs its
        # marker effect on the row.
        return any(effect.get("type") == "lane4_parry_ranged" for effect in row.get("effects") or ())
    return True


def _attack_ok(engine: Any, owner: Any, row: dict[str, Any], attacker: Any, target: Any, spec: dict[str, Any], ranged: bool) -> bool:
    """Whether the row answers this attack: its reach, the area the attacker must be in, and the ``where`` line of its trigger."""
    from . import zones
    from .attack_declaration import answerable
    from .event_filters import fits

    if any(e.get("type") == "avert_hit" and e.get("visible") for e in row.get("effects", ())):
        from .stealth import sees
        if not sees(engine, owner, target):
            return False
    if row.get("crosses") and not any(zones._inside(engine, attacker, zone) for zone in zones.owned(engine, owner, row["crosses"])):
        return False
    if not answerable(engine, owner, attacker, spec, row):
        return False
    if row.get("effects") and not _attack_ac(spec, row):
        return False  # its AC is all it has to give
    return _generic_kind_ok(row, ranged=ranged, melee=not ranged) and (not row.get("where") or fits(
        engine, owner, row["where"], {"actor": attacker, "subject": target, "source_id": spec.get("source_definition_id"), "ranged": ranged}))


def _once_key(row: dict[str, Any]) -> str | None:
    """A printed "once per turn"/"once per round" on a generic row (a free resource
    generator has no Reaction to cap it)."""
    once, group = row.get("once"), row.get("once_group") or row["feature_id"]
    return {"turn": f"typed_once_turn:{group}", "round": f"once_per_round:typed.{group}",
            "scene": f"once_per_round:scene.{group}", "use": f"typed_once_use:{group}"}.get(once)  # the engine keeps "once_per_round:" flags from turn to turn


def _once_left(engine: Any, actor: Any, row: dict[str, Any]) -> str | None:
    """The key of the next unspent use, None when all are spent. ``uses`` prints more than one use: a number, "pb" or
    [[from CL, uses], ...]. A held rule "used_twice" names the groups (or abilities) that work a second time in the same turn or round;
    ``one_a_turn``: the uses of one round never fall in the same creature's turn."""
    from .effect_eligibility import once_gate

    key, group = _once_key(row), row.get("once_group") or row["feature_id"]
    uses, numbers = row.get("uses", 1), row.get("numbers") or {}
    if uses == "pb":
        uses = numbers["pb"]
    elif isinstance(uses, list):
        uses = max((count for level, count in uses if numbers["cl"] >= level), default=1)
    if any(group in (rule.get("used_twice") or ()) for rule in condition_rules(actor)):
        uses += 1
    if row.get("one_a_turn") and actor.turn_flags.get(f"once_per_round:turn_of.{group}") == _turn_number(engine):
        return None
    keys = (key if use == 0 else f"{key}:{use + 1}" for use in range(uses))
    return next((one for one in keys if not once_gate(engine, actor, one, row["once"])), None)


def _turn_number(engine: Any) -> int:
    """The log number of the turn now running."""
    return next((event.sequence for event in reversed(engine.events) if event.event_type == "TURN_STARTED"), 0)


def _once_used(engine: Any, actor: Any, row: dict[str, Any]) -> bool:
    return _once_key(row) is not None and _once_left(engine, actor, row) is None


def _spend_once(engine: Any, actor: Any, row: dict[str, Any]) -> None:
    """A shared answer ("shared": true) pays once for the whole active intent."""
    if row.get("free_use") and row["free_use"]["once"]:
        from .turn_uses import _flag
        actor.turn_flags[_flag(engine, row["free_use"])] = True
    if row.get("waiver") and row["waiver"].get("once") == "round":
        actor.turn_flags[_usage_key(row["waiver"])] = engine.state.round_number
    if row.get("share_payment") and engine._active_intent:
        engine._active_intent._shared_answers.add((actor.entity_id, row["feature_id"]))
    if _once_key(row) is not None:
        from .effect_eligibility import once_gate
        once_gate(engine, actor, _once_left(engine, actor, row) or _once_key(row), row["once"], spend=True)
        if row.get("one_a_turn"):
            actor.turn_flags[f"once_per_round:turn_of.{row.get('once_group') or row['feature_id']}"] = _turn_number(engine)


def _spend_generic(engine: Any, actor: Any, row: dict[str, Any]) -> bool:
    """Spend the listed resources and ``pay_effects`` (e.g. use_kept) before resolving the answer."""
    # _open has reserved this use before payment can open nested checkpoints.
    _spend_once(engine, actor, row)
    if flag := row.get("_paid_once_flag"):
        actor.turn_flags[flag] = True
    listed = _listed_costs(row)
    for resource_id, amount in listed:
        if resource_id == "movement":
            from .flight import restrict
            restrict(engine, actor, amount)
    if row.get("pay_hp"):
        wheel_moves.pay_hp(engine, actor, row["feature_id"], row["points"])
    elif row.get("funded_by"):
        from .zones import owner_funded
        if not owner_funded(engine, actor, row["funded_by"], row["feature_id"], row["lent_to"], spend=True):
            return False
    else:
        payer = engine.state.actors[row["stamp_owner"]] if row.get("stamp_instance") else actor
        engine._spend_costs(payer, [(pool, amount) for pool, amount in listed if pool != "movement" and amount], row["feature_id"])
        if row.get("stamp_instance"):
            payer.turn_flags["broken_stamp"] = payer.conditions[row["stamp_instance"]].data["object"]
            engine._remove_condition_instance(payer, row["stamp_instance"], row["feature_id"])
    if words := row.get("announcement"):
        from .speech import announce
        announce(engine, actor, row["feature_id"], words)
    if row.get("pay_effects"):
        _run_generic_effects(engine, actor, actor, row, row["pay_effects"])
    if not row.get("free"):
        return _notify_reaction_committed(engine, actor, row)
    if not row.get("while_incapacitated") and any(cost_dict(cost).get("amount") for cost in row.get("costs") or []):
        from .activation_payments import reaction_completed
        return reaction_completed(engine, actor, row["feature_id"], consumes_reaction=False)
    return True


@contextmanager
def _reaction_activation(engine, reactor, other, row, *, same_activation=False):
    """Intercept the complete accepted reaction before its caller pays or applies it."""
    from .technique_interception import activation
    from .gate2_runtime_models import CandidateKind
    intent = getattr(engine, '_active_intent', None)
    context = generic_reaction_context(engine, reactor, other, row, intent)
    candidate = engine._candidate(CandidateKind.REACTION, reactor, row['feature_id'],
        context.action.display_name, target_ids=(other.entity_id,) if other is not None else ())
    with activation(engine, reactor, context.action, candidate, intent, caller_pays=True,
                    relocation_continuation=same_activation):
        if not _can_trigger(engine, reactor, row) or not _generic_affordable(engine, reactor, row):
            engine._append_event('PASSIVE_TRIGGERED', row['feature_id'], actor_id=reactor.entity_id,
                payload={'log': f'{context.action.display_name} cannot continue: its Reaction or required resources are no longer available.'})
            yield False
            return
        with reaction_dispatch(), reaction_resolution(engine, reactor, row["feature_id"], independent=False,
                                 continuation=same_activation):
            yield True
            if row.get("seated") and not same_activation:
                on_own_event(engine, reactor, other, "seated_move", source_id=row["feature_id"])


def _reaction_strike(engine, reactor, effects):
    """Pure selected strike profile, shared by generic eligibility and execution."""
    strike = next((effect.get("strike_with") for effect in effects if isinstance(effect, dict) and effect.get("strike_with")), None)
    if strike is None:
        # A reaction that "makes one melee weapon attack / an Unarmed Strike" with no damage of its own (Cross Counter,
        # Bloody Counter and 36 others) rolled a bare 1d4: it strikes with the reactor's own weapon too.
        # So does one whose damage row is the weapon's own (``weapon_damage``).
        def own(effect: dict[str, Any]) -> bool:
            damage = [hit for hit in effect.get("on_hit") or [] if isinstance(hit, dict) and hit.get("type") == "damage"]
            return any(hit.get("weapon_damage") for hit in damage) or not damage and not str(effect.get("attack_kind") or "").startswith("cultivation")

        bare = next((effect for effect in effects if isinstance(effect, dict) and effect.get("type") == "attack" and own(effect)), None)
        if bare is not None:
            strike = "unarmed" if bare.get("attack_kind") == "unarmed" else "weapon"
    if strike:
        # A reaction that makes an Unarmed Strike or a weapon attack (Counter Palm) uses the reactor's own.
        from .weapon_delivery import own_strike
        return own_strike(engine, reactor, strike)
    return None


def generic_reaction_context(engine: Any, reactor: Any, other: Any | None, row: dict[str, Any], intent: Any = None) -> Any:
    """A reaction Context carrying its selected strike's actual reach/profile.

    Querying this context never spends a Reaction. Reach providers see the same
    attack profile during eligibility, declaration and execution, with ordinary
    reaction attacks distinct from opportunity attacks.
    """
    from .attack_reach import current_reach
    from .gate2_runtime_models import ActionDefinition, EconomyKind
    from .typed_executor import Context, movement_distance_ft

    effects = row.get('effects') or []
    pick = _reaction_strike(engine, reactor, effects)
    ranged = any(reaches_out(e.get('attack_kind')) for e in effects if isinstance(e, dict))
    reach = (current_reach(engine, reactor, pick, opportunity=True) if pick is not None else physical_melee_reach(engine, reactor)) or 5
    reach = max([reach, *(movement_distance_ft(engine, reactor, e['range_ft']) for e in effects  # "a 30-foot cutting arc", "any"
                          if isinstance(e, dict) and (isinstance(e.get('range_ft'), int) or e.get('range_ft') == 'any'))])
    range_ft = int(row.get('range_ft') or 60) if ranged else None
    typed = {'effects': effects, 'numbers': row.get('numbers') or {}, 'weapon': None,
             'source': row['feature_id'],
             'duration': {'kind': 'instant'}, 'riders': [], 'reaction_attack': row.get('reaction_attack',True),
             'reaction_range_ft': row.get('range_ft'), 'answers_to': (row.get('where') or {}).get('for')}
    if row.get('spent'):
        typed['spent'] = row['spent']
    typed['payment'] = {pool: amount for pool, amount in _listed_costs(row) if amount}
    if range_ft is not None:
        typed['range_ft'] = range_ft
    if pick is not None:
        typed = {**typed, 'weapon': pick.parameters['typed']['weapon'],
                 'weapon_source_id': pick.source_definition_id, 'weapon_source': pick.parameters['typed'].get('source'),
                 'numbers': {**typed['numbers'], 'attack_bonus': int(pick.parameters['typed']['numbers'].get('attack_bonus') or 0)}}
    action = ActionDefinition(source_definition_id=row['feature_id'], display_name=row.get('name') or row['feature_id'],
        owner_id=reactor.entity_id, economy=EconomyKind.REACTION, resolution_kind='TYPED', target_kind=row.get('target_kind','HOSTILE_ENTITY'),
        reach_ft=int(reach), range_ft=range_ft,
        parameters=pick.parameters if pick is not None else {'typed': typed})
    targets = [other] if other is not None else []
    if row.get("requires_hearing"):
        from .speech import can_hear_from
        targets = [creature for creature in targets if can_hear_from(engine, reactor, creature, row["feature_id"])]
    if "struck" in row:
        typed['_collision_creature_id'] = row["struck"]
    action = action.model_copy(update={'range_ft': row.get('range_ft'),
        'costs': tuple((c['resource_id'], c['amount']) for raw in row.get('costs') or [] if (c := cost_dict(raw))),
        'parameters': {'typed': typed}})
    attack = next((e for e in typed["effects"] if e.get("type") == "attack"), None)
    if attack is not None and attack.get("reach_ft") is not None and "ranged" not in str(attack.get("attack_kind") or ""):
        action = action.model_copy(update={"reach_ft": int(attack["reach_ft"])})
    if around := row.get("around_ft"):  # "each enemy within 30 feet": everyone that close to the answerer, not the event's creature
        other = None
        targets = [creature for creature in engine.state.actors.values()
                   if creature.active and engine._distance_actor_to_actor(reactor, creature) <= around]
    return Context(engine, reactor, action, intent, typed, targets, other)


def _run_generic_effects(engine: Any, reactor: Any, other: Any | None, row: dict[str, Any], effects: list[dict[str, Any]], intent: Any = None,
                         protects: Any = None, recipient: Any = None, attack_spec: dict | None = None,
                         triggering_action: str | None = None, critical: bool = False, doer: Any = None, hit=None) -> Any:
    """``doer``: whoever did what an on_event row answers, its "attacker". Run accepted reaction effects without suppressing failures. ``protects``: the ally a
    bystander's reaction shields, which its "ally" effects land on (Bulwark's Resistance went
    to the reactor). ``recipient`` is the protected self/ally for defensive target effects;
    ``other`` remains the triggering source, available to explicit ``attacker`` effects.
    Omitted recipient preserves the existing offensive reaction contract. ``triggering_action`` is the name of
    the attack this rider answers, put on the effect context for the shared prompt reader
    (combat/reaction_trigger.described), which would otherwise have to infer it from the struck creature.
    ``critical``: the reactor's own hit being answered is a Critical Hit, so the damage dice it adds are doubled."""
    from .typed_executor import run_effects

    if protects is None and row.get("includes_self"):
        # the user's side of "you or an ally ...": the "ally" effects are theirs
        protects = recipient or (other if other is not None and other.team_id == reactor.team_id else reactor)
    with engine._response_consequence(reactor, row["feature_id"], "reaction effects"):
        context = generic_reaction_context(engine, reactor, other, row, intent)
        context.critical_hit = critical
        from .technique_interception import frame
        declared = frame(engine, reactor.entity_id, row['feature_id']).get('action')
        if declared is not None:
            context.action = declared
            context.typed = copy.deepcopy(declared.parameters['typed'])
        if recipient is not None:
            context.typed["triggering_source_id"] = getattr(other, "entity_id", None)
            context.typed["protects"] = recipient.entity_id
            context.target = recipient
            context.targets = [recipient]
        if doer is not None:
            context.typed["triggering_source_id"] = doer.entity_id
        if protects is not None:
            context.typed["protects"] = protects.entity_id
        if attack_spec is not None:
            context.typed["triggering_attack_spec"] = attack_spec
            context.typed["triggering_source_id"] = getattr(other, "entity_id", None)
        if triggering_action:
            context.typed["triggering_action"] = str(triggering_action)
        if row.get("keep_group") and row["keep_group"] == row.get("once_group"):
            from .event_filters import in_flight

            use = in_flight(engine)
            if use and use.actor is reactor:
                context.damage_cache["keep_choice"] = use.damage_cache[row["keep_group"]] = {
                    "target": other, "effects": effects, "row": row, "who": "hostile" if opposed(reactor, other) else "ally"}
        first_event = len(engine.events)
        from .action_geometry import activate
        with activate(engine, reactor, row["feature_id"], _strike_origin(engine, reactor, other, row, context.action) or None, action=context.action):
            if hit is None:
                run_effects(context, effects)
            else:
                from .hit_settlement import consequence
                # Roll additions now. The rest stays together so a push precedes a test of where it left the victim.
                split = max(i for i, effect in enumerate(effects) if effect.get("type") == "extra_damage") + 1
                context.intent = hit.intent
                context.damage_cache["adding_to"] = hit.attack_defense_spec
                run_effects(context, effects[:split])
                del context.damage_cache["adding_to"]
                if split < len(effects):
                    consequence(hit, lambda: run_effects(context, effects[split:]))
        unmaking.after_use(context, first_event)
        from .paid_relocation import technique_completed
        technique_completed(context)
    ability = row.get("ability_name") or row.get("name")
    if row.get("kind") != "own_ability" and ability:
        # R3: "after your Counterstrike hits" -- a follow-up that rides the named ability (no Reaction of its own).
        # Matched on the ability's own name: an Ask-me menu row of one printed option is displayed as
        # "<ability> — <option>" (combat/typed_reactions.py manual_modes) but is still that ability.
        on_own_event(engine, reactor, other, "own_ability", accept=lambda follow: str(follow.get("source_name") or "").lower() == str(ability).lower())
    return context


@contextmanager
def _row_guard(engine: Any, reactor: Any, other: Any | None, row: dict[str, Any]):
    """A broken reaction row never ends a fight: the fault goes to the error log and the feed, and the fight goes on.

    A question that waits for the player and a paid step that failed are no broken row: they pass through."""
    try:
        yield
    except Exception as exc:
        if response_failure_pending(exc) or isinstance(exc, CheckpointError):
            raise
        logging.getLogger(__name__).exception("Reaction %s could not run", row.get("feature_id"))
        other_id = getattr(other, "entity_id", None)
        engine._append_event("GM_RIDER", row.get("feature_id") or "unknown", actor_id=reactor.entity_id,
                             target_ids=(other_id,) if other_id is not None else (),
                             payload={"rider": f"{row.get('name') or row.get('feature_id')} could not run: {exc}"})


def _ally_candidates(engine: Any, subject: Any) -> list[Any]:
    """Every other active Factory fighter: _ally_row_ok decides per row whether it answers (an ally of ``subject``, or
    anyone for a reading that names "a creature other than you")."""
    if getattr(engine, "trial", None):
        from .damage_context import frame
        if frame(engine)["hazard"] == "tribulation":
            return []
    return [other for other in engine.state.actors.values()
            if other.active and other.entity_id != subject.entity_id and other.entity_id in getattr(engine, "typed_actor_ids", set())]


def _opportunity_ok(engine: Any, source: Any | None, row: dict[str, Any]) -> bool:
    """"A creature makes an Opportunity Attack against you" (a reading's ``opportunity_only``): only while that creature's
    opportunity attack resolves (opportunity_attack below marks it)."""
    return not row.get("opportunity_only") or (source is not None and getattr(engine, "_typed_oa_attacker", None) == source.entity_id)


def _within_reach(engine: Any, reactor: Any, other: Any | None, row: dict[str, Any]) -> bool:
    from .attack_reach import maximum
    action = generic_reaction_context(engine, reactor, other, row).action
    return other is not None and engine._distance_actor_to_actor(reactor, other) <= maximum(
        engine, reactor, action, base=action.reach_ft or 5, opportunity=False)


# Effects that still help the reactor or the protected ally when the attack cannot reach (the row is not skipped for them).
_ANSWERS_WITHOUT_ATTACK = {"ac_bonus", "hold_at_1hp", "temp_hp", "movement", "teleport", "reaction_move", "damage_reduction", "healing",
                           "resistance", "attack_modifier"}


def attack_reaches(engine: Any, reactor: Any, other: Any | None, effect: dict[str, Any], range_ft: Any = None, *, action=None) -> bool:
    """A reaction's attack needs its target in reach (melee: the reactor's reach) or in range (ranged: the row's range,
    else 60 feet) -- Intercepting Thrust and Counter Palm answered attacks from across the map."""
    if other is None:
        return True
    if action is None:
        action = generic_reaction_context(engine, reactor, other, {
            'feature_id': 'system:combat.reaction_reach', 'effects': [effect], 'range_ft': range_ft}).action
    if reaches_out(effect.get("attack_kind")):
        limit = int(range_ft or 60)
    else:
        from .attack_reach import maximum
        limit = maximum(engine, reactor, action, base=action.reach_ft or 5, reaction=True,
                        opportunity=getattr(engine, "_typed_oa_attacker", None) == reactor.entity_id)
    from .dao_image import attack_distance, standing

    return not standing(reactor) and attack_distance(engine, reactor, other) <= limit


def _strike_origin(engine: Any, reactor: Any, other: Any | None, row: dict[str, Any], action: Any) -> Any:
    """Where a Reaction's attack starts from: the reactor's own body (None), or the first effect origin the row offers that
    reaches ``other`` (a mark, an area). ``inherit_origin`` keeps the triggering act’s place instead. False when none does."""
    from .action_geometry import activate, choices, record_for

    if row.get("inherit_origin"):
        return record_for(engine, reactor)
    attacks = [e for e in row.get("effects") or [] if isinstance(e, dict) and e.get("type") == "attack"]
    for start in choices(engine, reactor, action) if attacks else ():
        with activate(engine, reactor, row["feature_id"], start, action=action):
            if any(attack_reaches(engine, reactor, other, e, row.get("range_ft"), action=action) for e in attacks):
                return start
    return False


def _attack_row_reaches(engine: Any, reactor: Any, other: Any | None, row: dict[str, Any]) -> bool:
    """False for a row whose only answer is an attack that cannot reach ``other``: its Reaction is kept. A row that also
    shields (an AC bonus, a move) still fires; block_attack then skips the attack alone."""
    effects = [e for e in row.get("effects") or [] if isinstance(e, dict)]
    opportunity = next((e for e in effects if e.get("type") == "opportunity_attack"), None)
    if opportunity is not None:
        return other is not None and opportunity_step(engine, reactor, other, opportunity) is not None
    attacks = [e for e in effects if e.get("type") == "attack"]
    if not attacks or any(e.get("type") in _ANSWERS_WITHOUT_ATTACK for e in effects):
        return True
    context = generic_reaction_context(engine, reactor, other, row)
    if _strike_origin(engine, reactor, other, row, context.action) is not False:
        return True
    from .prepared_attack import charge_reaches

    return charge_reaches(context, effects)


def _has_landing(engine: Any, reactor: Any, protected: Any, row: dict[str, Any]) -> bool:
    """False for a row that is a teleport first and whose printed place ("into a shadow", "inside your smoke") holds no
    square it can reach. A row that first does something else (stays at 50 HP) is still worth using without the hop."""
    from .paid_relocation import destinations
    from .typed_executor import movement_distance_ft
    return all(destinations(engine, mover, movement_distance_ft(engine, mover, e["distance_ft"]), where=e["where"],
                            requires_sight=e.get("sight") is not False)
               for e in (row.get("effects") or [])[:1] if isinstance(e, dict) and e.get("type") == "teleport" and e.get("where")
               for mover in [protected if e.get("applies_to") == "ally" else reactor])


def _beast_ally_partner_ok(engine: Any, reactor: Any, subject: Any) -> bool:
    """A row typed subject_relation "beast_ally_or_self" ("while within one Beast Ally's reach, when an attack
    targets you or that ally"): the harmed creature is the reactor or the reactor's own Beast Ally (summons.of_group) -- and that beast's melee reach
    includes the reactor. An ordinary ally never qualifies. Read from the row's typed field, never an ability id."""
    from .summons import owned_by

    beasts = [ally for ally in owned_by(engine, reactor.entity_id, "beast_ally") if ally.active]
    if subject.entity_id != reactor.entity_id:
        beasts = [beast for beast in beasts if beast.entity_id == subject.entity_id]
    return any(engine._distance_actor_to_actor(reactor, beast) <= int(physical_melee_reach(engine, beast) or 5)
               for beast in beasts)


def _shared_defense(engine, owner, subject, row, *, commit=False):
    from . import zones
    from .roll_modifiers import cp_pool
    from .save_context import pick
    share, intent = row.get("share_defense"), engine._active_intent
    if not share or not intent:
        return row
    key = owner.entity_id + ":" + row["feature_id"]
    if (key, subject.entity_id) in intent._shared_answers:
        return {**row, "costs": [], "free": True, "once": None, "optional": False, "range_ft": None, "shared": True}
    if commit and not row.get("shared"):
        anchors = zones.owned(engine, owner, share["area"])
        choices = {z.zone_id: f"{share['name']} at {z.center.x},{z.center.y}" for z in anchors if engine._distance_actor_to_cell(owner, z.center) <= share["within_ft"]}
        if len(anchors) > 1 and choices and owner.resources.get(cp_pool(owner), 0) >= share["price"] and (chosen := pick(engine, owner, "share_defense", share["name"], list(choices), labels=choices, subject=subject)):
            engine._spend_resource(owner, cp_pool(owner), share["price"], row["feature_id"])
            center = engine.state.zones[chosen[0]].center
            intent._shared_answers.update((key, one.entity_id) for one in engine.state.actors.values() if one is subject or one.team_id == owner.team_id and engine._distance_actor_to_cell(one, center) <= share["radius_ft"])
    return row


def _ally_row_ok(engine: Any, reactor: Any, source: Any | None, subject: Any, row: dict[str, Any]) -> bool:
    """A bystander's ally_hit/ally_attacked/ally_missed/ally_damaged row: the harmed creature is
    its ally (or anyone, ``any_subject``). Its own damage is excluded unless the trigger explicitly admits it
    (``allow_self_source``, default False); a required mark is on the triggering creature, or on the
    harmed one (``mark_on`` "subject"); the damaging creature within its reach if the reading says so; and its Reaction
    not kept for a marked creature. The ally hooks did not check a required mark before these readings.
    A row typed ``subject_relation: "own_summon"`` (combat/factory_compiler.py copies it from the mechanic)
    answers only when the protected creature is the reactor's own summon. Printed subjects such as "your
    bonded spirit, hosted vessel, or spirit shrine" name that relation, never an ordinary ally. A row whose
    printed trigger names the protected creature's summon group(s) (``subject_summon_groups``, parsed by
    combat/reaction_triggers.py) answers only for the reactor's own summon of one of those groups; both
    checks apply when both fields are present, and each is inert when its field is absent."""
    from .technique_interception import min_cl_ready
    from .effect_eligibility import reaction_allowed as denial_allowed

    if party := row.get("guard_party"):
        from .event_filters import weapons_in_hand
        from .typed_executor import mark_condition_id, bears_mark
        giver = row.get("lent_by", reactor.entity_id)
        families = {c.data.get("family") for c in reactor.conditions.values() if c.condition_id == mark_condition_id(party, giver)}
        if not bears_mark(subject, giver, party) or not any(w.parameters["typed"]["weapon"]["weapon_family"] in families
                and engine._distance_actor_to_actor(reactor, subject) <= w.range_ft for w in weapons_in_hand(engine, reactor)):
            return False
    if not row.get("any_subject") and reactor.team_id != subject.team_id:
        return False
    if row.get("subject_relation") == "own_summon":
        summon = subject.summon or {}
        if subject.owner_id != reactor.entity_id or summon.get("owner") != reactor.entity_id:
            return False
    if row.get("subject_summon_groups"):
        # A trigger naming the protected creature as the reactor's own summon ("your bonded
        # spirit, hosted vessel, or spirit shrine"): an ordinary ally, or another owner's
        # creature of the same group, never qualifies (combat/reaction_triggers.py parses
        # the groups from the printed trigger / typed classification).
        summon = subject.summon or {}
        if subject.owner_id != reactor.entity_id or summon.get("owner") != reactor.entity_id \
                or summon.get("group") not in row["subject_summon_groups"]:
            return False
    if row.get("subject_relation") == "beast_ally_or_self" and not _beast_ally_partner_ok(engine, reactor, subject):
        return False  # typed pair rule: an ordinary ally is not the reactor's Beast Ally
    if min_cl_ready(row) is False or denial_allowed(engine, reactor, subject, row) is False:
        return False
    if not _opportunity_ok(engine, source, row):
        return False
    if source is not None and source.entity_id == reactor.entity_id and not row.get("allow_self_source"):
        return False
    if zone_line_allowed(engine, reactor, source, subject, row) is False:
        return False
    if not _generic_mark_ok(reactor, subject if row.get("mark_on") == "subject" else source, row):
        return False
    if row.get("source_within_reach") and not _within_reach(engine, reactor, source, row):
        return False
    if not _attack_row_reaches(engine, reactor, source, row) or not _has_landing(engine, reactor, subject, row):
        return False  # its counterattack cannot reach the attacker, or its teleport has nowhere to land
    if ally_sight_allowed(engine, reactor, subject, row) is False:
        return False  # "an ally you can see"
    return not _held_for_mark(engine, reactor, source, row)


def _answering_reach(engine: Any, reactor: Any, row: dict[str, Any]) -> int:
    """How far the attack this Reaction makes reaches now."""
    from .attack_reach import current_reach, maximum

    strike = _reaction_strike(engine, reactor, row.get("effects") or [])
    return 5 if strike is None else maximum(engine, reactor, strike, base=current_reach(engine, reactor, strike, opportunity=True), reaction=True)


def _ordered_generic_rows(engine: Any, actor_id: str, kind: str, other: Any = None) -> list[dict[str, Any]]:
    """Paid reactions before free triggers: a Foundation's free resource-generation
    row (``free``, combat/factory_compiler.py) should not pre-empt a costed reaction's chance to fire
    on the same event; ``sorted`` is stable, so each group keeps its original order."""
    # A row that "after the triggering event resolves" places a mark (Yang's Force the Rising, after: "event") goes last of all: the mark
    # it applies cannot be spent by another response to the same event.
    # An ability that may answer free or for the Reaction (Moving Rampart's pivot) goes free first.
    rows = _generic_rows(engine, actor_id, kind)
    paid = {row["feature_id"] for row in rows if not row.get("free")}
    # Of two free ones the one with a price goes first: it is the stronger form of the other. One that gives the same thing
    # for nothing says so ("instead_of": the priced one's id) and goes before it.
    rows = sorted(rows, key=lambda row: (row.get("after") == "event", not row.get("stands_for"), bool(row.get("free")) and row["feature_id"] not in paid, not row.get("instead_of"), not row.get("costs")))

    # A fresh row carries one price through eligibility, consent and payment (a granted free use waives it).
    # Never change the compiled row: the next trigger may have a different price.
    reactor = engine.state.actors[actor_id]
    prepared = []
    for row in rows:
        if row.get("funded_by"):
            prepared.append(row)
            continue
        grant = row.get("costs") and no_cost(engine, reactor, row)
        now = {"costs": [], "waiver": grant} if grant else {}
        if not grant and row.get("costs") and row.get("free_uses"):
            from .turn_uses import _live
            if use := next((g for g in row["free_uses"] if _live(engine, reactor, g)), None):
                now = {"costs": [], "free_use": use}
        if kind in ("damaged", "ally_damaged") and (boost := getattr(engine._active_intent, "_boosted_answers", {}).get((actor_id, row["feature_id"]))):
            if other and boost[0] == other.entity_id:
                now = {"costs": [], "range_ft": boost[1] if kind == "ally_damaged" else None, "effects": [*row["effects"], {"type": "damage_modifier", "flat": boost[2]}]}
        if row.get("range_ft") == "reach":  # "enters your Spear Line": the reach it answers with now
            now["range_ft"] = _answering_reach(engine, reactor, row)
        prepared.append({**row, **now} if now else row)
    return prepared


def _generic_resource_ok(actor: Any, row: dict[str, Any]) -> bool:
    """A "while you have X"/"already have X" limit:
    ``requires_resource`` is already the real resource id for this character
    (combat/factory_compiler.py resolved it at compile time; an unresolvable name kept the row from
    compiling at all), so firing just needs the reactor to hold at least 1 of it right now."""
    resource_id = row.get("requires_resource")
    return not resource_id or actor.resources.get(resource_id, 0) >= 1


def _damage_ok(engine: Any, owner: Any, row: dict[str, Any], attacker: Any | None, target: Any) -> bool:
    """Whether the row answers the damage being dealt: its type and the ``where`` line of its trigger."""
    from .event_filters import fits

    source, kind = getattr(engine, "_typed_damage_origin", ("", ""))
    kind = str(getattr(engine, "_typed_pending_damage_type", None) or kind).upper()

    hit = engine.damage_context()
    for effect in row.get("effects") or []:
        if name := effect.get("through_wall"):
            from .effect_cover import in_way
            if not hit or not attacker or not in_way(engine, owner, attacker, target, name):
                return False
    melee = hit is not None and hit.kind == "melee"
    return not (melee and row.get("ranged_only")) and (not row.get("damage_types") or kind in row["damage_types"]) and (not row.get("where") or fits(
        engine, owner, row["where"], {"actor": attacker, "subject": target, "damage_type": kind,
                                      "source_id": source, "ranged": not melee, "attack": hit is not None,
                                      "amount": getattr(engine, "_typed_trigger_damage", 0)}))


def _generic_save_ability_ok(row: dict[str, Any], ability: str) -> bool:
    """A "fail an Intelligence, Wisdom, or Charisma saving throw" limit."""
    abilities = row.get("save_abilities")
    return not abilities or str(ability).upper() in abilities


def _generic_condition_ok(row: dict[str, Any], condition_name: str) -> bool:
    """A "gain Grappled, Prone, or Restrained" limit."""
    conditions = row.get("conditions")
    return not conditions or str(condition_name).lower() in conditions


def _generic_mark_ok(reactor: Any, other: Any | None, row: dict[str, Any]) -> bool:
    """A "bearing your <Mark>"/"a marked creature" subject (combat/reaction_triggers.py's
    requires_mark): the triggering creature (the attacker for attacked/hit/missed, the technique's user
    for technique_used) must carry a mark this reactor placed (combat/typed_executor.py's block_mark)."""
    from .mark_limits import count

    mark = row.get("requires_mark")
    if not mark:
        return True
    asked = max((int(cost.get("count") or 1) for cost in row.get("effects") or []  # an answer that spends three needs three
                 if cost.get("type") == "spend_mark" and cost.get("mark") == mark and not cost.get("within_ft")), default=1)
    return other is not None and bears_mark(other, reactor.entity_id, mark) and (asked < 2 or count(None, reactor, other, mark) >= asked)


def _asking(engine: Any, reactor: Any, row: dict[str, Any]) -> bool:
    """A mode where manual reactions stop when a reaction can happen and hand priority over to the player. A reaction of a character set to Ask me (combat/reaction_plan.py
    marks its rows "ask") while a player controls it in this fight (the service sets
    ``typed_ask_reactors``); an AI-controlled Ask me character reacts as Auto. A player who holds a readied act
    is asked before any other answer takes the Reaction it needs."""
    from .prepared_actions import READIED

    if reactor.entity_id not in (getattr(engine, "typed_ask_reactors", None) or ()):
        return False
    if not player_decision(row):
        return False
    return bool(row.get("ask")) or _uses_reaction(row) and any(held.condition_id == READIED for held in reactor.conditions.values())


def ask_key(checkpoint: str, engine: Any) -> str:
    """The reaction moment's decision key: the trigger and the event it comes after, so a second attack in one action
    is its own question, and a re-run of the same action from the same state asks the same one."""
    return f"TYPED:{checkpoint}@{engine.state.event_sequence}"


def _consent(engine: Any, row: dict[str, Any], reactor: Any, checkpoint: str, *, trigger: dict[str, Any] | None = None,
             intent: Any = None) -> bool:
    """True unless the player is asked and passes. The answer comes the way the engine's own reactions get
    theirs (combat/gate4_engine.py _reaction_decision): one carried by the action, else the service's provider,
    which pauses the fight for the player (combat/gate5_service.py). An explicit intent takes precedence over
    the engine's active intent; callers without one keep the active-intent fallback. With neither, the reaction
    is not used."""
    # Display-only provenance for all reaction families; no answer keys, events or rules change.
    # The scope unwinds even when the service pauses a preview for Ask me.
    if trigger is not None:
        from .reaction_trigger import trigger_scope

        with trigger_scope(engine, checkpoint, **trigger):
            return _consent(engine, row, reactor, checkpoint, intent=intent)
    survival = any(isinstance(effect, dict) and effect.get("type") == "hold_at_1hp" for effect in row.get("effects") or [])
    if getattr(engine, "more_fights", False) and not survival and _uses_reaction(row):
        from .ai_tactics import long_rest
        from .control_modes import ai_controlled
        if long_rest(row) and ai_controlled(engine, reactor):
            from .ai_worth import saving
            from .knowledge_policy import roster
            from .relations import ALLY, ENEMY, relation
            from .target_knowledge import located
            known = [a for a in roster(engine, reactor) if a.active and a.current_hp > 0]
            friends = {a.entity_id: a for a in known if relation(engine, reactor, a) == ALLY}
            life = {a.entity_id: (a.current_hp + a.temporary_hp,) for a in known
                    if relation(engine, reactor, a) == ENEMY and located(engine, reactor, engine.state.actors[a.entity_id])}
            if saving({"more_fights": engine.more_fights}, reactor, life, friends):
                return False
    if options := row.get("prices"):
        choice = wheel_moves.payment(engine, reactor, row["name"], options, reaction=True,
                                     attack=row.get("kind") == "own_hit")
        row["pay_hp"] = choice == "blood"
        return bool(choice)
    mode_decision = None
    if row.get("consent_source_id") and _asking(engine, reactor, row):
        intent = intent if intent is not None else getattr(engine, "_active_intent", None)
        if intent is None:
            return False
        # Pick the mode before any ability-owned secondary choice (a ward,
        # alternative price, survival cost, etc.). Declined modes do not open
        # those choices; selected modes still use their normal consent hook.
        mode_decision = engine._reaction_decision(intent, ask_key(checkpoint, engine),
            reactor.entity_id, row["consent_source_id"])
        if mode_decision is None or mode_decision.selection != "USE":
            return False
    if survival:
        from .life_state import survival_consent

        return survival_consent(engine, row, reactor, checkpoint)
    if not _asking(engine, reactor, row):
        return True
    from .technique_interception import consent as technique_consent
    answer = dispatch(technique_consent, engine, row, reactor, checkpoint)  # a pending technique's own result
    if answer is not None:
        return answer
    if mode_decision is not None:
        return True
    intent = intent if intent is not None else getattr(engine, "_active_intent", None)
    if intent is None:
        return False
    decision = engine._reaction_decision(intent, ask_key(checkpoint, engine), reactor.entity_id,
        row.get("consent_source_id") or f"reaction:typed.{row['feature_id']}")
    return decision is not None and decision.selection == "USE"


def _held_for_mark(engine: Any, reactor: Any, other: Any | None, row: dict[str, Any]) -> bool:
    """The reactions that come from a specific person or creature ignore attacks from others, so the reaction is spent on that creature. While a creature bearing the mark one of this reactor's
    reactions answers (Turn the Blade Aside's Beauty Mark) is still standing, and that reaction could still be
    paid for, the reactor's other Reaction-spending responses -- opportunity attacks and soaks included -- let a
    trigger from anyone else pass. Free triggers and mark-bound reactions themselves are never held; in My order
    only a mark-bound reaction ranked above this one holds it."""
    if row.get("free") or row.get("requires_mark") or other is None or _asking(engine, reactor, row):
        return False  # an unknown source (a hazard) is not "someone else"; a player asked decides for themself
    other_id = other.entity_id
    for keeper in _rows(engine, reactor.entity_id, "generic"):
        mark = keeper.get("requires_mark")
        if not mark or keeper is row or keeper.get("free"):
            continue
        if "priority" in row and keeper.get("priority", 10**6) >= row["priority"]:
            continue
        if not _generic_affordable(engine, reactor, keeper) or _once_used(engine, reactor, keeper) or not _generic_resource_ok(reactor, keeper):
            continue
        bearers = {actor.entity_id for actor in engine.state.actors.values()
                   if actor.active and actor.entity_id != reactor.entity_id and bears_mark(actor, reactor.entity_id, mark)}
        if bearers and other_id not in bearers:
            return True
    return False


def _source_actor(engine: Any, source_definition_id: str | None) -> Any | None:
    """The creature whose ability this is (its catalog owner), when one is in the fight."""
    action = (getattr(engine, "action_catalog", {}) or {}).get(source_definition_id or "")
    return engine.state.actors.get(getattr(action, "owner_id", None) or "") if action is not None else None


def reaction_permitted_against(engine: Any, reactor: Any, other: Any | None) -> bool:
    """Shared target-specific vetoes for a reaction answering a creature.

    Used for both the trigger subject and explicitly selected reaction targets;
    row-specific trigger predicates remain in ``_subject_ok``.
    """

    if unmaking.reactions_denied_against(reactor, other):
        return False  # "cannot take Reactions against you" (Sting, Heavy-Gold Rebuke)
    from .action_legality import dazed_no_reaction

    return dazed_no_reaction(engine, reactor, other) is not False


def _subject_ok(engine: Any, reactor: Any, other: Any | None, row: dict[str, Any]) -> bool:
    if not reaction_permitted_against(engine, reactor, other):
        return False
    from .technique_interception import min_cl_ready
    from .ai_tactics import spare_friendly_reaction_subject
    from .effect_eligibility import reaction_allowed as denial_allowed
    from .turn_uses import once_reaction_allowed as once_per_creature_allowed
    from .technique_interception import voice_trigger

    if any(reply is False for reply in (
            min_cl_ready(row),
            spare_friendly_reaction_subject(engine, reactor, other, row),
            denial_allowed(engine, reactor, other, row),
            once_per_creature_allowed(engine, reactor, other, row),
            voice_trigger(engine, reactor, other, row),
            sight_allowed(engine, reactor, other, row))):
        return False  # this row answers only some creatures (unseen, spared ally, once per creature, ...)
    from . import speech, suppression

    if speech.silenced(reactor) and speech.row_needs_voice(row):
        return False  # a Reaction that needs its voice (Silenced, combat/speech.py)
    if suppression.reaction_barred(engine, reactor, row):
        return False
    return _subject_ok_rest(engine, reactor, other, row)


def _subject_ok_rest(engine: Any, reactor: Any, other: Any | None, row: dict[str, Any]) -> bool:
    """The triggering creature may be answered: it bears the mark the row requires, a reaction attack can reach it, and
    the Reaction is not being held for a marked creature."""
    if row.get("subject_relation") == "beast_ally_or_self" and not _beast_ally_partner_ok(engine, reactor, reactor):
        return False  # typed pair rule: "you" are protected only while a Beast Ally's reach includes you
    # A "you or an ally" row answering the reactor's own event: a mark "on the harmed creature" is on the reactor.

    if zone_line_allowed(engine, reactor, other, reactor, row) is False:
        return False
    holder = reactor if row.get("mark_on") == "subject" and str(row.get("kind") or "").startswith("ally_") else other
    if row.get("source_within_reach") and not _within_reach(engine, reactor, other, row):
        return False
    if not _opportunity_ok(engine, other, row):
        return False
    # A selectable attack's reach is checked against its legal recipient list,
    # not against the creature responsible for the triggering condition.
    if row.get("reaction_target") != "creature_in_reach" and not _attack_row_reaches(engine, reactor, other, row):
        return False
    if not _has_landing(engine, reactor, reactor, row):
        return False
    return _generic_mark_ok(reactor, holder, row) and not _held_for_mark(engine, reactor, other, row)


# Trigger kinds that answer one attack before its hit or miss is final: only there can an
# ac_bonus typed duration="triggering_attack" count (on_attacked and _offer_ally_attacked hand
# the attack to block_ac_bonus; the hit checkpoints compare the roll themselves).
_TRIGGERING_ATTACK_KINDS = {"attacked", "ally_attacked", "hit", "ally_hit"}


def _effects_need_triggering_attack(effects: Any) -> bool:
    """Whether an effect tree carries an attack-only AC bonus (``duration="triggering_attack"``).

    Read from the typed effects themselves, never from an ability id.
    """
    return any(effect.get("type") == "ac_bonus" and effect.get("duration") == "triggering_attack"
               for effect in _walk_effects(effects or []))


def _can_trigger(engine: Any, actor: Any, row: dict[str, Any]) -> bool:
    """Check shared reaction admission and row-specific limits for generic hooks.

    Free rows still respect reaction denial, but do not require an unspent Reaction.
    """
    # One predicate for every reaction path (can_react): a condition's reaction_denied (condition or datum)
    # and no_reactions block a free row too; only the Reaction spend is waived for a free row.
    if not row.get("while_incapacitated") and not can_react(engine, actor, row, free=bool(row.get("free"))):
        return False
    if str(row.get("kind") or "") not in _TRIGGERING_ATTACK_KINDS \
            and _effects_need_triggering_attack(row.get("effects") or []):
        return False  # "+2 AC against the triggering attack" has no attack to answer on this
        # trigger (e.g. Initiative): this row/mode is not offered and does not run. The
        # compiler (combat/factory_compiler._generic_reaction) already keeps such options
        # out of a non-attack row's preset and modes; this admission gate is the same
        # contract for any row however it was compiled or stored.
    if row.get("reactor_hears") and any(rule.get("cant_hear") for rule in condition_rules(actor)):
        return False  # "a creature you can hear ...": a Deafened reactor never hears it (2024)
    if not _generic_resource_ok(actor, row) or _once_used(engine, actor, row):
        return False
    from .event_filters import ready

    if not ready(engine, actor, row.get("where") or {}):
        return False
    if row.get("requires_shield"):
        from .armour import wielding_a_shield

        if not wielding_a_shield(engine, actor):
            return False
    if row.get("requires_condition") and not any(c.condition_id == row["requires_condition"] for c in actor.conditions.values()):
        return False  # e.g. Deathless Guard: only while the servant is Guarding (combat/summons.py)
    if _row_refused(engine, actor, row):
        return False
    landing = next((e for e in row.get("effects") or [] if e.get("type") == "reaction_teleport" and e.get("where")), None)
    if landing:  # a hop to one marked place is offered only while that place can be reached
        from .paid_relocation import destinations

        if not destinations(engine, actor, int(landing["distance_ft"]), where=landing["where"]):
            return False
    from .effect_choose_from import idle

    if any(effect.get("pick_within_ft") and idle(engine, actor, actor, effect) for effect in row.get("effects") or []):
        return False  # what it cuts open: only while there is one that near
    return bool(row.get("free")) or actor.reaction_available or reaction_waived(engine, actor, row)


def _generic_amount(engine: Any, actor: Any, row: dict[str, Any], effect: dict[str, Any], *, raw_terms: list | None = None) -> int:
    """Flat/dice/formula amount for a generic effect: the same small vocabulary as
    combat/typed_executor.py's Context.dice/formula (pb, cl, half_pb, key_ability_modifier, hp_of_<group>), read from
    the row's own numbers so this can run outside a Context (e.g. before the attack roll is made). "times": 2 is twice what the dice show."""
    from .gate2_runtime_models import DiceSpec

    if effect.get("grounded") or effect.get("if_held"):
        from .event_filters import _in_state
        from .typed_executor import active
        if (effect.get("grounded") and not _in_state(engine, actor, actor, "grounded")
                or effect.get("if_held") and not active(engine, actor, effect["if_held"])):
            if raw_terms is not None:
                raw_terms.append(0)
            return 0
    numbers = row.get("numbers") or {}
    if str(effect.get("formula")).startswith(("held_in_", "hp_of_")):
        from .typed_executor import held_in

        amount = held_in(engine, actor, effect["formula"])
    else:
        amount = dice_unless_types(engine, actor, row, effect)  # a printed "dice unless the damage is of these types"
    if amount is not None:
        if raw_terms is not None:
            raw_terms.append(int(amount))
        return max(0, int(amount))
    # The roll-free part (pb/cl/half_pb/key_ability_modifier/attack_ability_modifier, an expression of
    # those such as "2*pb+con" -- the modifiers ride on the row, combat/factory_compiler.py -- plus the
    # row's flat) is one shared table, typed_amounts.static_bonus, so a gate that must classify a row
    # *before* anything is rolled reads the engine's own vocabulary instead of re-guessing it.
    bonus = static_bonus(effect, numbers, ability_mods=row.get("ability_mods"), weapon=row.get("weapon"))
    from .typed_amounts import dice_terms, effect_dice

    # Use the action reader's complete dice vocabulary, including formula counts
    # and additive terms retained when CL selects a different count/sides pair.
    def resolve(formula):
        return static_bonus({"formula": formula}, numbers,
                            ability_mods=row.get("ability_mods"), weapon=row.get("weapon"))

    count, sides, bonus = dice_terms(effect_dice(effect, numbers), flat=bonus, resolve=resolve)
    if count > 0 and sides > 1:
        roll = engine.roller.roll(DiceSpec(count=count, sides=sides, modifier=bonus),
                                  actor_id=actor.entity_id,
                                  reason=f"GENERIC_AMOUNT:{row.get('feature_id') or row.get('source')}")
        engine._record_roll(roll)
        bonus = roll.total * int(effect.get("times") or 1)
    if raw_terms is not None:
        raw_terms.append(int(bonus))
    if effect.get("type") in ("damage_modifier", "damage_reduction"):
        from .source_compilation import _traits

        aspect = _aspect(row.get("feature_id"))
        costs = {c["resource_id"] for c in (row.get("costs") or ()) if int(c.get("amount") or 0) > 0}
        for trait in _traits(engine, actor, "support_bonus"):
            gate = {"once": "turn", "once_group": trait["once_group"], "feature_id": trait["feature_id"]}
            if trait["aspect"] == aspect and trait["pool"] in costs and not _once_used(engine, actor, gate):
                bonus += static_bonus({"formula": trait["formula"]}, numbers)
                _spend_once(engine, actor, gate)
                break
    return max(0, bonus)


def _keep_ac(engine: Any, subject: Any, row: dict[str, Any], amount: int) -> None:
    """The row's AC bonus outlives the attack it answers: until its bearer's next turn, or as many turns on as the row says."""
    from .effect_endings import token

    kept = [e for e in row.get("effects") or [] if isinstance(e, dict) and e.get("type") == "ac_bonus" and e.get("duration") != "triggering_attack"]
    if amount and kept:
        turns = kept[0].get("turns")
        engine._add_modifier(subject, row["feature_id"], "armor_class", "ADD", amount, "SELF",
                             expires_on=token("start", subject.entity_id, subject.turns_started + turns) if turns else "START_OF_SELF_NEXT_TURN")


def _attack_ac(spec: dict[str, Any], row: dict[str, Any]) -> list[Any]:
    """The row's effects that count against this attack: one that ignores "AC-boosting reactions" leaves out their AC
    and what follows the miss."""
    effects = row.get("effects") or []
    return [e for e in effects if e.get("type") != "ac_bonus" and not _miss_dependent(e)] if spec.get("ignores_ac_reactions") else effects


def _state_effects(engine: Any, actor: Any, row: dict[str, Any]) -> list[Any]:
    """Leave "only_if_zero" branches intact until damage settles; expand other "if_state" branches now."""
    from .typed_executor import state_holds

    return [inner for effect in row.get("effects") or []
            for inner in (([effect] if effect.get("type") != "if_state" or effect.get("only_if_zero") else
                           effect["effects"] if state_holds(engine, actor, effect, [actor], None) else effect.get("otherwise") or [])
                          if isinstance(effect, dict) else [effect])]


def _ac_amount(engine: Any, actor: Any, row: dict[str, Any], effect: dict[str, Any]) -> int:
    """An ac_bonus effect's amount: the parser's fixed "amount", else flat/dice/formula ("+ your Proficiency
    Bonus": a PB AC bonus counted as 0)."""
    return int(effect["amount"]) if effect.get("amount") else _generic_amount(engine, actor, row, effect)


# A natural 20 always hits (2024 D&D rules): nothing may turn THAT attack
# into a miss, so a reaction is pointless on a critical when every one of its typed effects only
# changes the hit/miss comparison. Two effect types do exactly that and nothing else: an ``ac_bonus``
# on the reactor, and an ``attack_modifier`` penalty against the attacker (a one-off correction to the
# roll that already happened -- the same correction on the other side of the ledger). Everything else
# a reaction can carry -- a ``damage_modifier`` reduction, a condition, a mark, a retaliation, a
# resource, a movement -- still does its work on a critical hit and is offered normally.
#
# This is read off each row's own typed effects, never off a name or an ability id, so a new reaction
# is classified correctly the moment it is typed, and an ability whose printed rule changes needs no
# code change here. Among the shipped authority this is what separates the two rows that genuinely
# change behaviour on a critical (Qi Armor and Brigandine Robe Scripture, whose sole effect is the AC
# bonus) from everything else -- including Parry and Riposte, a pure damage_modifier.
_CRITICAL_ONLY_HIT_MISS_TYPES = ("ac_bonus",)


def _miss_dependent(effect: Any) -> bool:
    """Whether ``effect`` only happens if the attack it rides on misses.

    ``only_if_miss`` is the typed flag for a rider printed as a consequence of the miss: "If this
    causes the attack to miss, you may move 5 feet without provoking Opportunity Attacks" (Cauldron
    Guard, Weapon Guard, High Branch Guard). It is a general per-effect flag in the same shape as
    ``only_if_zero`` (Iron Forearm Guard: "if this reduces the damage to 0"), so any ability whose
    printed rider depends on the miss carries it in its own typed data and needs no code change here.

    It matters on a critical: a natural 20 cannot miss, so such a rider never runs there, whatever
    else the same reaction row carries.
    """
    return bool(isinstance(effect, dict) and effect.get("only_if_miss"))


def _changes_hit_miss_only(row: dict[str, Any]) -> bool:
    """Whether ``row`` can do nothing on an already-landed attack except try to make it a miss.

    True when the row has at least one typed effect and every one of them is an ``ac_bonus``, a
    penalty ``attack_modifier`` aimed at the attacker, or an ``only_if_miss`` rider. A row with no
    typed effects at all cannot change the comparison either, so it counts as well: it has nothing
    left to offer on a critical. Any other effect type -- a reduction, a condition, a retaliation --
    makes this False, and the row is then offered on a natural 20 like it is on any other hit.
    """
    effects = [e for e in row.get("effects") or [] if isinstance(e, dict)]
    if not effects:
        return True  # nothing typed to do, so nothing to do about a hit that already landed
    for effect in effects:
        if _miss_dependent(effect):
            continue  # its own printed rule waits for a miss, which a critical never is
        if effect.get("type") in _CRITICAL_ONLY_HIT_MISS_TYPES:
            continue
        if effect.get("type") == "attack_modifier" and effect.get("applies_to") == "attacker":
            continue
        return False  # this effect still means something on a critical hit
    return True


def _skipped_by_critical(natural: int | None, row: dict[str, Any], threshold: int = 20) -> bool:
    """The ONE natural-20 guard for a generic "hit"/"ally_hit" row, narrowed from the old blanket skip.

    ``row`` is the reaction being considered. A critical cannot be turned into a miss, so a row whose
    effects only move that comparison -- or whose only other rider is printed to follow the miss -- is
    skipped and its Reaction is saved; a row that reduces the damage, adds a condition or retaliates
    is offered as normal. Classification is by typed effect (see ``_changes_hit_miss_only``), not by
    ability name.

    Every path asks this same question and must get the same answer: whether the reaction may be
    offered now (``on_attack_hit`` and ``_offer_ally_hit``), and whether a higher-ranked reaction could
    still answer this attack, so that a row that cannot act never suppresses a lower-ranked one that
    can (``_answer_ready``). ``natural`` is None before the roll, where nothing is known yet.
    """
    return natural is not None and natural >= threshold and _changes_hit_miss_only(row)


def _attack_name(spec: dict[str, Any]) -> str:
    """The name of the attack a rider is answering, in the words the table shows.

    The engine records it on the attack spec when it rolls the packet (attack_name, from
    combat/history_text.history_name); nothing here guesses from the creature.
    """
    return str(spec.get("attack_name") or spec.get("action_name") or "")


def _remaining_rider_effects(row: dict[str, Any], *, hit_after: bool, spent: list[Any] = ()) -> list[dict[str, Any]]:
    """The effects a hit reaction still has to run once it has been paid for.

    Dropped are the effects the checkpoint applied itself -- ``spent`` (the attack penalty, the damage
    reduction it parked, any ``only_if_zero`` effect it is holding for the reduced amount), the AC
    bonus, and a penalty ``attack_modifier`` aimed at the attacker. ``hit_after`` is whether the attack
    still lands after the reaction's own AC bonus and penalty.

    An ``only_if_miss`` rider is printed as a consequence of the miss -- "If this causes the attack to
    miss, you may move 5 feet without provoking Opportunity Attacks" -- so it is held back whenever the
    attack still lands, and in particular on a critical, which can never miss. Everything else the row
    carries still runs there, which is the point: on a natural 20 the damage reduction, the condition
    and the retaliation are worth the Reaction even though the AC bonus and the step are not.

    Shared by the self path (``on_attack_hit``) and the ally path (``_offer_ally_hit``) so both read
    one contract.
    """
    return [e for e in row.get("effects") or []
            if not (isinstance(e, dict)
                    and (e in spent
                         or e.get("type") == "ac_bonus"
                         or (e.get("type") == "attack_modifier" and e.get("applies_to") == "attacker")
                         or (hit_after and _miss_dependent(e))))]


def offer_critical_hit(engine: Any, attacker: Any, target: Any) -> bool:
    """Offer a finalized critical after native range and cancellation checks; whether it stays critical.

    Ordinary hit reactions must not publish this trigger early: a critical can
    be cancelled, or an expanded critical range can produce one below 20.
    """
    from .typed_executor import condition_immune

    if condition_immune(engine, target, "critical_hit"):  # "Immunity to ... critical hits": it stays an ordinary hit
        return False
    for reactor, row in [(target, row) for row in _ordered_generic_rows(engine, target.entity_id, "critical_hit")] + [
            (ally, row) for ally in _ally_candidates(engine, target) for row in _ordered_generic_rows(engine, ally.entity_id, "ally_critical_hit")]:
        if not (_subject_ok(engine, target, attacker, row) if reactor is target else _ally_row_ok(engine, reactor, attacker, target, row)):
            continue  # not answerable (denied, Silenced, mark, reach), or kept for a marked creature
        with _row_guard(engine, reactor, attacker, row):
            if not _can_trigger(engine, reactor, row) or not _generic_affordable(engine, reactor, row) or not _generic_in_range(engine, reactor, attacker if reactor is target else target, row, subject=target, source=attacker):
                continue
            if not _consent(engine, row, reactor, "ATTACK_HIT_BEFORE_DAMAGE", trigger={
                    "actor_id": attacker.entity_id, "target_id": target.entity_id}):
                continue  # "Ask me": the player passed
            with _reaction_activation(engine, reactor, attacker, row) as permitted:
                if not permitted:
                    continue
                _open(engine, row, reactor, (attacker.entity_id,), "ATTACK_HIT_BEFORE_DAMAGE", {"critical": True})
                if not _spend_generic(engine, reactor, row):
                    continue
                spend_reaction(engine, reactor, row)
                _run_generic_effects(engine, reactor, attacker, row, row.get("effects") or [])
                engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=reactor.entity_id, target_ids=(attacker.entity_id,),
                                     payload={"checkpoint": "ATTACK_HIT_BEFORE_DAMAGE", "critical": True, "hit_after_recheck": True})
                return not any(e.get("type") == "critical_becomes_normal" for e in row.get("effects") or [])
    return True


def _arrival_reduction(engine, actor, protected, row, part):
    """A Reaction's ``per_arrival`` lets creatures move before the hit settles, in the same range as
    the reaction. Each completed move adds its formula to the reduction, up to ``most`` arrivals."""
    from .event_filters import widest
    from .typed_executor import run_effects
    from .zones import sync_inside

    ctx = generic_reaction_context(engine, actor, protected, row, getattr(engine, "_active_intent", None))
    ctx.damage_cache["arrivals"] = set()
    reach = widest(engine, actor, row["where"], "within_ft")
    run_effects(ctx, [{**part["move"], "range_ft": reach}])
    if not (arrived := ctx.damage_cache["arrivals"]):
        return 0
    sync_inside(engine, row["feature_id"])
    return min(len(arrived), part["most"]) * ctx.formula(part["formula"])


def _offer_ally_hit(engine: Any, target: Any, attacker: Any, spec: dict[str, Any], total: int, natural: int, effective_ac: int, *, correct_ac_miss=None, replace_ac_miss=None) -> tuple[int, bool]:
    """ally_hit: another active fighter on the target's team spends its own
    Reaction to protect the target -- an AC bonus or an attack_modifier penalty on the attacker can
    still flip this hit into a miss; other effects (e.g. a counter) run against the attacker."""
    ranged = spec.get("range_ft") is not None and int(spec.get("range_ft") or 0) > 5
    for bystander in _ally_candidates(engine, target):
        for row in _ordered_generic_rows(engine, bystander.entity_id, "ally_hit"):
            if not _ally_row_ok(engine, bystander, attacker, target, row):
                continue  # not this creature's reaction to make (team, mark, reach), or kept for a marked creature
            outcome = None
            with _row_guard(engine, bystander, attacker, row):
                if _skipped_by_critical(natural, row, int(spec.get("critical_threshold", 20))) or not _attack_ok(engine, bystander, row, attacker, target, spec, ranged) or not _can_trigger(engine, bystander, row):
                    continue
                if not _generic_affordable(engine, bystander, row) or not _generic_in_range(engine, bystander, target, row, subject=target, source=attacker):
                    continue
                penalty_effects = [e for e in row.get("effects") or []
                                   if isinstance(e, dict) and e.get("type") == "attack_modifier" and e.get("applies_to") == "attacker"]
                ac_amount = sum(_ac_amount(engine, bystander, row, e) for e in _attack_ac(spec, row)
                                if isinstance(e, dict) and e.get("type") == "ac_bonus")
                penalty = sum(_generic_amount(engine, bystander, row, e) for e in penalty_effects)
                reduction_effects = [e for e in row.get("effects") or [] if isinstance(e, dict)
                                     and e.get("type") == "damage_modifier" and not e.get("half")
                                     and (not e.get("protected_if") or _protected_if(engine, bystander, target, e["protected_if"]))]
                reduction = sum(_generic_amount(engine, bystander, row, e) for e in reduction_effects)
                prevention = ac_amount + penalty
                lodged = None
                for effect in penalty_effects:
                    if mark := effect.get("miss_with"):
                        from .mark_limits import _mark
                        lodged = _mark(bystander, attacker, mark).data.get("lodged")
                if not lodged and prevention and not reduction and natural < int(spec.get("critical_threshold", 20)) and total >= effective_ac + prevention:
                    continue  # would not flip this hit; not worth spending yet (on a
                    # critical nothing can, so a row with any other effect is still offered)
                if not _consent(engine, row, bystander, "ATTACK_HIT_BEFORE_DAMAGE", trigger={
                        "actor_id": attacker.entity_id, "target_id": target.entity_id,
                        "source_id": spec.get("source_definition_id"), "action_name": spec.get("action_name")}):
                    continue  # "Ask me": the player passed
                with _reaction_activation(engine, bystander, attacker, row) as permitted:
                    if not permitted:
                        continue
                    _open(engine, row, bystander, (attacker.entity_id, target.entity_id), "ATTACK_HIT_BEFORE_DAMAGE", {"protects": target.entity_id})
                    ac_amount = reaction_defense_amount(engine, bystander, row, ac_amount)
                    reduction = reaction_defense_amount(engine, bystander, row, reduction)
                    prevention = ac_amount + penalty
                    if not _spend_generic(engine, bystander, row):
                        continue
                    spend_reaction(engine, bystander, row)
                    move = wheel_moves.answer(engine, bystander, row, target)
                    if part := row.get("per_arrival"):
                        before = engine._ac_modifier(target)
                        reduction += _arrival_reduction(engine, bystander, target, row, part)
                        prevention += engine._ac_modifier(target) - before
                    _keep_ac(engine, target, row, ac_amount)
                    new_ac = effective_ac + prevention
                    hit_after = (natural >= int(spec.get("critical_threshold", 20)) or total >= new_ac
                                 if prevention else True)
                    if hit_after:
                        park(target, attacker.entity_id, reduction, row['feature_id'], engine=engine, reactor_id=bystander.entity_id)
                        if row.get("brace"):
                            wheel_moves.brace(engine, bystander, target, attacker, row)
                    wheel_moves.finish(*move)
                    miss_only = [e for e in row.get("effects") or [] if _miss_dependent(e)]
                    from .paid_relocation import capture
                    receipt = capture(engine)
                    rest = _remaining_rider_effects(row, hit_after=hit_after, spent=[*penalty_effects, *reduction_effects, *miss_only])
                    if lodged:
                        hit_after = False
                        rest.append({"type": "recover_weapon", "weapon": lodged})
                    stood = target.position
                    _run_generic_effects(engine, bystander, attacker, row, rest, protects=target,
                                         triggering_action=_attack_name(spec), attack_spec=spec)
                    hit_after = not _escaped(engine, attacker, target, spec, stood) and hit_after
                    engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=bystander.entity_id, target_ids=(attacker.entity_id,),
                                         payload={"checkpoint": "ATTACK_HIT_BEFORE_DAMAGE", "ac_bonus": ac_amount, "attack_penalty": penalty,
                                              "new_ac": new_ac, "hit_after_recheck": hit_after, "protects": target.entity_id,
                                              **({"pending_damage_reduction": reduction} if reduction else {})})
                    outcome = (new_ac, hit_after)  # correct the miss after the paid Reaction scope exits
            if outcome is None:
                continue
            new_ac, hit_after = outcome
            if not hit_after:
                from .attack_outcomes import correct_ac_defense
                total, restored = correct_ac_defense(total, new_ac, natural, spec, correct_ac_miss)
                if restored:
                    effective_ac = new_ac
                    continue
                if replace_ac_miss and replace_ac_miss(total, new_ac):
                    effective_ac = new_ac
                    continue
                from .paid_relocation import causal_scope
                with causal_scope(engine, receipt):
                    _run_generic_effects(engine, bystander, attacker, row, miss_only, protects=target,
                                         triggering_action=_attack_name(spec), attack_spec=spec)
            return new_ac, hit_after
    return effective_ac, True


def _spec_reach(spec: dict[str, Any]) -> int:
    return max(int(spec.get("reach_ft") or 5), int(spec.get("range_ft") or 0))


def _escaped(engine: Any, attacker: Any, target: Any, spec: dict[str, Any], stood: Any) -> bool:
    """The Reaction just resolved undid the hit: it negated it, or moved the target out of the attack's reach or range."""
    pair = (attacker.entity_id, target.entity_id)
    if pair in engine._typed_negated:
        engine._typed_negated = engine._typed_negated - {pair}
        return True
    return target.position != stood and engine._distance_actor_to_actor(attacker, target) > _spec_reach(spec)


def _spec_ranged(spec: dict[str, Any]) -> bool:
    if "attack_is_ranged" in spec:
        return bool(spec["attack_is_ranged"])
    return spec.get("range_ft") is not None and int(spec.get("range_ft") or 0) > 5


def on_attack_hit(engine: Any, attacker: Any, target: Any, spec: dict[str, Any], total: int, natural: int, effective_ac: int, *, correct_ac_miss=None, replace_ac_miss=None) -> tuple[int, bool]:
    """Checkpoint ATTACK_HIT_BEFORE_DAMAGE: an AC reaction that turns the hit into a miss.

    Whenever one of them raises the AC above what the roll was made against, this publishes that one receipt
    (``combat/attack_outcomes.record_attack_outcome``) so a reader can ask what the attack really faced without knowing
    which kind of defence answered: a typed reaction row or an armor_class modifier. Laughing Theft of Timing is the
    first such reader. Nothing is written into the recorded fight, so a saved fight replays exactly as before.
    """
    from .attack_outcomes import record_attack_outcome

    from .paid_relocation import preserve_pending
    preserve_pending(engine, "_typed_pending_attack")
    outer_attack = engine._typed_pending_attack
    engine._typed_pending_attack = {"total": total, "attacker": attacker.entity_id, "target": target.entity_id, "action_name": _attack_name(spec),
                                    "bonus": int(spec.get("attack_bonus") or 0), "reach": _spec_reach(spec)}
    faced, hit = _on_attack_hit(engine, attacker, target, spec, total, natural, effective_ac, correct_ac_miss=correct_ac_miss, replace_ac_miss=replace_ac_miss)
    engine._typed_pending_attack = outer_attack
    if settled := spec.get("settled_roll"):
        natural, total = settled["roll"].natural_result, settled["roll"].total + settled["penalty"]
    if int(faced) > int(effective_ac):
        record_attack_outcome(engine, attacker, faced, spec.get("source_definition_id") or "")
    # After the Reactions have resolved, so their order is unchanged.
    if hit:  # a miss is published by on_attack_missed, after its own answers
        on_event(engine, {"kind": "hit", "actor": attacker, "subject": target, "attack_spec": spec, "amount": total, "source_id": spec.get("source_definition_id"),
                          "ranged": _spec_ranged(spec),
                          "critical": natural >= int(spec.get("critical_threshold", 20))})
    return faced, hit


def _qualified_ac(engine: Any, attacker: Any, target: Any, spec: dict[str, Any], as_reaction: bool, opportunity: bool = False) -> tuple[int, list[Any], str]:
    """The AC that counts only against ranged (or only melee, or only weapon) attacks, or against those made as Reactions or as Opportunity Attacks (typed_executor.ac_field),
    what gives it, and its field."""
    from .creature_types import matches
    from .event_filters import WEAPON_ATTACKS
    from .typed_executor import _condition_rule_amount, condition_rules
    field = "armor_class_vs_ranged" if _spec_ranged(spec) else "armor_class_vs_melee"
    fields = {field, *(["armor_class_vs_reactions"] if as_reaction else []), *(["armor_class_vs_opportunity"] if opportunity else []),
              *(["armor_class_vs_weapons"] if WEAPON_ATTACKS & _source_attack_kinds(_typed(engine, spec.get("source_definition_id"))) else [])}
    guards = [m for m in target.modifiers.values() if m.target_field in fields and m.operation == "ADD"]
    from .typed_executor import bears_mark
    against = sum(guard["bonus"] for rule in condition_rules(target) if (guard := rule.get("ac_against"))
                  and (bears_mark(attacker, guard["owner"], guard["marked"]) if "marked" in guard else matches(attacker, guard["kinds"], target)))
    return sum(int(m.value) for m in guards) + _condition_rule_amount(target, field) + against, guards, field


def _on_attack_hit(engine: Any, attacker: Any, target: Any, spec: dict[str, Any], total: int, natural: int, effective_ac: int, *, correct_ac_miss=None, replace_ac_miss=None) -> tuple[int, bool]:
    """The checkpoint's own pipeline (see ``on_attack_hit``). A hit_ac with "ranged_only": true keeps that restriction after the hit."""
    from .activation_payments import reaction_completed
    from .attack_outcomes import correct_ac_defense
    _expire_marks(engine)
    target.turn_flags.pop("brace", None)
    ranged = _spec_ranged(spec)
    qualified, guards, field = _qualified_ac(engine, attacker, target, spec, engine.state.current_actor_id != attacker.entity_id, current_opportunity_attacker(engine) == attacker.entity_id)
    if qualified and natural < int(spec.get("critical_threshold", 20)):
        effective_ac += qualified
        if total < effective_ac:
            engine._append_event("PASSIVE_TRIGGERED", guards[0].source_definition_id if guards else "system:" + field, actor_id=target.entity_id, target_ids=(attacker.entity_id,),
                                 payload={"ac_bonus": qualified, "against": "ranged" if ranged else "melee",
                                          "new_ac": effective_ac, "hit_after_recheck": False})
            total, restored = correct_ac_defense(total, effective_ac, natural, spec, correct_ac_miss)
            if not restored:
                if replace_ac_miss and replace_ac_miss(total, effective_ac):
                    # An outcome replacement answers this defense only. Let
                    # later defense providers and reactions reach their normal
                    # checkpoints before damage is committed.
                    pass
                else:
                    return effective_ac, False
    from .typed_executor import hit_states

    hit_states(engine, attacker, target, spec, total, natural, effective_ac)  # the rider states present at this hit
    for held in target.conditions.values():
        rule = held.data.get("rule", {})
        if guard := rule.pop("next_guard", None):
            owner = engine.state.actors[held.source_actor_id]
            amount = _generic_amount(engine, owner, {"feature_id": held.source_definition_id, "numbers": rule["numbers"]}, guard)
            park(target, attacker.entity_id, amount, held.source_definition_id, engine=engine, reactor_id=owner.entity_id)
    hit_info = {"ranged": ranged, "total": total, "effective_ac": effective_ac, "natural": natural, "critical_threshold": int(spec.get("critical_threshold", 20))}
    for row in _rows(engine, target.entity_id, "hit_ac"):
        if not _subject_ok(engine, target, attacker, row):
            continue  # not answerable (denied, Silenced, mark, reach), or kept for a marked creature
        if grant := no_cost(engine, target, row):
            row = {**row, "cost": 0, "waiver": grant}
        if (row.get("ranged_only") and not ranged) or natural >= int(spec.get("critical_threshold", 20)) or not _can_react(engine, target, row):
            continue
        if not _holds(engine, target, row["resource_id"], row["cost"]) or total >= effective_ac + row["ac"]:
            continue  # unaffordable, or it would still hit
        if _outranked(engine, target, attacker, row, 1, hit_info):
            continue  # the owner's order: a more important reaction can still answer this attack
        if not _consent(engine, row, target, "ATTACK_HIT_BEFORE_DAMAGE", trigger={
                "actor_id": attacker.entity_id, "target_id": target.entity_id,
                "source_id": spec.get("source_definition_id"), "action_name": spec.get("action_name")}):
            continue  # "Ask me": the player passed
        from .paid_relocation import activation as relocation_activation

        with reaction_dispatch(), reaction_resolution(engine, target, row["feature_id"], independent=True):
            _open(engine, row, target, (attacker.entity_id,), "ATTACK_HIT_BEFORE_DAMAGE")
            engine._spend_resource(target, row["resource_id"], row["cost"], row["feature_id"])
            _spend_once(engine, target, row)
            spend_reaction(engine, target, row, notify=False)
            if not reaction_completed(engine, target, row["feature_id"]):
                continue
            _notify_reaction_committed(engine, target, row)
            ac_amount = reaction_defense_amount(engine, target, row, row["ac"])
            engine._add_modifier(target, row["feature_id"], field if row.get("ranged_only") else "armor_class", "ADD", ac_amount, "SELF", expires_on="START_OF_SELF_NEXT_TURN")
            effective_ac += ac_amount
            engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=target.entity_id, target_ids=(attacker.entity_id,),
                                 payload={"checkpoint": "ATTACK_HIT_BEFORE_DAMAGE", "ac_bonus": ac_amount, "new_ac": effective_ac, "hit_after_recheck": total >= effective_ac})
            if total >= effective_ac:
                continue
            total, restored = correct_ac_defense(total, effective_ac, natural, spec, correct_ac_miss)
            if not restored:
                if replace_ac_miss and replace_ac_miss(total, effective_ac):
                    continue
                return effective_ac, False
    for row in _ordered_generic_rows(engine, target.entity_id, "hit"):
        outcome = None
        with _row_guard(engine, target, attacker, row):
            if _skipped_by_critical(natural, row, int(spec.get("critical_threshold", 20))) or not _attack_ok(engine, target, row, attacker, target, spec, ranged) or not _can_trigger(engine, target, row):
                continue
            if not _generic_affordable(engine, target, row) or not _generic_in_range(engine, target, attacker, row, subject=target, source=attacker):
                continue
            if not _subject_ok(engine, target, attacker, row):
                continue
            row = {**row, "effects": _state_effects(engine, target, row)}
            ac_amount = 0
            # An attack_modifier penalty against the attacker has the same effect on
            # this hit/miss comparison as raising the target's AC by the same amount, but it is a one-off
            # correction to the roll that already happened, not a lasting AC buff, so it is never persisted
            # the way ac_bonus is (engine._add_modifier below).
            penalty_effects = [e for e in row.get("effects") or []
                               if isinstance(e, dict) and e.get("type") == "attack_modifier" and e.get("applies_to") == "attacker"]
            for effect in _attack_ac(spec, row):
                if isinstance(effect, dict) and effect.get("type") == "ac_bonus":
                    ac_amount += _ac_amount(engine, target, row, effect)
            penalty = sum(_generic_amount(engine, target, row, e) for e in penalty_effects)
            prevention = ac_amount + penalty
            # A "hit"-kind reduction (Haft Guard, Collapse Into Victory, False Fall True Escape):
            # the trigger is "hits you", but there is no damage to reduce yet at
            # this checkpoint, so the amount is parked on the target and picked up by the very next
            # on_damage call for this same attacker (typed_hit_reduction flag below).
            reduction_effects = [e for e in row.get("effects") or []
                                 if isinstance(e, dict) and e.get("type") == "damage_modifier" and (
                                     e.get("applies_to", "self") == "self" or
                                     row.get("includes_self") and e.get("applies_to") == "ally")]
            if (not _asking(engine, target, row) and prevention and not reduction_effects
                    and natural < int(spec.get("critical_threshold", 20)) and total >= effective_ac + prevention):
                continue  # would not flip this hit; not worth spending yet (on a critical nothing can,
                # so a row that also reduces damage or adds an effect is still worth its Reaction)
            if "priority" in row:
                if _outranked(engine, target, attacker, row, 1, {**hit_info, "effective_ac": effective_ac, "total": total}):
                    continue  # the owner's order: a more important reaction can still answer this attack
            elif (not prevention and not reduction_effects and not row.get("free") and not _asking(engine, target, row)
                  and not any(e.get("type") == "avert_hit" for e in row["effects"])
                  and _damage_answer_ready(engine, target, attacker)):
                continue  # Auto: an answer that neither turns the hit into a miss nor reduces it waits for the soak
            reroll = any(e.get("reroll_with") for e in reduction_effects)
            def roll_reduction():
                return sum(_generic_amount(engine, target, row, e) for e in reduction_effects if not e.get("after_roll"))

            reduction = 0 if reroll else roll_reduction()
            if not _consent(engine, row, target, "ATTACK_HIT_BEFORE_DAMAGE", trigger={
                    "actor_id": attacker.entity_id, "target_id": target.entity_id,
                    "source_id": spec.get("source_definition_id"), "action_name": spec.get("action_name")}):
                continue  # "Ask me": the player passed
            with _reaction_activation(engine, target, attacker, row) as permitted:
                if not permitted:
                    continue
                _open(engine, row, target, (attacker.entity_id,), "ATTACK_HIT_BEFORE_DAMAGE")
                ac_amount = reaction_defense_amount(engine, target, row, ac_amount)
                reduction = reaction_defense_amount(engine, target, row, reduction)
                prevention = ac_amount + penalty
                if not _spend_generic(engine, target, row):
                    continue
                spend_reaction(engine, target, row)
                move = wheel_moves.answer(engine, target, row, attacker)
                _keep_ac(engine, target, row, ac_amount)
                if reroll:
                    roll = engine.roller.d20(modifier=total - natural, actor_id=attacker.entity_id,
                                             reason=spec["settled_roll"]["roll"].reason, mode="DISADVANTAGE")
                    engine._record_roll(roll)
                    spec["settled_roll"] = {"roll": roll, "penalty": 0}
                    spec["attack_roll_id"], spec["attack_natural_result"] = roll.roll_id, roll.natural_result
                    total, natural = roll.total, roll.natural_result
                new_ac = effective_ac + prevention
                hit_after = (natural >= int(spec.get("critical_threshold", 20)) or total >= new_ac
                             if prevention else True)
                if reroll:
                    hit_after = critical_hits(natural, total, new_ac, int(spec.get("critical_threshold", 20)))
                    if hit_after:
                        reduction = roll_reduction()
                additional = []
                after_save = any(e.get("attacker_save") for e in row["effects"])
                if hit_after:
                    for effect in reduction_effects:
                        if effect.get("after_roll"):
                            amount, choices = _added_reduction(engine, target, row, effect, reduction)
                            reduction += amount
                            additional.extend(choices)
                    if not after_save:
                        park(target, attacker.entity_id, reduction, row['feature_id'], engine=engine)
                    if row.get("brace"):
                        wheel_moves.brace(engine, target, target, attacker, row)
                # Only damage resolution knows whether this reduction prevented the whole hit.
                zero_only = [e for e in row.get("effects") or [] if isinstance(e, dict) and e.get("only_if_zero")]
                miss_only = [e for e in row.get("effects") or [] if _miss_dependent(e)]
                from .paid_relocation import capture
                receipt = capture(engine)
                rest = _remaining_rider_effects(row, hit_after=hit_after, spent=[*penalty_effects, *reduction_effects, *zero_only, *miss_only])
                rest.extend(additional)
                stood = target.position
                _run_generic_effects(engine, target, attacker, row, rest, triggering_action=_attack_name(spec), attack_spec=spec)
                wheel_moves.finish(*move)
                hit_after = not _escaped(engine, attacker, target, spec, stood) and hit_after
                if hit_after and after_save:
                    park(target, attacker.entity_id, reduction, row["feature_id"], engine=engine)
                if zero_only and hit_after:
                    from .paid_relocation import retain_effect

                    zero_key = f"typed_hit_zero_effects:{attacker.entity_id}"
                    deferred = copy.deepcopy(zero_only)
                    for effect in deferred:
                        retain_effect(engine, effect, receipt)
                    target.turn_flags[zero_key] = [*(target.turn_flags.get(zero_key) or []), {"row": row, "effects": deferred}]
                engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=target.entity_id, target_ids=(attacker.entity_id,),
                                     payload={"checkpoint": "ATTACK_HIT_BEFORE_DAMAGE", "ac_bonus": ac_amount, "attack_penalty": penalty,
                                              "new_ac": new_ac, "hit_after_recheck": hit_after, "pending_damage_reduction": reduction,
                                              **({"reroll": roll.model_dump(mode="json")} if reroll else {})})
                outcome = (new_ac, hit_after)  # correct the miss after the paid Reaction scope exits
        if outcome is None:
            continue
        new_ac, hit_after = outcome
        if not hit_after:
            total, restored = correct_ac_defense(total, new_ac, natural, spec, correct_ac_miss)
            if restored:
                effective_ac = new_ac
                continue
            if replace_ac_miss and replace_ac_miss(total, new_ac):
                effective_ac = new_ac
                continue
            from .paid_relocation import causal_scope
            with causal_scope(engine, receipt):
                _run_generic_effects(engine, target, attacker, row, miss_only, triggering_action=_attack_name(spec), attack_spec=spec)
        return new_ac, hit_after
    return _offer_ally_hit(engine, target, attacker, spec, total, natural, effective_ac,
                          correct_ac_miss=correct_ac_miss, replace_ac_miss=replace_ac_miss)


def _protected_if(engine: Any, reactor: Any, who: Any, want: dict[str, Any]) -> bool:
    from .typed_executor import bears_mark, mark_condition_id

    if "resists" in want:  # it already takes less of the damage that is coming
        return (damage_factor(engine, who, str(engine._typed_pending_damage_type).upper(), None, None) < 1) == want["resists"]
    marks = {mark_condition_id(name, reactor.entity_id) for name in want.get("marks") or []}
    from .event_filters import _in_state

    if want.get("state") and _in_state(engine, reactor, who, want["state"]):  # what the protected creature stands beside, bears or is
        return True
    if (bool(want.get("bloodied")) and who.current_hp * 2 <= who.maximum_hp) or any(c.condition_id in marks for c in who.conditions.values()):
        return True
    # The packet about to land: the creature it lands on, or whoever dealt it ("source": a state as in event_filters).
    if want.get("below_half") or want.get("source"):
        from .effect_eligibility import holds
        from .pending_damage import current

        packet = current(engine)
        if packet is not None and packet.target_id == who.entity_id:
            source = engine.state.actors.get(packet.source_actor_id or "")
            return bool(want.get("below_half") and holds(who, "below_half")
                        or want.get("source") and source is not None and _in_state(engine, reactor, source, want["source"]))
    return False


def apply_declared_cover(engine, attacker, target, pending, cover, intent):
    """Settle protection already paid for at declaration against this recipient's defended hit."""
    owner, response = cover
    budget = []
    reduced, rest = _generic_damage_reduction(engine, owner, response, pending, protected=target,
                                               budget=budget, attacker=attacker, source_actor_id=attacker.entity_id)
    reduced, rest = _commit_damage_reduction_values(engine, owner, target, response, pending,
                                                     reduced, budget, rest, attacker)
    if owner is target:
        _run_generic_effects(engine, owner, attacker, response, rest, intent)
    return reduced


def _generic_damage_reduction(engine: Any, actor: Any, row: dict[str, Any], pending: int, protected: Any = None,
                              *, budget: list | None = None, attacker: Any = None,
                              source_actor_id: str | None = None) -> tuple[int, list[dict[str, Any]]]:
    """(reduced pending, remaining effects) for a "damaged"/"ally_damaged" row's resistance/immunity/
    damage_modifier/half_damage effects (shared by the self and ally-damaged paths):
    False-Image Guard, Momentum Guard, Furnace Guard and siblings all read "reduce that/the damage by
    <flat/dice/formula>", so a damage_modifier effect here is always a reduction, never a buff. A reduction row with
    "protected_if" ({"bloodied": bool, "marks": [the reactor's mark names], "below_half": bool,
    "source": a state}) counts only when the protected creature (the user, on the self path) is Bloodied, bears one
    of those marks (Blood Ward's "+PB if the protected creature is Bloodied or bears your Blood Thread"), or
    is below half its Hit Point maximum, or whoever dealt the damage is in the state (see _protected_if); rows without it are unchanged."""
    effects = _state_effects(engine, actor, row)  # what a state the reactor is in adds to the reduction
    who = protected if protected is not None else actor
    # General source-qualified defensive effects. A reaction may admit a
    # maintenance threat while its numeric reduction is limited to hostility.
    # The packet producer, never an action label, supplies that source fact.
    from .pending_damage import current
    packet = current(engine)
    effects = [e for e in effects if not (isinstance(e, dict) and e.get('hostile_source_only') is True)
               or bool(packet and packet.target_id == who.entity_id and packet.hostile)]
    effects = [e for e in effects if not (isinstance(e, dict) and e.get("protected_if")) or _protected_if(engine, actor, who, e["protected_if"])]
    pending_kind = str(getattr(engine, "_typed_pending_damage_type", None) or "").upper()
    # "Resistance to the triggering damage type"
    effects = [{**e, "damage_types": [pending_kind.lower()]} if isinstance(e, dict) and e.get("inherit_damage_type")
               and e.get("type") in ("resistance", "immunity") else e for e in effects]
    effects = json.loads(json.dumps(effects).replace("$triggering_type", pending_kind.lower()))  # ... kept for a later hit
    reduction_effects = [e for e in effects if isinstance(e, dict) and e.get("type") in ("resistance", "immunity", "damage_modifier", "half_damage", "defer_damage")]
    # A Resistance or Immunity that lasts is granted like any other effect; it covers this hit too when it names
    # its type and the creature does not already resist it (Resistance does not stack).
    lasting = [e for e in reduction_effects if e["type"] in ("resistance", "immunity")
               and e.get("duration") not in (None, "", "instant", "this_attack", "triggering_attack")]
    reduction_effects = [e for e in reduction_effects if e not in lasting]
    now = [e["type"] for e in lasting if pending_kind in [str(kind).upper() for kind in e.get("damage_types") or []]]
    if any(e["type"] == "resistance" for e in reduction_effects):
        now.append("resistance")
    if "resistance" in now and _defenses(engine, who, pending_kind, None, source_actor_id)["resist"]:
        now = [kind for kind in now if kind != "resistance"]
    holds = [e for e in effects if isinstance(e, dict) and e.get("type") == "hold_at_1hp"]
    # Iron Forearm Guard: "If this reduces the damage to 0, the attacker becomes Opened"
    # -- an effect flagged only_if_zero is held out of "rest" (so it never fires alongside a
    # nonzero reduction) and spliced back in below once the reduced amount is known to be exactly 0.
    zero_only = [e for e in effects if isinstance(e, dict) and e.get("only_if_zero")]
    rest = [e for e in effects if e not in reduction_effects and e not in holds and e not in zero_only]
    kinds = {e["type"] for e in reduction_effects}
    if "immunity" in kinds:
        reduced = 0
    elif any(e.get("half") for e in reduction_effects if e["type"] == "damage_modifier"):
        reduced = pending // 2  # "halve the damage" (R6)
    elif "damage_modifier" in kinds:
        # A reduction that names damage types adds only against those ("If the triggering damage is Necrotic, Radiant ...",
        # Dawn Ward).
        # One printed reduction is the sum of its addends, floored once at zero
        # (MGR-T14: "one signed ... sum ..., not one separately floored term per
        # addend"). Addends naming the same damage types are therefore one signed
        # quantity; separate type groups stay separate because each is a future
        # packet's own budget.
        groups: dict[tuple, int] = {}
        for e in reduction_effects:
            if e['type'] != 'damage_modifier' or e.get("after_roll"):
                continue
            raw = []
            # reaction_amount runs before the effect's type set is read: a provider
            # may narrow it (Swallow Hostile Power asks which one valid type it
            # reduces) and the committed budget must carry only that choice.
            _generic_amount(engine, actor, row, e, raw_terms=raw)
            if name := e.get("through_wall"):
                from .effect_cover import in_way, hit_points_left
                raw[0] = min(raw[0], hit_points_left(*in_way(engine, actor, attacker, protected or actor, name)))
            types = tuple(str(kind).upper() for kind in e.get('only_damage_types') or [])
            groups[types] = groups.get(types, 0) + raw[0]
            if types and set(e.get('or_from') or ()) & _delivered_as(engine):
                groups[()] = groups.get((), 0) + groups.pop(types)
        portions = [(max(0, total), types) for types, total in groups.items()]
        amount = sum(n for n, types in portions if not types or pending_kind in types)
        if budget is not None:
            budget.extend(portions)
        reduced = max(0, pending - amount)
        engine._typed_excess = max(0, amount - pending)  # "excess" in the answer's other effects
    elif "defer_damage" in kinds:  # what is taken off waits instead (_commit_damage_reduction_values)
        waits = reduction_effects[0]
        reduced = max(0, pending - _generic_amount(engine, actor, row, waits)) if waits.get("dice") else 0
    elif "half_damage" in kinds:
        reduced = pending // 2
    else:
        reduced = pending  # nothing numeric: still worth firing for its other effects (e.g. a condition, a counter)
    if now:
        reduced = 0 if "immunity" in now else reduced // 2
    if holds:
        # "drops to 1 HP instead of 0" (R6: The First Pact, The Wall That Remains, Borrowed Ending)
        who = protected if protected is not None else actor
        from .damage_allocation import maximum_packet_before_hp_floor
        from .hit_settlement import keep_standing
        source_id = source_actor_id or getattr(attacker, "entity_id", None)
        keep = kept_hp(holds[0], row.get("numbers"), who)
        cap = maximum_packet_before_hp_floor(engine, who, reduced, keep, source_id)
        reduced = min(reduced, cap)
        keep_standing(engine, who, keep)
        if keep > who.current_hp:
            rest = [*rest, holds[0]]  # already below the kept amount: the reaction itself lifts it there
    if reduced == 0:
        rest = [*rest, *zero_only]
    return reduced, rest


def outmatches(ctx: Any, source: Any) -> bool:
    """Whether a protection holds against ``source``: always, or against a higher Realm by a Cultivation Check against its Save DC."""
    from .on_hit_data import roll_aspect
    from .realm_bands import higher
    from .unmaking import cultivation_level

    if source is None or not higher(cultivation_level(ctx.engine, source), int(ctx.numbers.get("cl") or 1)):
        return True
    from .on_hit_data import trigger_dc
    dc, foe = trigger_dc(ctx, source)
    return roll_aspect(ctx, "Cultivation Check", dc, foe=foe).total >= dc


def _reduction_holds(engine, actor, source, row):
    """Check a reduction once at settlement, never while offering the Reaction or once per addend."""
    from .on_hit_data import roll_aspect, trigger_dc

    check = next((e["reduction_check"] for e in row.get("effects") or () if e.get("reduction_check")), None)
    if not check:
        return True
    if source is None:
        return False
    ctx = generic_reaction_context(engine, actor, source, row)
    dc, foe = trigger_dc(ctx, source)
    return roll_aspect(ctx, check, dc, foe=foe).total >= dc


def _added_reduction(engine, actor, row, effect, rolled):
    from .event_filters import _in_state
    from .save_context import pick
    extra = effect["after_roll"]
    if actor.resources[extra["pool"]] >= extra["cp"] and _in_state(engine, actor, actor, "grounded") and pick(
            engine, actor, "more_reduction", extra["label"], [extra["label"]], subject=actor,
            choose=f"Already reduced by {rolled}. Spend {extra['cp']} CP to drop Prone and roll again?"):
        engine._spend_resource(actor, extra["pool"], extra["cp"], row["feature_id"])
        return _generic_amount(engine, actor, row, effect), extra["effects"]
    return 0, []


def _commit_damage_reduction_values(engine, actor, protected, row, pending, reduced, budget, rest, attacker=None):
    """General scalar settlement after accepted reaction consent and payment.

    Query dice/terms are carried intact; no provider rerolls them. A newly zero
    result activates the same source-owned zero-result riders as the base path.
    """
    if not _reduction_holds(engine, actor, attacker, row):
        budget.clear()
        return pending, [e for e in rest if not e.get("of_prevented")]
    for effect in row.get("effects", ()):
        if effect.get("add_hit_die"):
            from .giving import hit_dice_left
            from .typed_executor import _spent_hit_dice
            from .save_context import pick
            donors = {a.entity_id: a.display_name for a in (actor, protected) if hit_dice_left(engine, a)}
            if donors and (paid := pick(engine, actor, "donor", row["name"], list(donors), labels=donors, subject=protected)):
                giver = engine.state.actors[paid[0]]
                ctx = generic_reaction_context(engine, actor, protected, row, engine._active_intent)
                reduced = max(0, reduced - _spent_hit_dice(ctx, {"hit_dice": 1}, giver, "HIT_DIE"))
                if giver is actor and protected is not actor:
                    rest.append(effect["add_hit_die"])
        if effect.get("counter_type"):
            if effect["counter_type"] == str(getattr(engine, "_typed_pending_damage_type", "")).lower():
                rest.append({"type": "damage", "applies_to": "attacker", "damage_types": [effect["return_type"]], "flat": pending-reduced})
            else:
                rest.extend(effect["otherwise"])
        if extra := effect.get("after_roll"):
            amount, choices = _added_reduction(engine, actor, row, effect, pending - reduced)
            budget.append((amount, ()))
            reduced = max(0, reduced - amount)
            rest.extend(choices)
    if row.get("share_hp") and reduced:
        from .save_context import pick
        from .gate2_engine import lose_hp
        amounts = [str(i) for i in range(min(actor.current_hp, reduced), 0, -1)]
        if amounts and (paid := pick(engine, actor, "share_hp", row["name"], amounts, subject=protected,
                                    choose="How many HP do you give up to reduce the damage?", automatic=False)):
            reduced -= lose_hp(engine, actor, int(paid[0]), row["feature_id"])
    if part := row.get("per_arrival"):
        if spec := part.get("recall"):
            from .save_context import pick
            from .summons import owned_by
            recall = next(effect for effect in rest if effect["type"] == "recall_creatures")
            pool = {b.entity_id: f"{b.display_name} at {b.position.x},{b.position.y}"
                    for b in owned_by(engine, actor.entity_id, recall["of"]) if b.active
                    and engine._distance_actor_to_actor(actor, b) <= spec["within_ft"]}
            selected = pick(engine, actor, "recall", row["name"], list(pool), subject=protected, labels=pool,
                            maximum=min(len(pool), spec["count"]), optional=False, choose=f"Recall up to {spec['count']}.")
            extra = sum(_generic_amount(engine, actor, row, part) for _ in selected)
            recall["selected"] = selected
            if extra >= reduced:
                rest.extend({**follow, "selected": selected} for follow in spec.get("on_zero", []))
        else:
            extra = _arrival_reduction(engine, actor, protected, row, part)
        budget.append((extra, ()))
        reduced = max(0, reduced - extra)
    if reduced < pending:
        reduced = max(0, reduced - support_added(engine, actor, protected, row["feature_id"], "damage_reduction", pending - reduced))
    reduced = max(0, reduced)
    if any(isinstance(e, dict) and e.get("higher_realm") == "contest" for e in row.get("effects") or []) and not outmatches(generic_reaction_context(engine, actor, attacker, row), attacker):
        reduced = pending // 2
    if reduced == 0:
        rest = [*rest, *(e for e in row.get('effects') or []
                         if isinstance(e, dict) and e.get('only_if_zero') and e not in rest)]
    for effect in row.get("effects") or []:
        if name := effect.get("through_wall"):
            from .effect_cover import in_way, damage_section
            damage_section(engine, *in_way(engine, actor, attacker, protected, name), pending - reduced, row["feature_id"], engine._typed_pending_damage_type)
    # "Return the damage prevented": take the actual, capped reduction, not another roll.
    rest = [{**e, "holds" if e["type"] == "state" else "flat": (pending - reduced) // e["of_prevented"]} if e.get("of_prevented") else e for e in rest]
    taker = next((e for e in rest if isinstance(e, dict) and e.get("type") == "summon_takes"), None)
    if taker:  # what was taken off lands on the reactor's own creature, all of it or half
        from .summons import nearest

        rest = [e for e in rest if e is not taker]
        share = (pending - reduced) // (2 if taker.get("half") else 1)
        engine._commit_damage(nearest(engine, actor, taker["summon"], protected, taker.get("within_ft")), share,
                              str(getattr(engine, "_typed_pending_damage_type", None) or "UNTYPED"), row["feature_id"], actor.entity_id,
                              None, reaction_depth=1, source_flags=("transferred",))
    if reduced < pending and (delay := next((e for e in row.get("effects") or [] if e.get("type") == "defer_damage"), None)):
        from .deferred_damage import defer
        if any(e.get("one_at_a_time") for e in row["effects"] if isinstance(e, dict)):  # what it held back before arrives first
            from .held_moments import release
            release(generic_reaction_context(engine, actor, attacker, row), {})
        defer(engine, actor if delay.get("applies_to") == "self" else protected, pending - reduced, row["feature_id"], actor.entity_id, row["name"])
    elif reduced < pending:
        on_amount(engine, {"kind": "damage_reduced", "actor": actor, "subject": protected, "amount": pending - reduced, "left": reduced,
                           "accepted": any(isinstance(e, dict) and e.get("type") == "redirect_damage_to_self" for e in row.get("effects") or []),
                           "source_id": row["feature_id"], "attacker": attacker, "dealt_by": getattr(engine, "_typed_pending_damage_by", None),
                           "damage_type": getattr(engine, "_typed_pending_damage_type", None)})
    return reduced, rest


def other_side(engine: Any, owner: Any, target: Any, row: dict[str, Any], taken_over: dict[str, Any]) -> Any | None:
    """Who takes the damage in the target's place with its own Reaction: the other bearer of the owner's mark, an enemy only if it
    fails the save."""
    from .action_geometry import marked_partner

    bearer = marked_partner(engine, owner.entity_id, taken_over["to_mark"], target)
    if bearer is None or not bearer.reaction_available:
        return None
    dc = int(row["numbers"]["save_dc"])
    if bearer.team_id != owner.team_id and engine._roll_save(bearer, taken_over["save"], dc, row["feature_id"]).total >= dc:
        return None
    bearer.reaction_available = False
    return bearer


def _offer_ally_damaged(engine: Any, target: Any, attacker: Any, pending: int, reaction_depth: int, source_actor_id: str | None) -> int:
    """ally_damaged: another active fighter on the target's team spends its own
    Reaction to reduce the target's pending damage (e.g. "You or an ally within 30 feet takes
    damage" Guard/Ward reactions -- 19 of the shipped authority's reactions use this exact phrasing).
    ``unreducible: true`` passes on the final share without a second reduction."""
    from .event_filters import _in_state

    for bystander in _ally_candidates(engine, target):
        for row in _ordered_generic_rows(engine, bystander.entity_id, "ally_damaged", attacker):
            if row.get("share_defense"):
                row = _shared_defense(engine, bystander, target, row)
            taken_over = next((e for e in row.get("effects") or [] if e.get("type") == "redirect_damage_to_self"), None)
            shared = taken_over and taken_over.get("shared") and engine._active_intent and _in_state(engine, bystander, target, taken_over["subject"])
            if shared:
                intent = engine._active_intent
                key = bystander.entity_id, row["feature_id"]
                groups = intent.__dict__.setdefault("_damage_groups", {})
                if key not in groups:
                    from . import needle
                    from .mark_limits import count
                    running = getattr(engine, "_typed_running", None)
                    party = running.damage_cache.get("_area_targets", running.targets) if running else [engine.state.actors[k] for k in intent.target_ids]
                    eligible = {a.entity_id: a.display_name for a in party if a is not bystander and a.team_id == bystander.team_id and _in_state(engine, bystander, a, taken_over["subject"])}
                    if len(eligible) > 1:
                        n = 1 + bystander.proficiency_bonus - count(engine, bystander, bystander, taken_over["instead"][0]["mark"])
                        chosen = needle.ask(engine, intent, needle.checkpoint_id(engine, "PROTECT", row["feature_id"], 1), bystander,
                                            "choice:needle.beauty_targets", list(eligible), labels=eligible, name=row["name"], minimum=0,
                                            maximum=min(n, len(eligible)), default_count=min(n, len(eligible)), allow_decline=True)
                        groups[key] = [chosen, 0]
                shared = key in groups
                if shared and target.entity_id not in groups[key][0]:
                    continue
            paid = shared and key in intent._shared_answers
            if shared:
                row = {**row, "free": True, "costs": [], "once": None, "where": taken_over["requires"]} if paid else {**row, "share_payment": True}
            if not _ally_row_ok(engine, bystander, attacker, target, row):
                continue  # not this creature's reaction to make (team, mark, reach), or kept for a marked creature
            with _row_guard(engine, bystander, attacker, row):
                if not _can_trigger(engine, bystander, row) or not _generic_affordable(engine, bystander, row) or not _generic_in_range(engine, bystander, target, row, subject=target, source=attacker):
                    continue
                if not _damage_ok(engine, bystander, row, attacker, target):
                    continue
                if taken_over and not paid and not _asking(engine, bystander, row) and bystander.current_hp <= target.current_hp:
                    continue  # a computer fighter takes the blow for a weaker ally only
                budget: list = []
                reduced, rest = _generic_damage_reduction(engine, bystander, row, pending, protected=target, budget=budget, attacker=attacker, source_actor_id=source_actor_id)
                attacker_ids = (source_actor_id,) if source_actor_id else ()
                if not shared and not _consent(engine, row, bystander, "DAMAGE_APPLICATION", trigger={
                        "actor_id": source_actor_id, "target_id": target.entity_id, "damage_amount": pending}):
                    continue  # "Ask me": the player passed
                with _reaction_activation(engine, bystander, attacker, row) as permitted:
                    if not permitted:
                        continue
                    _open(engine, row, bystander, attacker_ids, "DAMAGE_APPLICATION", {"pending_damage": pending, "protects": target.entity_id})
                    # Commit before consequences: taking the damage may drop the reactor.
                    if not _spend_generic(engine, bystander, row):
                        continue
                    spend_reaction(engine, bystander, row)
                    if self_guard := next((e.get("guard_self") for e in rest if e.get("guard_self")), None):
                        from .save_context import pick
                        if pick(engine, bystander, "guard", row["name"], ["Guard ally", "Guard myself"], subject=target,
                                optional=False, preferred=["Guard ally"]) == ["Guard myself"]:
                            _run_generic_effects(engine, bystander, attacker, row, self_guard)
                            return pending
                    if row.get("share_defense"):
                        _shared_defense(engine, bystander, target, row, commit=True)
                        rest = [e for e in rest if not _reduces_movement(e)]
                    move = wheel_moves.answer(engine, bystander, row, target)
                    reduced = reaction_damage_after_counters(engine, bystander, row, pending, reduced, budget,
                                                             protected=target, source_actor_id=source_actor_id)
                    if reduced:
                        rest = [e for e in rest if not isinstance(e, dict) or not e.get("only_if_zero")]
                    if taken_over:
                        if taken_over.get("before"):
                            _run_generic_effects(engine, bystander, attacker, row, taken_over["before"], protects=target)
                        share = pending // 2 if taken_over.get("half") else pending
                        reduced = pending - share
                    if paid:
                        rest.extend(taken_over["instead"])
                    if taken_over:  # "redirect all damage to yourself", or half of it
                        hurt = share // 2 if taken_over.get("resisted") else share
                        if shared:
                            group = groups[key]
                            group[1], hurt = max(group[1], hurt), max(0, hurt - group[1])
                        if taken_over.get("leaves"):  # "cannot be dropped below 1 HP by it"
                            hurt = min(hurt, max(0, bystander.current_hp + bystander.temporary_hp - taken_over["leaves"]))
                        bearer = bystander if not taken_over.get("to_mark") else other_side(engine, bystander, target, row, taken_over)
                        if bearer is None:
                            return pending
                        engine._commit_damage(bearer, hurt, str(getattr(engine, "_typed_pending_damage_type", None) or "UNTYPED"),
                                              row["feature_id"], source_actor_id or bystander.entity_id, None, reaction_depth=reaction_depth + 1,
                                              source_flags=("transferred", "unreducible") if taken_over.get("unreducible") else ("transferred",))
                    reduced, rest = _commit_damage_reduction_values(engine, bystander, target,
                        row, pending, reduced, budget, rest, attacker)
                    if move[1] and not reduced:
                        wheel_moves.counter(engine, bystander, target, row["feature_id"])
                    if move[1] and row.get("share_hp") and (ward := move[1][0].get("ally_shield")):
                        wheel_moves.protected(move[0], target, ward)
                    wheel_moves.finish(*move)
                    reduced = remember(engine, target, pending, reduced, budget, reactor_id=bystander.entity_id)
                    rest = _leave_for_after_hit(engine, bystander, source_actor_id, target, row, rest)
                    if _run_generic_effects(engine, bystander, attacker, row, rest, protects=target).typed.get("damage_undone"):
                        reduced = 0
                    engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=bystander.entity_id, target_ids=attacker_ids,
                                         payload={"checkpoint": "DAMAGE_APPLICATION", "reduction": pending - reduced, "pending_before": pending,
                                                  "pending_after": reduced, "reaction_depth": reaction_depth, "protects": target.entity_id})
                    return reduced
    return pending


def _death_prevention_denied(target: Any) -> bool:
    """Whether ``target`` may not benefit from anything that would keep it above 0 Hit Points.

    A printed clause rides its own condition as the rule ``death_prevention_denied`` (the rules row
    ``no_death_prevention``, combat/rules/typed_conditions.json), e.g. Death's No Return Edict: "cannot
    benefit from an effect that would prevent it from dropping to 0 HP".  General: any condition may
    carry the rule and a creature without one keeps every provider, so a fight saved before the rule
    existed replays unchanged.  Two paths read it here -- the ``would_drop`` plug-ins that shrink the
    pending damage, and the generic ``drop_to_zero``/``ally_drop_to_zero`` rows that would hold the
    creature at 1 Hit Point.  Forced movement and teleports carry no death-prevention provider.
    """
    return any(rule.get("death_prevention_denied") for rule in condition_rules(target))


def _keeps_above_zero(row: dict[str, Any]) -> bool:
    """Whether answering this reaction row would leave its creature above 0 Hit Points.

    The printed shapes that do that are "it drops to 1 Hit Point instead of 0" and Temporary Hit
    Points granted on the spot; the engine caps the damage with the same ``hold_at_1hp`` reading in
    ``_generic_damage_reduction``.  A row that only deals damage to the falling creature is not one of
    them, and still fires.
    """
    return any(isinstance(effect, dict) and effect.get("type") in ("hold_at_1hp", "temp_hp")
               for effect in row.get("effects") or [])


def _choose_zero_hp_replacer(engine: Any, target: Any, attacker: Any, rows: list[dict[str, Any]], denied: bool, pending: int,
                              source_definition_id: str | None = None, *, owner=None, allow_decline=False) -> list[dict[str, Any]]:
    """Blood Pump's printed rule -- "If several are available, choose one". When more than one
    replacer of this lethal hit is usable, the player picks which one resolves; the chosen row is offered first and the
    rest keep catalog order. With one usable row, or no active action to ask within, the order is unchanged."""
    from .needle import ask, checkpoint_id
    from .choice_presentation import action_context

    owner = owner or target
    usable = []
    for row in rows:
        if owner is target and not _subject_ok(engine, target, attacker, row):
            continue
        if denied and _keeps_above_zero(row):
            continue
        if _can_trigger(engine, owner, row) and _generic_affordable(engine, owner, row) and _damage_ok(engine, owner, row, attacker, target):
            usable.append(row)
    if len(usable) < 2:
        return rows
    options = [str(index) for index in range(len(usable))]
    names = [str(row.get("name") or row.get("feature_id") or row.get("consent_source_id") or "Replacer") for row in usable]
    from .decision_text import costs_text
    labels = {str(index): f"{name} (" + ("Reaction; " if not row.get("free") and row.get("reaction", True) else "")
              + (costs_text(row.get("costs")) or "no resource cost") + ")"
              for index, (name, row) in enumerate(zip(names, usable))}
    # Checklist 9: the prompt names the triggering attack (display name and attacker), read as action_context reads it.
    context = action_context(engine, attacker, source_definition_id or "", target)
    attack = f" with {context['action_name']}" if context["action_name"] else ""
    source = f" from {attacker.display_name}{attack}" if attacker is not None and getattr(attacker, "display_name", None) else ""
    picked = ask(engine, getattr(engine, "_active_intent", None), checkpoint_id(engine, "zero_hp_replacer", owner.entity_id),
                 owner, "choice:typed.zero_hp_replacer", options, labels=labels,
                 prompt=f"{target.display_name} would drop to 0 Hit Points{source} ({pending} damage). "
                        f"Several features can replace this: {', '.join(labels.values())}. Choose one.",
                 name="Drop to 0 Hit Points", target_id=target.entity_id, prompt_context=context,
                 allow_decline=allow_decline, preferred=["0"])
    if not picked and allow_decline:
        return []
    chosen = usable[int(picked[0])] if picked and picked[0].isdigit() and int(picked[0]) < len(usable) else usable[0]
    return [chosen, *[row for row in rows if row is not chosen]]


def _offer_drop_to_zero_or_bloodied(engine: Any, target: Any, attacker: Any, pending: int, reaction_depth: int, source_actor_id: str | None,
                                    source_definition_id: str | None = None, *, selected=None, selected_consented=False, defer_zero_hp=False) -> int:
    """drop_to_zero / bloodied: offered against the target's own current HP before
    Hit Points actually drop, e.g. a "refuse to fall" temp HP grant or damage reduction. bloodied only
    fires the turn it would newly cross the half-HP line, so it does not re-offer every hit once a
    fighter is already below half. A stay at 1 HP gives before_recovery before it resolves."""
    denied = _death_prevention_denied(target)
    from .damage_allocation import available_temporary_hp
    from .event_filters import fits
    # Damage removes Temporary HP before Hit Points, so both a zero-HP
    # replacement and a bloodied trigger must use the actual HP loss.
    available_temp = available_temporary_hp(engine, target, pending, source_actor_id)
    hp_loss = max(0, pending - available_temp)
    would_be = target.current_hp - hp_loss
    kind = None
    if would_be <= 0:
        kind = "drop_to_zero"
    elif target.current_hp > target.maximum_hp // 2 >= would_be:
        kind = "bloodied"
    if kind is None or (kind == "drop_to_zero" and defer_zero_hp):
        return pending
    ordered = _ordered_generic_rows(engine, target.entity_id, kind)
    if kind == "drop_to_zero" and selected is None:
        ordered = _choose_zero_hp_replacer(engine, target, attacker, ordered, denied, pending, source_definition_id)
    for row in ordered:
        if selected is not None and selected != (target.entity_id, row["feature_id"]):
            continue
        if not _subject_ok(engine, target, attacker, row):
            continue  # not answerable (denied, Silenced, mark, reach), or kept for a marked creature
        if denied and _keeps_above_zero(row):
            continue  # the creature may not benefit from anything that would keep it standing
        with _row_guard(engine, target, attacker, row):
            if not _can_trigger(engine, target, row) or not _generic_affordable(engine, target, row):
                continue
            if not _damage_ok(engine, target, row, attacker, target):
                continue
            budget: list = []
            reduced, rest = _generic_damage_reduction(engine, target, row, pending, budget=budget, attacker=attacker, source_actor_id=source_actor_id)
            attacker_ids = (source_actor_id,) if source_actor_id else ()
            if not selected_consented and not _consent(engine, row, target, "DAMAGE_APPLICATION", trigger={
                    "actor_id": source_actor_id, "target_id": target.entity_id, "damage_amount": pending}):
                continue  # "Ask me": the player passed
            if _keeps_above_zero(row):
                on_event(engine, {"kind": "before_recovery", "actor": target, "subject": target, "source_id": row["feature_id"]})
                if _death_prevention_denied(target):
                    continue
            with _reaction_activation(engine, target, attacker, row) as permitted:
                if not permitted:
                    continue
                _open(engine, row, target, attacker_ids, "DAMAGE_APPLICATION", {"pending_damage": pending, "kind": kind})
                reduced = reaction_damage_after_counters(engine, target, row, pending, reduced, budget,
                                                         source_actor_id=source_actor_id)
                if reduced:
                    rest = [e for e in rest if not isinstance(e, dict) or not e.get("only_if_zero")]
                if not _spend_generic(engine, target, row):
                    continue
                reduced, rest = _commit_damage_reduction_values(engine, target, target,
                    row, pending, reduced, budget, rest, attacker)
                reduced = remember(engine, target, pending, reduced, budget)
                spend_reaction(engine, target, row)
                rest = _leave_for_after_hit(engine, target, source_actor_id, target, row, rest)
                if _run_generic_effects(engine, target, attacker, row, rest).typed.get("damage_undone"):
                    reduced = 0
                engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=target.entity_id, target_ids=attacker_ids,
                                     payload={"checkpoint": "DAMAGE_APPLICATION", "kind": kind, "reduction": pending - reduced,
                                              "pending_before": pending, "pending_after": reduced, "reaction_depth": reaction_depth})
                return reduced
    if kind == "drop_to_zero":
        # R5: "you or an ally within 30 feet would drop to 0 HP" -- a Factory ally in range may answer before HP drops.
        for bystander in _ally_candidates(engine, target):
            for row in _ordered_generic_rows(engine, bystander.entity_id, "ally_drop_to_zero"):
                if selected is not None and selected != (bystander.entity_id, row['feature_id']):
                    continue
                if denied and _keeps_above_zero(row):
                    continue  # an ally cannot spend its Reaction to keep a creature that may not benefit from it
                with _row_guard(engine, bystander, attacker, row):
                    if not _ally_row_ok(engine, bystander, attacker, target, row) or not _can_trigger(engine, bystander, row) \
                            or row.get("where") and not fits(engine, bystander, row["where"], {"actor": attacker, "subject": target}):
                        continue
                    if not _generic_affordable(engine, bystander, row) or not _generic_in_range(engine, bystander, target, row, subject=target, source=attacker) or not _damage_ok(engine, bystander, row, attacker, target):
                        continue
                    if not _consent(engine, row, bystander, "DAMAGE_APPLICATION", trigger={
                            "actor_id": source_actor_id, "target_id": target.entity_id, "damage_amount": pending}):
                        continue
                    with _reaction_activation(engine, bystander, target, row) as permitted:
                        if not permitted:
                            continue
                        budget: list = []
                        reduced, rest = _generic_damage_reduction(engine, bystander, row, pending, protected=target, budget=budget, attacker=attacker, source_actor_id=source_actor_id)
                        _open(engine, row, bystander, (target.entity_id,), "DAMAGE_APPLICATION", {"pending_damage": pending, "kind": "ally_drop_to_zero"})
                        reduced = reaction_damage_after_counters(engine, bystander, row, pending, reduced, budget,
                                                                 protected=target, source_actor_id=source_actor_id)
                        if reduced:
                            rest = [e for e in rest if not isinstance(e, dict) or not e.get("only_if_zero")]
                        if not _spend_generic(engine, bystander, row):
                            continue
                        reduced, rest = _commit_damage_reduction_values(engine, bystander, target,
                            row, pending, reduced, budget, rest, attacker)
                        reduced = remember(engine, target, pending, reduced, budget, reactor_id=bystander.entity_id)
                        spend_reaction(engine, bystander, row)
                        rest = _leave_for_after_hit(engine, bystander, source_actor_id, target, row, rest)
                        _run_generic_effects(engine, bystander, target, row, rest, protects=target, doer=attacker)
                        engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=bystander.entity_id, target_ids=(target.entity_id,),
                                             payload={"checkpoint": "DAMAGE_APPLICATION", "kind": "ally_drop_to_zero", "pending_before": pending,
                                                      "pending_after": reduced, "reaction_depth": reaction_depth})
                        return reduced
    return pending


def on_damage_final(engine, target, pending, damage_type, source_id, source_actor_id, intent, *, reaction_depth=0):
    """Native final checkpoint: one chosen zero-HP response after all reductions.

    Eligibility/consent/payment remain on the ordinary typed reaction path.
    Unowned actors introduce no prompt or cost. Multiple available rows are
    presented together, never spent in registration order.
    """
    from .damage_allocation import maximum_packet_before_hp_floor
    from .damage_pipeline import replacement_allowed
    from .hit_settlement import left_standing
    kept = left_standing(engine, target)
    if target.current_hp and any(c.data.get("rule", {}).get("remain_at_one") for c in target.conditions.values()):
        kept = max(1, kept or 0)
    if kept is not None:
        pending = min(pending, maximum_packet_before_hp_floor(engine, target, pending, kept, source_actor_id))
    intent = intent or getattr(engine, "_active_intent", None)  # what a passive does (the end of a turn, an area) belongs to the act that is going on
    if intent is None or not replacement_allowed(engine, target, pending, source_actor_id,
                                                 source_id=source_id, damage_type=damage_type):
        return pending
    attacker = engine.state.actors.get(source_actor_id)
    previous = getattr(engine, '_typed_pending_damage_type', None)
    engine._typed_pending_damage_type = damage_type
    try:
        eligible = []
        for owner in (target, *_ally_candidates(engine, target)):
            kind = 'drop_to_zero' if owner is target else 'ally_drop_to_zero'
            for row in _ordered_generic_rows(engine, owner.entity_id, kind):
                if not _can_trigger(engine, owner, row) or not _generic_affordable(engine, owner, row):
                    continue
                if not _damage_ok(engine, owner, row, attacker, target):
                    continue
                if owner is target:
                    if not _subject_ok(engine, owner, attacker, row):
                        continue
                elif (not _ally_row_ok(engine, owner, attacker, target, row)
                      or not _generic_in_range(engine, owner, target, row, subject=target, source=attacker)):
                    continue
                eligible.append((owner, row))
        # Each creature controls only its own choices. A declined owner leaves
        # the window available to the next owner; one resolved row closes it.
        for owner in (target, *_ally_candidates(engine, target)):
            rows = [row for candidate, row in eligible if candidate.entity_id == owner.entity_id]
            if not rows:
                continue
            consented = False
            row = rows[0]
            if len(rows) > 1:
                choices = _choose_zero_hp_replacer(engine, target, attacker, rows,
                    _death_prevention_denied(target), pending, source_id, owner=owner, allow_decline=True)
                if not choices:
                    continue
                row = choices[0]
                consented = owner is target
            start = len(engine.events)
            reduced = _offer_drop_to_zero_or_bloodied(engine, target, attacker, pending, reaction_depth,
                source_actor_id, selected=(owner.entity_id, row['feature_id']),
                selected_consented=consented)
            if any(event.event_type == 'REACTION_RESOLVED' and event.source_definition_id == row['feature_id']
                   and event.actor_id == owner.entity_id for event in engine.events[start:]):
                return reduced
        return pending
    finally:
        engine._typed_pending_damage_type = previous


def _reserve_reaction(engine, target, attacker, row, pending, reduced, source_actor_id):
    """Keep the Reaction for a usable HP floor if even the expected reduction leaves a lethal hit."""
    from .control_modes import ai_controlled
    from .damage_allocation import lethal_threshold
    from .damage_pipeline import replacement_allowed

    if (reduced < target.current_hp or not _uses_reaction(row) or not ai_controlled(engine, target)
            or lethal_threshold(engine, target, reduced, source_actor_id) < target.current_hp
            or not replacement_allowed(engine, target, pending, source_actor_id)):
        return False
    return any(_uses_reaction(other) and any(e["type"] == "hold_at_1hp" for e in other["effects"])
               and _can_trigger(engine, target, other) and _generic_affordable(engine, target, other)
               and _damage_ok(engine, target, other, attacker, target) and _subject_ok(engine, target, attacker, other)
               for other in _ordered_generic_rows(engine, target.entity_id, "drop_to_zero"))


def _generic_damage_responses(engine: Any, target: Any, attacker: Any | None, pending: int, reaction_depth: int,
                              source_actor_id: str | None, damage_info: dict[str, Any], *, free_only: bool, before_resistance=False) -> tuple[int, bool]:
    """"When you take damage" rows: at most one that spends the Reaction, and every free one (each with its own
    once-per limit) -- a paid answer no longer silences a free one. (pending, fired)."""
    fired, reacted = False, free_only
    for row in _ordered_generic_rows(engine, target.entity_id, "damaged", attacker):
        if bool(row.get("before_resistance")) != before_resistance:
            continue
        if not pending:
            break
        with _row_guard(engine, target, attacker, row):
            if (reacted and not row.get("free")) or not _can_trigger(engine, target, row) or not _generic_affordable(engine, target, row):
                continue
            if not _generic_in_range(engine, target, attacker, row, subject=target, source=attacker):
                continue
            if not _damage_ok(engine, target, row, attacker, target) or not _subject_ok(engine, target, attacker, row):
                continue  # a "from a creature bearing your Waning Mark" limit is checked here too
            if _outranked(engine, target, attacker, row, 2, {**damage_info, "pending": pending}):
                continue  # the owner's order: a more important reaction answers this damage
            budget: list = []
            reduced, rest = _generic_damage_reduction(engine, target, row, pending, budget=budget, attacker=attacker, source_actor_id=source_actor_id)
            if _reserve_reaction(engine, target, attacker, row, pending, reduced, source_actor_id):
                continue
            attacker_ids = (source_actor_id,) if source_actor_id else ()
            if not _consent(engine, row, target, "DAMAGE_APPLICATION", trigger={
                    "actor_id": source_actor_id, "target_id": target.entity_id, "damage_amount": pending}):
                continue  # "Ask me": the player passed
            with _reaction_activation(engine, target, attacker, row) as permitted:
                if not permitted:
                    continue
                _open(engine, row, target, attacker_ids, "DAMAGE_APPLICATION", {"pending_damage": pending})
                reduced = reaction_damage_after_counters(engine, target, row, pending, reduced, budget,
                                                         source_actor_id=source_actor_id)
                if reduced:
                    rest = [e for e in rest if not isinstance(e, dict) or not e.get("only_if_zero")]
                if not _spend_generic(engine, target, row):
                    continue
                reduced, rest = _commit_damage_reduction_values(engine, target, target,
                    row, pending, reduced, budget, rest, attacker)
                # Keep the reacting row's identity on the retained budget so a later
                # portion's reaction_reduction_carried callback can attribute it.
                reduced = remember(engine, target, pending, reduced, budget,
                                   feature=str(row.get("feature_id") or ""))
                if not row.get("free"):
                    spend_reaction(engine, target, row)
                    reacted = True
                rest = _leave_for_after_hit(engine, target, source_actor_id, target, row, rest)
                engine._damage_cut = 0  # what a check or attack inside the answer takes off (effect_kinds.damage_cut)
                if _run_generic_effects(engine, target, attacker, row, rest).typed.get("damage_undone"):
                    reduced = 0
                reduced = max(0, reduced - engine._damage_cut)
                engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=target.entity_id, target_ids=attacker_ids,
                                     payload={"checkpoint": "DAMAGE_APPLICATION", "reduction": pending - reduced, "pending_before": pending,
                                              "pending_after": reduced, "reaction_depth": reaction_depth})
                pending, fired = reduced, True
    return pending, fired


def _damage_reduced(engine, target, attacker, pending, reduced, source_definition_id, row, protected=None):
    """Tell the table's "damage_reduced" listeners that ``target`` lessened its own damage, or that of the ``protected`` creature."""
    from .attack_reach import _is_melee

    dealt_by = engine.action_catalog.get(source_definition_id)
    on_amount(engine, {"kind": "damage_reduced", "actor": target, "subject": protected or target, "amount": pending - reduced,
                       "attacker": attacker, "ranged": dealt_by is None or not _is_melee(dealt_by),
                       "left": reduced, "damage_type": getattr(engine, "_typed_pending_damage_type", None), "source_id": row["feature_id"], "dealt_by": source_definition_id})


def _zero_damage_move(engine, target, attacker, row):
    """A damage_reduction row's printed move when it reduces the damage to 0 (Guard-Cutting Parry: "you may move 5
    feet without provoking Opportunity Attacks from the attacker"). An optional choice among the legal squares farther
    from the attacker. The preferred square, taken by the AI and Auto, is the farthest, with ties to the cheaper path,
    then lower y, then lower x. Only the attacker's Opportunity Attacks are prevented.."""
    from .granted_movement import choices, move
    from .needle import CHOICE, ask, checkpoint_id
    if not target.active or not attacker.active:
        return
    feet = row["zero_damage_move"]["distance_ft"]
    here = engine._distance_actor_to_actor(target, attacker)
    away = {p.candidate_id: engine._distance_actor_to_actor(target, attacker, actor_position=p.destination) for p in choices(engine, target, feet)}
    paths = [p for p in choices(engine, target, feet) if away[p.candidate_id] > here]
    if not paths:
        return
    paths.sort(key=lambda p: (-away[p.candidate_id], p.movement_cost_ft,
                              p.destination.y, p.destination.x))
    by_id = {p.candidate_id: p for p in paths}
    intent = getattr(engine, "_active_intent", None)
    name = row["zero_damage_move"]["name"]
    picked = ask(engine, intent, checkpoint_id(engine, "ZERO_DAMAGE_MOVE", row["feature_id"], target.entity_id, attacker.entity_id),
                 target, CHOICE + "zero_damage_move", list(by_id),
                 labels={k: f"Move to ({p.destination.x}, {p.destination.y})" for k, p in by_id.items()},
                 preferred=list(by_id)[:1], allow_decline=True,
                 prompt=f"{name}: the damage was reduced to 0. You may move up to {feet} feet without provoking "
                        f"Opportunity Attacks from {attacker.display_name}.")
    if picked:
        move(engine, target, by_id[picked[0]], intent, feet, [attacker.entity_id], name=name)


def on_damage(engine: Any, target: Any, pending: int, reaction_depth: int, source_definition_id: str | None = None,
              source_actor_id: str | None = None, *, damage_type: str = "", defer_zero_hp: bool = False, before_resistance=False) -> int:
    """Resolve damage responses; native commitment defers zero-HP decisions to its final checkpoint."""
    from .effect_eligibility import stopped

    if source_actor_id and source_actor_id != target.entity_id and stopped(engine, engine.state.actors[source_actor_id], "damage", damage_type=damage_type.upper()):
        return 0  # what it does deals no damage for now
    previous, triggering = getattr(engine, "_typed_pending_damage_type", None), getattr(engine, "_typed_trigger_damage", 0)
    engine._typed_pending_damage_type = damage_type or previous  # what every reduction and grant here reads
    engine._typed_pending_damage_by = source_definition_id  # the action that deals it: a damage_reduced line's "dealt_aspects"
    from .paid_relocation import preserve_pending
    preserve_pending(engine, "_typed_trigger_damage")
    preserve_pending(engine, "_typed_damage_origin")
    _expire_marks(engine)
    engine._typed_trigger_damage = pending  # "half the triggering damage" (Harm Returned, R6)
    engine._typed_damage_origin = (source_definition_id, damage_type)
    try:
        if before_resistance:
            from .pending_damage import prepare
            prepare(engine, pending, engine._active_intent)
            return _generic_damage_responses(engine, target, engine.state.actors.get(source_actor_id), pending,
                reaction_depth, source_actor_id, {"ranged": None, "pending": pending}, free_only=False, before_resistance=True)[0]
        passage = returning(target)
        guarded = passage and passage.source_definition_id in target.turn_flags.get(f"typed_hit_reduced_by:{source_actor_id}", ())
        left = _damage_window(engine, target, pending, reaction_depth, source_definition_id, source_actor_id,
                              damage_type=damage_type, defer_zero_hp=defer_zero_hp)
        if passage and passage.instance_id in target.conditions and not guarded and damage_type.upper() in ("BLUDGEONING", "PIERCING", "SLASHING") and engine.damage_context():
            hit = engine.damage_context()
            ledger = engine._active_intent.__dict__.setdefault("_hit_reductions", {})
            left -= _spend_whole_hit(ledger, (hit.roll_id, target.entity_id), target.proficiency_bonus, left)
        return left
    finally:
        engine._typed_pending_damage_type, engine._typed_trigger_damage = previous, triggering


def _damage_window(engine: Any, target: Any, pending: int, reaction_depth: int, source_definition_id: str | None,
                   source_actor_id: str | None, *, damage_type: str, defer_zero_hp: bool) -> int:
    from .activation_payments import reaction_completed
    from .gate2_runtime_models import DiceSpec

    pending = carry(engine, target, pending)
    for held in target.conditions.values():
        if held.data.get("rule", {}).get("pay_with_temp"):
            from .save_context import pick
            payer = engine.state.actors[held.source_actor_id]
            amounts = [str(i) for i in range(min(payer.temporary_hp, pending), 0, -1)]
            if amounts and (paid := pick(engine, payer, "shield", held.data["label"], amounts, subject=target,
                                        choose="How many Temporary HP do you spend?")):
                payer.temporary_hp -= int(paid[0])
                pending -= int(paid[0])
    if damage_type in ("ACID", "COLD", "FIRE", "LIGHTNING", "POISON"):
        from .item_charges import ward_damage
        pending = ward_damage(engine, target, pending, damage_type)

    if source_actor_id:
        # A "hit"-kind reduction parked by on_attack_hit for this same attacker (Haft Guard and
        # siblings): the amount was already decided and paid for at the hit
        # checkpoint, so it is simply subtracted here, not offered again as a new reaction.
        parked = target.turn_flags.pop(f"typed_hit_reduction:{source_actor_id}", None)
        parts = target.turn_flags.pop(f"typed_hit_reduction_parts:{source_actor_id}", None) or []
        reduced_by = target.turn_flags.pop(f"typed_hit_reduced_by:{source_actor_id}", None) or []
        if parked:
            before_reduction = pending
            pending = apply_parked(engine, target, pending, parked, parts, reduced_by)
            # An actual hit reduction keeps its (zero) follow-up budget record for this hit.
            if pending < before_reduction:
                pending = remember(engine, target, pending, pending, [(0, ())],
                                   feature=(reduced_by[-1] if reduced_by else ''), infer_window=False)
        # Iron Forearm Guard's only_if_zero effects, parked above in on_attack_hit: now that the
        # flat reduction has actually been subtracted from the real pending damage, run them if -- and only if --
        # this attacker's hit is now fully absorbed.
        zero_effects = target.turn_flags.pop(f"typed_hit_zero_effects:{source_actor_id}", None)
        if zero_effects and pending == 0:
            zero_attacker = engine.state.actors.get(source_actor_id)
            if zero_attacker is not None:
                for held in zero_effects:  # each under the reaction that was paid at the hit: its numbers and its name
                    _run_generic_effects(engine, target, zero_attacker, held["row"], held["effects"])
    from .pending_damage import prepare
    prepare(engine, pending, getattr(engine, '_active_intent', None))
    if not pending:
        return 0
    attacker = engine.state.actors.get(source_actor_id) if source_actor_id else None
    damage_info = {"ranged": None, "pending": pending}
    for row in _rows(engine, target.entity_id, "damage_reduction"):
        if not _subject_ok(engine, target, attacker, row):
            continue  # not answerable (denied, Silenced, mark, reach), or kept for a marked creature
        if row["trigger"] == "melee_weapon_hit" and not melee_weapon_source(engine, source_definition_id):
            continue
        if pending < row["minimum_damage"] or not _holds(engine, target, row["resource_id"], row["cost"]) or not _can_react(engine, target, row):
            continue
        if _outranked(engine, target, attacker, row, 2, damage_info):
            continue  # the owner's order: a more important reaction answers this damage
        count, sides = _dice(row["dice"])
        expected = row["bonus"] + count * (sides + 1) // 2
        if _reserve_reaction(engine, target, attacker, row, pending, pending - expected, source_actor_id):
            continue
        attacker_ids = (source_actor_id,) if source_actor_id else ()
        if not _consent(engine, row, target, "DAMAGE_APPLICATION", trigger={
                "actor_id": source_actor_id, "target_id": target.entity_id,
                "source_id": source_definition_id, "damage_amount": pending}):
            continue  # "Ask me": the player passed
        from .paid_relocation import activation as relocation_activation

        with reaction_dispatch(), reaction_resolution(engine, target, row["feature_id"], independent=True):
            _open(engine, row, target, attacker_ids, "DAMAGE_APPLICATION", {"pending_damage": pending})
            if row["cost"]:
                engine._spend_resource(target, row["resource_id"], row["cost"], row["feature_id"])
                if not reaction_completed(engine, target, row["feature_id"]):
                    continue
            spend_reaction(engine, target, row)
            reduction = row["bonus"]
            if count and sides:
                roll = engine.roller.roll(DiceSpec(count=count, sides=sides, modifier=row["bonus"]), actor_id=target.entity_id,
                                          reason=f"DAMAGE_REDUCTION:{row['feature_id']}")
                engine._record_roll(roll)
                reduction = roll.total
            reduction = reaction_defense_amount(engine, target, row, reduction)
            reduced = max(0, pending - reduction)
            reduced = remember(engine, target, pending, reduced, [(reduction, ())])
            engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=target.entity_id, target_ids=attacker_ids,
                                 payload={"checkpoint": "DAMAGE_APPLICATION", "reduction": reduction, "pending_before": pending,
                                          "pending_after": reduced, "reaction_depth": reaction_depth})
            if reduced < pending:
                _damage_reduced(engine, target, attacker, pending, reduced, source_definition_id, row)
            if reduced == 0 and row.get("zero_damage_move") and attacker is not None:
                _zero_damage_move(engine, target, attacker, row)
            # A free response (no Reaction) still answers the same damage (Diminish Force).
            return _generic_damage_responses(engine, target, attacker, reduced, reaction_depth, source_actor_id, damage_info, free_only=True)[0]
    for row in _rows(engine, target.entity_id, "damage_soak"):
        if _outranked(engine, target, attacker, row, 2, damage_info):
            continue  # the owner's order: a more important reaction answers this damage
        reduced = _soak(engine, target, target, attacker, row, pending, source_actor_id, source_definition_id, reaction_depth=reaction_depth)
        if reduced is not None:
            # Stamina Guard and free damage responses reduce damage before HP is
            # applied. Recheck zero-HP features against that final packet so a
            # response such as Blood Pump is not skipped by the soak early return.
            reduced = _generic_damage_responses(engine, target, attacker, reduced, reaction_depth, source_actor_id, damage_info, free_only=True)[0]
            if target.current_hp > 0 and reduced >= target.current_hp + target.temporary_hp:
                reduced = _offer_drop_to_zero_or_bloodied(engine, target, attacker, reduced, reaction_depth, source_actor_id, source_definition_id, defer_zero_hp=defer_zero_hp)
            return reduced
    pending, fired = _generic_damage_responses(engine, target, attacker, pending, reaction_depth, source_actor_id, damage_info, free_only=False)
    if fired:
        return pending
    pending = _offer_drop_to_zero_or_bloodied(engine, target, attacker, pending, reaction_depth, source_actor_id, source_definition_id, defer_zero_hp=defer_zero_hp)
    from .event_filters import _in_state
    from .path_numbers import _rows as path_rows

    for guardian in _ally_candidates(engine, target):
        for guard in [*_rows(engine, guardian.entity_id, "soak_for_ally"), *path_rows(engine, guardian, "soak_for_ally")]:
            if guardian.team_id != target.team_id or not (_in_state(engine, guardian, target, guard["subject"]) if guard.get("subject") else
                                                          engine._distance_actor_to_actor(guardian, target) <= guard["within_ft"]):
                continue
            for row in _rows(engine, guardian.entity_id, "damage_soak"):
                reduced = _soak(engine, guardian, target, attacker, row, pending, source_actor_id, source_definition_id, guard,
                                reaction_depth=reaction_depth)
                if reduced is not None:
                    return reduced
    return _offer_ally_damaged(engine, target, attacker, pending, reaction_depth, source_actor_id)


def _soak(engine: Any, reactor: Any, target: Any, attacker: Any, row: dict[str, Any], pending: int, source_actor_id: str | None,
          source_definition_id: str, guard: dict[str, Any] | None = None, *, reaction_depth: int = 0) -> int | None:
    """One damage_soak reaction (Stamina Guard) of ``reactor`` against the damage ``target`` is about to take; what is left,
    or None when it is not used. ``guard``: the reactor's "soak_for_ally" row, for the damage of an ally ``within_ft`` or in the state ``subject`` -- its
    ``extra_dice`` are rolled and the lowest dropped, and ``free_each_scene`` once a scene keeps the Reaction."""
    from .activation_payments import reaction_completed
    from .gate2_runtime_models import DiceSpec

    free = f"once_per_round:scene.{guard['feature_id']}" if guard and guard.get("free_each_scene") else None
    if free and not reactor.turn_flags.get(free):
        row = {**row, "free": True}
    else:
        free = None
    if not _subject_ok(engine, reactor, attacker, row):
        return None  # not answerable (denied, Silenced, mark, reach), or kept for a marked creature
    available = int(reactor.resources.get(row["resource_id"], 0) or 0) if _holds(engine, reactor, row["resource_id"], 1) else 0
    if pending < row["minimum_damage"] or available < 1 or not _can_react(engine, reactor, row, free=bool(row.get("free"))):
        return None
    count, die = soak_dice(engine, reactor, row)
    extra = int(guard.get("extra_dice") or 0) if guard else 0
    spend = max(1, min(row["max_spend"], available, math.ceil(pending / (count * (die + 1) / 2))))
    expected = spend * count * (die + 1) // 2
    if reactor is target and _reserve_reaction(engine, target, attacker, row, pending, pending - expected, source_actor_id):
        return None
    from .alternative_payments import choose_spend

    spend = choose_spend(engine, row, reactor, "DAMAGE_APPLICATION", min(row["max_spend"], available), spend,
                         {"actor_id": source_actor_id, "target_id": target.entity_id,
                          "source_id": source_definition_id, "damage_amount": pending})
    if not spend:
        return None  # "Ask me": the player passed
    with reaction_dispatch(), reaction_resolution(engine, reactor, row["feature_id"], independent=True):
        _open(engine, row, reactor, (target.entity_id,), "DAMAGE_APPLICATION", {"pending_damage": pending})
        engine._spend_resource(reactor, row["resource_id"], spend, row["feature_id"])
        if not reaction_completed(engine, reactor, row["feature_id"]):
            return None
        spend_reaction(engine, reactor, row)
        if free:
            reactor.turn_flags[free] = True
        roll = engine.roller.roll(DiceSpec(count=spend * count + extra, sides=die, modifier=0), actor_id=reactor.entity_id, reason=f"DAMAGE_SOAK:{row['feature_id']}")
        engine._record_roll(roll)
        soaked = _soaked(engine, reactor, roll, die, row["feature_id"], drop=extra)
        soaked = reaction_defense_amount(engine, reactor, row, soaked)
        reduced = max(0, pending - soaked)
        reduced = remember(engine, target, pending, reduced, [(soaked, ())], feature=row["feature_id"], reactor_id=reactor.entity_id)
        engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=reactor.entity_id, target_ids=(target.entity_id,),
                             payload={"checkpoint": "DAMAGE_APPLICATION", "spend": spend, "reduction": soaked, "pending_before": pending,
                                      "pending_after": reduced, "reaction_depth": reaction_depth, "protects": target.entity_id})
        engine._typed_excess = max(0, soaked - pending)
        if reduced < pending:
            _damage_reduced(engine, reactor, attacker, pending, reduced, source_definition_id, row, target)
        return reduced


def soak_dice(engine: Any, actor: Any, row: dict[str, Any]) -> tuple[int, int]:
    """(dice, sides) each point spent on a damage_soak row rolls: its own die, the larger one a state on the actor grants
    (``soak_die``), or the better dice an ability of the actor gives (a path_passive ``guard_dice``)."""
    from .path_numbers import _rows as path_rows

    die = max([int(row["die"]), *(int((held.data or {}).get("soak_die") or 0) for held in actor.conditions.values())])
    better = [(int(own["dice"]["count"]), int(own["dice"]["sides"])) for own in path_rows(engine, actor, "guard_dice")]
    return max([(1, die), *better], key=lambda dice: dice[0] * (dice[1] + 1))


def _soaked(engine: Any, actor: Any, roll: Any, sides: int, source: str, *, drop: int = 0) -> int:
    """What the dice of a damage_soak roll add up to, with what the actor's states say of them: ``soak_twice`` (the first
    die is rolled twice, the higher counts, and the state is used up), ``soak_top`` (the lowest die counts as its highest; used up) and ``soak_least`` (no die counts for less)."""
    from .gate2_runtime_models import DiceSpec

    values = list(roll.dice)
    for held in [held for held in actor.conditions.values() if (held.data or {}).get("soak_twice")]:
        again = engine.roller.roll(DiceSpec(count=1, sides=sides, modifier=0), actor_id=actor.entity_id, reason=f"DAMAGE_SOAK:{source}")
        engine._record_roll(again)
        values[0] = max(values[0], again.total)
        engine._remove_condition_instance(actor, held.instance_id, source)
    for held in [held for held in actor.conditions.values() if (held.data or {}).get("soak_top")]:
        values[values.index(min(values))] = sides
        engine._remove_condition_instance(actor, held.instance_id, source)
    least = max((int((held.data or {}).get("soak_least") or 0) for held in actor.conditions.values()), default=0)
    return sum(sorted(max(value, min(least, sides)) for value in values)[drop:])  # ``drop``: the lowest dice discarded


def _save_damage_scale_effect(row: dict[str, Any]) -> dict[str, Any] | None:
    """The row's ``save_damage_scale`` effect: a printed
    "take 0 damage on a success, half on a failure" answer to your own saving
    throw. ``on_success``/``on_failure`` each name the triggering effect's
    damage after this save: "none", "half" or "full" (the ordinary outcome). ``shield_bonus`` adds the Shield Bonus to the save;
    ``behind_face``: it also covers every ally its owner's Shield Face protects from this; ``then`` runs on a success."""
    return next((e for e in row.get("effects") or [] if isinstance(e, dict)
                 and e.get("type") == "save_damage_scale"
                 and str(e.get("on_success") or "") in ("none", "half", "full")
                 and str(e.get("on_failure") or "") in ("none", "half", "full")), None)


def _offer_save_damage_scale(engine: Any, target: Any, ability: str, source_id: str) -> int:
    """Checkpoint SAVE_RESULT_BEFORE_DECLARED for a save_damage_scale row: ask
    (Auto/Ask me) and spend its printed cost, then leave a receipt that
    combat/typed_executor.py's block_save consumes for this one save, scaling
    only the triggering effect's damage rows. Inert unless the save is a typed
    ability save with damage at stake (the flag block_save sets on the roll
    context), so a native or damage-free save never spends the cost. Returns what it adds to this roll."""
    from .effect_cover import face_cover
    from .typed_executor import active_save_pending

    if not active_save_pending(engine, source_id, target.entity_id):
        return 0
    if not (engine.d20_context() or {}).get("save_damage_at_stake"):
        return 0
    from .event_filters import _related

    for owner in engine.state.actors.values():  # block "save_damage_scale": always on, for the owner or one of its creatures
        for row in engine.typed_passive_rows.get(owner.entity_id, ()):
            if row.get("block") == "save_damage_scale" and owner.active and row["ability"] == str(ability).lower()[:3] \
                    and _related(engine, owner, target, row["on"]):
                engine.__dict__.setdefault("_save_damage_scale", {})[(target.entity_id, source_id)] = {
                    "for_half": True, "feature_id": row["feature_id"], "on_success": row["on_success"], "on_failure": row["on_failure"]}
                return 0
    receipts, source_actor = engine.__dict__.setdefault("_save_damage_scale", {}), _source_actor(engine, source_id)
    shared = receipts.get((target.entity_id, source_id))  # an ally's Shield Face already covers this one
    if shared and shared.get("round") == engine.state.round_number:
        return shared["bonus"]
    owners = [target, *(ally for ally in engine.state.actors.values() if source_actor is not None and ally is not target and ally.active
                        and ally.team_id == target.team_id)]
    for owner, row in [(owner, row) for owner in owners for row in _ordered_generic_rows(engine, owner.entity_id, "save")]:
        scale = _save_damage_scale_effect(row)
        if owner is not target and not (scale and scale.get("behind_face") and face_cover(engine, source_actor, target)):
            continue
        effect_ability = str((scale or {}).get("ability") or "").lower()[:3]
        if scale is None or (effect_ability and effect_ability != str(ability or "").lower()[:3]):
            continue
        if not _subject_ok(engine, owner, source_actor, row):
            continue  # not answerable (denied, Silenced, mark, reach), or kept for a marked creature
        with _row_guard(engine, owner, None, row):
            if not _can_trigger(engine, owner, row) or not _generic_affordable(engine, owner, row) \
                    or not _generic_save_ability_ok(row, ability):
                continue
            if not _consent(engine, row, owner, "SAVE_RESULT_BEFORE_DECLARED", trigger={
                    "actor_id": source_actor.entity_id if source_actor is not None else engine.state.current_actor_id,
                    "target_id": target.entity_id, "source_id": source_id, "roll_kind": "save"}):
                continue  # "Ask me": the player passed
            with _reaction_activation(engine, owner, None, row) as permitted:
                if not permitted:
                    continue
                _open(engine, row, owner, (target.entity_id,), "SAVE_RESULT_BEFORE_DECLARED", {"ability": ability})
                if not _spend_generic(engine, owner, row):
                    continue
                spend_reaction(engine, owner, row)
                from .armour import shield_bonus_earning
                bonus = shield_bonus_earning(engine, owner) if scale.get("shield_bonus") else 0
                receipt = {"feature_id": row["feature_id"], "on_success": str(scale["on_success"]), "on_failure": str(scale["on_failure"]),
                           "bonus": bonus, "row": row, "then": scale.get("then")}
                receipts[(target.entity_id, source_id)] = receipt
                for ally in owners if scale.get("behind_face") else ():
                    if ally is not target and face_cover(engine, source_actor, ally):
                        receipts[(ally.entity_id, source_id)] = {**receipt, "round": engine.state.round_number}
                engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=owner.entity_id, target_ids=(target.entity_id,),
                                     payload={"checkpoint": "SAVE_RESULT_BEFORE_DECLARED", "source_save": source_id,
                                              "save_damage_scale": f"success={scale['on_success']},failure={scale['on_failure']}"})
                return bonus
    return 0


def pop_save_damage_scale(engine: Any, target_id: str, source_id: str) -> dict[str, Any] | None:
    """The save_damage_scale receipt a save reaction left for this save, consumed once by
    combat/typed_executor.py's block_save; None when no such row answered this save."""
    receipts = engine.__dict__.get("_save_damage_scale") or {}
    return receipts.pop((target_id, source_id), None) or receipts.pop((target_id, None), None)


def save_relay(engine, owner, target, source, effects):
    """A successful assisted save passes a benefit to a different ally once a round."""
    key = "once_per_round:relay." + source
    if owner.turn_flags.get(key) != engine.state.round_number:
        owner.turn_flags[key] = engine.state.round_number
        _run_generic_effects(engine, owner, target, {"feature_id": source, "effects": effects}, effects)


def on_save(engine: Any, target: Any, ability: str, dc: int, roll: Any, source_id: str) -> Any:
    """Checkpoint SAVE_RESULT_BEFORE_DECLARED: add the bonus when it turns a failure into a success."""
    if bonus := _offer_save_damage_scale(engine, target, ability, source_id):
        roll = roll.model_copy(update={"modifier": roll.modifier + bonus, "total": roll.total + bonus})
    from .activation_payments import reaction_completed
    if roll.total >= dc or roll.total < 0:  # a success, or an automatic failure
        return roll
    from .event_filters import fits

    if ability == "DEX":
        from .item_charges import aid_roll
        roll = aid_roll(engine, target, roll, dc, ability=ability)
        if roll.total >= dc:
            return roll
    source_actor = _source_actor(engine, source_id)
    from .target_knowledge import can_see
    helpers = [(ally, row) for ally in _ally_candidates(engine, target) if ally.team_id == target.team_id for row in _rows(engine, ally.entity_id, "save_rescue")
               if row.get("shared") and fits(engine, ally, row["shared"]["where"], {"actor": source_actor, "subject": target})
               or row.get("assist_ft") and engine._distance_actor_to_actor(ally, target) <= row["assist_ft"] and can_see(engine, ally, target)]
    for owner, row in [*((target, row) for row in _rows(engine, target.entity_id, "save_rescue")), *helpers]:
        if not _subject_ok(engine, owner, source_actor, row):
            continue  # not answerable (denied, Silenced, mark, reach), or kept for a marked creature
        if owner.turn_flags.get(wheel_moves.CREDIT) == row["feature_id"]:
            row = {**row, "cost": 0}
        if row.get("assist_ft") and (options := wheel_moves.prices(engine, owner, row["feature_id"], [(row["resource_id"], row["cost"])])):
            row = {**row, "prices": options}
        if ability not in row["abilities"] or not (row.get("prices") or _holds(engine, owner, row["resource_id"], row["cost"])):
            continue
        if row.get("unless_proficient"):
            from .save_proficiencies import is_proficient
            if is_proficient(engine, target, ability):
                continue
        bonus = dc - roll.total if row.get("success") else row["bonus"]
        if row.get("once") and _once_used(engine, owner, row):
            continue
        borrowed = 0
        if row.get("borrow_die") and engine._d20_scopes:
            saved = engine._d20_scopes[-1].get("companion_saves", ())
            borrowed = max([0, *(die - roll.natural_result for person, die in saved if (who := engine.state.actors[person]).team_id == owner.team_id
                                 and engine._distance_actor_to_actor(owner, who) <= row["assist_ft"])])
            bonus += borrowed
        if roll.total + bonus + row.get("assist_die", 0) < dc:
            continue
        if row.get("sources") and source_id not in row["sources"]:
            continue  # e.g. "a Constitution saving throw to maintain a Qi-powered feature": a Concentration save only
        flag = f"typed_rescue_round:{row['feature_id']}"
        reaction = row["reaction"] and not (row.get("shared") and owner.turn_flags.get(flag) != engine.state.round_number)
        from .needle import incapacitated
        while_incapacitated = (row.get("spare") or row.get("success") and not reaction) and incapacitated(owner)
        if while_incapacitated:
            reaction = False
        if reaction and not _can_react(engine, owner, row):
            continue
        if not reaction and owner.turn_flags.get(flag) == engine.state.round_number:
            continue
        if not _consent(engine, row, owner, "SAVE_RESULT_BEFORE_DECLARED", trigger={
                "actor_id": source_actor.entity_id if source_actor is not None else engine.state.current_actor_id,
                "target_id": target.entity_id, "source_id": source_id, "roll_kind": "save"}):
            continue  # "Ask me": the player passed
        if row.get("assist_die"):
            from .gate2_runtime_models import DiceSpec
            die = engine.roller.roll(DiceSpec(count=1, sides=row["assist_die"]), actor_id=owner.entity_id, reason="SAVE_ASSIST")
            engine._record_roll(die)
            bonus += die.total
        if borrowed:
            from .save_context import pick
            if not pick(engine, target, "borrow_die", row["name"], [f"Borrow {roll.natural_result + borrowed}"], subject=target):
                bonus -= borrowed
                borrowed = 0
                if roll.total + bonus < dc:
                    continue
        from .paid_relocation import activation as relocation_activation

        with reaction_dispatch(), reaction_resolution(engine, owner, row["feature_id"], independent=True):
            _open(engine, {**row, "reaction": reaction}, owner, (target.entity_id,), "SAVE_RESULT_BEFORE_DECLARED", {"ability": ability, "dc": dc, "total": roll.total})
            if row.get("pay_hp"):
                wheel_moves.pay_hp(engine, owner, row["feature_id"], row["cost"])
            else:
                engine._spend_resource(owner, row["resource_id"], row["cost"], row["feature_id"])
            if row.get("once"):
                _spend_once(engine, owner, row)
            if row.get("assist_ft"):
                move = wheel_moves.answer(engine, owner, row, target)
            if reaction:
                spend_reaction(engine, owner, row, notify=False)
            else:
                owner.turn_flags[flag] = engine.state.round_number
            if row["cost"] and not while_incapacitated and not reaction_completed(engine, owner, row["feature_id"], consumes_reaction=reaction):
                continue
            if reaction:
                _notify_reaction_committed(engine, owner, row)
            roll = roll.model_copy(update={"modifier": roll.modifier + bonus - borrowed, "total": roll.total + bonus,
                                           **({"natural_result": roll.natural_result + borrowed} if borrowed else {})})
            if row.get("assist_ft"):
                wheel_moves.finish(*move)
            if (row.get("spare") or owner is not target and row.get("shared") or row.get("spare_damage")) and (engine.d20_context() or {}).get("save_damage_at_stake"):
                engine.__dict__.setdefault("_save_damage_scale", {})[(target.entity_id, source_id)] = {
                    "feature_id": row["feature_id"], "on_success": "none", "on_failure": "none", "damage_types": row.get("spare_damage") if owner is target else None}
            engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=owner.entity_id, target_ids=(target.entity_id,),
                                 payload={"checkpoint": "SAVE_RESULT_BEFORE_DECLARED", "bonus": bonus, "source_save": source_id})
            if row.get("reuse_concentration") and roll.total >= dc:
                engine._d20_scopes[-1]["held_save"] = roll.total
            if row.get("assist_success") and roll.total >= dc:
                save_relay(engine, owner, target, row["feature_id"], row["assist_success"])
            if owner is not target and row.get("shared") and source_actor is not None:
                _run_generic_effects(engine, owner, source_actor, row, row["shared"]["effects"])
            elif owner is target and row.get("spared"):
                _run_generic_effects(engine, target, None, row, row["spared"])
            if row.get("seated"):
                on_own_event(engine, owner, target, "seated_move", source_id=row["feature_id"])
            return roll
    # A generic save reaction whose own effect is a bonus to "the saving throw"/"failed saving throw"
    # (e.g. Calamity Furnace's "Add your Proficiency Bonus... potentially turning it
    # into a success"): the existing save_rescue block above is the model. Bundled sibling effects on the
    # same row are not run here -- several real rows (Calamity Furnace) print several alternative,
    # mutually exclusive "choose the appropriate response" branches in one effects list, so only the
    # bonus itself is safe to automate; the row still falls through to the side-effects-only loop below
    # when the bonus would not flip the result.
    rescue_attempted: set[str] = set()
    for row in _ordered_generic_rows(engine, target.entity_id, "save"):
        if not _subject_ok(engine, target, _source_actor(engine, source_id), row):
            continue  # not answerable (denied, Silenced, mark, reach), or kept for a marked creature
        bonus_effect = next((e for e in row.get("effects") or [] if isinstance(e, dict) and e.get("type") == "attack_modifier"
                            and e.get("applies_to", "self") in ("self", None)
                            and (require_roll_target(e, row["feature_id"]) or {}).get("kind") == "save"), None)
        if bonus_effect is None:
            continue
        rescue_attempted.add(row["feature_id"])  # tried here; an insufficient bonus is not worth firing again below
        with _row_guard(engine, target, None, row):
            if not _can_trigger(engine, target, row) or not _generic_affordable(engine, target, row) or not _generic_save_ability_ok(row, ability):
                continue
            bonus = _generic_amount(engine, target, row, bonus_effect)
            if roll.total + bonus < dc:
                continue  # would not turn the failure into a success; not worth spending yet
            if not _consent(engine, row, target, "SAVE_RESULT_BEFORE_DECLARED"):
                continue  # "Ask me": the player passed
            with _reaction_activation(engine, target, None, row) as permitted:
                if not permitted:
                    continue
                _open(engine, row, target, (), "SAVE_RESULT_BEFORE_DECLARED", {"ability": ability, "dc": dc, "total": roll.total})
                if not _spend_generic(engine, target, row):
                    continue
                spend_reaction(engine, target, row)
                roll = roll.model_copy(update={"modifier": roll.modifier + bonus, "total": roll.total + bonus})
                engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=target.entity_id, target_ids=(),
                                     payload={"checkpoint": "SAVE_RESULT_BEFORE_DECLARED", "bonus": bonus, "source_save": source_id})
                return roll
    # Generic "you fail a save" reactions run for their own effects only: the roll already happened,
    # and most of these grant Advantage, which typed_executor cannot apply after
    # the fact, so there is no numeric rescue here beyond what save_rescue above already covers.
    for row in _ordered_generic_rows(engine, target.entity_id, "save"):
        if not _subject_ok(engine, target, _source_actor(engine, source_id), row):
            continue  # not answerable (denied, Silenced, mark, reach), or kept for a marked creature
        if row["feature_id"] in rescue_attempted:
            continue
        if any(isinstance(e, dict) and e.get("type") == "save_damage_scale" for e in row.get("effects") or []):
            continue  # a save_damage_scale row is answered at the checkpoint by _offer_save_damage_scale;
            # spending its cost here would buy no scaling.
        with _row_guard(engine, target, None, row):
            if not _can_trigger(engine, target, row) or not _generic_affordable(engine, target, row) or not _generic_save_ability_ok(row, ability):
                continue
            if not _consent(engine, row, target, "SAVE_RESULT_BEFORE_DECLARED"):
                continue  # "Ask me": the player passed
            with _reaction_activation(engine, target, None, row) as permitted:
                if not permitted:
                    continue
                _open(engine, row, target, (), "SAVE_RESULT_BEFORE_DECLARED", {"ability": ability, "dc": dc, "total": roll.total})
                if not _spend_generic(engine, target, row):
                    continue
                spend_reaction(engine, target, row)
                _run_generic_effects(engine, target, None, row, row.get("effects") or [])
                engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=target.entity_id, target_ids=(),
                                     payload={"checkpoint": "SAVE_RESULT_BEFORE_DECLARED", "source_save": source_id})
                break
    return roll


def _takes_the_attack(row: dict[str, Any]) -> bool:
    return any(effect.get("type") == "redirect_attack" for effect in row.get("effects") or [])


def ally_attacked_rows(engine: Any, target: Any, attacker: Any, spec: dict[str, Any], *, takes_the_attack: bool = False):
    """(reactor, row) for every "an ally is targeted by an attack roll" row that may answer this attack now.
    ``takes_the_attack``: only the rows whose reactor becomes the target (combat/attack_declaration.py), and the target's own
    that put a creature of its own there; else all others."""
    ranged = spec.get("range_ft") is not None and int(spec.get("range_ft") or 0) > 5
    for row in _ordered_generic_rows(engine, target.entity_id, "attacked") if takes_the_attack else ():
        if (_takes_the_attack(row) and _attack_ok(engine, target, row, attacker, target, spec, ranged) and _can_trigger(engine, target, row)
                and _generic_affordable(engine, target, row)):
            yield target, row
    for bystander in _ally_candidates(engine, target):
        for row in _ordered_generic_rows(engine, bystander.entity_id, "ally_attacked"):
            if takes_the_attack != _takes_the_attack(row):
                continue
            if not _ally_row_ok(engine, bystander, attacker, target, row):
                continue  # not this creature's reaction to make (team, mark, reach), or kept for a marked creature
            if (_attack_ok(engine, bystander, row, attacker, target, spec, ranged) and _can_trigger(engine, bystander, row)
                    and _generic_affordable(engine, bystander, row)
                    and _generic_in_range(engine, bystander, target, row, subject=target, source=attacker)):
                yield bystander, row


def _offer_ally_attacked(engine: Any, target: Any, attacker: Any, spec: dict[str, Any], intent: Any = None,
                         rolled: tuple[int, int, int] | None = None) -> None:
    """ally_attacked: another active fighter on the target's team may spend its own
    Reaction before the roll (a penalty on the attacker, or another effect against the attacker), or, "after": "roll",
    once it is known."""
    checkpoint = "ATTACK_ROLLED_BEFORE_DAMAGE" if rolled else "ATTACK_DECLARED"
    for bystander, row in ally_attacked_rows(engine, target, attacker, spec):
        with _row_guard(engine, bystander, attacker, row):
            if (row.get("after") == "roll") != (rolled is not None):
                continue
            if rolled and not row.get("stands_for") and not _asking(engine, bystander, row):
                total, natural, armor = rolled
                bonus = sum(_ac_amount(engine, bystander, row, e) for e in row["effects"] if e.get("type") == "ac_bonus")
                if total < armor or critical_hits(natural, total, armor + bonus, int(spec.get("critical_threshold", 20))):
                    continue  # changes nothing about this attack
            penalty_effects = [e for e in row.get("effects") or []
                               if isinstance(e, dict) and e.get("type") == "attack_modifier" and e.get("applies_to") == "attacker"]
            penalty = sum(_generic_amount(engine, bystander, row, e) for e in penalty_effects)
            if not _consent(engine, row, bystander, checkpoint, trigger={
                    "actor_id": attacker.entity_id, "target_id": target.entity_id,
                    "source_id": spec.get("source_definition_id"), "action_name": spec.get("action_name")}):
                continue  # "Ask me": the player passed
            with _reaction_activation(engine, bystander, attacker, row) as permitted:
                if not permitted:
                    continue
                _open(engine, row, bystander, (attacker.entity_id, target.entity_id), checkpoint, {"protects": target.entity_id})
                if not _spend_generic(engine, bystander, row):
                    continue
                spend_reaction(engine, bystander, row)
                if penalty:
                    spec["attack_bonus"] = int(spec.get("attack_bonus") or 0) - penalty
                attack_ac = [e for e in row.get("effects") or [] if isinstance(e, dict)
                             and e.get("type") == "ac_bonus" and e.get("duration") == "triggering_attack"]
                rest = [({**e, "amount": _ac_amount(engine, bystander, row, e)} if e in attack_ac else e)
                        for e in row.get("effects") or [] if e not in penalty_effects]
                _run_generic_effects(engine, bystander, attacker, row, rest, intent,
                                     protects=target, recipient=target if attack_ac else None, attack_spec=spec)
                engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=bystander.entity_id, target_ids=(attacker.entity_id,),
                                     payload={**({"stands_for": row["stands_for"]} if row.get("stands_for") else {}), "checkpoint": checkpoint, "attack_penalty": penalty, "protects": target.entity_id})
                return


def attack_event(engine, attacker, target, spec, kind):
    if kind == "attacked":
        from .zones import on_moment
        on_moment(engine, attacker, "attack")
        if _spec_ranged(spec):
            from .action_geometry import point
            from .typed_executor import condition_rule_instances
            for held, rule in condition_rule_instances(target):
                if cover := rule.get("cover_across_center"):
                    center = engine.state.zones[held.data["zone_id"]].center
                    if ((center.x, center.y) in engine.grid.ray_cells(point(engine, attacker), target.position)[1:-1]
                            and held.data.get("covered_round") != engine.state.round_number):
                        held.data["covered_round"] = engine.state.round_number
                        spec["declaration_cover"] = max(spec.get("declaration_cover", 0), cover)
    on_event(engine, {"kind": kind, "actor": attacker, "subject": target, "ranged": _spec_ranged(spec),
                      "source_id": spec.get("source_definition_id"), "attack_spec": spec})


def on_attacked(engine: Any, attacker: Any, target: Any, spec: dict[str, Any], intent: Any = None, *,
                rolled: tuple[int, int, int] | None = None) -> None:
    """Checkpoint ATTACK_DECLARED: a generic reaction that fires before the roll
    (e.g. Shield's "makes an attack roll against you"). Called from typed_executor.block_attack, so
    only a Factory attacker's typed attack opens this window for a typed target. The gate is now
    per-row, not a blanket early return, so a free Foundation trigger can still
    fire when the Reaction itself was already spent this round."""
    # rolled: (total, natural, armor class) once the attack roll is known (on_attack_rolled)
    after_roll = rolled is not None
    _expire_marks(engine)
    ranged = _spec_ranged(spec)
    if not after_roll:
        from .deeds import draw_linked
        draw_linked(engine, attacker)
        attack_event(engine, attacker, target, spec, "attacked")
    for row in _ordered_generic_rows(engine, target.entity_id, "attacked"):
        with _row_guard(engine, target, attacker, row):
            if (row.get("after") == "roll") != after_roll or _takes_the_attack(row):
                continue
            if not _attack_ok(engine, target, row, attacker, target, spec, ranged) or not _can_trigger(engine, target, row):
                continue
            if not declaration_priority_ok(engine, target, attacker, row, ranged=ranged):
                continue
            if not _generic_affordable(engine, target, row) or not _generic_in_range(engine, target, attacker, row, subject=target, source=attacker):
                continue
            if not _subject_ok(engine, target, attacker, row):
                continue
            # An attack_modifier penalty against the attacker (e.g. Cloud-Sleeve
            # Guard: "Roll 1d6 and subtract the result from the attack roll") fires before the roll is
            # made, so it can actually reduce the pending attack_bonus rather than fake an AC change.
            penalty_effects = [e for e in row.get("effects") or []
                               if isinstance(e, dict) and e.get("type") == "attack_modifier" and e.get("applies_to") == "attacker"]
            penalty = sum(_generic_amount(engine, target, row, e) for e in penalty_effects)
            # An AC bonus lasts until the start of the reactor's next turn, as on the hit path: run through the
            # executor with the reaction's instant duration it never expired.
            ac_effects = [e for e in row.get("effects") or [] if isinstance(e, dict) and e.get("type") == "ac_bonus"]
            ac_amount = sum(_ac_amount(engine, target, row, e) for e in ac_effects if e.get("duration") != "triggering_attack")
            reductions = []
            if after_roll:
                total, natural, armor = rolled
                bonus = sum(_ac_amount(engine, target, row, e) for e in ac_effects)
                still_hits = critical_hits(natural, total, armor + bonus, int(spec.get("critical_threshold", 20)))
                if still_hits:  # what it takes off this attack's damage
                    reductions = [e for e in row.get("effects") or [] if e.get("type") == "damage_modifier"]
                if not row.get("stands_for") and not _asking(engine, target, row) and not reductions and (still_hits or total < armor):
                    continue  # changes nothing about this attack
            if not _consent(engine, row, target, ("ATTACK_ROLLED_BEFORE_DAMAGE" if after_roll else "ATTACK_DECLARED"), trigger={
                    "actor_id": attacker.entity_id, "target_id": target.entity_id,
                    "source_id": spec.get("source_definition_id"), "action_name": spec.get("action_name")}):
                continue  # "Ask me": the player passed
            with _reaction_activation(engine, target, attacker, row) as permitted:
                if not permitted:
                    continue
                _open(engine, row, target, (attacker.entity_id,), ("ATTACK_ROLLED_BEFORE_DAMAGE" if after_roll else "ATTACK_DECLARED"))
                ac_amount = reaction_defense_amount(engine, target, row, ac_amount)
                if not _spend_generic(engine, target, row):
                    continue
                spend_reaction(engine, target, row)
                if penalty:
                    spec["attack_bonus"] = int(spec.get("attack_bonus") or 0) - penalty
                if ac_amount:
                    engine._add_modifier(target, row["feature_id"], "armor_class", "ADD", ac_amount, "SELF", expires_on="START_OF_SELF_NEXT_TURN")
                attack_ac = [{**e, "applies_to": "self", "amount": _ac_amount(engine, target, row, e)} for e in ac_effects
                             if e.get("duration") == "triggering_attack"]
                rest = [e for e in row.get("effects") or [] if not (isinstance(e, dict) and (e in penalty_effects or e in ac_effects or after_roll and e.get("type") == "damage_modifier"))]
                if reductions:
                    rest.append({"type": "held_defense", "applies_to": "self", "duration": "triggering_attack",
                                 "before_resistance": True, "flat": sum(_generic_amount(engine, target, row, e) for e in reductions)})
                _run_generic_effects(engine, target, attacker, row, [*attack_ac, *rest], intent, attack_spec=spec)
                engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=target.entity_id, target_ids=(attacker.entity_id,),
                                     payload={**({"stands_for": row["stands_for"]} if row.get("stands_for") else {}), "checkpoint": ("ATTACK_ROLLED_BEFORE_DAMAGE" if after_roll else "ATTACK_DECLARED"), "attack_penalty": penalty, "ac_bonus": ac_amount})
                return
    _offer_ally_attacked(engine, target, attacker, spec, intent, rolled)


def on_attack_rolled(engine: Any, attacker: Any, target: Any, spec: dict[str, Any], intent: Any, rolled: tuple[int, int, int]) -> int:
    """Answers to the roll ("after": "roll") before it is settled: the armor class they add to this attack."""
    for held in list(target.conditions.values()):
        if (held.data.get("rule") or {}).get("attack_cover"):
            engine._remove_condition_instance(target, held.instance_id, held.source_definition_id)
    before = len(spec.get("attack_only_ac", ()))
    total, natural, armor = rolled
    on_attacked(engine, attacker, target, spec, intent, rolled=(total, natural, armor + _qualified_ac(engine, attacker, target, spec, engine.state.current_actor_id != attacker.entity_id, current_opportunity_attacker(engine) == attacker.entity_id)[0]))
    return sum(amount for who, _source, amount in spec.get("attack_only_ac", ())[before:] if who == target.entity_id)


def _last_natural_roll(engine: Any, attacker_id: str, target_id: str) -> int | None:
    """The natural d20 result of the most recent ATTACK_ROLLED event for this exact attacker/target
    pair: on_attack_missed is only ever called immediately after the sealed
    engine appends that event for the current attack, so the most recent match is always this one;
    natural_1 needs it, since on_attack_missed (unlike on_attack_hit) is not handed the roll."""
    for event in reversed(engine.events):
        if event.event_type == "ATTACK_ROLLED" and event.actor_id == attacker_id and target_id in event.target_ids:
            return event.payload.get("natural_result")
    return None


def _offer_ally_missed(engine: Any, target: Any, attacker: Any, spec: dict[str, Any], intent: Any = None) -> None:
    """ally_missed: another active fighter on the target's team may spend its own
    Reaction after the attacker's roll misses (e.g. a counterattack)."""
    ranged = spec.get("range_ft") is not None and int(spec.get("range_ft") or 0) > 5
    for bystander in _ally_candidates(engine, target):
        for row in _ordered_generic_rows(engine, bystander.entity_id, "ally_missed", attacker):
            if not _ally_row_ok(engine, bystander, attacker, target, row):
                continue  # not this creature's reaction to make (team, mark, reach), or kept for a marked creature
            with _row_guard(engine, bystander, attacker, row):
                if not _attack_ok(engine, bystander, row, attacker, target, spec, ranged) or not _can_trigger(engine, bystander, row):
                    continue
                if not _generic_affordable(engine, bystander, row) or not _generic_in_range(engine, bystander, target, row, subject=target, source=attacker):
                    continue
                if not _consent(engine, row, bystander, "ATTACK_MISSED", trigger={
                        "actor_id": attacker.entity_id, "target_id": target.entity_id,
                        "source_id": spec.get("source_definition_id"), "action_name": spec.get("action_name")}):
                    continue  # "Ask me": the player passed
                with _reaction_activation(engine, bystander, attacker, row) as permitted:
                    if not permitted:
                        continue
                    _open(engine, row, bystander, (attacker.entity_id, target.entity_id), "ATTACK_MISSED", {"protects": target.entity_id})
                    if not _spend_generic(engine, bystander, row):
                        continue
                    spend_reaction(engine, bystander, row)
                    _run_generic_effects(engine, bystander, attacker, row, row.get("effects") or [], intent, protects=target, attack_spec=spec)
                    engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=bystander.entity_id, target_ids=(attacker.entity_id,),
                                         payload={"checkpoint": "ATTACK_MISSED", "protects": target.entity_id})
                    return


def on_attack_missed(engine: Any, attacker: Any, target: Any, spec: dict[str, Any], intent: Any = None) -> None:
    """Checkpoint ATTACK_MISSED: a generic reaction after the attacker's roll misses
    (e.g. Counter Palm). Called from typed_executor.block_attack, Factory attackers only. Also where a
    Foundation's free "gain a resource after a miss" trigger fires (e.g. Generate
    Mirror Trace, Generate Reed Flex): the gate is per-row, not a blanket early return, so it still
    fires when the Reaction itself was already spent this round."""
    ranged = spec.get("range_ft") is not None and int(spec.get("range_ft") or 0) > 5
    if not spec.get("unrolled") and _last_natural_roll(engine, attacker.entity_id, target.entity_id) == 1:
        for row in _ordered_generic_rows(engine, target.entity_id, "natural_1", attacker):
            if not _subject_ok(engine, target, attacker, row):
                continue  # not answerable (denied, Silenced, mark, reach), or kept for a marked creature
            with _row_guard(engine, target, attacker, row):
                if not _attack_ok(engine, target, row, attacker, target, spec, ranged) or not _can_trigger(engine, target, row):
                    continue
                if not _generic_affordable(engine, target, row) or not _generic_in_range(engine, target, attacker, row, subject=target, source=attacker):
                    continue
                if not _consent(engine, row, target, "ATTACK_MISSED", trigger={
                        "actor_id": attacker.entity_id, "target_id": target.entity_id,
                        "source_id": spec.get("source_definition_id"), "action_name": spec.get("action_name")}):
                    continue  # "Ask me": the player passed
                with _reaction_activation(engine, target, attacker, row) as permitted:
                    if not permitted:
                        continue
                    _open(engine, row, target, (attacker.entity_id,), "ATTACK_MISSED", {"natural_1": True})
                    if not _spend_generic(engine, target, row):
                        continue
                    spend_reaction(engine, target, row)
                    _run_generic_effects(engine, target, attacker, row, row.get("effects") or [], intent)
                    engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=target.entity_id, target_ids=(attacker.entity_id,),
                                         payload={"checkpoint": "ATTACK_MISSED", "natural_1": True})
                    break
    answer_attack(engine, attacker, target, spec, intent, "missed", ranged)
    _offer_ally_missed(engine, target, attacker, spec, intent)
    on_event(engine, {"kind": "missed", "actor": attacker, "subject": target, "ranged": ranged, "source_id": spec.get("source_definition_id"),
                      "attack_spec": spec})


def answer_attack(engine, attacker, target, spec, intent, kind, ranged):
    checkpoint = "ATTACK_MISSED" if kind == "missed" else "ATTACK_REDUCED"
    for row in _ordered_generic_rows(engine, target.entity_id, kind, attacker):
        with _row_guard(engine, target, attacker, row):
            if not _attack_ok(engine, target, row, attacker, target, spec, ranged) or not _can_trigger(engine, target, row):
                continue
            if not _generic_affordable(engine, target, row) or not _generic_in_range(engine, target, attacker, row, subject=target, source=attacker):
                continue
            if not _subject_ok(engine, target, attacker, row):
                continue
            if not _consent(engine, row, target, checkpoint, trigger={
                    "actor_id": attacker.entity_id, "target_id": target.entity_id,
                    "source_id": spec.get("source_definition_id"), "action_name": spec.get("action_name")}):
                continue  # "Ask me": the player passed
            with _reaction_activation(engine, target, attacker, row) as permitted:
                if not permitted:
                    continue
                _open(engine, row, target, (attacker.entity_id,), checkpoint)
                if not _spend_generic(engine, target, row):
                    continue
                spend_reaction(engine, target, row)
                _run_generic_effects(engine, target, attacker, row, row.get("effects") or [], intent, attack_spec=spec)
                engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=target.entity_id, target_ids=(attacker.entity_id,),
                                     payload={"checkpoint": checkpoint})
                break


# ---------------------------------------------------------------- technique_targets / technique_used
def _technique_types(typed: dict[str, Any]) -> list[str]:
    from .factory_compiler import _every_row

    return list(dict.fromkeys(kind.lower() for row in _every_row(typed.get("effects")) if row.get("type") in ("damage", "extra_damage")
                              for kind in row.get("damage_types") or []))


def _offer_technique_reaction(engine: Any, reactor: Any, actor: Any, kind: str, numbers: dict[str, Any], intent: Any = None,
                              spoken: bool = False, incoming: dict[str, Any] | None = None) -> None:
    """One technique_targets/technique_used row: a penalty or disadvantage against
    the ability about to run, an AC or save bonus for the reactor, or a counter (damage to the user).
    ``costless_when`` cases (e.g. {"repeats": "phrase"}) waive the price and add their effects, not another Reaction.
    ``numbers`` is the caller's own per-activation copy of typed["numbers"] (combat/typed_executor.py's
    resolve_typed), so mutating attack_bonus/save_dc here never leaks into the character's other actions.
    ``incoming`` is that ability's own typed data, used to tell a hostile use from a beneficial one: a row that
    answers a hostile effect (combat/typed_reactions._answers_a_hostile_effect) stays closed when what arrived
    was a benefit. Omitted, the row is judged as before.

    A row that prints "Disadvantage on the attack roll" or "Advantage on the triggering saving throw" answers a
    roll of the technique that is still in flight: neither roll has happened yet at this checkpoint. When
    ``incoming`` is supplied, those modes are granted on that activation's own typed data
    (``incoming["reaction_attack_modes"]`` for the attack roll that targeted the reactor, ``incoming["reaction_save_modes"]`` for the reactor's
    save), so they shape this activation's roll and nothing later -- the historical next-attack modifier never
    checks whether the technique it answered even had an attack roll (a save-only
    technique left Disadvantage outstanding on the caster's next, unrelated attack)."""
    from .event_filters import brings, fits

    pending = getattr(engine, "_typed_pending_technique", None) or {}
    used = incoming or (pending["context"].typed if pending else None)
    against = brings(used)
    adverse = incoming is None or _incoming_is_adverse(actor, reactor, incoming)
    reacted = False
    for row in _ordered_generic_rows(engine, reactor.entity_id, kind):
        with _row_guard(engine, reactor, actor, row):
            if getattr(engine, "_typed_countered", False) or reacted and not row.get("free"):
                continue
            if kind == "technique_targets" and not adverse and _answers_a_hostile_effect(row):
                continue  # a benefit aimed at you is not an attack: a reflection or a counter has nothing to answer
            if kind == "technique_used" and int(numbers.get("_cp_cost") or 0) < int(row.get("min_cp_cost") or 0):
                continue  # CP thresholds exclude payment solely in other resources.
            if kind == "technique_used" and (bool(row.get("allies_only")) != (reactor.team_id == actor.team_id)
                                             or (row.get("requires_hearing_technique") and not spoken)
                                             or int(row.get("min_cost") or 0) > int(numbers.get("_cost") or 0)):
                continue
            pending = getattr(engine, "_typed_pending_technique", None) or {}
            for case in row.get("costless_when") or ():
                if fits(engine, reactor, case, {"actor": actor, "subject": actor, "source_id": pending.get("technique")}):
                    row = {**row, "costs": [], "effects": [*row["effects"], *case.get("effects", [])]}
                    break
            if not _can_trigger(engine, reactor, row) or not _generic_affordable(engine, reactor, row) or not _generic_in_range(engine, reactor, actor, row):
                continue
            if row.get("where") and not any(fits(engine, reactor, row["where"], {"actor": actor, "subject": subject, "source_id": pending.get("technique"),
                                                                                       "via": pending["context"].source if pending else None,
                                                                                       "typed": used, "against": against,
                                                                                       "ranged": bool(pending) and (pending["context"].typed.get("range_ft") or 0) > 5})
                                            for subject in (pending["context"].targets if pending else ()) or [actor]):
                continue
            if not _subject_ok(engine, reactor, actor, row):
                continue
            if pending and '"$triggering_type"' in json.dumps(row.get("effects")):  # "its damage type": all the technique can deal
                kinds = _technique_types(used)
                if not kinds:  # it deals no damage: nothing of its type to take
                    from .factory_compiler import _every_row

                    for menu in _every_row(row := copy.deepcopy(row)):
                        if menu.get("type") == "choose_effects":
                            menu["options"] = [option for option in menu["options"] if '"$triggering_type"' not in json.dumps(option)]
                row = {**row, "effects": json.loads(json.dumps(row["effects"]).replace('"$triggering_type"', json.dumps(kinds)[1:-1]))}
            effects = row.get("effects") or []
            penalty_effects = [e for e in effects if isinstance(e, dict) and e.get("type") == "attack_modifier" and e.get("applies_to", "attacker") != "self"]
            # A bonus to "the saving throw"/"your save" (the same idiom on_save
            # already reads for a generic "save" row): applied as a DC reduction on this activation's
            # own numbers, since the ability's own save roll has not happened yet at this checkpoint.
            save_bonus_effects = [e for e in effects if isinstance(e, dict) and e.get("type") == "attack_modifier" and e.get("applies_to") == "self"
                                  and (require_roll_target(e, row["feature_id"]) or {}).get("kind") == "save"]
            ac_effects = [e for e in effects if isinstance(e, dict) and e.get("type") == "ac_bonus"]
            # Only a Disadvantage typed as this roll (`roll` == "triggering_attack") modifies the attack roll. An untagged
            # disadvantage ("its next Concentration saving throw") names no roll, so it is not written onto the attack roll
            # here; it runs through the generic effects below like any other typed effect (optional item).
            attack_disadvantage_rows = [e for e in effects if isinstance(e, dict) and e.get("type") == "disadvantage"
                                        and e.get("roll") == "triggering_attack"]
            disadvantage = bool(attack_disadvantage_rows)
            # A mode this row prints for the triggering roll: it names the roll of the technique in flight (see the
            # docstring). Which roll it modifies is typed on the row as `roll` ("triggering_attack" or "triggering_save",
            # abilities); the presentation text in `on` decides nothing (PRIVCONV). Only a row answered with that
            # technique's own typed data can scope the grant this way.
            in_flight = incoming is not None
            triggering_save_advantage = in_flight and any(
                isinstance(e, dict) and e.get("type") == "advantage" and e.get("roll") == "triggering_save"
                for e in effects)
            granted_modes = [e for e in effects if in_flight and isinstance(e, dict)
                             and e.get("type") in ("advantage", "disadvantage")
                             and e.get("roll") in ("triggering_attack", "triggering_save")]
            handled = [*penalty_effects, *save_bonus_effects, *ac_effects, *granted_modes]
            penalty = sum(_generic_amount(engine, reactor, row, e) for e in penalty_effects)
            save_bonus = sum(_generic_amount(engine, reactor, row, e) for e in save_bonus_effects)
            ac_amount = sum(_ac_amount(engine, reactor, row, e) for e in ac_effects)
            screen = next((e for e in effects if e.get("behind_ft")), None)
            if screen:
                from .stealth import sees
                from .mythic import KEY
                if not _technique_types(used) or not sees(engine, reactor, actor) or used["source"].startswith(KEY):
                    continue
                handled.append(screen)
            cover = next((e for e in effects if e.get("cover_hits")), None)
            if cover:
                from .kept_kinds import kept
                flight = pending["context"]
                allies = [a for a in flight.targets if a is not reactor and a.team_id == reactor.team_id
                          and engine._distance_actor_to_actor(reactor, a) <= cover["within_ft"]]
                matches = [k for k in _technique_types(used) if k.upper() in kept(engine, reactor, cover["resource_id"])]
                if not allies or not matches:
                    continue
            if not _consent(engine, row, reactor, "TECHNIQUE_DECLARED", trigger={
                    "actor_id": actor.entity_id, "target_id": reactor.entity_id,
                    "source_id": pending.get("technique"), "action_name": pending.get("action_name")}):
                continue  # "Ask me": the player passed
            with _reaction_activation(engine, reactor, actor, row) as permitted:
                if not permitted:
                    continue
                _open(engine, row, reactor, (actor.entity_id,), "TECHNIQUE_DECLARED", {"kind": kind})
                ac_amount = reaction_defense_amount(engine, reactor, row, ac_amount)
                if not _spend_generic(engine, reactor, row):
                    continue
                spend_reaction(engine, reactor, row)
                if screen:
                    cut = _generic_amount(engine, reactor, row, screen)
                    cells = set(engine._actor_cells(reactor))
                    cuts = used.setdefault("reaction_damage_cuts", {})
                    for target in pending["context"].targets:
                        if target is reactor or (engine._distance_actor_to_actor(reactor, target) <= screen["behind_ft"]
                                and cells.intersection(engine.grid.ray_cells(actor.position, target.position)[1:-1])):
                            cuts[target.entity_id] = cuts.get(target.entity_id, 0) + cut
                if cover:
                    from .kept_kinds import spent
                    kind_hit = matches[0].upper()
                    spent(engine, reactor, cover["resource_id"], kind_hit, row["feature_id"])
                    for recipient in [reactor, *allies]:
                        answer = cover["cover_hits"] if recipient is reactor else cover["others"]
                        response = next(r for r in engine.typed_reaction_rows[reactor.entity_id] if r["name"] == answer)
                        if recipient is reactor:
                            _spend_once(engine, reactor, response)
                        flight.damage_cache["covered", recipient.entity_id, kind_hit] = (reactor, response)
                    effects = [e for e in effects if e is not cover]

                if penalty:
                    numbers["attack_bonus"] = int(numbers.get("attack_bonus") or 0) - penalty
                if save_bonus:
                    numbers["save_dc"] = max(0, int(numbers.get("save_dc") or 0) - save_bonus)
                if ac_amount:
                    engine._add_modifier(reactor, row["feature_id"], "armor_class", "ADD", ac_amount, "SELF", expires_on="START_OF_SELF_NEXT_TURN")
                if disadvantage:
                    if in_flight:
                        # The attack roll that targeted this reactor, and no other target's roll from the same
                        # technique (a multi-target technique): typed_executor's attack loop reads it per target.
                        incoming.setdefault("reaction_attack_modes", {})[reactor.entity_id] = "DISADVANTAGE"
                    else:
                        engine._add_modifier(actor, row["feature_id"], "attack_mode", "SET", "DISADVANTAGE", "NEXT_ATTACK", expires_on="CONSUMED")
                if triggering_save_advantage:
                    # This reactor's save against this same technique (typed_executor._save_each reads it), so a
                    # later save -- or another creature's -- is untouched.
                    incoming.setdefault("reaction_save_modes", {})[reactor.entity_id] = "ADVANTAGE"
                rest = [e for e in effects if e not in handled and not any(e is d for d in attack_disadvantage_rows)]
                if row.get("after") == "event":
                    rest = [{"type": "after_technique", "effects": rest}]
                _run_generic_effects(engine, reactor, actor, row, rest, intent)
                engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=reactor.entity_id, target_ids=(actor.entity_id,),
                                     payload={"checkpoint": "TECHNIQUE_DECLARED", "kind": kind, "attack_penalty": penalty,
                                              **({"reduction": cut} if screen else {}),
                                              "save_bonus": save_bonus, "ac_bonus": ac_amount, "disadvantage": disadvantage})
                reacted = reacted or not row.get("free")  # one Reaction to a technique; free responses still answer it


# ---------------------------------------------------------------- on_event
# One seam for every non-Reaction "when X happens" rule (the Bible is LAW; the GM is
# automated). A typed ``on_event`` row (abilities) names an engine event and the effects that run
# after it; this dispatcher collects those rows from every active mechanic and matches them. It is inert
# for a character whose data names none. Interceptors (replace a save, redirect a teleport) are not riders
# and stay in the reaction machinery.
_ON_EVENT_DEPTH = 0
_ON_EVENT_MAX_DEPTH = 8


def _only_one(engine: Any, owner: Any, row: dict[str, Any]) -> dict[str, Any] | None:
    """A row of a family of which one ability may answer each turn ("apply 1 Motion talent per movement sequence"): None when
    another did. The trait "one_more" of that family allows a second ability at its cost."""
    from .source_compilation import _traits

    family = {other["feature_id"] for other in _rows(engine, owner.entity_id, "on_event") if other.get("only_one") == row["only_one"]}
    used = set()
    for event in reversed(engine.events):
        if event.event_type == "TURN_STARTED":
            break
        if event.event_type == "PASSIVE_TRIGGERED" and event.actor_id == owner.entity_id:
            used.add(event.source_definition_id)
    used &= family
    if row["feature_id"] in used:
        return row
    if not used:
        return {**row, "optional": len(family) > 1}
    more = next((trait for trait in _traits(engine, owner, "one_more") if trait["of"] == row["only_one"]), None)
    if more is None or len(used) > 1:
        return None
    return {**row, "optional": True, "costs": [*(row.get("costs") or []), *more["costs"]]}


def _on_event_name(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(value or "").lower()).strip("_")


@lru_cache
def _event_kinds(names):
    return tuple(map(_on_event_name, names))


def _listens(row, kind):
    names = row.get("event")
    return not names or kind in _event_kinds(tuple(names) if isinstance(names, list) else (names,))


def _on_event_matches(engine: Any, owner: Any, row: dict[str, Any], event: dict[str, Any]) -> bool:
    return _listens(row, _on_event_name(event.get("kind"))) and _event_applies(engine, owner, row, event)


def _event_applies(engine, owner, row, event):
    """Check cause, watcher, mark, condition, damage type, surface and range for a matching event kind."""
    def bears(subject: Any, name: str) -> bool:
        from .borrowed_abilities import shared_mark
        # The same pre-strike Opened read ``if_marked`` uses (_bore_mark): a strike that Opens its
        # target itself must not satisfy an "already Opened" gate by the mark it is placing.
        if str(name or "") in ("", "*"):
            return bears_mark(subject, owner.entity_id, None)
        was = opened_before(engine, owner.entity_id, subject.entity_id) if _mark_slug(name) == "opened" else None
        return was if was is not None else shared_mark(engine, owner, subject, name)

    # A row does not answer the event its own effects just caused (a save that applies Prone must not
    # re-trigger the row that made it). Opt in with "answers_own" for a rule that really reads itself.
    if event.get("source_id") and str(event["source_id"]) == str(row.get("feature_id")) and not row.get("answers_own"):
        return False
    actor, subject = event.get("actor"), event.get("subject") or event.get("actor")
    watcher = str(row.get("watcher") or ("any_creature" if row.get("by") or row.get("on") else "self"))
    if watcher == "self":
        if owner is not actor and owner is not subject:
            return False
    elif watcher == "target":
        if subject is None or subject is owner:
            return False
        # Who caused it: the row owner, or the event names this character's own feature.
        if actor is not None and actor is not owner and str(event.get("source_id") or "") != str(row.get("feature_id") or ""):
            return False
    elif watcher == "ally":
        if subject is None or subject is owner or subject.team_id != owner.team_id:
            return False
    elif watcher == "marked":
        mark = row.get("mark")
        if subject is None or not bears(subject, str(mark or "")):
            return False
    elif watcher != "any_creature":
        return False
    mark = row.get("mark")
    if mark:
        event_mark = event.get("mark")
        if event_mark is not None:
            if str(mark) != "*" and _on_event_name(event_mark) != _on_event_name(mark):
                return False
        elif not bears(actor if subject is owner or row.get("to") == "actor" else subject, str(mark)):
            return False
    if row.get("condition") and _on_event_name(event.get("condition")) != _on_event_name(row["condition"]):
        return False
    # The printed cause is a fragment of the event's source identity ("your Beauty talent" =
    # tianxia.talent.beauty, "your Unarmed Shove" = unarmed.shove_prone): the source id names it.
    cause = str(row.get("cause") or "")
    if cause and cause.lower() not in str(event.get("source_id") or "").lower():
        return False
    if row.get("same_surface"):
        from .surface_contact import connected
        if subject is None or not connected(engine, owner, subject):
            return False
    if row.get("damage_type") and event.get("damage_type") and str(row["damage_type"]).upper() != str(event["damage_type"]).upper():
        return False
    range_ft = int(row.get("range_ft") or 0)
    if range_ft and subject is not None and subject is not owner and engine._distance_actor_to_actor(owner, subject) > range_ft:
        return False
    from .event_filters import fits

    return fits(engine, owner, row, event)


def _with_lent(engine: Any, owner: Any, rows: list[dict[str, Any]]) -> Any:
    """These rows for their owner, and each it lends (``lent_to``) for every ally in that state too.
    ``to_lender``: when the ally triggers it, the giver gets the effect with these limits ({"once": "round"})."""
    from .event_filters import _in_state

    for row in rows:
        yield owner, row
        for ally in engine.state.actors.values() if row.get("lent_to") else ():
            if ally.active and ally is not owner and ally.team_id == owner.team_id and _in_state(engine, owner, ally, row["lent_to"]):
                yield ally, {**row, **row["to_lender"], "lender": owner} if row.get("to_lender") else row


def on_amount(engine: Any, event: dict[str, Any]) -> None:
    """An event whose ``amount`` its rows read as "trigger_damage" (damage or healing that did not happen)."""
    before, engine._typed_trigger_damage = getattr(engine, "_typed_trigger_damage", 0), event["amount"]
    on_event(engine, event)
    engine._typed_trigger_damage = before


def roll_adjusted(engine: Any, actor: Any, roller: Any, amount: int, source_id: str) -> None:
    """The actor's ability added this much to a creature's d20 roll, or took it off."""
    if amount:
        on_amount(engine, {"kind": "roll_raised" if amount > 0 else "roll_lowered", "actor": actor, "subject": roller, "amount": abs(amount), "source_id": source_id})


def _with_facts(engine: Any, owner: Any, row: dict[str, Any], event: dict[str, Any], cause: dict[str, Any]) -> dict[str, Any] | None:
    """The event with what the row reads beside it, or None where there is no such thing: the area ``crossed``, the creature held at the
    place the owner acts from (``to: "captive"``), the Aspect the subject used last (``against_last_aspect`` pairs it with the hit's own),
    the condition whose arrival set this event off (``triggering_condition``)."""
    if row.get("crossed"):
        from . import zones

        event = {**event, "crossed": next((zone.zone_id for a, b in zip(event["path"], event["path"][1:]) for zone in zones.owned(engine, owner, row["crossed"])
                                           if zones._crosses(engine, event["subject"], zone, "any", a, b)), None)}
        if not event["crossed"]:
            return None
    if row.get("to") == "origin":
        from .action_geometry import record_for

        origin = engine.state.actors.get((record_for(engine, owner) or {}).get("id"))
        if not origin:
            return None
        event = {**event, "origin": origin}
    if row.get("to") == "captive":
        from .action_geometry import record_for
        from .object_interaction import bound

        origin = record_for(engine, owner)
        guarded = origin and bound(engine.state.objects.get(origin["id"]))
        captive = guarded and engine.state.actors.get(guarded.get("holder"))
        if not captive or not captive.active or captive is event.get("subject"):
            return None
        event = {**event, "captive": captive}
    if pairs := row.get("against_last_aspect"):
        last = next((used["aspect"] for act in reversed(engine.events) if act.event_type == "INTENT_ACCEPTED" and act.actor_id == event["subject"].entity_id
                     and (used := _typed(engine, act.source_definition_id)).get("aspect") and not used.get("weapon")), "").split(".")[-1]
        hit = (event.get("typed") or _typed(engine, event.get("source_id"))).get("aspect") or ""
        if not last or pairs.get(hit.split(".")[-1]) != last:
            return None
        event = {**event, "last_aspect": last}
    if row.get("triggering_condition"):
        event = {**event, "instance": next((held.instance_id for held in reversed(event["subject"].conditions.values()) if cause.get("kind") == "condition_gained"
                                            and held.condition_id == "condition:typed." + cause["condition"] and held.source_actor_id == cause["actor"].entity_id), None)}
    return event


def on_event(engine: Any, event: dict[str, Any]) -> None:
    """Dispatch one engine event to every active mechanic's ``on_event`` rows.

    ``event`` is ``{kind, actor, subject, damage_type, ability, amount, source_id}`` (missing keys are
    None; ``mark`` and ``condition`` join them for a spend/condition event, ``attack_spec`` for an attack about to be rolled). A row lands on the subject, or with
    ``"to": "actor"`` on whoever did it (its ``mark`` is then read there), ``"to": "attacker"`` on whose damage was reduced; an effect's "$event" (its condition, a push's heading) is the event's own. ``kind`` is a name from
    combat/reaction_triggers.py RUNNABLE_KINDS. Each matching row runs at most once per its own
    ``once`` limit, through the existing typed executor, without spending a Reaction. Default-inert:
    no ``on_event`` row means no state change at all. A row with ``about: "actor"`` is about whoever did it: its limits
    and its effects read that creature as the subject ("creatures that damage another take ..."); ``about: "attacker"``
    is about whoever dealt the damage a Reaction reduced. ``lent_to``: a state; an ally in it towards the owner has the row too, as its own. ``costless_when``: [limits, ...]: when any of these holds on top
    of its own, the row costs nothing. ``each_post`` ("boundary"): across that area, count the limit by the post nearest the actor.
    ``chooser: "actor"`` asks the event actor whether to take an optional effect, without changing whose resources it uses.
    ``keep_group`` remembers that once_group's resolved choice and recipient on the technique in flight. ``cycle``
    counts successful departures from consecutive ``while`` states, across turns; closing the circle repeats that
    technique's ``repeat`` group against a different creature within ``within_ft`` of the original recipient.
    ``triggering_condition`` supplies the parent event's new condition as ``$event:instance`` for a nested ending's ``maker_if``.
    ``crossed: "rift"`` on forced_moved binds the crossed area as ``$event:crossed``.
    In a collision the ``subject`` was moved and ``"about": "struck"`` reads the creature it was driven into; ``squares_left`` is the movement not done.
    """
    global _ON_EVENT_DEPTH
    if not event.get("kind") or _ON_EVENT_DEPTH >= _ON_EVENT_MAX_DEPTH:
        return
    from .event_filters import _in_state, arms_used, fits
    from .pressure import generate
    from . import mythic, zones
    from .turn_uses import reaction_allowed

    outer = getattr(engine, "_event_told", {}), getattr(engine, "_event_doer", None)
    _ON_EVENT_DEPTH += 1
    try:
        told = event
        kind = _on_event_name(told["kind"])
        for owner in list(engine.state.actors.values()):
            if not owner.active or owner.entity_id not in getattr(engine, "typed_actor_ids", set()):
                continue
            before_move = dict(owner.resources) if told["kind"] == "seated_move" else {}
            for row in engine.typed_passive_rows.get(owner.entity_id, ()):
                if row["block"] == "generate":
                    generate(engine, owner, row, told)
            for owner, row in _with_lent(engine, owner, _rows(engine, owner.entity_id, "on_event")):
                # A deferred row also listens for the movement that completes it.
                if not (told["kind"] == "moved" and row.get("after_move")) and not _listens(row, kind):
                    continue
                event = {**told, "subject": told.get(row["about"])} if row.get("about") else told
                if row.get("about") and event["subject"] is None:
                    continue
                if row.get("held_before") and not all(before_move.get(pool, 0) >= amount for pool, amount in _listed_costs(row)):
                    continue
                if told["kind"] == "collided":
                    row = {**row, "numbers": {**(row.get("numbers") or {}), "squares_left": told["amount"] // engine.grid.square_size_ft},
                           "struck": told["struck"] and told["struck"].entity_id}
                if told["kind"] == "paid" and row.get("spent"):  # how much of what the row names was paid
                    row = {**row, "numbers": {**(row.get("numbers") or {}), "pool_spent": sum(
                        told["amounts"].get(name, 0) for name in ([row["spent"]] if isinstance(row["spent"], str) else row["spent"]))}}
                with _row_guard(engine, owner, event.get("subject") or event.get("actor"), row):
                    if any(cost_dict(cost)["resource_id"] == "cp" for cost in row.get("costs") or []):
                        row = {**row, "costs": [_path_cost(owner, cost_dict(cost)) for cost in row["costs"]]}  # "1 CP": their own pool
                    if distance := row.get("after_move"):
                        if event.get("actor") is not owner:
                            continue
                        key = "before_move:" + row["once_group"]
                        if event["kind"] == "moved":
                            previous = owner.turn_flags.get(key)
                            if not previous or previous[0] != zones._turn_key(engine):
                                continue
                            event = {**event, "subject": engine.state.actors[previous[1]]}
                        elif _event_applies(engine, owner, row, event):
                            owner.turn_flags[key] = [zones._turn_key(engine), event["subject"].entity_id]
                        else:
                            continue
                        if not _in_state(engine, owner, owner, f"moved {distance}"):
                            continue
                    elif row.get("held_back") or not _event_applies(engine, owner, row, event):
                        continue
                    if (row.get("each_creature") or row.get("each_target")) and event.get("subject"):
                        counted = event["actor" if row.get("each_creature") == "actor" else "subject"]
                        row = {**row, "once_group": f"{row.get('once_group') or row['feature_id']}:{counted.entity_id}"}
                    if row.get("each_weapon"):
                        row = {**row, "once_group": f"{row.get('once_group') or row['feature_id']}:{(arms_used(engine, owner, upto=event.get('source_id')) or [''])[0]}"}
                    if row.get("each_post"):
                        from . import zones, object_interaction
                        posts = (post for zone in zones.owned(engine, owner, row["each_post"])
                                 if zones.actor_inside_zone(engine, event["actor"], zone) != zones.actor_inside_zone(engine, event["subject"], zone)
                                 for post in object_interaction.standing_posts(engine, zone.zone_id))
                        post = min(posts, key=lambda p: engine._distance_actor_to_cell(event["actor"], p.position), default=None)
                        if not post:
                            continue
                        row = {**row, "once_group": f"{row.get('once_group') or row['feature_id']}:{post.object_id}"}
                    if _once_used(engine, owner, row) or mythic.answers_itself(engine, row, told):
                        continue
                    event = _with_facts(engine, owner, row, event, outer[0] if _ON_EVENT_DEPTH > 1 else {})
                    if event is None:
                        continue
                    if row.get("only_one"):
                        row = _only_one(engine, owner, row)
                    if row and any(fits(engine, owner, {**row, **case}, event) for case in row.get("costless_when") or ()):
                        row = {**row, "costs": []}
                    if row is None or not _generic_affordable(engine, owner, row) or reaction_allowed(engine, owner, row) is False:
                        continue
                    spends_reaction = row.get("free") is False
                    if spends_reaction and not can_react(engine, owner, row, free=False):
                        continue
                    if row.get("optional") and not _consent(engine, row, event["actor"] if row.get("chooser") == "actor" else owner, str(event.get("kind")).upper()):
                        continue  # a paid or optional row is never taken against its player's "Ask me"
                    if label := row.get("weapon_of_actor"):
                        from .event_filters import weapon_stamp
                        bearer, stamp = weapon_stamp(engine, owner, label, event)
                    if not _spend_generic(engine, owner, row):
                        continue
                    if label:
                        bearer.turn_flags["broken_stamp"] = stamp.data["object"]
                        engine._remove_condition_instance(bearer, stamp.instance_id, row["feature_id"])
                    if spends_reaction and not spend_reaction(engine, owner, row):
                        continue
                    subject = event.get("subject") or event.get("actor")
                    if event.get("actor") is not None and subject is owner:
                        subject = event["actor"]  # what happens to the owner is answered on whoever did it
                    if row.get("to"):
                        subject = event.get(row["to"])
                    engine._append_event("PASSIVE_TRIGGERED", row["feature_id"], actor_id=owner.entity_id,
                                         target_ids=(subject.entity_id,) if subject is not None else (),
                                         payload={"on_event": str(event.get("kind")), "limit": str(row.get("once") or "")})
                    engine._event_doer = getattr(event.get("actor"), "entity_id", None)  # on_doer
                    engine._event_told = event
                    before = getattr(engine, "_typed_trigger_damage", 0)
                    engine._typed_trigger_damage = int(event.get("amount") or 0) or before  # what "equal damage" reads, or the CP spent
                    typed = event.get("typed") or _typed(engine, event.get("via") or event.get("source_id"))
                    resolved = _run_generic_effects(engine, row.get("lender", owner), subject, row, _of_event(row.get("effects") or [], {**event, "typed": typed}),
                                         critical=bool(event.get("critical")) and owner is event.get("actor"),
                                         protects=event.get("subject") if row.get("to") == "attacker" else None,
                                         attack_spec=event.get("attack_spec"), doer=event.get("attacker") or event.get("actor"))
                    if circle := row.get("cycle"):
                        from .typed_executor import active, state

                        steps, name = circle["states"], circle["name"]
                        previous = active(engine, owner, name, payload=row["while"])
                        count = previous.data["holds"] + 1 if previous else 1
                        following = steps[(steps.index(row["while"]) + 1) % len(steps)]
                        state(resolved, {"name": name, "label": circle["label"], "menu": name, "option": following,
                                         "applies_to": "self", "duration": "special", "holds": count % len(steps), "keeps": "new"})
                        if count == len(steps) and (saved := event["resolved"].get(circle["repeat"])) and saved["effects"]:
                            _run_generic_effects(engine, owner, saved["target"], saved["row"], [
                                {"type": "extra_targets", "count": 1, "who": saved["who"], "prefer": "all", "sight": False,
                                 "range_ft": 0, "within_ft_of_first": circle["within_ft"], "effects": saved["effects"]}])
                    engine._typed_trigger_damage = before
    finally:
        _ON_EVENT_DEPTH -= 1
        if _ON_EVENT_DEPTH:  # the answer that set this off goes on with its own event
            engine._event_told, engine._event_doer = outer


def support_added(engine: Any, actor: Any, subject: Any, source_id: str, support: str, amount: int) -> int:
    """What is added to healing, Temporary HP or a damage reduction before it lands ("add your Proficiency Bonus to one
    healing, temporary Hit Point or damage reduction value"): the "add_support" effects of the rows that answer it."""
    before = getattr(engine, "_support_added", 0)
    engine._support_added = 0
    on_event(engine, {"kind": "support", "support": support, "actor": actor, "subject": subject, "source_id": source_id, "amount": amount})
    added, engine._support_added = engine._support_added, before
    return added


def _path_cost(owner: Any, cost: dict[str, Any]) -> dict[str, Any]:
    if cost["resource_id"] != "cp":
        return cost
    return {**cost, "resource_id": resource_costs.of(owner, at_least=cost["amount"]) or "cp"}


def on_own_event(engine: Any, actor: Any, other: Any | None, kind: str, *, ranged: bool | None = None,
                 accept: Any = None, source_id: str | None = None, action_name: str | None = None, against: Any = None, critical: bool = False,
                 via: str | None = None, ability: str | None = None, action: str | None = None, damage_type: str | None = None,
                 strike: dict[str, Any] | None = None, hit=None) -> None:
    """The character's own act: "after you
    hit", "when you reduce a creature to 0 HP", "when a creature fails a saving throw against you" -- mostly a
    Aspect's or Foundation's resource generation. Every eligible free row fires (each has its own once-per
    limit); at most one row that spends the Reaction does."""
    if actor is None or actor.entity_id not in getattr(engine, "typed_actor_ids", set()):
        return
    from .event_filters import fits
    from .typed_executor import bears_mark, run_watches

    event = {"kind": kind, "actor": actor, "subject": other or actor, "source_id": source_id, "via": via, "ranged": ranged, "against": against, "critical": critical, "ability": ability, "action": action,
             "damage_type": damage_type, "strike": strike}  # strike: the weapon a power made this attack with
    if kind == "initiative":
        wheel_moves.initiative(engine, actor)
    _expire_marks(engine)
    if hit is None:
        run_watches(engine, actor, other, kind)
    reacted = False
    for row in _ordered_generic_rows(engine, actor.entity_id, kind):
        with _row_guard(engine, actor, other, row):
            if (reacted and not row.get("free")) or not _can_trigger(engine, actor, row) or not _generic_affordable(engine, actor, row):
                continue
            if ranged is not None and not _generic_kind_ok(row, ranged=ranged, melee=not ranged):
                continue
            if accept is not None and not accept(row) or action and row.get("action") != action:
                continue  # the kind's own limit (which action, which ability, which roll)
            if not _generic_in_range(engine, actor, other, row) or not _subject_ok(engine, actor, other, row):
                continue
            if row.get("where") and not fits(engine, actor, row["where"], event):
                continue
            if row.get("requires_self_mark") and not bears_mark(actor, actor.entity_id, row["requires_self_mark"]):
                continue  # e.g. Yang's Complete Force: only while you bear your own Kindled Mark
            target_ids = (other.entity_id,) if other is not None else ()
            if not _consent(engine, row, actor, kind.upper(), trigger={
                    "actor_id": actor.entity_id, "target_id": (other or actor).entity_id,
                    "source_id": source_id, "action_name": action_name or row.get("source_name"),
                    "trigger_kind": kind}):
                continue  # "Ask me": the player passed
            # Named free follow-ups ride the original ability. Other free
            # reactions still create an independent causal activation.
            with _reaction_activation(engine, actor, other, row,
                                      same_activation=kind == "own_ability" and bool(row.get("free"))) as permitted:
                if not permitted:
                    continue
                _open(engine, row, actor, target_ids, kind.upper())
                if not _spend_generic(engine, actor, row):
                    continue
                if not row.get("free"):
                    spend_reaction(engine, actor, row)
                    reacted = True
                move = wheel_moves.answer(engine, actor, row, other)
                _run_generic_effects(engine, actor, other, row, row.get("effects") or [], critical=critical, hit=hit)
                if hit is None:
                    wheel_moves.finish(*move)
                elif move[0]:
                    from .hit_settlement import consequence
                    consequence(hit, lambda move=move: wheel_moves.finish(*move))
                engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=actor.entity_id, target_ids=target_ids,
                                     payload={"checkpoint": kind.upper()})
    if hit is not None:
        return
    if kind == "own_hit" and not ranged:
        wheel_moves.melee_hit(engine, actor, other, critical)
    # After the Reactions, so their order is unchanged.
    on_event(engine, event)


# ---------------------------------------------------------------- step 8: other creatures' events
# Effect types that answer the ability aimed at the reactor by undoing it and turning it back on whoever aimed
# it. They are the clearest "you are being attacked" responses there are, and they are named here as a kind
# rather than per ability: a reflection (tianxia.talent.talismans.talisman_god_body_heavenly_seals#talisman_reflection, "on a success, redirect
# the effect toward its source") does nothing sensible to a heal an ally just cast on you.
_ANSWERS_A_HOSTILE_EFFECT = {"negate_attack", "interpose"}


def _answers_a_hostile_effect(row: dict[str, Any]) -> bool:
    """Whether a reaction row is written to answer an ability aimed to HURT the reactor: it acts against the
    creature that used the ability (_stance "harmful": a penalty, a condition, damage), or it undoes the
    incoming effect and turns it back on its source. Such a row is the printed reading of "you are being
    targeted by a hostile effect" and must stay closed when what arrived is a benefit instead (an
    ally's Healing Talisman is a single-target supernatural effect, but an ally's heal is not an attack, and
    answering it spent the recipient's Reaction, 5 CP and a prepared talisman to redirect the heal at the
    healer). A row that only helps the reactor -- an AC bonus, resistance, a free escape -- is not one of
    these and still answers."""
    effects = _walk_effects(row.get("effects") or [])
    return any(effect.get("type") in _ANSWERS_A_HOSTILE_EFFECT or effect.get("answers_hostile") for effect in effects) or _stance(row) == "harmful"


def _incoming_is_adverse(actor: Any, target: Any, typed: dict[str, Any]) -> bool:
    """Whether the ability about to run is aimed to hurt ``target`` -- the question every "you are being
    targeted by a hostile effect" reading turns on. Another team's ability is hostile by default; an ally's is
    hostile only when it actually carries harm at its recipient, so a heal or a buff cast on you by an ally is
    not an attack. Effects aimed at the caster or at allies are not harm toward the target, and a reviewed
    "stance": "helpful" effect is the price of surviving, not an attack (the same idiom _stance honours).
    A once-per-creature mark records benefit usage; it does not impose harm on the recipient."""
    from .area_recipients import effect_recipient_scope, harmful_area_subject_allowed
    area = typed.get("area") or {}
    if area.get("size_ft"):
        def adverse(effects, inherited=None, saving_throw=False):
            for effect in effects or ():
                scope = effect_recipient_scope(effect, inherited)
                # A branch cannot reach somebody excluded by its enclosing
                # save/attack, even if a child declares a wider area scope.
                if scope == "self" or effect.get("stance") == "helpful" or \
                        not harmful_area_subject_allowed(actor, target, area, effect,
                                                         inherited=scope):
                    continue
                harm = classify_effect(effect, saving_throw=saving_throw, recursive=False, source_id=typed.get("source"))
                if harm is True or (harm is None and not list(effect_children(effect)) and
                                    actor.team_id != target.team_id):
                    return True
                if adverse(effect_children(effect), scope, saving_throw or effect.get("type") == "save"):
                    return True
            return False
        return adverse(typed.get("effects"))
    if getattr(actor, "team_id", None) != getattr(target, "team_id", None):
        return True
    return any(classify_effect(effect, source_id=typed.get("source")) is True
               for effect in _walk_effects(typed.get("effects") or [])
               if effect.get("applies_to") not in ("self", "ally", "allies")
               and effect.get("stance") != "helpful"
               and not (effect.get("type") == "mark" and effect.get("once_per_creature")))


# Whose event each new moment answers -- an enemy's (it enters your range, takes an action, uses a
# reaction, starts its turn near you), an ally's (it starts its turn in your aura, misses, grabs a foe), or anyone's.
_SUBJECT_RELATION = {"enters_range": "hostile", "leaves_reach": "hostile", "moves_in_reach": "hostile", "creature_acted": "hostile", "reaction_used": "hostile",
                     "creature_turn_start": "hostile", "ally_turn_start": "ally", "ally_grapple_succeeded": "ally", "became_hidden": "hostile",
                     "creature_acts": "hostile", "structure_threatened": "any", "structure_would_break": "any", "object_would_break": "any", "structure_damaged": "any", "structure_destroyed": "any", "cracked": "ally", "leaves_space": "hostile", "teleported": "hostile", "displaced": "hostile", "emerged": "hostile", "save_forced": "hostile", "stood_up": "hostile", "creature_hit": "hostile",
                     "creature_attack_missed": "ally", "enters_hazard": "ally", "death_save_failed": "ally", "creature_nat": "any", "multi_damage": "any", "descends": "any"}


def _stance(row: dict[str, Any]) -> str:
    """"harmful" (acts against the triggering creature), "helpful" (acts for it) or "neutral" (only on the reactor,
    e.g. a resource gain)."""
    # An effect with no stated subject acts on the reactor unless it is a harmful kind (damage, a condition, a save).
    # What a "choose one" offers counts like the rest (Overcommit Step: push it farther or deny its Reactions).
    effects = row.get("effects") or []
    offered = [e for menu in effects if menu.get("type") == "choose_effects" for option in menu.get("options") or [] for e in option.get("effects") or []]
    about_them = [e for e in _walk_effects([*effects, *offered])
                  if e.get("type") not in ("gain_resource", "spend_resource")
                  and (e.get("applies_to") not in (None, "self") or (e.get("applies_to") is None and classify_effect(e, source_id=row.get("feature_id")) is True))]
    if not about_them:
        return "neutral"
    # "stance": "helpful" reads a harmful-looking row as part of what the reaction does FOR the triggering creature (Life-Line Stitch's
    # Prone and Restrained thread are the price of surviving).
    return "harmful" if any(classify_effect(e, source_id=row.get("feature_id")) is True or pending_healing_effect(e) for e in about_them) else "helpful"


def on_creature_event(engine: Any, subject: Any, kind: str, *, moved_ft: int = 0, accept: Any = None, target: Any = None,
                      source_id: str | None = None, at_step: bool = False, by: Any = None, **details: Any) -> None:
    """Another creature moved willingly, dropped to 0 HP, failed or succeeded on a save, or regained HP: each Factory
    fighter with a matching reaction in range may answer -- against a hostile creature if the reaction harms it,
    for itself or an ally if it helps, for anyone if it only acts on the reactor. A move answers enemies only.
    ``by`` is who did it (the caster of a save, the healer) and ``details`` what else is known (event_filters)."""
    if subject is None:
        return
    event = {"kind": kind, "actor": by or subject, "subject": target or subject, "amount": moved_ft, "source_id": source_id, **details}
    dispatch_creature_reactions(engine, subject, kind, moved_ft=moved_ft, accept=accept,
                                target=target, source_id=source_id, at_step=at_step, event=event)
    # After the Reactions, so their order is unchanged.
    on_event(engine, event)


def pending_healing_effect(effect: dict[str, Any]) -> bool:
    """An instantaneous reduction of the triggering recovery, not a stored curse.

    The reviewed authority marks such an effect ``pending_gain`` (Grave Tax's
    instantaneous damage modifier; Erode's Reduce Temporary HP option). Reading
    that typed field keeps combat behavior independent of the evidence prose.
    One behind a saving throw (Corrupt the Righteous Law) reduces when the save fails.
    """
    if effect.get("type") == "save":
        return any(pending_healing_effect(inner) for inner in effect.get("on_fail") or [])
    duration = effect.get("duration")
    if isinstance(duration, dict):
        duration = duration.get("kind")
    return (effect.get("pending_gain") is True
            and effect.get("type") in {"damage_modifier", "healing_reduction", "pending_healing_reduction"}
            and duration in (None, "", "instant"))


def recovery_answer_live(engine: Any, subject: Any, kind: str) -> bool:
    """True when on_healing_pending already answered this creature's recovery and no event
    has happened since. A stale answer (its heal never notified, so events followed it) is
    dropped and never suppresses a later notification."""
    marker = getattr(engine, "_recovery_answered", None)
    if not marker or tuple(marker[:2]) != (subject.entity_id, kind):
        return False
    live = len(marker) > 2 and marker[2] == engine.state.event_sequence
    engine._recovery_answered = None
    return live


def reduce_pending_healing(engine: Any, watcher: Any, source_id: str, name: str, subject: Any, reduction: int) -> None:
    """Cut the recovery that is about to land by ``reduction``."""
    pending = engine._pending_healing
    before = pending["amount"]
    pending["amount"] = max(0, before - max(0, reduction))
    label = "Temporary Hit Points" if pending["kind"] == "temp_hp" else "Hit Points"
    engine._append_event("PASSIVE_TRIGGERED", source_id, actor_id=watcher.entity_id,
        target_ids=(subject.entity_id,), payload={"before": before, "after": pending["amount"],
            "log": f"{name} reduces the {label} {subject.display_name} would gain from {before} to {pending['amount']}."})


def _watched_act(engine, subject, act, technique=None):
    """A condition that watches one act of its bearer (rule ``on_act``: a recovery of "hp" or "temp_hp", or a "technique") answers
    the first attempt each round, before the act happens."""
    from .condition_requirements import remove_instance
    from .source_expressions import numbers_of
    from .typed_executor import condition_rule_instances, run_effects
    from .zones import context

    for held, rule in condition_rule_instances(subject, engine=engine):
        trigger = rule.get("on_act")
        if not trigger or trigger["act"] != act or trigger.get("attack_only") and not _source_attack_kinds(technique):
            continue
        key = f"once_per_round:act:{held.instance_id}"
        if subject.turn_flags.get(key) == engine.state.round_number:
            continue
        subject.turn_flags[key] = engine.state.round_number
        owner = engine.state.actors[held.source_actor_id]
        ctx = context(engine, owner, held.source_definition_id, numbers_of(engine, owner), [subject])
        if trigger.get("once"):
            remove_instance(engine, subject, held.instance_id, held.source_definition_id)
        run_effects(ctx, trigger["effects"])


def on_healing_pending(engine: Any, subject: Any, amount: int, healer: Any, source: str, kind: str) -> int:
    """Offer recovery reductions before commitment; restore nested/paused frames.

    Ordinary recovery listeners still run on the committed gain. Only rows
    reducing this pending amount run here. No matching owned row is inert.
    """
    if (amount <= 0 or (kind == "temp_hp" and amount <= subject.temporary_hp)
            or (kind == "hp" and subject.current_hp >= subject.maximum_hp)):
        return amount
    previous = getattr(engine, "_pending_healing", None)
    frame = {"subject": subject.entity_id, "amount": amount, "kind": kind, "source": source}
    engine._pending_healing = frame
    try:
        if kind == "hp":
            on_event(engine, {"kind": "healing_offered", "actor": healer or subject, "subject": subject, "amount": amount, "source_id": source})
        _watched_act(engine, subject, kind)
        event_kind = "healed" if kind == "hp" else "temp_hp_gained"
        if not any(pending_healing_effect(effect) for actor_id in getattr(engine, "typed_actor_ids", ())
                   for row in _generic_rows(engine, actor_id, event_kind) for effect in row.get("effects") or []):
            return frame["amount"]
        # Only reductions can answer a pending heal. Ordinary listeners need the committed gain.
        def reduces(row, watcher):
            return frame["amount"] > 0 and any(pending_healing_effect(e) for e in row.get("effects") or [])
        if kind == "hp":
            dispatch_creature_reactions(engine, subject, event_kind, source_id=source, accept=reduces,
                event=dict(kind=event_kind, actor=healer or subject, subject=subject, amount=amount, source_id=source))
        else:
            on_creature_event(engine, subject, event_kind, source_id=source, accept=reduces)
        if kind == "hp" and amount > 0:
            engine._recovery_answered = (subject.entity_id, event_kind, engine.state.event_sequence)
        return frame["amount"]
    finally:
        engine._pending_healing = previous


def dispatch_creature_reactions(engine: Any, subject: Any, kind: str, *, moved_ft: int = 0,
                               accept: Any = None, target: Any = None, source_id: str | None = None, at_step: bool = False,
                               event: dict[str, Any] | None = None) -> None:
    """Dispatch matching reaction rows without processing movement benefits.

    Supplemental movement notifications use this when the movement producer
    owns benefit processing. Ordinary events use on_creature_event instead.
    The optional accept(row, watcher) filter limits rows, not global benefits. A row that asks to be answered at the
    step that meets it (``at_step``, read from its trigger) is dispatched only with
    ``at_step=True``, from the movement_step checkpoint; every other dispatch leaves it out so it never answers twice.
    """
    if subject is None:
        return
    from .event_filters import fits
    from .prepared_actions import READY, can_release

    answered_before_commit = event and event.get("answered_before_commit")
    _expire_marks(engine)
    for watcher in list(engine.state.actors.values()):
        if not watcher.active or watcher.entity_id not in getattr(engine, "typed_actor_ids", set()):
            continue
        itself = watcher.entity_id == subject.entity_id
        hostile, friend = opposed(watcher, subject), watcher.team_id == subject.team_id
        reacted = False
        for row in _ordered_generic_rows(engine, watcher.entity_id, kind):
            if kind == "creature_hit" and event and event.get("roll_id") and engine._active_intent and engine._active_intent._shared_answers:
                key = watcher.entity_id + ":" + event["roll_id"]
                if (key, row["feature_id"]) in engine._active_intent._shared_answers:
                    row = {**row, "free": True, "optional": True, "costs": [], "once": None,
                           "where": {k: v for k, v in (row.get("where") or {}).items() if k != "actor"},
                           "effects": [e for e in row["effects"] if e["type"] != "spend_mark"]}
            with _row_guard(engine, watcher, subject, row):
                # "to": "actor" (event_filters) answers whoever did it (the healer), not the creature it happened to.
                doer = event["actor"] if (row.get("where") or {}).get("to") == "actor" else None
                answers = doer or target or subject
                if bool(row.get("at_step")) != at_step:
                    continue
                # A bonus to this failed saving throw is rolled only after the rescuer pays.
                rescue = next((e for e in row.get("effects") or [] if e.get("this_save")), None) if kind in ("creature_save_failed", "before_area_save") else None
                if rescue and (not (save := event.get("pending_save")) or kind == "creature_save_failed" and save["roll"].total >= save["dc"]):
                    continue
                pending_heal = getattr(engine, "_pending_healing", None)
                reduces_heal = any(pending_healing_effect(e) for e in row.get("effects") or [])
                if kind in {"healed", "temp_hp_gained"} and reduces_heal and not pending_heal \
                        and (kind != "healed" or answered_before_commit):
                    continue  # a bare temp-HP moment has no amount; an answered heal is not asked twice
                if (reacted and not row.get("free")) or not _can_trigger(engine, watcher, row) or not _generic_affordable(engine, watcher, row):
                    continue
                if (itself and not row.get("includes_self")) or (row.get("allies_only") and not friend):
                    continue  # "you or a willing creature ...": the reactor's own event only when the reading names it
                if row.get("subject_relation") == "own_summon" and (
                        subject.owner_id != watcher.entity_id
                        or (subject.summon or {}).get("owner") != watcher.entity_id):
                    continue  # typed own-summon subjects only (see _ally_row_ok)
                relation = "any" if row.get("subject_relation") == "any" else _SUBJECT_RELATION.get(kind, "stance")
                if relation == "stance":
                    stance = _stance(row)
                    if doer or row.get("any_subject"):
                        pass
                    elif (kind == "moved" and not hostile and not itself) or (stance == "harmful" and not hostile) or (stance == "helpful" and not friend):
                        continue
                elif (relation == "hostile" and not hostile and not itself) or (relation == "ally" and not friend):
                    continue
                measured_ft = moved_ft
                if kind == "moved" and row.get("movement_measure") == "turn":
                    from .movement_history import willing_distance
                    measured_ft = willing_distance(engine, subject)
                if (kind == "moved" and measured_ft < int(row.get("min_move_ft") or 0)
                        and not (at_step and accept is not None)):
                    continue  # step consumers may measure cumulative movement in accept; whole-move rows use moved_ft
                if accept is not None and not accept(row, watcher):
                    continue  # the kind's own limit
                if where := row.get("where"):
                    facts = event or {"actor": subject, "subject": target or subject}
                    if not fits(engine, watcher, where, facts):
                        continue
                    # Auto may save an optional response for later without limiting the player's choices.
                    if where.get("auto") and not _asking(engine, watcher, row) and not fits(engine, watcher, where["auto"], facts):
                        continue
                in_range = kind in ("enters_range", "leaves_reach", "moves_in_reach") or _generic_in_range(engine, watcher, subject, row)
                if kind == "structure_threatened":
                    in_range = engine._distance_actor_to_cell(watcher, engine._broken_at) <= row["range_ft"]
                if not in_range or not _subject_ok(engine, watcher, doer or subject, row):
                    continue
                if row["feature_id"] == READY and not can_release(engine, watcher, subject, row):
                    continue
                if row.get("requires_self_mark") and not bears_mark(watcher, watcher.entity_id, row["requires_self_mark"]):
                    continue
                answered = getattr(engine, "_typed_answered_reaction", None) or {}
                trigger = {"actor_id": subject.entity_id, "target_id": (target or subject).entity_id,
                           "source_id": source_id,
                           "trigger_kind": kind,
                           "reaction_name": (answered.get("row") or {}).get("name") if kind == "reaction_used" else None}
                if row["feature_id"] == READY:
                    trigger.update(readied=row["name"], display_rules="Do it now, or keep waiting: it stays readied until your next turn starts.")
                if not _consent(engine, row, watcher, kind.upper(), trigger=trigger):
                    continue  # "Ask me": the player passed
                with _reaction_activation(engine, watcher, answers, row) as permitted:
                    if not permitted:
                        continue
                    _open(engine, row, watcher, (subject.entity_id,), kind.upper())
                    if not _spend_generic(engine, watcher, row):
                        continue
                    if not row.get("free"):
                        spend_reaction(engine, watcher, row)
                        reacted = True
                    effects = row.get("effects") or []
                    if rescue and rescue["this_save"] == "evade":
                        engine.__dict__.setdefault("_save_damage_scale", {})[(subject.entity_id, source_id)] = {
                            "on_success": "none", "on_failure": "none", "feature_id": row["feature_id"]}
                    elif rescue and rescue["this_save"] in ("escape_area", "leave_area"):
                        save["escape_area"] = rescue["this_save"]
                    elif rescue:
                        bonus = _generic_amount(engine, watcher, row, rescue)
                        roll = save["roll"]
                        save["roll"] = roll.model_copy(update={"modifier": roll.modifier + bonus, "total": roll.total + bonus})
                        roll_adjusted(engine, watcher, subject, bonus, row["feature_id"])
                        if save["after_failure"] is not None and (riders := [e for e in effects if e.get("only_if_failed")]):
                            save["after_failure"].append((watcher, row, riders))
                        effects = [e for e in effects if e is not rescue and not e.get("only_if_failed")]
                    if pending_heal and pending_heal["subject"] == subject.entity_id:
                        reductions = [e for e in effects if pending_healing_effect(e) and e.get("type") != "save"]
                        whole = pending_heal["amount"]
                        for effect in reductions:
                            reduce_pending_healing(engine, watcher, row["feature_id"], row.get("name") or "The reaction", subject,
                                                   _generic_amount(engine, watcher, row, effect))
                        if kind == "healed" and whole > pending_heal["amount"]:
                            on_amount(engine, {"kind": "heal_prevented", "actor": watcher, "subject": subject, "amount": whole - pending_heal["amount"], "source_id": row["feature_id"]})
                        drained = pending_heal["amount"] == 0
                        effects = json.loads(json.dumps([{**e, "only_if_zero": None} for e in effects if e not in reductions and (drained or not e.get("only_if_zero"))])
                                             .replace('"$drained"', str(whole)))
                    else:
                        # A bare healed/temp-HP notification has no pending amount to
                        # reduce (the real gain was answered before commitment), so the
                        # printed option must not run as a stored effect, and nothing is reduced to 0.
                        effects = [e for e in effects if not pending_healing_effect(e)
                                   and not (e.get("only_if_zero") and kind in ("healed", "temp_hp_gained"))]
                    if kind in ("creature_hit", "healed", "damage_landed", "moved"):
                        engine._typed_trigger_damage = event["amount"] if event else moved_ft
                    move = wheel_moves.answer(engine, watcher, row, answers)
                    _run_generic_effects(engine, watcher, answers, row, effects,
                                         **({"protects": event["actor"], "critical": event["critical"]} if kind == "creature_hit" else {}))
                    wheel_moves.finish(*move)
                    engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=watcher.entity_id, target_ids=(subject.entity_id,),
                                         payload={"checkpoint": kind.upper()})


# ---------------------------------------------------------------- more moments
def _aimed_at(engine: Any, actor: Any, watcher: Any) -> bool:
    """Whether what the actor has just done was done to the watcher: it was attacked, or made to save or harmed by it."""
    for event in reversed(engine.events):
        if event.event_type == "INTENT_ACCEPTED" and event.actor_id == actor.entity_id:
            return watcher.entity_id in (event.target_ids or ())
        if event.event_type == "SAVE_ROLLED" and event.actor_id == watcher.entity_id \
                or event.event_type in ("ATTACK_ROLLED", "DAMAGE_COMMITTED") and event.actor_id == actor.entity_id and watcher.entity_id in (event.target_ids or ()):
            return True
    return False


def on_action_completed(engine: Any, actor: Any, economy: str, source_definition_id: str) -> None:
    """After an Action or Bonus Action resolves: "a marked creature completes an Action, Bonus Action, Reaction ..."
    (creature_acted) and the actor's own "whenever you take the Dodge action" (own_action)."""
    from .settings_service import is_setting_action

    if is_setting_action(engine.action_catalog.get(source_definition_id)):
        return  # the sealed caller transports free settings as ACTION candidates
    action = source_definition_id.rsplit(".", 1)[-1]
    on_creature_event(engine, actor, "creature_acted", source_id=source_definition_id, action=action,
                      accept=lambda row, watcher: (not row.get("economies") or economy in row["economies"]) and (not row.get("at_owner") or _aimed_at(engine, actor, watcher)))

    motion.after_action(engine, actor, economy, source_definition_id)  # Coordinated Movement, Gather the Current
    if action in ("dodge", "dash", "disengage", "hide", "search", "help", "grapple") or action.startswith("shove"):
        on_own_event(engine, actor, None, "own_action", action="shove" if action.startswith("shove") else action)
    from .action_variants import special_attack_made
    special_attack_made(engine, actor, economy, source_definition_id)


def _roll_limits_ok(row: dict[str, Any], roll_kind: str, ability: str | None, conditions: set[str]) -> bool:
    if row.get("rolls") and roll_kind not in row["rolls"]:
        return False
    if roll_kind == "save" and row.get("save_abilities") and str(ability or "").lower()[:3] not in row["save_abilities"]:
        return False
    return not row.get("conditions") or bool(set(row["conditions"]) & conditions)


def on_d20_pending(engine: Any, roller: Any, roll_kind: str, *, ability: str | None = None, conditions: set[str] | None = None,
                   source_id: str | None = None, opponent: Any = None) -> dict[str, Any]:
    """creature_d20 before the roll (R4: "a creature within 60 feet is about to resolve an attack roll or saving throw"): each
    Factory fighter with such a row in range may answer once. An enemy's roll takes the reaction's penalty and Disadvantage,
    an ally's (or the reactor's own) its bonus and Advantage. Returns {"bonus": int, "modes": [..]} for the roll."""
    from .event_filters import fits

    result: dict[str, Any] = {"bonus": 0, "modes": []}
    conditions = set(conditions or ())
    other = opponent or roller
    causer, bearer = (roller, other) if roll_kind == "attack" else (other, roller)
    event = {"actor": causer, "subject": bearer, "source_id": source_id}
    typed = getattr(engine, "typed_actor_ids", set())
    for watcher in list(engine.state.actors.values()):
        if not watcher.active or watcher.entity_id not in typed:
            continue
        itself, hostile = watcher.entity_id == roller.entity_id, opposed(watcher, roller)
        for row in _ordered_generic_rows(engine, watcher.entity_id, "creature_d20"):
            with _row_guard(engine, watcher, roller, row):
                if row.get("outcome") or not _roll_limits_ok(row, roll_kind, ability, conditions):
                    continue
                if (itself and not row.get("includes_self")) or (row.get("allies_only") and watcher.team_id != roller.team_id):
                    continue
                if row.get("self_only") and not itself:
                    continue  # "you" only: another creature's roll (ally or enemy) is not the reactor's to answer
                if not row.get("allies_only") and _stance(row) == "harmful" and not hostile:
                    continue  # a penalty or a forced save is for an enemy's roll
                if not _can_trigger(engine, watcher, row) or not _generic_affordable(engine, watcher, row):
                    continue
                if not _generic_in_range(engine, watcher, roller, row) or not _subject_ok(engine, watcher, roller, row):
                    continue
                if row.get("where") and not fits(engine, watcher, row["where"], event):
                    continue
                if not _consent(engine, row, watcher, "D20_PENDING", trigger={
                        "actor_id": roller.entity_id, "target_id": roller.entity_id,
                        "source_id": source_id, "roll_kind": roll_kind, "save_ability": ability}):
                    continue
                effects = row.get("effects") or []
                shaping = [e for e in effects if isinstance(e, dict) and e.get("type") in ("attack_modifier", "advantage", "disadvantage")]
                with _reaction_activation(engine, watcher, roller, row) as permitted:
                    if not permitted:
                        continue
                    _open(engine, row, watcher, (roller.entity_id,), "D20_PENDING", {"roll": roll_kind})
                    if not _spend_generic(engine, watcher, row):
                        continue
                    spend_reaction(engine, watcher, row)
                    before = result["bonus"]
                    for effect in shaping:
                        if effect["type"] == "attack_modifier":
                            amount = _generic_amount(engine, watcher, row, effect)
                            result["bonus"] += -amount if hostile else amount
                        else:
                            result["modes"].append("DISADVANTAGE" if hostile else "ADVANTAGE")
                    roll_adjusted(engine, watcher, roller, result["bonus"] - before, row["feature_id"])
                    _run_generic_effects(engine, watcher, roller, row, [e for e in effects if e not in shaping])
                    engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=watcher.entity_id, target_ids=(roller.entity_id,),
                                         payload={"checkpoint": "D20_PENDING", "roll": roll_kind, "bonus": result["bonus"], "modes": list(result["modes"])})
                    break
    return result


def after_attack_miss(engine: Any, attacker: Any, *, melee: bool | None = None, source_id: str | None = None) -> None:
    """A real creature attack missed, including concealment without a d20.

    Rolled misses arrive through after_d20; unrolled misses call this directly.
    Canceled attacks and empty remembered squares do not dispatch this event.
    """
    on_creature_event(engine, attacker, "creature_attack_missed",
                      source_id=source_id,
                      accept=lambda row, watcher: melee is None or _generic_kind_ok(row, ranged=not melee, melee=bool(melee)))


def after_d20(engine: Any, roller: Any, roll_kind: str, *, success: bool, natural: int | None, other: Any | None,
              ability: str | None = None, conditions: set[str] | None = None, melee: bool | None = None,
              source_id: str | None = None, short_by: int | None = None) -> None:
    """After an attack roll or saving throw (R4): creature_d20 rows with an outcome ("succeeds on", "misses ... fails"),
    the number on the die (creature_nat: 1 and 20, or a row's own "natural"), an ally's missed attack (creature_attack_missed), the roller's own failed d20
    (own_d20_fail) and own successful save (own_save_succeeded). A save's outcome event is emitted once, by the save
    that settles it (typed_executor.settle_typed_save, through on_creature_event, with its source)."""
    conditions = set(conditions or ())

    def outcome_ok(row: dict[str, Any], watcher: Any) -> bool:
        wanted = row.get("outcome")
        return bool(wanted) and _roll_limits_ok(row, roll_kind, ability, conditions) and (
            wanted == "any_after" or (wanted == "success") == success)

    on_creature_event(engine, roller, "creature_d20", accept=outcome_ok, short_by=short_by)
    if natural is not None:
        from .event_filters import shows

        on_creature_event(engine, roller, "creature_nat", natural=natural, roll_kind=roll_kind, accept=lambda row, watcher: shows(natural, row.get("natural") or (1, 20)))
    if roll_kind == "attack" and not success:
        after_attack_miss(engine, roller, melee=melee, source_id=source_id)
    if not success:
        on_own_event(engine, roller, other, "own_d20_fail", accept=lambda row: _roll_limits_ok(row, roll_kind, ability, conditions))
    elif roll_kind == "save":
        on_own_event(engine, roller, other, "own_save_succeeded", against=conditions, ability=ability, source_id=source_id,
                     damage_type=next((tag[len("damage:"):] for tag in sorted(conditions) if tag.startswith("damage:")), None),
                     accept=lambda row: _roll_limits_ok({**row, "rolls": []}, "save", ability, conditions))


def on_turn_start(engine: Any, actor: Any) -> None:
    """A turn begins (R5): "a hostile creature bearing your mark begins its turn within 60 feet" (creature_turn_start), "an
    ally begins its turn inside the aura" (ally_turn_start), "when you begin your turn grappling" (own_turn_start); on the
    first turn of the fight, "initiative is rolled" for every Factory fighter."""
    from .paid_relocation import preserve_pending
    preserve_pending(engine, "_typed_roll_outcome")
    preserve_pending(engine, "_typed_negated")
    engine._typed_roll_outcome, engine._typed_negated = {}, set()  # nothing decided for a roll carries across turns (R6)
    from . import victory, zones

    if victory.decided(engine):
        return  # the fight is already decided
    zones.on_turn_start(engine, actor)  # zones whose rounds ran out end; starting a turn inside one
    if victory.decided(engine):
        return  # the zone's own damage decided the fight
    from .concentration import upkeep

    upkeep(engine, actor)
    if engine.state.round_number == 1 and engine.state.current_slot_index == 0 and actor.turns_started == 1:
        from .gate2_runtime_models import ActionIntent
        for fighter in list(engine.state.actors.values()):
            if fighter.turn_flags.get("once_per_turn:_round_initiative_checkpoint_handled") is not None:
                continue
            # Nobody has acted yet, so a move taken now has its own turn-boundary packet (as periodic damage does).
            before = engine._active_intent
            engine._active_intent = before or ActionIntent(
                intent_id=f"initiative:{engine.state.event_sequence}", actor_id=fighter.entity_id, decision_id="initiative",
                candidate_id="initiative", state_version=engine.state.state_version)
            try:
                on_own_event(engine, fighter, None, "initiative")
            finally:
                engine._active_intent = before
    on_event(engine, {"kind": "turn_start", "actor": actor, "subject": actor})
    on_creature_event(engine, actor, "creature_turn_start")
    on_creature_event(engine, actor, "ally_turn_start")
    grappling = any(c.condition_id.endswith(".grappled") and c.source_actor_id == actor.entity_id
                    for other in engine.state.actors.values() for c in other.conditions.values())
    on_own_event(engine, actor, None, "own_turn_start", accept=lambda row: not row.get("grappling") or grappling)


def on_passed(engine: Any, mover: Any, cell: Any) -> None:
    """It walks through this square: one event for each creature there or within 5 feet of it."""
    for other in list(engine.state.actors.values()):
        if other.active and other is not mover and engine.grid.distance_ft(cell, other.position) <= 5:
            on_event(engine, {"kind": "passed", "actor": mover, "subject": other})


def on_moved_geometry(engine: Any, mover: Any, start: Any, end: Any, *, zones_handled: bool = False) -> None:
    """After a willing move (R5): "a hostile creature enters a space within 30 feet of you or an ally" (enters_range; with
    ``toward`` it must close at least min_move_ft on the reactor) and "leaves your reach" (leaves_reach)."""
    from .deeds import draw_linked
    draw_linked(engine, mover)
    square = engine.grid.square_size_ft

    def feet(a: Any, b: Any) -> int:
        return engine.grid.distance_ft(a, b)

    def entered(row: dict[str, Any], watcher: Any) -> bool:
        radius = int(row.get("range_ft") or 5)
        allies = [a for a in engine.state.actors.values() if a.active and a.team_id == watcher.team_id and a is not watcher]
        anchors = [watcher] if row.get("self_only") else [watcher, *allies]
        if row.get("toward"):  # "or_adjacent": or on an ally beside the watcher
            closed_on = [watcher, *(a for a in allies if feet(a.position, watcher.position) <= 5)] if row["toward"] == "or_adjacent" else [watcher]
            return any(feet(start, a.position) - feet(end, a.position) >= int(row.get("min_move_ft") or square) for a in closed_on)
        return any(feet(start, a.position) > radius >= feet(end, a.position) for a in anchors)

    def left(row: dict[str, Any], watcher: Any) -> bool:
        near, far = feet(start, watcher.position), feet(end, watcher.position)
        return near < far and near <= int(opportunity_reach(engine, watcher) or 5) < far

    def came_near(watcher: Any) -> bool:
        return feet(start, watcher.position) > int(opportunity_reach(engine, watcher) or 5) >= feet(end, watcher.position)

    from . import victory, zones

    zones.on_moved(engine, mover, start, end, triggers=not zones_handled)
    if not mover.active or victory.decided(engine):
        return
    # The range check in on_creature_event is against where the mover ended; entering and leaving are decided here.
    on_creature_event(engine, mover, "enters_range", accept=lambda row, watcher: entered({**row}, watcher))
    on_creature_event(engine, mover, "leaves_reach", accept=left)
    on_creature_event(engine, mover, "moves_in_reach", accept=lambda _row, watcher: max(
        feet(start, watcher.position), feet(end, watcher.position)) <= int(opportunity_reach(engine, watcher) or 5))
    for other in list(engine.state.actors.values()):
        if other.active and opposed(other, mover) and left({}, other):
            on_event(engine, {"kind": "left_reach", "actor": mover, "subject": other})
        elif other.active and opposed(other, mover) and came_near(other):
            on_event(engine, {"kind": "entered_reach", "actor": mover, "subject": other})


def on_grapple_outcome(engine: Any, grappler: Any, target: Any, grabbed: bool) -> None:
    """A Grapple or Shove resolved (R5): "when one creature fails to Grapple you" (grapple_failed) and "when one Tame
    Creature or Bonded Companion succeeds on a Grapple or Shove, make one weapon attack against the same target"
    (ally_grapple_succeeded; the grappler's allies answer against the grabbed creature)."""
    if grabbed:
        on_creature_event(engine, grappler, "ally_grapple_succeeded", target=target,
                          accept=lambda row, watcher: watcher.team_id == grappler.team_id)
    else:
        on_own_event(engine, target, grappler, "grapple_failed")


def after_technique(engine: Any, actor: Any, damaged: set[str]) -> None:
    """A typed ability finished (R5): "a creature within 120 feet deals damage to two or more creatures with the same
    effect" (multi_damage)."""
    if len(damaged) >= 2:
        on_creature_event(engine, actor, "multi_damage")


def _spoken(typed: dict[str, Any]) -> bool:
    """Whether the ability that just started is one a creature speaks, chants or sings: its targets
    must hear it (``requires_hearing``, the parsed "a creature within 30 feet can hear you"), or it
    needs its user's own voice (combat/rules/speech.json). Read from the compiled row, so no
    ability id appears here."""
    from . import speech

    if typed.get("announcement"):
        return True
    if typed.get("voiceless"):
        return False
    if typed.get("requires_hearing"):
        return True
    return speech.record_needs_voice(str(typed.get("option_of") or typed.get("source") or ""),
                                     str(typed.get("option_label") or ""))


def on_technique_start(engine: Any, actor: Any, targets: list[Any], typed: dict[str, Any], intent: Any = None) -> None:
    """Checkpoint TECHNIQUE_DECLARED: before a typed, non-weapon ability's own
    effects run (combat/typed_executor.py's resolve_typed), offer technique_targets reactions to each
    of its targets and technique_used reactions to eligible Factory fighters, including targets,
    within THEIR OWN row's range of the user. Target-specific responses have priority; the shared
    row checks still enforce Reaction availability, costs and free-response limits in both categories.
    Does not cover a weapon/unarmed attack (resolve_typed's caller already filters
    those out) or the actor's own targeting choices beyond what typed_executor already resolved."""
    # On_event rows hear the technique itself (no Reaction spent); the Reaction offers follow.
    from . import speech, suppression, zones
    from .typed_executor import help_barred

    pending = (getattr(engine, "_typed_pending_technique", None) or {}).get("context")
    on_event(engine, {"kind": "technique_used", "actor": actor, "subject": actor, "typed": typed,
                      "first": targets[0] if targets else None,
                      "source_id": typed.get("option_of") or typed.get("source"),
                      "via": pending.source if pending is not None else None})
    for target in targets:
        if target is not None and help_barred(engine, actor, target):
            on_event(engine, {"kind": "aid_barred", "actor": actor, "subject": target, "source_id": typed.get("option_of") or typed.get("source")})
    zones.on_moment(engine, actor, "technique")
    _watched_act(engine, actor, "technique", typed)
    suppression.technique_starts(engine, actor, targets, typed)
    if speech.stifled(engine, actor, typed):
        engine._typed_countered = True
    elif words := typed.get("announcement"):
        speech.announce(engine, actor, pending.source, words)
    numbers = typed.setdefault("numbers", {})
    seen: set[str] = set()
    for target in targets:
        # A caster is not "targeted by" the effect it chose itself: a self-cast heal or buff must not ask its own
        # user to answer a reaction about being targeted (Healing Talisman on self opened Talisman
        # Reflection, spending a Reaction, 5 CP and a prepared talisman to redirect a heal toward its own
        # source). The same guard the technique_used loop below applies to the actor.
        if target is None or target.entity_id in seen or target.entity_id == actor.entity_id \
                or target.entity_id not in getattr(engine, "typed_actor_ids", set()):
            continue
        seen.add(target.entity_id)
        _offer_technique_reaction(engine, target, actor, "technique_targets", numbers, intent, incoming=typed)
    for other in engine.state.actors.values():
        if not other.active or other.entity_id == actor.entity_id:
            continue
        if other.entity_id not in getattr(engine, "typed_actor_ids", set()):
            continue
        # An ally's technique only for a reading that names allies ("a willing creature within 30 feet activates ..."),
        # a spoken one only if its targets must hear or if the ability itself needs its
        # user's own voice (a shouted command, a chant, a verbal component: combat/rules/speech.json), which is what
        # "speaks a command word, uses a Voice talent, casts a spell with a verbal component" names.
        from .stealth import sign_hidden
        if sign_hidden(other, actor, "sound"):
            continue
        _offer_technique_reaction(engine, other, actor, "technique_used", numbers, intent, spoken=_spoken(typed))


# ---------------------------------------------------------------- redirected recipient
def on_technique_redirect(engine: Any, actor: Any, target: Any, typed: dict[str, Any], intent: Any = None) -> None:
    """One redirected recipient's own technique_targets window.

    A provider may replace a pending declaration's targets while the declaration
    dispatcher is open (typed_executor.pending_technique_context contract), e.g.
    Talisman Reflection redirecting a technique toward another legal creature.
    The replaced target already answered; typed_executor calls this once per
    recipient it has not yet visited, so the creature an effect is redirected
    toward keeps the same target-triggered reactions the original target had
    (a second reflection, a save defense). The caller owns the visited/termination
    guard: each creature is offered at most once per activation, so a redirect
    cycle cannot reopen a window indefinitely.
    """
    numbers = typed.setdefault("numbers", {})
    if (target is None or target.entity_id == actor.entity_id
            or target.entity_id not in getattr(engine, "typed_actor_ids", set())):
        return
    _offer_technique_reaction(engine, target, actor, "technique_targets", numbers, intent, incoming=typed)


# ---------------------------------------------------------------- condition_gained
def _movement_reduction(engine: Any, effect: dict[str, Any]) -> int:
    """"Reduce that movement by 10 feet" (typed as a forced_movement effect: its distance, "any" stops it, or its flat as a negative)."""
    from .typed_executor import movement_distance_ft

    return abs(int(effect.get("flat") or 0)) or movement_distance_ft(engine, None, effect.get("distance_ft"))


def unmoored(actor: Any) -> bool:
    """A condition's rule ``unmoored``: nothing its holder has lessens or stops a push or pull (Anchor-Breaking Palm)."""
    return any(rule.get("unmoored") for rule in condition_rules(actor))
def _reduces_movement(effect: Any) -> bool:
    """A row that shortens the push it answers; one that names a direction is a pull of its own."""
    return isinstance(effect, dict) and effect.get("type") == "forced_movement" and not effect.get("direction")


def _stands_fast(engine: Any, mover: Any, source: Any) -> bool:
    """Whether nothing this source does can push or pull it: immune, or Anchored by somebody whose save DC the source's does not beat."""
    from .source_expressions import numbers_of
    from .typed_executor import condition_immune, condition_rule_instances

    if condition_immune(engine, mover, "forced_movement", source=source):
        return True
    dc = lambda actor: int((numbers_of(engine, actor) or {}).get("save_dc") or 0)
    return any(rule.get("holds_fast") and dc(engine.state.actors[held.source_actor_id]) >= dc(source)
               for held, rule in condition_rule_instances(mover, engine=engine))


def anchor_holds(engine: Any, holder: Any, source: Any, what: str) -> bool:
    """A held state's ``anchored``: a creature of lower Cultivation Level cannot forcibly move its holder. Written out it says more:
    ``also`` the other things such a creature cannot do to it ("prone", "teleported"), ``equal``: nor can one of the same Level,
    ``below``: anyone under this Level instead of the holder's,
    ``only``: these things alone, not being moved, ``check``: whoever is not refused must fail against the holder's Cultivation Check
    (its save DC), ``once``: the state ends with the first of them,
    ``contest``: whoever is not refused must beat the holder's Cultivation Check with its own to move or teleport it, and
    ``while``: only in that state of the holder's."""
    from .activation_settlement import known_level
    from .event_filters import _in_state

    for held in holder.conditions.values():
        rule = (held.data or {}).get("anchored")
        if not rule:
            continue
        rule = rule if isinstance(rule, dict) else {}
        if what not in rule.get("only", ("moved", *rule.get("also", ()))) or rule.get("while") and not _in_state(engine, holder, holder, rule["while"]):
            continue
        level = known_level(engine, source)
        if rule.get("once"):
            engine._remove_condition(holder, held.condition_id, held.source_definition_id)
        if rule.get("check") and (level is None or level >= held.data["numbers"]["cl"]):
            from .source_expressions import cultivation_check_detail, numbers_of

            return cultivation_check_detail(engine, holder, numbers_of(engine, holder), numbers_of(engine, source)["save_dc"], held.source_definition_id, foe=numbers_of(engine, source))[1]
        if level is not None and level < (rule.get("below") or held.data["numbers"]["cl"] + bool(rule.get("equal"))):
            return True
        if rule.get("contest") and what != "prone":
            from .source_expressions import cultivation_check_detail, numbers_of

            roll, _ = cultivation_check_detail(engine, source, numbers_of(engine, source), 0, held.source_definition_id)
            if cultivation_check_detail(engine, holder, numbers_of(engine, holder), roll.total, held.source_definition_id, foe=numbers_of(engine, source))[1]:
                return True
    return False


def on_forced_movement(engine: Any, mover: Any, source: Any | None, distance_ft: int, *, moved: bool = False, pushed: bool | None = None, heading=None, anchor=None) -> int:
    """Checkpoint FORCED_MOVEMENT: before a typed push or pull moves ``mover``, its own forced_moved reaction (and a "you or an ally" row), then
    a Factory ally's ally_forced_moved reaction within its range, may answer. Each reactor answers once; a forced_movement
    effect reduces the distance, every other effect runs. Returns the distance left. ``moved``: asked again once the move is
    over, for a Reaction that answers then ("after the triggering effect resolves", after: "event").
    In the answer, ``excess`` is the unused part of its reduction."""
    _expire_marks(engine)
    typed = getattr(engine, "typed_actor_ids", set())
    if unmoored(mover):
        return distance_ft
    remaining = distance_ft
    from .event_filters import fits
    from .source_compilation import forced_distance as standing_forced_cut

    if not moved:
        # a standing cut, no Reaction (Mountain-Rooted Rim's "reduce forced movement ... by 10 feet")
        remaining = max(0, remaining - int(standing_forced_cut(engine, mover, source, remaining) or 0))
        if distance_ft and not remaining:
            on_own_event(engine, mover, source, "push_stopped")
        if source is not None and source is not mover:
            if anchor_holds(engine, mover, source, "moved") or _stands_fast(engine, mover, source):
                return 0
    offers = [(mover, "forced_moved")] if mover.entity_id in typed else []
    offers += [(other, "ally_forced_moved") for other in _ally_candidates(engine, mover)]
    for reactor, kind in offers:
        if remaining <= 0:
            break
        for row in _ordered_generic_rows(engine, reactor.entity_id, kind):
            if (row.get("after") == "event") != moved:
                continue
            with _row_guard(engine, reactor, source, row):
                ally = kind == "ally_forced_moved"
                if row.get("share_defense"):
                    row = _shared_defense(engine, reactor, mover, row)
                if ally and not _ally_row_ok(engine, reactor, source, mover, row):
                    continue
                if not ally and not _subject_ok(engine, reactor, source, row):
                    continue
                if (pushed is None or (source is None and anchor is None)) and any(e.get("type") == "take_displacement" for e in row.get("effects") or []):
                    continue
                if row.get("where") and not fits(engine, reactor, row["where"], {"actor": source or mover, "subject": mover, "pushed": pushed, "source_id": getattr(engine, "_active_action_source_id", None)}):
                    continue
                if not _can_trigger(engine, reactor, row) or not _generic_affordable(engine, reactor, row):
                    continue
                if ally and not _generic_in_range(engine, reactor, mover, row):
                    if not any(e.get("intercept_path") for e in row["effects"]) or not (anchor or source):
                        continue
                    start, end = (anchor or source.position, mover.position) if pushed else (mover.position, anchor or source.position)
                    dx, dy = heading or ((end.x > start.x) - (end.x < start.x), (end.y > start.y) - (end.y < start.y))
                    pos = mover.position
                    if not any(engine._distance_actor_to_cell(reactor, pos.model_copy(update={"x": pos.x+i*dx, "y": pos.y+i*dy})) <= row["range_ft"] for i in range(1, remaining//5+1)):
                        continue
                if field := (row.get("where") or {}).get("leaves_zone"):
                    from . import zones
                    origin = anchor or source.position
                    start, end = (origin, mover.position) if pushed else (mover.position, origin)
                    dx, dy = heading or ((end.x > start.x) - (end.x < start.x), (end.y > start.y) - (end.y < start.y))
                    pos = mover.position
                    steps = remaining // engine.grid.square_size_ft
                    path = [(pos.x + dx * i, pos.y + dy * i) for i in range(1, steps + 1)]
                    if not any(engine._distance_actor_to_cell(reactor, zone.center) <= row["where"]["center_range_ft"]
                               and zones._inside(engine, mover, zone) and any(engine.grid.in_bounds(p) and
                               engine.grid.distance_ft(zone.center, pos.model_copy(update={"x": p[0], "y": p[1]})) > zone.trigger_profile["size_ft"] for p in path)
                               for zone in zones.owned(engine, reactor, field)):
                        continue
                if not _consent(engine, row, reactor, "FORCED_MOVEMENT", trigger={
                        "actor_id": getattr(source, "entity_id", None), "target_id": mover.entity_id,
                        "affected_id": mover.entity_id,
                        "source_id": getattr(engine, "_active_action_source_id", None)}):
                    continue  # "Ask me": the player passed
                with _reaction_activation(engine, reactor, mover if ally else source, row) as permitted:
                    if not permitted:
                        continue
                    _open(engine, row, reactor, (mover.entity_id,), "FORCED_MOVEMENT", {"distance_ft": remaining})
                    if not _spend_generic(engine, reactor, row):
                        continue
                    if not row.get("free"):
                        spend_reaction(engine, reactor, row)
                    level = int((row.get("numbers") or {}).get("cl") or 1)
                    effects = [e for e in row.get("effects") or [] if int(e.get("min_cl") or 0) <= level <= int(e.get("max_cl") or level)]
                    if row.get("share_defense"):
                        _shared_defense(engine, reactor, mover, row, commit=True)
                        effects = [e for e in effects if e["type"] != "damage_modifier"]
                    reduction = sum(_movement_reduction(engine, e) for e in effects if _reduces_movement(e))
                    if not _reduction_holds(engine, reactor, source, row):
                        reduction = 0
                    reduction = reaction_defense_amount(engine, reactor, row, reduction)
                    before, remaining = remaining, max(0, remaining - reduction)
                    engine._typed_trigger_damage = before - remaining  # the feet taken off, for an effect that spends them
                    if row.get("share_defense") and before > remaining and _shared_defense(engine, reactor, mover, row).get("shared"):
                        on_amount(engine, {"kind": "movement_prevented", "actor": reactor, "subject": mover, "amount": before - remaining, "source_id": row["feature_id"]})
                    engine._typed_excess = max(0, reduction - before)
                    follow = [e for e in effects if not _reduces_movement(e) and not (remaining and e.get("only_if_zero"))]
                    if any(e["type"] == "take_displacement" for e in follow):
                        origin = anchor or source.position
                        start, end = (origin, mover.position) if pushed else (mover.position, origin)
                        vector = heading or ((end.x > start.x) - (end.x < start.x), (end.y > start.y) - (end.y < start.y))
                        follow = _of_event(follow, {"heading": vector, "prevented": before - remaining})
                    _run_generic_effects(engine, reactor, source, row, follow,
                                         recipient=mover if row.get("kind") == "ally_forced_moved" else None)
                    if source is not None and source is not mover and _stands_fast(engine, mover, source):
                        remaining = 0  # the answer itself fastened it
                    engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=reactor.entity_id, target_ids=(mover.entity_id,),
                                         payload={"checkpoint": "FORCED_MOVEMENT", "distance_before": before, "distance_after": remaining})
                    break
    return remaining


def _of_event(effects: Any, event: dict[str, Any], key: str = "") -> Any:
    """The effects with every "$event" filled in from what happened (its condition, a push's heading; "$event:<key>": another value of it, "$event:system":
    the system of cultivation it was done with), also inside a save, and
    "$triggering_type" with its damage type or condition, also inside a name ("adapted_$triggering_type"); "$event:aspect": the Aspect
    of the technique, "$event:brings": the list of what it can do (event_filters.brings).
    ``same_effects`` with ``from: "mark"`` applies the mark chosen in the event. A follow-up waiting for its own event keeps its words."""
    if isinstance(effects, list):
        return [_of_event(effect, event) for effect in effects]
    if isinstance(effects, dict) and effects.get("type") == "same_effects" and effects.get("from"):
        return event[effects["from"]]
    if isinstance(effects, dict) and effects.get("type") != "on_event":
        return {name: _of_event(value, event, name) for name, value in effects.items()}
    if effects == "$event":
        return event[key]
    if effects == "$event:system":
        from .chosen_system import system_of

        return system_of(event["source_id"])
    if effects in ("$event:aspect", "$event:brings"):
        from .event_filters import brings

        typed = event["typed"]
        return typed.get("aspect") if effects == "$event:aspect" else sorted(brings(typed))
    if isinstance(effects, str) and effects.startswith("$event:"):
        return event[effects[7:]]
    if isinstance(effects, str) and "$triggering_type" in effects:
        return effects.replace("$triggering_type", str(event.get("damage_type") or event.get("condition")).lower())
    return effects


def offer_condition_gained(engine: Any, subject: Any, source_actor: Any | None, condition_name: str, *, applied: bool = False, transfer: Any = None, consequence=None) -> bool:
    """Generic before/after condition seam: typed after="condition_applied" rows
    run from the executor's condition_applied hook; prevention markers always
    answer CONDITION_ABOUT_TO_APPLY. No marker retains the legacy moment.
    A row whose own
    effects include the synthetic "prevent_condition" marker (this vocabulary has no printed-text
    equivalent to automate "end/resist the condition" against, so the compiler never produces one from
    real authority text; it exists so an owner-authored row can opt in) stops the condition from being
    applied; every other effect on the row still runs."""
    from .event_filters import fits

    checkpoint = "CONDITION_APPLIED" if applied else "CONDITION_ABOUT_TO_APPLY"

    def scoped(effects):
        return [{**e, "rule": {**e["rule"], "immune_from": source_actor.entity_id}}
                if e.get("rule", {}).get("immune_from") == "causer" else e for e in effects]

    def at_this_moment(row):
        if consequence and condition_name not in (row.get("conditions") or ()):
            return False
        prevents = any(isinstance(e, dict) and e.get("type") == "prevent_condition" for e in row.get("effects") or [])
        return applied == (row.get("after") == "condition_applied" and not prevents)

    own = _ordered_generic_rows(engine, subject.entity_id, "condition_gained") if subject.entity_id in getattr(engine, "typed_actor_ids", set()) else []
    for row in own:
        if not at_this_moment(row):
            continue
        if not _subject_ok(engine, subject, source_actor, row):
            continue  # not answerable (denied, Silenced, mark, reach), or kept for a marked creature
        with _row_guard(engine, subject, source_actor, row):
            if not _can_trigger(engine, subject, row) or not _generic_affordable(engine, subject, row) or not _generic_condition_ok(row, condition_name) \
                    or row.get("where") and not fits(engine, subject, row["where"], {"actor": source_actor, "subject": subject}):
                continue
            effects = _of_event(row.get("effects") or [], {"condition": condition_name.removeprefix("condition:typed.")})
            prevents = any(isinstance(e, dict) and e.get("type") == "prevent_condition" for e in effects)
            rest = [e for e in effects if not (isinstance(e, dict) and e.get("type") == "prevent_condition")]
            other = source_actor
            if row.get("reaction_target") == "creature_in_reach":
                other = choose_target(engine, subject, row, checkpoint, source_actor, condition_name)
                if other is None:
                    continue
                if not reaction_permitted_against(engine, subject, other):
                    continue
            target_ids = (other.entity_id,) if other is not None else ()
            if row.get("reaction_target") != "creature_in_reach" and not _consent(engine, row, subject, checkpoint, trigger={
                    "actor_id": getattr(source_actor, "entity_id", None), "target_id": subject.entity_id,
                    "condition_name": condition_name}):
                continue  # "Ask me": the player passed
            with _reaction_activation(engine, subject, source_actor, row) as permitted:
                if not permitted:
                    continue
                _open(engine, row, subject, target_ids, checkpoint, {"condition": condition_name})
                if not _spend_generic(engine, subject, row):
                    continue
                spend_reaction(engine, subject, row)
                _run_generic_effects(engine, subject, other, row, scoped(rest), recipient=subject if row.get("kind") == "ally_condition_gained" else None)
                prevents |= bool(subject.turn_flags.pop("condition_prevented", False))
                engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=subject.entity_id, target_ids=target_ids,
                                     payload={"checkpoint": checkpoint, "condition": condition_name, "prevented": prevents})
                return prevents
    # An ally about to gain the condition (R2, "you or a creature within 30 feet ... becomes Charmed, Frightened, Prone"):
    # a Factory ally in range may answer for it.
    for bystander in _ally_candidates(engine, subject):
        for row in _ordered_generic_rows(engine, bystander.entity_id, "ally_condition_gained"):
            if not at_this_moment(row):
                continue
            with _row_guard(engine, bystander, source_actor, row):
                if not _ally_row_ok(engine, bystander, source_actor, subject, row) or not _can_trigger(engine, bystander, row) \
                        or row.get("where") and not fits(engine, bystander, row["where"], {"actor": source_actor, "subject": subject}):
                    continue
                if not _generic_affordable(engine, bystander, row) or not _generic_condition_ok(row, condition_name) or not _generic_in_range(engine, bystander, subject, row):
                    continue
                other = source_actor if row.get("reaction_target") == "causer" else subject  # whom it strikes: whoever did it, or the ally
                if row.get("reaction_target") == "creature_in_reach":
                    other = choose_target(engine, bystander, row, checkpoint, source_actor, condition_name, affected=subject)
                    if other is None:
                        continue
                if row.get("reaction_target") != "creature_in_reach" and not _consent(engine, row, bystander, checkpoint, trigger={
                        "actor_id": getattr(source_actor, "entity_id", None), "target_id": subject.entity_id,
                        "condition_name": condition_name}):
                    continue
                effects = _of_event(row.get("effects") or [], {"condition": condition_name.removeprefix("condition:typed.")})
                prevents = any(isinstance(e, dict) and e.get("type") == "prevent_condition" for e in effects)
                with _reaction_activation(engine, bystander, other, row) as permitted:
                    if not permitted:
                        continue
                    _open(engine, row, bystander, (other.entity_id,), checkpoint, {"condition": condition_name, "protects": subject.entity_id})
                    if not _spend_generic(engine, bystander, row):
                        continue
                    spend_reaction(engine, bystander, row)
                    _run_generic_effects(engine, bystander, other, row, scoped([e for e in effects if not (isinstance(e, dict) and e.get("type") == "prevent_condition")]),
                                         protects=subject, doer=source_actor)
                    prevents |= bool(bystander.turn_flags.pop("condition_prevented", False))
                    engine._append_event("REACTION_RESOLVED", row["feature_id"], actor_id=bystander.entity_id, target_ids=(other.entity_id,),
                                         payload={"checkpoint": checkpoint, "condition": condition_name, "prevented": prevents})
                    if prevents:
                        if consequence:
                            from .held_moments import delay
                            delay(engine, subject, row["feature_id"], source_actor.entity_id, row["name"], consequence)
                        if any(e.get("take") for e in effects if e.get("type") == "prevent_condition"):
                            transfer(bystander)
                        return True
                    break
    return False


def _leave_for_after_hit(engine: Any, reactor: Any, other_id: str | None, target: Any, row: dict[str, Any],
                         effects: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Healing or Temporary HP a "drop to 1 HP instead" answer grants lands after the hit, not inside it (Heaven-Spiting Recovery: the
    lethal hit was eating the buffer it grants); flush_after_commit runs it.
    ``after_damage: true`` leaves an effect (e.g. movement) for that same checkpoint. Returns what runs now."""
    hold = any(e.get("type") == "hold_at_1hp" for e in row.get("effects") or [])
    later = [e for e in effects if e.get("after_damage") or hold and e.get("type") in ("temp_hp", "healing")]
    if not later:
        return effects
    from .paid_relocation import capture, retain_effect, preserve_pending

    entry = (target.entity_id, other_id, row, later, reactor.entity_id)
    retain_effect(engine, entry, capture(engine))
    preserve_pending(engine, "_typed_after_commit")
    engine.__dict__.setdefault("_typed_after_commit", []).append(entry)
    return [e for e in effects if e not in later]


def flush_after_commit(engine: Any, target_id: str) -> None:
    """Run what a damage reaction left for after the hit was committed (see on_damage's hold_at_1hp)."""
    from .hit_settlement import after_damage
    if after_damage(engine, lambda: flush_after_commit(engine, target_id)):
        return
    waiting = engine.__dict__.get("_typed_after_commit") or []
    mine = [entry for entry in waiting if entry[0] == target_id]
    if not mine:
        return
    from .paid_relocation import causal_scope, take_effect, preserve_pending

    preserve_pending(engine, "_typed_after_commit")
    engine.__dict__["_typed_after_commit"] = [entry for entry in waiting if entry[0] != target_id]

    for entry in mine:
        protected_id, other_id, row, effects, reactor_id = entry
        reactor = engine.state.actors.get(reactor_id)
        if reactor is not None and reactor.active:
            with engine._response_consequence(reactor, row["feature_id"], "after damage"), \
                    causal_scope(engine, take_effect(engine, entry)):
                _run_generic_effects(engine, reactor, engine.state.actors.get(other_id or ""), row, effects,
                                     protects=engine.state.actors[protected_id])


def defend_components(engine, target, components, source_definition_id, source_actor_id, *, native=False):
    """Defend one mixed-type hit before a single reaction/HP/concentration commit.

    Type-specific defenses run per component. A flat defense with the same
    source identity applies once across the hit, and it spends its whole amount
    across the components it covers instead of once per damage type: a whole
    packet loses a "reduce before Resistance" amount (Berserk) once before any
    component's Resistance. A component the target is immune to takes no
    damage and so absorbs no share of these amounts. Legacy defend calls retain
    their exact path; only an explicit native component list opts in.
    """
    totals={}
    for amount,kind in components:
        if type(amount) is not int or amount<0 or type(kind) is not str or not kind:
            raise ValueError('Damage components require nonnegative integers and named types')
        upper = kind.upper()
        if amount > 1 and (split := _split_type(engine, source_actor_id, target, upper, source_definition_id)):
            totals[split] = totals.get(split, 0) + amount // 2
            amount -= amount // 2
        totals[upper]=totals.get(upper,0)+amount
    original_totals = dict(totals)
    packet_totals = dict(totals)
    # Signed per-component adjustments apply only to components the target
    # is not immune to.
    eligible = {kind: amount for kind, amount in packet_totals.items()
                if amount > 0 and not _defenses(engine, target, kind, source_definition_id, source_actor_id,
                                                 native=native)["immune"]}
    for kind, amount in tuple(eligible.items()):
        packet_totals[kind] = max(0, amount - _incoming_reduction(
            engine, target, amount, kind, source_definition_id, source_actor_id))
    totals = packet_totals
    defended=[]
    # One ledger for every reduction that states one amount for the triggering
    # attack rather than for one of its damage types: the "reduce before
    # Resistance" rows. Each pays its amount once across these components
    # instead of once per damage type, and spends it only on damage a component
    # still holds, so a component an earlier amount already emptied carries the
    # rest to the components that still take damage.
    whole_hit={}
    for kind,amount in totals.items():
        value,found=defend(engine,target,amount,kind,source_definition_id,source_actor_id,
            native=native,defer_flat=True,whole_hit=whole_hit,
            incoming_reduction_applied=True)
        defended.append((kind,value,found,original_totals[kind]>0))
    reductions={}
    values_by_kind={kind:value for kind,value,_,_ in defended}
    for kind,value,found,_ in defended:
        if value<=0:continue
        for key,amount in found['reduction_sources'].items():
            entry=reductions.setdefault(key,{'amount':0,'kinds':set(),'grant':found["grants"].get(key)})
            entry['amount']=max(entry['amount'],amount)
            entry['kinds'].add(kind)
    remaining=dict(values_by_kind)
    # Different defenses share each component's remaining capacity; a source's
    # reduction cannot spill into a damage type it does not cover.
    for row in reductions.values():
        capacity=row['amount']
        for kind in sorted(row['kinds']):
            used=min(capacity,remaining.get(kind,0))
            remaining[kind]=remaining.get(kind,0)-used
            capacity-=used
            if not capacity:break
        if capacity < row["amount"] and (grant := row["grant"]):
            left = sum(remaining.values())
            _damage_reduced(engine, engine.state.actors[grant["grantor"]], engine.state.actors.get(source_actor_id), left + row["amount"] - capacity, left, source_definition_id, grant, target)
    # One accounting pass, above: each source spends its own amount across the
    # components it covers and every source shares that component's capacity,
    # so a second capped recompute here would count the same reduction twice.
    if not any(remaining.values()) and any(found.get('floored') and value>0 for _,value,found,_ in defended):
        remaining[next(kind for kind,value,_,_ in defended if value>0)]=1  # a reduction that "cannot reduce damage below 1"
    pending=max(0,sum(remaining.values()))
    applied=[found for _,value,found,_ in defended if value>0 and (found['reduction'] or found.get('pre_reduction'))]
    _spend_reductions(engine,target,{key:dict.fromkeys(one for found in applied for one in found[key]) for key in ('per_round','spends')})
    for kind,value,found,positive in defended:
        for mid in found['once']:
            modifier=target.modifiers.pop(mid,None)
            if modifier is not None:
                engine._append_event('MODIFIER_REMOVED',modifier.source_definition_id,actor_id=target.entity_id,
                    target_ids=(target.entity_id,),payload={'modifier_id':mid,'reason':'CONSUMED'})
        if positive and found['resistance_next']:
            _consume_resistance_next(engine,target,found['resistance_next'])
    return pending,tuple((amount,kind) for kind,amount in remaining.items())


RECORD = 'attack_reduction_budgets'


def key_for(provenance):
    return f'{provenance.attacker_id}:{provenance.target_id}:{provenance.roll_id}'


def current_key(engine, target):
    context = engine.damage_context()
    return key_for(context) if context is not None and context.target_id == target.entity_id else None


def consume(portions, pending, damage_type):
    for portion in portions:
        if portion['types'] and damage_type not in portion['types']:
            continue
        absorbed = min(pending, portion['remaining'])
        portion['remaining'] -= absorbed
        pending -= absorbed
    return pending


def packet_sequence(engine, target):
    """The existing damage-window event identifies a packet, including nesting."""
    return next((event.sequence for event in reversed(engine.events)
                 if event.event_type == 'REACTION_WINDOW_OPENED' and target.entity_id in event.target_ids
                 and event.payload.get('checkpoint') == 'DAMAGE_APPLICATION'), 0)


def remember(engine, target, pending, reduced, amounts, *, feature='', source='', reactor_id='', infer_window=True):
    """Return the caller's reduction; keep unused flat portions for this hit only.

    amounts is [(integer amount, allowed uppercase damage-type strings)]. Empty
    types means all types. With no confirmed attack, preserve packet semantics.
    This is called only after a reaction has been accepted and paid for.

    feature is the accounting token: it may carry an owner and condition instance
    that the reaction_reduction_carried callback needs. source is the player-facing
    ability ID that a carried receipt names in the log; it defaults to feature.
    reactor_id is the creature that spent the Reaction (an ally's protection budget
    sits on the protected target); carried receipts name it as the actor.
    infer_window=False is for callers with no accepted damage window of their own
    (a parked pre-damage guard): such budgets get no feature rather than the
    incoming attack's DAMAGE_APPLICATION window.
    """
    key = current_key(engine, target)
    if key is None or not amounts:
        return reduced
    if not feature and infer_window:
        # Reduction budgets are created only inside an accepted damage reaction;
        # retain its event source even when no accounting callback is registered.
        feature = next((event.source_definition_id for event in reversed(engine.events)
                        if event.event_type == 'REACTION_WINDOW_OPENED'
                        and event.payload.get('checkpoint') == 'DAMAGE_APPLICATION'), '')
    source = source or feature
    portions = [{'remaining': max(0, int(amount)), 'types': list(types), 'packet': packet_sequence(engine, target),
                 'feature': feature, 'source': source, 'reactor': str(reactor_id or '')}
                for amount, types in amounts]
    consume(portions, pending, str(getattr(engine, '_typed_pending_damage_type', '') or '').upper())
    portions = [p for p in portions if p['remaining'] or feature]
    if portions:
        from .paid_relocation import capture, retain_effect
        owner = capture(engine)
        for portion in portions:
            retain_effect(engine, portion, owner)
        records = target.turn_flags.setdefault(RECORD, {})
        records.setdefault(key, []).extend(portions)
    return reduced


def carry(engine, target, pending):
    """Apply surplus before offering another reaction for this damage packet."""
    key = current_key(engine, target)
    if key is None:
        return pending
    records = target.turn_flags.get(RECORD) or {}
    portions = records.get(key) or []
    packet = packet_sequence(engine, target)
    eligible = [portion for portion in portions if portion['packet'] != packet]
    before = [(portion, portion['remaining']) for portion in eligible]
    reduced = consume(eligible, pending, str(getattr(engine, '_typed_pending_damage_type', '') or '').upper())
    for portion in eligible:
        portion['packet'] = packet
    for portion, remaining in before:
        taken = remaining - portion['remaining']
        if taken and (portion.get('source') or portion.get('feature')):
            # Surplus belongs to the accepted defense that created this budget.
            # Publish its actual later consumption as a damage-checkpoint receipt;
            # the original reaction event describes only its first packet.
            engine._append_event('DAMAGE_REDUCTION_APPLIED', portion.get('source') or portion['feature'], actor_id=portion.get('reactor') or target.entity_id,
                target_ids=(target.entity_id,), payload={'checkpoint': 'DAMAGE_APPLICATION',
                    'reduction': taken, 'carried_budget': True,
                    'attack_roll_id': getattr(engine.damage_context(), 'roll_id', None)})
    return reduced


def apply_parked(engine, target, pending, parked, parts, reduced_by):
    """Subtract parked hit guards; each portion is named for its own guard (never the incoming attack).

    parts is [[feature, amount, reactor_id]] recorded by park().
    """
    if not parts:
        parts = [[reduced_by[-1] if reduced_by else '', int(parked), '']]
    for feature, amount, part_reactor_id in parts:
        before = pending
        pending = max(0, pending - int(amount))
        pending = remember(engine, target, before, pending, [(int(amount), ())], feature=str(feature), reactor_id=part_reactor_id, infer_window=False)
        if before and not pending:
            wheel_moves.counter(engine, engine.state.actors[part_reactor_id] if part_reactor_id else target, target, feature)
    return pending


def park(target, attacker_id, reduction, feature, *, engine=None, reactor_id=''):
    """Shared pre-damage hit guard receipt; the damage seam later binds the roll.

    Runtime callers pass engine so delayed hit_reduced/hit_absorbed consumers
    can resume the accepted guard's owner through follow_up_scope. The optional
    argument preserves existing pure fixture callers and saved flag bytes.
    """
    if reduction > 0:
        key = f'typed_hit_reduction:{attacker_id}'
        target.turn_flags[key] = int(target.turn_flags.get(key) or 0) + int(reduction)
        key = f'typed_hit_reduced_by:{attacker_id}'
        target.turn_flags[key] = [*(target.turn_flags.get(key) or []), str(feature)]
        # Each guard keeps its own amount so the receipt names the guard that actually reduced the hit.
        key = f'typed_hit_reduction_parts:{attacker_id}'
        target.turn_flags[key] = [*(target.turn_flags.get(key) or []), [str(feature), int(reduction), str(reactor_id or '')]]
        if engine is not None:
            from .paid_relocation import capture, retain
            retain(engine, ('parked_reduction', id(target), attacker_id, str(feature)), capture(engine))


def native_reduction(engine, event_type, kwargs):
    """Native numeric reactions publish the same paid budget in their receipt.

    This consumes an existing event contract without changing saved-fight code.
    Typed targets already use the quote seam, which also preserves type limits.
    """
    payload = kwargs.get('payload') or {}
    targets = kwargs.get('target_ids') or ()
    if (event_type != 'REACTION_RESOLVED' or payload.get('checkpoint') != 'DAMAGE_APPLICATION'
            or type(payload.get('reduction')) is not int or len(targets) != 1):
        return
    target = engine.state.actors.get(targets[0])
    reactor = engine.state.actors.get(kwargs.get('actor_id'))
    source = kwargs.get('source_definition_id') or next((event.source_definition_id for event in reversed(engine.events)
        if event.event_type == event_type and event.actor_id == kwargs.get('actor_id')
        and event.target_ids == tuple(targets) and event.payload == payload), '')
    if (target is None or reactor is None or target.entity_id in getattr(engine, 'typed_actor_ids', set())
            or source not in reactor.reaction_ids):
        return
    before, after = payload.get('pending_before'), payload.get('pending_after')
    if type(before) is int and type(after) is int:
        remember(engine, target, before, after, [(payload['reduction'], ())],
                 feature=source, source=source)


def native_carry(engine, target, amount, damage_type, source_id, source_actor_id, intent):
    if target.entity_id in getattr(engine, 'typed_actor_ids', set()):
        return None
    reduced = carry(engine, target, amount)
    return {'amount': reduced} if reduced < amount else None


def finish(engine, attacker, target, provenance, intent):
    records = target.turn_flags.get(RECORD)
    if records is not None:
        records.pop(key_for(provenance), None)
        if not records:
            target.turn_flags.pop(RECORD, None)


def dice_unless_types(engine: Any, actor: Any, row: dict[str, Any], eff: dict[str, Any]) -> int | None:
    """The generic ``dice_unless_types`` reaction_amount field.

    A reaction effect may carry ``"dice_unless_types": {"types": [...], "dice": {...}}``; when the damage now being
    taken is none of those types, the reduction rolls those dice instead (+ the row's own formula). Rows without
    the key are untouched.
    """
    rule = (eff or {}).get("dice_unless_types")
    if not rule:
        return None
    current = str(getattr(engine, "_typed_pending_damage_type", None) or "").upper()
    if current and current in {str(kind).upper() for kind in rule.get("types") or []}:
        return None  # the ordinary dice
    from .gate2_runtime_models import DiceSpec

    numbers = row.get("numbers") or {}
    dice = rule.get("dice") or {}
    bonus = int(numbers.get("key_mod", 0)) if str(eff.get("formula") or "") == "key_ability_modifier" else 0
    roll = engine.roller.roll(DiceSpec(count=int(dice.get("count") or 1), sides=int(dice.get("sides") or 8), modifier=bonus),
                              actor_id=actor.entity_id, reason=f"REACTION:{row.get('feature_id')}", critical=False)
    engine._record_roll(roll)
    return int(roll.total)


NONRECURSIVE_TRANSFER = "nonrecursive_transfer"


def transfers_allowed(engine, recipient):
    """Whether the current packet may receive source adjustments and transfers."""
    from .pending_damage import current

    packet = current(engine)
    if packet is not None and packet.target_id == recipient.entity_id and NONRECURSIVE_TRANSFER in packet.source_flags:
        return False
    defense = getattr(engine, "_nonrecursive_transfer_defense", None)
    return not (defense is not None and defense[0] == recipient.entity_id and defense[1] is packet)


def reach(engine, actor, feature_id, base_ft):
    """Shared pure reaction-range helper: no reply preserves the original distance."""
    return base_ft


def _perceives(engine: Any, reactor: Any, other: Any, row: dict[str, Any]) -> bool | None:
    """None when the reactor perceives ``other``; False when the shared rules do not let it."""
    from . import senses, stealth

    if other is None:
        return False
    from types import SimpleNamespace
    from .target_knowledge import sight_bypassed

    # Reaction rows carry their own feature identity, not a primary action ID.
    action = SimpleNamespace(parameters={'typed': {'source': row.get('feature_id')}})
    if sight_bypassed(engine, reactor, other, action):
        return None
    if any(c.condition_id == "condition:typed.blinded" for c in reactor.conditions.values()) and not senses.perceives_without_sight(engine, reactor, other):
        return False
    if not stealth.sees(engine, reactor, other):
        return False
    if any(c.condition_id in {"condition:typed.invisible", stealth.HIDDEN} for c in other.conditions.values()):
        return senses.sees_hidden(engine, reactor, other)
    return None


def sight_allowed(engine: Any, reactor: Any, other: Any, row: dict[str, Any]) -> bool | None:
    if not row.get("requires_sight"):
        return None
    return _perceives(engine, reactor, other, row)


def ally_sight_allowed(engine: Any, reactor: Any, subject: Any, row: dict[str, Any]) -> bool | None:
    """An ally reaction that names the harmed/protected creature ("an ally you can see").

    The ability's own activation says so (``requires_sight_of_subject``).
    """
    if row.get("requires_sight_of_subject") is not True:
        return None
    return _perceives(engine, reactor, subject, row)


def after_condition(ctx, name, subject):
    # The condition actually landed -- one named event for non-Reaction riders too.
    on_event(ctx.engine, {"kind": "condition_gained", "actor": ctx.actor, "subject": subject,
                          "condition": name, "source_id": ctx.source})
    rows = [row for attribute in ("typed_reaction_rows", "typed_passive_rows")
            for actor_rows in (getattr(ctx.engine, attribute, {}) or {}).values() for row in actor_rows]
    if not any(row.get("after") == "condition_applied" and not row.get("held_back") for row in rows):
        return
    offer_condition_gained(ctx.engine, subject, ctx.actor, name, applied=True)


def choose_target(engine, reactor, row, checkpoint, source_actor, condition_name, *, affected=None):
    """Ask once for Use + target; AI uses the normal extension-choice controller.

    Targets are checked with the actual granted attack profile, not the reaction
    activation. Direct noninteractive engine calls pick the first legal target;
    interactive service calls use its provider and preserve no-answer/no-use.
    """
    from .attack_declaration import can_target
    from .choice_checkpoints import dynamic_choice
    from .decision_text import resource_name

    ctx = generic_reaction_context(engine, reactor, None, row)
    attacks = [e for e in row.get("effects") or [] if e.get("type") == "attack"]
    if not attacks:
        return None
    targets = [a for a in engine.state.actors.values() if a.entity_id != reactor.entity_id and
               reaction_permitted_against(engine, reactor, a) and
               all(can_target(engine, reactor, a, row["feature_id"], action=ctx.action,
                              typed_profile=ctx.typed, effect=e,
                              range_ft=ctx.action.range_ft if ctx.action.range_ft is not None else ctx.action.reach_ft)
                   for e in attacks)]
    intent = getattr(engine, "_active_intent", None)
    if not targets:
        return None
    if intent is None:
        return None if _asking(engine, reactor, row) else targets[0]
    ids = [a.entity_id for a in targets]
    action = engine.action_catalog.get(getattr(engine, "_active_action_source_id", None))
    action_name = action.display_name if action else "the triggering posture change"
    affected = affected or reactor
    costs = ([] if row.get("free") else ["one Reaction"]) + [
        f"{c['amount']} {resource_name(c['resource_id'])}" for c in row.get("costs") or [] if c.get("amount")]
    cost = "Costs " + " and ".join(costs) if costs else "Costs nothing"
    strike = "make one unarmed strike" if all(e.get("attack_kind") == "unarmed" for e in attacks) else "make a granted attack"
    when = "after" if checkpoint == "CONDITION_APPLIED" else "before"
    trigger = {"actor_id": getattr(source_actor, "entity_id", None), "target_id": affected.entity_id,
               "affected_id": affected.entity_id, "feature_id": row["feature_id"], "name": row["name"],
               "action_name": action_name, "source_definition_id": getattr(action, "source_definition_id", None),
               "labels": {a.entity_id: f"Attack {a.display_name}" for a in targets},
               "prompt": f"{row['name']}: {when} {affected.display_name} becomes {condition_name.title()} during "
                         f"{action_name}, choose a creature in reach and {strike} against it, or pass. {cost}."}
    _, decision = dynamic_choice(engine, intent, ask_key(checkpoint, engine), reactor.entity_id,
                                 row.get("consent_source_id") or "reaction:typed." + row["feature_id"], trigger,
                                 spec_override={"option_ids": ids, "minimum_selections": 1,
                                                "maximum_selections": 1, "allow_decline": True,
                                                "automatic_use": True})
    if decision is None or decision.selection != "USE":
        return None
    return next(a for a in targets if a.entity_id == decision.option_ids[0])


def zone_line_allowed(engine: Any, reactor: Any, source: Any, subject: Any, row: dict[str, Any]) -> bool | None:
    """Named-zone line requirements for reactions, including Blind the Line.

    The trigger compiler supplies the printed zone name. Geometry uses the actual
    attacker and attacked creature, never the observer-to-attacker line.
    """
    name = row.get("requires_zone_los")
    if not name:
        return None
    if source is None or subject is None:
        return False
    from . import summons, zones

    ray = set(engine.grid.ray_cells(source.position, subject.position))
    return any((cell.x, cell.y) in ray for cell in (
        *(cell for zone in zones.owned(engine, reactor, str(name).lower()) for cell in zone.affected_cells),
        *(creature.position for creature in summons.counted_as(engine, reactor, str(name).lower()))))


def _mode_description(effects):
    """Describe selected compiled evidence, retaining save branches and GM riders."""
    lines, manual = [], False
    def visit(value, prefix=""):
        nonlocal manual
        if isinstance(value, list):
            for child in value:
                visit(child, prefix)
        elif isinstance(value, dict):
            manual |= value.get("type") in ("rider", "recorded_modifier")
            evidence = value.get("evidence")
            if evidence:
                line = prefix + str(evidence)
                if line not in lines:
                    lines.append(line)
            for key, child in value.items():
                if isinstance(child, (list, dict)):
                    visit(child, {"on_fail": "On a failed save: ", "on_success": "On a successful save: "}.get(key, prefix))
    visit(effects)
    return "\n".join(lines), manual


def manual_modes(engine, actor_id, block, rows):
    if actor_id not in (getattr(engine, "typed_ask_reactors", ()) or ()):
        return None
    expanded, changed = [], False
    for row in rows:
        modes = row.get("reaction_modes") or []
        if not row.get("ask") or not modes:
            expanded.append(row)
            continue
        changed = True
        for mode in modes:
            # "name" is what the menu shows; "ability_name" keeps the printed ability's own name for rules that ride
            # it by name (a named own_ability follow-up such as Ten Thousand Rebounds on Counterpressure).
            expanded.append({**row, "effects": deepcopy(mode["effects"]), "option": mode["index"],
                "name": f"{row['name']} — {mode['label']}", "ability_name": row.get("ability_name") or row["name"],
                "consent_source_id": f"reaction:typed.{row['feature_id']}:mode:{mode['index']}"})
    return expanded if changed else None


def mode_text(engine, context, rules):
    source = str(context.get("reaction_source_id") or "")
    base, separator, index = source.removeprefix("reaction:typed.").rpartition(":mode:")
    if not separator or not index.isdigit():
        return None
    for row in (getattr(engine, "typed_reaction_rows", {}) or {}).get(context.get("reactor_id"), []):
        if row.get("feature_id") != base:
            continue
        mode = next((m for m in row.get("reaction_modes") or [] if m["index"] == int(index)), None)
        if mode:
            summary, manual = _mode_description(mode["effects"])
            return {"feature_id": base, "name": f"{row['name']} — {mode['label']}",
                    "selected_mode": mode["label"],
                    "summary": summary or f"{mode['label']}.",
                    "table_note": ("Some effects in this mode require the GM; the table does not apply them automatically."
                                   if manual else "This choice runs the selected mode.")}
    return None


# --- Reaction economy ---
# Reaction economy: reactions that do not spend the Reaction, additional Reactions, and reaction cost waivers
# Shared helper answering two documented hooks from feature-block rows, so a new talent
# needs only data.
#
#   reaction_spend(engine, reactor, row, commit)   (typed_reactions.reaction_waived / spend_reaction)
#   generic_reaction_costs(engine, reactor, other, row, costs)
#
# Rows (combat/rules/feature_blocks.d/*.json, block "reaction_economy", compiled as the owner's passive rows):
#   {"block": "reaction_economy", "grant": "free", "covers": {...}, "while_state": "<state>"}
#         "once per round, you may use Static Guard without spending your Reaction" (Lightning Sovereign Incarnation): one
#         covered reaction a round does not spend the Reaction -- used first, so the Reaction stays for something else; it also
#         lets that reaction be taken when the Reaction is already spent. "every_time": true has no limit (Extensive Defense).
#   {"block": "reaction_economy", "grant": "extra", "covers": {...}, "while_state": "<state>"}
#         "gain one additional Reaction each round" (Adamant Guardian Incarnation; "usable only for Scoundrel talents"): once a
#         round, a covered reaction may be taken after the Reaction is spent. The engine still lets one reaction answer one
#         trigger; the ordinary Reaction is always used first.
#   {"block": "reaction_economy", "grant": "no_cost", "covers": {...}, "while_state": "<state>"}
#         "you may use Twist of Fate without spending CP" (Fate-Sovereign Incarnation): a covered generic reaction costs nothing.
#         (Twist of Fate is once a round by its own rule.)
#   "grants": [{...}, {...}]  several grants of one feature (Chaos-Step Incarnation: a free Swaying Guard and an extra Reaction).
#         A grant may start at a level ("from_cl"); several like ones are told apart by "use": 1, 2, 3 (Patrol's free responses).
#   covers  {"features": ["<mechanic id>", ...]} the named reactions; {"kind": "opportunity_attack"} Opportunity Attacks; {"Aspect": "<Aspect id>"} every reaction of that Aspect's
#           talents ("Scoundrel talents", "Drunken Style talents"); {"punchline": true} any Jester Punchline (a reaction whose
#           trigger needs a Foil mark); {"any": true} every reaction.
#   while_state  only while that timed state of the owner is on (combat/typed_executor.py; the talent's own "state" row).
# Uses are counted per round in the owner's turn flags, so a saved fight keeps them. Single grants retain
# "_round_reaction_economy:<feature>"; multiple grants append a stable fingerprint of the grant's rules, independently
# of their list order. A legacy feature-wide flag conservatively blocks all its grants for that recorded round only.
# Inert: a creature without such a row is never answered.
# Users: the Sovereign/Incarnation talents listed in combat/rules/feature_blocks.d/riders_c15.json.

BLOCK = "reaction_economy"
FLAG = "_round_reaction_economy:"


def _vessel_compile(block: str, spec: dict[str, Any], row: dict[str, Any], numbers: dict[str, Any]) -> list[dict[str, Any]] | None:
    """Foundation vessel passives (combat/rules/feature_blocks.d/foundations3.json, block
    ``foundations3_vessel``): Advantage on saves against named causes, and on checks too when the
    row prints ``checks`` (Moon-Mirror Soul Vessel; Bitter Heartfire Vessel prints saves only).
    Readers: vessel_save_advantage / vessel_check_advantage below,
    called by combat/typed_executor.py typed_save_modifiers and check_modes."""
    if block != "foundations3_vessel":
        return None
    return [{**row, **spec}]


def _vessel_row_matches(engine: Any, actor: Any, row: dict[str, Any], ability: str, wanted: set[str], source: Any) -> bool:
    """``while`` (a named state of the owner), ``subject`` (a state of whoever forces the roll) and ``kinds`` (its creature
    kinds) limit a row as they do an event line (event_filters)."""
    from .event_filters import fits

    abilities = {str(value).upper()[:3] for value in row.get("abilities") or []}
    return (not abilities or str(ability or "").upper()[:3] in abilities) \
        and bool(wanted & {str(value).lower() for value in row.get("against") or []}) \
        and fits(engine, actor, {key: row[key] for key in ("while", "subject", "kinds") if row.get(key)}, {"actor": source, "subject": source})


def vessel_save_advantage(engine: Any, actor: Any, ability: str, tags: Any, source: Any) -> bool:
    """True when a vessel passive grants Advantage on this save: the source is hostile (a different
    team), the save ability matches the row (an empty abilities list is any save), and a named
    cause or condition of the save is one the row lists. ``tags`` are the save's condition names
    plus its printed save categories and fixed damage type, as save dispatch names them
    (``category:`` and ``damage:`` prefixes are stripped here). Inert for a creature with no
    vessel row."""
    if actor is None or source is None or getattr(source, "team_id", None) is None \
            or source.team_id == actor.team_id:
        return False
    wanted = {str(tag).lower().removeprefix("category:").removeprefix("damage:") for tag in tags or ()}
    return any(_vessel_row_matches(engine, actor, row, ability, wanted, source)
               for row in _rows(engine, actor.entity_id, "foundations3_vessel"))


def vessel_check_advantage(engine: Any, actor: Any, ability: str, hazards: Any, against: Any) -> bool:
    """True when a vessel passive that prints checks grants Advantage on this check: the opposing
    creature is hostile, the ability matches one the row lists (an empty abilities list is any
    saving throw, never a check), and a hazard the check names is a listed cause (``category:``
    and ``damage:`` prefixes stripped, as dispatch names them). Inert for a creature with no
    vessel row, or a row without ``checks``."""
    if actor is None or against is None or getattr(against, "team_id", None) is None \
            or against.team_id == actor.team_id or not hazards:
        return False
    wanted = {str(tag).lower().removeprefix("category:").removeprefix("damage:") for tag in hazards}
    return any(row.get("checks") and row.get("abilities") and _vessel_row_matches(engine, actor, row, ability, wanted, against)
               for row in _rows(engine, actor.entity_id, "foundations3_vessel"))


def _compile(block: str, spec: dict[str, Any], row: dict[str, Any], numbers: dict[str, Any]) -> list[dict[str, Any]] | None:
    if block != BLOCK:
        return None
    base = {key: value for key, value in spec.items() if key not in {"block", "resource", "why", "grants"}}
    grants = [grant for grant in spec.get("grants") or [{}] if int(numbers.get("cl") or 1) >= int(grant.get("from_cl") or 1)]
    compiled = []
    for grant in grants:
        result = {**row, **base, **grant, "keeps_compiling": True}
        if len(grants) > 1:
            result["reaction_grant_key"] = _grant_identity(result)
        compiled.append(result)
    return compiled


def _economy_rows(engine: Any, actor: Any) -> list[dict[str, Any]]:
    grants = _rows(engine, actor.entity_id, BLOCK)
    from .typed_executor import condition_rule_instances

    # What another's ability gives its bearer while it lasts (rule "reaction_grant": the same fields).
    grants = [*grants, *({"feature_id": held.source_definition_id, **rule["reaction_grant"]}
                         for held, rule in condition_rule_instances(actor) if rule.get("reaction_grant"))]
    # Old saved bundles predate the compiled identity. Derive it without changing the saved rows.
    counts: dict[str, int] = {}
    for grant in grants:
        feature = str(grant.get("feature_id"))
        counts[feature] = counts.get(feature, 0) + 1
    return [{**grant, "reaction_grant_key": _grant_identity(grant)}
            if counts[str(grant.get("feature_id"))] > 1 and not grant.get("reaction_grant_key") else grant for grant in grants]


def _grant_identity(grant: dict[str, Any]) -> str:
    identity = {key: grant.get(key) for key in ("grant", "covers", "while_state")}
    if grant.get("use"):
        identity["use"] = grant["use"]
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:16]


def _aspect(feature_id: str) -> str:
    from .typed_numbers import authority_mechanics

    return str((authority_mechanics().get(feature_id) or {}).get("aspect_id") or "")


def covers(grant: dict[str, Any], row: dict[str, Any]) -> bool:
    """Whether a grant's ``covers`` names this reaction row."""
    wanted = grant.get("covers") or {}
    feature = str(row.get("feature_id") or "").partition("+")[0]  # "<id>+<state>": the same ability while that state lasts
    if wanted.get("any"):
        return True
    if feature in set(wanted.get("features") or ()) or wanted.get("kind", "") == row.get("reaction_kind"):
        return True
    if wanted.get("punchline") and str(row.get("requires_mark") or "").startswith("Foil: "):
        return True
    return bool(wanted.get("aspect")) and _aspect(feature) == wanted["aspect"]


def _on(engine: Any, actor: Any, grant: dict[str, Any]) -> bool:
    state = grant.get("while_state")
    if not state:
        return True
    from .typed_executor import active

    return active(engine, actor, state) is not None


def _unused(engine: Any, actor: Any, grant: dict[str, Any]) -> bool:
    if grant.get("once_per_fight"):
        return _usage_key(grant) not in actor.turn_flags
    if grant.get("every_time"):
        return True
    legacy = FLAG + str(grant.get("feature_id"))
    round_number = int(engine.state.round_number)
    return actor.turn_flags.get(legacy) != round_number and actor.turn_flags.get(_usage_key(grant)) != round_number


def _usage_key(grant: dict[str, Any]) -> str:
    """Persistent counter identity; existing single-grant rows/saves retain their original key."""
    key = FLAG + str(grant.get("feature_id"))
    return key + ":" + str(grant["reaction_grant_key"]) if grant.get("reaction_grant_key") else key


def waive(engine: Any, reactor: Any, row: dict[str, Any], commit: bool) -> str | None:
    for grant in _economy_rows(engine, reactor):
        if grant.get("grant") not in ("free", "extra"):
            continue
        if grant["grant"] == "extra" and reactor.reaction_available:
            continue  # the ordinary Reaction first
        if not (covers(grant, row) and _on(engine, reactor, grant) and _unused(engine, reactor, grant)):
            continue
        if commit:
            reactor.turn_flags[_usage_key(grant)] = int(engine.state.round_number)
            from .history_feed import note

            name = grant.get("name") or str(grant.get("feature_id")).rsplit(".", 1)[-1]
            what = row.get("name") or "the reaction"
            note(engine, str(grant.get("feature_id")), reactor,
                 f"{name}: {reactor.display_name} uses {what} without spending its Reaction{'' if grant.get('every_time') or grant.get('once_per_fight') else ' (once this round)'}." if grant["grant"] == "free"
                 else f"{name}: {reactor.display_name} uses its additional Reaction of this round for {what}.")
        return "free"
    return None


def named_again(engine: Any, reactor: Any, row: dict[str, Any]) -> bool:
    """Whether an additional Reaction is granted for this one ability by name ("use Twist of Fate twice per round")."""
    return any(grant["grant"] == "extra" and row["feature_id"] in grant["covers"].get("features", ()) and _on(engine, reactor, grant)
               for grant in _economy_rows(engine, reactor))


def no_cost(engine: Any, reactor: Any, row: dict[str, Any]) -> dict[str, Any] | None:
    """A reaction price waiver; ``once: round`` shares one use across the covered answers and d20 rewrites."""
    for grant in _economy_rows(engine, reactor):
        if grant.get("grant") == "no_cost" and covers(grant, row) and _on(engine, reactor, grant) and _unused(engine, reactor, grant):
            return grant
    return None
