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

from path_keys import BY_SHORT_NAME, CP_POOLS, PATHS
from fnmatch import fnmatchcase
import re
from dataclasses import replace
from typing import Any

from .history_feed import note
from .needle import ask, checkpoint_id, CHOICE
from .observer_information import catalog_action, is_secret_inheritance
from .control_flow import CheckpointError

ENDING_EVENTS = frozenset({
    "CONDITION_REMOVED", "MODIFIER_REMOVED", "ZONE_REMOVED",
    "CONCENTRATION_ENDED", "SUMMON_DISMISSED",
})
MAX_ENDING_DEPTH = 64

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
    try:
        return function(*args)
    except CheckpointError:
        raise
    except Exception as exc:
        raise CheckpointError(f"Effect ending failed: {exc}") from exc


def remove_instance(engine: Any, holder: Any, kind: str, key: str, source: str, *,
                    actor_id: Any = _ORIGINAL_ACTOR, payload: dict[str, Any] | None = None,
                    expected: Any = None, expiring: bool = False) -> bool:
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
    del rows[key]
    if kind == "condition" and (row.data or {}).get("returns_to"):
        from .flight import return_to_body  # before the removal event, so nothing falls from where the projection was

        return_to_body(engine, holder, row.data["returns_to"])

    holder.turn_flags.pop(expiry_key(row), None)
    identity_key = "instance_id" if kind == "condition" else "modifier_id"
    if payload is None or identity_key not in payload:
        identity = {"instance_id": key, "condition_id": row.condition_id} if kind == "condition" else {"modifier_id": key}
        payload = {**(payload or {}), **identity}
    else:
        # Preserve the caller's event schema when it already identifies the instance.
        payload = {**payload, identity_key: key}
    if kind == "condition":
        payload["gate3_condition_before"] = ended_effect
    engine._append_event(
        "CONDITION_REMOVED" if kind == "condition" else "MODIFIER_REMOVED", source,
        actor_id=row.source_actor_id if actor_id is _ORIGINAL_ACTOR else actor_id,
        target_ids=(holder.entity_id,), payload=payload, _ended_effect=ended_effect,
    )
    if kind == "condition":
        engine._reconcile_reaction_after_condition_removal(holder, [row])
        if (row.data.get("rule") or {}).get("fatal_expiry"):
            from .life_state import die
            from .history_feed import note
            note(engine, source, holder, f"{row.data['label']} ends. {holder.display_name} dies.")
            die(engine, holder, "expired", row.source_definition_id)
    if kind == "condition" and (expiring or row.data.get("also_on_removal")) and row.data.get("on_expire"):
        from .typed_executor import expired

        expired(engine, holder, row)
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
    # On_event rows hear the ending after its subscribers finished; what only starts again has not ended.
    if (event.payload or {}).get("reason") == "REFRESHED":
        return
    from .typed_executor import CONDITION_PREFIX
    from .typed_reactions import on_event
    actors = engine.state.actors
    source_actor = actors.get(event.actor_id)
    holder = actors.get(event.target_ids[0]) if event.target_ids else source_actor
    condition = str((event.payload or {}).get("condition_id") or (ended_effect or {}).get("condition_id") or "")
    # The same bare name "condition_gained" carries ("prone"), so one row field reads both.
    on_event(engine, {"kind": "effect_ended", "actor": source_actor, "subject": holder, "ended_effect": ended_effect,
                      "condition": condition.removeprefix(CONDITION_PREFIX), "source_id": event.source_definition_id})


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
        # Conditions sustained by the creature itself last only while it remains in play.
        for holder in engine.state.actors.values():
            for key, item in list(holder.conditions.items()):
                if item.expires_on == "SOURCE_GONE" and item.source_actor_id == creature.entity_id:
                    remove_instance(engine, holder, "condition", key, item.source_definition_id, expected=item)
        for zone in list(engine.state.zones.values()):
            profile = zone.trigger_profile
            if zone.active and (zone.owner_id == creature.entity_id and (profile.get("ends_with_owner") or profile.get("follows_owner"))
                                or creature.summon and profile.get("anchor_id") == creature.entity_id):  # what stood around a called creature
                zones.remove(engine, zone, reason)
        # Derived aura zones are no longer supplied once their owner leaves;
        # remove their persisted inside effects at this same boundary.
        zones.sync_inside(engine, event.source_definition_id, removals_only=True)
    elif event.event_type in {"CONDITION_REMOVED", "MODIFIER_REMOVED", "CONCENTRATION_ENDED"} and (event.payload or {}).get("reason") != "REFRESHED":
        from . import zones

        # One that only starts again takes nothing with it: what hangs on it finds it standing a moment later.
        # An aura supplied by a pure provider can disappear when its enabling
        # effect ends, without ever having a stored ZoneState to remove. This
        # only prunes obsolete membership: recreating a still-valid but missing
        # effect here would immediately undo intentional suppression/removal.
        zones.sync_inside(engine, event.source_definition_id, removals_only=True)


# Choose and temporarily suppress one represented ordinary named affliction.
#
# No condition is created or guessed. Protected source categories and explicit
# nonordinary instances are excluded. Old rows without this effect are inert.


def apply_suppression(ctx, eff):
    """What this very ability laid on the creature stops working until its next turn starts."""
    from .typed_executor import effect_subjects
    for holder in effect_subjects(ctx, eff, harmful=False):
        for iid, item in list(holder.conditions.items()):
            if item.source_definition_id == ctx.source and item.condition_id.rsplit('.', 1)[-1] in eff['conditions']:
                if may_change(ctx, holder, item):
                    suppress(holder, 'condition', iid, item, engine=ctx.engine, boundary='start')


# --- Effect durations ---
"""Shared duration API for typed_executor, barrage_hits, needle, needle_footwork, shield_faces,
senses and docket_terrain.

``until_round`` preserves the docket senses/aura round clock: callers store its integer in condition data and remove the
condition at the holder's turn start. It does not replace the slot-aware expiry tokens below or manage Concentration;
senses handles Concentration before consulting this helper.

Expiry names for "until the start / end of <that creature's> next turn" (effect-level durations were
ignored -- Thunder That Answers First's "cannot take Reactions until the end of its next turn" ended with the turn it was
cast in, World as Canvas's "Speed reduced by 10 feet until the start of its next turn" never ended).

The sealed engine (gate2) can name only the creature a condition or modifier is filed under: START_OF_SOURCE_NEXT_TURN and
END_OF_SOURCE_TURN_AT:N are the applier's turns, END_OF_HOLDER_NEXT_TURN ends at the holder's next turn end -- this turn's,
when the holder is the one acting. "Until the start of its next turn" on an enemy has no exact name (combat/unmaking.py
approximates it with the applier's turn), and a Reaction's user is not the one whose turn it is. So typed_executor's
effect_expiry() names those two more, and the engine, which leaves a name it does not know alone, keeps them until the hooks
below take them off:

  START_OF_TURN_AT:<actor id>:<N>   -- ends when that creature starts its Nth turn
  END_OF_TURN_AT:<actor id>:<N>     -- ends when that creature's Nth turn ends

tabik_ninpo's Vanishing Posture uses token() with the current actor's turn counter
to end on the triggering turn, including off-turn Opportunity Attacks.

N is the creature's turn counter (ActorState.turns_started) plus one when the effect was applied, so "its next turn" is
the same turn whether or not it is the one acting.

Durations counted in rounds ("for 1 minute" on anything but a Concentration technique had no
clock -- conditions fell back to the end of the holder's next turn, modifiers stayed for the fight) take one more name:

  START_OF_SLOT_AT:<round>:<slot>   -- ends when the turn slot <slot> of round <round> starts (or is already past)

The standard is shared rules data: 1 round is one full round, 1 minute is 10 rounds, 1 hour is 600 rounds and 1 day is 14400.
Explicit scene kinds last the fight. The name is the round the effect ends in, counted from the round it was applied in, and the
slot of the turn it was applied in, so it ends at the same place in the turn order that many rounds later -- on the
applier's own turn when it acted on its own, on the triggering creature's slot for a Reaction. The engine's fixed initiative
order makes the slot a stable place.

An AREA can be given the same turn-anchored clock through its trigger_profile instead of a round count, because
``ZoneState.duration_rounds`` is compared against the round number (combat/zones.py on_turn_start) and so answers "until the
start of your next turn" only when the owner has already taken its turn this round:

  end_after_owner_turn: <N>   -- ends at the END of the owner's Nth turn. A typed zone's "until_end_of_your_next_turn"
                                  (combat/zones.py place_zone); swept below on turn_end.
  start_of_owner_turn: <N>    -- ends at the START of the owner's Nth turn. next_owner_turn() below writes it, for a
                                  printed "until the start of your next turn" a plug-in lays the area down itself: the
                                  Living Wax Form's bright candlelight.

Both hold one integer turn counter, so they survive a table commit and a reload, and neither a float nor an object. A zone
with neither keeps its ordinary round-count clock.

Nothing is stored beyond the name: what has come due is worked out from the counters (the turn counters, the round number and
slot the engine already keeps) at every turn boundary, so a replayed fight expires them at the same points. Hooks exist only
under the Gate 4 engine (combat/gate4_engine.py); a bare Gate2Engine keeps the names until the fight ends.

Two families of name, one question
----------------------------------
``due`` above only reads the three names this module's own sweep can bring down. The sealed engine keeps three more of its
own (gate2_engine._expire_typed_for_checkpoint) and removes those itself, with no help from here:

  START_OF_SOURCE_NEXT_TURN   -- the start of the applier's next turn
  END_OF_HOLDER_NEXT_TURN     -- the end of the affected creature's next turn
  END_OF_SOURCE_TURN_AT:<N>   -- the end of the applier's Nth turn (the applier's turns are the ones that count)

:func:`engine_due` is the single public question to ask about any expiry name a fight has already stored -- ``due`` for the
names this module sweeps, :func:`native_due` for the engine's own -- so a caller reading a name back out of a saved fight
never has to know which family it came from. It answers "would this name come down at this checkpoint", which is the only
question a turn name can answer at all: unlike a round name, a turn name cannot be ordered against the table's clock
without predicting whose turn it is and whether that creature is still acting. Callers read it at the same checkpoints the
engine sweeps at and pass the checkpoint's own name ("START_OF_TURN" / "END_OF_TURN", the strings :func:`sweep` is given),
``source_id``/``holder_id`` being the stored row's own two ids, which is how the engine identifies the creature a name is
waiting for. ``due``'s ``ending_id`` remains the ``turn_end`` hook's argument: the sweep runs while the ending creature is
still the current one, so a name waiting for that very turn end is not due until it is named. Both are strict and both are
inert: a name neither family knows is never due, and nothing here stores, orders or removes anything.
"""


START_AT = "START_OF_TURN_AT"
END_AT = "END_OF_TURN_AT"
SLOT_AT = "START_OF_SLOT_AT"
# The three names gate2_engine._expire_typed_for_checkpoint removes itself, named here so a caller reading one back out
# of a save does not have to spell them. The third is a prefix: its number is its own turn.
NATIVE_SOURCE_START = "START_OF_SOURCE_NEXT_TURN"
NATIVE_HOLDER_END = "END_OF_HOLDER_NEXT_TURN"
NATIVE_SOURCE_TURN = "END_OF_SOURCE_TURN_AT"
_EXPIRATION = "system:combat.expiration"  # gate2_engine.SYSTEM_EXPIRATION, the source its own expiries are filed under
_SKIPPED = "expiry_round_skipped:"


def custom_turn_due(actor: Any, deadline: int, storage: dict, key: str, *, nominal: bool = False) -> bool:
    """Custom expiry clocks used by zone, suppression and temporary-flag plug-ins.

    Call once at the deadline's boundary, with nominal=True only from the
    nominal_slot_boundary hook. Each live record has its own key and integer
    skipped-slot offset in persisted runtime storage; real turns never change
    that offset. The key includes the deadline and is retired when due. Actor
    flag keys contain _round_ so revival cannot reset a pending deadline.
    """
    clock = f"custom_expiry_round_skipped:{key}:{int(deadline)}"
    skipped = int(storage.get(clock, 0)) + int(nominal)
    if int(actor.turns_started) + skipped >= int(deadline):
        storage.pop(clock, None)
        return True
    if nominal:
        storage[clock] = skipped
    return False


def stored_token_due(engine: Any, name: Any, storage: dict, key: str, *,
                     actor: Any = None, checkpoint: str | None = None) -> bool:
    """Read a custom stored token (placed zones/summon records), including omissions.

    Nominal subscribers pass actor/checkpoint; ordinary readers omit both.
    Storage is the record's persisted runtime dictionary, never a global clock.
    """
    parsed = parse(name)
    clock = f"custom_token_round_skipped:{key}:{name}"
    if parsed and actor is not None and parsed[1] == actor.entity_id and checkpoint == (
            "START_OF_TURN" if parsed[0] == "start" else "END_OF_TURN"):
        storage[clock] = int(storage.get(clock, 0)) + 1
    ended = actor.entity_id if checkpoint == "END_OF_TURN" else None
    result = due(engine, name, ended, skipped=int(storage.get(clock, 0)))
    if result:
        storage.pop(clock, None)
    return result


def expiry_key(row: Any) -> str:
    """Stable deadline identity; fresh lifetimes never inherit old skipped slots."""
    return _SKIPPED + str(getattr(row, "instance_id", None) or row.modifier_id)


def skipped_expiry_slots(holder: Any, row: Any) -> int:
    """Shared Gate2/native and extension expiry clock, separate from creature turns.

    Only counted deadlines gain an integer offset per omitted anchor slot. The
    runtime-control snapshot already persists holder.turn_flags; _round_ retains
    this offset through revival/turn resets. No effect token or schema changes.
    """
    return int(holder.turn_flags.get(expiry_key(row), 0))


