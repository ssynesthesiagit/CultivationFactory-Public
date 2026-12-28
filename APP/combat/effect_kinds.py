"""The engine's effect kinds: which handler runs a typed effect row whose "type" is not a built-in block.

A typed effect row names its kind (``{"type": "end_effect", ...}``). The built-in blocks live in
``typed_executor.BLOCKS``; every other kind the engine resolves is listed in ``EFFECTS`` with the function
that runs it (``handler(ctx, row)``). A kind in neither table does nothing by itself: the module it is written for reads the row.

``HARMFUL`` is the harm a kind declares for ``effect_harm.classify_effect``: True harmful, False beneficial
or harmless. A kind it does not list is unclassified (None) and the row's own words decide. No engine kind
collects its damage with a hit (``hit_settlement.produces``) or refuses Forge transplanting
(``forged.secondary_fit``), so there is no table for either.

Readers: combat/typed_executor.py (run_effects), combat/factory_compiler.py (_does_something),
combat/effect_harm.py (classify_effect) and combat/choice_checkpoints.py (the folded paid_option
choice spec, imported lazily inside dynamic_choice). Import this module lazily, inside a function: it imports the handler
modules, which import the engine.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Callable

from .relation_models import opposed
from . import (
    action_geometry, deferred_damage, borrowed_abilities, borrowed_traits, ability_checks, blessings, action_availability, action_text as escape_options,
    area_safety, armour, attack_completion, attack_declaration, carry, concentration, condition_text, creature_attachment, creature_passage,
    creature_types, creatures, critical_attacks as attack_modifiers, chosen_system, d20_rewrite, deeds, defense_conversion, dynamic_size, effect_cover,
    effect_choose_from, effect_cover as docket_walls, effect_eligibility, effect_eligibility as menus, effect_endings, falling, fight_setup,
    former_states, equipment_properties as ammunition, extra_targets, flight, gate2_engine, gate4_engine, granted_movement, held_moments,
    information_results, joined_areas, kept_kinds, life_state, links, maximum_hp, light_sources, motion, mounts, movement_costs, movement_history,
    movement_steps, native_reactions, item_uses, object_interaction, object_placement, objects, on_hit_data, paid_relocation, path_numbers,
    penalty_instances, portals, posture, prepared_actions, prepared_attack, recipient_choices as rider_outcomes, recovery_admission, relations,
    resource_costs, roll_checkpoints, roll_modifiers, save_adjustments, save_context, senses, spatial_areas, speech, stealth, targeting,
    technique_interception as pending_technique, terrain_materials, terrain_patches, theft, traps, turn_uses, typed_executor,
    typed_executor as damage_declaration, typed_executor as flowers_aspect, typed_executor as restraint_riders, typed_executor as spatial_absence,
    voluntary_movement, zones, zones as lingering_areas, unmaking)



import copy
import re

PREFIX = "condition:typed.after_technique."


def defer(ctx: Any, row: dict[str, Any]) -> None:
    """Rows that wait for the end of the technique now running, whichever of the two uses it; with none running they come at once."""
    from .event_filters import in_flight
    from .typed_executor import run_effects

    running = in_flight(ctx.engine)
    if running is None or ctx.target is None or running.actor.entity_id not in (ctx.target.entity_id, ctx.actor.entity_id):
        run_effects(ctx, row.get("effects") or [])
        return
    if running.intent is None:
        # A direct declaration callback is not evidence that the technique completed.
        return
    condition_id = PREFIX + str(ctx.engine.state.event_sequence + 1)
    ctx.engine._apply_condition(running.actor, condition_id, ctx.source, ctx.actor.entity_id, expires_on="END_OF_CURRENT_TURN",
                                data={"intent_id": running.intent.intent_id, "effects": copy.deepcopy(row.get("effects") or []),
                                      "numbers": dict(ctx.numbers), "target": ctx.target.entity_id})


def finish(ctx: Any) -> None:
    from .typed_executor import run_effects
    from .typed_reactions import generic_reaction_context

    for held in list(ctx.actor.conditions.values()):
        if not held.condition_id.startswith(PREFIX) or (held.data or {}).get("intent_id") != getattr(ctx.intent, "intent_id", None):
            continue
        data = held.data or {}
        owner = ctx.engine.state.actors.get(held.source_actor_id)
        with ctx.engine._response_consequence(owner, held.source_definition_id, "after_technique"):
            ctx.engine._remove_condition(ctx.actor, held.condition_id, "system:after_technique.completed")
            if owner is None or not owner.active:
                continue
            inner = generic_reaction_context(ctx.engine, owner, ctx.engine.state.actors[data["target"]], {"feature_id": held.source_definition_id,
                                      "effects": data.get("effects") or [], "numbers": data.get("numbers") or {}}, ctx.intent)
            run_effects(inner, data.get("effects") or [])





from dataclasses import replace

SNAPSHOT = "_hp_before_attack"


def _last(engine: Any, event_type: str, actor_id: str, target_id: str | None = None) -> Any:
    for event in reversed(engine.events):
        if event.event_type != event_type:
            continue
        if event.actor_id == actor_id and (target_id is None or target_id in (event.target_ids or ())):
            return event
    return None


def _run(ctx: Any, subject: Any, rows: list[Any]) -> None:
    import copy

    from .typed_executor import run_effects

    run_effects(replace(ctx, targets=[subject], target=subject), copy.deepcopy(rows or []))


def if_missed_by(ctx: Any, row: dict[str, Any]) -> None:
    subject = ctx.target or (ctx.targets[0] if ctx.targets else None)
    if subject is None:
        return
    event = _last(ctx.engine, "ATTACK_ROLLED", ctx.actor.entity_id, subject.entity_id)
    if event is None:
        return
    payload = event.payload or {}
    margin = max(0, int(payload.get("target_ac") or 0) - int(payload.get("modified_total") or 0))
    if row["min"] <= margin if "min" in row else margin <= int(row.get("max") if row.get("max") is not None else 5):
        _run(ctx, subject, row.get("effects"))


def if_failed_by(ctx: Any, row: dict[str, Any]) -> None:
    subject = ctx.target or (ctx.targets[0] if ctx.targets else None)
    if subject is None:
        return
    if ctx.save_result is not None:
        short = ctx.save_dc - ctx.save_result.total
    else:
        event = _last(ctx.engine, "SAVE_ROLLED", subject.entity_id)
        if event is None:
            return
        payload = event.payload or {}
        short = int(payload.get("dc") or 0) - int(payload.get("total") or 0)
    if row["type"] == "if_saved_by":
        short = -short
    if int(row.get("min") if row.get("min") is not None else 5) <= short <= int(row.get("max") or short):
        _run(ctx, subject, row.get("effects"))


def if_lower_cl(ctx: Any, row: dict[str, Any]) -> None:
    """The creature is ``by`` or more Cultivation Levels below the user (``unless``: it is not); ``otherwise`` runs when not."""
    from .typed_executor import levels_below

    subject = ctx.target or (ctx.targets[0] if ctx.targets else None)
    if subject is not None and subject.active:
        _run(ctx, subject, row["effects"] if (levels_below(ctx, subject) >= row["by"]) != bool(row.get("unless")) else row.get("otherwise") or [])


def lasts(ctx: Any, row: dict[str, Any]) -> None:
    """The rows marked "banded" last as long as the first of ``bands`` that fits says. A band asks for a target at least ``by``
    Cultivation Levels below the user, for an own state (``while``), for both or for nothing; the rest of it (``duration``,
    ``repeat_save``) goes onto the rows."""
    from .typed_executor import active, levels_below

    subject = ctx.target or ctx.actor
    band = next(band for band in row["bands"] if ("while" not in band or active(ctx.engine, ctx.actor, band["while"]) is not None)
                and ("by" not in band or levels_below(ctx, subject) >= band["by"]))
    told = {key: value for key, value in band.items() if key not in ("by", "while")}

    def filled(part: Any) -> Any:
        if isinstance(part, list):
            return [filled(one) for one in part]
        if not isinstance(part, dict):
            return part
        return {**{key: filled(value) for key, value in part.items() if key != "banded"}, **(told if part.get("banded") else {})}

    _run(ctx, subject, filled(row["effects"]))


def if_size_at_most(ctx: Any, row: dict[str, Any]) -> None:
    subject = ctx.target or (ctx.targets[0] if ctx.targets else None)
    if subject is None or not subject.active:
        return
    engine = ctx.engine
    if row.get("max_size"):
        # "no larger than Large" is the creature's size right now, so growth counts: a Medium creature changed to
        # Huge is Huge. dynamic_size.current_category is the public helper that reads a recorded transformation
        # first and otherwise the sealed footprint width, so a legacy wide footprint counts as its real size too.
        from .dynamic_size import CATEGORIES, current_category

        if CATEGORIES.index(current_category(engine, subject)) <= CATEGORIES.index(str(row["max_size"]).title()):
            _run(ctx, subject, row.get("effects"))
        return
    larger = int(row.get("larger") if row.get("larger") is not None else 1)
    from .dynamic_size import cells

    if engine._footprint(subject).width_cells <= cells(engine, ctx.actor, "act", set(row.get("purposes") or ())) + larger:
        _run(ctx, subject, row.get("effects"))


def if_size_larger(ctx: Any, row: dict[str, Any]) -> None:
    subject = ctx.target or (ctx.targets[0] if ctx.targets else None)
    if subject is None or not subject.active:
        return
    engine = ctx.engine
    if row.get("min_size"):  # "against a Large or larger creature", whatever the size of who acts
        from .dynamic_size import CATEGORIES, current_category

        if CATEGORIES.index(current_category(engine, subject)) >= CATEGORIES.index(row["min_size"]):
            _run(ctx, subject, row.get("effects"))
        return
    if engine._footprint(subject).width_cells > engine._footprint(ctx.actor).width_cells + int(row.get("than") or 0):
        _run(ctx, subject, row.get("effects"))


def snapshot(ctx: Any) -> None:
    ctx.damage_cache[SNAPSHOT] = {target.entity_id: int(target.current_hp) for target in ctx.targets}


def if_dropped_by_attack(ctx: Any, row: dict[str, Any]) -> None:
    before = ctx.damage_cache.get(SNAPSHOT) or {}
    for subject in list(ctx.targets):
        if before.get(subject.entity_id, 0) > 0 and int(subject.current_hp) <= 0:
            _run(ctx, subject, row.get("effects"))




def piercing_area(ctx, row):
    from copy import deepcopy
    from . import typed_executor as te
    from .object_geometry import target_cells
    from .space import position
    from .target_knowledge import can_see
    from .effect_cover import WallSection
    from .objects import deal, area_reaches, walls_struck
    from .needle import ask, checkpoint_id
    from .source_expressions import cultivation_check, numbers_of

    engine, actor = ctx.engine, ctx.actor
    from .action_geometry import point
    origin = point(engine, actor) if row.get('scoped_origin') is True else actor.position
    aim = ctx.damage_cache.get('_checkpoint_aim') or ctx.destination
    if aim is None or aim == origin:
        return
    area = ctx.typed.get('area') or {}
    if area.get('shape') != 'line':
        raise ValueError('piercing_area requires a line')
    save = deepcopy(row['effects'][0])
    damage = next(e for e in save['on_fail'] if e['type'] == 'damage')
    known = [t for t in ctx.targets if opposed(t, actor) and can_see(engine, actor, t)]
    kinds = [str(k).upper() for k in damage.get('damage_types') or []]
    if len(kinds) > 1:
        # Only perceived recipients inform the automatic preference. The line
        # can later damage a hidden creature without disclosing its defenses
        # to the choice made before the shot.
        from .typed_reactions import damage_factor
        preferred = max(kinds, key=lambda k: (sum(damage_factor(engine,t,k,ctx.source,actor.entity_id) for t in known), -kinds.index(k)))
        choice = ask(engine, ctx.intent, checkpoint_id(engine, 'piercing_area_type', actor.entity_id), actor,
            'choice:needle.piercing_area_type', kinds, preferred=[preferred],
            labels={k:k.title() for k in kinds}, name=ctx.action.display_name,
            prompt=f'{ctx.action.display_name}: choose the damage type for this shot.')
        selected = choice[0] if choice else preferred
        for e in save['on_fail'] + save['on_success']:
            if e.get('damage_types'):
                e['damage_types'] = [selected]
    ctx.damage_cache['_area_targets'] = known
    # "spreads" here asks only for the mathematical shape, never for around-
    # corner propagation. Each recipient's current line of effect is tested
    # below, after the nearer objects have actually taken damage.
    shape = {**area, 'spreads': True}
    entries = []
    for creature in engine.state.actors.values():
        if creature.active and (row.get('all_creatures') is True or opposed(creature, actor)):
            cells = [position(p) for p in engine._actor_volume(creature) if te.in_area(engine, origin, aim, position(p), shape)]
            if cells:
                entries.append((min(engine.grid.distance_ft(origin, p) for p in cells), 1, creature.entity_id, creature))
    for obj in engine.state.objects.values():
        if not obj.destroyed and obj.current_hp is not None and obj.ac is not None:
            cells = [p for p in target_cells(engine, obj) if te.in_area(engine, origin, aim, p, shape)]
            if cells:
                entries.append((min(engine.grid.distance_ft(origin, p) for p in cells), 0, obj.object_id, obj))
    for wall in walls_struck(engine, origin, aim, area, {}):
        entries.append((engine.grid.distance_ft(origin, wall.position), 0, wall.object_id, wall))
    ctx.damage_cache['_ordered_objects'] = True
    row, broken = dict(row), False
    for _, kind, _, target in sorted(entries, key=lambda e: e[:3]):
        if kind == 0:
            if target.destroyed or not isinstance(target, WallSection) and not area_reaches(engine, origin, aim, target, area):
                continue
            maker = engine.state.actors.get(target.zone.owner_id if isinstance(target, WallSection) else (target.component or {}).get('owner_id'))
            # "equals": what the barrier of somebody as high as its user does unless a Cultivation Check beats the maker's DC:
            # "stop" the line, or "hold" with its own defenses.
            held = row.get('equals') and maker is not None and (theirs := numbers_of(engine, maker)).get('cl', 0) >= ctx.numbers['cl'] \
                and not cultivation_check(engine, actor, ctx.numbers, theirs['save_dc'], ctx.source)
            amount, damage_type = te.damage_roll(ctx, damage)
            deal(engine, actor, target, [(amount, damage_type)], ctx.source, multiplier=int(row.get('object_multiplier') or 1),
                 ignore_threshold=bool(row.get('ignore_threshold')) and not held, ignore_resistance=bool(row.get('ignore_resistance')) and not held)
            if held and row['equals'] == 'stop':
                break
            broken = broken or target.destroyed
        elif target.active and any(te.in_area(engine, origin, aim, position(p), area) for p in engine._actor_volume(target)):
            # A singleton Context bounds recipient selection, not save scope.
            # Keep the row's explicit area recipient: defenses must see the
            # selecting area save even while delivery proceeds nearest first.
            sub = te.Context(engine, actor, ctx.action, ctx.intent, ctx.typed, [target], target, ctx.damage_cache)
            te.run_effects(sub, [save])
            if broken and row.get('breach'):  # the first creature it strikes after breaking something
                te.run_effects(sub, row.pop('breach'))



import copy

RECORD = "condition:typed.persisted_technique"


def _copies(engine: Any, actor: Any, technique: list[str]) -> list[tuple[str | None, Any]]:
    """(held condition instance id or None for the current one, ConcentrationState), oldest first, of this technique's copies."""
    from . import concentration

    rows = [(iid, state) for iid, state in concentration.held(actor)]
    if actor.concentration is not None:
        rows.append((None, actor.concentration))
    return [(iid, state) for iid, state in rows
            if concentration.technique_of(engine, state.source_definition_id) in technique]


