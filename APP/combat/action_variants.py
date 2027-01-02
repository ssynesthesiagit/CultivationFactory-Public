"""Structured action variants used by the compiler, Meld, Protection and Mandates.

Metadata never changes legality, payments, effects or executable ids. A family may
have no currently legal base action; clients must still expose every legal child.
Costs on a choice are signed deltas (including resource substitutions); action.costs
remains the sole authority for payment.
"""
from __future__ import annotations

import re
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any

from rule_files import rule_json

from .gate2_runtime_models import ActionVariant, VariantChoice
from .history_feed import note


def cost_delta(costs, base_costs=()):
    total = Counter()
    for pool, amount in costs:
        total[pool] += amount
    for pool, amount in base_costs:
        total[pool] -= amount
    return tuple((pool, amount) for pool, amount in sorted(total.items()) if amount)


def choice(axis, key, label, costs=()):
    return VariantChoice(axis=axis, key=key, label=label, costs=tuple(costs))


def variant(base_key, base_label, choices=()):
    return ActionVariant(base_key=base_key, base_label=base_label, choices=tuple(choices))


def variant_name(value):
    labels = [part.label for part in value.choices]
    return value.base_label + (" + " + " + ".join(labels) if labels else "")


def with_variant(action, base_key, base_label, choices=()):
    """Annotate an existing executable action; do not clone or replace its rules."""
    value = variant(base_key, base_label, choices)
    # Existing diagnostic/event labels remain stable; player lists render choices
    # from this identity rather than treating those labels as variant data.
    return action.model_copy(update={"variant": value})


def settle_families(actions):
    """Settle every row's family identity against the rows that really exist.

    A family is a set of executable rows that differ by a choice (another way to pay, an augment, a
    centering, a recipient ...) and share variant.base_key. A row may keep a choice-less identity only
    as that family's own base (its source id is the base key); a single action's own
    base_key = its source id is harmless and the menu draws it as a plain row.

    A compile_actions plug-in that copies a compiled action to make a separately named action
    (Sound-Sovereign's longer Soundwalk Step, Swift Guardian's free Challenge) copies the source row's
    identity too. The copy has no choices of its own, so it is not a choice of the source action:
    without this it joins the source's card as a second "Standard" chip and loses its own name.
    Clones therefore carry no family; the base of a real family is annotated here even when it was
    built without a variant, because the compiler only annotates families as they appear. Used by
    compile_character for every compiled catalog (and therefore the table, sheet, pre-fight and AI
    lists that read it).
    """
    actions = list(actions)
    families = {}
    for action in actions:
        value = action.variant
        if value is None:
            continue
        family = families.setdefault(value.base_key, {'label': value.base_label, 'choices': False})
        family['choices'] = family['choices'] or bool(value.choices)
    settled = []
    for action in actions:
        value = action.variant
        if value is None:
            family = families.get(action.source_definition_id)
            if family and family['choices']:
                settled.append(action.model_copy(update={'variant': variant(action.source_definition_id, family['label'])}))
            else:
                settled.append(action)
        elif value.choices or action.source_definition_id == value.base_key:
            settled.append(action)
        else:
            settled.append(action.model_copy(update={'variant': None}))
    return settled


def extend_variant(action, selected):
    """Add/replace an axis on an already annotated action (e.g. Mass + augment)."""
    value = action.variant or variant(action.source_definition_id, action.display_name)
    parts = [part for part in value.choices if part.axis != selected.axis]
    return with_variant(action, value.base_key, value.base_label, [*parts, selected])


REST = "attack_action_rest"


FLAG = "special_attack_rest"   # a plain turn flag: it ends with the turn
FORGONE = "attacks_forgone"
UNMADE = "attacks_unmade"   # those the action just taken could not make: its target fell or is out of reach


_PRINTED = re.compile(r"Timing Detail:\s*Special Attack|\bis a Special Attack\b|Replace one attack (?:when you take the Attack action|with one attack)|Replace 1 (?:melee |ranged )?attack", re.I)


_RULES = Path(__file__).resolve().parents[1] / "authority" / "typed_mechanics" / "rules_text.json"


def _evidence_texts(value) -> list[str]:
    """Every effect-evidence sentence in a typed subtree, in order."""
    out: list[str] = []
    if isinstance(value, dict):
        if isinstance(value.get("evidence"), str):
            out.append(value["evidence"])
        for child in value.values():
            out.extend(_evidence_texts(child))
    elif isinstance(value, list):
        for child in value:
            out.extend(_evidence_texts(child))
    return out


def _typed_texts(mechanic: dict[str, Any]) -> str:
    """A typed record's own sentences: trigger, description, riders and effect evidence."""
    parts = [str((mechanic.get("activation") or {}).get("trigger") or "")]
    description = mechanic.get("description")
    parts.append(" ".join(description) if isinstance(description, list) else str(description or ""))
    parts += _evidence_texts(mechanic.get("effects") or [])
    parts += _evidence_texts(mechanic.get("options") or [])
    return "\n".join(part for part in parts if part)


