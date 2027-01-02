"""Ephemeral save geometry and bonus proposals used by native and typed saves."""
from copy import deepcopy
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True)
class DamageSave:
    """The resolved save selecting this recipient's damage, never fight state.

    Shared by the typed executor and damage-response plug-ins such as Equipment.
    It can support any defense limited by save ability, outcome or area delivery.
    Unknown/legacy damage has no proposal; enclosing action geometry is not proof.
    """
    source_id: str
    actor_id: str
    target_id: str
    ability: str
    failed: bool
    area: bool
    action_name: str


_DAMAGE_SAVE = ContextVar("typed_damage_save", default=None)


@contextmanager
def damage_scope(ctx, subject):
    """Publish only this delivery's save; restore the parent on error or pause."""
    origin = ctx.origin_save or {}
    proposal = None
    if ctx.failed_save is not None and origin.get("ability"):
        from . import damage_context
        delivery = damage_context.frame(ctx.engine)
        actual_area = (delivery["identity"] == ctx.damage_source
                       and delivery["hazard"] == damage_context.AREA)
        proposal = DamageSave(ctx.damage_source, ctx.actor.entity_id, subject.entity_id,
                              str(origin["ability"]).upper(), bool(ctx.failed_save),
                              ctx.save_area is True or actual_area, ctx.action.display_name)
    token = _DAMAGE_SAVE.set((ctx.engine, proposal, ctx.save_damage_responses, ctx, subject.entity_id))
    try:
        yield
    finally:
        _DAMAGE_SAVE.reset(token)


def damage_save(engine, target_id, source):
    """The save that decided the damage now being dealt, if one did."""
    frame = _DAMAGE_SAVE.get()
    save = frame and frame[0] is engine and frame[1]
    return save if save and (save.target_id, save.source_id) == (target_id, source) else None


def use_held_save(engine, actor, caster, source, dc):
    frame = _DAMAGE_SAVE.get()
    if frame and frame[0] is engine and (save := frame[1]) and not save.failed and (
            save.target_id, save.actor_id, save.source_id) == (actor.entity_id, caster, source):
        total = frame[3].origin_save.get("held_save")
        if total and pick(engine, actor, "held_save", save.action_name, [str(total)], subject=actor,
                          automatic=total >= dc, prompt=f"Use your save total of {total} for Concentration (DC {dc})?"):
            return frame[3].save_result


def spatial_context(ctx):
    """Freeze the actual typed origin, never an unrelated active intent's aim."""
    from .action_geometry import point, record_for
    area = deepcopy(ctx.typed.get('area') or {})
    aim = ctx.damage_cache.get('_checkpoint_aim')
    secondary = ctx.save_geometry
    origin = None
    kind = 'unknown'
    cells = []
    if secondary is not None:
        # A secondary route has its own origin; never fall back to the caster.
        ids = secondary.get('origin_ids') or []
        for who in ids:
            actor = ctx.engine.state.actors.get(who)
            if actor is not None:
                cells.extend(ctx.engine._actor_volume(actor))
        if len(ids) == 1 and ids[0] in ctx.engine.state.actors:
            origin = ctx.engine.state.actors[ids[0]].position
            kind = 'actor'
        elif cells:
            kind = 'actors'
        area = deepcopy(secondary.get('area') or {})
    elif area.get('size_ft'):
        origin = point(ctx.engine, ctx.actor) if area.get('shape') in ('line', 'cone') else (aim or point(ctx.engine, ctx.actor))
        kind = 'point'
        cells = [(origin.x, origin.y, origin.z)]
    else:
        origin = point(ctx.engine, ctx.actor)
        kind = 'point' if record_for(ctx.engine, ctx.actor, ctx.source) else 'actor'
        cells = [(origin.x, origin.y, origin.z)] if kind == 'point' else list(ctx.engine._actor_volume(ctx.actor))
    return {'effect_origin': origin.model_dump(mode='json') if origin else None,
            'effect_origin_kind': kind, 'effect_origin_cells': [list(cell) for cell in sorted(set(cells))],
            'area': area or None, 'save_geometry': deepcopy(secondary)}