def _pool(actor: Any) -> str | None:
    from .roll_modifiers import cp_pool

    return cp_pool(actor)


def _cost(engine: Any, actor: Any, eff: dict[str, Any]) -> int:
    value = int(eff.get("cp", 2))
    if type(value) is not int or value < 0:
        raise ValueError("Persistence price must be a nonnegative integer")
    return value


def _start_round(engine: Any, sequence: int) -> int:
    """The round a copy began in: the last turn start at or before its CONCENTRATION_STARTED."""
    round_number = int(engine.state.round_number)
    for event in reversed(engine.events):
        if int(getattr(event, "sequence", 0) or 0) > int(sequence):
            continue
        if event.event_type == "TURN_STARTED":
            return int((event.payload or {}).get("round") or round_number)
    return round_number


def _expiry(engine: Any, action: Any, started_sequence: int) -> str:
    """The rest of the technique's printed duration, counted from when its copy began."""
    from . import typed_executor

    duration = dict(((getattr(action, "parameters", None) or {}).get("typed") or {}).get("duration") or {})
    kind = str(duration.get("kind") or "")
    per_unit = (typed_executor.rules().get("duration_rounds") or {}).get(kind)
    if isinstance(per_unit, int) and per_unit >= 1:
        total = max(1, int(duration.get("amount") or 1)) * per_unit
        left = total - (int(engine.state.round_number) - _start_round(engine, started_sequence))
        return effect_endings.round_token(engine, max(1, left))
    return typed_executor.duration_expiry(engine, {**duration, "concentration": False}) or "UNTIL_REMOVED"


def persist(ctx: Any, eff: dict[str, Any]) -> None:
    from . import concentration
    from .condition_requirements import remove_instance

    engine, actor = ctx.engine, ctx.actor
    named = eff.get("technique")  # one technique's name, or several
    copies = _copies(engine, actor, named if isinstance(named, list) else [str(named or "")])
    pool, cp = _pool(actor), _cost(engine, actor, eff)
    if not copies or cp and int(actor.resources.get(pool, 0)) < cp:
        ctx.rider(f"{eff.get('name')}: you are not concentrating on it, or cannot pay {cp} CP.")
        return
    held_iid, state = copies[-1]
    source = state.source_definition_id
    technique = concentration.technique_of(engine, source)
    action = engine.action_catalog.get(source)
    if cp:
        engine._spend_resource(actor, pool, cp, ctx.source)
    if eff.get("rounds") is not None:
        from .effect_endings import round_token
        expires = round_token(engine, int(eff["rounds"]))
    else:
        expires = _expiry(engine, action, int(state.started_sequence))
    starts = concentration.copies(actor, source)
    mine = lambda row_id, row: concentration.owner_copy(concentration.made_at(row_id, row), starts) == int(state.started_sequence)  # noqa: E731
    # 1. Its area stays for its own duration.
    if state.zone_id and state.zone_id in engine.state.zones:
        zone = engine.state.zones[state.zone_id]
        zone.concentration_link = False
        engine._append_event("ZONE_CREATED", zone.source_definition_id, actor_id=zone.owner_id, payload={"zone": zone.model_dump(mode="json")})
        state.zone_id = None
    # 2. What lasts as long as the copy lasts for the rest of the duration instead.
    kept: dict[str, list[list[str]]] = {"conditions": [], "modifiers": []}
    for holder in engine.state.actors.values():
        before_c, before_m = set(holder.conditions), set(holder.modifiers)
        for iid, row in list(holder.conditions.items()):
            data = dict(row.data or {})
            if row.source_definition_id == source and row.expires_on == "CONCENTRATION_END" and mine(iid, row):
                # Detach both representations before ending concentration;
                # otherwise the legacy flag reader removes the kept marker.
                if data.get("concentration") is True and data.get("source") == source:
                    data.update(concentration=False, label=str(data.get("label") or "").replace(" (Concentration)", ""))
                engine._update_condition_data(holder, row, copy.deepcopy(data), ctx.source, expires_on=expires)
                kept["conditions"].append([holder.entity_id, iid])
            elif data.get("concentration") is True and data.get("source") == source:  # a legacy concentration-flagged record
                data.update(concentration=False, label=str(data.get("label") or "").replace(" (Concentration)", ""))
                engine._update_condition_data(holder, row, data, ctx.source)
                kept["conditions"].append([holder.entity_id, iid])
        for mid, row in list(holder.modifiers.items()):
            if row.source_definition_id == source and row.expires_on == "CONCENTRATION_END" and mine(mid, row):
                del holder.modifiers[mid]
                engine._append_event("MODIFIER_REMOVED", ctx.source, actor_id=actor.entity_id, target_ids=(holder.entity_id,),
                                     payload={"modifier_id": mid, "reason": "PERSISTED"})
                engine._add_modifier(holder, row.source_definition_id, row.target_field, row.operation, row.value, row.applies_to,
                                     expires_on=expires)
        kept["conditions"] += [[holder.entity_id, iid] for iid in sorted(set(holder.conditions) - before_c)]
        kept["modifiers"] += [[holder.entity_id, mid] for mid in sorted(set(holder.modifiers) - before_m)]
    # 3. The Concentration ends; what it held stays.
    name = getattr(action, "display_name", None) or eff.get("name")
    engine._apply_condition(actor, RECORD, source, actor.entity_id, expires_on=expires,
                            data={"technique": technique, "source": source, "started": int(state.started_sequence), "kept": kept,
                                  "label": f"{name}: kept without Concentration ({eff.get('name')})"})
    if held_iid is None:
        engine._end_concentration(actor, "PERSISTED")
    else:
        remove_instance(engine, actor, held_iid, ctx.source)
    duration_text = (f"now remains active for {int(eff['rounds']) // 10} minute(s) "
                     if eff.get("rounds") is not None else "now lasts for the rest of its duration ")
    engine._append_event("PASSIVE_TRIGGERED", ctx.source, actor_id=actor.entity_id, target_ids=(actor.entity_id,),
                         payload={"text": f"{eff.get('name')}: {actor.display_name}'s {name} {duration_text}"
                                          f"without Concentration ({cp} CP)."})


def end_concentration(ctx: Any, eff: dict[str, Any]) -> None:
    """The user lets go of what it concentrates on; ``of``: of its earlier copies of these techniques only ("activating
    either again ends your previous activation"); ``applies_to`` "owner": whoever gave the user this button lets go."""
    from . import concentration
    from .typed_executor import effect_subjects

    if not eff.get("of"):
        ctx.engine._end_concentration(effect_subjects(ctx, {"applies_to": eff.get("applies_to") or "self"}, harmful=False)[0], "ENDED")
    now = ctx.actor.concentration
    held = [*concentration.held(ctx.actor), *([("", now)] if now else [])]
    for _iid, state in held[:-1] if held and concentration.technique_of(ctx.engine, held[-1][1].source_definition_id) == concentration.technique_of(ctx.engine, ctx.source) else held:
        if concentration.technique_of(ctx.engine, state.source_definition_id) in eff.get("of", ()):
            concentration.end_copy(ctx.engine, ctx.actor, state.started_sequence, "ENDED")


def persisted(engine: Any, actor: Any, technique: str) -> list[tuple[str, Any]]:
    """(record instance id, record) of this technique's copies kept without Concentration that still stand, oldest first."""
    rows = [(iid, row) for iid, row in actor.conditions.items() if row.condition_id == RECORD and (row.data or {}).get("technique") == technique]
    return sorted(rows, key=lambda pair: int((pair[1].data or {}).get("started") or 0))


# ---- chosen_weapon: effects for ONE weapon of the subject (engine kind, typed data only) ----


def chosen_weapon(ctx: Any, eff: dict[str, Any]) -> None:
    """Run the row's effects for ONE weapon of the subject: its roll_modifier rows answer only rolls made with
    that weapon, a condition row carries it as ``weapon``, and its lasting on-hit bonuses spend only on that weapon's hits. Asks when there are several.
    A row may name weapon_words (the motion rows' field) to limit the choice to weapons whose names contain one, or ``held``: only
    what it holds, never its own body."""
    from .typed_executor import run_effects
    from .needle import CHOICE, ask, checkpoint_id
    from .weapon_delivery import available_weapons

    bearer = ctx.target if ctx.target is not None else ctx.actor
    held = {key: action for key, action in available_weapons(ctx.engine, bearer, tuple(eff.get("weapon_words") or ()), include_native=not eff.get("held")).items()
            if ".improvised." not in key and not ((action.parameters or {}).get("typed") or {}).get("unarmed_option")}
    ids = sorted(held, key=lambda key: (".natural." in key, key))
    if not ids:
        return
    picked = ids if len(ids) == 1 else ask(
        ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "CHOSEN_WEAPON", ctx.source, bearer.entity_id), ctx.actor,
        CHOICE + "chosen_weapon", ids, labels={key: str(getattr(held[key], "display_name", None) or key) for key in ids},
        name=ctx.action.display_name, preferred=ids[:1], target_id=bearer.entity_id,
        prompt=f"{ctx.action.display_name}: choose the weapon of {bearer.display_name}.")
    weapon = (picked or ids[:1])[0]
    rows = [{**row, "scope": {**(row.get("scope") or {}), "weapon": weapon}} if row.get("type") == "roll_modifier"
            else {**row, "condition_data": {**(row.get("condition_data") or {}), "weapon": weapon}} if row.get("type") == "condition"
            else {**row, "weapon": weapon} if row.get("type") in ("ongoing", "state")
            else dict(row) for row in eff.get("effects") or []]
    ctx.damage_cache["_on_hit_weapon_id"] = weapon  # read by typed_executor._register_on_hit
    try:
        run_effects(ctx, rows)
    finally:
        ctx.damage_cache.pop("_on_hit_weapon_id", None)


# ---- "the target may use its Reaction to do one of the following" ----


def _can_stand(engine: Any, creature: Any) -> bool:
    """Whether ``creature`` can stand right now at no movement cost (the ``when: "prone"`` gate)."""
    from . import posture
    return posture.standing_cost(engine, creature, cost=0) is not None


def _can_escape(engine: Any, creature: Any) -> bool:
    """Whether ``creature`` has a live hold with an escape record (the ``when: "held"`` gate)."""
    from .action_text import live, options
    return any(live(creature, record) for _key, record in options(creature))


_WHEN = {"prone": _can_stand, "held": _can_escape,
         "weapon_target": lambda engine, creature: bool(_weapon_targets(engine, creature)),
         "can_move": lambda engine, creature: engine._effective_speed(creature) > 0}


def target_reaction(ctx: Any, eff: dict[str, Any]) -> None:
    """The target may immediately use its Reaction to do one of the following.

    Each option row names a ``label``, an optional ``display_label``, an optional ``when``
    (``"prone"``, ``"held"``, ``"weapon_target"`` or ``"can_move"``: the option is offered only
    if it can do something right now) and
    ``effects``. The target picks one offered option or none; a pick spends its Reaction and runs
    that option's rows with the target as the acting creature and no numbers from the user's row; an
    option with ``of_user`` is the user's own effect on it instead (banked healing). ``free``: no Reaction is spent;
    ``economy`` "action" or "bonus_action": that is spent instead of the Reaction.
    The subject defaults to the target, as the printed words name it.
    """
    from .typed_executor import default_subjects, run_effects
    from .typed_reactions import can_react
    from .needle import CHOICE, ask, checkpoint_id

    for subject in default_subjects(ctx, {**eff, "applies_to": eff.get("applies_to") or "target"}):
        options = {}
        for row in eff["options"]:
            when = row.get("when")
            if when is not None and not _WHEN[when](ctx.engine, subject):
                continue
            options[str(row["label"])] = row
        economy = eff.get("economy", "reaction")
        if not options or not (eff.get("free") or (can_react(ctx.engine, subject) if economy == "reaction" else getattr(subject, economy + "_available"))):
            continue
        picked = ask(ctx.engine, ctx.intent,
                     checkpoint_id(ctx.engine, "target_reaction", ctx.source, subject.entity_id),
                     subject, CHOICE + "target_reaction", list(options), allow_decline=True,
                     target_id=subject.entity_id,
                     labels={label: str(row.get("display_label") or label) for label, row in options.items()},
                     prompt=f"{ctx.action.display_name}: {subject.display_name} may {'do one of these' if eff.get('free') else f"use its {economy.replace('_', ' ').title()} to do one of these"}.")
        for label in picked or ():
            if not eff.get("free"):
                setattr(subject, economy + "_available", False)
            if options[label].get("of_user"):
                run_effects(replace(ctx, targets=[subject], target=subject), [dict(row) for row in options[label]["effects"]])
                continue
            run_effects(replace(ctx, actor=subject, targets=[subject], target=subject,
                                typed={**ctx.typed, "numbers": {}}),
                        [dict(row) for row in options[label]["effects"]])


