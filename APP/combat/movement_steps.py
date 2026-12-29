"""Strict movement-step checkpoint with a scoped, read-only distance context.

A hook that asks a player a question raises ControllerPause, a BaseException, so it
unwinds the intent here rather than being reported as a failed checkpoint; the leave-reach
Opportunity Attack asked mid-route uses the same control flow.
"""
from __future__ import annotations

from typing import Any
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
        from . import phasing
        from .zones import edge_save
        from .prepared_attack import leaving_space
        yield leaving_space(engine, mover, previous, nxt)
        yield edge_save(engine, mover, previous, nxt)
        yield phasing.attempt(engine, mover, nxt)
    elif point == 'movement_step':
        from .zones import center_approach
        yield landed(engine, mover, previous, nxt, intent)
        yield answer_at_step(engine, mover, previous, nxt, intent)
        yield center_approach(engine, mover, previous, nxt, intent)
    elif point == 'forced_movement_step':
        from .zones import center_approach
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
        if point == 'movement_step':
            # The step just taken spends granted terrain-free feet (a glide that ignores Difficult
            # Terrain) by its geometric length, beside the oa_free_ft balance the leave-reach gate
            # spends; ordinary movement after the grant is spent pays for difficult ground again.
            from .motion import spend_terrain_free
            spend_terrain_free(mover, engine.grid.distance_ft(previous, nxt))
            from .typed_reactions import on_passed
            on_passed(engine, mover, nxt)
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
            from .attack_reach import natural_reach_ft

            return natural_reach_ft(engine, watcher)
        if row.get("melee_reach"):
            return typed_reactions.physical_melee_reach(engine, watcher) or 5
        return int(row.get("range_ft") or 5)

    def entered(row: dict, watcher) -> bool:
        if (row.get("where") or {}).get("descending") and walked[0].z <= nxt.z:
            return False
        radius_ft = radius(row, watcher)
        if row.get("in_sight"):  # it steps out of cover within that range, or comes that near in the open
            def seen(cell) -> bool:
                return _feet(engine, cell, watcher.position) <= radius_ft and engine._line_of_sight_actor_to_cell(watcher, cell)
            return seen(nxt) and not seen(previous)
        anchors = [watcher] if row.get("self_only") else [a for a in engine.state.actors.values() if a.active and a.team_id == watcher.team_id]
        return any(_feet(engine, previous, a.position) > radius_ft >= _feet(engine, nxt, a.position) for a in anchors)

    def reached(row: dict, watcher) -> bool:
        radius_ft, need = radius(row, watcher), int(row.get("min_move_ft") or 0)
        if (row.get("where") or {}).get("straight"):
            from .motion import _straight_run
            return entered(row, watcher) and _straight_run(walked[-(need // engine.grid.square_size_ft + 1):], engine.grid.square_size_ft, need)
        if row.get("crosses"):
            from . import zones

            if row["crosses"] == "a threshold":
                return _feet(engine, nxt, watcher.position) <= radius_ft and zones.crosses_threshold(engine, mover, previous, nxt)
            edge = row["crosses"].removeprefix("the edge of ")
            areas = zones.owned(engine, watcher, edge)
            if edge != row["crosses"]:
                return _feet(engine, nxt, watcher.position) <= radius_ft and zones.crosses_threshold(engine, mover, previous, nxt, areas)

            def feet(steps: list) -> int:
                return sum(_feet(engine, a, b) for a, b in zip(steps, steps[1:])
                           if any(zones._inside(engine, mover, zone, cell) for zone in areas for cell in (a, b)))
            if not need:
                return bool(feet([previous, nxt]))
        else:
            def feet(steps: list) -> int:
                return inside(watcher, radius_ft, steps)
        if need <= 0:
            closer = not row.get("toward") or _feet(engine, nxt, watcher.position) < _feet(engine, previous, watcher.position)
            return closer and not row.get("crosses") and engine._distance_actor_to_actor(watcher, mover) <= radius_ft
        key = f"step_reaction_distance:{row.get('feature_id')}:{watcher.entity_id}"
        prior = int(mover.turn_flags.get(key, 0) or 0)
        before, now = feet(walked[:-1]), feet(walked)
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
    """The creature's current move ends where it stands (a failed save against a trap on its path); ``back``: in the
    space it came from (it is stopped before it crosses a line); ``seize``: the user may walk the feet it had left."""
    for target in ctx.targets or ([ctx.target] if ctx.target is not None else []):
        if target is None or not target.active or not (context(ctx.engine, target) or row.get("teleport")):
            continue
        target.turn_flags["movement_interrupted_sequence"] = ctx.engine.state.event_sequence + 1
        path = list((route(ctx.engine, target) or {}).get("path") or ()) if row.get("back") else []
        if target.position in path[1:]:
            from . import zones

            here, target.position = target.position, path[path.index(target.position) - 1]
            zones.on_moved(ctx.engine, target, here, target.position, forced=True)
        ctx.engine._append_event("PASSIVE_TRIGGERED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(target.entity_id,),
                                 payload={"log": f"{target.display_name}'s movement ends here."})
        if row.get("seize"):
            from .granted_movement import _rider_step

            _rider_step(ctx, {"distance_ft": int(context(ctx.engine, target)["remaining_ft"] or 0), "no_oa": True})


def loop_back(ctx, row: dict) -> None:
    """The creature's current move ends, and it stands again where that move began; ``to``: "previous": in the square it came
    from; "halfway": no farther than half of the way; "inside": in the nearest free space of the user's area ``area``. After a
    teleport: where that began, or the free space nearest to that point."""
    from . import needle, zones
    from .movement_history import latest_start

    engine, target = ctx.engine, ctx.target
    if target is None or not target.active:
        return
    here = target.position
    if context(engine, target):
        path = engine._movement_route_context["path"]
        came = max(path.index(here) - 1, 0)
        start = path[{"previous": came, "inside": came, "halfway": min(came, (len(path) - 1) // 2)}.get(row.get("to"), 0)]
        stop_movement(ctx, row)
    else:
        start = latest_start(engine, target)
        goal = here if row.get("to") == "inside" else start if row.get("to") != "halfway" else start.model_copy(
            update={axis: (getattr(start, axis) + getattr(here, axis)) // 2 for axis in ("x", "y", "z")})
        if goal != start:
            within = [zone.affected_cells for zone in zones.owned(engine, ctx.actor, row["area"])] if row.get("area") else None
            free = [cell for cell in (here, *needle.free_cells(engine, target, engine.grid.distance_ft(start, here)))
                    if within is None or any(cell in cells for cells in within)]
            start = min(free, key=lambda cell: engine.grid.distance_ft(cell, goal), default=start)
    if row.get("exits"):  # Instead of returning, emerge beside another of the user's areas.
        from .save_context import pick
        from .typed_executor import teleport_subject

        occupied = engine._occupied_volumes_except(target.entity_id)
        options = {f"{zone.zone_id}:{needle.cell_id(cell)}": (zone.center, cell)
                   for zone in zones.owned(engine, ctx.actor, "|".join(row["exits"]))
                   if not zones.crosses_threshold(engine, target, start, here, [zone])
                   and engine.grid.distance_ft(here, zone.center) <= row["within_ft"]
                   for cell in engine.grid.cells_in_radius(zone.center, 1) if cell != zone.center
                   and engine.grid.volume_legal(cell, footprint=engine._footprint(target), occupied_cells=occupied)}
        if options and (choice := pick(engine, ctx.actor, "choice:exit", ctx.action.display_name, list(options), subject=target,
                                       labels={k: f"Exit by {p.x},{p.y} at {c.x},{c.y}" for k, (p, c) in options.items()})):
            center, cell = options[choice[0]]
            teleport_subject(ctx, target, cell, unwilling=True)
            if target.position == cell:
                opposite = center.model_copy(update={axis: 2 * getattr(center, axis) - getattr(cell, axis) for axis in ("x", "y")})
                if row.get("follow_opposite") and pick(engine, ctx.actor, "choice:follow", row["follow_opposite"],
                                                       [needle.cell_id(opposite)], subject=target):
                    teleport_subject(ctx, ctx.actor, opposite)
                return
    target.position = start
    zones.note(engine, ctx.source, target, f"The way loops {target.display_name} back to where it started.")
    zones.on_moved(engine, target, here, start, forced=True)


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

CONDITION = "condition:typed.held_at_distance"
MODES = ("closer", "farther", "both", "threshold")  # "threshold": across an area's edge, a door, a gate or a window

#: One plain clause per mode, reused by the condition pill and the refusal line so a newcomer reads the same words
#: in both places.  ``{who}`` is the creature that placed the lock, ``{name}`` the creature it holds.
_CLAUSE = {
    "closer": "{who} holds {name} at arm's length: it cannot willingly walk closer to {who}",
    "farther": "{who} keeps {name} at arm's length: it cannot willingly walk farther away from {who}",
    "both": "{who} pins {name} in place: it cannot willingly move closer to or farther from {who}",
    "threshold": "{name} cannot willingly cross a threshold: the edge of an area, a door, a gate or a window",
}
_STEP = {
    "closer": "{name} stops: it cannot willingly move closer to {who}.",
    "farther": "{name} stops: it cannot willingly move farther from {who}.",
    "both": "{name} stops: it cannot willingly move closer to or farther from {who}.",
    "threshold": "{name} stops: it cannot willingly cross a threshold.",
}


def _sentence(mode: str, who: str, name: str, until: str = "") -> str:
    """The lock's own words: what it does, to whom, and the printed turn it ends on."""
    clause = _CLAUSE.get(mode, _CLAUSE["closer"]).format(who=who, name=name)
    return f"{clause} {until}." if until else f"{clause}."


def records(engine: Any, actor: Any) -> list[dict[str, Any]]:
    """The held-at-distance records on ``actor``, newest last.  Empty for every other creature.

    ``condition_data.held_at_distance`` ("closer") ties a hold to the condition itself.
    ``voluntary_movement.approach_bar`` asks them of every willing step.
    """
    return [{"instance_id": key, "anchor_id": condition.source_actor_id, "mode": condition.data.get("held_at_distance"), **condition.data}
            for key, condition in actor.conditions.items() if condition.condition_id == CONDITION or condition.data.get("held_at_distance")]


def refusal(mode: str, name: str, who: str) -> str:
    """Why the creature stops, for the fight's record."""
    return _STEP[mode].format(name=name, who=who)


def _names(record: dict[str, Any], engine: Any, mover: Any) -> tuple[str, str]:
    actors = getattr(getattr(engine, "state", None), "actors", None)
    anchor = actors.get(str(record.get("anchor_id") or "")) if isinstance(actors, dict) else None
    who = anchor.display_name if anchor is not None else "the creature who placed it"
    return str(record.get("label") or "Held at distance"), who


def measured_from(ctx: Any, row: dict[str, Any]) -> Any:
    """The creature "closer" and "farther" are measured from: the user, or with ``anchor`` "chosen" one the user points out,
    with {"mark": name} the other bearer of that mark of the user's."""
    if isinstance(row.get("anchor"), dict):
        from .typed_executor import bears_mark

        return next((who for who in ctx.engine.state.actors.values() if who.active and who is not ctx.target and bears_mark(who, ctx.actor.entity_id, row["anchor"]["mark"])), ctx.target)
    if row.get("anchor") != "chosen":
        return ctx.actor
    from . import needle

    seen = {who.entity_id: who.display_name for who in (ctx.actor, *ctx.engine.state.actors.values()) if who.active}
    return ctx.engine.state.actors[needle.ask(
        ctx.engine, ctx.intent, needle.checkpoint_id(ctx.engine, "MEASURED_FROM", ctx.source), ctx.actor, "choice:needle.measured_from",
        list(seen), labels=seen, required=True, name=ctx.action.display_name,
        prompt=f"{ctx.action.display_name}: from which creature is the distance measured?")[0]]


def held_at_distance(ctx: Any, effect_row: dict[str, Any]) -> None:
    """Put the printed hold on every declared subject.  No subject, no condition and no rider. See measured_from."""
    from .typed_executor import effect_expiry, effect_subjects

    mode = str(effect_row.get("mode") or "closer").lower()
    if mode not in MODES:
        mode = "closer"
    anchor = measured_from(ctx, effect_row)
    for subject in effect_subjects(ctx, effect_row, harmful=True):
        if subject is anchor:
            continue
        label = "Held at distance"
        who = anchor.display_name
        expires = effect_expiry(ctx, effect_row, subject, condition=True)
        from .status_text import until_words
        until = until_words(ctx.engine, expires, actor=ctx.actor, holder=subject)
        data = {"anchor_id": anchor.entity_id, "mode": mode, "label": label, "until": until,
                **({"within_ft": effect_row["within_ft"]} if effect_row.get("within_ft") else {}),  # free to move this near
                "reading": _sentence(mode, who, subject.display_name, until)}
        ctx.engine._apply_condition(subject, CONDITION, ctx.source, ctx.actor.entity_id, expires_on=expires, data=data)


def held_at_distance_text(engine: Any, holder: Any, row: dict[str, Any], data: dict[str, Any]) -> dict[str, str] | None:
    """Say on the condition pill what the lock does, when it ends, and in the same words the refusal uses."""
    if str(row.get("condition_id") or "") != CONDITION:
        return None
    record = {**(data or {}), "label": (data or {}).get("label") or "Held at distance"}
    name, who = _names(record, engine, holder)
    mode = str(record.get("mode") or "closer")
    reading = str(record.get("reading") or _sentence(mode, who, name, str(record.get("until") or "")))
    return {"text": reading, "handling": "The table offers no step that would cross the line; forced movement and teleports are unaffected."}


def lose_movement(ctx, row: dict) -> None:
    """Spend feet from the current movement allowance, without changing Speed."""
    from .flight import spend

    mover = ctx.target
    spend(mover, row["distance_ft"])
    ctx.engine._append_event("MOVEMENT_GRANTED", ctx.source, actor_id=mover.entity_id,
                             payload={"distance_ft": -row["distance_ft"], "remaining_ft": mover.movement_remaining_ft})