def transfer_expiry_clock(holder: Any, previous: Any, recipient: Any, replacement: Any, *,
                          skipped_slots: int | None = None) -> None:
    """Continue one lifetime across replacement/movement (or copy if original remains).

    Used by condition bookkeeping, Verdant extension, Radiance spreading and
    effect_transfer. Call after installing the replacement, before another slot.
    New/renewed effects must not call this. Only existing integer offsets move;
    unstamped legacy fights gain no flags. Removal retires the old identity.
    A caller that already ended the old row must supply its previously captured
    skipped_slots; a genuine ending clears that row's persisted clock.
    """
    skipped = skipped_expiry_slots(holder, previous) if skipped_slots is None else int(skipped_slots)
    if skipped:
        recipient.turn_flags[expiry_key(replacement)] = skipped
    if (getattr(previous, "instance_id", None) or previous.modifier_id) not in (
            holder.conditions if hasattr(previous, "instance_id") else holder.modifiers):
        holder.turn_flags.pop(expiry_key(previous), None)


def continuing_expiry(holder: Any, previous: Any, name: str | None, source_actor_id: str, *,
                      skipped_slots: int | None = None) -> str | None:
    """Keep a consumed implicit source clock anchored when the applier changes.

    Condition replacements and Second Ruin Form's derived modifier use this.
    Unstamped lifetimes keep their original names; explicit tokens already name
    their anchor. The replacement's source attribution remains unchanged.
    """
    if previous is None:
        return name
    skipped = skipped_expiry_slots(holder, previous) if skipped_slots is None else int(skipped_slots)
    if not skipped or previous.source_actor_id == source_actor_id:
        return name
    if str(name or "").startswith(NATIVE_SOURCE_TURN + ":"):
        number = name.rsplit(":", 1)[1]
        return token("end", previous.source_actor_id, int(number)) if number.isdigit() else name
    if name in ("START_OF_MARKER_NEXT_TURN", "END_OF_MARKER_NEXT_TURN"):
        return token("start" if name.startswith("START") else "end", previous.source_actor_id,
                     int((previous.data or {}).get("marker_turn") or 0) + 1)
    return name


def apply_condition_preserving_clock(engine: Any, holder: Any, previous: Any,
                                     condition_id: str, source_id: str, source_actor_id: str,
                                     *, expires_on: str | None, data: dict | None = None,
                                     skipped_slots: int | None = None) -> None:
    """Apply an explicitly lifetime-preserving replacement through normal events.

    Arguments after previous mirror _apply_condition. previous=None means a
    genuinely fresh/renewed lifetime. previous_holder supports a copied mark.
    If removal precedes this call, capture skipped_expiry_slots before removing
    the original and pass it as skipped_slots. This preserves existing removal
    event attribution and choice order without keeping a dead row's clock.
    Otherwise snapshot the still-live clock before application callbacks run.
    Immunity or an application subscriber removing the new row transfers nothing.
    """
    applied_sequence = engine.state.event_sequence + 1
    before = set(holder.conditions)
    origin = holder
    if previous is None:
        skipped = 0
    else:
        skipped = skipped_expiry_slots(origin, previous) if skipped_slots is None else int(skipped_slots)
    expires_on = continuing_expiry(origin, previous, expires_on, source_actor_id, skipped_slots=skipped)
    engine._apply_condition(holder, condition_id, source_id, source_actor_id, expires_on=expires_on, data=data)
    replacement = next((row for iid, row in holder.conditions.items() if iid not in before
                        and row.applied_sequence == applied_sequence and row.condition_id == condition_id
                        and row.source_definition_id == source_id and row.source_actor_id == source_actor_id), None)
    if previous is not None and replacement is not None:
        transfer_expiry_clock(origin, previous, holder, replacement, skipped_slots=skipped)


def nominal_slot(engine: Any, actor: Any) -> None:
    """Scheduler-only expiry boundaries; never deliver creature turn hooks.

    Count each existing deadline separately, so a newly applied effect on a dead
    body waits its own full duration. A revived actor resumes its actual counter
    while existing effects retain only the skipped slots they already consumed.
    """
    for holder in engine.state.actors.values():
        rows = list(holder.conditions.values()) + list(holder.modifiers.values())
        live_keys = {expiry_key(row) for row in rows}
        for key in list(holder.turn_flags):
            if key.startswith(_SKIPPED) and key not in live_keys:
                holder.turn_flags.pop(key)
        for row in rows:
            parsed = parse(row.expires_on)
            anchored = (parsed is not None and parsed[1] == actor.entity_id) or (
                (str(row.expires_on or "").startswith(NATIVE_SOURCE_TURN + ":") or
                 row.expires_on in ("START_OF_MARKER_NEXT_TURN", "END_OF_MARKER_NEXT_TURN"))
                and row.source_actor_id == actor.entity_id)
            if anchored:
                key = expiry_key(row)
                holder.turn_flags[key] = skipped_expiry_slots(holder, row) + 1
    for zone in engine.state.zones.values():
        if zone.active and zone.trigger_profile.get("clock_actor", zone.owner_id) == actor.entity_id and any(
                key in zone.trigger_profile for key in ("start_of_owner_turn", "end_after_owner_turn")):
            zone.per_turn_triggered[_SKIPPED] = int(zone.per_turn_triggered.get(_SKIPPED, 0)) + 1
    for checkpoint, edge in (("START_OF_TURN", "start"), ("END_OF_TURN", "end")):
        engine._expire_for_checkpoint(checkpoint, actor.entity_id, nominal=True)
        sweep(engine, actor, checkpoint, ending_id=actor.entity_id if edge == "end" else None)
        for holder in engine.state.actors.values():
            for row in list(holder.conditions.values()):
                if row.source_actor_id != actor.entity_id or row.expires_on != (
                        "START_OF_MARKER_NEXT_TURN" if edge == "start" else "END_OF_MARKER_NEXT_TURN"):
                    continue
                if actor.turns_started + skipped_expiry_slots(holder, row) > int((row.data or {}).get("marker_turn") or 0):
                    engine._remove_condition_instance(holder, row.instance_id, "system:typed.mark_expiry",
                                                      expected=row, expiring=True)
        _end_owned_zones(engine, actor, edge)
        if edge == "start":
            from . import zones
            zones.expire_owned_zones(engine, actor)
            zones.close_openings(engine, actor)
        from .senses import nominal_senses_end
        from .terrain_materials import nominal_aura_expires
        from .zones import patch_nominal_end
        from .life_state import nominal_soul_expiry
        from .zones import nominal_placements
        from .prefight import nominal_suppression
        from .gate2_engine import nominal_summons

        for _rule in (nominal_senses_end, nominal_aura_expires,
                      nominal_return, patch_nominal_end, nominal_soul_expiry,
                      nominal_placements, nominal_suppression, nominal_summons, nominal_hidden_lifetimes):
            _rule(engine, actor, checkpoint)
        if engine.state.terminal_result is not None:
            return


def until_round(engine: Any, duration: dict[str, Any]) -> int | None:
    """Docket deadline: next round for turns, shared counted units, None for explicit fight-long durations.

    Preserve the existing default/minimum of one for missing or nonpositive amounts. This is a round counter query,
    not an expiry token: its consumers perform their own turn-start removal and Concentration checks.
    """
    kind, amount = str(duration.get("kind") or ""), duration.get("amount")
    now = engine.state.round_number
    if kind in ("until_start_of_next_turn", "until_end_of_next_turn", "turn"):
        return now + 1
    from .typed_executor import duration_round_count

    counted = duration_round_count(kind, amount)
    return now + counted if counted is not None else None


def token(edge: str, actor_id: str, turn: int) -> str:
    """The expiry name for the start ("start") or end (anything else) of ``actor_id``'s turn number ``turn``."""
    return f"{START_AT if edge == 'start' else END_AT}:{actor_id}:{int(turn)}"


def holder_next_turn(actor: Any) -> str:
    """The expiry name for "until the start (or end) of the affected creature's next turn".

    The general answer to a printed duration that waits on the *holder's* next turn, for any plug-in putting
    the effect on a condition or modifier directly (``engine._apply_condition(..., expires_on=...)``).

    Do not spell such a duration as the engine's own ``START_OF_TARGET_NEXT_TURN`` / ``END_OF_TARGET_NEXT_TURN``:
    ``_expire_for_checkpoint`` sweeps those at the start of the *applier's* next turn or the holder's, whichever
    comes first, so a restriction put on during the holder's own turn -- a zone that fires as its turn starts, a
    Reaction, an entry trigger -- ended with the applier's turn instead of waiting for the holder's next one
    (tests/test_expiry_names.py). This names the holder's own turn counter explicitly, so an intervening
    turn of the caster's cannot take it off early, and a table commit and reload keep the same integer clock.
    """
    return token('start', actor.entity_id, int(getattr(actor, "turns_started", 0) or 0) + 1)


def parse(name: Any) -> tuple[str, str, int] | None:
    """(edge, actor id, turn number) of one of these names, or None. An actor id may hold colons: the number is the last part."""
    text = str(name or "")
    for edge, prefix in (("start", START_AT + ":"), ("end", END_AT + ":")):
        if text.startswith(prefix):
            actor_id, _, number = text[len(prefix):].rpartition(":")
            if actor_id and number.isdigit():
                return edge, actor_id, int(number)
    return None


def round_token(engine: Any, rounds: int) -> str:
    """The expiry name for ``rounds`` full rounds from now: the same slot of the turn order, that many rounds later."""
    state = engine.state
    return f"{SLOT_AT}:{int(state.round_number) + max(1, int(rounds))}:{int(state.current_slot_index)}"


def parse_round(name: Any) -> tuple[int, int] | None:
    """(round, slot) of one of the round names, or None."""
    text = str(name or "")
    if text.startswith(SLOT_AT + ":"):
        number, _, slot = text[len(SLOT_AT) + 1:].partition(":")
        if number.isdigit() and slot.isdigit():
            return int(number), int(slot)
    return None


def due(engine: Any, name: Any, ending_id: str | None = None, *, skipped: int = 0) -> bool:
    """Whether the turn the name waits for has come. ``ending_id``: the creature whose turn is ending right now (the "turn_end"
    hook fires while it is still the acting one, its turn counter unchanged)."""
    clock = parse_round(name)
    if clock is not None:
        return (int(engine.state.round_number), int(engine.state.current_slot_index)) >= clock
    row = parse(name)
    if row is None:
        return False
    edge, actor_id, turn = row
    creature = engine.state.actors.get(actor_id)
    if creature is None:
        return False
    started = int(creature.turns_started) + skipped
    if edge == "start":
        return started >= turn
    if started != turn:
        return started > turn
    return engine.state.current_actor_id != actor_id or ending_id == actor_id  # its Nth turn is over, or is over now


def native_due(engine: Any, name: Any, checkpoint: str, *, source_id: str | None = None,
               holder_id: str | None = None) -> bool:
    """Whether the ENGINE's own expiry sweep brings ``name`` down at ``checkpoint``, mirroring
    ``gate2_engine._expire_typed_for_checkpoint`` clause for clause.

    The engine files each of the three names under the creature it is waiting for -- the applier for
    ``START_OF_SOURCE_NEXT_TURN`` and ``END_OF_SOURCE_TURN_AT:<n>``, the affected creature for ``END_OF_HOLDER_NEXT_TURN``
    -- and only removes it on a boundary where that creature is the one whose turn is starting or ending, which is what
    ``engine.state.current_actor_id`` already names at both of the engine's checkpoints. So the caller passes the stored
    row's own ``source_id``/``holder_id`` and gets the engine's own answer back.

    ``checkpoint`` is the boundary's name ("START_OF_TURN" / "END_OF_TURN"), not the hook's: a ``START_OF_SOURCE_NEXT_TURN``
    name is due at a turn start and never at a turn end, which is the whole of what distinguishes one from the other. Any
    other value, and any name outside the three, is not due -- inert by default, like every other query here.
    """
    text = str(name or "")
    current = engine.state.current_actor_id
    if not text or current is None:
        return False
    if checkpoint == "START_OF_TURN":
        # The start of the applier's next turn, and nothing else (the engine's own second clause).
        return text == NATIVE_SOURCE_START and source_id is not None and source_id == current
    if checkpoint != "END_OF_TURN":
        return False
    if text == NATIVE_HOLDER_END:
        # The end of the affected creature's next turn, on that creature's own boundary.
        return holder_id is not None and holder_id == current
    if text.startswith(NATIVE_SOURCE_TURN + ":"):
        # The end of the applier's Nth turn: the applier's own turn counter, counted the engine's way.
        number = text[len(NATIVE_SOURCE_TURN) + 1:]
        creature = engine.state.actors.get(str(source_id or ""))
        if not number.isdigit() or creature is None or source_id != current:
            return False
        return int(creature.turns_started) >= int(number)
    return False


def engine_due(engine: Any, name: Any, checkpoint: str, *, source_id: str | None = None,
               holder_id: str | None = None, ending_id: str | None = None) -> bool:
    """Whether ANY of the engine's expiry families brings ``name`` down at this boundary -- the one question to ask
    about an expiry name a fight has already stored.

    :func:`due` for the three names this module's own sweep removes, :func:`native_due` for the three the sealed engine
    removes for itself. A caller reading a saved row's expiry back out does not know which family that save was written
    in -- a Forge Mark row carried across a save, for one -- so it asks this and gets the same answer the engine would
    have given, whichever family the name belongs to.

    ``ending_id`` is passed straight through to :func:`due` (the ``turn_end`` hook's creature, which a name waiting for
    that very turn end needs); ``source_id``/``holder_id`` go to :func:`native_due`. A name neither family knows is never
    due, so a row parked on ``UNTIL_REMOVED`` keeps standing and no caller has to special-case it.
    """
    # A stored row may have consumed nominal slots without real turns. The
    # read-back query means any matching stored deadline is due; sweep itself
    # always supplies the exact row's offset to avoid sharing a clock.
    offsets = [skipped_expiry_slots(holder, row) for holder in engine.state.actors.values()
               if holder_id is None or holder.entity_id == holder_id
               for row in (*holder.conditions.values(), *holder.modifiers.values())
               if row.expires_on == name and (source_id is None or row.source_actor_id == source_id)]
    skipped = max(offsets, default=0)
    if due(engine, name, ending_id, skipped=skipped):
        return True
    if checkpoint == "END_OF_TURN" and str(name or "").startswith(NATIVE_SOURCE_TURN + ":"):
        creature = engine.state.actors.get(source_id)
        number = str(name).rsplit(":", 1)[-1]
        if creature is not None and source_id == engine.state.current_actor_id and number.isdigit():
            return creature.turns_started + skipped >= int(number)
    return native_due(engine, name, checkpoint, source_id=source_id, holder_id=holder_id)


