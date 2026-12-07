"""One synchronous ending checkpoint for native and extension effect lifetimes.

All recorded removals and summon departures use ``dispatch`` on Gate2,
including its Gate3/Gate4 subclasses. Deadlines, manual removal and nested
dependent cleanup therefore notify the same event subscribers.

``remove_instance`` is the exact-instance mutation seam. Its detached snapshot
identifies the original source even when the removal is attributed to an expiry
system or a turn boundary. Live subscribers receive it as ``ended_effect``;
condition removals also record it as ``gate3_condition_before`` for the log and
transient replay enrichment. Replay does not invoke these subscribers.
"""
from __future__ import annotations

from typing import Any

ENDING_EVENTS = frozenset({
    "CONDITION_REMOVED", "MODIFIER_REMOVED", "ZONE_REMOVED",
    "CONCENTRATION_ENDED", "SUMMON_DISMISSED",
})
MAX_ENDING_DEPTH = 64
# Gate2Engine.short_rest is the sole rest ending path. Journey short rests load
# the saved encounter's engine and call it too, preserving subscribers and events.
SHORT_REST_EXPIRY = "UNTIL_SHORT_REST"


def ends_at_short_rest(expires_on: Any) -> bool:
    """Whether a recorded condition/modifier lifetime ends at a Short Rest (see SHORT_REST_EXPIRY)."""
    return expires_on == SHORT_REST_EXPIRY


_ORIGINAL_ACTOR = object()


def is_ending_event(engine: Any, event: Any) -> bool:
    """Defeat ends a summon's lifetime without changing its recorded identity.

    Ordinary actor defeats retain their existing observational delivery. A
    destroyed summon uses the same strict cleanup as a dismissed summon while
    keeping its ``ENTITY_DEFEATED`` event and ``destroyed`` status.
    """
    if event.event_type in ENDING_EVENTS:
        return True
    if event.event_type != "ENTITY_DEFEATED":
        return False
    creature = engine.state.actors.get(event.actor_id)
    return creature is not None and creature.summon is not None


def _checkpoint(function: Any, *args: Any) -> Any:
    """A failed cleanup must unwind even through an observational turn hook."""
    from .ext import CheckpointError

    try:
        return function(*args)
    except CheckpointError:
        raise
    except Exception as exc:
        raise CheckpointError(f"Effect ending failed: {exc}") from exc


def remove_instance(engine: Any, holder: Any, kind: str, key: str, source: str, *,
                    actor_id: Any = _ORIGINAL_ACTOR, payload: dict[str, Any] | None = None,
                    expected: Any = None, expiring: bool = False, before_event: Any = None) -> bool:
    """Remove one live instance once, then synchronously finish its subscribers.

    ``expected`` prevents a snapshot sweep from removing a replacement. Only
    deadline callers set ``expiring``: both native and extension clocks offer
    the same strict expiry choice/aftermath hooks before committing the removal.
    A hook that removes/replaces the instance or changes its expiry retains its
    result. Every removal payload identifies the exact removed instance; caller
    metadata (such as a rest checkpoint) augments, never replaces, that identity.
    Manual removals use the same post-removal subscribers, without an
    opportunity to extend a lifetime that is being dispelled or consumed.
    """
    if kind not in {"condition", "modifier"}:
        raise ValueError(f"Unknown effect instance kind: {kind}")
    rows = holder.conditions if kind == "condition" else holder.modifiers
    row = rows.get(key)
    if row is None or (expected is not None and row is not expected):
        return False
    from .ext.forged_exhaustion import protected_exhaustion
    if protected_exhaustion(engine, holder, kind, row, source) is False:
        return False
    if rows.get(key) is not row:
        return False  # an interceptor replaced the instance with a retained remainder
    if expiring:
        from .ext.concentration_duration import expire
        from .ext.summon_policies import dismiss_expired_summon

        pending = engine.__dict__.setdefault("_expiring_effect_instances", set())
        identity = (id(holder), kind, key, id(row))
        if identity in pending:
            return False
        pending.add(identity)
        expiry = row.expires_on
        try:
            _checkpoint(expire, engine, holder, row)
            if rows.get(key) is not row or row.expires_on != expiry:
                return False
            _checkpoint(dismiss_expired_summon, engine, holder, row)
            if rows.get(key) is not row or row.expires_on != expiry:
                return False
        finally:
            pending.discard(identity)
    # Capture provenance before callbacks can alter or replace retained rows.
    ended_effect = row.model_dump(mode="json")
    if kind == "condition":
        from .ext.fact_consent_admission import private_declarations
        from .ext.information_sources import private_information

        hidden = (private_declarations(None, holder), private_information(None, holder))
        concealed = any(str(key) in {str(instance_id) for instance_id in (answer or ())} for answer in hidden)
    else:
        concealed = False
    del rows[key]
    from .ext.effect_durations import expiry_key

    holder.turn_flags.pop(expiry_key(row), None)
    if before_event is not None:
        _checkpoint(before_event)
    identity_key = "instance_id" if kind == "condition" else "modifier_id"
    if payload is None or identity_key not in payload:
        identity = {"instance_id": key, "condition_id": row.condition_id} if kind == "condition" else {"modifier_id": key}
        payload = {**(payload or {}), **identity}
    else:
        # Preserve the caller's event schema when it already identifies the instance.
        payload = {**payload, identity_key: key}
    if kind == "condition":
        payload["gate3_condition_before"] = ended_effect
        if concealed:
            payload["concealed"] = True
    engine._append_event(
        "CONDITION_REMOVED" if kind == "condition" else "MODIFIER_REMOVED", source,
        actor_id=row.source_actor_id if actor_id is _ORIGINAL_ACTOR else actor_id,
        target_ids=(holder.entity_id,), payload=payload, _ended_effect=ended_effect,
    )
    if kind == "condition":
        engine._reconcile_reaction_after_condition_removal(holder, [row])
    return True