def _shove(ctx: Any, eff: dict[str, Any]) -> None:
    from .needle import CHOICE, ask, checkpoint_id
    from .typed_executor import run_effects
    from .typed_reactions import opportunity_attack, opportunity_reach

    engine, shover = ctx.engine, ctx.actor
    if eff.get("spends") and not getattr(shover, eff["spends"] + "_available"):
        return
    ways = {f"{action.source_definition_id}|{foe.entity_id}": (action, foe) for action in engine.action_catalog.values()
            if action.owner_id == shover.entity_id and str(((action.parameters or {}).get("typed") or {}).get("unarmed_option")).startswith("shove_")
            for foe in engine.state.actors.values() if foe.active and opposed(foe, shover) and engine._distance_actor_to_actor(shover, foe) <= 5}
    for key in ways and ask(engine, ctx.intent, checkpoint_id(engine, "shove", ctx.source, shover.entity_id), shover, CHOICE + "shove", list(ways), allow_decline=True,
                            labels={key: f"{action.display_name}: {foe.display_name}" for key, (action, foe) in ways.items()},
                            prompt=f"{ctx.action.display_name}: {shover.display_name} may shove an enemy.") or ():
        action, foe = ways[key]
        if eff.get("spends"):
            setattr(shover, eff["spends"] + "_available", False)
        near = [ally for ally in engine.state.actors.values() if eff.get("opens") and ally.active and ally.team_id == shover.team_id and ally is not shover
                and engine._distance_actor_to_actor(ally, foe) <= int(opportunity_reach(engine, ally) or 0)]
        run_effects(replace(ctx, action=action, typed=action.parameters["typed"], targets=[foe], target=foe), action.parameters["typed"]["effects"][:1])
        for ally in near:
            if foe.active and engine._distance_actor_to_actor(ally, foe) > opportunity_reach(engine, ally):
                opportunity_attack(engine, ally, foe, ctx.intent, reach_ft=engine._distance_actor_to_actor(ally, foe), uses_reaction=False)


def basic_action(ctx: Any, eff: dict[str, Any]) -> None:
    """The creature takes this basic action at once and pays nothing for it: ``action`` dodge, dash, disengage, hide, search,
    help (it distracts the nearest enemy beside it) or shove (an enemy beside it, pushed or Prone as it likes; a push out of another
    ally's reach ``opens`` the foe to a free opportunity attack from that ally). ``spends``: it uses its Action for it (a shove: "bonus_action", if it takes it). ``inside`` eases where it may hide (combat/stealth.py can_hide)."""
    from .save_context import help_advantage
    from .typed_executor import default_subjects, run_effects

    engine, wanted = ctx.engine, eff["action"]
    for subject in default_subjects(ctx, {**eff, "applies_to": eff.get("applies_to") or "self"}):
        mine = replace(ctx, actor=subject, targets=[subject], target=subject)
        if eff.get("spends") is True:
            subject.action_available = False
        if wanted == "shove":
            _shove(mine, eff)
        elif wanted == "help":
            foes = [who for who in engine.state.actors.values() if who.active and opposed(who, subject)
                    and engine._distance_actor_to_actor(subject, who) <= 5]
            if foes:
                help_advantage(replace(mine, target=foes[0], targets=[foes[0]]), {})
        elif wanted == "dodge":
            engine._apply_condition(subject, "condition:core.dodge", ctx.source, subject.entity_id, expires_on="START_OF_SELF_NEXT_TURN")
        elif wanted == "dash":
            subject.movement_remaining_ft += engine._effective_speed(subject)
        elif wanted == "disengage":
            subject.turn_flags["disengaged"] = True
        else:
            for action in engine.action_catalog.values():
                if action.owner_id == subject.entity_id and (action.parameters or {}).get("stealth") == wanted and action.parameters.get("basic"):
                    run_effects(mine, [{**row, **({"inside": eff["inside"]} if eff.get("inside") else {})} for row in action.parameters["typed"]["effects"]])


def stand_up(ctx: Any, eff: dict[str, Any]) -> None:
    """"Stand from Prone" as a granted option: the creature named (the acting one when none is) stands and spends no movement."""
    from . import posture
    posture.stand_up(ctx.engine, ctx.actor if eff.get("applies_to") in (None, "self") else ctx.target, source_id=ctx.source, cost=0)


def _weapon_refused(engine: Any, actor: Any, weapon: Any) -> bool:
    """Whether the ordinary attack path would refuse this weapon's strike now: no ammunition left, too few
    free hands, or a thrown weapon no longer held. Offering such a pair would spend the Reaction for nothing,
    so the gate and the pick share this one refusal check (the same seams the refusal itself reads)."""
    from .carry import weapon_allowed
    from .equipment_properties import ammunition_choice
    from .loadout import offered
    attack = {'type': 'attack', 'attack_kind': 'weapon', 'count': 1, 'on_hit': []}
    return (ammunition_choice(engine, actor, None, weapon) is False
            or offered(engine, actor, None, weapon) is False
            or weapon_allowed(engine, actor, weapon, effect=attack) is False)


def _weapon_targets(engine: Any, actor: Any, only: Any = None, *, melee: bool = False, unarmed: Any = False, chooser: Any = None, anyone: bool = False) -> dict[str, tuple[Any, Any]]:
    """Every (ready weapon, enemy it reaches and sees) pair the creature could attack with right now ("only": this enemy
    alone; "melee": no weapon that shoots or is thrown past its reach; "unarmed": with its Unarmed Strike, "too": with that or a weapon;
    "chooser": who makes it attack, with a weapon or unarmed, and whose enemies it is sent against; "anyone": at friends too)."""
    from .weapon_delivery import ready_weapons, triggered_melee_weapon
    from .attack_reach import current_reach
    from .action_geometry import distance
    pairs = {}
    strike = triggered_melee_weapon(engine, actor, unarmed=True) if unarmed or chooser else None
    for key, weapon in {**({} if unarmed is True else ready_weapons(engine, actor)), **({"unarmed": strike} if strike else {})}.items():
        if _weapon_refused(engine, actor, weapon):
            continue
        reach = weapon.reach_ft or 5 if melee else current_reach(engine, actor, weapon)
        if melee and "ranged" in str(next((row.get("attack_kind") for row in weapon.parameters["typed"]["effects"] if row.get("type") == "attack"), "")):
            continue
        for other in engine.state.actors.values():
            if (other.active and other is not actor and (anyone or opposed(other, chooser or actor)) and only in (None, other)
                    and distance(engine, actor, other) <= reach
                    and engine._line_of_sight_actor_to_actor(actor, other)):
                pairs[f"{key}|{other.entity_id}"] = (weapon, other)
    return pairs


def granted_weapon_attack(ctx: Any, eff: dict[str, Any]) -> None:
    """"Make one weapon attack" granted outside the creature's own action; with "summon" the user's own nearest creature
    of that group makes it; "commanded": the target makes it with its Reaction, at whoever the user picks.

    The acting creature picks a ready weapon and a creature it reaches; the ordinary attack
    interpreter resolves one attack with that weapon's own profile. The weapon's typed range
    and Disadvantage ride along, so a ranged attack past its normal range rolls with
    Disadvantage exactly as it would on the creature's own turn. "at": "target" keeps it to the effect's own
    target ("first": to the original target of extra_targets), "melee" to a melee attack, "family" to that kind of weapon ("axe"), "advantage" and "disadvantage" are how it
    rolls, and "on_hit" is what a hit adds. "by": "target" makes the effect's target attack an enemy of the user, who chooses
    which; "nearest": it attacks the creature nearest to it, whoever that is. "floor_again": with the
    Dao Body's least damage although a hit had it this turn (combat/mythic.py at_least). "against": only creatures in this state (combat/event_filters.py).
    "uses_up": the mark or area the strike came from (e.g. a footprint).
    "from_state": spend the state's ``keep_place`` origin ("origin <state>"); after spending a ``mark``,
    the user can keep that place instead when another of the marks could have paid.
    """
    from .event_filters import _in_state
    from .typed_executor import block_attack
    from .needle import CHOICE, ask, checkpoint_id
    from .event_filters import suits
    from .motion import attack_action
    from .summons import nearest
    from .typed_reactions import can_react

    engine, unarmed = ctx.engine, eff.get("unarmed") or False
    if name := eff.get("from_state"):
        from .blessings import held
        from .save_context import pick
        from .typed_executor import bears_mark

        place = held(ctx.actor, name, ctx.actor.entity_id)
        if not place:
            return
        if eff.get("mark") and bears_mark(ctx.actor, ctx.actor.entity_id, eff["mark"]) and not pick(
                engine, ctx.actor, "from_state", ctx.action.display_name, ["Use " + place.data["label"]], subject=ctx.actor):
            return
        origin = {"id": place.instance_id, "label": place.data["label"], "position": place.data["place"], "state": name, "fixed": 1}
        engine._remove_condition_instance(ctx.actor, place.instance_id, ctx.source)
        with action_geometry.activate(engine, ctx.actor, ctx.source, origin, action=ctx.action):
            return granted_weapon_attack(ctx, {**eff, "from_state": None, "origin": origin})
    forced = bool(eff.get("commanded")) or eff.get("by") == "target"
    actor = nearest(engine, ctx.actor, eff["summon"], ctx.actor) if eff.get("summon") else ctx.target if forced else ctx.actor
    if eff.get("commanded") and not can_react(engine, actor):
        return
    only = engine.state.actors[ctx.damage_cache["_first_target"]] if eff.get("at") == "first" else ctx.target if eff.get("at") == "target" else None
    pairs = _weapon_targets(engine, actor, only, melee=bool(eff.get("melee")), unarmed=unarmed,
                            chooser=ctx.actor if forced else None, anyone=bool(eff.get("nearest"))) if actor else {}
    if eff.get("family"):
        pairs = {key: pair for key, pair in pairs.items() if suits(pair[0].parameters["typed"], {eff["family"]})}
    if not pairs and forced:  # bare-handed: its Unarmed Strike
        unarmed, pairs = True, _weapon_targets(engine, actor, only, unarmed=True, chooser=ctx.actor, anyone=bool(eff.get("nearest")))
    if eff.get("against"):
        pairs = {key: pair for key, pair in pairs.items() if _in_state(engine, ctx.actor, pair[1], eff["against"])}
    if eff.get("nearest"):
        feet = {other.entity_id: engine._distance_actor_to_actor(actor, other) for other in engine.state.actors.values() if other.active and other is not actor}
        pairs = {key: pair for key, pair in pairs.items() if feet[pair[1].entity_id] == min(feet.values())}
    if not pairs:
        return
    chosen = list(pairs) if len(pairs) == 1 else ask(
        engine, ctx.intent, checkpoint_id(engine, "granted_weapon_attack", ctx.source, actor.entity_id), ctx.actor if forced else actor,
        CHOICE + "granted_weapon_attack", list(pairs),
        labels={key: f"{weapon.display_name} at {other.display_name}" for key, (weapon, other) in pairs.items()},
        prompt=f"{ctx.action.display_name}: {actor.display_name} makes one {'Unarmed Strike' if unarmed is True else 'attack' if unarmed else 'weapon attack'}. Choose the weapon and the creature.",
        maximum=1, allow_decline=False)
    if not chosen:
        return
    weapon, enemy = pairs[chosen[0]]
    if eff.get("commanded"):
        actor.reaction_available = False
    if eff.get("spends") == "action":  # what it must do on its own turn is that turn's Action
        actor.action_available = False
    attack = {'type': 'attack', 'attack_kind': 'unarmed' if unarmed is True or chosen[0].startswith("unarmed|") else 'weapon', 'count': 1,
              'on_hit': [{'type': 'damage', 'weapon_damage': True}, *eff['on_hit']] if eff.get('on_hit') else [], 'advantage': eff.get('advantage')}
    typed = {key: value for key, value in ((weapon.parameters or {}).get("typed") or {}).items() if key in (
        'weapon', 'numbers', 'source', 'duration', 'mundane', 'proficient', 'magic_bonus', 'aspect',
        'range_ft', 'long_range_ft', 'disadvantage')}
    typed.update({how: True for how in ('disadvantage', 'floor_again') if eff.get(how)})
    typed['effects'] = [attack]
    strike = replace(ctx, actor=actor, action=attack_action(engine, actor, weapon, weapon), targets=[enemy], target=enemy,
                     typed=typed, damage_cache={})
    if eff.get("origin"):
        with action_geometry.activate(engine, actor, strike.source, eff["origin"], action=strike.action):
            block_attack(strike, attack)
    else:
        block_attack(strike, attack)
    if eff.get("uses_up"):
        from .action_geometry import use_up
        use_up(engine, actor, ctx.source, eff["uses_up"])


# ---- Escape_option_attempt ----


def escape_option_attempt(ctx: Any, row: dict[str, Any]) -> None:
    """One printed try at ending a hold on the acting creature (or, when helping, on its target).

    The hold records, the
    roll (``attempt``) and the Advantage record (``assistance_mode``) stay in ``combat/action_text.py``. A row carrying
    ``advantage`` leaves that record first, so the try that follows rolls with Advantage on a
    check-kind hold; ``attempt`` spends the record on its roll either way.
    """
    from .action_text import ASSIST, attempt, live, options
    from .needle import ask, checkpoint_id
    from .history_feed import note

    helping = (ctx.action.parameters or {}).get("escape_option") == "help"
    held = ctx.target if helping else ctx.actor
    if held is None:
        return
    choices = [(k, c) for k, c in options(held) if live(held, c) and (
        c.data.get("help") if helping else bool(c.data.get("bonus")) == (ctx.action.economy == "BONUS_ACTION"))]
    if not choices:
        return
    if len(choices) > 1:
        picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "escape_option", held.entity_id), held if not helping else ctx.actor,
                     "choice:needle.escape_option", [k for k, _c in choices],
                     labels={k: str((c.data or {}).get("label") or (c.data or {}).get("name")) for k, c in choices},
                     prompt=f"{ctx.action.display_name} by {ctx.actor.display_name}: choose which hold on {held.display_name} to try to end.")
        choices = [(k, c) for k, c in choices if k in (picked or [])][:1] or choices[:1]
    key, record = choices[0]
    # One assistance record for both ways Advantage is granted: Help leaves it for the held
    # creature's next check and never rolls for them; a printed "with Advantage" on this try
    # leaves it here so the try below rolls with it (attempt spends it either way).
    helping_advantage = helping and record.data.get("help_mode") == "advantage"
    if helping_advantage:
        label = (f"{held.display_name}: {record.data['name']} — Advantage on the next escape check "
                 f"before the start of {ctx.actor.display_name}’s next turn.")
    elif row.get("advantage"):
        label = f"{held.display_name}: Advantage on this escape check."
    else:
        label = None
    if label is not None:
        ctx.engine._apply_condition(held, ASSIST, ctx.source, ctx.actor.entity_id,
                                    expires_on="START_OF_SOURCE_NEXT_TURN",
                                    data={"escape_record": key, "guards": list(record.data["guards"]), "label": label})
        note(ctx.engine, ctx.source, ctx.actor, label, targets=[held])
        if helping_advantage:
            return
    attempt(ctx, ctx.actor, held, key, record)



