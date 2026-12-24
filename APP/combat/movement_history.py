"""Read-only movement endpoint history for Gate4 contexts and controllers.

The event journal already owns this history. Nothing is added to fight state;
reloads derive the same integer positions and manual movement remains legal.
"""
from typing import Any

from .gate2_runtime_models import Position


def endpoints(engine, actor_id):
    """Decision endpoints in the current uninterrupted willing-movement segment.

    A turn boundary, non-move intent, reaction or changed creature position/HP/
    condition permits reconsidering a retreat. Intermediate path squares are
    not forbidden: a route may cross old ground to reach a new endpoint.
    """
    positions = set()
    pending_start = None
    for event in reversed(engine.events):
        kind = event.event_type
        if kind in {'TURN_STARTED', 'TURN_ENDED', 'REACTION_RESOLVED',
                    'DAMAGE_COMMITTED', 'HEALING_APPLIED', 'CONDITION_APPLIED', 'CONDITION_REMOVED'}:
            break
        if kind == 'INTENT_ACCEPTED':
            if event.payload.get('kind') != 'MOVE':
                break
            if pending_start is not None:
                positions.add(pending_start)
                pending_start = None
        if kind != 'MOVEMENT_COMMITTED':
            continue
        if event.actor_id != actor_id and event.payload.get('carried_by') == actor_id:
            # The companion follows this same decision; it is not a new
            # tactical opportunity that makes revisiting an endpoint useful.
            continue
        if event.actor_id != actor_id or event.source_definition_id != 'system:combat.movement':
            break
        if pending_start is not None:
            positions.add(pending_start)
        path = event.payload.get('path') or ()
        start = path[0] if path else None
        # Damage during a move is logged before its final receipt. Defer that
        # receipt's start until its accepted MOVE: a boundary in between drops
        # the pre-boundary start but retains the post-boundary destination.
        pending_start = ((int(start['x']), int(start['y']), int(start.get('z', 0)))
                         if start is not None else None)
        cell = event.payload.get('destination')
        if cell is not None:
            positions.add((int(cell['x']), int(cell['y']), int(cell.get('z', 0))))
    else:
        # Older retained journals can begin with a receipt, without its intent.
        if pending_start is not None:
            positions.add(pending_start)
    return tuple(Position(x=x, y=y, z=z) for x, y, z in sorted(positions))


def willing_route(payload):
    """The squares a MOVEMENT_COMMITTED receipt says the mover walked by its own choice.

    The receipt's last ``forced_steps`` squares are a forced leg (a Deny Passage separation); they are not willing.
    """
    path=[Position.model_validate(c) for c in payload.get('path') or []]
    forced=int(payload.get('forced_steps') or 0)
    return path[:len(path)-forced] if forced else path


def willing_distance(engine,actor):
    """Physical movement since the most recent turn began, including off-turn movers.

    Forced movement and teleports do not spend physical distance. Queries are
    pure; native recorded movement events own committed distances and rollback.
    """
    total=0
    for event in reversed(engine.events):
        if event.event_type=='TURN_STARTED':break
        p=event.payload or {}
        if event.event_type!='MOVEMENT_COMMITTED' or event.actor_id!=actor.entity_id or p.get('forced') or p.get('teleport'):
            continue
        path=willing_route(p)
        total+=sum(engine.grid.distance_ft(a,b) for a,b in zip(path,path[1:]))
    return total


def latest_start(engine, who):
    """Where its latest movement began."""
    return next((Position.model_validate(event.payload['path'][0]) for event in reversed(engine.events)
                 if event.event_type == 'MOVEMENT_COMMITTED' and event.actor_id == who.entity_id and event.payload.get('path')), who.position)


def turn_start_cell(engine, who):
    """Where it stood when its latest turn began, or before the first thing that has moved it since."""
    cell = who.position
    for event in reversed(engine.events):
        if event.event_type == 'TURN_STARTED' and event.actor_id == who.entity_id:
            break
        if event.event_type == 'MOVEMENT_COMMITTED' and event.actor_id == who.entity_id and event.payload.get('path'):
            cell = Position.model_validate(event.payload['path'][0])
    return cell


def goes(engine, way, start, end, point):
    """Whether going from start to end is an approach, orbit or departure around a point (5 feet either way still orbits)."""
    gain = engine.grid.distance_ft(end, point) - engine.grid.distance_ft(start, point)
    return {'approached': gain <= -5, 'orbited': abs(gain) <= 5, 'departed': gain >= 5}[way]


def willing_squares(payload):
    """Squares of willing movement in a MOVEMENT_COMMITTED receipt (the forced separation leg is not counted)."""
    return max(0, len(willing_route(payload or {})) - 1)


def willing_feet(engine, payload):
    """Feet of willing movement in a MOVEMENT_COMMITTED receipt; every willing-distance reader uses this one count."""
    return willing_squares(payload) * engine.grid.square_size_ft


def approached_ft(engine: Any, actor: Any, target: Any) -> int:
    moves = []
    for event in reversed(engine.events):
        if event.event_type == "TURN_STARTED" and event.actor_id == actor.entity_id:
            break
        if event.event_type == "MOVEMENT_COMMITTED" and event.actor_id == actor.entity_id and not (event.payload or {}).get("forced"):
            moves.append(event.payload or {})
    total = 0
    for payload in reversed(moves):
        path = [Position(**cell) for cell in payload.get("path") or [] if isinstance(cell, dict)]
        for before, after in zip(path, path[1:]):
            if engine._distance_actor_to_actor(actor, target, actor_position=after) < engine._distance_actor_to_actor(actor, target, actor_position=before):
                total += engine.grid.square_size_ft
    return total


def if_approached(ctx: Any, eff: dict[str, Any]) -> None:
    from . import typed_executor

    need = int(eff.get("min_ft") or 10)
    for subject in ([ctx.target] if ctx.target is not None else list(ctx.targets)):
        if subject is None or not subject.active or approached_ft(ctx.engine, ctx.actor, subject) < need:
            continue
        inner = typed_executor.Context(ctx.engine, ctx.actor, ctx.action, ctx.intent, ctx.typed, [subject], subject, ctx.damage_cache)
        if eff.get("add_pb_to_weapon_damage"):  # "add your Proficiency Bonus to the damage roll": the weapon's own type
            weapon = ctx.typed.get("weapon") or {}
            kind = typed_executor.choose_damage_type(inner, typed_executor.damage_choices({}, weapon), [subject])
            ctx.engine._append_event("PASSIVE_TRIGGERED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(subject.entity_id,),
                                     payload={"trigger": f"moved {need}+ feet toward the target: + Proficiency Bonus damage"})
            typed_executor._deal(inner, subject, int(ctx.numbers.get("pb") or 2), kind)
        typed_executor.run_effects(inner, eff.get("effects") or [])