def damage_geometry(engine, target_id, source_id, source_actor_id):
    """Exact source, recipient and entire delivery cells for final_damage readers.

    Typed packets use their own context; confirmed native attacks use their
    attack provenance. Unknown deliveries return None. A nested unrelated
    packet never borrows the enclosing action's geometry. Sound dampening is
    the first consumer; other source-zone defenses can use this same query.
    """
    from .attack_provenance import current
    frame = _DAMAGE_SAVE.get()
    ctx = None
    if frame and frame[0] is engine:
        candidate = frame[3]
        if (frame[4], candidate.damage_source, candidate.actor.entity_id) == (target_id, source_id, source_actor_id):
            ctx = candidate
    if ctx is None:
        attack = current(engine)
        if attack and (attack['target_id'], attack['source'], attack['actor_id']) == (target_id, source_id, source_actor_id):
            ctx = attack['context']
    target = engine.state.actors.get(target_id)
    source = engine.state.actors.get(source_actor_id)
    if target is None or source is None:
        return None
    recipient = list(engine._actor_volume(target))
    from .damage_context import frame as delivery_frame, AREA, TRAP
    delivery = delivery_frame(engine)
    if delivery['identity'] == source_id and delivery['hazard'] in (AREA, TRAP):
        from .zones import typed_zones
        zone = next((z for z in typed_zones(engine) if z.zone_id == delivery['area']), None)
        if zone is None:
            return None
        # A delayed field/mechanism emits from its own live region, not from
        # the creator's current body. Preserve that exact source provenance
        # instead of guessing a point from the action that originally made it.
        return {'source_cells': [], 'recipient_cells': recipient, 'area_cells': [],
                'source_zone_id': zone.zone_id}
    if ctx is None:
        hit = engine.damage_context()
        if hit is None or (hit.target_id, hit.source_id, hit.attacker_id) != (target_id, source_id, source_actor_id):
            return None
        return {'source_cells': list(engine._actor_volume(source)), 'recipient_cells': recipient, 'area_cells': []}
    geometry = spatial_context(ctx)
    origin = geometry['effect_origin']
    source_cells = [tuple(cell) for cell in geometry['effect_origin_cells']]
    if not source_cells:
        return None
    area = geometry['area'] or {}
    cells = []
    if area.get('size_ft'):
        from .space import position
        from .typed_executor import area_cells
        if origin is None:
            return None  # multiple secondary origins need their own explicit geometry
        vertex = position((origin['x'], origin['y'], origin.get('z', 0)))
        aim = ctx.damage_cache.get('_checkpoint_aim') or vertex
        cells = [(p.x, p.y, p.z) for p in area_cells(engine, vertex, aim, area, include_altitude=True)]
        if not cells:
            return None
    return {'source_cells': source_cells, 'recipient_cells': recipient, 'area_cells': cells}


# Target-owned typed saving-throw choices (Technique-Closing Point and future choice saves).
#
# Only save rows with target_choice=True opt in. The ordinary checkpoint transport
# asks manual/Ask-me defenders, even on an AI source's turn; AI defenders use the
# highest base saving-throw modifier as a deterministic preference. This is an AI
# heuristic, not a forecast of conditional bonuses, modes or later reactions.
# No roll, reaction resource or one-use modifier is consumed while choosing.
# choice_text may name "{actor}" (the creature using the action) and "{subject}" (the creature asked).
from typing import Any



def target_choice(ctx: Any, subject: Any, effect: dict[str, Any], options: list[str]) -> str | None:
    if not effect.get("target_choice") or len(options) < 2:
        return None
    from .needle import CHOICE, ask, checkpoint_id

    names = {"STR": "Strength", "DEX": "Dexterity", "CON": "Constitution",
             "INT": "Intelligence", "WIS": "Wisdom", "CHA": "Charisma"}
    name = str(effect.get("name") or ctx.action.display_name)
    preferred = max(options, key=lambda option: subject.saving_throws.get(option, 0))
    selected = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "save_choice", ctx.source, subject.entity_id),
                   subject, CHOICE + "save_choice", options, preferred=[preferred],
                   labels={option: f"{names.get(option, option)} saving throw ({subject.saving_throws.get(option, 0):+d})"
                           for option in options}, name=name, target_id=subject.entity_id,
                   prompt=f"{name} after {ctx.actor.display_name}'s {ctx.action.display_name} affects "
                          f"{subject.display_name}. Choose your saving throw; this choice costs no action or resource. "
                          + str(effect.get("choice_text") or "").replace("{actor}", ctx.actor.display_name)
                          .replace("{subject}", subject.display_name))
    return selected[0] if selected else preferred