CHOICE = "choice:paid_option."


def options(engine: Any, intent: Any, checkpoint: str, reactor_id: str, choice_id: str, context: dict[str, Any]) -> dict[str, Any] | None:
    if not choice_id.startswith(CHOICE) or "payment_options" not in context:
        return None
    return {"option_ids": context["payment_options"], "minimum_selections": 1, "maximum_selections": 1,
            "allow_decline": True, "automatic_use": True}


def run(ctx: Any, row: dict[str, Any]) -> None:
    """``effects`` for one of the prices in ``ways``. ``payer`` "target": that creature is asked; ``ways`` "act": one more of
    something its act has just cost; ``otherwise``: what happens when nothing is paid; ``unable``: when it has nothing to pay with.
    ``if_any``: offered only while this amount is not 0 ("excess")."""
    from .typed_executor import run_effects

    if row.get("if_any") and not ctx.formula(row["if_any"]):
        return
    actor = ctx.target if row.get("payer") == "target" else ctx.actor
    ways = [[{"resource_id": spent, "amount": 1}] for spent in paid_relocation.paid(ctx.engine, actor)] if row.get("ways") == "act" else row.get("ways")
    affordable = {str(index): paid for index, paid in enumerate(ways or ([] if row.get("ways") == "act" else [[]]))
                  if all(actor.resources.get(part["resource_id"], 0) >= int(part["amount"]) for part in paid)}
    if not affordable:
        run_effects(ctx, row.get("unable") or row.get("otherwise") or [])
        return
    talent = str(row.get("talent") or ctx.source)
    limit = row.get("limit")
    flag = f"paid_option_round:{talent}" if limit == "once_per_round" else f"paid_option_turn:{talent}"
    current = ctx.engine.state.actors.get(ctx.engine.state.current_actor_id)
    stamp = ctx.engine.state.round_number if limit == "once_per_round" else (
        f"{ctx.engine.state.round_number}:{current.entity_id}:{current.turns_started}" if current else str(actor.turns_started))
    if limit in ("once_per_turn", "once_per_round") and actor.turn_flags.get(flag) == stamp:
        return
    selected = next(iter(affordable))
    accepted = next((i for i in range(len(ctx.engine.events) - 1, -1, -1)
                     if ctx.engine.events[i].event_type == "INTENT_ACCEPTED"), 0)
    attack = next((e for e in reversed(ctx.engine.events[accepted:]) if e.event_type == "ATTACK_ROLLED"
                   and e.actor_id == actor.entity_id), None)
    action = ctx.engine.action_catalog.get(attack.source_definition_id if attack else ctx.engine.events[accepted].source_definition_id) if ctx.engine.events else None
    triggering = action.display_name if action else next((r.get("name") for r in
        (getattr(ctx.engine, "typed_reaction_rows", {}) or {}).get(actor.entity_id, [])
        if attack and r.get("feature_id") == attack.source_definition_id), ctx.action.display_name)
    intent = ctx.intent or getattr(ctx.engine, "_active_intent", None)
    if intent is not None and hasattr(ctx.engine, "_gate4_reaction_cache"):
        # The checkpoint identifies *what is being paid for*, not how many events the fight has
        # recorded so far. Keying it on ``state.event_sequence`` made the same question carry a
        # different id on the replay that commits than on the pass where the player answered it,
        # so a recorded answer silently stopped matching and the payment fell back to its automatic
        # default -- a decline was charged for. Talent + payer + the creature it affects + the action
        # that triggered it is stable across those replays. The occurrence number then tells two
        # activations of the same talent off the same action apart, because an action definition is
        # not one triggering event: without it a USE answered for the first creature authorized
        # payment for the second, and a DECLINE answered for the first suppressed the second.
        # next_occurrence counts per resolution, which both passes of one action enter at 0.
        from .typed_executor import next_occurrence

        target_id = ctx.target.entity_id if ctx.target else actor.entity_id
        trigger = str(attack.source_definition_id if attack else ctx.source)
        occurrence = next_occurrence(
            ctx.engine, f"paid_option:{talent}:{actor.entity_id}:{target_id}:{trigger}")
        checkpoint = f"PAID_OPTION:{talent}:{actor.entity_id}:{target_id}:{trigger}:{occurrence}"
        decision = ctx.engine._reaction_decision(intent, checkpoint, actor.entity_id,
                                                CHOICE + talent, context={"payment_options": list(affordable), "actor_id": intent.actor_id,
                                                                         "target_id": target_id,
                                                                         "name": row.get("name") or talent, "feature_id": talent,
                                                                         "labels": {key: ", ".join(f"{part['amount']} {part['resource_id'].rsplit('.', 1)[-1].replace('_', ' ')}" for part in parts) or "No cost"
                                                                                     for key, parts in affordable.items()},
                                                                         "prompt": f"{row.get('name') or talent} after {triggering} affects "
                                                                                    f"{ctx.target.display_name if ctx.target else actor.display_name}: choose payment or decline",
                                                                         "payments": affordable})
        if decision is not None:
            if decision.selection == "DECLINE":
                run_effects(ctx, row.get("otherwise") or [])
                return
            selected = decision.option_ids[0]
    way = affordable[selected]
    for part in way:
        ctx.engine._spend_resource(actor, part["resource_id"], int(part["amount"]), str(row.get("talent") or ctx.source))
    if limit in ("once_per_turn", "once_per_round"):
        actor.turn_flags[flag] = stamp
    run_effects(ctx, row.get("effects") or [])


def rolled_burn(ctx: Any, eff: dict[str, Any]) -> None:
    """A start-of-turn burn condition: rolled dice each turn (gate2_engine.rolled_burn), or a flat
    formula amount dealt once at the start of the holder's next turn and then gone (no burn_dice, so
    the turn-end reroll never touches it). The flat form replaces any live instance of the same
    condition from the same source ("only one ... at a time")."""
    if eff.get("dice"):
        gate2_engine.rolled_burn(ctx, eff)
        return
    from .typed_executor import effect_expiry
    from . import stances

    target = ctx.target
    if target is None or not target.active:
        return
    name = f"condition:typed.{stances.slug(eff.get('name') or ctx.action.display_name)}"
    for iid, condition in list(target.conditions.items()):
        if condition.condition_id == name and condition.source_actor_id == ctx.actor.entity_id:
            target.conditions.pop(iid)
            ctx.engine._append_event("CONDITION_REMOVED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(target.entity_id,),
                                     payload={"condition_id": name, "instance_id": iid})
    burn = int(ctx.formula(eff.get("formula") or "pb") or 0)
    kind = str(eff.get("damage_type") or "necrotic").upper()
    ctx.engine._apply_condition(target, name, ctx.source, ctx.actor.entity_id, expires_on=effect_expiry(ctx, eff, target, condition=True),
                                data={"burn": burn, "type": kind,
                                      "label": f"{eff.get('name') or ctx.action.display_name}: {burn} {kind.title()} damage at the start of its next turn"})


def recall_creatures(ctx: Any, row: dict[str, Any]) -> None:
    """The user's own creatures of the group ``of`` fly back beside it."""
    from .roll_modifiers import teleport
    from .summons import _free_square_near, owned_by

    for one in owned_by(ctx.engine, ctx.actor.entity_id, row["of"]):
        square = _free_square_near(ctx.engine, ctx.actor.position, ctx.engine.state.actors)
        if one.active and square is not None:
            teleport(ctx, one, square)


def own_areas(engine: Any, actor: Any, eff: dict[str, Any]) -> list[Any]:
    """The user's own areas that ``area_source`` made or that are called ``area``, their centre no more than ``within_ft`` away."""
    from .gate2_engine import _areas_of
    from .zones import owned

    found = _areas_of(engine, actor, eff["area_source"]) if eff.get("area_source") else owned(engine, actor, eff["area"])
    return [zone for zone in found if engine.grid.distance_ft(actor.position, zone.center) <= eff.get("within_ft", 10 ** 6)]


def swap_places(ctx: Any, eff: dict[str, Any]) -> None:
    """The user changes places with its target, or with its own nearest creature of the "summon" group. ``with``: "ally":
    the target does, with a teammate within ``within_ft`` of it that the user picks; "own ally": with a creature of the user's side
    inside the user's area it stands in, each one once. ``area`` / ``area_source``: with one of the user's own areas (own_areas),
    which then stands where the user stood, or is gone (``ends``). ``from``: "$event": the user is walking
    through its target, which goes to the space the user came from."""
    from .gate2_engine import AREA_QUESTION, _area_label, put_area
    from .save_context import pick
    from .summons import nearest
    from .typed_executor import effect_subjects, land, teleport_refused, teleport_subject

    me = ctx.actor
    if eff.get("area") or eff.get("area_source"):
        mine, here = {zone.zone_id: zone for zone in own_areas(ctx.engine, me, eff)}, me.position
        chosen = pick(ctx.engine, me, AREA_QUESTION + "swap", ctx.action.display_name, list(mine), subject=me, optional=False,
                      labels={key: _area_label(zone, ctx.actor) for key, zone in mine.items()}) if len(mine) > 1 else list(mine)
        teleport_subject(ctx, me, there := mine[chosen[0]].center)
        if me.position != there:
            return
        if eff.get("ends"):
            zones.remove(ctx.engine, mine[chosen[0]], "SPENT")
        else:
            put_area(ctx.engine, mine[chosen[0]], here, ctx.source)
        return
    if eff.get("with") == "second":  # both targets exchange places, neither is helping the other
        me, other = ctx.targets
    elif eff.get("with"):
        from .needle import ask, checkpoint_id
        me = effect_subjects(ctx, eff, harmful=False)[0]
        if eff["with"] == "own ally":
            areas = [zone for zone in zones.typed_zones(ctx.engine) if zone.owner_id == ctx.actor.entity_id and zones._inside(ctx.engine, me, zone)]
            gone = ctx.damage_cache.setdefault("swapped", [])
            beside = {who.entity_id: who for who in ctx.engine.state.actors.values() if who.active and who.team_id == ctx.actor.team_id
                      and who.entity_id not in gone and any(zones._inside(ctx.engine, who, zone) for zone in areas)}
        else:
            beside = {who.entity_id: who for who in ctx.engine.state.actors.values() if who.active and who is not me and who.team_id == me.team_id
                      and ctx.engine._distance_actor_to_actor(who, me) <= eff["within_ft"]}
        other = beside[ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "swap", ctx.source, me.entity_id), ctx.actor, "choice:needle.swap", list(beside),
                           labels={key: who.display_name for key, who in beside.items()}, name=ctx.action.display_name,
                           prompt=f"Who changes places with {me.display_name}?", required=True)[0]] if beside else None
        if other and eff["with"] == "own ally":
            gone.append(other.entity_id)
    else:
        other = nearest(ctx.engine, me, eff["summon"], me, eff.get("within_ft")) if eff.get("summon") \
        else next((who for who in effect_subjects(ctx, eff, harmful=False) if who is not me), None)
    if other is None:
        return
    there, here = other.position, type(me.position).model_validate(eff["from"]) if eff.get("from") else me.position
    if not teleport_refused(ctx, other, here, past=(me.entity_id,)) and (me.position == there or not teleport_refused(ctx, me, there, past=(other.entity_id,))):
        if me.position != there:
            land(ctx, me, there)
        land(ctx, other, here)


def catch_hold(ctx: Any, row: dict[str, Any]) -> None:
    """"You catch the surface and stop falling": the user holds on as one climbing does."""
    ctx.actor.climbing = True
    ctx.rider(f"{ctx.actor.display_name} catches the surface.")


def raise_maximum_hp(ctx: Any, row: dict[str, Any]) -> None:
    """The creature's Hit Point maximum and its Hit Points rise by that much, for good."""
    for creature in ctx.targets or [ctx.target or ctx.actor]:
        amount = ctx.formula(row["formula"]) * int(row.get("times") or 1)
        creature.maximum_hp += amount
        creature.current_hp += amount
        ctx.engine._append_event("PASSIVE_TRIGGERED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(creature.entity_id,), payload={
            "maximum_hp": creature.maximum_hp, "log": f"{creature.display_name}'s Hit Point maximum rises by {amount} to {creature.maximum_hp}."})


