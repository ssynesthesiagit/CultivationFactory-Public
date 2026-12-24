"""Source-owned contraindications for native recovery support.

Public query: exclusion(engine, subject) -> active native ConditionState or None.
Lotus-Root Recovery calls this before consent or payment. Other recovery
consumers may use it without importing the Foundation provider.

An authored typed condition may declare condition_data.recovery_support_exclusion
as 'preserves_corruption'. This means supporting health would preserve that
source's corruption, not merely that the patient is contaminated. Admission
requires both the actual active condition and the same declaration in its
originating owned action's condition effect. Names, damage types, teams and
missing classifications establish nothing. The existing native condition
producer/reducer/expiry own persistence; this query creates no fact ledger.
"""


def exclusion(engine, subject):
    for condition in subject.conditions.values():
        if (condition.data or {}).get('recovery_support_exclusion') != 'preserves_corruption':
            continue
        action = engine.action_catalog.get(condition.source_definition_id)
        if action is None or action.owner_id != condition.source_actor_id:
            continue
        typed = (action.parameters or {}).get('typed') or {}
        if source_declares_exclusion(typed.get('effects') or [], condition.condition_id):
            return condition
    return None


CP = {"resource:core.qi", "resource:core.stamina", "resource:core.resonance"}


def bonus(ctx, row: dict) -> None:
    from .typed_executor import _default_subject, block_healing

    event = getattr(ctx.engine, "_yang_recovery_event", None) or {}
    if event.get("kind") != "temp_hp_gained":
        block_healing(ctx, {**row, "type": "healing"})
        return
    amount = int(ctx.numbers.get("pb") or 0) + int(ctx.numbers.get("key_mod") or 0)
    for subject in _default_subject(ctx, row, harmful=False):
        if subject.entity_id == event.get("subject"):
            ctx.engine._grant_temp_hp(subject, max(0, subject.temporary_hp + amount), ctx.source, ctx.actor.entity_id)


def recovery(engine, event_type: str, kwargs: dict) -> None:
    payload = kwargs.get("payload") or {}
    if event_type == "TEMP_HP_GRANTED" and int(payload.get("after") or 0) > int(payload.get("before") or 0):
        kind = "temp_hp_gained"
        targets = kwargs.get("target_ids") or ()
        amount = int(payload["after"]) - int(payload.get("before") or 0)
    elif event_type == "RESOURCE_GAINED" and payload.get("resource_id") in CP and int(payload.get("gained") or 0) > 0:
        kind, targets = "cp_restored", [kwargs.get("actor_id")]
        amount = int(payload["gained"])
    else:
        return
    from . import typed_reactions

    prior = getattr(engine, "_yang_recovery_event", None)
    try:
        for target_id in targets:
            subject = engine.state.actors.get(target_id)
            if subject is None or not subject.active:
                continue
            engine._yang_recovery_event = {"kind": kind, "subject": target_id}
            typed_reactions.on_creature_event(engine, subject, kind, amount=amount, by=engine.state.actors.get(payload.get("by") or kwargs.get("actor_id")),
                                              source_id=engine._ext_recorded_event.source_definition_id)
    finally:
        engine._yang_recovery_event = prior


def source_declares_exclusion(effects, condition_id):
    """Validate the literal semantic declaration against its real source effect."""
    for effect in effects:
        if not isinstance(effect, dict):
            continue
        if (effect.get('type') == 'condition'
                and 'condition:typed.' + str(effect.get('condition')) == condition_id
                and (effect.get('condition_data') or {}).get('recovery_support_exclusion') == 'preserves_corruption'):
            return True
        for value in effect.values():
            if isinstance(value, list) and source_declares_exclusion(value, condition_id):
                return True
    return False
