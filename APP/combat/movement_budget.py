"""Ordinary movement reconciliation for Speed changes and immobilization.

Only the withheld initial allowance is restored. Movement already spent, Dash,
and separate granted movement are never refunded by removing a condition.
"""

from typing import Any

from .canonical import canonical_sha256
from .hook_queries import actor_action
from .read_queries import invariant_memo

WITHHELD = 'movement_withheld_ft'
FLAG = "movement_safety_blocked"


def edge_key(path):
    """Full 3D first-step identity, independent of a route's final destination."""
    if len(path) < 2:
        return None
    return FLAG + ':edge:' + '>'.join(f'{p.x},{p.y},{p.z}' for p in path[:2])


def _movement_state(engine: Any) -> str:
    """Fingerprint mechanical inputs, excluding counters and our own vetoes.

    Include all actors' conditions, resources and flags: reactions and movement
    plug-ins can depend on them, not just Speed. Grid terrain and persisted
    zones/objects cover occupancy and path changes. A changed input permits a
    fresh attempt; a new decision/event number alone must not permit a retry.
    This is computed only for interrupted routes and stores a string, not state.
    """
    actors = {key: actor.model_dump(mode="json") for key, actor in engine.state.actors.items()}
    for actor in actors.values():
        actor["turn_flags"] = {key: value for key, value in actor["turn_flags"].items()
                               if not key.startswith(FLAG + ":")}
    grid = engine.grid
    return canonical_sha256({
        "actors": actors,
        "zones": {key: zone.model_dump(mode="json") for key, zone in engine.state.zones.items()},
        "objects": {key: obj.model_dump(mode="json") for key, obj in engine.state.objects.items()},
        "grid": {"width": grid.width, "height": grid.height, "square_size_ft": grid.square_size_ft,
                 "blocked": sorted(grid.blocked), "opaque": sorted(grid.opaque),
                 "cover": sorted(grid.cover), "qi_hazard": sorted(grid.qi_hazard),
                 "costs": sorted((x, y, cost) for (x, y), cost in grid.base_movement_cost.items())},
    })