def sweep(engine: Any, actor: Any, checkpoint: str, ending_id: str | None = None) -> None:
    """Take off every condition and modifier whose name has come due, as the engine's own expiry does (same events)."""
    from .typed_executor import mark_held

    for holder in list(engine.state.actors.values()):
        for iid, condition in list(holder.conditions.items()):
            if due(engine, condition.expires_on, ending_id, skipped=skipped_expiry_slots(holder, condition)) \
                    and not mark_held(engine, holder, condition):
                engine._remove_condition_instance(holder, iid, _EXPIRATION, actor_id=actor.entity_id,
                    payload={"instance_id": iid, "condition_id": condition.condition_id, "checkpoint": checkpoint},
                    expected=condition, expiring=True)
        for mid, modifier in list(holder.modifiers.items()):
            if due(engine, modifier.expires_on, ending_id, skipped=skipped_expiry_slots(holder, modifier)):
                engine._remove_modifier_instance(holder, mid, _EXPIRATION, actor_id=actor.entity_id,
                    payload={"modifier_id": mid, "checkpoint": checkpoint}, expected=modifier, expiring=True)


def turn_started(engine: Any, actor: Any) -> None:
    sweep(engine, actor, "START_OF_TURN")
    _end_owned_zones(engine, actor, "start")


def turn_ended(engine: Any, actor: Any) -> None:
    from . import zones

    zones.on_moment(engine, actor, "end")
    sweep(engine, actor, "END_OF_TURN", ending_id=actor.entity_id)
    _end_owned_zones(engine, actor, "end")


def _end_owned_zones(engine: Any, actor: Any, edge: str) -> None:
    """The turn-anchored zone clocks (see the module docstring): an area that named the start or the end of its owner's Nth
    turn ends there. The end side is the one combat/zones.py writes for a typed "until the end of your next turn"; the start
    side is what a plug-in writes for a printed "until the start of your next turn" it places itself."""
    from . import zones

    field = "start_of_owner_turn" if edge == "start" else "end_after_owner_turn"
    for zone in zones.typed_zones(engine):
        deadline = zone.trigger_profile.get(field)
        if deadline is not None and zone.trigger_profile.get("clock_actor", zone.owner_id) == actor.entity_id and actor.turns_started + int(zone.per_turn_triggered.get(_SKIPPED, 0)) >= int(deadline):
            zones.remove(engine, zone, "DURATION_ENDED")


# --- Ending effects ---
"""Shared effect-instance API for effect_transfer, halo_eater, end_effect and path_numbers (combat/path_numbers.py).

found lists source-qualified stored effects; source_action and condition_rule
inspect their represented provenance; combat/effect_removal.remove_instance
eventfully removes only the selected instance. cultivation_dc and suppress
also serve effect_transfer.

End (or suppress) an ongoing effect on a creature with a check against the effect's own save DC:
Silence-Breaking Note ("Make a Music Check against the opposing effect's Cultivation Save DC. Success: End the
effect ... If no opposing DC exists, use DC 15.") and Wound Memory Suturing ("Make a Cultivation Check against the effect's
save DC. Success: The effect ends on the target. Failure: The effect is suppressed until the end of the target's next
turn.") -- both were GM lines because nothing let one creature take a hostile effect off another with a roll.

System G widened it to the other owner-text suppressions that name conditions or modifiers:
Reopen the Living Meridian ("Choose one ongoing effect that blocks, suppresses, scrambles, seals, or damages the target's
ability to spend CP, use an Aspect talent, maintain Concentration, speak, breathe, or move normally. Make a Cultivation Check
against the effect's save DC. Success: The effect is suppressed for 1 minute. Failure: ... until the end of the target's next
turn."), the Heartbinder's Hold the Heart ("Suppress one ordinary charm ... until the end of your next turn. Against a
Restricted or equal-Source-CL effect, make a Cultivation Check.") and Internal Hammer ("Failed Save: Choose one ongoing
physical or martial effect affecting the target ... Suppress that effect until the end of the target's next turn").

Effect type "end_effect" (an ability's typed effect):
  {"type": "end_effect", "applies_to": "target",
   "conditions": ["silenced"],            # typed conditions it can end (condition:typed.<name>)
   "modifiers": ["healing_reduction"],    # modifier fields it can end (Wound Memory Suturing's "halves healing")
   "categories": ["cp", "speech"],        # named groups of the above (CATEGORIES below: Reopen's "spend CP ... speak, breathe, move")
   "select": "hostile" | "any" | "beneficial",   # whose effects: put there by the other side (default), by anyone, or its own side's
                                                 # helpful ones (Internal Hammer's stance/guard/body enhancement)
   "check": {"name": "Music Check", "default_dc": 15, "double_pb_from_cl": 15,
             "ordinary_below_cl": true},  # no check against an effect whose source's CL is below the user's (Hold the Heart's "ordinary")
                                          # -- leave "check" out and it works without a roll (Internal Hammer's failed save)
                                          # {"pattern": true}: a Qiweaving Check against 10 + Pattern Rank; "rank": "pb": only patterns up
                                          # to that Rank, the weakest first, without a roll
   "on_success": "end" | "suppress" | "shorten" (it ends with the holder's next turn) | "take" (it moves to the user; "to_ally_ft": 60: to an ally of its choice that near; "whole": with all that ability gave, for the time it has left), "success_rounds": 10,     # "1 minute" is ten rounds
   "on_failure": "suppress" | "none", "failure_rounds": null,  # null: until the end of the holder's next turn
   "ended": [effects],   # what the creature gets when an effect on it ends (not when it is only held down)
   "by_cl_gap": [[1, "end"], [0, 10], [-20, 1]], "else_save": true,   # by the user's CL over the source's: end, or rounds held
                                          # down, or {fields of this row for that tier: check, on_success, until ...}; "else_save": a repeat save with Advantage when it does not end
                                          # effect's maker: it holds the effect down, and 10 or more over ends it
   "seal_as": "sealed_affliction",   # the user keeps what it moved in this state of its own; {"type": "unseal", "state": ...} puts it on another creature
   "resource_id": "resource:named.ash_charge",   # gained once for each effect ended or suppressed
   "kinds": ["defense", "aura"],          # what it is (``of_kind``); "source_cl_over": 2 -- a source's CL up to two above the user's
   "numbers_only": true,                  # only changed numbers (AC, Speed), no conditions
   "then": [typed rows],                         # run for the user then
   "success_by": [5, [typed rows]],              # run on the holder when the check beats the DC by that much
   "failed": [typed rows],                       # run when the check fails; an end_effect among them with "tried" is about that same effect
   "restored_by": {"ability": "WIS", "successes": 2},   # held down, it comes back early after that many saves, one at the end of each turn
   "until": "holder" | "holder_start" | "actor" | "actor_start",  # whose turn ends the suppression: the affected creature's (default) or the
                                          # user's -- "actor_start": until the START of the user's next turn
                                          (# Formation-Piercing Point), restored by turn_start instead of turn_end
   "parent_condition": "grappled",         # held down as long as the user's grapple (or other condition) on the holder lasts
   "failure_advantage": {"against": ["turbulent"]}}   # a failed check gives the holder Advantage on saves against these conditions
                                                       # until the start of the user's next turn (Calm the Wild Meridian)
Categories ``speed`` and ``movement``: the narrow speed
category retains held_fast/no_dash and speed_ft/speed_halved; movement retains
its broader movement locks. Source/team and declared eligibility filters still
apply, and removing one instance never removes the rest of its penalty group.
Optional ``provenance`` restricts removal to reviewed source speed rows whose
``provenance`` matches one of its tags. Missing or ambiguous source provenance
does not qualify for removal. ``choose_instance`` asks the acting
player to select one eligible instance (AI uses the ordinary automatic choice).
Candidates require a matching or unknown instance; explicitly nonmatching
provenance alone does not offer an action that cannot end anything.
``bodily_only`` restricts removal to the bearer's own temporary bodily or martial
state -- a stance, guard, body enhancement, rage-like state, mobility technique
or temporary damage reduction (Internal Hammer's printed list, read with its
rider's "does not suppress Domains, Secret Inheritances, permanent
transformations, artifacts, or effects that do not depend on the target's bodily
or spiritual structure"). It asks the shared reviewed reader in
``combat/observer_information.py``: a protected printed category, a benefit with no
lifetime of its own, and an unattributable source are all never suppressed.
These options are inert for existing rows that omit them; Meridian Stitch is the
first consumer of ``provenance``, and Internal Hammer the first of ``bodily_only``. No eligibility is
inferred from an ability name or flavour text.
Category ``ongoing_damage_or_forced_movement`` also matches active condition instances with either payload in
``condition.data.ongoing_effects``. Like the other categories it can be combined with explicit condition names.
``count: "all"`` applies the operation to every eligible instance, without a choice or a no-match message.
Otherwise the effect chosen is the oldest of those kinds the target bears that the ``select`` allows; the DC is the save DC of the
technique that put it there (the compiled action's numbers), else the check's default_dc.  The check is d20 + Proficiency
Bonus + the key ability modifier (the same Cultivation Check the Contesting Light plug-in rolls), plus Proficiency Bonus twice
from ``double_pb_from_cl``.

Hook use: candidate_allowed -- an ability with an end_effect row is offered only against a creature that bears something it
can end (a Silence-Breaking Note with nothing silenced is not a choice); turn_end -- a suppressed effect comes back when the
turn that ends its suppression ends (the affected creature's own or the user's, or its Nth one for "1 minute"), if it has not
run out meanwhile.  A suppressed effect stays on the creature under a renamed condition / modifier field, so the engine goes on
ageing it and every rule that reads the real name ignores it meanwhile.  ``suppress`` (below) is what effect_transfer.py uses
for Bear It With Me's "if you are immune, the effect remains suppressed on the original creature".
Not modeled (GM riders): "permanent" curses / deviations / scattered foundations / crippled realms (nothing here is typed as
one, so nothing here can be picked), Restricted tags and higher authority tiers beyond the Source-CL comparison, and a target's
own save repeating (a condition that carries ``repeat_save`` keeps rolling it at its bearer's turn end, suppressed or not).
Determinism: only the engine's evented roller and events; state changes are one dict removal or a rename, both logged.
"""


from .effect_removal import remove_instance as _remove

SUPPRESSED_FLAG = "typed_round_suppressed"  # "_round_" keys survive turn resets
SUPPRESSED = "suppressed:"
CONDITION_PREFIX = "condition:typed."

# Reopen the Living Meridian's "spend CP, use an Aspect talent, maintain Concentration, speak, breathe, or move normally": the
# typed conditions (combat/rules/typed_conditions.json) and modifier fields that take one of those away.  "charm" is Hold the
# Heart's "charm ... obsession ... identity-confusion" (the table's mental-hold conditions).  A bodily hold (grappled, pinned)
# or a paralysis is not an "ongoing effect that seals movement" in the talent's sense, so movement lists only the effect-made ones.
CATEGORIES: dict[str, dict[str, tuple[str, ...]]] = {
    "cp": {"conditions": ("no_cp_regain", "hollowed"), "modifiers": ()},
    "talent": {"conditions": ("silenced", "speech_knot", "hollowed", "reaction_denied"), "modifiers": ()},
    "concentration": {"conditions": ("sickened", "concentration_mode"), "modifiers": ()},
    "speech": {"conditions": ("silenced", "speech_knot", "choke_hold"), "modifiers": ()},
    "breath": {"conditions": ("smothered", "choke_hold"), "modifiers": ()},
    "speed": {"conditions": ("held_fast", "no_dash"), "modifiers": ("speed_halved", "speed_ft")},
    "movement": {"conditions": ("held_fast", "restrained", "pinning_volley", "no_dash", "cannot_teleport", "rest_hold"),
                 "modifiers": ("speed_halved", "speed_ft")},
    "charm": {"conditions": ("charmed", "captivated"), "modifiers": ()},
    "armor_class": {"conditions": (), "modifiers": ("armor_class",)},
    # A cultivation restraint is an ordinary typed condition, so any printed effect that "severs cultivation bindings"
    # names this category (or the two condition names) and the shared row ends it. Consumers: Heaven-Binding Chain
    # Body's Meridian Tether and Prison Tether.
    "cultivation_binding": {"conditions": ("meridian_tether", "prison_tether"), "modifiers": ()},
}
# What counts as a helpful effect on its own bearer (Internal Hammer's stance, guard, body enhancement, mobility technique or
# temporary damage reduction; Steal Ongoing Technique's "beneficial"). Conditions
# require a positive mechanic or an explicit effect_kind in typed_conditions.json
# (also allowed in an instance's rule). An empty/unknown rule is not a benefit.
# effect_kind: defense / benefit / structural; structural relationships are never
# selectable buffs. defensive_only narrows a beneficial end_effect to defenses
# and typed stances, leaving offensive/mobility buffs alone.
BENEFIT_FIELDS = ("armor_class", "armor_class_vs_melee", "armor_class_vs_ranged", "armor_class_vs_reactions", "armor_class_vs_opportunity", "armor_class_vs_weapons", "damage_resistance", "damage_resistance_next", "damage_immunity", "speed_ft")
DEFENSE_FIELDS = tuple(field for field in BENEFIT_FIELDS if field != "speed_ft")
_BOOKKEEPING = ("mark.", "suppressed.", "concentration_held")
_TAKES_AWAY = ("speed_zero", "speed_halved", "no_actions", "no_reactions", "no_cp_regain", "save_mode", "cant_hear", "no_dash", "no_teleport", "teleport_save", "flight_disabled",
               "no_invisible", "hiding_denied", "no_cp_spend", "immunity_as_resistance", "no_advantage", "no_advantage_against_source", "special_speeds_lost", "condition_immunity_lost", "resistance_lost", "cp_regain")