def on_summon(ctx: Any, eff: dict[str, Any]) -> None:
    """Runs the effects on the user's own nearest creature of the "summon" group ("your vessel absorbs PB damage"), or on "all"
    of them, or on the one it picks ("choose": the question; it may pick none); ``ends``: that creature leaves the map ("defeated": at 0 HP).
    ``act``: aim this special action at a foe immediately, for free, without a command.
    ``in_command`` uses present creatures within command reach (range.command and state "with command <group>");
    ``required`` disallows declining and ``for_target`` affects the original target with hp_of_<group> read from the pick.
    ``change_form`` ("Repaint"): another of its family in its place at the same Hit Points and for the time left.
    ``together`` (3): add the surviving creatures to the paired origins; its effects reach that many overlaps or more.
    ``turn_from``: before saves each target may take one damage component as a type kept by one of its covering origins."""
    from . import zones
    from .save_context import pick
    from .state_events import record_zone_update
    from .summons import dismiss, in_command, nearest, owned_by, summon
    from .typed_executor import run_effects

    one = nearest(ctx.engine, ctx.actor, eff["summon"], ctx.actor, eff.get("within_ft"))
    every = {}
    if eff.get("all") or eff.get("choose"):
        pool = in_command(ctx.engine, ctx.actor, eff["summon"]) if eff.get("in_command") else owned_by(ctx.engine, ctx.actor.entity_id, eff["summon"])
        every = {row.entity_id: row for row in pool if row.active}
    if eff.get("change_form") and one:
        forms = {row.summon["group"]: row for row in owned_by(ctx.engine, ctx.actor.entity_id, eff["summon"]) if not row.active}
        for group in pick(ctx.engine, ctx.actor, "choice:summon", eff["change_form"], list(forms), subject=one,
                          labels={key: row.display_name for key, row in forms.items()}):
            for zone in zones.typed_zones(ctx.engine):
                if zone.trigger_profile.get("anchor_id") == one.entity_id:  # what stands around it stays around the new form
                    zone.trigger_profile["anchor_id"] = forms[group].entity_id
                    record_zone_update(ctx.engine, zone)
            if summon(ctx.engine, ctx.actor, group, ctx.source, beside=(one.position, 0), held_by=one.summon["source"]):
                forms[group].current_hp = one.current_hp
                forms[group].summon.update({key: one.summon[key] for key in ("expires_on", "duration_text", "commanded")})
        return
    if eff.get("together"):
        from .event_filters import in_flight

        flight = in_flight(ctx.engine)
        aim = flight.intent.destination if flight.typed["area"]["shape"] in ("cone", "line") else None
        covering = flight.typed["covering"]
        pair = action_geometry.record_for(ctx.engine, ctx.actor)
        for key, body in every.items():
            if key not in (pair["id"], pair["second"]["id"]):
                for other in borrowed_abilities._caught(ctx.engine, ctx.actor, flight.action,
                        {**borrowed_abilities._start(body.position), "id": key}, body, aim):
                    covering.setdefault(other.entity_id, []).append(key)
        flight.targets[:] = [ctx.engine.state.actors[key] for key in covering]
        flight.typed["overlap"] = [key for key in covering if len(covering[key]) > 1]
        if pool := eff.get("turn_from"):
            kinds = {key: held[0] for key, body in every.items() if (held := kept_kinds.kept(ctx.engine, body, pool))}
            for victim in flight.targets:
                labels = {key: f"{every[key].display_name} at {every[key].position.x},{every[key].position.y}: {kinds[key].title()}"
                          for key in covering[victim.entity_id] if key in kinds}
                if labels and (chosen := pick(ctx.engine, ctx.actor, "origin", ctx.action.display_name, list(labels), labels=labels,
                                               subject=victim, trigger=f"Choose the damage origin for {victim.display_name}")):
                    flight.typed.setdefault("turned_by_target", {})[victim.entity_id] = kinds[chosen[0]]
        every = {key: ctx.engine.state.actors[key] for key in covering if len(covering[key]) >= eff["together"]}
    if eff.get("choose") and every:
        every = {key: every[key] for key in pick(
            ctx.engine, ctx.actor, "choice:summon", ctx.action.display_name, list(every), subject=ctx.actor, preferred=[one.entity_id] if one and one.entity_id in every else [], optional=not eff.get("required"),
            labels={key: f"{row.display_name} at {row.position.x},{row.position.y}" for key, row in every.items()}, trigger=eff["choose"])}
    for creature in every.values() if eff.get("all") or eff.get("choose") else [one] if one else []:
        if eff.get("for_target"):
            run_effects(replace(ctx, damage_cache={**ctx.damage_cache, "hp_of_" + eff["summon"]: creature.current_hp}), eff["for_target"])
        run_effects(ctx.on_hit_context(creature), eff.get("effects") or [])
        if eff.get("act"):
            from .borrowed_abilities import _start, go_off

            action = next(ctx.engine.action_catalog[key] for key in creature.action_ids if key.endswith("." + eff["act"]))
            foes = sorted((foe for foe in ctx.engine.state.actors.values() if foe.active and opposed(foe, creature)),
                          key=lambda foe: ctx.engine._distance_actor_to_actor(creature, foe))
            for key in pick(ctx.engine, ctx.actor, "choice:technique_at", action.display_name, [foe.entity_id for foe in foes],
                            subject=creature, optional=False, labels={foe.entity_id: foe.display_name for foe in foes}):
                foe = ctx.engine.state.actors[key]
                go_off(ctx.on_hit_context(foe, actor=creature), action, _start(creature.position), [foe], foe.position)
        if eff.get("ends") == "defeated":
            ctx.engine._defeat(creature, ctx.source)
        elif eff.get("ends"):
            dismiss(ctx.engine, creature, "SPENT")


def serve_as(ctx: Any, eff: dict[str, Any]) -> None:
    """One of the user's own areas ("area_source"), or an area of 5 feet that rides the target (a creature of the user's), serves
    as the area of another ability of its ("as"): it is moved, struck from and guarded with as that one, under its name ("name") too."""
    from . import zones
    from .gate2_engine import AREA_QUESTION, _area_label, _areas_of
    from .save_context import pick

    engine, actor = ctx.engine, ctx.actor
    role = {"serves_as": eff["as"], "profile": {"counts_as": [eff["name"].lower()]}}
    if not eff.get("area_source"):
        zones._create(ctx, {"name": eff["name"], "shape": "cube", "size_ft": 5, "anchor_id": ctx.target.entity_id, "triggers": [],
                            "duration": {"kind": "until_removed"}, **role}, ctx.target.position)
        return
    mine = {zone.zone_id: zone for zone in _areas_of(engine, actor, eff["area_source"])}
    chosen = pick(engine, actor, AREA_QUESTION + "serve_as", ctx.action.display_name, list(mine), subject=actor,
                  labels={key: _area_label(zone, ctx.actor) for key, zone in mine.items()}, preferred=list(mine)[:1],
                  trigger=f"{ctx.action.display_name}: which one serves as your {eff['name']}")
    zones.reshape(engine, mine[chosen[0]], profile=role)


def each_area(ctx: Any, eff: dict[str, Any]) -> None:
    """The effects once from each of the user's own areas of this name ("each Shield protects one creature within 5 feet");
    "here": only from the one that just struck. "count": at most this many areas (e.g. 3).
    "choose": pick up to count in range; "centre_object": give each a breakable center (e.g. a tree).
    "sequence_ft": choose from these and your space in order, up to e.g. 30 feet apart; "uses_up" spends each area used."""
    from . import zones
    from .action_geometry import _area_origin, activate, here, record_for
    from .gate2_engine import AREA_QUESTION, _area_label
    from .save_context import pick
    from .typed_executor import run_effects

    areas = here(ctx.engine, ctx.actor) if eff["area"] == "here" else own_areas(ctx.engine, ctx.actor, eff)
    if eff.get("choose"):
        labels = {area.zone_id: _area_label(area, ctx.actor) for area in areas}
        chosen = pick(ctx.engine, ctx.actor, AREA_QUESTION + eff["area"], ctx.action.display_name, list(labels), subject=ctx.actor,
                      labels=labels, maximum=eff["count"], preferred=list(labels)[:eff["count"]])
        areas = [ctx.engine.state.zones[key] for key in chosen]
    if gap := eff.get("sequence_ft"):
        first = record_for(ctx.engine, ctx.actor)
        key = first["id"] if first else ctx.actor.entity_id
        left = {zone.zone_id: zone.center for zone in areas}
        left[ctx.actor.entity_id] = ctx.actor.position
    available = len(left) if gap else len(areas)
    for index in range(min(eff.get("count", available), available)):
        if gap:
            if index:
                near = [k for k, cell in left.items() if ctx.engine.grid.distance_ft(previous, cell) <= gap]
                labels = {k: ctx.actor.display_name if k == ctx.actor.entity_id else _area_label(ctx.engine.state.zones[k], ctx.actor) for k in near}
                choice = pick(ctx.engine, ctx.actor, AREA_QUESTION + f"sequence:{index}", ctx.action.display_name, near,
                              subject=ctx.actor, preferred=near[:1], labels=labels)
                if not choice:
                    break
                key = choice[0]
            previous = left.pop(key)
            origin = None if key == ctx.actor.entity_id and previous == ctx.actor.position else {
                "id": key, "position": previous.model_dump(), "fixed": 1}
        else:
            if obj := eff.get("centre_object"):
                zones.reshape(ctx.engine, areas[index], profile={"centre_object": obj})
            origin = _area_origin(areas[index], None)
            if areas[index].trigger_profile.get("centre_object"):
                origin["fixed"] = 1
        with activate(ctx.engine, ctx.actor, ctx.source, origin, action=ctx.action):
            run_effects(ctx, eff["effects"])
        if eff.get("uses_up") and origin and origin["id"] != ctx.actor.entity_id:
            zones.remove(ctx.engine, ctx.engine.state.zones[origin["id"]], "USED")


def sever_calls(ctx: Any, eff: dict[str, Any]) -> None:
    """What the target called here leaves the map and the areas it carries with it end; ``of: "target"``: the target itself goes,
    if somebody called it (``check``: as in end_effect, against its caller's DC). ``mount``: a rider is thrown from its mount as well."""
    from . import mounts, zones
    from .effect_endings import _check
    from .summons import dismiss

    for holder in ctx.targets or [ctx.target]:
        if eff.get("mount") and (mount := mounts.mount_of(ctx.engine, holder)) is not None:
            mounts.dismount(ctx.engine, holder, mount, fall=True)
        if eff.get("of") == "target":
            called = [holder] if holder.summon else []
        else:
            called = [row for row in ctx.engine.state.actors.values() if row.active and (row.summon or {}).get("owner") == holder.entity_id]
            for zone in zones.typed_zones(ctx.engine):
                if zone.owner_id == holder.entity_id and zone.trigger_profile.get("follows_owner"):
                    zones.remove(ctx.engine, zone, "SEVERED")
        for creature in called:
            tether = SimpleNamespace(source_definition_id=creature.summon["source"], source_actor_id=creature.summon["owner"])
            if not eff.get("check") or _check(ctx, creature, tether, eff["check"]) >= 0:
                dismiss(ctx.engine, creature, "SEVERED", log=f"{ctx.actor.display_name} cuts {creature.display_name}'s tether; it leaves the map.")


def reaction_fails(ctx: Any, row: dict[str, Any]) -> None:
    """The Reaction being answered is spent and does nothing (typed_reactions.publish_reaction_used)."""
    ctx.engine._typed_answered_reaction["failed"] = True


def origin_choice(ctx: Any, row: dict[str, Any]) -> None:
    """Read by action_geometry.origins when the menu is built. An area that strikes ("moves_ft") goes to its target now;
    a mark that is spent on it ("uses_up": a Blossom that blooms) is gone."""
    from .action_geometry import travel, use_up

    if row.get("uses_up"):
        use_up(ctx.engine, ctx.actor, ctx.source, row["mark"])

    if ctx.target is not None:
        travel(ctx.engine, ctx.actor, ctx.target, ctx.source)


def maximize(ctx: Any, row: dict[str, Any]) -> None:
    """The dice this ability just rolled for damage count as their highest: what they fell short of is dealt too."""
    from .typed_executor import _deal

    roll = next(event.payload for event in reversed(ctx.engine.events) if event.event_type == "DAMAGE_ROLLED"
                and event.actor_id == ctx.actor.entity_id and event.source_definition_id == ctx.damage_source)
    short = len(roll["dice"]) * int(re.search(r"d(\d+)", roll["expression"])[1]) - sum(roll["dice"])
    if short:
        _deal(ctx, ctx.target, short, row["damage_types"][0].upper())


def on_doer(ctx: Any, row: dict[str, Any]) -> None:
    """What an answer to an event does to whoever did it, beside what it does to the creature it happened to ("move that ally 5 feet")."""
    from .typed_executor import run_effects

    run_effects(ctx.on_hit_context(ctx.engine.state.actors[ctx.engine._event_doer]), row["effects"])


def gain_initiative(ctx: Any, row: dict[str, Any]) -> None:
    """``formula`` added to a creature's Initiative once it is rolled, or with ``advantage`` a second d20 and the higher kept:
    it now acts before everyone it beats who has not acted yet."""
    for subject in typed_executor.effect_subjects(ctx, row, harmful=False):
        _gain_initiative(ctx, row, subject)


def _gain_initiative(ctx: Any, row: dict[str, Any], subject: Any) -> None:
    engine, state = ctx.engine, ctx.engine.state
    rolled = {event.actor_id: event.payload for event in engine.events if event.event_type == "INITIATIVE_ROLLED"}
    mine, order = subject.entity_id, state.initiative_order
    total, place = rolled[mine]["total"], order.index(mine)
    if row.get("advantage"):
        second = engine.roller.d20(modifier=rolled[mine]["modifier"], actor_id=mine, reason="INITIATIVE_ADVANTAGE")
        engine._record_roll(second)
        total = max(total, second.total)
    else:
        total += ctx.formula(row["formula"])
    first = state.current_slot_index + bool(state.actors[state.current_actor_id].turns_started)
    ahead = next((index for index in range(first, place) if rolled.get(order[index], {}).get("total", total) < total), place)
    order.insert(ahead, order.pop(place))
    if not ahead:
        state.current_actor_id = mine
    engine._append_event("PASSIVE_TRIGGERED", ctx.source, actor_id=mine, payload={"log": f"{subject.display_name}'s Initiative is {total}."})


def initiative_last(ctx: Any, row: dict[str, Any]) -> None:
    """The creature moves to last in the Initiative order; one that already had its turn this round does not get a second."""
    state, who = ctx.engine.state, ctx.target.entity_id
    order = state.initiative_order
    place = order.index(who)
    order.append(order.pop(place))
    if place < state.current_slot_index:
        state.current_slot_index -= 1
        ctx.target.turn_flags["turn_taken"] = state.round_number
    ctx.engine._append_event("PASSIVE_TRIGGERED", ctx.source, actor_id=who, payload={"log": f"{ctx.target.display_name} moves to last in the Initiative order."})