def dispatch(engine: Any, event: Any, ended_effect: dict[str, Any] | None = None) -> None:
    """Deliver a recorded ending once, including inside another event/turn hook.

    Subscribers run in their registered priority order, ties in registration
    order; the snapshot is fixed before delivery. Nested endings finish depth
    first before their parent resumes. The exact recorded event and detached
    instance provenance survive any nested log writes. Exceptions and player
    pauses propagate for transaction rollback; an excessive cascade fails the
    action instead of committing with some subscribers silently skipped.

    Ending depth is independent of Gate4's ordinary nested-observation limit.
    Non-ending events emitted by a subscriber retain their nested-only policy.
    """
    if not is_ending_event(engine, event):
        return
    from . import ext

    depth = getattr(engine, "_effect_ending_depth", 0)
    if depth >= MAX_ENDING_DEPTH:
        raise ext.CheckpointError("An effect ending repeated too many times; the action was cancelled.")
    ordinary_depth = getattr(engine, "_ext_event_depth", 0)
    in_event = getattr(engine, "_ext_in_event", False)
    previous_event = getattr(engine, "_ext_recorded_event", None)
    engine._effect_ending_depth = depth + 1
    engine._ext_event_depth = max(1, ordinary_depth)
    engine._ext_in_event = True
    try:
        payload = dict(event.payload or {})
        if ended_effect is not None and "condition_id" in ended_effect:
            payload.setdefault("condition_id", ended_effect["condition_id"])
        kwargs = {"actor_id": event.actor_id, "target_ids": event.target_ids,
                  "source_definition_id": event.source_definition_id,
                  "payload": payload, "originating_event": event,
                  "ended_effect": ended_effect}
        from .ext import (
            ability_lockout, afflictions, ai_restraint, ammunition, area_suppression, attack_defenses,
            attack_reduction, attack_scope, axes_second_pass, benefit_suppression, bound_objects, charm_rules,
            concentration_copies, concentration_duration, concentration_modifiers, condition_lifecycle,
            d20_rewrite, damage_taken_bonus, deferred_hit_state, ends_if_incapacitated, escape_options, exposed,
            field_rules, granted_movement, grapple_parts, grapple_range, guard_broken, hold_escapes, life_state,
            linked_holds, mounts, movement_safety, next_attack_ac, next_attack_damage, next_damage_bonus,
            object_subjects, objects, ongoing_effects, opportunity_attack_mode, placed, prior_event_resources,
            resource_capacity, rider_repeat_groups, riders_shared, spatial_absence, spirit_assets, states,
            summon_policies, system_bookkeeping, temp_hp_grants, thrown_equipment, weapon_roll_penalty,
            yang_recovery,
        )

        def deliver(subscriber):
            # Older observers may use the shared identity seam. Reset it for
            # every subscriber as children can have emitted their own events.
            ext.remember_recorded_event(engine, event)
            _checkpoint(subscriber, engine, event.event_type, kwargs)

        # Every engine event observer, in the order they always ran: the two
        # bookkeeping observers that must see an event first, then by module.
        deliver(prior_event_resources._grant_is_held_in_its_own_event)
        deliver(granted_movement.granted_path_committed)
        deliver(ability_lockout.reused_before)
        deliver(afflictions.remove_companions)
        deliver(ai_restraint.reset_setting_history)
        deliver(ammunition.spend_on_strike)
        deliver(area_suppression.binding_restores)
        deliver(area_suppression.area_ended)
        deliver(attack_defenses.bind_native_roll)
        deliver(attack_reduction.native_reduction)
        deliver(attack_scope.record_roll)
        deliver(axes_second_pass.consume)
        deliver(benefit_suppression.binding_restores)
        deliver(benefit_suppression.concentration_restores)
        deliver(bound_objects._event)
        deliver(charm_rules.after_event)
        deliver(concentration_copies.one_of_a_kind)
        deliver(concentration_duration.concentration_ended)
        deliver(concentration_modifiers.concentration_ended)
        deliver(condition_lifecycle.impose_persistent_companions)
        deliver(condition_lifecycle.end_concentration_on_incapacitation)
        deliver(d20_rewrite.after_rewrite)
        deliver(damage_taken_bonus.rolled)
        deliver(deferred_hit_state.migrate_spent)
        deliver(ends_if_incapacitated.ends_when_incapacitated_or_moves)
        deliver(escape_options._event)
        deliver(exposed.became_hidden)
        deliver(field_rules.destroyed_patch)
        deliver(grapple_parts.reconcile_body_eligibility)
        deliver(grapple_range.moved_out_of_reach)
        deliver(guard_broken.spend)
        deliver(hold_escapes._repeat_save)
        deliver(life_state._events)
        deliver(linked_holds.release_dependents)
        deliver(mounts.on_event)
        deliver(mounts.on_prone_applied)
        deliver(movement_safety.interrupted_movement)
        deliver(next_attack_ac.consume)
        deliver(next_attack_damage.roll_seen)
        deliver(next_damage_bonus.committed)
        deliver(object_subjects.relationship_events)
        deliver(objects._event)
        deliver(ongoing_effects.ongoing_damage_save)
        deliver(opportunity_attack_mode.opportunity_attack_spent)
        deliver(placed.squares_passed_through)
        deliver(resource_capacity.synchronize)
        deliver(rider_repeat_groups.anchor_removed)
        deliver(riders_shared.singleton_temp_hp)
        deliver(spatial_absence.ending)
        deliver(spirit_assets.shared_health)
        deliver(states.end_incapacitated_states)
        deliver(summon_policies.record_summon_duration)
        deliver(system_bookkeeping.record_recovery)
        deliver(temp_hp_grants.end_timed_grant)
        deliver(thrown_equipment.release_on_roll)
        deliver(weapon_roll_penalty.spend_penalty)
        deliver(yang_recovery.recovery)
        _checkpoint(_finish_dependents, engine, event)
    finally:
        engine._effect_ending_depth = depth
        engine._ext_event_depth = ordinary_depth
        engine._ext_in_event = in_event
        engine._ext_recorded_event = previous_event