_FILTERS = ("provenance", "bodily_only", "source_cl_at_most_mine", "source_cl_below_mine", "of", "fed_by")
_FILTER_KEYS = frozenset(_FILTERS)
_ELIGIBILITY_QUESTIONS = {
    "provenance": "comes from a wound, tendon injury, pressure disruption, or meridian constriction",
    "bodily_only": ("is an ongoing physical or martial effect of that creature's own body, such as a stance, guard, "
                    "body enhancement, rage-like state, mobility technique, or temporary damage reduction"),
    "source_cl_at_most_mine": "was made by somebody of at most the user's Cultivation Level",
    "source_cl_below_mine": "was made by somebody of a lower Cultivation Level than the user",
    "of": "comes from one of the abilities this one answers",
    "fed_by": "comes from that Path",
}


def condition_rule(item: Any, name: str) -> dict[str, Any]:
    from .typed_executor import rules  # the owner-editable rules file, re-read when it changes

    declared = rules()["conditions"].get(name) or {}
    own = (item.data or {}).get("rule")
    combined = {**declared, **(own if isinstance(own, dict) else {})}
    # A rider's extra benefit cannot turn its structural bond into a buff.
    if declared.get("effect_kind") == "structural":
        combined["effect_kind"] = "structural"
    return combined


def defends(rule: dict[str, Any]) -> bool:
    """Whether a condition's or state's rule protects whoever bears it."""
    return rule.get("effect_kind") == "defense" or any(
        rule.get(key) for key in ("resistance", "damage_reduction", "ac_bonus", "cover", "stance", "condition_immunities", "damage_resistances", "damage_immunities")) \
        or any(int(value or 0) > 0 for value in (rule.get("ac"), (rule.get("save_bonus") or {}).get("bonus"))) \
        or rule.get("attacked_with") == "DISADVANTAGE" \
        or "ADVANTAGE" in (rule.get("save_mode") or {}).values() \
        or (rule.get("save_against") or {}).get("mode") == "ADVANTAGE"


def crack_defense(ctx: Any, eff: dict[str, Any]) -> None:
    """What the technique just answered has raised is Cracked and breaks at its first hit: a barrier has 1 Hit Point left, a
    creature it protects loses that benefit once it is hit, a creature it called leaves once it is hit. ``broken``: it breaks now."""
    from .effect_cover import crack
    from .event_filters import raised_barrier

    engine, maker, source = ctx.engine, ctx.target, str(ctx.engine._active_action_source_id)  # the technique this Reaction answers
    zone = raised_barrier(engine, maker)
    if zone is not None and zone.source_definition_id == source:
        crack(engine, zone, broken=bool(eff.get("broken")))
    for holder in list(engine.state.actors.values()):
        called = _called_by(engine, holder, source)
        guarded = any(row.source_definition_id == source and row.source_actor_id == maker.entity_id and helpful(row, kind)
                      for kind, rows in (("condition", holder.conditions), ("modifier", holder.modifiers)) for row in rows.values())
        if holder.active and (called or guarded):
            engine._apply_condition(holder, CONDITION_PREFIX + "cracked", ctx.source, ctx.actor.entity_id, expires_on="UNTIL_REMOVED",
                                    data={"label": "Cracked", "of": source, "rule": {"text": "What protects it breaks at the first hit."}})
            if eff.get("broken"):
                break_cracked(engine, holder)


def break_cracked(engine: Any, holder: Any) -> None:
    """A Cracked defense shatters: what its technique gave this creature ends, or the creature it called leaves."""
    from . import summons

    for held in [row for row in holder.conditions.values() if row.condition_id == CONDITION_PREFIX + "cracked"]:
        source = held.data["of"]
        for kind, rows in (("condition", holder.conditions), ("modifier", holder.modifiers)):
            for key, row in list(rows.items()):
                if row is held or row.source_definition_id == source and helpful(row, kind):
                    remove_instance(engine, holder, kind, key, held.source_definition_id)  # whoever cracked it has ended it
        if any(row.get("type") == "temp_hp" for row in _typed_effects(engine, source)):
            holder.temporary_hp = 0
        if _called_by(engine, holder, source):
            summons.dismiss(engine, holder, "SHATTERED")


def _called_by(engine: Any, creature: Any, source: str) -> bool:
    record = creature.summon or {}
    return record.get("status") == "present" and record["source"] == ability_of(engine, source)


def _typed_effects(engine: Any, source: str) -> list[dict[str, Any]]:
    return ((getattr(catalog_action(engine, source), "parameters", None) or {}).get("typed") or {}).get("effects") or []


def helpful(item: Any, kind: str, *, defensive_only: bool = False) -> bool:
    """Is this condition / modifier of benefit to whoever bears it (the stance, guard, buff and ward kinds, not a mark or a drawback)."""
    if kind == "condition":
        from .typed_executor import is_active_typed_condition

        if not is_active_typed_condition(item):
            return False
        name = str(item.condition_id)
        if not name.startswith(CONDITION_PREFIX):
            return False
        name = name[len(CONDITION_PREFIX):]
        if name.startswith(_BOOKKEEPING) or name == "concentration_held":
            return False
        rule = _condition_rule(item, name)
        classification = rule.get("effect_kind")
        if classification == "structural":
            return False
        defense = name.startswith("stance.") or defends(rule)
        if defensive_only:
            return defense
        if defense or classification == "benefit":
            return True
        return (rule.get("attacks_have") == "ADVANTAGE" or bool(rule.get("ignore_difficult"))
                or "ADVANTAGE" in (rule.get("check_mode") or {}).values()
                or (rule.get("check_against") or {}).get("mode") == "ADVANTAGE") \
            and not any(rule.get(key) for key in _TAKES_AWAY if key != "save_mode")
    field = str(item.target_field)
    if field not in BENEFIT_FIELDS:
        return False
    if defensive_only and field not in DEFENSE_FIELDS:
        return False
    return not (isinstance(item.value, int) and item.value <= 0) if field in ("armor_class", "armor_class_vs_melee", "armor_class_vs_ranged", "armor_class_vs_opportunity", "armor_class_vs_weapons", "speed_ft") else True


def _sources_ok(engine: Any, holder: Any, item: Any, select: str) -> bool:
    source = engine.state.actors.get(str(getattr(item, "source_actor_id", "") or ""))
    if select == "any":
        return True
    if select == "beneficial":
        return source is not None and source.team_id == holder.team_id
    return source is not None and source.team_id != holder.team_id


def _hostile(engine: Any, holder: Any, item: Any) -> bool:
    source = engine.state.actors.get(str(getattr(item, "source_actor_id", "") or ""))
    return source is not None and source.team_id != holder.team_id


def _kinds(eff: dict[str, Any]) -> tuple[set[str], set[str]]:
    conditions = {str(name).lower() for name in eff.get("conditions") or []}
    fields = {str(name) for name in eff.get("modifiers") or []}
    for name in eff.get("categories") or []:
        group = CATEGORIES.get(str(name)) or {}
        conditions |= set(group.get("conditions") or ())
        fields |= set(group.get("modifiers") or ())
    return {f"{CONDITION_PREFIX}{name}" for name in conditions}, fields


def _has_ongoing_harm(value: Any) -> bool:
    """Whether a stored turn-start packet deals damage or forces movement."""
    if isinstance(value, dict):
        return value.get("type") in ("damage", "forced_movement") or any(_has_ongoing_harm(child) for child in value.values())
    return isinstance(value, list) and any(_has_ongoing_harm(child) for child in value)


def of_kind(engine: Any, holder: Any, item: Any, kind: str) -> bool:
    """What an effect is by where it came from: its technique's printed tag ("curse", "prison", "ward", "barrier") or its
    Aspect ("illusion"), its own state's kind ("transformation": everything a changed shape gave goes with it), or "any"
    technique. An area's own effect on those inside it is not theirs to lose; a curse or prison is a foe's doing."""
    from .effect_eligibility import contains_denied

    if (getattr(item, "data", None) or {}).get("zone_id") \
            or str(getattr(item, "condition_id", "")).removeprefix(CONDITION_PREFIX).startswith(("suppressed.", "concentration", "augments", "shaping")):
        return False  # (or it is only the engine's own note)
    if kind == "mark" and str(getattr(item, "condition_id", "")).startswith(CONDITION_PREFIX + "mark."):
        return True
    typed = (getattr(catalog_action(engine, item.source_definition_id), "parameters", None) or {}).get("typed") or {}
    if kind.title() in (typed.get("tags") or ()):
        return kind not in ("curse", "prison") or _hostile(engine, holder, item)
    if kind == "defense":
        return helpful(item, "condition" if hasattr(item, "condition_id") else "modifier", defensive_only=True)
    if kind == "transformation":
        return contains_denied(typed.get("effects"), {kind})
    return bool(typed) if kind == "any" else str(typed.get("aspect") or "").endswith("." + kind)


def _hampers(holder: Any, condition: Any, categories: Any) -> bool:
    """Whether it seals its bearer's cultivation ("cultivation") or lowers one of its maximums ("maximum")."""
    data = condition.data or {}
    rule = data.get("rule") or {}
    return "cultivation" in categories and (condition.condition_id == CONDITION_PREFIX + "ability_lockout" or any(
        rule.get(word) for word in ("no_cp_spend", "no_cp_regain", "cp_cap", "bars_techniques"))) \
        or "maximum" in categories and (condition.condition_id == CONDITION_PREFIX + "resource_capacity" and data["amount"] < 0
                                        or getattr(holder.maximum_hp_adjustments.get(condition.instance_id), "amount", 0) < 0)


def _named(engine: Any, item: Any, words: Any) -> bool:
    """Whether the ability an effect comes from has one of these words in its name or tags, as a rule "bars_named" reads them."""
    action = catalog_action(engine, item.source_definition_id)
    typed = (getattr(action, "parameters", None) or {}).get("typed") or {}
    name = " ".join([str(getattr(action, "display_name", "")), *(typed.get("tags") or ())]).lower()
    return any(re.search(rf"\b{word}\b", name) for word in words)


def found(engine: Any, holder: Any, eff: dict[str, Any]) -> list[tuple[str, str, Any]]:
    """(kind, key, item) for each effect of the kinds ``eff`` names that ``select`` allows on ``holder``."""
    from .typed_executor import is_active_typed_condition

    conditions, fields = _kinds(eff)
    patterns = [name for name in conditions if "*" in name]  # "system_sealed_*"
    # "mark:court tax" names that mark, whoever placed it.
    marks = tuple(f"{CONDITION_PREFIX}mark.{name.removeprefix(CONDITION_PREFIX + 'mark:').replace(' ', '_')}." for name in conditions if name.startswith(CONDITION_PREFIX + "mark:"))
    categories = eff.get("categories") or []
    # Semantic categories match live condition data as well as condition names.
    ongoing_harm = "ongoing_damage_or_forced_movement" in categories
    select = str(eff.get("select") or "hostile")
    of_kinds = eff.get("kinds") or ()
    words = eff.get("words") or ()  # "a rage feature"
    every = not categories and not conditions and not fields and not of_kinds and not words  # "all effects" of whoever ``select`` allows
    out = []
    for key, condition in holder.conditions.items():
        if condition.condition_id == CONDITION_PREFIX + "effect_guard":
            continue  # challenge it through the guarded effect
        ongoing_match = (ongoing_harm and is_active_typed_condition(condition)
                         and _has_ongoing_harm((condition.data or {}).get("ongoing_effects")))
        if (every and not (condition.data or {}).get("zone_id") or condition.condition_id in conditions or marks and condition.condition_id.startswith(marks)
                or any(fnmatchcase(condition.condition_id, name) for name in patterns)
                or ongoing_match
                or _hampers(holder, condition, categories) or words and _named(engine, condition, words)
                or any(of_kind(engine, holder, condition, kind) for kind in of_kinds)) \
                and _sources_ok(engine, holder, condition, select) \
                and (select != "beneficial" or helpful(condition, "condition", defensive_only=bool(eff.get("defensive_only")))):
            out.append(("condition", key, condition))
    for key, modifier in holder.modifiers.items():
        if (every or modifier.target_field in fields or words and _named(engine, modifier, words) or any(of_kind(engine, holder, modifier, kind) for kind in of_kinds)) and _sources_ok(engine, holder, modifier, select) \
                and (select != "beneficial" or helpful(modifier, "modifier", defensive_only=bool(eff.get("defensive_only")))) \
                and not (modifier.target_field == "speed_ft" and select != "beneficial" and isinstance(modifier.value, int) and modifier.value >= 0):
            out.append(("modifier", key, modifier))
    if eff.get("slows_most"):  # "one effect reducing your Speed by 10 feet or less"
        out = [row for row in out if 0 < -int((row[2].value if row[0] == "modifier" and row[2].target_field == "speed_ft" else
                                               (row[2].data or {}).get("speed_delta") if row[0] == "condition" else 0) or 0) <= eff["slows_most"]]
    if eff.get("latest"):  # the condition it gained last, the one being answered
        out = [row for row in out if row[0] == "condition"][-1:]
    if not _FILTER_KEYS.isdisjoint(eff):
        out = [row for row in out if eligibility(engine, row[2], eff) is True]
    if eff.get("numbers_only"):  # a changed number (AC, Speed, ...), never a condition
        out = [row for row in out if row[0] == "modifier"]
    if eff.get("of_technique"):  # only what the technique being answered gave
        out = [row for row in out if row[2].source_definition_id == engine._active_action_source_id]
    if eff.get("spares_secret"):
        out = [row for row in out if not is_secret_inheritance(catalog_action(engine, row[2].source_definition_id))]
    if eff.get("magical_only"):
        from .area_safety import effect_mundane

        out = [row for row in out if effect_mundane(engine, row[2].source_definition_id,
                                                   row[2].source_actor_id) is False]
    return out


def source_provenance(engine: Any, item: Any) -> str | None:
    """Reviewed provenance of an unambiguous compiled speed effect, else unknown.

    The instance retains its compiled action id through persistence. Inspect only
    that action's executed effects, not other options or the whole talent text.
    Multiple speed rows with differing/missing tags cannot establish provenance.
    """
    action = engine.action_catalog.get(item.source_definition_id)
    typed = (getattr(action, "parameters", None) or {}).get("typed") or {}
    tags = []

    def visit(value: Any) -> None:
        if isinstance(value, dict):
            if value.get("type") == "speed":
                tags.append(value.get("provenance"))
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(typed.get("effects") or [])
    return str(tags[0]) if tags and tags[0] and all(tag == tags[0] for tag in tags) else None