import copy
from typing import Any



def apply_ongoing(ctx: Any, effect: dict[str, Any]) -> None:
    from .typed_executor import CONDITION_PREFIX, effect_subjects, condition_immune, effect_expiry, mark_condition_id, parent_instance_id, rules
    from . import typed_reactions
    from .cost_reductions import seal_cap

    # What its user gives to its own side reaches the user too, standing in the area.
    for subject in effect_subjects(ctx, effect, harmful=effect.get("applies_to") not in {"allies_in_area", "allies"}):
        name = str(effect.get("base_condition") or effect.get("condition") or "")
        # Immune creatures, and a Reaction answering "a condition is about to be gained", stop it (sw-lightning review).
        if not effect.get("base_condition") and name and (condition_immune(ctx.engine, subject, name) or
                                                          typed_reactions.offer_condition_gained(ctx.engine, subject, ctx.actor, name)):
            continue
        data = {"rule": copy.deepcopy(effect.get("rule") or {}),
                # A slow the effect states ("Speed is reduced by 10 feet") lives in the condition (typed_executor._effective_speed).
                "speed_delta": int(effect.get("speed_delta") or 0),
                "ongoing_effects": copy.deepcopy(effect.get("turn_start_effects") or []),
                "numbers": dict(ctx.numbers), "damage_save": effect.get("damage_save"),
                "damage_save_mode": effect.get("damage_save_mode") or "ADVANTAGE",
                "damage_save_exclude_source": effect.get("damage_save_exclude_source"),
                "damage_save_exclude_summons": list(effect.get("damage_save_exclude_summons") or [])}
        if effect.get("link"):
            data["link"] = [effect["link"], ctx.damage_cache.setdefault(("link", ctx.source), len(ctx.engine.events))]
        if effect.get("per_mark"):  # so much for each of the user's marks on it
            from .mark_limits import count
            number = count(ctx.engine, ctx.actor, subject, effect["per_mark"])
            data["speed_delta"] *= number
            data["rule"].update({key: data["rule"][key] * number for key in ("attack_penalty", "save_penalty", "check_penalty") if key in data["rule"]})
        seal_cap(data["rule"], ctx.numbers)
        if effect.get("ac"):  # "its AC is reduced by 2 until it succeeds on a save" (condition_text.ac)
            data["ac"] = int(effect["ac"])
        if effect.get("parent_condition"):  # one clause of that condition's effect: it ends with it
            data["ends_with_instance"] = parent_instance_id(subject, effect["parent_condition"], ctx.source, ctx.actor.entity_id)
        if effect.get("weapon"):  # the one weapon it is about (effect_kinds.chosen_weapon)
            data["weapon"] = effect["weapon"]
        if effect.get("bar"):  # whom it may not attack, whose harm ends it (combat/relations.py)
            data["bar"] = copy.deepcopy(effect["bar"])
        if effect.get("repeat_save"):
            data["repeat_save"] = {**effect["repeat_save"], "dc": int(ctx.numbers.get("save_dc") or 10)}
            repeat = data["repeat_save"]
            options = str(repeat.get("ability", "CON")).upper().split("_OR_")
            if len(options) > 1:
                repeat["ability"] = target_choice(ctx, subject, {"target_choice": True}, options)
        base_condition = effect.get("base_condition")
        if base_condition and not condition_immune(ctx.engine, subject, base_condition) and not \
                typed_reactions.offer_condition_gained(ctx.engine, subject, ctx.actor, base_condition):
            data["rule"] = {**rules()["conditions"][base_condition], **data["rule"]}
        condition_id = (mark_condition_id(effect["mark"], ctx.actor.entity_id) if effect.get("mark")
                        else CONDITION_PREFIX + str(effect["condition"]))
        if effect.get("mark"):
            ctx.engine._remove_condition(subject, condition_id, ctx.source)
        else:
            # Reapplying the same unmarked ongoing condition from the same
            # action/source refreshes that effect instead of stacking ticks.
            for iid, old in list(subject.conditions.items()):
                if (old.condition_id == condition_id
                        and (old.source_definition_id == ctx.source or effect.get("rises"))
                        and old.source_actor_id == ctx.actor.entity_id):
                    for number, more in (effect.get("rises") or {}).items():  # each time in a row it is this much worse (Choke Hold)
                        data["rule"][number] = old.data["rule"].get(number, 0) + more
                    subject.conditions.pop(iid)
                    ctx.engine._append_event("CONDITION_REMOVED", ctx.source, actor_id=ctx.actor.entity_id,
                                             target_ids=(subject.entity_id,),
                                             payload={"condition_id": condition_id, "instance_id": iid,
                                                      "reason": "REFRESHED"})
        ctx.engine._apply_condition(subject, condition_id, ctx.source, ctx.actor.entity_id,
                                    expires_on=effect_expiry(ctx, effect, subject, condition=True), data=data)
        if data["rule"].get("no_reactions"):
            from .reaction_spent import take
            take(ctx.engine, subject, ctx.source, lost=True)


