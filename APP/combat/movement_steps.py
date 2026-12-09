"""Strict movement-step checkpoint with a scoped, read-only distance context.

A hook that asks a player a question raises ext.ControllerPause, a BaseException, so it
unwinds the intent here rather than being reported as a failed checkpoint; the leave-reach
Opportunity Attack asked mid-route uses the same control flow.
"""
from types import MappingProxyType
from contextlib import contextmanager
from .control_flow import CheckpointError


@contextmanager
def opportunity_policy(engine, actor, ignore_oa_from, path=()):
    """Scope every native route, restoring the enclosing route on every exit."""
    old_ignore = getattr(engine, '_movement_ignore_oa', None)
    old_step = getattr(engine, '_movement_step_oa', None)
    old_route = getattr(engine, '_movement_route_context', None)
    engine._movement_route_context = MappingProxyType({'actor_id':actor.entity_id,'path':tuple(path),'ignore_oa_from':tuple(ignore_oa_from),'intent_id':getattr(getattr(engine,'_active_intent',None),'intent_id',None)})
    engine._movement_ignore_oa = (actor.entity_id, tuple(ignore_oa_from))
    try:
        yield
    finally:
        engine._movement_ignore_oa = old_ignore
        engine._movement_step_oa = old_step
        engine._movement_route_context = old_route


def opportunity_exempt(engine, mover, reactor_id):
    """Pure query of the current willing step's snapshotted OA exemptions."""
    step = getattr(engine, '_movement_step_oa', None) or {}
    if step.get('actor_id') != mover.entity_id:
        return False
    return bool(step.get('disengaged') or step.get('free')
                or reactor_id in (step.get('ignore') or ())
                or mover.turn_flags.get('spark_step_ignore_oa_from') == reactor_id)


def context(engine, actor):
    """The read-only context of the movement in progress, for the creature making it.

    Keys (all transient; never stored in fight state, restored across nesting):
      * ``travelled_ft`` -- whole feet of THIS route already covered (geometric route length so far).
      * ``remaining_ft`` -- whole feet of THIS route still to come (geometric route length left), NOT the
        feet the creature may still spend. Route length ignores terrain cost, dragging and flight, so it is
        not a movement budget; use ``allowance_ft`` for that.
      * ``destination`` -- the route's own chosen endpoint (``Position`` or ``None``), the square the complete
        canonical path was validated against, so a whole-route rule can answer on the very first step.
      * ``allowance_ft`` -- the movement allowance in whole feet that actually governs THIS movement (``None``
        outside a step): the mover's remaining ordinary movement in the route's mode, or, when ``granted`` is
        true, the grant's own remaining budget. The budget to price a rule against, never ``remaining_ft``.
      * ``mode`` -- the movement mode in play, ``'walk'``, ``'fly'`` or ``'jump'`` (``None`` outside a step).
      * ``granted`` -- true when ``allowance_ft`` is a grant's budget rather than the mover's ordinary
        allowance, so a rule can pick the grant-aware route builder instead of the native candidate list.
      * ``forced`` / ``source_id`` -- present only for forced-displacement attempts.

    Empty outside a step, or for another creature."""
    value = getattr(engine, '_movement_step_context', None) or {}
    return value if value.get('actor_id') == actor.entity_id else {}


def _step_replies(point, engine, mover, previous, nxt, intent):
    """The engine's step checkpoint rules for ``point``, one at a time, so the caller can stop between them.

    ``movement_attempt`` runs before a step is paid; ``movement_step`` and ``forced_movement_step`` after it
    is entered. ``forced_movement_attempt`` has no engine rule.
    """
    if point == 'movement_attempt':
        from .ext.approach_lock import stop_at_the_line
        yield stop_at_the_line(engine, mover, previous, nxt, intent)
    elif point == 'movement_step':
        from .ext.zone_tick_producers import center_approach
        yield landed(engine, mover, previous, nxt, intent)
        yield answer_at_step(engine, mover, previous, nxt, intent)
        yield center_approach(engine, mover, previous, nxt, intent)
    elif point == 'forced_movement_step':
        from .ext.zone_tick_producers import center_approach
        yield center_approach(engine, mover, previous, nxt, intent)


def checkpoint(engine, mover, previous, nxt, intent, *, travelled_ft, remaining_ft, point='movement_step', source_id=None,
               destination=None, allowance_ft=None, mode=None, granted=False, spend_ft=None):
    if point == 'movement_attempt':
        oa_scope = getattr(engine, '_movement_ignore_oa', None) or ('', ())
        engine._movement_step_oa = {
            'actor_id': mover.entity_id,
            'disengaged': bool(mover.turn_flags.get('disengaged')),
            'free': int(mover.turn_flags.get('oa_free_ft') or 0) > 0,
            'ignore': tuple(oa_scope[1]) if oa_scope[0] == mover.entity_id else (),
        }
    old = getattr(engine, '_movement_step_context', None)
    engine._movement_step_context = MappingProxyType({'actor_id': mover.entity_id,
        'travelled_ft': travelled_ft, 'remaining_ft': remaining_ft, 'destination': destination,
        'allowance_ft': allowance_ft, 'mode': mode, 'granted': bool(granted), 'spend_ft': spend_ft,
        **({'forced': True, 'source_id': source_id} if point.startswith('forced_') else {})})
    try:
        replies = []
        expected = previous if point.endswith('movement_attempt') else nxt
        def valid():
            return mover.active and mover.position == expected and (
                engine.state.terminal_result is None or getattr(engine, '_final_rider_active', False))
        if not valid():
            return replies
        for reply in _step_replies(point, engine, mover, previous, nxt, intent):
            if reply is None:
                if not valid():
                    break
                continue
            if not isinstance(reply, dict) or set(reply) - {'stop', 'source_id', 'label'}:
                raise ValueError('unsupported movement_step reply')
            if reply.get('stop') is not True:
                raise ValueError('a movement interruption must stop the move')
            if not all(isinstance(reply.get(k), str) and reply[k] for k in ('source_id', 'label')):
                raise ValueError('a movement interruption needs a source and readable label')
            engine._append_event('GM_RIDER', reply['source_id'], actor_id=mover.entity_id,
                payload={'rider': reply['label']})
            replies.append(reply)
            # Keep completed effects; later interruptions cannot spend resources
            # against a path that a preceding subscriber already stopped.
            break
        return replies
    except CheckpointError:
        raise
    except Exception as exc:
        raise CheckpointError(f'{point} failed: {exc}') from exc
    finally:
        engine._movement_step_context = old