def _eligibility_question(eff: dict[str, Any]) -> str:
    """The required properties of the effect in plain words."""
    asked = [_ELIGIBILITY_QUESTIONS[key] for key in _FILTERS if eff.get(key)]
    return " and ".join(asked) if asked else "is one of the effects this ability may touch"


def path_pool(engine: Any, item: Any) -> str | None:
    """The resource of the cultivation Path an effect comes from: its own feature's Path, or for an Aspect talent the one its user walks."""
    from .roll_modifiers import cp_pool

    source = str(item.source_definition_id)
    for name, key in BY_SHORT_NAME.items():
        pool = PATHS[key]["pool"]
        if f"path.{name.lower()}" in source or f"tradition.{name.lower()}" in source:
            return f"resource:core.{pool}"
    user = engine.state.actors.get(item.source_actor_id)
    return cp_pool(user) if user is not None else None


def eligibility(engine: Any, item: Any, eff: dict[str, Any]) -> bool:
    """A restricted removal needs positive evidence for every declared filter."""
    if eff.get("provenance"):
        if source_provenance(engine, item) not in eff["provenance"]:
            return False
    if eff.get("bodily_only"):
        from .observer_information import bodily_effect

        if not bodily_effect(engine, item):
            return False
    if eff.get("of"):  # the abilities that put it there
        typed = (getattr(engine.action_catalog.get(item.source_definition_id), "parameters", None) or {}).get("typed") or {}
        return (typed.get("option_of") or typed.get("source") or item.source_definition_id) in eff["of"]  # a passive ability is no action: its own id
    if eff.get("fed_by") and path_pool(engine, item) != eff["fed_by"]:
        return False
    if eff.get("max_source_cl") is not None:  # set by end_effect from "source_cl_at_most_mine"
        return ((known_source_cl(engine, item) or 0) <= eff["max_source_cl"]) is eff.get("source_cl_at_most_mine", True)
    return True


def source_action(engine: Any, item: Any) -> Any:
    return engine.action_catalog.get(str(getattr(item, "source_definition_id", "") or ""))


def cultivation_dc(engine: Any, creature: Any) -> int:
    """A creature's Cultivation Save DC: the best save DC among its own compiled techniques, else 8 + Proficiency Bonus."""
    best = 0
    for action in engine.action_catalog.values():
        if action.owner_id == creature.entity_id:
            best = max(best, int((((action.parameters or {}).get("typed") or {}).get("numbers") or {}).get("save_dc") or 0))
    return best or 8 + int(creature.proficiency_bonus)


def _dc(ctx: Any, item: Any, check: dict[str, Any]) -> int:
    """The effect's save DC: its technique's own; else the check's printed fallback (Silence-Breaking Note's 15); else the
    Cultivation Save DC of whoever put it there."""
    if check.get("pattern"):
        return pattern_dc(ctx.engine, source_action(ctx.engine, item), source_cl(ctx, item), _dc(ctx, item, {}))
    action = source_action(ctx.engine, item)
    numbers = (((getattr(action, "parameters", None) or {}).get("typed") or {}).get("numbers") or {}) if action is not None else {}
    if numbers.get("save_dc") or check.get("default_dc"):
        return int(numbers.get("save_dc") or check["default_dc"])
    source = ctx.engine.state.actors.get(str(getattr(item, "source_actor_id", "") or ""))
    return cultivation_dc(ctx.engine, source) if source is not None else 15


_CP = CP_POOLS


def pattern_dc(engine: Any, action: Any, cl: int, save_dc: int) -> int:
    """The DC to unravel a working: 10 + its Pattern Rank (the CP paid for it, else half its maker's Cultivation Level,
    at least 1); a Domain, Sovereign Form or Secret Inheritance is held by its maker's Save DC."""
    typed = (getattr(action, "parameters", None) or {}).get("typed") or {}
    source = f"{getattr(action, 'display_name', '')} {typed.get('source') or ''}".lower().replace("_", " ")
    if "domain" in source or "sovereign" in source or is_secret_inheritance(action):
        return save_dc
    spent = sum(int(amount) for resource, amount in getattr(action, "costs", None) or () if resource in _CP)
    return 10 + max(1, spent or cl // 2)


def _margin(ctx: Any, check: dict[str, Any], dc: int, against=None, foe=None) -> int:
    """How far the check beats the DC. A pattern of Rank half the user's Proficiency Bonus or less (or of the
    check's own ``rank``) comes apart without a roll."""
    from .on_hit_data import roll_aspect

    if check.get("pattern") and dc <= 10 + (ctx.formula(check["rank"]) if check.get("rank") else int(ctx.numbers.get("pb") or 0) // 2):
        return 0
    shared = ctx.damage_cache.setdefault("_shared_check", {}) if check.get("shared") else None
    return roll_aspect(ctx, check.get("name") or "Cultivation Check", dc, check, against, foe=foe, shared=shared).total - dc


def unwoven(ctx: Any, bearer: Any, maker: Any, rank: int, kind: str = "pattern_unwoven") -> None:
    """Tell the talents that answer it: the user unraveled a pattern of this rank. It is about the foe who bears it, else its maker."""
    from .typed_reactions import on_amount

    subject = bearer if bearer is not None and bearer.team_id != ctx.actor.team_id else maker
    if subject is not None and subject.team_id != ctx.actor.team_id:
        on_amount(ctx.engine, {"kind": kind, "actor": ctx.actor, "subject": subject, "amount": rank, "source_id": ctx.source})


def known_source_cl(engine: Any, item: Any) -> int | None:
    """Retained Source CL, else immutable compiled source authority; unknown stays unknown.

    Shared by explicit authority-gated cleansing effects. Unlike a current actor
    bundle, these sources identify the effect that was actually applied.
    """
    value = (getattr(item, 'data', None) or {}).get('source_cl')
    if type(value) is int and value >= 1:
        return value
    action = source_action(engine, item)
    numbers = (((getattr(action, 'parameters', None) or {}).get('typed') or {}).get('numbers') or {})
    value = numbers.get('cl')
    if type(value) is int and value >= 1:
        return value
    # Some older plug-ins store the mechanic/source name rather than the catalog
    # action id (Hunger's Elemental Gut resistance names the Mantle). Resolve that
    # name only when every action carrying it agrees on one Source CL.
    source_id = str(getattr(item, 'source_definition_id', '') or '')
    found = {(typed.get('numbers') or {}).get('cl')
             for candidate in engine.action_catalog.values()
             for typed in [((getattr(candidate, 'parameters', None) or {}).get('typed') or {})]
             if source_id and source_id in (typed.get('source'), typed.get('option_of'))
             and type((typed.get('numbers') or {}).get('cl')) is int
             and (typed['numbers']['cl'] or 0) >= 1}
    return found.pop() if len(found) == 1 else None


def source_cl(ctx: Any, item: Any) -> int:
    """Effect authority: recorded owning-Path Source CL, legacy technique CL, then caster CL."""
    from .source_expressions import technique_source
    from .cultivation_access import cl

    return technique_source(ctx.engine, item)[0] or cl(ctx.engine, str(getattr(item, "source_actor_id", "") or ""))


# Shared effect-instance API for effect_transfer, halo_eater, end_effect and path_numbers (combat/path_numbers.py). These are the
# public names: found (the instances an effect can end), name (a stored benefit's player-facing label),
# condition_rule, source_action, suppress, restore_suppressed. effect_transfer imports
# found and name directly, so no private spelling of them is kept. Exact-instance removal is
# combat/effect_removal.remove_instance, imported at the top of this moved section.
_condition_rule = condition_rule


def _record_instance(engine: Any, holder: Any, kind: str, key: str, item: Any) -> None:
    """Upsert the retained instance without delivering fresh-application hooks.

    Suppression and restoration keep its identity, source, data and expiry; a
    log alone cannot reproduce a changed condition id or modifier field. The
    documented retained update marker keeps application subscribers inert.
    """
    from .state_events import record_instance_update

    record_instance_update(engine, holder, kind, key, item)


def suppress(holder: Any, kind: str, key: str, item: Any, *, rounds: int = 1, by: Any = None, engine: Any = None,
             boundary: str = "end", at: str | None = None, repeat: dict[str, Any] | None = None, of: str | None = None,
             save_again: bool = False, held_by: str | None = None) -> None:
    """Suppress until the end of ``by``'s Nth next turn (default: holder).

    Pass ``engine`` to event both the rename and its eventual restoration using
    existing applied-instance events. Historical callers omit it unchanged;
    Halo Eater uses the evented path for conditions and modifiers. Relative
    expiry remains on the original object and keeps aging while hidden.
    ``boundary`` is end (legacy default), start, or scene (no timed return).
    Scene callers restore selected rows through ``restore_suppressed``; original
    instance expiry still applies. These options serve Halo Eater and other
    source rules that specify a different suppression boundary. ``repeat`` is a save the
    holder makes at the end of each turn; enough successes bring the effect back early. ``rounds=0`` is
    a printed "until the end of the current turn": the ender's own Nth turn is
    now, so the row comes back at that turn's end (Empty Palm's Unravel
    Manifestation against a higher Source CL). ``repeat`` {"ability", "dc", "successes"}: the holder saves at the end of
    each of its turns and gets it back after that many successes. ``of``: the ability that holds it back (release_delayed).
    ``save_again``: the holder repeats the condition's own save as it comes back.
    ``held_by``: the condition it is held down with (a grapple): it comes back when that ends (typed_executor.reconcile).
    """
    # C11 retained records use at; C8 uses boundary. Both describe one clock.
    if at is not None:
        boundary = at
    if boundary not in ("end", "start", "scene"):
        raise ValueError(f"Unsupported suppression boundary: {boundary}")
    if kind == "condition":
        original, item.condition_id = item.condition_id, item.condition_id.replace(CONDITION_PREFIX, f"{CONDITION_PREFIX}suppressed.", 1)
    else:
        original, item.target_field = item.target_field, SUPPRESSED + item.target_field
    ender = by or holder
    rows = list(holder.turn_flags.get(SUPPRESSED_FLAG) or [])
    rows.append({"kind": kind, "key": key, "original": original, "turn": int(ender.turns_started) + max(0, int(rounds)), "by": ender.entity_id,
                 **({"boundary": boundary} if boundary != "end" else {}), **({"repeat": repeat} if repeat else {}), **({"of": of} if of else {}),
                 **({"save_again": True} if save_again else {}), **({"ends_with_instance": held_by} if held_by else {}),
                 **({"evented": 1} if engine is not None else {})})
    holder.turn_flags[SUPPRESSED_FLAG] = rows
    if engine is not None:
        record_instance(engine, holder, kind, item)


def record_instance(engine: Any, holder: Any, kind: str, item: Any) -> None:
    """Record a retained rename for Halo Eater and timed suppression restoration.

    The shared retained-update marker keeps fresh-application subscribers inert.
    """
    key = item.instance_id if kind == "condition" else item.modifier_id
    _record_instance(engine, holder, kind, key, item)


def name(item: Any, kind: str) -> str:
    if kind == "condition":
        from .condition_names import condition_label
        return condition_label(item.condition_id)
    return str(item.target_field).replace("_", " ")


def describe(engine: Any, kind: str, item: Any) -> str:
    """One stored benefit in player language, for any plug-in that reports what a creature really bears.

    Public seam for readers of ``found`` (Eight-Gate Diagnosis's "is it maintaining an ongoing bodily or martial
    enhancement?"); it resolves the effect's own compiled technique so a state marker reports its real benefit
    instead of an internal name.
    """
    return _effect_description(item, kind, engine.action_catalog.get(str(getattr(item, "source_definition_id", "") or "")))


def _effect_description(item: Any, kind: str, source: Any = None) -> str:
    """Describe a stored benefit in player language for choose_instance menus."""
    if kind == "modifier":
        field = str(item.target_field).replace("_", " ")
        value = item.value
        if field.startswith("damage resistance"):
            return f"resistance to {str(value).replace('_', ' ')} damage"
        if field.startswith("armor class"):
            return f"{field.title()} {value:+}"
        if field == "speed ft":
            return f"Speed {value:+} feet"
        return f"{field.title()}: {value}"

    raw_name = str(item.condition_id).removeprefix(CONDITION_PREFIX)
    name = raw_name.replace("_", " ").replace(".", " ")
    rule = condition_rule(item, raw_name)
    ability_names = {"str": "Strength", "dex": "Dexterity", "con": "Constitution",
                     "int": "Intelligence", "wis": "Wisdom", "cha": "Charisma"}
    target_names = {"forced_movement": "forced movement", "prone": "being knocked Prone",
                    "grappled": "being Grappled"}
    save_against = rule.get("save_against") or {}
    check_against = rule.get("check_against") or {}
    advantage = []
    for against, value in ((save_against, "saving throws"), (check_against, "ability checks")):
        if str(against.get("mode") or "").upper() == "ADVANTAGE":
            targets = against.get("against") or []
            if targets:
                target = ", ".join(target_names.get(str(entry), str(entry).replace("_", " ")) for entry in targets)
                advantage.append(f"Advantage on {value} against {target}")
            else:
                advantage.append(f"Advantage on {value}")
    for key, label in (("save_mode", "saving throws"), ("check_mode", "ability checks")):
        modes = rule.get(key) or {}
        if isinstance(modes, dict):
            for ability, mode in modes.items():
                if str(mode).upper() == "ADVANTAGE":
                    ability_name = ability_names.get(str(ability).lower(), str(ability).title())
                    advantage.append(f"Advantage on {ability_name} {label}")
    if advantage:
        return "; ".join(advantage)
    if raw_name.startswith("state.") and source is not None:
        # State markers can stand alongside the actual numeric benefits of the
        # same typed effect. Describe those sibling rows instead of exposing the
        # internal state marker as if it were the benefit.
        typed = ((source.parameters or {}).get("typed") or {})
        for wrapper in typed.get("effects") or []:
            if not isinstance(wrapper, dict) or wrapper.get("type") != "singleton_benefit":
                continue
            siblings = wrapper.get("effects") or []
            state_names = {str(row.get("name") or "") for row in siblings
                           if isinstance(row, dict) and row.get("type") == "state"}
            if raw_name.removeprefix("state.") not in state_names:
                continue
            descriptions = []
            for row in siblings:
                if not isinstance(row, dict) or row.get("type") in ("state", "gravity_mode_change"):
                    continue
                if row.get("type") == "advantage" and row.get("on"):
                    descriptions.append("Advantage when " + str(row["on"]))
                elif row.get("type") == "speed":
                    amount = int(row.get("flat") or 0)
                    if amount:
                        descriptions.append(f"Speed {'increases' if amount > 0 else 'decreases'} by {abs(amount)} feet")
                elif row.get("evidence"):
                    descriptions.append(str(row["evidence"]))
            if descriptions:
                return "; ".join(descriptions)
    # The source technique plus a plain condition name is still meaningful when
    # the rules store a named state without a numeric mechanic.
    return name.removeprefix("state ").title() + " state"


def _choice_outcome(ctx: Any, holder: Any, eff: dict[str, Any]) -> str:
    if eff.get("on_success") in ("protect", "aggravate"):
        return "guarded" if eff["on_success"] == "protect" else "harder to treat"

    def suppression_duration(rounds_value: Any) -> str:
        rounds, by, _ = _when(eff, ctx, holder, rounds_value)
        if not rounds:
            return "until the end of the turn"
        if rounds == 1:
            return f"until the end of {by.display_name}'s next turn"
        if rounds >= 10:
            return "for 1 minute"
        return f"for {rounds} rounds"

    success = (f"suppressed {suppression_duration(eff.get('success_rounds'))}"
               if eff.get("on_success", "end") == "suppress" else f"borne by {ctx.actor.display_name} instead" if eff.get("on_success") == "take" else "ended")
    if eff.get("check") is None:
        return success

    outcome = f"if the check succeeds, it is {success}"
    if eff.get("on_failure") == "suppress":
        outcome += f"; if it fails, it is suppressed {suppression_duration(eff.get('failure_rounds'))}"
    else:
        outcome += "; if it fails, it stays active"
    return outcome


def may_change(ctx, holder, item):
    """Contest a live guard before any attempt, not at natural expiry or when the guarded benefit fires."""
    key = getattr(item, "instance_id", None)
    if key is None:
        return True
    for lock in list(holder.conditions.values()):
        if lock.condition_id != CONDITION_PREFIX + "effect_guard" or lock.data["ends_with_instance"] != key:
            continue
        margin = _margin(ctx, {"name": lock.data["contest"]}, lock.data["dc"], holder, lock)
        if margin < 0:
            return False
        if margin >= 5:
            _remove(ctx, holder, "condition", lock.instance_id, lock)
        else:
            suppress(holder, "condition", lock.instance_id, lock, engine=ctx.engine, boundary="start",
                     by=ctx.engine.state.actors[lock.source_actor_id])
    return True


def treatment(ctx, holder, item, check):
    """Only the next treatment of this particular injury faces the raised DC."""
    penalty = item.data.get("treatment_dc", 0)
    if penalty:
        ctx.engine._update_condition_data(holder, item, {k: v for k, v in item.data.items() if k != "treatment_dc"}, ctx.source)
    return _margin(ctx, check, _dc(ctx, item, check) + penalty, holder, item)


def _check(ctx: Any, holder: Any, item: Any, check: dict[str, Any], *, graded=False) -> int:
    """How far the check beats the effect's DC: below 0 it fails, 0 when it needs no roll."""
    if getattr(item, "data", None) and item.data.get("treatment_dc") and check.get("name") in ("Restoration Check", "Soul Check", "Life Check"):
        return treatment(ctx, holder, item, check)
    if check.get("ordinary_below_cl") and source_cl(ctx, item) < int(ctx.numbers.get("cl") or 0) and not (
            check["ordinary_below_cl"] == "not_secret" and is_secret_inheritance(catalog_action(ctx.engine, item.source_definition_id))):
        return 0  # an ordinary effect of a lower source needs no roll
    if check.get("only_secret") and not is_secret_inheritance(catalog_action(ctx.engine, item.source_definition_id)):
        return 0  # "non-Secret ... automatically; Secret effects contested by Cultivation Check"
    return _margin(ctx, check, _dc(ctx, item, check), holder, None if graded else item)


def _when(eff: dict[str, Any], ctx: Any, holder: Any, rounds: Any) -> tuple[int, Any, str]:
    """(rounds, whose turn, wording) for a suppression: until the end of the holder's next turn unless ``rounds`` or ``until`` say more."""
    if eff.get("parent_condition"):
        return 0, holder, "as long as it holds"
    by = ctx.actor if eff.get("until") in ("actor", "actor_start") else holder
    count = 1 if rounds is None else int(rounds)
    if not count:
        return 0, by, "until the end of the turn"
    if eff.get("until") in ("actor_start", "holder_start") and count == 1:
        return count, by, f"until the start of {by.display_name}'s next turn"
    wording = "for 1 minute" if count >= 10 else f"until the end of {'its' if by is holder else by.display_name + chr(39) + 's'} next turn" if count == 1 \
        else f"for {count} rounds"
    return count, by, wording


def end_pattern(ctx: Any, holder: Any, eff: dict[str, Any], item: Any, ended: bool = True) -> None:
    """Every piece the same use put on this creature comes off (or is held quiet) together."""
    for kind, key, piece in found(ctx.engine, holder, {**eff, "select": "any"}):
        if (piece.source_definition_id, piece.source_actor_id) != (item.source_definition_id, item.source_actor_id):
            continue
        label = name(piece, kind)
        if ended:
            _remove(ctx, holder, kind, key, piece)
        else:
            suppress(holder, kind, key, piece, engine=ctx.engine, rounds=1, by=None)
        note(ctx.engine, ctx.source, ctx.actor, f"{ctx.actor.display_name} {'unravels' if ended else 'suppresses'} "
             f"{holder.display_name}'s {label}{'' if ended else ' for 1 round'}.", (holder,))


def _unweave(ctx: Any, holder: Any, eff: dict[str, Any], check: dict[str, Any], eligible: list[tuple[str, str, Any]]) -> None:
    for item in {(row[2].source_definition_id, row[2].source_actor_id): row[2] for row in eligible}.values():
        if may_change(ctx, holder, item) and _check(ctx, holder, item, check) >= 0:
            maker = ctx.engine.state.actors.get(str(item.source_actor_id))
            end_pattern(ctx, holder, eff, item)
            unwoven(ctx, holder, maker, _dc(ctx, item, {"pattern": True}) - 10)
        else:
            note(ctx.engine, ctx.source, ctx.actor, f"{ctx.actor.display_name}'s check fails to unravel it.", (holder,))


def _new_bearer(ctx: Any, feet: int, label: str) -> Any:
    near = {who.entity_id: who for who in ctx.engine.state.actors.values() if who.active and who.team_id == ctx.actor.team_id
            and who is not ctx.actor and ctx.engine._distance_actor_to_actor(ctx.actor, who) <= feet}
    picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "new_bearer", ctx.source, label), ctx.actor, CHOICE + "new_bearer", list(near),
                 labels={key: who.display_name for key, who in near.items()}, name=ctx.action.display_name,
                 prompt=f"{ctx.action.display_name}: which ally takes {label}?") if len(near) > 1 else list(near)
    return near[picked[0]] if picked else None