@lru_cache(maxsize=1)
def special_ids() -> frozenset[str]:
    """The mechanics that are a Special Attack.

    A FULL record whose typed texts carry the fact (Spear Thrust's "Replace
    one attack with one attack...", Batter's "is a Special Attack") is read
    from those typed fields. Every other record keeps its printed text; a
    FULL record whose typed texts do not carry the fact (its printed Timing
    Detail line was never typed) also keeps the printed read until a typed
    form exists for it.
    """
    texts = rule_json(_RULES)
    mechanics = rule_json(_RULES.parents[1] / "Tianxia_Typed_Mechanics_Authority_R1.json")["mechanics"]
    out = set()
    for key, text in texts.items():
        if not isinstance(text, str):
            continue
        mechanic = mechanics.get(key) or {}
        if _PRINTED.search(_typed_texts(mechanic)):
            out.add(key)
        elif _PRINTED.search(text):
            out.add(key)
    return frozenset(out)


def _attacks(rows: Any) -> int:
    return max([1, *(int(row.get("attacks") or 1) for row in rows or [] if row.get("block") == "extra_attack")])


def attacks_of(engine: Any, actor: Any) -> int:
    return _attacks((getattr(engine, "typed_passive_rows", {}) or {}).get(actor.entity_id, []))


def blows_of(engine: Any, actor: Any) -> int:
    """How many attacks its Attack action makes, or a creature's Multiattack."""
    own = [typed["effects"] for action in engine.action_catalog.values() if action.owner_id == actor.entity_id and not action.costs
           and str(action.economy).upper() == "ACTION" and (typed := action.parameters.get("typed") or {}).get("effects")]
    return max([attacks_of(engine, actor), *(sum(_attacks_in(row) for row in effects) for effects in own if effects[0]["type"] == "attack")])


def _attacks_in(row: dict[str, Any]) -> int:
    return int(row.get("count") or 1) if row["type"] == "attack" else sum(map(_attacks_in, row["effects"])) if row["type"] == "extra_targets" else 0


def rest_of_the_attack_action(info: dict[str, Any]) -> list[Any] | None:
    special = special_ids() & set(info["owned_ids"]) or any(
        action.owner_id == info["actor_id"] and action.parameters.get("replaces_attack") for action in info.get("actions") or [])
    existing = {a.source_definition_id for a in info.get("actions") or []}
    return [a for a in replacement_actions(info) or [] if a.source_definition_id not in existing
            and (special or not a.parameters.get("begins_attack_action"))]


def replacement_actions(info: dict[str, Any]) -> list[Any] | None:
    """Compile owned Attack-action choices, preserving each talent's full payload.

    Weapon entries gain an optional single-strike Action to begin a mixed sequence.
    Remaining weapons spend one slot; remaining Special Attacks retain their own
    attack count, costs, targeting and restrictions. Explicit other economies and
    already composed entries are excluded. Callers own character eligibility.
    """
    if _attacks(info.get("passives")) <= 1:
        return None
    import copy

    from .gate2_runtime_models import EconomyKind
    from .factory_compiler import weapon_attacks

    out = []
    for action, typed, attack, _kind in weapon_attacks(info.get("actions") or [], info["actor_id"]):
        one = copy.deepcopy(typed)
        # The weapon-delivery contract (combat/weapon_delivery.py): available_weapons/weapon_identity treat this copy as that
        # weapon, and weapon_actions.weapon_attacks does not offer it again as a weapon of its own.
        one["weapon_source_id"] = action.source_definition_id
        one["variant_of"] = action.source_definition_id
        strike = {**copy.deepcopy(attack), "count": 1}
        strike.pop("count_by_cl", None)
        one["effects"] = [strike if effect is attack else copy.deepcopy(effect) for effect in typed.get("effects") or []]
        out.append(action.model_copy(update={
            "source_definition_id": f"{action.source_definition_id}.{REST}", "display_name": f"{action.display_name} (rest of the Attack action)",
            "economy": EconomyKind.NONE,
            "parameters": {**action.parameters, "typed": one, REST: True,
                           "expected_damage": int(int(action.parameters.get("expected_damage") or 0) / max(1, int(attack.get("count") or 1))),
                           "description": "Make one of the attacks remaining in your Attack action."}}))
        if action.parameters.get("replaces_attack"):
            continue  # a single attack as it is: it leaves the rest by itself
        out.append(action.model_copy(update={
            "source_definition_id": f"{action.source_definition_id}.attack_action_begin",
            "display_name": f"{action.display_name} (one attack; choose the rest)",
            "parameters": {**out[-1].parameters, REST: False, "begins_attack_action": True,
                           "description": "Spend your Action to make this attack, then choose your remaining attacks."}}))
    compiled = {action.source_definition_id for action in out}
    for action in info.get("actions") or []:
        if (action.owner_id != info["actor_id"] or action.economy != EconomyKind.ACTION
                or action.parameters.get(REST) or action.parameters.get("begins_attack_action") or not _special(action)
                or f"{action.source_definition_id}.{REST}" in compiled):
            continue
        out.append(action.model_copy(update={
            "source_definition_id": f"{action.source_definition_id}.{REST}",
            "display_name": f"{action.display_name} (replace remaining attacks)",
            "economy": EconomyKind.NONE,
            "parameters": {**copy.deepcopy(action.parameters), REST: True,
                "description": str(action.parameters.get("description") or "") +
                    " Uses remaining attacks of the same Attack action; all of this ability's normal costs and requirements still apply."}}))
    return out or None