def movement_allowed(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    if candidate.kind.value != "MOVE":
        return None
    # Speed has no destination/path dependency. Keep projected actors/origins
    # separate and reuse only inside the unchanged, pure candidate pass.
    actor_key = actor_action(engine, actor)
    if invariant_memo(engine, ('movement_safety_speed', actor_key),
                      lambda: engine._effective_speed(actor)) <= 0:
        return False
    # Suppress only unchanged failures. Legacy integer flags lack the blocking
    # state and cannot safely forbid a recovered route in an old saved fight.
    destination = candidate.destination
    key = f"{FLAG}:{actor.position.x},{actor.position.y}>{destination.x},{destination.y}"
    blocked_state = actor.turn_flags.get(key)
    failures = {value for name, value in actor.turn_flags.items()
                if name.startswith(FLAG + ':') and isinstance(value, str)}
    if not failures:
        return None
    state = invariant_memo(engine, ('movement_safety_state', actor_key),
                           lambda: _movement_state(engine))
    if isinstance(blocked_state, str) and blocked_state == state:
        return False
    edge = edge_key(candidate.canonical_path)
    if edge is not None and actor.turn_flags.get(edge) == state:
        return False
    return None


def interrupted_movement(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    if event_type != "MOVEMENT_COMMITTED":
        return
    payload = kwargs.get("payload") or {}
    if not payload.get("interrupted") or payload.get("cost_ft") != 0 or len(payload.get("path") or []) > 1:
        return
    actor = engine.state.actors.get(kwargs.get("actor_id"))
    intent = getattr(engine, "_active_intent", None)
    destination = getattr(intent, "destination", None)
    if actor is not None and destination is not None:
        # A recorded interruption sequence stops this move, not future moves.
        # Do not turn a paid, one-shot response into a persistent route veto.
        # Older receipts from another action retain the normal safety policy.
        accepted = next((event for event in reversed(engine.events)
                         if event.event_type == 'INTENT_ACCEPTED'
                         and event.trigger_or_intent_id == getattr(intent, 'intent_id', None)
                         and event.actor_id == actor.entity_id), None)
        interrupted_at = int(actor.turn_flags.get('movement_interrupted_sequence') or 0)
        if accepted is not None and accepted.sequence < interrupted_at <= engine.state.event_sequence:
            return
        key = f"{FLAG}:{actor.position.x},{actor.position.y}>{destination.x},{destination.y}"
        state = _movement_state(engine)
        actor.turn_flags[key] = state
        candidate = getattr(engine, '_active_candidate', None)
        edge = edge_key(candidate.canonical_path) if candidate is not None else None
        if edge is not None:
            actor.turn_flags[edge] = state

def condition_speed(engine, actor):
    """Composed Speed, or None when immobilization owns the pool contract."""
    from .typed_executor import condition_rules
    if any(c.condition_id == 'condition:core.grappled' for c in actor.conditions.values()) or any(
            row.get('speed_zero') for row in condition_rules(actor)):
        return None
    return max(0, engine._effective_speed(actor))


def speed_changed(engine, actor, change, source, *, reason='speed', current_turn_only=True):
    """Journal a signed Speed delta in the unspent pool, clamped at zero.

    Consumers supply the effective difference, after stacking/halving. Preserve
    spent movement and extra grants, clamp at zero, and refresh movement-owner
    baselines so a subsequent technique does not apply the same delta again.
    Explicit changes default to the current actor only; removal can update a
    holder's retained pool between turns with current_turn_only=False.
    """
    current = engine.state.current_actor_id == actor.entity_id
    if not change or (current_turn_only and not current) or not actor.turns_started:
        return
    before = int(actor.movement_remaining_ft)
    actor.movement_remaining_ft = max(0, before + int(change))
    # Mode conversion subtracts the walking allowance under which this pool
    # was granted (flight.remaining). Replacing that allowance must replace
    # its basis too; otherwise a 5-ft walking pool can leave no flying feet.
    actor.turn_flags["movement_allowance_adjustment_ft"] = int(
        actor.turn_flags.get("movement_allowance_adjustment_ft", 0)) + int(change)
    if current:
        turn_allowance(engine, actor, max(0, engine._effective_speed(actor)))
    delta = actor.movement_remaining_ft - before
    # Even an exhausted pool must journal the replaced mode-conversion basis.
    engine._append_event('MOVEMENT_GRANTED', source, actor_id=actor.entity_id,
        payload={'distance_ft': delta, 'remaining_ft': actor.movement_remaining_ft,
                 'reason': reason, 'allowance_replaced': True,
                 'log': f'{actor.display_name} has {actor.movement_remaining_ft} feet of movement left after the Speed change.'})


def turn_allowance(engine, actor, speed):
    """Let a movement owner (a controlled mount) replace the initial allowance, not grant extra feet."""
    from .mounts import mounted_allowance
    value = mounted_allowance(engine, actor, speed)
    if value is None:
        return speed
    if type(value) is not int or value < 0:
        raise ValueError('one turn_movement_allowance provider may return nonnegative integer feet')
    return value


def limit(engine, actor, available):
    """Apply independent movement-owner ceilings (a controlled mount's ledger) without increasing a pool."""
    from .mounts import mounted_remaining
    value = mounted_remaining(engine, actor)
    if value is None:
        return available
    if type(value) is not int or value < 0:
        raise ValueError('ordinary_movement_limit requires nonnegative integer feet')
    return min(available, value)


def start_turn(engine, actor):
    """Snapshot unheld Speed after turn-start expirations, before turn actions."""
    if not actor.active or actor.life_state not in (None, 'CONSCIOUS') or engine._effective_speed(actor) > 0:
        return
    from .typed_executor import condition_rules
    conditions = {}
    for key, condition in actor.conditions.items():
        single = actor.model_copy(update={'conditions': {key: condition}})
        if condition.condition_id == 'condition:core.grappled' or any(
                row.get('speed_zero') for row in condition_rules(single)):
            continue
        conditions[key] = condition
    from .motion import _active
    occupied = any(r.get("speed_zero") for r in _active(engine, actor, "occupied"))
    if not occupied and len(conditions) == len(actor.conditions):
        return
    unheld = actor.model_copy(update={'conditions': conditions})
    # Snapshot the same owned allowance as a mobile turn, including genesis.
    # This shallow view retains the actor's turn_flags so its movement owner
    # also records the baseline used for later Speed reconciliation.
    from .motion import speed_adjustment
    speed = unheld.speed_ft + speed_adjustment(engine, unheld) if occupied else engine._effective_speed(unheld)
    feet = max(0, turn_allowance(engine, unheld, speed))
    if feet:
        actor.turn_flags[WITHHELD] = feet


def condition_removed(engine, event, ended_effect=None):
    # An effect can expire at a different creature's boundary. Reconcile the
    # holder's retained readout too, before its next turn refreshes the pool.
    if ended_effect is not None:
        from .gate2_runtime_models import ConditionInstance
        removed = ConditionInstance.model_validate(ended_effect)
        holder = engine.state.actors.get(removed.target_id)
        if holder is not None and not holder.turn_flags.get(WITHHELD, 0):
            previous = holder.model_copy(update={'conditions': {
                **holder.conditions, removed.instance_id: removed}})
            before = condition_speed(engine, previous)
            after = condition_speed(engine, holder)
            if before is not None and after is not None and after < before:
                speed_changed(engine, holder, after - before, event.source_definition_id,
                              current_turn_only=False)
    actor = engine.state.actors.get(engine.state.current_actor_id)
    if actor is None or (actor.entity_id not in event.target_ids and not (
            ended_effect and removed.condition_id == 'condition:typed.grappled' and removed.source_actor_id == actor.entity_id)):
        return
    withheld = actor.turn_flags.get(WITHHELD, 0)
    speed = engine._effective_speed(actor)
    if not withheld or speed <= 0 or not actor.active or actor.life_state not in (None, 'CONSCIOUS'):
        return
    actor.turn_flags.pop(WITHHELD)
    restored = min(withheld, speed)
    restored = max(0, limit(engine, actor, actor.movement_remaining_ft + restored)
                   - actor.movement_remaining_ft)
    actor.movement_remaining_ft += restored
    engine._append_event('MOVEMENT_ALLOWANCE_RESTORED', event.source_definition_id,
        actor_id=actor.entity_id, payload={'restored_ft': restored,
            'remaining_ft': actor.movement_remaining_ft,
            'log': (f'{actor.display_name} can move again: {restored} feet of unspent movement restored.'
                    if restored else f'{actor.display_name} has no unspent movement to restore.')})