def _finish_dependents(engine: Any, event: Any) -> None:
    """Native area membership and summon ownership share the ending boundary."""
    if event.event_type == "ZONE_REMOVED":
        from . import zones

        zones.on_zone_removed(engine, str((event.payload or {}).get("zone_id") or ""))
        zones.sync_walls(engine)
        zones.sync_inside(engine, event.source_definition_id)
    elif event.event_type in {"SUMMON_DISMISSED", "ENTITY_DEFEATED"}:
        from . import concentration, zones

        creature = engine.state.actors.get(event.actor_id)
        if creature is None:
            return
        reason = str((event.payload or {}).get("reason") or event.event_type)
        concentration.end_all_copies(engine, creature, reason)
        for zone in list(engine.state.zones.values()):
            profile = zone.trigger_profile
            if zone.active and zone.owner_id == creature.entity_id and (
                    profile.get("ends_with_owner") or profile.get("follows_owner")):
                zones.remove(engine, zone, reason)
        # Derived aura zones are no longer supplied once their owner leaves;
        # remove their persisted inside effects at this same boundary.
        zones.sync_inside(engine, event.source_definition_id, removals_only=True)
    elif event.event_type in {"CONDITION_REMOVED", "MODIFIER_REMOVED", "CONCENTRATION_ENDED"}:
        from . import zones

        # An aura supplied by a pure provider can disappear when its enabling
        # effect ends, without ever having a stored ZoneState to remove. This
        # only prunes obsolete membership: recreating a still-valid but missing
        # effect here would immediately undo intentional suppression/removal.
        zones.sync_inside(engine, event.source_definition_id, removals_only=True)
