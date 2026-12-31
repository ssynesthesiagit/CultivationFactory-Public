"""Deterministic exploration using public terrain and the mover's own history.

Used by gate4_context.

No enemy truth is used to plan routes. The knowledge projection supplies only
perceived or remembered hostiles; the public perception predicate distinguishes
current observations from remembered copies. Legal walking
candidates remain the authority for occupancy, hazards and movement costs.
"""
from collections import deque

from .object_interaction import openable
from .target_knowledge import OBSERVATIONS_AFTER

OPEN = 'system:door.open.'
KEY = 'ai_search_policy'
VERSION = 1
_NEIGHBORS = tuple((dx, dy) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dx or dy)


def saved_policy(events):
    for event in reversed(events):
        kind = event.event_type if hasattr(event, 'event_type') else event['event_type']
        payload = event.payload if hasattr(event, 'payload') else event.get('payload', {})
        if kind == 'MATCH_CREATED':
            value = payload.get(KEY, 0)
            if type(value) is not int or value not in (0, VERSION):
                raise ValueError('Unknown saved AI search policy')
            return value
    return 0


def search_move(engine, viewer, candidates, policy, known, recent, *, sightings=None):
    """Return one legal ordinary MOVE id, or that of opening a door in the way, or None (legacy/visible foe/no safe walk).

    The searcher goes to the nearest ground it has not looked at yet; ground it has seen from afar needs no visit.
    Only what it saw after its last sight of an enemy counts, and it goes to that last known place first and looks round it (round
    the middle of the map when it has seen nobody). Once everything was looked at, it returns to what it saw longest
    ago. Perceived event destinations may guide a search, but only the caller's redacted recent journal is accepted.
    Cover breaks equally advancing routes for defensive/stealthy policies. Queries add no events or stored state.

    ``sightings`` optionally supplies an authoritative mapping of actor id to
    ((x, y), observation sequence), consistent with ``known``. An explicit
    mapping (even empty) replaces team receipts entirely. Callers with personal
    knowledge must also supply only personally observed recent hints, or ().
    None retains native team search for callers without a personal projection.
    """
    if saved_policy(engine.events) != VERSION:
        return None
    from .relations import relation, ENEMY
    from .target_knowledge import located
    hostiles = [a for a in known if a.active and relation(engine, viewer, a) == ENEMY]
    if any(located(engine, viewer, engine.state.actors[a.entity_id]) for a in hostiles):
        return None
    if any('standing_cost_ft' in c.metadata for c in candidates):
        return None  # it gets up before it goes looking
    chosen = _search_step(engine, viewer, candidates, policy, hostiles, recent, sightings=sightings)
    if chosen is None or (chosen.kind == 'MOVE' and _paces_in_contact(engine, viewer, hostiles, chosen.destination)):
        return None
    return chosen.candidate_id


def _looked_at(engine, viewer, since):
    """Floor squares this creature had in sight since that event (square -> the event of the last look), from each
    place its moves ended at, and those it was beside, where even a hidden creature would have been found."""
    from .gate2_runtime_models import Position
    from .senses import floor_test
    stops, beside = {(viewer.position.x, viewer.position.y, viewer.position.z): engine.events[-1].sequence}, {}
    for event in engine.events:
        if event.sequence > since and event.actor_id == viewer.entity_id and event.event_type == 'MOVEMENT_COMMITTED':
            path = event.payload.get('path') or ()
            for cell in path:
                beside.update({(cell['x']+dx, cell['y']+dy): event.sequence for dx, dy in (*_NEIGHBORS, (0, 0))})
            for cell in (path[0] if path else None, event.payload.get('destination')):
                if cell:
                    place = (cell['x'], cell['y'], cell.get('z', 0))
                    stops[place] = max(stops.get(place, 0), event.sequence)
    views, seen = [], {}
    for (x, y, z), sequence in sorted(stops.items(), key=lambda row: -row[1]):
        there = viewer.model_copy(update={'position': Position(x=x, y=y, z=z)})
        views.append((sequence, floor_test(engine, there)))

    def last_seen(cell):
        if cell not in seen:
            seen[cell] = next((seq for seq, visible in views if visible(cell)), beside.get(cell, -1))
        return seen[cell]
    return last_seen, beside


