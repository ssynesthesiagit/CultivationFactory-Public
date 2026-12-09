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

from .history_feed import note
from .ext.needle import ask, checkpoint_id, CHOICE
from .ext.benefit_suppression import suppress
from .observer_information import stored_power, protected_power, catalog_action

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
    from .control_flow import CheckpointError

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
    from .typed_executor import protected_exhaustion
    if protected_exhaustion(engine, holder, kind, row, source) is False:
        return False
    if rows.get(key) is not row:
        return False  # an interceptor replaced the instance with a retained remainder
    if expiring:
        from .concentration import expire
        from .summons import dismiss_expired_summon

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
        from .fact_consent_admission import private_declarations
        from .observer_information import private_information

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
    from .control_flow import CheckpointError
    from .state_events import remember_recorded_event

    depth = getattr(engine, "_effect_ending_depth", 0)
    if depth >= MAX_ENDING_DEPTH:
        raise CheckpointError("An effect ending repeated too many times; the action was cancelled.")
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
        from .gate4_engine import observe_event

        def deliver(function, *args):
            # Older observers may use the shared identity seam. Reset it for
            # every subscriber as children can have emitted their own events.
            remember_recorded_event(engine, event)
            return _checkpoint(function, *args)

        observe_event(engine, event.event_type, kwargs, deliver=deliver)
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


# ---- W3-L3 ends_if_incapacitated: folded from reference/addons/combat/ext/ends_if_incapacitated.py ----
# An ability that "ends early if you become Incapacitated" (riders lane 2, 2026-09-29): the Martial Domains of the Iron Fist,
# Way of Wrestling, Way of the Guardian and Way of the Berserker, Sovereign Iron-Body Incarnation, Stand Against the Calamity ("... or willingly move").
# The Needle domains have their own copy of this in needle.py.
#
#     {"type": "ends_if_incapacitated", "applies_to": "self"}                       # anywhere in the ability's effects
#     {"type": "ends_if_incapacitated", "applies_to": "self", "also_on_move": true}  # ... or when you willingly move
#
# puts a marker (``condition:typed.ends_if_incapacitated.<ability>``) on the user for as long as the ability lasts (the ability's own
# duration; Concentration included).  When the user gains the Incapacitated condition -- or any state that includes it -- everything
# that ability put on anyone comes off: its conditions, its modifiers, its areas, the Concentration it held, and the marker.
# ``also_on_move`` also ends it the first time the user moves on its own (forced or dragged movement is not willing).
#
# Deterministic and evented: conditions and modifiers are removed with CONDITION_REMOVED / MODIFIER_REMOVED events (the way
# end_effect.py and concentration.py remove them), an area with zones.remove, Concentration with the engine's own
# _end_concentration.  Nothing here reads a random roll.

PREFIX = "condition:typed.ends_if_incapacitated."


def _slug(source: str) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in str(source))[-80:]


def apply_ends_when_incapacitated(ctx: Any, row: dict[str, Any]) -> None:
    from .typed_executor import _default_subject, effect_expiry

    for holder in _default_subject(ctx, {**row, "applies_to": row.get("applies_to") or "self"}, harmful=False):
        marker = PREFIX + _slug(ctx.source)
        ctx.engine._remove_condition(holder, marker, ctx.source)  # again: the new use's own
        ctx.engine._apply_condition(holder, marker, ctx.source, ctx.actor.entity_id, expires_on=effect_expiry(ctx, row, holder, condition=True),
                                    data={"label": "Ends early if you become Incapacitated" + (" or willingly move" if row.get("also_on_move") else ""),
                                          "also_on_move": bool(row.get("also_on_move"))})


def _markers(actor: Any) -> list[Any]:
    return [condition for condition in actor.conditions.values() if condition.condition_id.startswith(PREFIX)]


def end_ability(engine: Any, holder: Any, source: str, why: str) -> None:
    """Take off everything the ability ``source`` (used by ``holder``) put on anyone, and its area and Concentration."""
    concentration = getattr(holder, "concentration", None)
    if concentration is not None and concentration.source_definition_id == source:
        engine._end_concentration(holder, why.upper().replace(" ", "_"))
    for other in sorted(engine.state.actors.values(), key=lambda row: row.entity_id):
        for iid, row in list(other.conditions.items()):
            if row.source_definition_id == source and row.source_actor_id == holder.entity_id:
                del other.conditions[iid]
                engine._append_event("CONDITION_REMOVED", source, actor_id=holder.entity_id, target_ids=(other.entity_id,),
                                     payload={"condition_id": row.condition_id, "instance_id": iid, "reason": why.upper().replace(" ", "_")})
        for mid, row in list(other.modifiers.items()):
            if row.source_definition_id == source and row.source_actor_id == holder.entity_id:
                del other.modifiers[mid]
                engine._append_event("MODIFIER_REMOVED", source, actor_id=holder.entity_id, target_ids=(other.entity_id,),
                                     payload={"modifier_id": mid, "reason": why.upper().replace(" ", "_")})
    from . import zones

    for zone in sorted(engine.state.zones.values(), key=lambda row: row.zone_id):
        if zone.active and zone.source_definition_id == source and zone.owner_id == holder.entity_id:
            zones.remove(engine, zone, why.upper().replace(" ", "_"))


