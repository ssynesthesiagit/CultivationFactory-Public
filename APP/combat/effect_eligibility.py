"""Pure effect gates shared by typed execution and AI recovery estimates.

The caller owns activation-local damage_cache. Eligibility queries never mark a use,
open a menu, roll, emit events or invoke an effect. Typed execution also uses the
occurrence scope below to distinguish strikes without storing fight state.
"""
from __future__ import annotations

import copy
import re
from contextlib import contextmanager
from dataclasses import replace
from typing import Any
from .event_filters import _in_state, last_turn, technique, techniques_used
from .typed_executor import condition_rules


@contextmanager
def attack_damage_occurrence(ctx):
    """Scope one strike's child packets, including all recipients of a nested area save.

    Only activation-local cache entries are used. Nested strikes receive distinct integers;
    restoring the caller's occurrence keeps its remaining packets on the original roll.
    """
    previous = ctx.damage_cache.get('_damage_bonus_occurrence', 0)
    occurrence = int(ctx.damage_cache.get('_damage_bonus_counter', 0)) + 1
    ctx.damage_cache['_damage_bonus_counter'] = occurrence
    ctx.damage_cache['_damage_bonus_occurrence'] = occurrence
    try:
        yield
    finally:
        ctx.damage_cache['_damage_bonus_occurrence'] = previous


def damage_bonus_slot(ctx, effect):
    """Stage plus strike occurrence; area recipients within that occurrence share a roll."""
    return (effect.get('damage_bonus_stage'), ctx.damage_cache.get('_damage_bonus_occurrence', 0))


def require_modifier_period(effect):
    """Reject gated effects without a supported explicit clock."""
    if effect.get('modifier_once') and effect.get('modifier_once_period') not in ('turn', 'owner_turn', 'round'):
        raise ValueError('modifier_once_period must be turn, owner_turn or round')


def modifier_key(effect):
    """Use clock shared by typed execution and recovery/term eligibility.

    Explicit owner-turn gates keep their historical reset; turn gates reset
    at every creature's turn, and round gates use the current round.
    """
    require_modifier_period(effect)
    gate = effect.get('modifier_once')
    period = effect.get('modifier_once_period')
    return (f'typed_once_turn:modifier:{gate}' if period == 'turn'
            else f'once_per_round:modifier:{gate}' if period == 'round'
            else f'typed_modifier_once:{gate}')


def once_gate(engine, actor, key, period, *, spend=False):
    """Check or spend a turn/round gate using the engine's current round; ``use``: once for each act, whether a technique, however
    many it hits, or all of a creature's walking in its turn."""
    if key is None:
        return False
    if period == 'use':
        intent = getattr(engine, '_active_intent', None)
        now = f"{engine.state.round_number}:{getattr(intent, 'intent_id', '')}:{getattr(intent, 'state_version', '')}"
        if getattr(getattr(engine, '_active_candidate', None), 'kind', None) == 'MOVE':
            key, now = f"{key}:walk:{intent.actor_id}", engine.state.round_number
        if spend:
            actor.turn_flags[key] = now
        return spend or actor.turn_flags.get(key) == now
    if spend:
        actor.turn_flags[key] = engine.state.round_number if period == 'round' else True
        return True
    value = actor.turn_flags.get(key)
    return value == engine.state.round_number if period == 'round' else bool(value)


def modifier_gate(engine, actor, effect, *, spend=False):
    """Check or spend an effect's modifier gate. A held rule "used_twice" that names it gives it a second use."""
    if not effect.get('modifier_once'):
        return False

    key, period = modifier_key(effect), effect.get('modifier_once_period')
    if (once_gate(engine, actor, key, period)
            and any(effect['modifier_once'] in (rule.get('used_twice') or ()) for rule in condition_rules(actor))):
        key += ':2'
    return once_gate(engine, actor, key, period, spend=spend)