def leaves_fight(ctx: Any, row: dict[str, Any]) -> None:
    """The creatures the row applies to are gone for the rest of the fight."""
    from .typed_executor import effect_subjects

    for who in effect_subjects(ctx, row, harmful=False):
        ctx.engine._append_event("PASSIVE_TRIGGERED", ctx.source, actor_id=who.entity_id, payload={"log": f"{who.display_name} leaves."})
        hp = who.current_hp
        ctx.engine._defeat(who, ctx.source, final=True)
        who.current_hp = hp  # it left, it was not cut down
    ctx.engine._check_victory()


def free_interaction(ctx: Any, row: dict[str, Any]) -> None:
    """One more object interaction this turn."""
    from .object_interaction import FLAG

    ctx.actor.turn_flags.pop(FLAG, None)


def use_now(ctx: Any, row: dict[str, Any]) -> None:
    """One of the user's own abilities ("of": the ability, or one of its buttons) uses itself, with no action: its cost and its use are paid as ever, or
    neither ("free"). Of several buttons it is the first its user could press now. ``leave_state`` keeps the starting square only if the user moves."""
    from .event_filters import needs_met
    from .typed_executor import run_effects

    engine, actor = ctx.engine, ctx.actor
    buttons = {key: engine.action_catalog[key] for key in actor.action_ids}
    action = next((action for key, action in buttons.items() if row["of"] in (key, ((action.parameters or {}).get("typed") or {}).get("source"))
                   and needs_met(engine, actor, None, action) is not False), None)
    if action is None:
        return
    costs = () if row.get("free") else action.costs
    if not engine._can_pay(actor, costs, source_id=action.source_definition_id):
        return
    for resource, amount in costs:
        engine._spend_resource(actor, resource, amount, action.source_definition_id)
    start = actor.position
    run_effects(replace(ctx, action=action, typed=action.parameters["typed"]), action.parameters["typed"]["effects"])
    if row.get("leave_state") and actor.position != start:
        run_effects(ctx, [{"type": "state", "applies_to": "self", **row["leave_state"], "keep_place": start.model_dump(mode="json")}])