def _bear(engine: Any, bearer: Any, kind: str, item: Any, expires: str | None = None) -> None:
    """The bearer gets this effect in its old one's place, for a minute at most or as long as ``expires`` says."""
    if bearer is None:
        return
    expires = expires or round_token(engine, 10)
    if kind == "condition":
        engine._apply_condition(bearer, item.condition_id, item.source_definition_id, item.source_actor_id,
                                expires_on=expires, data=dict(item.data or {}))
    else:
        engine._add_modifier(bearer, item.source_definition_id, item.target_field, item.operation, item.value, item.applies_to,
                             expires_on=expires, source_actor_id=item.source_actor_id)


def _seal(ctx: Any, kind: str, item: Any, label: str, state: str) -> None:
    """The effect waits in the user's keeping, a state that stores it with the rounds it had left, until :func:`unseal` lets it out."""
    left = parse_round(item.expires_on)
    ctx.engine._apply_condition(ctx.actor, f"{CONDITION_PREFIX}state.{state}", ctx.source, ctx.actor.entity_id, expires_on=None, data={
        "label": f"{state.replace('_', ' ').capitalize()}: {label}",
        "sealed": {"kind": kind, "effect": item.model_dump(mode="json"), "rounds": max(1, left[0] - int(ctx.engine.state.round_number)) if left else 10 if item.expires_on is None else 1}})


def unseal(ctx: Any, row: dict[str, Any]) -> None:
    """One effect that an ``end_effect`` row stored ("seal_as") settles on the target for the rounds it had left: {"type": "unseal", "state": ...}."""
    from .gate2_runtime_models import ConditionInstance, ModifierInstance

    kept = {key: held.data for key, held in ctx.actor.conditions.items() if held.condition_id == f"{CONDITION_PREFIX}state.{row['state']}"}
    if not kept:
        return
    if window := row.get('from_window'):
        from .typed_executor import active
        selected = active(ctx.engine, ctx.actor, window).data['instance']
        kept = {key: data for key, data in kept.items() if data['sealed']['effect']['instance_id'] == selected}
        if not kept:
            return
    labels = {key: data["label"] for key, data in kept.items()}
    picked = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "unseal"), ctx.actor, CHOICE + "unseal", list(labels), labels=labels,
                 name=ctx.action.display_name, prompt=f"{ctx.action.display_name}: which one do you release into {ctx.target.display_name}?") \
        if len(labels) > 1 else list(labels)
    key = picked[0] if picked else next(iter(labels))
    sealed = kept[key]["sealed"]
    item = (ConditionInstance if sealed["kind"] == "condition" else ModifierInstance).model_validate(sealed["effect"])
    _bear(ctx.engine, ctx.target, sealed["kind"], item, round_token(ctx.engine, sealed["rounds"]))
    remove_instance(ctx.engine, ctx.actor, "condition", key, ctx.source)


def _whole_effects(holder: Any, rows: list) -> list:
    """The effects these rows belong to, each once: a clause (``parent_condition``) stands for the effect it ends with."""
    whole = {}
    for kind, key, item in rows:
        first = (getattr(item, "data", None) or {}).get("ends_with_instance")
        parent = holder.conditions.get(first)
        if parent is not None and parent.source_definition_id == item.source_definition_id:
            kind, key, item = "condition", first, parent
        whole.setdefault(key, (kind, key, item))
    return list(whole.values())


def by_damage_margin(ctx: Any, beats: dict[str, Any], amount: int, cl: int) -> int:
    """How much ``amount`` exceeds a Sunder ``by_damage`` threshold (``flat + per_realm * realm``), with optional ``bonus``."""
    from .unmaking import realm_index

    bonus = ctx.formula(beats["bonus"]) if beats.get("bonus") else 0
    return amount + bonus - beats["flat"] - beats["per_realm"] * (realm_index(cl) + 1)