def damage_bonus_available(ctx, effect):
    """Optional compiler roll slot: stage and strike compete; area recipients share it.

    Used by typed effect dispatch and save-for-half's direct damage path. Absent metadata is
    inert. The string key survives the executor's between-hit cache copies, only for this use.
    """
    group = effect.get('damage_bonus_group')
    selected = ctx.damage_cache.get(f'damage_bonus_stage:{group}') if group else None
    return selected is None or selected == damage_bonus_slot(ctx, effect)


def _dealt_this_strike(ctx, damage_type):
    """Whether this strike dealt `damage_type` (>0, temporary HP included) to its subject(s).

    The factory compiler stamps ``requires_dealt_damage_type`` on a modifier's rows when its
    printed precondition is "When <ability> deals <type> damage" (Cutting Wind). The scan stops
    at this strike's own ATTACK_ROLLED (``ctx.attack_result``), so a bonus row cannot qualify
    itself with its own packet and an earlier strike cannot qualify this one. No attack
    snapshot (an AI estimate, a non-attack use) never qualifies. Transient only: reads the
    event log, stores nothing.
    """
    pool = [ctx.target] if ctx.target is not None else list(ctx.targets or ())
    wanted = {subject.entity_id for subject in pool if subject is not None}
    rolled = getattr(ctx, 'attack_result', None)
    if not wanted or not isinstance(rolled, dict):
        return False
    sources = {getattr(ctx, 'damage_source', None), getattr(ctx, 'source', None)} - {None}
    reason = rolled.get('reason')
    required = str(damage_type).upper()
    for event in reversed(getattr(ctx.engine, 'events', None) or ()):
        if (event.event_type == 'ATTACK_ROLLED' and event.actor_id == ctx.actor.entity_id
                and (event.payload == rolled
                     or (reason and (event.payload or {}).get('reason') == reason))):
            return False
        if (event.event_type == 'DAMAGE_COMMITTED' and event.actor_id == ctx.actor.entity_id
                and event.source_definition_id in sources
                and wanted.intersection(event.target_ids or ())
                and str((event.payload or {}).get('damage_type') or '').upper() == required
                and int((event.payload or {}).get('hp_damage') or 0)
                + int((event.payload or {}).get('temporary_hp_absorbed') or 0) > 0):
            return True
    return False


def eligible(ctx, effect, *, include_deferred=False):
    if not damage_bonus_available(ctx, effect):
        return False
    cl = int(ctx.numbers.get('cl') or 1)
    if effect.get('min_cl') and cl < int(effect['min_cl']):
        return False
    if effect.get('max_cl') is not None and cl > int(effect['max_cl']):
        return False
    if effect.get('menu') and effect.get('option') and effect.get('type') not in ('menu', 'menu_pick'):
        if not picked(ctx, effect):
            return False
        if str(effect["menu"]).startswith("spiritual_pressure") and _taken_over(ctx, effect):
            return False
    # What this use of the technique is: paid for with CP ("a 1+ CP blast"; false: one that cost none), shaped as an area, aimed at an object, with or without these augments, in this state of its user.
    if effect.get('paid_cp') not in (None, bool((ctx.typed.get('numbers') or {}).get('_cp_cost'))):
        return False
    if effect.get('needs_area') and not ctx.typed.get('area'):
        return False
    if effect.get('against_objects') and ctx.damage_cache.get('_object') is None:
        return False
    used = set(ctx.typed.get('augments') or ())
    if used & set(effect.get('unless_augment') or ()) or effect.get('if_augment') and not used & set(effect['if_augment']):
        return False
    if effect.get('while_state') and f"condition:typed.state.{effect['while_state']}" not in {held.condition_id for held in ctx.actor.conditions.values()}:
        return False
    # Printed "deals <type> damage" preconditions (Cutting Wind): the compiler stamps
    # requires_dealt_damage_type on the modifier's rows; they run only when this strike
    # actually dealt that type to its target.
    if effect.get('requires_damage'):
        from .gate2_engine import dealt_since
        roll, roller = ('SAVE_ROLLED', ctx.target) if ctx.save_result else ('ATTACK_ROLLED', ctx.actor)
        if not dealt_since(ctx.engine, ctx.actor, ctx.target, roll, roller, ctx.damage_source):
            return False
    if effect.get('requires_dealt_damage_type'):
        if not _dealt_this_strike(ctx, effect['requires_dealt_damage_type']):
            return False
    if effect.get('deferred'):
        return include_deferred  # execution registers watches before once gates
    gate = effect.get('modifier_once')
    if gate and effect.get('modifier_once_period') == 'owner_turn' and ctx.engine.state.current_actor_id != ctx.actor.entity_id:
        return False
    return not (gate and modifier_gate(ctx.engine, ctx.actor, effect)
                and not ctx.damage_cache.get(('modifier_once', gate)))



