"""Native state-event delivery for Gate2 and its Gate3/Gate4 consumers.

The engine's condition, object and resource lifecycle observers receive every
recorded event here, without depending on Gate4's separate controller event
notifications.
"""
from typing import Any

from .control_flow import CheckpointError


def dispatch(engine, event):
    """Deliver a recorded event exactly once; strict nested calls are bounded."""
    depth = getattr(engine, '_state_event_depth', 0)
    if depth >= 8:
        raise CheckpointError('An effect repeated too many times; the action was cancelled.')
    engine._state_event_depth = depth + 1
    try:
        from .hit_settlement import after_damage

        if event.event_type in ("DAMAGE_COMMITTED", "HEALING_APPLIED", "HIT_POINTS_SET", "MAXIMUM_HP_CHANGED"):
            from .wheel_moves import sync
            for key in event.target_ids:
                if key in engine.state.actors:
                    sync(engine, engine.state.actors[key])
        # A committed damage receipt inside a hit waits for that hit's consequences.
        if not (event.event_type == 'DAMAGE_COMMITTED' and after_damage(engine, lambda: _observe(engine, event))):
            try:
                _observe(engine, event)
            except CheckpointError:
                raise
            except Exception as exc:
                raise CheckpointError(f'state_event: {exc}') from exc
    finally:
        engine._state_event_depth = depth


def _observe(engine, event):
    """The engine's state-event observers, in the order they always ran (by module)."""
    from .object_interaction import native_lifecycle
    from .carry import encumbered_applied
    from .item_uses import destroyed_object
    from .turn_uses import clear_old_round
    from .condition_requirements import lost_benefits
    from .typed_executor import reset_on_intent
    from .zones import spent_in_field

    native_lifecycle(engine, event)
    encumbered_applied(engine, event)
    destroyed_object(engine, event)
    clear_old_round(engine, event)
    lost_benefits(engine, event)
    reset_on_intent(engine, event)
    fresh_zero(engine, event)
    spent_in_field(engine, event)
    if event.event_type in ("SAVE_ROLLED", "CONCENTRATION_ENDED") and event.actor_id in engine.state.actors:
        from .typed_reactions import on_event
        subject = engine.state.actors[event.actor_id]
        on_event(engine, {"kind": event.event_type, "actor": subject, "subject": subject, "sequence": event.sequence,
                          "source_id": event.source_definition_id, "ability": event.payload.get("reason", "").rsplit(":", 1)[-1]})


def remember_recorded_event(engine: Any, event: Any) -> None:
    """Shared identity seam for prepared_actions.on_event and extension event dispatch.

    Gate 2 supplies the actual recorded Event to prepared_actions before Gate 4
    dispatches it. Remember it before Ready delivery and again in that delivery's
    finally block: children dispatch their own identity, then the parent resumes
    with its original identity even when Ready appended events or paused.
    Holds one transient reference on the engine; never serialized, never changes
    event bytes or delivery order, and performs no ability behavior.
    """
    engine._ext_recorded_event = event


from typing import Any


def is_retained_update(event_type: str, payload: dict[str, Any]) -> bool:
    """True only for explicitly marked condition/modifier/zone replay upserts."""
    return event_type in ("CONDITION_APPLIED", "MODIFIER_APPLIED", "ZONE_CREATED") and payload.get("retained_instance_update") == 1


def record_zone_update(engine: Any, zone: Any) -> None:
    """Record a retained area's full snapshot without fresh creation subscribers.

    Water Return uses this for relocation; area movement and placement helpers
    can use it for bookkeeping updates without changing identity or lifetime.
    The caller still synchronizes inside effects after changing geometry.
    """
    engine._append_event("ZONE_CREATED", zone.source_definition_id, actor_id=zone.owner_id,
                         payload={"zone": zone.model_dump(mode="json"), "retained_instance_update": 1})


def record_instance_update(engine: Any, holder: Any, kind: str, key: str, item: Any) -> None:
    """Record a changed retained condition/modifier, preserving source and expiry.

    Gate 3 enriches the event with the retained instance's complete snapshot.
    Fresh-application subscribers ignore the documented update marker.
    """
    if kind == "condition":
        event_type = "CONDITION_APPLIED"
        payload = {"condition_id": item.condition_id, "instance_id": key,
                   "stacks": item.stacks, "expires_on": item.expires_on}
    elif kind == "modifier":
        event_type = "MODIFIER_APPLIED"
        payload = {"modifier_id": key, "target_field": item.target_field,
                   "operation": item.operation, "value": item.value,
                   "applies_to": item.applies_to, "expires_on": item.expires_on}
    else:
        raise ValueError(f"Unsupported retained instance kind: {kind}")
    payload["retained_instance_update"] = 1
    engine._append_event(event_type, item.source_definition_id, actor_id=item.source_actor_id,
                         target_ids=(holder.entity_id,), payload=payload)

    # This notification is deliberately separate from fresh-application hooks.
    # An owned benefit can reconcile dependent state when its retained identity
    # becomes active again, without replaying activation, costs or expiry.


# Printed zero-HP notifications
# of dying, death or map removal. Uses pending_damage's immutable HP-before
# receipt and the executor's existing chain deduplication. No owned
# watch/reaction means no events or state changes.
def fresh_zero(engine, event):
    if event.event_type == "HEALING_APPLIED":
        # Healing can enable another genuine transition even within one chain.
        # The ability's own turn/round clocks still govern its reward.
        scope = getattr(engine, "_typed_defeat_chain", None)
        if scope is not None:
            for target_id in event.target_ids:
                target = engine.state.actors.get(target_id)
                if target is not None and target.current_hp > 0:
                    scope["drop"].discard(target_id)
                    scope["own_kill"].discard(target_id)
        return
    if event.event_type != "DAMAGE_COMMITTED":
        return
    from .pending_damage import current
    packet = current(engine)
    if packet is None or packet.hp_before <= 0 or packet.target_id not in event.target_ids:
        return
    target = engine.state.actors.get(packet.target_id)
    if target is None or target.current_hp != 0:
        return
    scope = getattr(engine, "_typed_defeat_chain", None)
    if scope is not None and target.entity_id in scope["drop"]:
        return
    notify(engine, target, event.actor_id, event.source_definition_id, event.payload.get("damage_type"))


def notify(engine, target, attacker_id, source, damage_type):
    from . import typed_executor as te, typed_reactions as tr
    scope = getattr(engine, "_typed_defeat_chain", None) or {"drop": set(), "own_kill": set()}
    if target.entity_id not in scope["drop"]:
        scope["drop"].add(target.entity_id)
        te.run_kill_watches(engine, target)
        tr.on_creature_event(engine, target, "any_drop_to_zero", by=engine.state.actors.get(attacker_id), source_id=source)
    attacker = engine.state.actors.get(attacker_id)
    if attacker is not None and attacker.team_id != target.team_id and target.entity_id not in scope["own_kill"]:
        scope["own_kill"].add(target.entity_id)
        action = engine.action_catalog.get(source)
        # Triggered actions can be compiled only as reaction/passive rows, so
        # they have no catalog entry. Preserve their owned name in the prompt.
        rows = [*(getattr(engine, "typed_reaction_rows", {}) or {}).get(attacker.entity_id, []),
                *(getattr(engine, "typed_passive_rows", {}) or {}).get(attacker.entity_id, [])]
        name = action.display_name if action else next(
            (row.get("name") or row.get("source_name") for row in rows
             if row.get("feature_id") == source), None)
        tr.on_own_event(engine, attacker, target, "own_kill", source_id=source,
                        action_name=name or "Damage", damage_type=damage_type)