def _incapacitated(actor: Any) -> bool:
    from .ext.needle import incapacitated

    return incapacitated(actor)


def ends_when_incapacitated_or_moves(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    if event_type == "CONDITION_APPLIED":
        holder = engine.state.actors.get(next(iter(kwargs.get("target_ids") or ()), ""))
        if holder is None or not _incapacitated(holder):
            return
        for marker in _markers(holder):
            note(engine, marker.source_definition_id, holder, f"{holder.display_name} is Incapacitated: the ability ends.")
            end_ability(engine, holder, marker.source_definition_id, "incapacitated")
    elif event_type == "MOVEMENT_COMMITTED":
        holder = engine.state.actors.get(kwargs.get("actor_id") or "")
        payload = kwargs.get("payload") or {}
        if holder is None or payload.get("forced") or payload.get("dragged_by") or len(payload.get("path") or []) < 2:
            return
        for marker in _markers(holder):
            if (marker.data or {}).get("also_on_move"):
                note(engine, marker.source_definition_id, holder, f"{holder.display_name} moved willingly: the ability ends.")
                end_ability(engine, holder, marker.source_definition_id, "willingly moved")


# ---- W3-L3 named_condition_suppression: folded from reference/addons/combat/ext/named_condition_suppression.py ----
# Choose and temporarily suppress one represented ordinary named affliction.
#
# No condition is created or guessed. Protected source categories and explicit
# nonordinary instances are excluded. Old rows without this effect are inert.

def eligible(engine, holder, names):
    rows = []
    for item in holder.conditions.values():
        if item.condition_id not in {'condition:typed.' + name for name in names}:
            continue
        data = item.data or {}
        if data.get('ordinary') is False or any(data.get(k) for k in ('legendary', 'secret', 'artifact', 'realm_defining')):
            continue
        power = stored_power(engine, item.source_definition_id)
        action = catalog_action(engine, item.source_definition_id)
        typed = ((getattr(action, 'parameters', None) or {}).get('typed') or {})
        categories = {str(typed.get(key) or '').lower().replace('_', ' ').replace('-', ' ')
                      for key in ('source_category', 'pattern_category', 'authority_tier')}
        if typed.get('ordinary') is False or categories.intersection({'legendary', 'secret', 'secret inheritance', 'artifact', 'realm defining', 'restricted'}):
            continue
        if protected_power(*(power or (typed, ''))):
            continue
        rows.append(item)
    return rows


def apply_suppression(ctx, eff):
    from .typed_executor import effect_subjects
    from .ext.ability_source import source_label
    for holder in effect_subjects(ctx, eff, harmful=False):
        rows = eligible(ctx.engine, holder, eff.get('conditions') or [])
        labels = {c.instance_id: f"{c.condition_id.removeprefix('condition:typed.').replace('_', ' ').title()} "
                  f"from {source_label(ctx.engine, c.source_definition_id)} "
                  f"— suppress until {ctx.actor.display_name}'s next turn starts" for c in rows}
        totals = {label: list(labels.values()).count(label) for label in labels.values()}
        seen = {}
        for key, label in list(labels.items()):
            seen[label] = seen.get(label, 0) + 1
            if totals[label] > 1:
                labels[key] += f' (copy {seen[label]} of {totals[label]})'
        if not labels:
            note(ctx.engine, ctx.source, ctx.actor, f'{ctx.action.display_name}: {holder.display_name} has no eligible ordinary affliction.', (holder,))
            continue
        chosen = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, 'named_suppression', holder.entity_id),
                     ctx.actor, CHOICE + 'named_suppression', list(labels), labels=labels,
                     name=ctx.action.display_name, target_id=holder.entity_id,
                     prompt=f'{ctx.action.display_name}: choose one ordinary affliction on {holder.display_name}. '
                            'Its effects pause until your next turn starts; its original duration keeps running.')
        if chosen:
            suppress(ctx.engine, ctx.actor, holder, 'condition:' + chosen[0], 'owner_turn', ctx.source,
                     label=f'{ctx.action.display_name}: {labels[chosen[0]]}')