CONDITION = "condition:typed.denied_effects"


def denied_types(actor: Any) -> set[str]:
    """Union independent, still-active source instances without consuming them."""
    return {kind for state in actor.conditions.values() if state.condition_id == CONDITION and not state.data.get("lets_use")
            for kind in (state.data or {}).get("effect_types", [])}


def stopped(engine: Any, actor: Any, kind: str, delivered: bool = False, damage_type: str = "") -> bool:
    """Whether an ability this creature may still use brings about nothing of this kind (``deny_effects`` with ``lets_use``).

    ``next``: only the first activation it spoils (``done_after`` ends it); ``delivered``: only abilities carried by a weapon;
    ``kinds``: only damage of these types."""
    found = False
    for state in actor.conditions.values():
        data = state.data or {}
        if state.condition_id != CONDITION or not data.get("lets_use") or kind not in data["effect_types"] or data.get("delivered") and not delivered \
                or data.get("kinds") and damage_type not in data["kinds"]:
            continue
        found = True
        if data.get("next"):
            state.data = {**data, "spoiled": True}
    return found


def done_after(engine: Any, actor: Any) -> None:
    for state in [s for s in actor.conditions.values() if s.condition_id == CONDITION and (s.data or {}).get("spoiled")]:
        engine._remove_condition_instance(actor, state.instance_id, state.source_definition_id)


def contains_denied(value: Any, denied: set[str]) -> bool:
    """Whether any row in ``value`` is of a ``denied`` type or, for a state, of that ``effect_kind``."""
    if isinstance(value, dict):
        return not denied.isdisjoint((value.get("type"), value.get("effect_kind"))) or any(contains_denied(child, denied) for child in value.values())
    if isinstance(value, list):
        return any(contains_denied(child, denied) for child in value)
    return False


def apply(ctx: Any, eff: dict) -> None:
    from .typed_executor import effect_subjects, effect_expiry, parent_instance_id

    if not ctx.typed.get("source") or not eff.get("effect_types"):
        return
    for target in effect_subjects(ctx, eff, harmful=True):
        parent = parent_instance_id(target, eff["parent_condition"], ctx.source, ctx.actor.entity_id) if eff.get("parent_condition") else None
        ctx.engine._apply_condition(target, CONDITION, ctx.source, ctx.actor.entity_id,
            expires_on=effect_expiry(ctx, eff, target, condition=True),
            data={"effect_types": list(eff["effect_types"]), **{key: eff[key] for key in ("lets_use", "next", "delivered", "kinds") if eff.get(key)}, "label": str(eff.get("evidence") or ctx.action.display_name),
                  **({"ends_with_instance": parent} if parent else {})})