def is_continuation(parameters: dict) -> bool:
    """Read the compiled Attack-action continuation marker from parameters."""
    return bool((parameters or {}).get(REST))


def _special(action: Any) -> bool:
    params = getattr(action, "parameters", None) or {}
    if "replaces_attack" in params:
        return bool(params["replaces_attack"])
    typed = params.get("typed") or {}
    return str(typed.get("option_of") or typed.get("source") or "") in special_ids()


def _slots(action: Any) -> int:
    """A talent keeps its printed attack count; a non-strike maneuver replaces one, or as many as its record says."""
    typed = (action.parameters or {}).get("typed") or {}
    cl = int((typed.get("numbers") or {}).get("cl") or 1)
    total = 0
    for effect in typed.get("effects") or []:
        if not isinstance(effect, dict) or effect.get("type") != "attack":
            continue
        count = int(effect.get("count") or 1)
        for low, high, scaled in effect.get("count_by_cl") or []:
            if int(low) <= cl <= int(high):
                count = int(scaled)
                break
        total += count
    return max(1, total, int((action.parameters or {}).get("replaces_attack") or 1))


def forgo_rest(engine: Any, actor: Any, action: Any) -> int:
    """Give up the attacks this act leaves in its user's Attack action; how many those were."""
    if is_continuation(action.parameters):
        left = int(actor.turn_flags.get(FLAG) or 0) - _slots(action)
    else:
        left = attacks_of(engine, actor) - _slots(action) if str(action.economy).upper() == "ACTION" else 0
    actor.turn_flags[FORGONE] = max(0, left)
    return max(0, left)


def of_the_attack_action(ctx: Any) -> bool:
    """One of the several attacks of the Attack action, with a weapon or without one."""
    return bool(ctx.typed.get("attack_action")) or f"{ctx.typed.get('variant_of') or ctx.source}.{REST}" in ctx.engine.action_catalog


def keep_unmade(ctx: Any, attacks: int) -> None:
    """Attacks of the Attack action whose target fell or is out of reach can still be made at another."""
    if of_the_attack_action(ctx):
        ctx.actor.turn_flags[UNMADE] = attacks


def special_attack_made(engine: Any, actor: Any, economy: str, source_definition_id: str) -> None:
    """What this act leaves of its user's Attack action: what a Special Attack did not use, and the attacks it could not make."""
    action = engine.action_catalog.get(source_definition_id)
    if action is None:
        return
    forgone, unmade = (int(actor.turn_flags.pop(flag, 0)) for flag in (FORGONE, UNMADE))
    own = _slots(action)
    if is_continuation(action.parameters):
        actor.turn_flags[FLAG] = max(0, int(actor.turn_flags.get(FLAG) or 0) - own - forgone) + unmade
        return
    if str(economy).upper() != "ACTION" or str(action.economy).upper() != "ACTION":
        return
    attacks = attacks_of(engine, actor)
    if attacks <= 1:
        return
    left = unmade
    if action.parameters.get("begins_attack_action") or _special(action):
        left += max(0, attacks - own - forgone)
    if left:
        actor.turn_flags[FLAG] = left
        note(engine, source_definition_id, actor, f"{action.display_name} used {attacks - left} of the {attacks} attacks of {actor.display_name}'s Attack action: "
                                                  f"{left} more this turn.")


def rest_left(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    if action is None or not is_continuation(action.parameters):
        return None
    return not actor.action_available and int(actor.turn_flags.get(FLAG) or 0) >= _slots(action)


def _rest_reason(engine: Any, actor: Any, action: Any) -> str | None:
    """Plain text when a rest-of-the-Attack row has no attacks left to spend; None while it is usable."""
    if action is None or not is_continuation(action.parameters):
        return None
    left = int(actor.turn_flags.get(FLAG) or 0)
    if not actor.action_available and left >= _slots(action):
        return None
    if actor.action_available:
        return "Use a Special Attack first: these are the attacks it leaves in your Attack action."
    total = attacks_of(engine, actor)
    if left <= 0:
        return ("Both attacks from your Attack action are used." if total == 2
                else f"All {total} attacks from your Attack action are used.")
    return f"This needs {_slots(action)} attacks left in your Attack action; you have {left}."


def rest_left_explained(engine: Any, actor: Any, candidate: Any, action: Any) -> str | None:
    """The reason beside a refused rest-of-the-Attack expansion."""
    return _rest_reason(engine, actor, action)


def rest_left_source_unavailable(engine: Any, actor: Any, action: Any) -> str | None:
    """The same plain reason for the lazy menu header, whose candidate vetoes run only on expansion."""
    return _rest_reason(engine, actor, action)