def end_effect(ctx: Any, eff: dict[str, Any]) -> None:
    """A ward (a state, e.g. until scene end) bars the same condition from its maker after ending or suppressing it.
    A ``then`` state with ``record: true`` remembers which technique was ended for ``recorded_in`` or ``resist_from`` on a cast that creates a bound object.
    ``maker`` limits the chosen instance by its source's state; ``return_to`` names the ended conditions whose ``to_maker``
    runs after removal, with ``$event:condition`` and the former holder as origin for a push or a condition named by ``from_holder``.
    ``turn_hit`` changes the triggering hit and its extra damage to the surrendered state’s type; ``ignore_resistance`` covers that packet.
    ``dealt`` limits a state family to what the target inflicted; ``remove_condition`` reads its suffix as ``$ended``.
    ``companions`` ends effects ``of`` the listed abilities from the same maker and activation when the ended technique
    is among the ``records`` of the user's ``recorded_in`` state.
    ``newest: n`` ends the n latest of those that have a duration.
    ``remember: true`` lets a later repeat_save with ``conditions: "ended"`` repeat only the condition actually ended in this use."""
    from . import typed_executor
    from .area_safety import resists_cleansing
    from .concentration import made_at
    from .source_expressions import can_dispel

    if grip := eff.get("remember_holders"):
        ctx.damage_cache["holders"] = [c.source_actor_id for c in ctx.actor.conditions.values()
                                       if c.condition_id == typed_executor.CONDITION_PREFIX + grip]
    if "source_cl_at_most_mine" in eff or eff.get("source_cl_below_mine"):  # at_most false: only what a higher Cultivation Level put there
        eff = {**eff, "max_source_cl": int(ctx.numbers.get("cl") or 1) + int(eff.get("source_cl_over") or 0) - bool(eff.get("source_cl_below_mine"))}
    check = eff.get("check")
    retry = (check or {}).get("retry_next_round_by")
    all_instances = eff.get("count") == "all"
    holders = list(ctx.engine.state.actors.values()) if eff.get("of_technique") else typed_executor.effect_subjects(ctx, eff, harmful=False)
    for holder in holders:
        if holder is None or not holder.active:
            continue
        if need := eff.get("holder_requires"):
            from .event_filters import _in_state
            if not _in_state(ctx.engine, ctx.actor, holder, need):
                continue
        eligible = [row for row in found(ctx.engine, holder, eff) if (not eff.get("tried") or row[1] == ctx.typed["tried"])
                    and ((check or {}).get("only_secret") or can_dispel(ctx.engine, ctx.numbers, row[2]))]
        if eff.get("known_only"):
            from .source_expressions import mechanic_of
            known = {mechanic_of(action) for action in ctx.engine.action_catalog.values() if action.owner_id == ctx.actor.entity_id}
            eligible = [r for r in eligible if (action := ctx.engine.action_catalog.get(r[2].source_definition_id)) and mechanic_of(action) in known]
        if eff.get("copy_to"):
            eligible = [row for row in eligible if parse_round(row[2].expires_on)]
        if eff.get("steps"):
            eligible = [row for row in eligible if parse_round(row[2].expires_on) or "TURN" in str(row[2].expires_on)]
        if retry:
            blocked = f"effect_round_retry:{ctx.source}:"
            eligible = [row for row in eligible if ctx.actor.turn_flags.get(blocked + row[1]) != ctx.engine.state.round_number]
        if eff.get("on_success") == "reinforce":
            eligible = [row for row in eligible if (row[2].data.get("action_escape") or {}).get("skill")]
        if eff.get("maker"):
            from .event_filters import _in_state

            eligible = [row for row in eligible if (maker := ctx.engine.state.actors.get(row[2].source_actor_id))
                        and _in_state(ctx.engine, ctx.actor, maker, eff["maker"])]
        if prefix := eff.get("dealt"):
            from .event_filters import _dealt

            eligible = [row for row in eligible if _dealt(ctx.engine, holder, ctx.target, prefix, row[2].condition_id.split(prefix + "_")[-1])]
        if eff.get("select") and not eff.get("conditions"):
            eligible = _whole_effects(holder, eligible)
        if (check or {}).get("pattern"):  # one row for each pattern, however many pieces it has
            eligible = list({(row[2].source_definition_id, row[2].source_actor_id): row for row in reversed(eligible)}.values())[::-1]
            if check.get("rank"):  # the weakest first, and none above that Pattern Rank
                eligible = [row for dc, _, row in sorted((_dc(ctx, row[2], check), n, row) for n, row in enumerate(eligible)) if dc <= 10 + ctx.formula(check["rank"])]
        if not eligible:
            if eff.get("otherwise"):  # what the creature gets when there is nothing to end
                typed_executor.run_effects(replace(ctx, target=holder, targets=[holder]), eff["otherwise"])
                continue
            if all_instances:
                continue
            # A row that declares an eligibility filter explains itself: the player is told what it needed,
            # so "there is no such effect" is never read as "this creature bears nothing".
            ctx.found_nothing(eff, "There is no such effect on the target that an opposing creature put there." if not eff.get("select") or eff.get("select") == "hostile"
                              else f"There is no effect on {holder.display_name} that {ctx.action.display_name} can touch:"
                              f" it needs one that {_eligibility_question(eff)}." if _FILTER_KEYS.intersection(eff)
                              else "There is no such effect on the target.")
            continue
        if not all_instances and eff.get("choose_instance"):
            labels = {}
            outcome = _choice_outcome(ctx, holder, eff)
            descriptions = {}
            for found_kind, found_key, found_item in eligible:
                source = ctx.engine.action_catalog.get(found_item.source_definition_id)
                owner = ctx.engine.state.actors.get(found_item.source_actor_id)
                descriptions[found_key] = (f"{getattr(source, 'display_name', name(found_item, found_kind))} from "
                                           f"{getattr(owner, 'display_name', 'unknown source')}: "
                                           f"{_effect_description(found_item, found_kind, source)}; {outcome}")
            totals = {label: sum(candidate == label for candidate in descriptions.values())
                      for label in descriptions.values()}
            seen = {}
            for found_kind, found_key, _ in eligible:
                label = descriptions[found_key]
                if totals[label] > 1:
                    seen[label] = seen.get(label, 0) + 1
                    label += f" (copy {seen[descriptions[found_key]]} of {totals[descriptions[found_key]]})"
                labels[found_key] = label
            selected = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "end_effect", holder.entity_id),
                           ctx.actor, CHOICE + "end_effect", list(labels), labels=labels,
                           target_id=holder.entity_id, name=ctx.action.display_name,
                           prompt=f"{ctx.action.display_name}: choose one eligible effect on {holder.display_name}. "
                                  f"The choice will be {outcome}.")
            if not selected:
                continue
            chosen = next(row[2] for row in eligible if row[1] == selected[0])
            if eff.get("whole"):
                eligible = [(kind, key, item) for kind, items in (("condition", holder.conditions), ("modifier", holder.modifiers)) for key, item in items.items()
                            if (item.source_definition_id, item.source_actor_id) == (chosen.source_definition_id, chosen.source_actor_id)
                            and not (kind == "condition" and item.condition_id.removeprefix(CONDITION_PREFIX).startswith(_BOOKKEEPING))]
            else:
                eligible = [row for row in eligible if row[2] is chosen]
        elif eff.get("newest"):
            eligible = sorted((row for row in eligible if row[2].expires_on), key=lambda row: made_at(row[1], row[2]) or 0)[-eff["newest"]:]
        elif not all_instances:
            eligible = eligible[:1]
        if resist := eff.get("resist"):
            tied = any(item.data.get("payload", {}).get("tie") == resist["tie"] for kind, _, item in eligible if kind == "condition")
            dc = ctx.numbers["save_dc"]
            roll = ctx.engine._roll_save(holder, resist["ability"], dc, ctx.source, extra_mode="DISADVANTAGE" if tied else None,
                                         roll_context={"source_actor_id": ctx.actor.entity_id})
            if roll is None or roll.total >= dc:
                continue
        if check is not None and check.get("pattern"):
            _unweave(ctx, holder, eff, check, eligible)
            continue
        ended, bearers = 0, {}
        base = eff
        for kind, key, item in eligible:
            if not may_change(ctx, holder, item) or resists_cleansing(ctx, base, item, ctx.engine.state.actors.get(item.source_actor_id)):
                continue
            eff = base
            beaten: list[Any] = []
            label = name(item, kind)
            graded = eff.get("by_cl_gap")  # [[lowest gap (null: any), "end" | rounds suppressed | 0 | fields], ...]: the user's CL over the source's
            gap = int(ctx.numbers.get("cl") or 0) - source_cl(ctx, item) if graded else 0
            outcome = next((result for floor, result in graded or () if floor is None or gap >= floor), 0)
            if isinstance(outcome, dict):  # this tier's own check, outcome and lifetime
                eff, check, graded = {**eff, **outcome}, outcome.get("check"), None
            save = (getattr(item, "data", None) or {}).get("origin_save") or {} if eff.get("own_save") else {}
            if save.get("ability") and save.get("dc"):  # its own save once more, with Advantage; a success ends the effect
                ctx.engine.resolve_repeat_save(holder, key, item, dict(save), "ENDING_ATTEMPT", extra_mode="ADVANTAGE", roll_source=ctx.source)
                if key not in holder.conditions:
                    continue
                success = False
            else:
                margin = _check(ctx, holder, item, check, graded=base.get("by_cl_gap")) if check is not None else 0
                success = margin >= 0
                if retry and margin <= -retry:
                    ctx.actor.turn_flags[blocked + key] = ctx.engine.state.round_number
                for minimum, changes in eff.get("by_margin", ()):
                    if margin >= minimum:
                        eff = {**eff, **changes}
                        break
                if eff.get("success_by") and margin >= eff["success_by"][0]:
                    beaten = eff["success_by"][1]
            if success and eff.get("resource_id"):  # "when this ends or suppresses an effect, gain one ..."
                ctx.engine._gain_resource(ctx.actor, eff["resource_id"], 1, ctx.source)
            if success and eff.get("then"):  # what the user gets besides
                typed_executor.run_effects(ctx, [{**row, "rule": {"recorded": item.source_definition_id}} if row.get("record") else row
                                                 for row in eff["then"]])
            warded = eff.get("ward") and (success or eff.get("on_failure") == "suppress")
            if warded:
                rule = {"immune_from": item.source_actor_id, "condition_immunities": [item.condition_id.removeprefix(CONDITION_PREFIX)]}
                typed_executor.run_effects(ctx, [{**eff["ward"], "rule": rule}])
            maker = ctx.engine.state.actors.get(str(item.source_actor_id)) if (success or warded) and eff.get("to_maker") else None
            if maker is not None and not eff.get("return_to") and eff.get("maker_if", key) == key:
                typed_executor.run_effects(replace(ctx, target=maker, targets=[maker]), eff["to_maker"])
            beats = eff.get("by_damage")  # this attack's damage against a number + so much for each Realm of the effect's maker
            if beats:
                from .gate2_engine import dealt_since

                over = by_damage_margin(ctx, beats, dealt_since(ctx.engine, ctx.actor, holder, "ATTACK_ROLLED", ctx.actor), source_cl(ctx, item))
                eff = {**eff, "on_success": "end" if over >= beats["end_over"] else "suppress"}
                success = over >= 0
            repeat = eff.get("restored_by")
            repeat = {**repeat, "dc": int(ctx.numbers["save_dc"]), "source": ctx.source} if repeat else None
            if graded:
                outcome = outcome if success else 0
                if outcome != "end":
                    origin = (getattr(item, "data", None) or {}).get("origin_save") or {} if eff.get("else_save") else {}
                    if origin.get("ability") and origin.get("dc"):
                        ctx.engine.resolve_repeat_save(holder, key, item, dict(origin), "ENDING_ATTEMPT", extra_mode="ADVANTAGE",
                                                       roll_source=ctx.source)
                    if outcome and (kind != "condition" or key in holder.conditions):  # the save may have ended it
                        suppress(holder, kind, key, item, engine=ctx.engine, rounds=outcome, by=None, at="end", repeat=repeat)
                        note(ctx.engine, ctx.source, ctx.actor, f"{ctx.actor.display_name} suppresses {holder.display_name}'s {label}.", (holder,))
                    continue
            if success and eff.get("check") and eff.get("on_success", "end") in ("end", "suppress"):
                guard = next((c for c in holder.conditions.values() if (c.data.get("rule") or {}).get("soften_ending")
                              and c is not item and c.source_definition_id == item.source_definition_id), None)
                if guard:
                    ctx.engine._remove_condition_instance(holder, guard.instance_id, ctx.source)
                    eff = {**eff, "on_success": "suppress", "success_rounds": 1, "until": "holder_start"}
            if success and kind == "condition" and eff.get("on_success") == "take" and typed_executor.condition_immune(
                    ctx.engine, ctx.actor, item.condition_id.removeprefix(CONDITION_PREFIX)):
                eff = {**eff, "on_success": "suppress", "success_rounds": 1, "until": "actor"}  # nothing to bear: held down for now
            if success and eff.get("copy_to"):
                recipient = ctx.engine.state.actors[item.source_actor_id] if eff["copy_to"] == "maker" else ctx.actor
                if kind == "condition" and typed_executor.condition_immune(ctx.engine, recipient, item.condition_id.removeprefix(CONDITION_PREFIX)):
                    continue
                left = parse_round(item.expires_on)[0] - ctx.engine.state.round_number
                if eff["on_success"] == "copy":  # a borrowed benefit leaves the original intact
                    expiry = item.expires_on if eff.get("whole") else round_token(ctx.engine, left // 2)
                    _bear(ctx.engine, recipient, kind, item, expiry)
                    continue
                expiry = item.expires_on if eff.get("whole") and left <= 10 else round_token(ctx.engine, 10 if eff.get("whole") else 1)
                _bear(ctx.engine, recipient, kind, item, expiry)
            if success and eff.get("seal_as"):
                _seal(ctx, kind, item, label, eff["seal_as"])
                if window := eff.get('next_hit'):
                    ctx.engine._apply_condition(ctx.actor, CONDITION_PREFIX + 'state.' + window, ctx.source,
                                                ctx.actor.entity_id, expires_on=None, data={'instance': item.instance_id})
            if success and eff.get("on_success") == "take":
                if eff.get("to_ally_ft") and item.source_definition_id not in bearers:
                    bearers[item.source_definition_id] = _new_bearer(ctx, eff["to_ally_ft"], label)
                _bear(ctx.engine, bearers.get(item.source_definition_id, ctx.actor), kind, item, item.expires_on if eff.get("whole") else None)
            if success and eff.get("on_success") == "protect":
                ctx.engine._apply_condition(holder, CONDITION_PREFIX + "effect_guard", ctx.source, ctx.actor.entity_id,
                    expires_on=typed_executor.effect_expiry(ctx, eff, holder, condition=True),
                    data={"ends_with_instance": key, "contest": eff["contest"], "dc": ctx.numbers["save_dc"], "label": f"Guarded: {label}"})
            elif success and eff.get("on_success") == "aggravate":
                ctx.engine._update_condition_data(holder, item, {**item.data, "treatment_dc": eff["amount"]}, ctx.source)
                if ctx.save_result and ctx.save_dc - ctx.save_result.total >= 5:
                    typed_executor.run_effects(replace(ctx, target=holder, targets=[holder]),
                                               [{**eff["clock"], "failures": 1, "ends_with_instance": key}])
            elif success and eff.get("on_success") == "reinforce":
                data = item.data.copy()
                escape = data["action_escape"]
                data["action_escape"] = {**escape, "dc": escape["dc"] + eff["amount"], "reinforced": True}
                if repeat := data.get("repeat_save"):
                    data["repeat_save"] = {**repeat, "dc": repeat["dc"] + eff["amount"]}
                ctx.engine._update_condition_data(holder, item, data, ctx.source)
            elif success and eff.get("on_success") == "reduce":
                typed_executor._modifier(ctx, {**eff, "duration": "until_start_of_your_next_turn"}, item.target_field,
                                         -min(item.value, eff["amount"]), harmful=True)
            elif success and eff.get("on_success") == "shorten":
                from .state_events import record_instance_update
                when = "END_OF_TARGET_NEXT_TURN"
                wording = "now ends with its next turn"
                if steps := eff.get("steps"):
                    # Duration Steps (07/03): below one round, erosion ends it at the next start.
                    deadline = parse_round(item.expires_on)
                    left = deadline[0] - ctx.engine.state.round_number if deadline else 1
                    ladder = [0, 1, 10, 100, 600, 4800, 14400]
                    rounds = ladder[max(0, sum(left > n for n in ladder) - steps)]
                    if rounds:
                        when = round_token(ctx.engine, rounds)
                        wording = "now lasts one round" if rounds == 1 else f"now lasts {rounds} rounds"
                    else:
                        when, wording = "START_OF_TARGET_NEXT_TURN", "now ends at the start of its next turn"
                item.expires_on = typed_executor.effect_expiry(ctx, {"expires_on": when}, holder, condition=kind == "condition")
                record_instance_update(ctx.engine, holder, kind, key, item)
                note(ctx.engine, ctx.source, ctx.actor, f"{holder.display_name}'s {label} {wording}.", (holder,))
            elif success and eff.get("on_success", "end") != "suppress":
                _remove(ctx, holder, kind, key, item)
                if companions := eff.get("companions"):
                    from .concentration import technique_of

                    held = typed_executor.active(ctx.engine, ctx.actor, companions["recorded_in"])
                    if held and technique_of(ctx.engine, item.source_definition_id) in held.data["rule"]["records"]:
                        uses = {event.payload.get("instance_id") or event.payload.get("modifier_id"): event.transaction_id
                                for event in ctx.engine.events if event.event_type in ("CONDITION_APPLIED", "MODIFIER_APPLIED")
                                and event.actor_id == item.source_actor_id and holder.entity_id in event.target_ids}
                        for other_kind, other_key, other in found(ctx.engine, holder, {"select": "any"}):
                            if key in uses and uses.get(other_key) == uses[key] and technique_of(
                                    ctx.engine, other.source_definition_id).removeprefix("passive:") in companions["of"]:
                                _remove(ctx, holder, other_kind, other_key, other)
                if (prefix or eff.get("remember")) and kind == "condition":
                    ctx.damage_cache["ended_condition"] = item.condition_id.removeprefix(f"{CONDITION_PREFIX}state.{prefix}_" if prefix else CONDITION_PREFIX)
                    if eff.get("turn_hit"):
                        attack = ctx.typed["triggering_attack_spec"]
                        damage = ctx.damage_cache["ended_condition"].upper()
                        attack.update(damage_type=damage, damage_types=[damage], ignore_resistance=eff.get("ignore_resistance", False))
                        ctx.damage_cache["turn_hit"] = attack
                if maker is not None and eff.get("return_to") and item.condition_id.removeprefix(CONDITION_PREFIX) in eff["return_to"]:
                    from .typed_reactions import _of_event

                    back = replace(ctx, target=maker, targets=[maker], typed={**ctx.typed, "from_holder": holder.entity_id})
                    typed_executor.run_effects(back, _of_event(eff["to_maker"], {"condition": item.condition_id.removeprefix(CONDITION_PREFIX)}))
                ended += 1
                note(ctx.engine, ctx.source, ctx.actor, f"{ctx.actor.display_name} ends {holder.display_name}'s {label}.", (holder,))
                typed_executor.run_effects(replace(ctx, target=holder, targets=[holder]), eff.get("ended") or [])
            elif success or eff.get("on_failure") == "suppress":
                rounds, by, wording = _when(eff, ctx, holder, eff.get("success_rounds") if success else eff.get("failure_rounds"))
                held_by = eff.get("parent_condition") and typed_executor.parent_instance_id(holder, eff["parent_condition"], ctx.source, ctx.actor.entity_id)
                suppress(holder, kind, key, item, engine=ctx.engine, rounds=rounds, by=by, repeat=repeat, of=ctx.source if eff.get("latest") else None, save_again=eff.get("save_again", False),
                         at="scene" if held_by else "start" if eff.get("until") in ("actor_start", "holder_start") else "end", held_by=held_by)
                note(ctx.engine, ctx.source, ctx.actor, f"{ctx.actor.display_name} suppresses {holder.display_name}'s {label} {wording}.", (holder,))
            else:
                note(ctx.engine, ctx.source, ctx.actor, f"{ctx.actor.display_name}'s check fails to move {holder.display_name}'s {label}.", (holder,))
            if not success and eff.get("use_kept_on_failure"):  # "once you succeed ... you cannot use it again"
                from .typed_executor import run_effects
                run_effects(ctx, [{"type": "gain_resource", "applies_to": "self", "resource_id": resource, "flat": amount}
                                  for resource, amount in ctx.action.costs if resource.startswith("resource:uses.")])
            if not success:
                typed_executor.run_effects(replace(ctx, typed={**ctx.typed, "tried": key}), eff.get("failed") or [])
            typed_executor.run_effects(replace(ctx, target=holder, targets=[holder]), beaten)
            if not success and eff.get("failure_advantage"):
                _steady(ctx, holder, label, eff["failure_advantage"])
        for _ in range(min(ended, eff.get("most", ended)) if eff.get("each") else 0):  # "plus 4d10 for each effect stripped"
            typed_executor.run_effects(replace(ctx, target=holder, targets=[holder]), eff["each"])

def _steady(ctx: Any, holder: Any, name: str, rule: dict[str, Any]) -> None:
    """Calm the Wild Meridian's "Failed Check: The instability remains, but creatures of your choice inside the affected area have
    Advantage on saving throws against it until the start of your next turn": the holder gets Advantage on saves against what the
    named conditions impose (combat/save_adjustments.py reads it)."""
    against = [str(value).lower() for value in rule.get("against") or []]
    ctx.engine._apply_condition(holder, "condition:typed.save_against", ctx.source, ctx.actor.entity_id, expires_on="START_OF_SOURCE_NEXT_TURN",
                                data={"rule": {"save_against": {"mode": "ADVANTAGE", "against": against, "abilities": [], "next": False}},
                                      "label": f"Advantage on saving throws against {', '.join(against) or name} until the start of {ctx.actor.display_name}'s next turn"})
    note(ctx.engine, ctx.source, ctx.actor, f"{holder.display_name} has Advantage on saving throws against {name} until the start of "
         f"{ctx.actor.display_name}'s next turn.", (holder,))


def restore_suppressed(engine: Any, holder: Any, row: dict[str, Any]) -> None:
    """Restore one selected live suppression row and retire its clock.

    Halo Eater's three-success restoration and this module's timed hooks share
    this evented path. Missing/expired instances are retired, never recreated.
    """
    item = (holder.conditions if row["kind"] == "condition" else holder.modifiers).get(row["key"])
    holder.turn_flags[SUPPRESSED_FLAG] = [r for r in holder.turn_flags.get(SUPPRESSED_FLAG, []) if r != row]
    if item is None:
        return
    if row["kind"] == "condition":
        item.condition_id = row["original"]
    else:
        item.target_field = row["original"]
    record_instance(engine, holder, row["kind"], item)


def _return_at(engine: Any, actor: Any, boundary: str, *, nominal: bool = False) -> None:
    for holder in list(engine.state.actors.values()):
        rows = list(holder.turn_flags.get(SUPPRESSED_FLAG) or [])
        if not rows:
            continue
        for row in rows:
            ender = row.get("by") or holder.entity_id
            if (row.get("boundary", row.get("at", "end")) != boundary or ender != actor.entity_id
                    or not custom_turn_due(actor, row["turn"], holder.turn_flags, "suppression:" + row["key"], nominal=nominal)):
                continue
            restore_suppressed(engine, holder, row)
            item = holder.conditions.get(row["key"]) if row.get("save_again") else None
            if item is not None and item.data.get("origin_save"):
                engine.resolve_repeat_save(holder, row["key"], item, dict(item.data["origin_save"]), "END_OF_TURN")


def suppressed_effects_return(engine: Any, actor: Any) -> None:
    for row in list(actor.turn_flags.get(SUPPRESSED_FLAG) or []):
        if row.get("repeat") and actor.active:
            left = row["repeat"]
            roll = engine._roll_save(actor, left["ability"].upper(), left["dc"], left["source"])
            if roll is not None and roll.total >= left["dc"]:
                if left["successes"] <= 1:
                    restore_suppressed(engine, actor, row)
                else:
                    actor.turn_flags[SUPPRESSED_FLAG] = [{**r, "repeat": {**left, "successes": left["successes"] - 1}} if r == row else r
                                                         for r in actor.turn_flags[SUPPRESSED_FLAG]]
    _return_at(engine, actor, "end")


def suppressed_effects_return_at_start(engine: Any, actor: Any) -> None:
    _return_at(engine, actor, "start")


def nominal_return(engine: Any, actor: Any, checkpoint: str) -> None:
    _return_at(engine, actor, "start" if checkpoint == "START_OF_TURN" else "end", nominal=True)


_HIDDEN = "hidden_expiry_round_skipped:"


def saved_lifetime(holder: Any, marker: Any) -> dict[str, Any]:
    """Read/retire a hidden original's runtime clock for Spirit and benefit suppression."""
    key = _HIDDEN + marker.instance_id
    clock = (marker.data or {}).get("lifetime") or {}
    return {**clock,
            "skipped": int(clock.get("skipped", 0)) + int(holder.turn_flags.pop(key, 0)),
            "expired": int(holder.turn_flags.pop(key + ":expired", 0))}


def nominal_hidden_lifetimes(engine: Any, actor: Any, checkpoint: str) -> None:
    """Advance only captured lifetime records; never restore or activate gameplay."""
    for holder in engine.state.actors.values():
        for marker in holder.conditions.values():
            clock = (marker.data or {}).get("lifetime")
            if not isinstance(clock, dict):
                continue
            parsed = parse(clock.get("expiry"))
            if parsed is None or parsed[1] != actor.entity_id:
                continue
            key = _HIDDEN + marker.instance_id
            if checkpoint == "START_OF_TURN":
                holder.turn_flags[key] = int(holder.turn_flags.get(key, 0)) + 1
            skipped = int(clock.get("skipped", 0)) + int(holder.turn_flags.get(key, 0))
            if due(engine, clock.get("expiry"), actor.entity_id if checkpoint == "END_OF_TURN" else None,
                   skipped=skipped):
                holder.turn_flags[key + ":expired"] = 1


def lifetime(engine: Any, holder: Any, effect: Any) -> dict[str, Any]:
    expiry = str(effect.expires_on or "")
    source = engine.state.actors.get(effect.source_actor_id or "")
    if expiry == "START_OF_SOURCE_NEXT_TURN" and source is not None:
        expiry = token("start", source.entity_id, int(source.turns_started) + 1)
    elif expiry in ("START_OF_SELF_NEXT_TURN", "START_OF_TARGET_NEXT_TURN"):
        expiry = token("start", holder.entity_id, int(holder.turns_started) + 1)
    elif expiry == "END_OF_CURRENT_TURN":
        current = engine.state.actors.get(engine.state.current_actor_id)
        if current is not None:
            expiry = token("end", current.entity_id, int(current.turns_started))
    elif expiry == "END_OF_HOLDER_NEXT_TURN":
        turn = int(holder.turns_started) + (engine.state.current_actor_id != holder.entity_id)
        expiry = token("end", holder.entity_id, turn)
    elif expiry.startswith("END_OF_SOURCE_TURN_AT:") and source is not None:
        expiry = token("end", source.entity_id, int(expiry.rsplit(":", 1)[-1]))
    bound = 0
    if expiry == "CONCENTRATION_END" and source is not None:
        from .concentration import held, made_at
        casts = [c for _, c in held(source)] + ([source.concentration] if source.concentration else [])
        sequence = made_at(getattr(effect, "instance_id", None) or getattr(effect, "modifier_id", ""), effect)
        casts = [c for c in casts if c.source_definition_id == effect.source_definition_id
                 and (sequence is None or int(c.started_sequence) <= sequence)]
        if casts:
            bound = max(int(c.started_sequence) for c in casts)
    skipped = skipped_expiry_slots(holder, effect)
    return {"expiry": expiry, "cast": bound, "source_actor_id": effect.source_actor_id or "",
            "source": effect.source_definition_id, **({"skipped": skipped} if skipped else {})}


def alive(engine: Any, clock: dict[str, Any]) -> bool:
    if clock.get("expired"):
        return False
    expiry = clock.get("expiry")
    if expiry == "CONCENTRATION_END":
        from .concentration import held
        source = engine.state.actors.get(clock.get("source_actor_id"))
        if source is None or not source.active:
            return False
        casts = [c for _, c in held(source)] + ([source.concentration] if source.concentration else [])
        return any(c.source_definition_id == clock.get("source") and int(c.started_sequence) == int(clock.get("cast") or 0)
                   for c in casts)
    return not due(engine, expiry, skipped=int(clock.get("skipped", 0)))


def ability_of(engine: Any, source: str) -> str:
    """The ability an action, or one of its options, belongs to."""
    typed = (getattr(catalog_action(engine, source), "parameters", None) or {}).get("typed") or {}
    return str(typed.get("option_of") or typed.get("source") or source)


def fades(ctx: Any, row: dict[str, Any]) -> None:
    """What this ability does to its target now ends after ``duration`` instead."""
    from .state_events import record_instance_update
    from .typed_executor import effect_subjects, effect_expiry

    for holder in effect_subjects(ctx, row, harmful=False):
        for kind, instances in (("condition", holder.conditions), ("modifier", holder.modifiers)):
            for key, model in list(instances.items()):
                if ability_of(ctx.engine, model.source_definition_id) == ability_of(ctx.engine, ctx.source) and model.source_actor_id == ctx.actor.entity_id:
                    model.expires_on = effect_expiry(ctx, row, holder, condition=kind == "condition")
                    record_instance_update(ctx.engine, holder, kind, key, model)


def restore(engine: Any, holder: Any, document: dict[str, Any], clock: dict[str, Any], *, modifier: bool = False) -> None:
    """Restore original provenance/lifetime; explicit source flags may survive inactivity."""
    persists = (document.get("data") or {}).get("persists_while_inactive") == 1
    if (not holder.active and not persists) or not alive(engine, clock):
        return
    from .gate2_runtime_models import ConditionInstance, ModifierInstance
    model = (ModifierInstance if modifier else ConditionInstance).model_validate(document)
    model.expires_on = clock.get("expiry") or model.expires_on
    if clock.get("skipped"):
        holder.turn_flags[expiry_key(model)] = int(clock["skipped"])
    if modifier:
        holder.modifiers[model.modifier_id] = model
    else:
        holder.conditions[model.instance_id] = model
    from .state_events import record_instance_update

    record_instance_update(engine, holder, "modifier" if modifier else "condition",
                           model.modifier_id if modifier else model.instance_id, model)