def candidate_allowed(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    denied = denied_types(actor)
    typed = (getattr(action, "parameters", None) or {}).get("typed") or {}
    if denied and contains_denied(typed.get("effects") or [], denied):
        return False
    return None


def open_to(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    """A rule's ``closed_to``: whoever is in these states cannot aim at the creature directly."""
    for target in (engine.state.actors.get(key) for key in candidate.target_ids or ()):
        if target is not None and target is not actor and any(
                _in_state(engine, target, actor, rule["closed_to"]) for rule in condition_rules(target) if rule.get("closed_to")):
            return False
    return None


def shut_out(engine: Any, actor: Any, target: Any) -> bool:
    """A rule's ``untouched``, beside ``closed_to``: nothing harmful gets through to it either of what such a creature does, has made or has summoned."""
    maker = actor and engine.state.actors.get((actor.summon or {}).get("owner")) or actor
    return maker is not None and maker is not target and any(rule.get("untouched") and (
        _in_state(engine, target, maker, rule["closed_to"]) or _in_state(engine, target, actor, rule["closed_to"])) for rule in condition_rules(target))


def fresh(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    """A rule's ``no_repeats``: no action, attack or technique that the creature used on its previous turn; "technique": an
    Action only for a technique it has not used on this one."""
    if action is None or action.economy == "NONE" or (action.parameters or {}).get("blessing"):
        return None
    rules = {rule["no_repeats"] for rule in condition_rules(actor) if rule.get("no_repeats")}
    if "technique" in rules and action.economy == "ACTION" and technique(action) in {None, *techniques_used(engine, actor)}:
        return False
    return False if True in rules and action.source_definition_id in last_turn(engine, actor) else None


def reaction_allowed(engine: Any, reactor: Any, other: Any, row: dict) -> bool | None:
    denied = denied_types(reactor)
    if denied and contains_denied(row, denied):
        return False
    return None


def effect_allowed(ctx: Any, eff: dict) -> bool | None:
    if eff.get("type") in denied_types(ctx.actor) or stopped(ctx.engine, ctx.actor, eff.get("type"), bool(ctx.typed.get("delivered_by"))):
        return False
    return None



resist_ability_CONDITION = "condition:typed.resist_ability"


def ability_id(ctx: Any) -> str:
    """One printed ability across its compiled augment variants."""
    return str(ctx.typed.get("source") or ctx.source)


def source_ability(engine: Any, source: str) -> str:
    action = engine.action_catalog.get(source)
    return str((((action.parameters or {}).get("typed") or {}).get("source") if action is not None else None) or source)


def resist_ability(ctx: Any, row: dict[str, Any]) -> None:
    from .typed_executor import effect_subjects, effect_expiry

    mode = str(row.get("mode") or "advantage").lower()
    for subject in effect_subjects(ctx, row, harmful=False):
        if subject.active:
            ctx.engine._apply_condition(
                subject, resist_ability_CONDITION, ctx.source, ctx.actor.entity_id,
                expires_on=effect_expiry(ctx, row, subject, condition=True) or "UNTIL_REMOVED",
                data={"ability": ability_id(ctx), "mode": mode,
                      "label": ("Immune to" if mode == "immune" else "Advantage on saves against") + f" {ctx.actor.display_name}'s {row.get('name') or 'ability'}"})


def resists(ctx_actor_id: str, subject: Any, source: str, mode: str) -> bool:
    """Whether this subject resists this ability from this particular caster."""
    return any(c.condition_id == resist_ability_CONDITION and c.source_actor_id == ctx_actor_id and (c.data or {}).get("ability") == source
               and (c.data or {}).get("mode") == mode for c in subject.conditions.values())


def save_mode(ctx: Any, subject: Any, ability: str, named: Any) -> dict[str, Any] | None:
    if resists(ctx.actor.entity_id, subject, ability_id(ctx), "advantage"):
        return {"bonus": 0, "modes": ["ADVANTAGE"]}
    return None


def unaffected(ctx: Any, subject: Any) -> bool | None:
    return False if resists(ctx.actor.entity_id, subject, ability_id(ctx), "immune") else None


def offered(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    aimed = [engine.state.actors.get(target_id) for target_id in candidate.target_ids or ()]
    if len(aimed) == 1 and aimed[0] is not None and resists(actor.entity_id, aimed[0], source_ability(engine, candidate.source_definition_id), "immune"):
        return False
    return None




STATES = frozenset({"below_half", "bloodied"})


def holds(creature: Any, state: str | None) -> bool:
    """True when ``state`` is empty or the creature is in it; an unknown name never holds."""
    if not state:
        return True
    if state not in STATES:
        return False
    if state == "bloodied":
        return is_bloodied(creature)
    return bool(creature is not None and creature.active and creature.maximum_hp > 0
                and creature.current_hp * 2 < creature.maximum_hp)


def self_hp_state_effect_allowed(ctx: Any, eff: dict) -> bool | None:
    state = eff.get("requires_self")
    return False if state and not holds(ctx.actor, state) else None


LOOKBACK = 80


def is_bloodied(creature: Any, hp: int | None = None) -> bool:
    """Bloodied: still active and at or below half its maximum HP (combat/unmaking.py's test), or in a state whose rule is
    ``counts_bloodied``; ``hp``: HP to test instead of its current."""
    from .typed_executor import condition_rules

    if creature is None or not creature.active or creature.maximum_hp <= 0:
        return False
    return (creature.current_hp if hp is None else hp) * 2 <= creature.maximum_hp or any(rule.get("counts_bloodied") for rule in condition_rules(creature))


def hp_before_attack(ctx: Any, target: Any) -> int:
    """The target's HP when the attack that is resolving was rolled: its HP now plus what that attack's own damage took.

    Read from the events like Batter's Exertion; with no attack roll of this actor against this
    target in the window (the gate used outside an attack) its HP now is returned.
    """
    lost = 0
    for event in reversed(ctx.engine.events[-LOOKBACK:]):
        if event.event_type == "ATTACK_ROLLED" and event.actor_id == ctx.actor.entity_id and target.entity_id in (event.target_ids or ()):
            return target.current_hp + lost
        if event.event_type == "DAMAGE_COMMITTED" and target.entity_id in (event.target_ids or ()):
            lost += int((event.payload or {}).get("hp_damage") or 0)
    return target.current_hp


def if_bloodied(ctx: Any, eff: dict[str, Any]) -> None:
    """Generic gate: run the nested ``effects`` only against those of this activation's subjects that are Bloodied."""
    from .typed_executor import run_effects

    nested = eff.get("effects") or []
    if not nested:
        return
    pool = [ctx.target] if ctx.target is not None else list(ctx.targets)
    if eff.get("before_damage"):
        subjects = [subject for subject in pool if is_bloodied(subject, hp_before_attack(ctx, subject))]
    else:
        subjects = [subject for subject in pool if is_bloodied(subject)]
    if not subjects:
        return
    run_effects(replace(ctx, targets=subjects, target=subjects[0] if len(subjects) == 1 else None), nested)


def if_condition(ctx: Any, eff: dict[str, Any]) -> None:
    """Generic gate: run nested ``effects`` only against whichever of this activation's own targets already carry the
    named condition (a bare name, e.g. "battered", resolved as ``condition:typed.<name>``, or a full condition id).
    Mirrors typed_executor.block_if_marked's shape for a plain condition instead of a placed mark; added here because
    Heaven-Crushing Exertion's own "if the target was already Battered, add 6d10 Force damage" was compiling as an
    unconditional bonus (no gate existed for a plain named condition, only for the mark system).
    ``unless`` names a condition that closes the gate (Buried but not Restrained)."""
    from .typed_executor import run_effects

    name = str(eff.get("condition") or "").strip()
    nested = eff.get("effects") or []
    if not name or not nested:
        return
    condition_id = name if name.startswith("condition:") else f"condition:typed.{name}"
    pool = [ctx.target] if ctx.target is not None else list(ctx.targets)
    held = lambda subject, wanted: any(c.condition_id == wanted for c in subject.conditions.values())
    subjects = [subject for subject in pool if subject is not None and held(subject, condition_id)
                and not (eff.get("unless") and held(subject, f"condition:typed.{eff['unless']}"))]
    if not subjects:
        return
    run_effects(replace(ctx, targets=subjects, target=subjects[0] if len(subjects) == 1 else None), nested)


# Choose-N menu helpers
MENU = "condition:typed.menu"


def _walk(effects: Any):
    for row in effects or []:
        if isinstance(row, dict):
            yield row
            for key in ("on_hit", "on_miss", "on_fail", "on_success", "otherwise", "ended", "failed", "options", "effects"):
                yield from _walk(row.get(key))


def catalog(engine: Any) -> dict[str, dict[str, Any]]:
    """{menu id: its menu row}, read once from the action catalog."""
    cached = engine.__dict__.get("_menu_catalog")
    if cached is None:
        cached = {}
        for action in engine.action_catalog.values():
            for row in _walk(((action.parameters or {}).get("typed") or {}).get("effects")):
                if row.get("type") == "menu" and row.get("id"):
                    cached.setdefault(str(row["id"]), row)
            row = (action.parameters or {}).get("menu_row")  # a menu of a passive feature, carried by its own buttons
            if row and row.get("id"):
                cached.setdefault(str(row["id"]), row)
        for name in ("typed_passive_rows", "typed_reaction_rows"):  # a menu inside what a passive or a Reaction does
            for held_row in (one for rows in (getattr(engine, name, None) or {}).values() for one in rows):
                for effects in (held_row.get("effects"), *(held_row.get("then") or {}).values()):
                    for row in _walk(effects):
                        if row.get("type") == "menu" and row.get("id"):
                            cached.setdefault(str(row["id"]), row)
        engine.__dict__["_menu_catalog"] = cached
    return cached


def _stored(actor: Any, menu_id: str) -> list[str] | None:
    for condition in actor.conditions.values():
        if condition.condition_id == MENU and (condition.data or {}).get("menu") == menu_id:
            return list((condition.data or {}).get("picks") or [])
    return None


def default_picks(menu: dict[str, Any]) -> list[str]:
    options = [str(label) for label in menu.get("options") or []]
    count = int(menu.get("count") or len(options))
    return list(dict.fromkeys(label for label in [*(menu.get("default") or []), *options] if label in options))[:count]


def picks(engine: Any, actor: Any, menu_id: str) -> list[str]:
    menu = catalog(engine).get(menu_id)
    if menu is None:
        return []
    stored = _stored(actor, menu_id)
    options = [str(label) for label in menu.get("options") or []]
    chosen = [label for label in stored if label in options] if stored is not None else default_picks(menu)
    return list(dict.fromkeys(chosen))[: int(menu.get("count") or len(options))]


def _taken_over(ctx: Any, effect: dict[str, Any]) -> bool:
    """A Spiritual Pressure about to land on a foe can be answered, as a condition can ("take that effect instead")."""
    from .typed_reactions import offer_condition_gained

    target = ctx.target
    return bool(effect.get("applies_to") == "target" and target is not None and target.team_id != ctx.actor.team_id
                and offer_condition_gained(ctx.engine, target, ctx.actor, "spiritual_pressure"))


def picked(ctx: Any, row: dict[str, Any]) -> bool:
    """Whether an effect tagged with a menu option runs now (run_effects): its option is one of its user's picks.

    ``menu_success``: the effect is what a successful save (or a miss) still leaves -- "Successful Save: Choose one."  Nothing
    printed says which of the picks the user takes then, so it is the first one, in the order the options are printed, that the
    menu's ``success_options`` (every option unless the text excludes some: "other than Stunned") allows."""
    menu_id, option = str(row.get("menu")), str(row.get("option"))
    chosen = picks(ctx.engine, ctx.actor, menu_id)
    if not row.get("menu_success"):
        return option in chosen
    menu = catalog(ctx.engine).get(menu_id) or {}
    allowed = menu.get("success_options") or menu.get("options") or []
    first = next((label for label in allowed if label in chosen), None)
    return first == option


def pick(engine: Any, actor: Any, menu_id: str, option: str, source: str) -> list[str]:
    """Choose an option: it replaces the pick chosen longest ago when N are already chosen."""
    menu = catalog(engine).get(menu_id)
    if menu is None or option not in (menu.get("options") or []):
        return []
    now = picks(engine, actor, menu_id)
    if option in now:
        return now
    count = int(menu.get("count") or len(now) + 1)
    now = [*now, option][-count:]
    for iid, condition in list(actor.conditions.items()):
        if condition.condition_id == MENU and (condition.data or {}).get("menu") == menu_id:
            del actor.conditions[iid]
            engine._append_event("CONDITION_REMOVED", source, actor_id=actor.entity_id, target_ids=(actor.entity_id,),
                                 payload={"condition_id": condition.condition_id, "instance_id": iid})
    engine._apply_condition(actor, MENU, source, actor.entity_id, expires_on="UNTIL_REMOVED",
                            data={"menu": menu_id, "menu_name": menu.get("name"), "picks": now,
                                  "label": f"{menu.get('name') or menu_id}: {'; '.join(now)}"})
    return now


def line(menu: dict[str, Any], chosen: list[str]) -> str:
    return f"{menu.get('name') or 'Choices'} ({menu.get('label') or 'chosen'}): {'; '.join(chosen)}."


def run_menu(ctx: Any, eff: dict[str, Any]) -> None:
    """The menu's own line: what was chosen (the tagged effects that follow run only for those)."""
    chosen = picks(ctx.engine, ctx.actor, str(eff.get("id")))
    ctx.rider(line(eff, chosen))
    for label in chosen:  # an option the table cannot run for itself is a GM line, said only when it was picked
        if (eff.get("gm") or {}).get(label):
            ctx.rider(f"{label}: {eff['gm'][label]}")


def run_pick(ctx: Any, eff: dict[str, Any]) -> None:
    chosen = pick(ctx.engine, ctx.actor, str(eff.get("menu")), str(eff.get("option")), ctx.source)
    menu = catalog(ctx.engine).get(str(eff.get("menu"))) or {}
    ctx.rider(f"{menu.get('name') or 'Choices'}: {'; '.join(chosen)}." if chosen else "That is not one of the choices.")


def menu_selection(parameters: dict[str, Any]) -> dict[str, Any] | None:
    pick = next((eff for eff in (parameters.get("typed") or {}).get("effects") or [] if eff.get("type") == "menu_pick"), None)
    return {"condition": MENU, "equals": {"menu": pick["menu"]}, "contains": {"picks": pick["option"]}} if pick else None


def _own_effects(mechanic: dict[str, Any]) -> list[Any]:
    """Every effect row a feature carries: its own, its modifier's and those of its options and answers."""
    return [*(mechanic.get("effects") or []), *((mechanic.get("modifier") or {}).get("effects") or []),
            *[row for option in (*(mechanic.get("options") or []), *(mechanic.get("answers") or [])) for row in option.get("effects") or []]]


def option_words(info: dict[str, Any], mechanic_id: str, row: dict[str, Any], label: str) -> str:
    """What picking ``label`` does: the row's own ``words``, else the chapter that names it, else the option's line in the
    feature's printed list, else its tagged effects read out (only when every one of them has words: half an option would mislead)."""
    from .option_text import chapter_option, compiled_words, printed_choice

    if own := (row.get("words") or {}).get(label) or chapter_option(label) or printed_choice(mechanic_id, label):
        return own
    effects = list(_walk(_own_effects(info["mechanics"].get(mechanic_id) or {})))
    tagged = [each for each in effects if each.get("menu") == row["id"] and each.get("option") == label
              and each.get("type") != "menu_pick" and not each.get("menu_success")]  # a success row repeats the failure's
    parts = [each["parts"][label] for each in effects if each.get("menu") == row["id"] and label in (each.get("parts") or {})]
    return compiled_words(list({str(each): each for each in tagged}.values()), {"numbers": info["numbers"]}, parts[:1])


def toggle_actions(info: dict[str, Any], mechanic_id: str, row: dict[str, Any], *, carry: bool = False) -> list[Any]:
    """A free button "Choose <name>: <option>" for each option of one menu row.  ``carry``: the menu belongs to a passive feature that
    has no action of its own, so the buttons carry the menu row (``parameters.menu_row``) for ``catalog`` to find."""
    from .gate2_runtime_models import ActionDefinition, EconomyKind

    out = []
    for label in row.get("options") or []:
        out.append(ActionDefinition(
            source_definition_id=f"action:typed.{info['short']}.menu.{_slug(row['id'])}.{_slug(label)}",
            display_name=f"Choose {row.get('name')}: {label}", owner_id=info["actor_id"], economy=EconomyKind.NONE,
            resolution_kind="TYPED", target_kind="SELF",
            parameters={"setting_only": True, "typed": {"effects": [{"type": "menu_pick", "menu": row["id"], "option": label}], "numbers": info["numbers"],
                                  "duration": {"kind": "instant"}, **({"min_cl": int(row["min_cl"])} if row.get("min_cl") else {})},
                        "expected_damage": 0, "player_only": True, "menu_toggle": row["id"], "menu_option": label,
                        **({"menu_row": row} if carry else {}),
                        "description": "\n\n".join(filter(None, (option_words(info, mechanic_id, row, label),
                                                                    f"Select {label} for your next {row['name']}. A new selection replaces your oldest one.")))}))
    return out


def toggles(info: dict[str, Any]) -> list[Any] | None:
    """A free button for each option of each menu the character's own abilities carry."""
    out = []
    seen: set[str] = set()
    for mechanic_id in info["owned_ids"]:
        mechanic = info["mechanics"].get(mechanic_id) or {}
        for row in _walk(_own_effects(mechanic)):
            if row.get("type") != "menu" or not row.get("id") or row["id"] in seen:
                continue
            seen.add(row["id"])
            # Reactions and triggered No Action abilities have no cast action for catalog to read.
            out.extend(toggle_actions(info, mechanic_id, row, carry=(mechanic.get("activation") or {}).get("economy") in ("reaction", "no_action")))
    return out or None


def _slug(text: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(text).lower()).strip("_")


def zone_parts(ctx: Any, spec: dict[str, Any]) -> dict[str, Any]:
    """The zone spec with the parts of the picked options merged in (combat/zones.py create)."""
    parts = spec.get("menu_parts") or []
    if not parts:
        return spec
    chosen = {(str(part.get("menu")), str(part.get("option"))) for part in parts
              if str(part.get("option")) in picks(ctx.engine, ctx.actor, str(part.get("menu")))}
    live = [part for part in parts if (str(part.get("menu")), str(part.get("option"))) in chosen]
    out = {key: value for key, value in spec.items() if key != "menu_parts"}
    for part in live:
        if part.get("difficult") and not out.get("difficult"):
            out["difficult"] = part["difficult"]
        if part.get("obscured") and not out.get("obscured"):
            out["obscured"] = part["obscured"]
    out["inside"] = [*(spec.get("inside") or []), *[copy.deepcopy(rule) for part in live for rule in part.get("inside") or []]]
    out["triggers"] = [*(spec.get("triggers") or []), *[copy.deepcopy(trigger) for part in live for trigger in part.get("triggers") or []]]
    return out