def _distances(start, step_legal, within=None):
    distance, queue = {start: 0}, deque([start])
    while queue:
        cell = queue.popleft()
        for dx, dy in _NEIGHBORS:
            nxt = (cell[0] + dx, cell[1] + dy)
            if nxt not in distance and (within is None or nxt in within) and step_legal(cell, nxt):
                distance[nxt] = distance[cell] + 1
                queue.append(nxt)
    return distance


def _search_step(engine, viewer, candidates, policy, hostiles, recent, *, sightings=None):
    """Plan one exploration step; return the chosen candidate row, or None."""
    from .flight import profile
    from .movement_history import endpoints
    previous = endpoints(engine, viewer.entity_id)
    rows = [c for c in candidates if c.kind == 'MOVE' and c.destination is not None
            and c.source_definition_id == 'system:combat.movement'
            and c.movement_cost_ft > 0 and not c.metadata.get('hazard_exposure')
            and not c.metadata.get('reaction_exposure') and c.destination not in previous
            and c.destination != viewer.position]
    # Search the floor from the lowest safe plane reachable this turn.
    z = viewer.position.z
    if z and rows and profile(engine, viewer).speed_ft:
        z = min(z, min(c.destination.z for c in rows))
    rows = [c for c in rows if c.destination.z == z]
    ways = {c.target_ids[0]: c for c in candidates if c.source_definition_id.startswith(OPEN)}
    if not rows and not ways:
        return None
    start = (viewer.position.x, viewer.position.y)
    observations = {} if sightings is None else dict(sightings)
    if sightings is None:
        for event in engine.events:
            for key in ('observations', OBSERVATIONS_AFTER):
                for actor_id, cell in event.payload.get(key, {}).get(viewer.team_id, {}).items():
                    observations[actor_id] = ((cell['x'], cell['y']), event.sequence)
    # Public terrain only, including footprint and diagonal corner legality.
    # Never call live occupancy. The final step is an existing legal candidate.
    grid = engine.grid
    footprint = engine._footprint(viewer)
    doors = openable(engine)
    def step_legal(a, b):
        if a in doors or b in doors:  # it can be opened: straight through
            return (a[0] == b[0] or a[1] == b[1]) and all(cell in doors or cell not in grid.blocked for cell in (a, b))
        if grid.qi_hazard and any(cell in grid.qi_hazard for cell in grid.footprint_cells(b, footprint)):
            return False
        if z:
            return grid.volume_step_legal((*a, z), (*b, z), footprint=footprint)
        return grid.step_legal(a, b, footprint=footprint)
    distance = _distances(start, step_legal)
    known = {(a.position.x, a.position.y) for a in hostiles}
    places = [(sequence, tuple(cell)) for key, (cell, sequence) in observations.items()
              if key in {a.entity_id for a in hostiles} and tuple(cell) in known]
    places += [(e['sequence'], tuple(e['payload']['destination'][k] for k in ('x', 'y')))
               for e in recent if e.get('event_type') == 'MOVEMENT_COMMITTED'
               and e.get('actor_id') in {a.entity_id for a in hostiles}
               and isinstance(e.get('payload', {}).get('destination'), dict)]
    since, focus = max(places, default=(-1, (grid.width // 2, grid.height // 2)))
    last_seen, beside = _looked_at(engine, viewer, since)
    if places and focus in distance and focus != start and focus not in beside:
        goal = focus
    else:
        # Visit in preference order. Once a passage wins, no later square can change the choice.
        def way(cell):
            off = max(abs(cell[0]-focus[0]), abs(cell[1]-focus[1]))
            return distance[cell] + off, off, cell[1], cell[0]
        def unseen(cell):
            return cell != start and last_seen(cell) < 0
        def larger(cell):
            around = [c for dx in range(-2, 3) for dy in range(-2, 3) if (c := (cell[0]+dx, cell[1]+dy)) in distance]
            return 2 * sum(map(unseen, around)) >= len(around)
        dark = (cell for cell in sorted(distance, key=way) if unseen(cell))
        first = next(dark, None)
        if first is None:
            goal = min(distance, key=lambda c: (c == start, last_seen(c), distance[c], c[1], c[0]))
        else:
            goal = first if larger(first) else next(filter(larger, dark), first)
    careful = any(word in ' '.join(policy.role).lower() for word in ('defen', 'stealth', 'guard', 'skirmish'))
    # Terrain distances back from the goal give a route around walls rather than a straight line pull.
    remaining = _distances(goal, lambda a, b: step_legal(b, a), distance)
    from .falling import cushion, settings, supported
    def risk(c):
        if c.metadata.get("movement_mode") != "jump_down" or settings(viewer)[1]:
            return 0
        p = c.destination
        depth = next(((z-h)*5 for h in range(z-1, -1, -1) if supported(engine, viewer, p.model_copy(update={"z": h}))),
                     z*5 + grid.drop_at(p, footprint))
        # Cushion consumes the climbing allowance on landing, never while planning.
        ignored, less = cushion(engine, viewer.model_copy(update={"turn_flags": viewer.turn_flags.copy()}), depth)
        harm = max(0, 3.5 * min(20, (depth-ignored)//10) - less)
        return harm * (viewer.speed_ft / 5) / max(1, viewer.current_hp + viewer.temporary_hp)

    def rank(c):
        cell = (c.destination.x, c.destination.y)
        return (remaining.get(cell, len(distance)) + risk(c), -int(careful and cell in grid.cover), c.movement_cost_ft, c.candidate_id)
    best, here = min(rows, key=rank, default=None), remaining.get(start, 0)
    if best and remaining.get((best.destination.x, best.destination.y), len(distance)) < here:
        return best
    shut = next((ways[door] for cell, door in doors.items() if door in ways and remaining.get(cell, here) < here), None)
    if shut or not rows:
        return shut
    # Public routes cannot predict an occupied passage or a temporary movement restriction: go and look from
    # elsewhere, at the end of the walk that leads farthest from here.
    return min(rows, key=lambda c: (risk(c) - max(abs(c.destination.x-start[0]), abs(c.destination.y-start[1])), c.candidate_id))


def paces_in_contact(*, can_act: bool, hostiles, before_ft, after_ft,
                     allow_retreat: bool = False) -> bool:
    """True when a spent turn in base contact would only pace, not close.

    A hostile already in base contact is not found by walking. Once nothing
    but movement is left, a search step must actually close on a contacted
    creature; a step that leaves it no closer (a remembered square it may
    have left, or a corner the sight ray clips) only paces the same spot
    instead of ending the turn (do not shuffle once in
    reach). That strict "close or take nothing" rule is the default and
    guards the search path. The gate4_context annotation passes
    ``allow_retreat=True``: there a step that increases distance is a real
    retreat, not pacing, so only a step that leaves every contacted hostile
    at exactly the same distance is marked. While the creature still has an
    action or bonus action, its planner chooses normally. Distances are
    supplied by the caller so every path uses the planner's footprint- and
    height-aware metric.
    """
    if can_act:
        return False
    in_contact = [a for a in hostiles if before_ft(a) <= 5]
    if not in_contact:
        return False
    if allow_retreat:
        return all(after_ft(a) == before_ft(a) for a in in_contact)
    return not any(after_ft(a) < before_ft(a) for a in in_contact)


def _paces_in_contact(engine, viewer, hostiles, destination):
    """Engine-backed wrapper: distances use the footprint/height-aware planner metric."""
    return paces_in_contact(
        can_act=viewer.action_available or viewer.bonus_action_available,
        hostiles=hostiles,
        before_ft=lambda a: engine._distance_actor_to_actor(viewer, a),
        after_ft=lambda a: engine._distance_actor_to_actor(viewer, a, actor_position=destination),
    )