def _halved(node: Any) -> Any:
    """The same rows with half the damage dice, rounded down, at least one."""
    if isinstance(node, list):
        return [_halved(part) for part in node]
    if not isinstance(node, dict):
        return node
    out = {key: _halved(value) for key, value in node.items()}
    if node.get("type") in ("damage", "extra_damage") and node.get("dice"):
        out["dice"] = {**node["dice"], "count": max(1, int(node["dice"]["count"]) // 2)}
        if node.get("dice_by_cl"):
            out["dice_by_cl"] = [[low, high, max(1, count // 2), sides] for low, high, count, sides in node["dice_by_cl"]]
    return out


def delivered(ctx: Any, row: dict[str, Any]) -> None:
    """The last row of a technique carried by an attack ("conducts"): it has been delivered. Later hits of the turn may carry it again."""
    from .event_filters import arms_used
    from .typed_reactions import on_event

    ctx.actor.turn_flags["delivered"] = ctx.action.source_definition_id
    ctx.actor.turn_flags["delivered_with"] = next(iter(arms_used(ctx.engine, ctx.actor, upto=row.get("through") or ctx.action.source_definition_id)), None)
    on_event(ctx.engine, {"kind": "delivered", "actor": ctx.actor, "subject": ctx.target, "source_id": ctx.action.source_definition_id})


def _again(actor: Any, row: dict[str, Any]) -> bool:
    return bool(row.get("again") or row.get("or_again") and actor.turn_flags.get("delivered"))


def _price(row: dict[str, Any], action: Any) -> list[Any]:
    """What this row takes for the technique: nothing more ("again"), or its own cost once more, at least ``own_cost`` Qi."""
    if not row.get("own_cost"):
        return []
    return [(resource, max(amount, row["own_cost"])) for resource, amount in action.costs] or [("resource:core.qi", row["own_cost"])]


def deliverable(engine: Any, actor: Any, row: dict[str, Any]) -> list[Any]:
    """The techniques a "deliver" row can send through this hit: the one delivered earlier this turn ("again"), or any of the user's
    that a weapon of these families ("by") carries and that it can pay for now."""
    if _again(actor, row):
        earlier = engine.action_catalog[actor.turn_flags["delivered"]] if actor.turn_flags.get("delivered") else None
        return [earlier] if earlier and engine._can_pay(actor, _price(row, earlier), source_id=earlier.source_definition_id) else []
    return [action for key in actor.action_ids if (action := engine.action_catalog[key]).parameters.get("typed", {}).get("carried_by") in row["by"]
            and not actor.turn_flags.get(action.parameters.get("blocked_by_turn_flag"))
            and engine._can_pay(actor, action.costs, source_id=action.source_definition_id)]


def deliver(ctx: Any, row: dict[str, Any]) -> None:
    """A hit carries a technique ("conducts"): one of the user's own at its usual cost, or ("again") the one delivered earlier this turn,
    whose further price stands beside this row, or is the technique's cost again, at least "own_cost" Qi. "or_again": that one if there is
    one, else a new one. "whole": the technique itself, its own attack roll included, reaches a creature
    no weapon has struck; "half_dice": with half its damage dice."""
    from .needle import CHOICE, ask, checkpoint_id
    from .typed_executor import run_effects

    engine, actor, ways = ctx.engine, ctx.actor, {action.source_definition_id: action for action in deliverable(ctx.engine, ctx.actor, row)}
    again = _again(actor, row)
    if again:
        for action in ways.values():
            for resource, amount in _price(row, action):
                engine._spend_resource(actor, resource, amount, action.source_definition_id)
    elif ways:
        picked = ask(engine, ctx.intent, checkpoint_id(engine, "deliver", ctx.source, actor.entity_id), actor, CHOICE + "deliver", list(ways),
                     labels={key: action.variant.base_label for key, action in ways.items()}, minimum=0, maximum=1, allow_decline=True, target_id=ctx.target.entity_id,
                     name=ctx.action.display_name, prompt=f"{ctx.action.display_name}: choose a technique this hit on {ctx.target.display_name} delivers, at its usual cost.")
        ways = {key: ways[key] for key in picked}
        for action in ways.values():
            for resource, amount in action.costs:
                engine._spend_resource(actor, resource, amount, action.source_definition_id)
            if action.parameters.get("blocked_by_turn_flag"):
                actor.turn_flags[action.parameters["blocked_by_turn_flag"]] = True
    for action in ways.values():
        typed = action.parameters["typed"]
        rows = next(effect for effect in typed["effects"] if effect["type"] == "attack")["on_hit"][-typed["carries"] - 1:-1]
        if row.get("whole"):
            action = engine.action_catalog[action.variant.base_key]
            typed = action.parameters["typed"]
            rows = [{**effect, "continues_hit": True} if effect.get("type") == "attack" else effect for effect in typed["effects"]]
        inner = replace(ctx, action=action, typed=typed)
        run_effects(inner, _halved(rows) if row.get("half_dice") else rows)
        if not again:
            delivered(inner, {"through": ctx.source})


# ---- shared owned-zone helpers ----
# Shared area mechanics for owned zones: zone_made_now (the area a use just made), republish (re-publish a changed area
# so a saved fight replays it as the same area), _recenter, movable (areas a character may move), the ``move_zone`` effect
# and the ``skill_check`` effect. All of it reads typed rows (zone_name, max_ft, choose_zone, ability, skill, dc,
# on_fail); no ability id is named here.


def republish(engine: Any, zone: Any, source: str) -> None:
    """A changed area is published again (a saved fight replays it as the same area)."""
    from . import zones

    engine._append_event("ZONE_CREATED", zone.source_definition_id, actor_id=zone.owner_id, payload={"zone": zone.model_dump(mode="json")})
    object_interaction.carried(engine, zone)
    spatial_absence.ride_inside(engine, zone)
    zones.sync_inside(engine, source)


def _recenter(engine: Any, zone: Any, center: Any) -> None:
    from . import zones

    zone.center = center
    zone.affected_cells = zones._cells(engine, center, {"size_ft": zones.spec_size_ft(zone.trigger_profile), "shape": zone.trigger_profile.get("shape"),
                                                        "spreads": zone.trigger_profile.get("spreads"),
                                                        # A run of connected cubes keeps the shape it was made with when the
                                                        # area is moved: the direction is the one stored on the area, not
                                                        # one re-decided from wherever its owner now stands.
                                                        **({"blocks": int(zone.trigger_profile["blocks"]),
                                                            "blocks_along": zone.trigger_profile.get("blocks_along")}
                                                           if int(zone.trigger_profile.get("blocks") or 1) > 1 else {})})  # not through walls (docket)


def movable(engine: Any, actor: Any, name: str = "Darkness") -> list[Any]:
    from . import zones

    return [zone for zone in zones.typed_zones(engine)
            if zone.owner_id == actor.entity_id and (zone.trigger_profile.get("name") or "") == name and not zone.trigger_profile.get("wall")
            and not zone.trigger_profile.get("anchor_id") and (zone.duration_rounds is not None or zone.concentration_link)]


from . import routes


def alter_zone(ctx, row):
    """Contest a live placement; keep its owner, anchor, timers and trigger receipts."""
    from . import zones
    from .needle import ask, cell_id, checkpoint_id
    from .source_expressions import cultivation_check_detail

    engine, actor = ctx.engine, ctx.actor
    eligible = {z.zone_id: z for z in zones.typed_zones(engine) if z.duration_rounds and z.owner_id in engine.state.actors
                and z.trigger_profile.get("shape") in ("sphere", "square") and not any(z.trigger_profile.get(k)
                    for k in ("wall", "domain", "anchor_id", "follows_owner", "path", "seal", "map"))
                and engine._distance_actor_to_cell(actor, z.center) <= 60}
    if not eligible:
        ctx.rider("No movable area in reach.")
        return
    chosen = ask(engine, ctx.intent, checkpoint_id(engine, "area", ctx.source), actor, "choice:needle.area", list(eligible),
                 labels={key: f"{z.trigger_profile['name']} ({z.center.x},{z.center.y})" for key, z in eligible.items()},
                 prompt="Which area?", name=ctx.action.display_name)
    if not chosen:
        return
    zone = eligible[chosen[0]]
    center, profile = zone.center, zone.trigger_profile
    if feet := row.get("move_ft"):
        cells = {cell_id(p): p for p in engine.grid.cells_in_radius(center, feet // engine.grid.square_size_ft)
                 if p != center and (p.x, p.y) not in engine.grid.blocked and engine.grid.in_bounds((p.x, p.y))}
        picked = ask(engine, ctx.intent, checkpoint_id(engine, "move_area", zone.zone_id), actor, "choice:needle.move_area", list(cells),
                     labels={key: f"{p.x},{p.y}" for key, p in cells.items()}, prompt="Where does it move?", name=ctx.action.display_name)
        if not picked:
            return
        center = cells[picked[0]]
    from .area_safety import save_dc
    dc = save_dc(engine, zone)
    roll, success = cultivation_check_detail(engine, actor, ctx.numbers, dc, ctx.source, row["check"])
    if roll.total <= dc - 5:
        zones.remove(engine, zone, "DESTABILIZED")
    elif success:
        if roll.total < dc + 5:
            if zone.duration_rounds <= engine.state.round_number - zone.created_round + 1:
                zones.remove(engine, zone, "DURATION_ENDED")
                return
            zone.duration_rounds -= 1
        if row.get("reshape"):
            zone.trigger_profile = {**profile, "shape": "sphere" if profile["shape"] == "square" else "square"}
        _recenter(engine, zone, center)
        republish(engine, zone, ctx.source)


def move_zone(ctx: Any, eff: dict[str, Any]) -> None:
    engine = ctx.engine
    aim = getattr(ctx.intent, "destination", None)
    name = str(eff.get("zone_name") or "Darkness")
    rows = movable(engine, ctx.actor, name)
    if aim is None or not rows:
        ctx.rider(f"No {name} of yours to move.")
        return
    zone = min(rows, key=lambda row: (engine.grid.distance_ft(row.center, aim), row.zone_id))
    if eff.get("choose_zone"):
        from .gate2_engine import _area_label
        from .needle import CHOICE, ask, checkpoint_id

        eligible = sorted((row for row in rows if engine.grid.distance_ft(row.center, aim) <= int(eff.get("max_ft") or 30)),
                          key=lambda row: row.zone_id)
        selected = ask(engine, ctx.intent, checkpoint_id(engine, "ROLLING_BLACKOUT_AREA", ctx.actor.entity_id),
            ctx.actor, CHOICE + "rolling_blackout_area", [row.zone_id for row in eligible],
            labels={row.zone_id: _area_label(row, ctx.actor) for row in eligible},
            preferred=[zone.zone_id], prompt=f"Rolling Blackout: {ctx.actor.display_name} moves Darkness; choose the area to move up to 30 feet")
        if not selected:
            return
        zone = engine.state.zones[selected[0]]
    if engine.grid.distance_ft(zone.center, aim) > int(eff.get("max_ft") or 30):
        ctx.rider(f"{name} moves at most {int(eff.get('max_ft') or 30)} feet.")
        return
    ctx.actor.turn_flags[f"moved_zone:{name}"] = True  # Smoke Veil: once during each turn
    _recenter(engine, zone, aim)
    republish(engine, zone, ctx.source)


def free_feet(ctx: Any, eff: dict[str, Any]) -> None:
    """How much of this turn's movement provokes no Opportunity Attacks (``quiet``), ignores difficult terrain (``smooth``), or is
    what this costs its user (``spend``)."""
    from .movement_steps import spend

    if eff.get("spend"):
        spend(ctx.engine, ctx.actor, eff["spend"])
    flags = (ctx.target or ctx.actor).turn_flags
    for key, flag in (("quiet", "oa_free_ft"), ("smooth", "ignore_difficult_ft")):
        if eff.get(key):
            flags[flag] = int(flags.get(flag) or 0) + eff[key]


def anchor_area(ctx: Any, eff: dict[str, Any]) -> None:
    """One of the user's own areas of this name now rides with the user. ``release``: every area that rides with the target stays
    where it is from now on instead, and so do the user's own areas made with the abilities ``of``. ``on_target``: it rides with the target. ``or_source`` + ``within_ft``: the user picks the center, itself or one of its areas of
    that ability in reach (its Domain Armament)."""
    from . import zones
    from .gate2_engine import _area_label
    from .needle import CHOICE, ask, checkpoint_id

    engine, actor = ctx.engine, ctx.actor
    if eff.get("or_source"):
        from .gate2_engine import _areas_of

        zone = zones.owned(engine, actor, eff["area"])[0]
        seats = {f"zone:{one.zone_id}": one for one in _areas_of(engine, actor, eff["or_source"])
                 if engine.grid.distance_ft(actor.position, one.center) <= int(eff["within_ft"])}
        now = zone.trigger_profile.get("anchor_id") or actor.entity_id
        picked = ask(engine, ctx.intent, checkpoint_id(engine, "anchor_area", actor.entity_id), actor, CHOICE + "anchor_area", [actor.entity_id, *seats],
                     labels={actor.entity_id: "Yourself", **{key: str(one.trigger_profile.get("name")) for key, one in seats.items()}},
                     prompt=f"{ctx.action.display_name}: choose the center of {eff['area']}") if seats else [actor.entity_id]
        if picked and picked[0] != now:
            seat = seats.get(picked[0])
            zones.reshape(engine, zone, profile={"anchor_id": picked[0] if seat else None, "follows_owner": seat is None})
            _recenter(engine, zone, seat.center if seat else actor.position)
            republish(engine, zone, ctx.source)
        return
    if eff.get("release"):
        from .source_expressions import mechanic_at

        for zone in zones.typed_zones(engine):
            if zone.owner_id == actor.entity_id and mechanic_at(engine, zone.source_definition_id) in eff.get("of", ()):
                zones.reshape(engine, zone, profile={"follows_owner": False})
                republish(engine, zone, ctx.source)
            if zone.trigger_profile.get("anchor_id") == ctx.target.entity_id:
                zone.trigger_profile.pop("anchor_id")
                republish(engine, zone, ctx.source)
        return
    bearer = ctx.target if eff.get("on_target") else actor
    named = [eff["area"]] if isinstance(eff["area"], str) else eff["area"]
    rows = {zone.zone_id: zone for name in named for zone in zones.owned(engine, actor, name) if zone.trigger_profile.get("anchor_id") != bearer.entity_id}
    picked = ask(engine, ctx.intent, checkpoint_id(engine, "anchor_area", actor.entity_id), actor, CHOICE + "anchor_area", sorted(rows),
                 labels={key: _area_label(zone, actor) for key, zone in rows.items()},
                 prompt=f"{ctx.action.display_name}: choose the area that moves with you") if len(rows) > 1 else list(rows)
    if not picked:
        ctx.rider(f"No {eff['area']} of yours to carry.")
        return
    zone = rows[picked[0]]
    zone.trigger_profile["anchor_id"] = bearer.entity_id
    _recenter(engine, zone, bearer.position)
    republish(engine, zone, ctx.source)


def _spaces(ctx: Any, eff: dict[str, Any]) -> list[Any]:
    """The user's own small areas of this name (its Lattice Spaces, never the Domain that counts as them)."""
    from . import zones

    return [zone for zone in zones.owned(ctx.engine, ctx.actor, eff["area"]) if int(zone.trigger_profile.get("size_ft") or 5) <= 5]


def end_space(ctx: Any, eff: dict[str, Any]) -> None:
    """The user's own area of this name nearest to the target, in or beside its space, ends. Rule ``spaces_linger`` on the
    user: once per turn it lasts until the end of the user's next turn instead, unless it would end before."""
    from . import zones
    from .effect_eligibility import once_gate
    from .typed_executor import condition_rules

    from .event_filters import touches

    who = ctx.target or ctx.actor
    near = [zone for zone in _spaces(ctx, eff) if touches(ctx.engine, who, [zone])]
    if not near:
        return
    ended, now = min(near, key=lambda zone: ctx.engine.grid.distance_ft(zone.center, who.position)), ctx.engine.state.round_number
    if any(rule.get("spaces_linger") for rule in condition_rules(ctx.actor)) \
            and (ended.duration_rounds is None or ended.created_round + ended.duration_rounds > now + 1) \
            and not once_gate(ctx.engine, ctx.actor, "spaces_linger", "turn"):
        once_gate(ctx.engine, ctx.actor, "spaces_linger", "turn", spend=True)
        ended.duration_rounds = max(1, now + 1 - ended.created_round)
    else:
        zones.remove(ctx.engine, ended, "SHATTERED")


def slide_spaces(ctx: Any, eff: dict[str, Any]) -> None:
    """The user's own small areas of this name in range all slide the way that takes the nearest one to the aimed square;
    ``effects`` meet each foe one slides onto."""
    from dataclasses import replace
    from . import zones
    from .typed_executor import run_effects

    engine, aim, met = ctx.engine, getattr(ctx.intent, "destination", None), {}
    mine = [zone for zone in _spaces(ctx, eff) if engine.grid.distance_ft(ctx.actor.position, zone.center) <= int(ctx.action.range_ft or 0)]
    if aim is None or not mine:
        return
    first = min(mine, key=lambda zone: engine.grid.distance_ft(zone.center, aim)).center
    way = [(there > here) - (there < here) for here, there in ((first.x, aim.x), (first.y, aim.y))]
    for zone in mine:
        before, cell = set(zone.affected_cells), zone.center
        for _ in range(int(eff["distance_ft"]) // engine.grid.square_size_ft):
            nxt = cell.model_copy(update={"x": cell.x + way[0], "y": cell.y + way[1]})
            if not engine.grid.in_bounds((nxt.x, nxt.y)):
                break
            cell = nxt
        zone.center = cell
        zone.affected_cells = zones._cells(engine, cell, zone.trigger_profile)
        republish(engine, zone, ctx.source)
        for other in engine.state.actors.values():
            if other.active and opposed(other, ctx.actor) and (set(engine._actor_cells(other)) & {(c.x, c.y) for c in set(zone.affected_cells) - before}):
                met.setdefault(other.entity_id, other)
    for other in met.values():
        run_effects(replace(ctx, targets=[other], target=other), eff.get("effects") or [])


def skill_check(ctx: Any, eff: dict[str, Any]) -> None:
    """The creature's ability check with a skill against the area maker's Cultivation Save DC (Shadow Slick: "a Dexterity
    (Acrobatics) check"), or its Cultivation Check (``kind`` "cultivation"); ``on_fail`` or ``on_success`` runs on it, and
    in its place the first of ``success_by`` it reaches ({"margin", "effects"}); ``modes``: Advantage or Disadvantage,
    ``modes_in``: only while the creature is in that state ({"ADVANTAGE": "puzzle_insight"}). Every actual
    check publishes its ability/skill in the native d20 scope, even without a
    tool, so finalized next-check riders can consume the roll they modify."""
    from dataclasses import replace
    from .check_context import metadata_document
    ctx = replace(ctx, check_metadata=metadata_document(eff.get("metadata")))
    creature = ctx.actor if eff.get('applies_to') == 'self' else ctx.target
    if creature is None or not creature.active:
        return
    from .ability_checks import modifier, printed_modifier, skill
    from .event_filters import _in_state

    ability = str(eff.get("ability") or "DEX").upper()[:3]
    from .ability_checks import ability_modifier

    fallback = ability_modifier(creature, ability,
        fallback=modifier(creature.dexterity_score) if ability == "DEX" else None)
    bonus = skill(ctx.engine, creature, str(eff.get("skill") or ""), fallback)
    if eff.get("kind") == "cultivation":
        from .needle import numbers_of
        bonus = printed_modifier(ctx.engine, creature, eff, numbers=numbers_of(ctx.engine, creature))
    dc = int(eff["dc"]) if "dc" in eff else int(ctx.numbers.get("save_dc") or 10)
    if pool := eff.get("dc_plus_held"):  # "DC 12 + your current Corruption", as it stood before the gain that is answered
        dc += creature.resources.get(pool, 0) - ctx.formula("trigger_damage")
    from .typed_executor import check_modes

    # Preserve independent sources until all contextual benefits/penalties are
    # known; adding a mode after cancellation would lose that provenance.
    skill_name = str(eff.get("skill") or "") or None
    modes = check_modes(creature, ability, skill_name, engine=ctx.engine, against_creature=ctx.actor,
                        metadata=ctx.check_metadata) | set(eff.get("modes") or ())
    modes |= {mode for mode, state in (eff.get("modes_in") or {}).items() if _in_state(ctx.engine, creature, creature, state)}
    mode = next(iter(modes)) if len(modes) == 1 else "NORMAL"

    # General, explicit inventory provenance. A skill label alone never names
    # an actual tool. Missing/uncarried references remain unknown and inert.
    from .item_uses import tool_use
    reason = f"CHECK:{ctx.source}:{eff.get('skill')}"
    used_tool = tool_use(ctx.engine, creature, eff)
    scope = ctx.engine.d20_scope({'kind': 'check', 'actor_id': creature.entity_id,
            'target_id': creature.entity_id, 'source_id': ctx.source,
            'reason': reason, 'skill': skill_name, 'ability': ability, 'dc': dc,
            'used_tool': used_tool,
            'named': [row['condition'] for row in eff.get('on_fail') or [] if row.get('type') == 'condition']})
    with scope:
        roll = ctx.engine.roller.d20(modifier=bonus, actor_id=creature.entity_id, reason=reason,
                                     mode=mode)
    ctx.engine._record_roll(roll)
    from .roll_checkpoints import floored

    roll = floored(ctx.engine, creature, roll, dc)
    failed = roll.total < dc
    ctx.engine._append_event("CHECK_ROLLED", ctx.source, actor_id=creature.entity_id, target_ids=(creature.entity_id,),
                             payload={"actor": roll.model_dump(mode="json"), "dc": dc, "success": not failed, "skill": eff.get("skill"),
                                      **({"check_metadata": ctx.check_metadata} if ctx.check_metadata else {})})
    from . import typed_executor

    by = [rider for rider in eff.get("success_by") or [] if not failed and roll.total - dc >= rider["margin"]]
    typed_executor.run_effects(ctx, [dict(row) for row in (by[0]["effects"] if by else eff.get("on_fail" if failed else "on_success") or [])])


def damage_cut(ctx: Any, eff: dict[str, Any]) -> None:
    """A "damage_modifier" inside an answer ("make an attack; on a hit, reduce the damage by ..."): that much comes off the
    damage being answered, or off what the answered attack is about to deal when it only just hit. One that stands on its own
    is read before the answer runs (typed_reactions)."""
    from .typed_reactions import _generic_amount, park

    engine, attack = ctx.engine, getattr(ctx.engine, "_typed_pending_attack", None)
    amount = _generic_amount(engine, ctx.actor, {**ctx.typed, "feature_id": ctx.source}, eff)
    if attack:
        park(engine.state.actors[attack["target"]], attack["attacker"], amount, ctx.source, engine=engine, reactor_id=ctx.actor.entity_id)
    else:
        engine._damage_cut = getattr(engine, "_damage_cut", 0) + amount


EFFECTS: dict[str, Callable[[Any, dict[str, Any]], Any]] = {
    "open_far_end": portals.open_far_end,
    "move_mouth": portals.move_mouth,
    "mend_object": object_placement.mend_object,
    "set_area_mode": zones.set_area_mode,
    "bind_area": zones.bind_area,
    "raise_initiative": fight_setup.raise_initiative,
    "store_roll": d20_rewrite.store_roll,
    "through_portal": portals.through,
    "damage_modifier": damage_cut,
    "prepare_attack": prepared_attack.prepare,
    "prepared_riders": prepared_attack.run_held,
    "regain_reaction": prepared_attack.regain_reaction,
    "with_reaction": prepared_attack.with_reaction,
    "fail_act": prepared_attack.fail_act,
    "if_acting": prepared_attack.if_acting,
    "charge": prepared_attack.charge,
    "launch": prepared_attack.launch,
    "ability_lockout": action_availability.ability_lockout,
    "suppress_system": action_availability.suppress_system,
    "open_system": action_availability.open_system,
    "affliction": condition_text.run_affliction,
    "after_technique": defer,
    "spend_projectiles": ammunition.spend_projectiles,
    "if_approached": movement_history.if_approached,
    "held_at_distance": movement_steps.held_at_distance,
    "suppress_area": area_safety.suppress_area,
    "unweave_patterns": area_safety.unweave_patterns,
    "suppress_area_apply": area_safety.suppress_area_apply,
    "suppress_area_damage": area_safety.suppress_area_damage,
    "weak_seam": area_safety.weak_seam,
    "weaken_area": area_safety.weaken_area,
    "overdraw_rule": lambda ctx, effect: None,  # read by unmaking when the owner Overdraws
    "ruin_backlash": lambda ctx, effect: unmaking.backlash(ctx.engine, ctx.actor, ctx.source),
    "end_areas": area_safety.end_areas,
    "repair": effect_cover.repair,
    "let_go": object_interaction.let_go,
    "restore_area": area_safety.restore_area,
    "periodic_damage_state": gate2_engine.periodic_damage_state,
    "move_typed_area": gate2_engine.move_typed_area,
    "attack_modifier_setting": attack_modifiers.set_choice,
    "attack_modifier_failed_choice": attack_modifiers.failed_choice,
    "general_next_opportunity_penalty": native_reactions.penalty,
    "if_bloodied": effect_eligibility.if_bloodied,
    "hp_cost": gate2_engine.hp_cost,
    "regain_half_dealt": gate2_engine.regain_half_dealt,
    "heal_to_half": gate2_engine.heal_to_half,
    "ac_becomes": gate2_engine.ac_becomes, "armor_ac_lost": gate2_engine.armor_ac_lost,
    "rolled_burn": rolled_burn,
    "if_condition": effect_eligibility.if_condition,
    "bound_object": object_interaction.bound_object,
    "alter_object": object_interaction.alter_object,
    "seal_object": object_interaction.seal_object,
    "creature_bar": relations.creature_bar,
    "if_perceives": relations.if_perceives,
    "clear_growth_square": terrain_patches.clear_square,
    "select_zone_terrain_enemies": terrain_patches.select_terrain_enemies,
    "limit_concentration_duration": concentration.limit_duration,
    "contest_against": ability_checks.contest_against,
    "if_creature_kind": creature_types.if_creature_kind,
    "creature_passage": creature_passage.start,
    "cling": creature_attachment.cling,
    "recharge": creatures.recharge,
    "d20_floor": roll_checkpoints.grant,
    "declare_damage_type": damage_declaration.declare,
    "next_damage_taken_bonus": penalty_instances.apply,
    "deny_teleport": granted_movement.deny_teleport,
    "gain_sense": senses.gain_sense,
    "terrain_patch": terrain_materials.terrain_patch,
    "if_target": terrain_materials.if_target,
    "damage_then": terrain_materials.damage_then,
    "wall_point": docket_walls.wall_point,
    "wall_clear": docket_walls.wall_clear,
    "wall_attack": docket_walls.wall_attack,
    "interpose": docket_walls.interpose,
    "choose_effects": effect_choose_from.choose_from,
    "chosen_weapon": chosen_weapon,
    "deny_effects": effect_eligibility.apply,
    "end_effect": effect_endings.end_effect,
    "crack_defense": effect_endings.crack_defense,
    "ends_if_incapacitated": gate4_engine.apply_ends_if_incapacitated,
    "equipment_grip": carry.change_grip,
    "handle_item": carry.handle_item,
    "escape_option": escape_options.escape_option,
    "escape_option_attempt": escape_option_attempt,
    "exposed": stealth.apply,
    "extra_targets": extra_targets.extra_targets,
    "tie": links.tie,
    "tied": links.tied,
    "damage_recipient_effects": flowers_aspect.damage_recipient_effects,
    "exhaustion": typed_executor._apply_exhaustion_effect,
    "speed_based_step": movement_costs.speed_based_step,
    "standing_burden": movement_costs.standing_burden,
    "directed_forced_movement": movement_costs.directed_forced_movement,
    "general_flight": flight.grant_flight,
    "general_rider_step": granted_movement.step,
    "break_guard": armour.break_guard,
    "intercept_healing": typed_executor.intercept_healing,
    "soul_return": life_state.soul_return,
    "stabilize": life_state.stabilize_effect,
    "unstable": life_state.unstable,
    "soul_seal": life_state.soul_seal,
    "death_save_now": life_state.death_save_now,
    "restore_maximum": maximum_hp.restore,
    "max_hp": maximum_hp.max_hp,
    "reduce_to_zero": life_state.reduce_to_zero,
    "fall_at_zero": lambda ctx, eff: life_state.fall_unconscious(ctx.engine, ctx.actor if eff["applies_to"] == "self" else ctx.target, ctx.source),
    "reserve_held_harm": deferred_damage.reserve,
    "linger_area": lingering_areas.linger,
    "martial_focus_regain": prepared_actions.regain,
    "ready": prepared_actions.ready,
    "release_ready": prepared_actions.release,
    "menu": menus.run_menu,
    "menu_pick": menus.run_pick,
    "mount_up": mounts.mount_up,
    "mount_down": mounts.mount_down,
    "mount_do": mounts.mount_do,
    "climb_in": mounts.climb_in,
    "move_then_attack": motion.move,
    "movement_bar": voluntary_movement.movement_bar,
    "attack_bar": voluntary_movement.attack_bar,
    "suppress_named_condition": effect_endings.apply_suppression,
    "next_attack_ac": penalty_instances.next_attack_ac_apply,
    "next_attack_damage": gate4_engine.apply_next_attack_damage,
    "roll_modifier": roll_modifiers.apply,
    "pour_cp": roll_modifiers.pour_cp,
    "held_defense": roll_modifiers.hold_defense,
    "damage_reduction": roll_modifiers.hold_defense,
    "prepare_next_jump": flight.grant,
    "anchor_area": anchor_area,
    "end_space": end_space,
    "slide_spaces": slide_spaces,
    "free_feet": free_feet,
    "displace_object": object_placement.displace_object,
    "inspect_object": object_interaction.inspect,
    "read_creature": information_results.read_creature,
    "remove_object_affliction": object_interaction.cleanse,
    "place_object": objects.place_object,
    "object_mark": objects.object_mark,
    "creations_vulnerable": objects.creations_vulnerable,
    "object_beside": objects.object_beside,
    "split_cover": objects.split_cover,
    "object_attack": objects.object_attack,
    "object_damage": objects.object_damage,
    "ongoing": save_context.apply_ongoing,
    "if_missed_by": if_missed_by,
    "if_failed_by": if_failed_by,
    "if_saved_by": if_failed_by,
    "if_size_at_most": if_size_at_most,
    "if_lower_cl": if_lower_cl,
    "lasts": lasts,
    "if_size_larger": if_size_larger,
    "if_dropped_by_attack": if_dropped_by_attack,
    "paid_option": run,
    "move_to_aim": granted_movement.move_to_aim,
    "path_passive": path_numbers.passive_marker,
    "path_next_save": path_numbers.next_save,
    "path_unarmed_advantage": path_numbers.unarmed_advantage,
    "path_next_unarmed_damage": path_numbers.next_unarmed_damage,
    "path_results": path_numbers.choose_results,
    "pending_technique_result": pending_technique.apply,
    "lessen_technique": pending_technique.lessen,
    "end_concentration": end_concentration,  # its own, let go on purpose
    "persist_without_concentration": persist,
    "piercing_area": piercing_area,
    "reaction_fails": reaction_fails,
    "shatter_barriers": zones.shatter_barriers,
    "origin_choice": origin_choice,
    "deliver": deliver,
    "delivered": delivered,
    "maximize": maximize,
    "on_doer": on_doer,
    "use_now": use_now,
    "gain_initiative": gain_initiative,
    "initiative_last": initiative_last,
    "leaves_fight": leaves_fight,
    "free_interaction": free_interaction,
    "delay_push": held_moments.delay_push,
    "private_window": held_moments.private_window,
    "release_delayed": held_moments.release,  # what this ability, or "of", holds back arrives now
    "round_image": held_moments.round_image,
    "round_return": held_moments.round_return,
    "soft_fall": falling.soft_fall,
    "swap_places": swap_places,
    "catch_hold": catch_hold,
    "bearer_action": lambda ctx, row: None,  # a button on whoever bears the blessing: combat/blessings.py
    "release": blessings.release,
    "spring_trap": traps.spring,
    "find_traps": traps.find,
    "rig_trap": traps.rig,
    "set_traps": traps.set_several,
    "copy_trap": traps.copy_beside,
    "on_summon": on_summon,
    "serve_as": serve_as,
    "each_area": each_area,
    "sever_calls": sever_calls,
    "raise_maximum_hp": raise_maximum_hp,
    "spend_pool_scaled": resource_costs.spend_pool_scaled,
    "light": light_sources.light_effect,
    "put_out_lights": light_sources.put_out_lights,
    "printed_light_toggle": light_sources.state_light_toggle,
    "cannot_stand": posture.cannot_stand,
    "if_near_protected": typed_executor.if_near_protected,
    "next_d20_mode": roll_checkpoints.next_mode,
    "choose_zone_viewers": zones.choose_viewers,
    "move_without_provoking": granted_movement.move_without_provoking,
    "suppress_regeneration": typed_executor.suppress_regeneration,
    "repeat_save": save_adjustments.repeat_save,
    "resist_ability": effect_eligibility.resist_ability,
    "target_resistance_ignored": defense_conversion.target_resistance_ignored,
    "resource_capacity": resource_costs.grant,
    "response_use": turn_uses.use,
    "action_restraint": restraint_riders.restrain,
    "escape_source_restraint": restraint_riders.escape,
    "unless_grappling_user": restraint_riders.unless_grappling,
    "rider_damage_state": typed_executor.activate,
    "rider_defeats": rider_outcomes.defeats,
    "rider_targets": rider_outcomes.targets,
    "rider_zone_targets": rider_outcomes.zone_targets,
    "rider_after_failed_save": rider_outcomes.failed_save_choice,
    "rider_save": rider_outcomes.save,
    "rider_menu": rider_outcomes.menu,
    "rider_choose_area_recipients": rider_outcomes.choose_area_recipients,
    "rider_repeat_group": save_context.group,
    "rider_step": granted_movement.step,
    "ignore_speed_loss": motion.ignore_loss,
    "recall_creatures": recall_creatures,
    "resistance_next": on_hit_data.resistance_next,
    "singleton_benefit": on_hit_data.singleton_benefit,
    "replace_owned_zones": on_hit_data.replace_owned_zones,
    "veil_zone": terrain_patches.veil_zone,
    "change_ground": terrain_patches.change_ground,
    "ground_trail": terrain_patches.ground_trail,
    "move_ground": terrain_patches.move_ground,
    "rename_zone": on_hit_data.rename_zone,
    "aspect_check": on_hit_data.aspect_check,
    "rolled_condition_rounds": typed_executor.apply,
    "if_target_state": typed_executor.if_target_state,
    "if_adjacent": typed_executor.if_adjacent,
    "cone_passage": typed_executor.cone_passage,
    "choose_hit_target": typed_executor.choose_hit_target,
    "redirect_miss": attack_declaration.redirect_miss,
    "redirect_hit": attack_declaration.redirect_hit,
    "save_bonus": save_adjustments.save_bonus,
    "save_proficiency": save_adjustments.grant_proficiency,
    "remember_failed_save_recipient": save_context.remember_failed_save_recipient,
    "choose_failed_save_recipient": save_context.choose_failed_save_recipient,
    "help_advantage": save_context.help_advantage,
    "scene_movement_check": ability_checks.scene_movement_check,
    "check_against": ability_checks.check_against,
    "transfer_object": carry.transfer_object,
    "pick_object": theft.pick_object,
    "take_object": theft.take_object,
    "suppress_item": item_uses.suppress_item,
    "strike_weapon": item_uses.strike_weapon,
    "steal_trait": borrowed_traits.steal_trait,
    "take_ability": borrowed_abilities.take_ability,
    "prepare_technique": borrowed_abilities.prepare,
    "cast_technique": borrowed_abilities.cast_technique,
    "release_technique": borrowed_abilities.release,
    "remember": former_states.remember,
    "go_back": former_states.go_back,
    "cut_short": former_states.cut_short,
    "note_event": former_states.note_event,
    "with_event": former_states.with_event,
    "retrace": former_states.retrace,
    "repeat_technique": former_states.repeat_technique,
    "undo_technique": former_states.undo_technique,
    "reinforce": effect_cover.reinforce,
    "weaken_barrier": effect_cover.weaken_barrier,
    "mend_crack": lambda ctx, eff: item_uses.mend_crack(ctx.engine, ctx.target or ctx.actor, source=ctx.source),
    "answer_harm": deeds.answer_harm,
    "return_stolen": deeds.return_stolen,
    "transfer_burden": deeds.transfer_burden,
    "move_condition": deeds.move_condition,
    "drop_object": theft.drop_object,
    "plant_object": theft.plant_object,
    "pull_self": granted_movement.pull_self,
    "compelled_walk": granted_movement.compelled_walk,
    "shield_equip": armour.equip,
    "size_change": dynamic_size.grow,
    "size_gate": dynamic_size.run,
    "spatial_absence": spatial_absence.disappear,
    "lose_concentration": speech.lose_concentration,
    "concentration_save": speech.concentration_save,
    "state": typed_executor.state,
    "prolong": typed_executor.prolong,
    "if_state": typed_executor.if_state,
    "if_moved": typed_executor.if_moved,
    "if_aspect": typed_executor.if_aspect,
    "if_answering": typed_executor.if_answering,
    "fades": effect_endings.fades,
    "unseal": effect_endings.unseal,
    "stop_movement": movement_steps.stop_movement,
    "lose_movement": movement_steps.lose_movement,
    "loop_back": movement_steps.loop_back,
    "surface_translation": spatial_areas.move_surface,
    "move_zone": move_zone,
    "alter_zone": alter_zone,
    "open_route": routes.open_route,
    "mishap": routes.mishap,
    "checked_jump": granted_movement.reposition,
    "suffer_entry": zones.suffer_entry,
    "from_each_area": zones.from_each_area,
    "change_facets": joined_areas.change_facets,
    "keep_kind": kept_kinds.keep,
    "choose_system": chosen_system.choose,
    "use_kept": kept_kinds.use,
    "skill_check": skill_check,
    "target_cover_ignored": effect_cover.apply,
    "shield_face": effect_cover.face,
    "reaction_teleport": paid_relocation.reaction_teleport,
    "repair_terrain_square": terrain_patches.repair_square,
    "weapon_hit_chain": attack_completion.marker,
    "next_weapon_attack_penalty": penalty_instances.apply_penalty,
    "choose_willing": targeting.choose_willing,
    "optional_recipient": targeting.optional_recipient,
    "target_reaction": target_reaction,
    "basic_action": basic_action,
    "stand_up": stand_up,
    "granted_weapon_attack": granted_weapon_attack,
    "recovery_bonus": recovery_admission.bonus,
    "zone_view_restriction": zones.restrict,
    "feed_area": zones.feed_area,
}

HARMFUL: dict[str, bool] = {
    "choose_system": True,
    "recovery_bonus": False,
    "answer_harm": True,
    "compelled_walk": True,
    "initiative_last": True,
    "leaves_fight": True,
    "return_stolen": True,
    "transfer_burden": True,
    "move_condition": True,
    "lasts": True,
    "open_far_end": False,
    "move_mouth": False,
    "mend_object": False,
    "set_area_mode": False,
    "bind_area": False,
    "raise_initiative": False,
    "store_roll": False,
    "through_portal": False,
    "soft_fall": False,
    "anchor_area": False,
    "change_facets": False,
    "keep_kind": False,
    "use_kept": False,
    "end_space": False,
    "slide_spaces": True,
    "free_feet": False,
    "declare_damage_type": False,
    "object_mark": True,
    "creations_vulnerable": True,
    "cut_short": True,
    "suppress_item": True,
    "strike_weapon": True,
    "steal_trait": True,
    "take_ability": False,
    "weaken_barrier": True,
    "crack_defense": True,
    "mend_crack": False,
    "object_beside": True,
    "help_advantage": False,
    "surface_translation": False,
    # Harmful kinds the effects themselves do not say. Without these a sealed payload classifies as unknown and loses its printed seal.
    "destruction_shape_save": True,
    "destructive_blast_damage": True,
    "mantra_silence": True,
    "qi5_fear_field": True,
    "thread_heaven_net": True,
}
