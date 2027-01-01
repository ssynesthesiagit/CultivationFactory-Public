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


def descended_ft(engine, actor):
    """The feet it has come down since its latest turn began, falling or by its own movement."""
    total = 0
    for event in reversed(engine.events):
        if event.event_type == 'TURN_STARTED' and event.actor_id == actor.entity_id:
            break
        if event.event_type == 'MOVEMENT_COMMITTED' and event.actor_id == actor.entity_id and not event.payload.get('teleport'):
            path = [int(cell.get('z') or 0) for cell in event.payload.get('path') or ()]
            total += sum(max(0, a - b) for a, b in zip(path, path[1:])) * 5
    return total


def leapt_ft(engine, actor):
    """The feet it has jumped since its latest turn began."""
    return sum(max(engine.grid.distance_ft(path[0], path[-1]), int(path[-1].z - path[0].z) * 5)
               for payload, path in _turn_paths(engine, actor) if payload.get('movement_mode') == 'jump')


def passed_ft(engine, actor):
    """The feet it has walked since its latest turn began right beside a wall or pillar, or beside a creature larger than itself."""
    size = engine._footprint(actor.entity_id).width_cells
    solid = set(engine.grid.blocked) | {cell for other in engine.state.actors.values() if other.active
                                        and engine._footprint(other.entity_id).width_cells > size for cell in engine._actor_cells(other)}
    return 5 * sum(any((cell.x + dx, cell.y + dy) in solid for dx in (-1, 0, 1) for dy in (-1, 0, 1))
                   for _payload, path in _turn_paths(engine, actor) for cell in path[1:])


def _turn_paths(engine, actor):
    """Each willing movement since its latest turn began, with its route."""
    for event in reversed(engine.events):
        if event.event_type == 'TURN_STARTED' and event.actor_id == actor.entity_id:
            break
        payload = event.payload or {}
        if event.event_type == 'MOVEMENT_COMMITTED' and event.actor_id == actor.entity_id and not payload.get('forced') and not payload.get('teleport') \
                and len(path := willing_route(payload)) > 1:
            yield payload, path


HEADINGS = {"North": (0, -1), "Northeast": (1, -1), "East": (1, 0), "Southeast": (1, 1),
            "South": (0, 1), "Southwest": (-1, 1), "West": (-1, 0), "Northwest": (-1, -1)}


def _heading(a, b):
    return ((b.x > a.x) - (b.x < a.x), (b.y > a.y) - (b.y < a.y))


def choose_heading(ctx, row):
    from .save_context import pick
    toward = _heading(ctx.target.position, ctx.actor.position)
    best = next((name for name, delta in HEADINGS.items() if delta == toward), "North")
    name, = pick(ctx.engine, ctx.actor, "heading", ctx.action.display_name, list(HEADINGS), subject=ctx.target,
                 preferred=[best], optional=False, prompt=f"Choose the direction for {ctx.target.display_name}.")
    ctx.target.turn_flags["heading:" + ctx.actor.entity_id] = name


def off_course(engine, owner, mover, course):
    """The first leg sets a course for the turn; only the latest receipt can violate it now."""
    legs = list(reversed(list(_turn_paths(engine, mover))))
    if not legs:
        return False
    steps = [[_heading(a, b) for a, b in zip(path, path[1:]) if (a.x, a.y) != (b.x, b.y)] for _, path in legs]
    if course == "depart":
        first = next((leg[0] for leg in steps if leg), None)
        return any(step != first for step in steps[-1])
    chosen = mover.turn_flags.get("heading:" + owner.entity_id)
    if not chosen:
        return False
    dx, dy = HEADINGS[chosen]
    against = [sum(dx*x + dy*y < 0 for x, y in leg) for leg in steps]
    return against[-1] > 0 and sum(against) * engine.grid.square_size_ft > 5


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
    """Whether going from start to end is an approach, orbit or departure around a point (5 feet either way still orbits);
    "behind": it ends next to the point, on the far side of it."""
    if way == "behind":
        return engine.grid.distance_ft(end, point) <= 5 and (end.x - point.x) * (start.x - point.x) + (end.y - point.y) * (start.y - point.y) < 0
    gain = engine.grid.distance_ft(end, point) - engine.grid.distance_ft(start, point)
    return {'approached': gain <= -5, 'orbited': abs(gain) <= 5, 'departed': gain >= 5}[way]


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


def return_to_start(ctx, row):
    from .typed_executor import effect_subjects, teleport_subject
    locate = latest_start if row.get("last") else turn_start_cell
    for who in effect_subjects(ctx, row, harmful=bool(row.get("unwilling"))):
        cell = locate(ctx.engine, who)
        if cell != who.position and ctx.engine.grid.distance_ft(who.position, cell) <= row["distance_ft"]:
            teleport_subject(ctx, who, cell, unwilling=bool(row.get("unwilling")))
