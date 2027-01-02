"""Holding Concentration techniques by Realm. The default capacity is cultivation_level:
the Bible's count by CL (1 to 10 techniques, from combat/rules/concentration.json). Starting a new technique at
the limit ends the oldest. Unlimited remains an explicitly selectable rules mode (capacity "unlimited"), not the default.

A damaging hit still calls for one Concentration save, and a failure ends only the
most recently started technique. Overflow in the cultivation_level mode ends the oldest. The compiler seals the rules
from combat/rules/concentration.json in new bundles; older bundles without a sealed contract fall back to the original
CL1/5/10/15/20 ceilings of 1/2/3/4/5, and their saved fights are unchanged.

The engine's own ``actor.concentration`` stays the most recent one (every check that reads it keeps working); the older
ones are held as conditions (HELD, data "held": the ConcentrationState), applied and removed through the engine's evented
methods, so a saved fight replays them with no change to the saved state. gate2_engine._start_concentration holds the
current one before starting another, and _end_concentration brings the most recent held one back when the current one
ends.

The same technique may be held more than once. Every copy has its own start (ConcentrationState
started_sequence, the sequence of its CONCENTRATION_STARTED event), and what a copy made is told apart from another copy's
of the same technique by when it was made -- an effect belongs to the newest copy that had begun by then -- so ending one
copy takes its own zone, conditions, modifiers and no other's (a Darkness that is still up keeps its own). A buff on a
creature does not stack across copies: the newer one's effect replaces the older's same effect on that creature (supersede); copies aimed at different creatures or areas all stay.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from rule_files import rule_json
from .gate2_runtime_models import ConcentrationState

HELD = "condition:typed.concentration_held"
_RULES = Path(__file__).resolve().parent / "rules" / "concentration.json"
_LEGACY_RULES = {"capacity": "cultivation_level", "limits_by_cl": [[1, 1], [5, 2], [10, 3], [15, 4], [20, 5]]}


def rules() -> dict[str, Any]:
    return rule_json(_RULES)


def limit_for_cl(cl: int, configured: dict[str, Any] | None = None) -> int | None:
    """Configured capacity, or None for unlimited; no numeric sentinel or stored infinity."""
    configured = rules() if configured is None else configured
    if configured.get("capacity") == "unlimited":
        return None
    best = 1
    for lowest, count in configured.get("limits_by_cl") or [[1, 1]]:
        if int(cl) >= int(lowest):
            best = int(count)
    return max(configured.get("linked", 1), best)


def rules_for_bundle(bundle: dict[str, Any]) -> dict[str, Any]:
    """Sealed admission rules shared by combat and prefight; absent means legacy CL caps.

    Used by limit() and CombatService. Never consult today's mutable rules for a
    previously compiled bundle, or modify the bundle or its sealed snapshot.
    """
    return bundle.get("concentration_rules") or _LEGACY_RULES


def _spare_rule(actor: Any) -> dict[str, Any] | None:
    """{"spare_concentration": {"name", "resource_id", "max_cost", "max_minutes", "upkeep"}}: one more held than usual, when none of
    them costs more than that or lasts longer; while it is used, "upkeep" at the start of each turn."""
    from .typed_executor import condition_rules

    return next((row["spare_concentration"] for row in condition_rules(actor) if "spare_concentration" in row), None)


def _fits_spare(engine: Any, actor: Any, source_id: str, rule: dict[str, Any]) -> bool:
    action = (getattr(engine, "action_catalog", {}) or {}).get(source_id)
    if action is None:
        return False
    typed = (action.parameters or {}).get("typed") or {}
    length = typed.get("duration") or {}
    short = length.get("kind") == "rounds" or length.get("kind") == "minutes" and (length.get("amount") or 1) <= rule["max_minutes"]
    from .activation_settlement import profile
    return short and profile(engine, actor, action)["qi_powered"] and dict(action.costs).get(rule["resource_id"], 0) <= rule["max_cost"]


def upkeep(engine: Any, actor: Any, *, failed: bool = False) -> bool:
    """Pay for the spare slot or end one copy. A failed save costs both copies, or just one while upkeep is waived."""
    rule = _spare_rule(actor)
    if rule is None or len(sources(actor)) <= limit(engine, actor, spare=False):
        return False
    from .event_filters import _in_state
    from .save_context import pick

    waived = rule.get("free_while") and _in_state(engine, actor, actor, rule["free_while"])
    if failed and not waived:
        end_held(engine, actor, held(actor)[-1][0], "FAILED_DAMAGE_CHECK")
        return False
    if waived and not failed:
        return False
    covered = sources(actor)[-2:]
    options = [*(["pay"] if not failed and engine._can_pay(actor, [(rule["resource_id"], rule["upkeep"])]) else []), *covered]
    chosen = pick(engine, actor, "spare_concentration", rule["name"], options, subject=actor, optional=False, preferred=options[:1],
                  labels={"pay": f"Spend {rule['upkeep']} Qi and keep them all", **{source: f"End {_name(engine, source)}" for source in covered}},
                  trigger="Failed Concentration save" if failed else f"{rule['name']}: your turn begins")
    if chosen[0] == "pay":
        engine._spend_resource(actor, rule["resource_id"], rule["upkeep"], sources(actor)[-1])
        return False
    started = next(state.started_sequence for state in (*(state for _iid, state in held(actor)), actor.concentration)
                   if state and state.source_definition_id == chosen[0])
    end_copy(engine, actor, started, "FAILED_DAMAGE_CHECK" if failed else "DISMISSED")
    return True


def linked(engine, actor):
    return any(b["actor_id"] == actor.entity_id and rules_for_bundle(b).get("linked")
               for b in getattr(engine, "typed_bundle_documents", ()) or ())


def limit(engine: Any, actor: Any, starting: str | None = None, *, spare: bool = True) -> int:
    """Integer admission bound for the locked engine's next activation.

    In unlimited mode (an explicitly selected rules mode, not the default) the next technique always fits: the bound
    is the current count plus one (at least two to select the engine's hold-current path).
    It is recomputed for every admission, never a large fixed cap or saved value.
    The compiler seals the capacity rules in each new bundle. Old bundles without
    that snapshot retain their CL ceiling; uncompiled legacy fighters retain one.
    Companions use their owner's snapshot when they have no bundle of their own.
    A fighter without a Factory bundle (sealed samples, roster opponents) keeps one slot.
    Built-in fights with no compiled bundles are the sealed sample fights: they keep their original one slot (round 18
    reconcile, sealed Gate 2 / Gate 5.1 replays).
    """
    bundles = getattr(engine, "typed_bundle_documents", ()) or ()
    if not bundles:
        return 1
    bundle = next((row for row in bundles if row.get("actor_id") == actor.entity_id), None)
    if bundle is None and getattr(actor, "owner_id", None):
        bundle = next((row for row in bundles if row.get("actor_id") == actor.owner_id
                       and row.get("concentration_rules")), None)
        if bundle is None:
            return 1
    if bundle is None:
        return 1  # a sealed sample / roster fighter without a Factory bundle keeps one slot, also in mixed fights
    configured = rules_for_bundle(bundle)
    capacity = limit_for_cl(int(bundle.get("cl") or 1), configured)
    if capacity is not None:
        # One technique of this Aspect takes no slot (rule key "free_concentration").
        from .typed_executor import condition_rules
        from .typed_reactions import _aspect

        held_aspects = {_aspect(technique_of(engine, source)) for source in (*sources(actor), *([starting] if starting else []))}
        capacity += sum(rule.get("free_concentration") in held_aspects for rule in condition_rules(actor))
        extra = _spare_rule(actor) if spare else None
        if extra and all(_fits_spare(engine, actor, source, extra) for source in (*sources(actor), *([starting] if starting else []))) \
                and technique_of(engine, starting or "") not in {technique_of(engine, source) for source in sources(actor)}:  # not the same one twice
            capacity += 1
        capacity += sum(rule.get("more_concentration", 0) for rule in condition_rules(actor))
    return max(2, len(sources(actor)) + 1) if capacity is None else capacity


def unbroken(actor: Any, state: Any, reason: str) -> bool:
    """A rule ``unbroken_concentration``: nothing done to its holder ends what it concentrates on (true), or this one copy (whose number the
    rule's state holds). It can still let go, begin another beyond its limit, or die."""
    from .typed_executor import condition_rule_instances

    return reason in BREAKS and any(row.get("unbroken_concentration") is True or row.get("unbroken_concentration") and (held.data or {}).get("holds") == state.started_sequence
                                    for held, row in condition_rule_instances(actor))


def spared(engine: Any, actor: Any, reason: str) -> bool:
    """Whether the newest it concentrates on can't be broken: then the next newest that can goes instead (all of them as it falls)."""
    if not unbroken(actor, actor.concentration, reason):
        return False
    weak = [iid for iid, state in reversed(held(actor)) if not unbroken(actor, state, reason)]
    for iid in weak if reason == "DYING" else weak[:1]:
        end_held(engine, actor, iid, reason)
    return True


def pressed(engine: Any, actor: Any) -> bool:
    """A rule ``concentration_dc`` "damage" on it: this one save is against all the damage, not half, and a failure ends all it holds."""
    from .typed_executor import condition_rule_instances

    found = next((held for held, row in condition_rule_instances(actor) if row.get("concentration_dc") == "damage"), None)
    if found:
        _drop_condition(engine, actor, found.instance_id, found.source_definition_id, "CONSUMED")
    return bool(found)


def selection_limit(cl: int, maximum_picks: int, configured: dict[str, Any] | None = None) -> int:
    """Effective concentration allowance for a separately bounded selection menu.

    Used by CombatService's prefight setup; unlimited concentration does not
    remove that menu's independent maximum number of pre-cast buffs.
    Pass the bundle's sealed rules to keep selection consistent with combat.
    """
    capacity = limit_for_cl(cl, configured)
    return maximum_picks if capacity is None else capacity


def held(actor: Any) -> list[tuple[str, Any]]:
    """The older ones it still holds, oldest first: (condition instance id, ConcentrationState)."""
    rows = [(iid, ConcentrationState.model_validate((condition.data or {}).get("held") or {}))
            for iid, condition in actor.conditions.items() if condition.condition_id == HELD and (condition.data or {}).get("held")]
    return sorted(rows, key=lambda row: row[1].started_sequence)


def sources(actor: Any) -> list[str]:
    return [*(state.source_definition_id for _iid, state in held(actor)), *([actor.concentration.source_definition_id] if actor.concentration else [])]


def concentrating_on(actor: Any, source_id: Any) -> bool:
    """Whether it still concentrates on this technique, the current one or one it holds."""
    return bool(source_id) and str(source_id) in sources(actor)


def technique_of(engine: Any, source_id: str) -> str:
    """The technique behind an action: its options and augmented variants ("Darkness + Directional Darkness") are the same
    technique as the ability itself, so casting one again re-shapes it rather than holding a second."""
    action = (getattr(engine, "action_catalog", {}) or {}).get(source_id)
    parameters = (getattr(action, "parameters", None) or {}) if action is not None else {}
    typed = parameters.get("typed") or {}
    return str(typed.get("option_of") or typed.get("source") or source_id)


def free_slot(engine: Any, actor: Any) -> bool:
    return len(sources(actor)) < limit(engine, actor)


def _name(engine: Any, source_id: str) -> str:
    action = (getattr(engine, "action_catalog", {}) or {}).get(source_id)
    return getattr(action, "display_name", None) or source_id


def hold_current(engine: Any, actor: Any) -> None:
    """Keep the current one going beside the next (always followed at once by a new CONCENTRATION_STARTED)."""
    state = actor.concentration
    if state is None:
        return
    engine._apply_condition(actor, HELD, state.source_definition_id, actor.entity_id, expires_on="UNTIL_REMOVED",
                            data={"held": state.model_dump(mode="json"), "label": f"Concentrating: {_name(engine, state.source_definition_id)}"})
    actor.concentration = None


def _drop_condition(engine: Any, actor: Any, instance_id: str, source_id: str, reason: str) -> None:
    condition = actor.conditions.get(instance_id)
    if condition is not None:
        engine._remove_condition_instance(actor, instance_id, source_id, actor_id=actor.entity_id,
            payload={"condition_id": condition.condition_id, "instance_id": instance_id, "reason": reason}, expected=condition)


def copies(actor: Any, source: str, ending: int | None = None) -> list[int]:
    """When each copy of this technique that it concentrates on began (the current one, the ones it holds, and ``ending``,
    the copy that is being ended and is no longer either), oldest first."""
    starts = {state.started_sequence for _iid, state in held(actor) if state.source_definition_id == source}
    if actor.concentration is not None and actor.concentration.source_definition_id == source:
        starts.add(actor.concentration.started_sequence)
    if ending is not None:
        starts.add(int(ending))
    return sorted(starts)


def made_at(row_id: str, row: Any) -> int | None:
    """The event sequence a condition or modifier was made at: a condition says so (applied_sequence); a modifier's id ends
    in it (engine._add_modifier files it as ``modifier:<source>:<holder>:<sequence>``)."""
    stamp = getattr(row, "applied_sequence", None)
    if stamp is not None:
        return int(stamp)
    tail = str(row_id).rsplit(":", 1)[-1]
    return int(tail) if tail.isdigit() else None


def owner_copy(sequence: int | None, starts: list[int]) -> int | None:
    """Which copy made something at this event sequence: the newest one that had begun by then (one of unknown age is the
    newest copy's)."""
    if not starts:
        return None
    if sequence is None:
        return starts[-1]
    return max((start for start in starts if start <= sequence), default=starts[0])


def _made_by(sequence: int | None, ending: int | None, starts: list[int]) -> bool:
    """Whether what was made at ``sequence`` goes when the copy that began at ``ending`` ends. With one copy of the
    technique (or no start given) it is all of that technique's."""
    return ending is None or len(starts) < 2 or owner_copy(sequence, starts) == ending


def of_technique(engine: Any, made_by: str, source: str) -> bool:
    """Whether what lasts as long as the concentration on ``source`` was made by it, or by a button it gives while it runs
    (to its user or to others). A button that is a Concentration of its own holds its own."""
    from .blessings import PREFIX

    if made_by == source or made_by.startswith(f"{PREFIX}{source}."):
        return True
    action = engine.action_catalog.get(made_by)
    typed = (action.parameters or {}).get("typed") or {} if action is not None else {}
    return bool(typed) and not (typed.get("duration") or {}).get("concentration") and technique_of(engine, made_by) == technique_of(engine, source)


def end_conditions(engine: Any, actor: Any, source: str, ending: int | None, reason: str) -> None:
    """Take off the conditions that last as long as this copy does (expires_on CONCENTRATION_END), wherever they are filed;
    another copy of the same technique keeps its own."""
    starts = copies(actor, source, ending)
    for other in list(engine.state.actors.values()):
        for iid, row in list(other.conditions.items()):
            if row.expires_on == "CONCENTRATION_END" and of_technique(engine, row.source_definition_id, source) and _made_by(made_at(iid, row), ending, starts) \
                    or other is actor and ending and (row.data or {}).get("holds") == ending and (row.data.get("rule") or {}).get("unbroken_concentration") == "held":
                engine._remove_condition_instance(other, iid, source, actor_id=actor.entity_id,
                    payload={"instance_id": iid, "reason": reason}, expected=row)


def end_modifiers(engine: Any, actor: Any, source: str, reason: str, ending: int | None = None) -> None:
    """Take off the modifiers that last as long as this concentration does (expires_on CONCENTRATION_END), wherever they are
    filed. The engine's own _end_concentration removes the conditions and leaves these, so a "+2 AC while you concentrate"
    or a stat penalty stamped for the concentration stayed on for the rest of the fight. ``ending`` is the start of the
    copy that ends: another copy of the same technique keeps its own."""
    starts = copies(actor, source, ending)
    for other in list(engine.state.actors.values()):
        for mid, row in list(other.modifiers.items()):
            if row.expires_on == "CONCENTRATION_END" and of_technique(engine, row.source_definition_id, source) and _made_by(made_at(mid, row), ending, starts):
                engine._remove_modifier_instance(other, mid, source, actor_id=actor.entity_id,
                    payload={"modifier_id": mid, "reason": reason}, expected=row)


def end_summons(engine: Any, actor: Any, source: str, reason: str) -> None:
    """A Concentration summon leaves with its technique -- unless another copy of that technique still holds it (there is
    one Painted Beast however many times it was called)."""
    if getattr(engine, "summon_records", None) and not concentrating_on(actor, source):
        from . import summons

        summons.on_concentration_end(engine, actor, source, reason)


def _same_effect(row: Any, new: Any) -> bool:
    """The same modifier field and operation, or the same condition carrying the same rule."""
    if hasattr(row, "modifier_id"):
        return (row.target_field, row.operation) == (new.target_field, new.operation)
    return (row.condition_id, (row.data or {}).get("rule")) == (new.condition_id, (new.data or {}).get("rule"))


def supersede(engine: Any, event: Any) -> None:
    """A newer copy's effect replaces an older copy's same effect on the same creature: the same buff does not stack.
    Called for each MODIFIER_APPLIED / CONDITION_APPLIED event; only an effect that lasts as long as its
    Concentration (CONCENTRATION_END) of a technique held more than once is looked at. The older copy stays held: it may
    still hold other creatures or an area."""
    holder = engine.state.actors.get(event.target_ids[0]) if event.target_ids else None
    if holder is None:
        return
    payload = event.payload or {}
    modifier = event.event_type == "MODIFIER_APPLIED"
    rows = holder.modifiers if modifier else holder.conditions
    new_id = payload.get("modifier_id" if modifier else "instance_id")
    new = rows.get(new_id)
    if new is None or new.expires_on != "CONCENTRATION_END":
        return
    source = new.source_definition_id
    for caster in engine.state.actors.values():
        starts = copies(caster, source)
        if len(starts) < 2:
            continue
        newest = owner_copy(made_at(new_id, new), starts)
        for row_id, row in list(rows.items()):
            if row is new or row.source_definition_id != source or row.expires_on != "CONCENTRATION_END" \
                    or owner_copy(made_at(row_id, row), starts) == newest or not _same_effect(row, new):
                continue
            if modifier:
                engine._remove_modifier_instance(holder, row_id, source, actor_id=caster.entity_id,
                    payload={"modifier_id": row_id, "reason": "SUPERSEDED"}, expected=row)
            else:
                engine._remove_condition_instance(holder, row_id, source, actor_id=caster.entity_id,
                    payload={"condition_id": row.condition_id, "instance_id": row_id, "reason": "SUPERSEDED"}, expected=row)


def end_held(engine: Any, actor: Any, instance_id: str, reason: str, *, retain_zone: bool = False) -> None:
    """End a held copy and its dependent effects through events.

    retain_zone defaults to False. Paid persistence controls can retain its
    area while ending only this copy; they must provide independent expiry.
    """
    condition = actor.conditions.get(instance_id)
    if condition is None:
        return

    state = ConcentrationState.model_validate((condition.data or {}).get("held") or {})
    if unbroken(actor, state, reason):
        return
    source = state.source_definition_id
    _drop_condition(engine, actor, instance_id, source, reason)
    if not retain_zone and state.zone_id and state.zone_id in engine.state.zones:
        from .zones import remove
        remove(engine, engine.state.zones[state.zone_id], reason)
    end_conditions(engine, actor, source, state.started_sequence, reason)
    # The shared CONCENTRATION_ENDED subscribers remove this copy's modifiers,
    # just as they do for the current copy.
    end_summons(engine, actor, source, reason)
    # held: true tells the reducer (gate3_reducer) to keep the current concentration.
    engine._append_event("CONCENTRATION_ENDED", source, actor_id=actor.entity_id,
                         payload={"reason": reason, "started_sequence": state.started_sequence, "held": True})


def end_copy(engine: Any, actor: Any, started_sequence: int, reason: str, *, retain_zone: bool = False) -> None:
    """End exactly one current or held activation through persisted events.

    Shared by Aegis dismissal and Persistent Darkness conversion. retain_zone
    detaches an area before ending Concentration when an ability pays to keep it;
    callers must supply that area's independent expiry. Other copies stay intact.
    """
    current = actor.concentration
    if current is not None and current.started_sequence == started_sequence:
        if retain_zone:
            current.zone_id = None
        engine._end_concentration(actor, reason)
        return
    for instance_id, state in held(actor):
        if state.started_sequence == started_sequence:
            end_held(engine, actor, instance_id, reason, retain_zone=retain_zone)
            return

def is_recipient_effect(row: Any) -> bool:
    """Whether a row grants a bearer effect rather than tracking an activation.

    Held states, duration deadlines, detached kept-row records and recipient
    rosters remain while sibling bearers use the activation. Shared by recipient
    removal and load accounting; hidden alone does not mean bookkeeping.
    """

    data = getattr(row, "data", {}) or {}
    return (getattr(row, "condition_id", "") not in (HELD, DEADLINE)
            and not isinstance(data.get("kept"), dict)
            and not (isinstance(data.get("recipients"), list) and "started" in data))


def end_recipient(engine: Any, caster: Any, source: str, bearer: Any, reason: str,
                  *, applied_sequence: int | None = None) -> None:
    """End one recipient's effects from one activation through removal events.

    The grant's applied_sequence selects the current/held copy that made it;
    absent that anchor, the newest matching recipient row selects the copy.
    Other recipients and copies, including detached persistence, remain. Release
    that concentration only when its last recipient leaves. Held states, deadlines,
    persistence records and caster roster markers (data recipients plus started)
    track the activation and are not recipient effects;
    their ordinary concentration cleanup runs when the copy ends. No saved
    fields or ability identifiers are introduced by this helper.
    """

    starts = copies(caster, source) if caster is not None else []
    detached = [(iid, row) for iid, row in (caster.conditions.items() if caster is not None else ())
                if row.source_definition_id == source and isinstance((row.data or {}).get("kept"), dict)]
    kept_by = {(holder, iid): int(record.data["started"])
               for _record_id, record in detached for kind in ("conditions", "modifiers")
               for holder, iid in record.data["kept"].get(kind, [])}

    def effect(row: Any) -> bool:
        return (row.source_definition_id == source
                and (caster is None or row.source_actor_id == caster.entity_id)
                and is_recipient_effect(row))

    rows = [(iid, row) for iid, row in (*bearer.conditions.items(), *bearer.modifiers.items()) if effect(row)]
    if applied_sequence is None:
        applied_sequence = max((made_at(iid, row) or 0 for iid, row in rows), default=0)
    anchor = next(((iid, row) for iid, row in rows if made_at(iid, row) == applied_sequence), None)
    ending = kept_by.get((bearer.entity_id, anchor[0])) if anchor else None
    if ending is None:
        ending = max((start for start in starts if start <= applied_sequence), default=None)

    def owned(iid: str, row: Any) -> bool:
        if not effect(row):
            return False
        detached_start = kept_by.get((row.target_id, iid))
        if detached_start is not None:
            return detached_start == ending
        if starts or detached:
            return ending in starts and owner_copy(made_at(iid, row), starts) == ending
        return True

    for iid, row in list(bearer.conditions.items()):
        if owned(iid, row):
            engine._remove_condition_instance(bearer, iid, source, actor_id=row.source_actor_id, expected=row,
                                              payload={"condition_id": row.condition_id, "instance_id": iid, "reason": reason})
    for mid, row in list(bearer.modifiers.items()):
        if owned(mid, row):
            del bearer.modifiers[mid]
            engine._append_event("MODIFIER_REMOVED", source, actor_id=row.source_actor_id,
                                 target_ids=(bearer.entity_id,), payload={"modifier_id": mid, "reason": reason})
    if ending is not None and not any(owned(iid, row) for actor in engine.state.actors.values()
                                     for iid, row in (*actor.conditions.items(), *actor.modifiers.items())):
        end_copy(engine, caster, ending, reason)
        # Held-copy endings do not publish CONCENTRATION_ENDED; clean their
        # timers explicitly, and release detached tracking after its last bearer.
        for iid, row in list(caster.conditions.items()):
            if row.condition_id == DEADLINE and row.data.get("started_sequence") == ending:
                remove(engine, caster, iid)
        for record_id, record in detached:
            if int(record.data["started"]) == ending:
                for holder_id, iid in record.data["kept"].get("conditions", []):
                    holder = engine.state.actors.get(holder_id)
                    if holder is not None and iid in holder.conditions:
                        _drop_condition(engine, holder, iid, source, reason)
                _drop_condition(engine, caster, record_id, source, reason)


def resume_latest(engine: Any, actor: Any) -> None:
    """The current one ended: the most recent it holds becomes the current one again."""
    rows = held(actor)
    if actor.concentration is not None or not rows:
        return
    instance_id, state = rows[-1]
    _drop_condition(engine, actor, instance_id, state.source_definition_id, "RESUMED")
    actor.concentration = state
    engine._append_event("CONCENTRATION_STARTED", state.source_definition_id, actor_id=actor.entity_id, payload={"reason": "RESUMED"})


MODE = "condition:typed.concentration_mode"
BREAKS = {"FAILED_DAMAGE_CHECK", "FAILED_SAVE", "SEALED", "INCAPACITATED", "DYING"}  # what others do to it


def save_contributions(engine: Any, actor: Any, *, reasons=None,
                       owed_sequence: int | None = None) -> set[str]:
    """Collect unsimplified Concentration save contributions, consuming 'next' rows.

    The native save caller passes this set through roll_context.save_modes to
    cancel opposing modes only after ordinary conditions and checkpoints contribute.
    No contributions returns an empty set and preserves ordinary save behavior.

    ``owed_sequence`` is the event sequence at which this save became due (the
    damage that caused it). A one-use ("next") mode applied later belongs to the
    next save, so it is neither applied nor consumed here; ongoing modes are not
    affected. None keeps the historical behaviour for callers with no such clock.
    """
    modes, used = set(), []

    def after_the_save(condition: Any, rule: dict[str, Any]) -> bool:
        if owed_sequence is None or not rule.get("next"):
            return False
        applied = getattr(condition, "applied_sequence", None)
        return applied is not None and int(applied) > int(owed_sequence)

    def describe(condition, mode):
        if reasons is None:
            return
        from .roll_reasons import source, effect_name
        owner = engine.state.actors.get(condition.source_actor_id)
        reasons.append(source(engine, mode,
            effect=effect_name(engine, condition.source_definition_id, 'Concentration effect'),
            owner=owner, why='on saving throws to maintain Concentration'))

    for instance_id, condition in actor.conditions.items():
        rule = ((condition.data or {}).get("rule") or {}) if condition.condition_id == MODE else {}
        if rule.get("concentration_mode") in ("ADVANTAGE", "DISADVANTAGE"):
            if after_the_save(condition, rule):
                continue
            modes.add(rule["concentration_mode"])
            describe(condition, rule["concentration_mode"])
            if rule.get("next"):
                used.append(instance_id)
    for instance_id in used:
        _drop_condition(engine, actor, instance_id, str(actor.conditions[instance_id].source_definition_id), "CONSUMED")
    # Damage from the side of whoever set the condition (Formations, Suppressing Vein: "Hostile creatures inside the array have
    # Disadvantage on Constitution saving throws made to maintain Concentration caused by damage from your allies"): the
    # damager is the creature whose action is being resolved.
    intent = getattr(engine, "_active_intent", None)
    damager = engine.state.actors.get(intent.actor_id) if intent is not None else None
    from .typed_executor import is_active_typed_condition

    for condition in actor.conditions.values():
        rule = ((condition.data or {}).get("rule") or {}) if is_active_typed_condition(condition) else {}
        mode = rule.get("concentration_vs_allies_of_source")
        setter = engine.state.actors.get(condition.source_actor_id) if mode in ("ADVANTAGE", "DISADVANTAGE") else None
        if setter is not None and damager is not None and damager.entity_id != actor.entity_id and damager.team_id == setter.team_id:
            modes.add(mode)
            describe(condition, mode)
    from .typed_executor import condition_rules, condition_rule_instances

    # A condition whose own rule presses Concentration (Sickened: combat/rules/typed_conditions.json).
    for condition, row in condition_rule_instances(actor):
        mode = row.get("concentration_mode")
        if mode not in ("ADVANTAGE", "DISADVANTAGE") or after_the_save(condition, row):
            continue
        modes.add(mode)
        if reasons is not None:
            describe(condition, mode)
    return modes


def steady(actor: Any, kinds: list[Any]) -> bool:
    """A condition rule ``unshaken_by``: damage of these types alone ("any": no damage at all) threatens its Concentration."""
    from .typed_executor import condition_rules

    return any(rule.get("unshaken_by") == "any" or {str(kind).lower() for kind in kinds} <= set(rule.get("unshaken_by") or ()) for rule in condition_rules(actor)) \
        or all(unbroken(actor, state, "FAILED_DAMAGE_CHECK") for state in (actor.concentration, *(state for _iid, state in held(actor))))


def end_all_held(engine: Any, actor: Any, reason: str) -> None:
    for instance_id, _state in held(actor):
        end_held(engine, actor, instance_id, reason)


def break_fragile(engine, actor):
    """Any damage ends each fragile copy, including those maintained behind the latest one."""
    copies = [state for _, state in held(actor)]
    if actor.concentration:
        copies.append(actor.concentration)
    for state in copies:
        action = engine.action_catalog.get(state.source_definition_id)
        if action and action.parameters.get("fragile"):
            end_copy(engine, actor, state.started_sequence, "DAMAGED")


def end_all_copies(engine: Any, actor: Any, reason: str) -> None:
    """End the departing/replaced owner's current set of copies exactly once.

    Ending the current copy can resume a held one, so capture their identities
    before delivering any callbacks. A callback must not restart Concentration
    on an owner whose lifetimes are being discarded. Reject that transaction
    instead of draining an unbounded stream of newly created copies.
    """
    starts = ([actor.concentration.started_sequence] if actor.concentration else [])
    starts.extend(state.started_sequence for _iid, state in reversed(held(actor)))
    for started_sequence in starts:
        end_copy(engine, actor, started_sequence, reason)
    if actor.concentration is not None or held(actor):
        from .control_flow import CheckpointError

        raise CheckpointError("Concentration restarted while its owner was leaving or being replaced; the action was cancelled.")







def one_of_a_kind(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    if event_type not in ("MODIFIER_APPLIED", "CONDITION_APPLIED"):
        return

    supersede(engine, engine.events[-1])




DEADLINE = "condition:typed.concentration_deadline"


def deadline_history(event: dict[str, Any], events: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Hide this plug-in's timer, including legacy and transient journal rows.

    This is a presentation adapter only: it never changes stored events or the
    reducer's transient reconstruction. Real Concentration effects stay visible.
    """
    if event.get("event_type") in {"CONDITION_APPLIED", "CONDITION_REMOVED"} and (
            event.get("payload") or {}).get("condition_id") == DEADLINE:
        return {"history_hidden": True}
    return None


def deadline_description(engine: Any, holder: Any, row: dict[str, Any], data: dict[str, Any]) -> dict[str, str] | None:
    if row.get("condition_id") != DEADLINE:
        return None
    return {"text": "Tracks the maximum duration of this copy of a Concentration technique. When due, that copy and its dependent effects end.",
            "handling": "The table ends this copy automatically at its deadline or when its Concentration ends."}


def remove(engine, actor, iid):
    row = actor.conditions.get(iid)
    if row is not None:
        engine._remove_condition_instance(actor, iid, row.source_definition_id, actor_id=actor.entity_id,
            payload={"condition_id": row.condition_id, "instance_id": iid}, expected=row)


def limit_duration(ctx: Any, effect_row: dict[str, Any]) -> None:
    """Shared application path for the explicit effect and the new-bundle hook."""
    from .typed_executor import duration_expiry

    current = ctx.actor.concentration
    if current is None or current.source_definition_id != ctx.source:
        return
    if any(row.condition_id == DEADLINE and row.data.get("started_sequence") == current.started_sequence
           for row in ctx.actor.conditions.values()):
        return
    deadline = duration_expiry(ctx.engine, ctx.typed.get("duration") or {})
    if not deadline or deadline == "UNTIL_REMOVED":
        return
    ctx.engine._apply_condition(ctx.actor, DEADLINE, ctx.source, ctx.actor.entity_id,
                                expires_on=deadline, data={"started_sequence": int(current.started_sequence),
                                "hidden": True})


def timed_copy(ctx: Any) -> None:
    """New contracts enforce each copy's rounds/minutes through the shared slot clock."""
    duration = ctx.typed.get("duration") or {}
    if not duration.get("concentration") or duration.get("kind") not in {"rounds", "minutes"}:
        return
    bundle = next((row for row in getattr(ctx.engine, "typed_bundle_documents", ()) or ()
                   if row.get("actor_id") == ctx.actor.entity_id), None)
    if "capacity" in (bundle or {}).get("concentration_rules", {}):
        limit_duration(ctx, {})


def concentration_ended(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    if event_type != "CONCENTRATION_ENDED":
        return
    actor = engine.state.actors.get(kwargs.get("actor_id"))
    if actor is None:
        return
    started = (kwargs.get("payload") or {}).get("started_sequence")
    for iid, row in list(actor.conditions.items()):
        if row.condition_id == DEADLINE and row.data.get("started_sequence") == started:
            remove(engine, actor, iid)


def expire(engine: Any, owner: Any, row: Any) -> None:
    if getattr(row, "condition_id", None) != DEADLINE:
        return
    started = row.data.get("started_sequence")
    if started is not None:
        # The shared ending dispatcher delivers the normal subscribers for
        # current and held copies, including when a turn hook reaches this timer.
        end_copy(engine, owner, int(started), "DURATION_ENDED")


def end_modifiers_on_ended(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    if event_type != "CONCENTRATION_ENDED":
        return
    event = kwargs.get("originating_event")
    source = kwargs.get("source_definition_id") or getattr(event, "source_definition_id", "")
    payload = kwargs.get("payload") or {}
    if payload.get("zone_persists") or not source:
        return
    actor = engine.state.actors.get(kwargs.get("actor_id") or getattr(event, "actor_id", None))
    if actor is None:
        return
    started = payload.get("started_sequence")
    end_modifiers(engine, actor, str(source), str(payload.get("reason") or "CONCENTRATION_ENDED"),
                                int(started) if started is not None else None)
    if payload.get("reason") == "FAILED_DAMAGE_CHECK":
        from .typed_reactions import on_event

        on_event(engine, {"kind": "concentration_failed", "actor": actor, "subject": actor, "source_id": source})