def route(engine, actor):
    """Read-only accepted voluntary route, shared by movement-dependent riders.

    Includes the starting position. Nested routes restore their parent; quotes
    and movement outside native resolution return an empty mapping.
    """
    value = getattr(engine, '_movement_route_context', None) or {}
    return value if value.get('actor_id') == actor.entity_id else {}


def landed(engine, mover, previous, nxt, intent):
    from . import zones
    if zones.on_step(engine, mover, previous, nxt):
        return {"stop":True, "source_id":"system:combat.zone_movement",
                "label":f"{mover.display_name} stops here after the area's effects."}
    return None


def _feet(engine, a, b) -> int:
    return int(engine.grid.distance_ft(a, b))


def _walked(engine, mover, previous, nxt) -> list:
    path = list((route(engine, mover) or {}).get("path") or ())
    return path[:path.index(nxt) + 1] if nxt in path else [previous, nxt]


def answer_at_step(engine, mover, previous, nxt, intent) -> None:
    if not mover.active or mover.position != nxt or not getattr(engine, "typed_actor_ids", None):
        return None
    from . import typed_reactions

    walked = _walked(engine, mover, previous, nxt)

    def inside(watcher, radius: int, steps: list) -> int:
        return sum(_feet(engine, a, b) for a, b in zip(steps, steps[1:])
                   if _feet(engine, a, watcher.position) <= radius and _feet(engine, b, watcher.position) <= radius)

    def radius(row: dict, watcher) -> int:
        if row.get("natural_reach"):
            from .ext.reach_bonus import natural_reach_ft

            return natural_reach_ft(engine, watcher)
        return int(row.get("range_ft") or 5)

    def entered(row: dict, watcher) -> bool:
        radius_ft = radius(row, watcher)
        anchors = [watcher] if row.get("self_only") else [a for a in engine.state.actors.values() if a.active and a.team_id == watcher.team_id]
        return any(_feet(engine, previous, a.position) > radius_ft >= _feet(engine, nxt, a.position) for a in anchors)

    def reached(row: dict, watcher) -> bool:
        radius_ft, need = radius(row, watcher), int(row.get("min_move_ft") or 0)
        if need <= 0:
            return False
        key = f"step_reaction_distance:{row.get('feature_id')}:{watcher.entity_id}"
        prior = int(mover.turn_flags.get(key, 0) or 0)
        before, now = inside(watcher, radius_ft, walked[:-1]), inside(watcher, radius_ft, walked)
        # ``prior`` already counts the feet walked inside the range on the earlier steps of this route and on the routes
        # committed before it, so this step adds only what it walked itself (``now - before``). The threshold is met on a step
        # when the running total passes it, not when the route's own earlier feet are counted a second time.
        step_ft = max(0, now - before)
        mover.turn_flags[key] = prior + step_ft
        return prior < need <= prior + step_ft

    total = sum(_feet(engine, a, b) for a, b in zip(walked, walked[1:]))
    typed_reactions.dispatch_creature_reactions(engine, mover, "enters_range", accept=entered, at_step=True)
    if mover.active and mover.position == nxt:
        typed_reactions.dispatch_creature_reactions(engine, mover, "moved", moved_ft=total, accept=reached, at_step=True)
    return None


def stop_movement(ctx, row: dict) -> None:
    """The creature's current move ends where it stands (a failed save against a trap on its path)."""
    for target in ctx.targets or ([ctx.target] if ctx.target is not None else []):
        if target is None or not target.active or not context(ctx.engine, target):
            continue
        target.turn_flags["movement_interrupted_sequence"] = ctx.engine.state.event_sequence + 1
        ctx.engine._append_event("PASSIVE_TRIGGERED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(target.entity_id,),
                                 payload={"log": f"{target.display_name}'s movement ends here."})


def spend(engine, actor, feet):
    """Pay an optional step rider from this native route's actual allowance.

    The route owns grant/ordinary accounting. Outside native checkpoints the
    fallback is ordinary movement. False means insufficient feet; no mutation.
    The transient callback is never stored in fight state.
    """
    callback = context(engine, actor).get('spend_ft')
    if callback is not None:
        return callback(feet)
    if type(feet) is not int or feet < 0 or actor.movement_remaining_ft < feet:
        return False
    actor.movement_remaining_ft -= feet
    return True