def ongoing_turn_start(engine: Any, actor: Any) -> None:
    from .typed_executor import Context, is_active_typed_condition, run_effects
    from .typed_reactions import generic_reaction_context
    from .damage_context import lasting

    for condition in list(actor.conditions.values()):
        if not is_active_typed_condition(condition):
            continue
        data = condition.data or {}
        effects = data.get("ongoing_effects")
        source = engine.state.actors.get(condition.source_actor_id)
        if not effects or source is None or not actor.active:
            continue
        if data.get("less_next"):  # Refine the Impure: its next damage is reduced
            less = data.pop("less_next")
            effects = [{**effect, "flat": int(effect.get("flat") or 0) - less} if effect.get("type") == "damage" else effect for effect in effects]
        action = engine.action_catalog.get(condition.source_definition_id)
        if action is None:  # placed by something that happened, not by a button
            action = generic_reaction_context(engine, source, actor, {"feature_id": condition.source_definition_id}).action
        typed = {"source": condition.source_definition_id, "numbers": data["numbers"], "duration": {"kind": "instant"}, "effects": effects}
        # An accepted turn boundary can offer the same damage reactions as an action.
        with lasting(engine, condition.source_definition_id):
            run_effects(Context(engine, source, action, intent_for(engine), typed, [actor], actor, {}), effects)


def ongoing_damage_save(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    if event_type != "DAMAGE_COMMITTED":
        return
    payload = kwargs.get("payload") or {}
    if int(payload.get("hp_damage") or 0) + int(payload.get("temporary_hp_absorbed") or 0) <= 0:
        return
    from .typed_executor import condition_rule_instances, is_active_typed_condition

    for target_id in kwargs.get("target_ids") or ():
        target = engine.state.actors.get(target_id)
        if target is None or not target.active:
            continue
        from .concentration import break_fragile
        break_fragile(engine, target)
        for condition, rule in condition_rule_instances(target):
            if rule.get("ends_on_damage") == "layer":
                from .concentration import end_recipient
                end_recipient(engine, engine.state.actors[condition.source_actor_id], condition.source_definition_id, target,
                              "DAMAGED", applied_sequence=condition.applied_sequence)
            elif rule.get("ends_on_damage"):
                engine._remove_condition_instance(target, condition.instance_id, condition.source_definition_id)
        for condition in list(target.conditions.values()):
            if not is_active_typed_condition(condition):
                continue
            data = condition.data or {}
            when, repeat = data.get("damage_save"), data.get("repeat_save") or {}
            if not when or not repeat:
                continue
            attacker = engine.state.actors.get(kwargs.get("actor_id"))
            if when == "creature" and attacker is None:
                continue
            if data.get("damage_save_exclude_source") and kwargs.get("actor_id") == condition.source_actor_id:
                continue
            if attacker is not None and (attacker.summon or {}).get("owner") == condition.source_actor_id and \
                    (attacker.summon or {}).get("source") in data.get("damage_save_exclude_summons", []):
                continue
            roll = engine._roll_save(target, str(repeat["ability"]), int(repeat["dc"]),
                                     condition.source_definition_id, extra_mode=data.get("damage_save_mode") or "ADVANTAGE")
            if roll.total >= int(repeat["dc"]):
                # Another caster can maintain the same named effect on this target.
                removed = target.conditions.pop(condition.instance_id, None)
                if removed is not None:
                    engine._append_event("CONDITION_REMOVED", condition.source_definition_id,
                                         actor_id=condition.source_actor_id, target_ids=(target_id,),
                                         payload={"condition_id": condition.condition_id,
                                                  "instance_id": condition.instance_id, "repeat_save": True})



from dataclasses import replace
from typing import Any


PREFIX = "condition:typed.rider_repeat_group."


def group(ctx: Any, spec: dict[str, Any]) -> None:
    from . import typed_executor as te

    for subject in ctx.targets or ([ctx.target] if ctx.target else []):
        before_c, before_m = set(subject.conditions), set(subject.modifiers)
        te.run_effects(replace(ctx, targets=[subject], target=subject), spec.get("effects") or [])
        conditions = sorted(set(subject.conditions) - before_c)
        anchors = [iid for iid in conditions if subject.conditions[iid].data.get("repeat_save") or subject.conditions[iid].data.get("anchor")]
        if anchors:
            conc = ctx.actor.concentration
            ctx.engine._apply_condition(subject, PREFIX + te._mark_slug(spec["name"]), ctx.source, ctx.actor.entity_id,
                                        expires_on=te.effect_expiry(ctx, spec, subject, condition=True),
                                        data={"conditions": conditions, "anchors": anchors,
                                              "modifiers": sorted(set(subject.modifiers) - before_m), "label": spec["name"],
                                              "concentration_sequence": conc.started_sequence if spec.get("ends_concentration")
                                              and conc and conc.source_definition_id == ctx.source else None})


def anchor_removed(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    """End independently timed conditions when concentration loses its last anchor.

    The ledger is created after its anchors, so concentration's ordered sweep
    delivers their removal while it still exists, including in old saved
    groups. Only recorded instance IDs are removed, preserving other casts.
    Nested delivery covers held concentration and loss inside another hook.
    """
    if event_type != "CONDITION_REMOVED":
        return
    event = kwargs.get("originating_event")
    if event is None:
        return
    payload = event.payload or {}
    # Concentration removal supplies a reason, whereas ordinary turn expiry
    # and repeat saves supply a checkpoint and keep the turn-end cleanup path.
    if not payload.get("reason"):
        return
    removed = payload.get("instance_id")
    for target_id in event.target_ids:
        holder = engine.state.actors.get(target_id)
        if holder is None:
            continue
        for ledger in list(holder.conditions.values()):
            if (not ledger.condition_id.startswith(PREFIX) or ledger.expires_on != "CONCENTRATION_END"
                    or removed not in ledger.data["anchors"]
                    or any(iid in holder.conditions for iid in ledger.data["anchors"])):
                continue
            for iid in ledger.data["conditions"]:
                companion = holder.conditions.get(iid)
                if companion is None or companion.expires_on == "CONCENTRATION_END":
                    continue
                del holder.conditions[iid]
                engine._append_event("CONDITION_REMOVED", ledger.source_definition_id,
                                     actor_id=ledger.source_actor_id, target_ids=(holder.entity_id,),
                                     payload={"condition_id": companion.condition_id, "instance_id": iid})


def repeat_ended(engine: Any, actor: Any) -> None:
    for holder in engine.state.actors.values():
        for ledger in list(holder.conditions.values()):
            if not ledger.condition_id.startswith(PREFIX) or any(iid in holder.conditions for iid in ledger.data["anchors"]):
                continue
            source, owner = ledger.source_definition_id, ledger.source_actor_id
            for iid in [*ledger.data["conditions"], ledger.instance_id]:
                condition = holder.conditions.pop(iid, None)
                if condition:
                    engine._append_event("CONDITION_REMOVED", source, actor_id=owner, target_ids=(holder.entity_id,),
                                         payload={"condition_id": condition.condition_id, "instance_id": iid})
            for mid in ledger.data["modifiers"]:
                if holder.modifiers.pop(mid, None):
                    engine._append_event("MODIFIER_REMOVED", source, actor_id=holder.entity_id, target_ids=(holder.entity_id,),
                                         payload={"modifier_id": mid})
            sequence = ledger.data.get("concentration_sequence")
            remaining = any(c.condition_id.startswith(PREFIX) and c.source_actor_id == owner
                            and c.source_definition_id == source and c.data.get("concentration_sequence") == sequence
                            for target in engine.state.actors.values() for c in target.conditions.values())
            caster = engine.state.actors.get(owner)
            if sequence is not None and not remaining and caster is not None:
                conc = caster.concentration
                if conc and conc.source_definition_id == source and conc.started_sequence == sequence:
                    engine._end_concentration(caster, "REPEAT_EFFECT_ENDED")
                else:
                    from . import concentration

                    for iid, held in concentration.held(caster):
                        if held.source_definition_id == source and held.started_sequence == sequence:
                            concentration.end_held(engine, caster, iid, "REPEAT_EFFECT_ENDED")


from .needle import CHOICE, ask, checkpoint_id

# The table's own acts, which have no catalog action to name them.
_TABLE_ACTS = {"END_TURN": "End turn", "HOLD_POSITION": "Hold position", "MOVE": "Move"}


def intent_for(engine: Any) -> Any | None:
    return getattr(engine, "_active_intent", None)


def trigger(engine: Any) -> tuple[str, str]:
    """What the acting creature just accepted, as ``(kind, name)``.

    ``kind`` is ``"action"`` when a catalog action was accepted, the recorded ``INTENT_ACCEPTED``
    payload kind for one of the :data:`_TABLE_ACTS` (``MOVE``, ``HOLD_POSITION``, ``END_TURN``),
    ``"turn"`` at a turn start and ``""`` when neither is recorded. ``name`` is the wording
    :func:`trigger_name` prints. A caller whose text must not call a creature's walk an attack
    reads the kind first -- Chains' ``chains_counter_success`` does, because its printed trigger
    covers both an attack and entering reach.
    """
    for event in reversed(engine.events):
        if event.event_type == "INTENT_ACCEPTED":
            action = engine.action_catalog.get(event.source_definition_id)
            if action is not None:
                return "action", str(action.display_name or "")
            kind = str((event.payload or {}).get("kind") or "")
            return kind, _TABLE_ACTS.get(kind, "table action")
        if event.event_type == "TURN_STARTED":
            return "turn", "turn start"
    return "", "triggering action"


def trigger_name(engine: Any) -> str:
    return trigger(engine)[1]


def pick_creature(ctx, key, feet, *, include_self=False, enemy_of=None, optional=True, hearing=False, cells=None, exclude=(), prompt=None):
    """Choose a visible ally in reach, or an enemy beside a struck creature."""
    from .target_knowledge import can_see
    from .speech import can_hear_from

    actor, engine = ctx.actor, ctx.engine
    people = {a.entity_id: a.display_name for a in engine.state.actors.values()
              if a.active and a.entity_id not in exclude and (a.team_id != actor.team_id) == bool(enemy_of)
              and (a is not actor or include_self) and a is not enemy_of
              and (cells is None or a.position in cells)
              and engine._distance_actor_to_actor(enemy_of or actor, a) <= feet
              and (can_hear_from(engine, actor, a, ctx.source) if hearing else a is actor or can_see(engine, actor, a))}
    chosen = people and pick(engine, actor, key, ctx.action.display_name, list(people), labels=people,
                             subject=enemy_of or actor, optional=optional, prompt=prompt)
    return engine.state.actors[chosen[0]] if chosen else None


def pick(engine: Any, owner: Any, key: str, name: str, options: list[str], *,
         subject: Any, trigger: str = "", labels: dict[str, str] | None = None,
         preferred: list[str] | None = None, optional: bool = True,
         maximum: int = 1, minimum: int = 1, intent: Any = None, automatic: bool = True,
         prompt_context: dict[str, str] | None = None, choose: str = "Choose an option.",
         prompt: str | None = None, automatic_options: list[str] | None = None) -> list[str]:
    """Choose a rider recipient/outcome; optional current-cost and action metadata
    uses Needle's display-only transport. Active effects can distinguish a free
    follow-up choice from their paid activation. Omission keeps legacy text.
    ``choose`` is the sentence that says how many of the offered options the question wants; a
    printed "Choose two:" overrides the generic one so a player is never left guessing the number.
    ``automatic_options`` passes Needle's strict computer-recipient subset; manual
    choosers retain the full menu (Music Shared Measure). Preferences only rank.
    ``prompt`` replaces the whole default question for an ability that needs its own plain wording;
    it changes only what the player reads, preserving the options, ownership and selection bounds.
    """
    return ask(engine, intent or intent_for(engine), checkpoint_id(engine, key, owner.entity_id, subject.entity_id),
               owner, CHOICE + key, options, labels=labels or {o: o for o in options},
               name=name, prompt=prompt if prompt is not None else
               f"{name}: {trigger or trigger_name(engine)} affecting {subject.display_name}. {choose}",
               preferred=preferred, allow_decline=optional, maximum=maximum, minimum=minimum, target_id=subject.entity_id,
               automatic=automatic, default=("all" if maximum > 1 else "first") if automatic else "decline",
               prompt_context=prompt_context, automatic_options=automatic_options)


def help_advantage(ctx: Any, row: dict[str, Any]) -> None:
    """Ordinary Help: the actor distracts its target, and its chooser picks one ally that gains
    Advantage on its next attack against that target before the start of the actor's next turn (or for the row's ``duration``).

    General seam for any typed Help action (an ordinary creature's Help, a commanded
    summon's Help): the row names only the kind; the prompt, the ally list and the expiry
    come from the acting creature and the distracted target, never from an ability id.
    A manual chooser is asked at the table (``pick`` pauses); a computer-controlled
    chooser takes the preferred ally, the one nearest the target. No ally, or no hostile
    target, means the distraction grants nothing.
    """
    from .effect_endings import holder_next_turn
    from .needle import ai_controlled
    from .target_knowledge import actors_for
    from .typed_executor import effect_expiry

    if ctx.target is None or ctx.target.team_id == ctx.actor.team_id:
        return
    allies = [a for a in actors_for(ctx.engine, ctx.actor) if a.active
              and not any(c.data.get("rule", {}).get("no_help") for c in a.conditions.values())
              and a.team_id == ctx.actor.team_id and a.entity_id != ctx.actor.entity_id
              and not (a.summon or {}).get("moves_only")]
    if feet := row.get("seen_by_ft"):
        from .stealth import sees
        allies = [a for a in allies if ctx.engine._distance_actor_to_actor(a, ctx.actor) <= feet and sees(ctx.engine, a, ctx.actor)]
    if not allies:
        return
    if row.get("all"):  # "the first attack roll made by every ally against it"
        for ally in allies:
            ctx.engine._add_modifier(ally, ctx.source, 'attack_mode_vs', 'SET', f'ADVANTAGE:{ctx.target.entity_id}', 'NEXT_ATTACK',
                                     expires_on=effect_expiry(ctx, row, ally))
        return
    allies.sort(key=lambda a: (ctx.engine.grid.distance_ft(a.position, ctx.target.position), a.entity_id))
    ids = [a.entity_id for a in allies]
    chosen = pick(ctx.engine, ctx.actor, 'help_advantage', 'Help', ids,
        subject=ctx.target, intent=ctx.intent, automatic=bool(row.get("seen_by_ft")) or ai_controlled(ctx.engine, ctx.actor),
        optional=False, labels={a.entity_id: a.display_name for a in allies},
        preferred=ids[:1], trigger=f'{ctx.actor.display_name} distracts {ctx.target.display_name}',
        choose=f'Choose an ally to gain Advantage on its next attack against {ctx.target.display_name} '
               + ('within 1 minute.' if row.get("duration") else f'before the start of {ctx.actor.display_name}\'s next turn.'),
        prompt_context={'cost': 'No action.' if row.get("seen_by_ft") or row.get("free") else 'Using Help costs the helper its Action; no cultivation points.'})
    if not chosen:
        return
    ally = ctx.engine.state.actors[chosen[0]]
    ctx.engine._add_modifier(ally, ctx.source, 'attack_mode_vs', 'SET',
        f'ADVANTAGE:{ctx.target.entity_id}', 'NEXT_ATTACK',
        expires_on=effect_expiry(ctx, row, ally) if row.get("duration") else holder_next_turn(ctx.actor))
    if row.get("effects"):  # what else the helped ally gets
        from dataclasses import replace
        from .typed_executor import run_effects

        run_effects(replace(ctx, target=ally), row["effects"])


def step(engine: Any, mover: Any, key: str, name: str, subject: Any, feet: int, source: str, intent: Any = None, *,
         trigger: str = "", ignored_oa: list[str] | None = None,
         prompt_context: dict[str, str] | None = None) -> bool:
    """Immediate optional movement; uses the mover's spaces, never the current actor's movement pool.

    Drunken Style supplies prompt_context to name the attack causing this step.
    Omission retains existing display text for other consumers.
    """
    from .gate2_runtime_models import Position
    from .needle import free_cells, cell_options, cell_id, parse_cell, position_of, step_to
    from .granted_movement import choices, move
    paths = choices(engine, mover, feet) if ignored_oa is not None else []
    cells = {c.destination: c.movement_cost_ft for c in paths} if ignored_oa is not None else free_cells(engine, mover, feet)
    cells[mover.position] = 0
    # A granted movement is a legal-destination choice, not a ranked shortlist.
    # Keep every reachable endpoint available to both a manual owner and AI.
    options, labels = cell_options(engine, mover, cells, cap=len(cells))
    # The preferred square must be among the offered options; the complete set
    # above ensures this even when a long step has many reachable endpoints.
    offered = [Position(x=cell[0], y=cell[1], z=cell[2]) for cell in (parse_cell(option) for option in options)]
    away = max(offered, key=lambda cell: (engine.grid.distance_ft(subject.position, cell), -cell.y, -cell.x)) \
        if offered else mover.position
    chosen = pick(engine, mover, key, name, options, labels=labels, preferred=[cell_id(away)],
                  subject=mover if ignored_oa is not None else subject,
                  trigger=trigger or f"attack hits {subject.display_name}", intent=intent, prompt_context=prompt_context)
    if chosen and chosen[0] != cell_id(mover.position):
        if ignored_oa is None:
            step_to(engine, mover, position_of(chosen[0]), source)
        else:
            path = next(c for c in paths if c.destination == position_of(chosen[0]))
            return move(engine, mover, path, intent or intent_for(engine), feet, ignored_oa, name=name)
        return True
    return False


from dataclasses import replace
from typing import Any


def remember_failed_save_recipient(ctx: Any, row: dict) -> None:
    """Place in a save's on_fail branch; collect only this activation's targets."""
    if ctx.target is not None:
        candidates = ctx.damage_cache.setdefault('failed_recipients:' + row['key'], [])
        if ctx.target.entity_id not in candidates:
            candidates.append(ctx.target.entity_id)


def choose_failed_save_recipient(ctx: Any, row: dict) -> None:
    """Choose after the owning save row. With no failures there is no question."""
    from .target_knowledge import located
    from .typed_executor import run_effects
    from .needle import ai_controlled

    ids = ctx.damage_cache.pop('failed_recipients:' + row['key'], [])
    subjects = {aid: ctx.engine.state.actors[aid] for aid in ids
                if aid in ctx.engine.state.actors and ctx.engine.state.actors[aid].active}
    if reach := row.get("within_ft"):
        subjects = {aid: other for aid, other in subjects.items() if ctx.engine._effect_distance(ctx.actor, other) <= reach}
    # An AI does not acquire knowledge of concealed creatures from a save receipt.
    if ai_controlled(ctx.engine, ctx.actor):
        subjects = {aid: subject for aid, subject in subjects.items() if located(ctx.engine, ctx.actor, subject)}
    if not subjects:
        return
    if row.get('all'):
        for subject in subjects.values():
            run_effects(ctx.on_hit_context(subject), row['effects'])
        return
    labels = {aid: subject.display_name for aid, subject in subjects.items()}
    selected = pick(ctx.engine, ctx.actor, row['key'], row['name'], list(subjects),
                    subject=ctx.actor, labels=labels, optional=False, intent=ctx.intent,
                    prompt=f"{row['name']}: choose one creature that failed its saving throw. "
                           "Only that creature receives the following effect. "
                           + ' '.join(str(e.get('evidence') or '') for e in row['effects']))
    if selected:
        subject = subjects[selected[0]]
        if grant := row.get('gather'):  # one mark from each other failed recipient, only while it fits
            from . import mark_limits

            for other in subjects.values():
                if mark_limits.count(ctx.engine, ctx.actor, subject, grant['mark']) >= mark_limits._cap(ctx.numbers, grant['stacking']):
                    break
                if other is not subject and mark_limits.spend(ctx.engine, ctx.actor, other, grant['mark'], ctx.source):
                    run_effects(ctx.on_hit_context(subject), [grant])
        run_effects(replace(ctx, targets=[subject], target=subject), row['effects'])
