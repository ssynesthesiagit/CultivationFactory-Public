"""Pure voluntary movement geometry, shared by native movement and rider pathfinders.

Passage alone never grants an occupied destination, passage through walls,
or knowledge of unseen creatures. Stopped transit returns to the last free cell.

A passage grant is one cost plus the occupied voxels it covers
--------------------------------------------------------------
Each grant is a cost ('free'/'difficult') and the voxels it covers, or None to
cover the whole footprint. Several grants union their volumes, an unrestricted
grant covers the whole footprint outright, and a voxel several grants cover
keeps the cheapest cost.
"""
from contextlib import contextmanager


@contextmanager
def planning_scope(engine, assignment):
    """Call-local query state; never a receipt, execution grant or saved state."""
    old = getattr(engine, '_passage_planning_assignment', None)
    engine._passage_planning_assignment = assignment
    try:
        yield
    finally:
        engine._passage_planning_assignment = old


def _cost(value):
    if value not in ('free', 'difficult'):
        raise ValueError('A passage grant must be free or difficult')
    return value


def limited_grants(engine, mover, occupant):
    """One-creature limited crossings as (cost, scope, resource): no engine rule grants one."""
    return []


def grants(engine, mover, occupant, *, preview=False):
    """Every passage grant for one occupant, as (cost, scope) pairs.

    A None scope means the whole occupied footprint. Order carries no meaning:
    grants union rather than compete. ``preview`` no longer adds grants.
    """
    from .ext.creature_passage import named_through, through
    from .ext.move_attack import passage
    from .ext.rider_movement import route_permission
    out = []
    from .movement_passage import passable
    if passable(engine, mover, occupant):
        out.append(('difficult', None))
    for reply in (named_through(engine, mover, occupant), through(engine, mover, occupant),
                  passage(engine, mover, occupant), route_permission(engine, mover, occupant)):
        if reply is not None:
            out.append((_cost(reply), None))
    return out


def permission(engine, mover, occupant):
    """Best cost any provider grants through this occupant, or None."""
    costs = [cost for cost, _ in grants(engine, mover, occupant)]
    if not costs:
        return None
    return 'free' if 'free' in costs else 'difficult'


def _ground(cell):
    """The map projection of an occupied voxel, for ground pathfinding."""
    return (cell[0], cell[1])


def _volume(cell):
    """The occupied voxel itself, for height-aware consumers."""
    return cell


def _covered(engine, mover, occupant, cells, *, keys=_ground, unimpeded=False, preview=False):
    """Return {cell: cost} for each of ``cells`` some current grant covers.

    Each grant is applied to its own scope, so one provider's subset never
    removes another provider's right. ``cells`` is the occupancy the caller is
    actually resolving -- the ground projection or the exact volume -- so a
    grant is never read against a different creature space than the one the
    caller priced. A creator that ignores difficult terrain pays no surcharge,
    matching the shared ignores_difficult query.
    """
    out = {}
    for cost, scope in grants(engine, mover, occupant, preview=preview):
        covered = cells if scope is None else cells & {keys(cell) for cell in scope}
        for cell in covered:
            if cost == 'free' or cell not in out:
                out[cell] = cost
    if unimpeded:
        out = {cell: 'free' for cell in out}
    return out


def geometry(engine, mover, *, observed=False):
    """Return blocked, forbidden endpoints, extra difficult cells and permissions.

    An explicit free grant wins over a difficult grant, but cannot remove map
    terrain costs. Unseen contacts stay blocked until actually observed.
    """
    occupied = engine._occupied_cells_except(mover.entity_id, observed=observed)
    from .target_knowledge import actors_for, knowledge
    from .motion import ignores_difficult
    actors = actors_for(engine, mover) if observed else engine.state.actors.values()
    unimpeded = ignores_difficult(engine, mover)
    allowed, blocked, difficult, record = set(), set(), set(), {}
    for other in actors:
        if not other.active or other.entity_id == mover.entity_id or engine._shared_occupancy_pair(mover.entity_id, other.entity_id):
            continue
        known = knowledge(engine, mover, engine.state.actors[other.entity_id])
        if known is None or known.mode != 'DIRECT':
            # Candidate geometry must not reveal them; actual execution must
            # retain their collision so native contact can stop and locate them.
            continue
        cells = set(engine._actor_cells(other))
        costs = _covered(engine, mover, other, cells, unimpeded=unimpeded, preview=observed)
        if not costs:
            blocked |= cells
            continue
        allowed |= set(costs)
        difficult |= {cell for cell, cost in costs.items() if cost == 'difficult'}
        record[other.entity_id] = 'free' if 'free' in costs.values() else 'difficult'
    end_blocked = set()
    for who in record:
        end_blocked |= set(engine._actor_cells(engine.state.actors[who])) & allowed
    return (occupied - allowed) | blocked, end_blocked, difficult, record


def volume_geometry(engine, mover, *, observed=False):
    """Height-aware transit occupancy and difficult volumes for flight consumers.

    Only current observed passage grants remove an occupant. Contact blockers and
    other creatures remain; callers use raw occupancy to reject occupied stops.
    """
    from .motion import ignores_difficult
    unimpeded = ignores_difficult(engine, mover)
    record = geometry(engine, mover, observed=observed)[3]
    occupied = engine._occupied_volumes_except(mover.entity_id, observed=observed)
    permitted_volumes, difficult = set(), set()
    for who in record:
        costs = _covered(engine, mover, engine.state.actors[who],
                         set(engine._actor_volume(engine.state.actors[who])),
                         keys=_volume, unimpeded=unimpeded, preview=observed)
        permitted_volumes |= set(costs)
        difficult |= {cell for cell, cost in costs.items() if cost == 'difficult'}
    occupied -= permitted_volumes
    return occupied, difficult


def endpoint_volumes(engine, mover, *, observed=False):
    """Native 3D endpoint collisions.

    Flight, roof walking, climbing and jumping use this query. Transit grants
    never remove endpoint collisions. Terrain and hidden/remembered contacts
    retain their ordinary authority.
    """
    return engine._occupied_volumes_except(mover.entity_id, observed=observed)


def finish(engine, mover, traversed, intent, *, mode='walk'):
    """A reaction stopping transit cannot leave overlapping creatures on the map.

    Return along the already traversed path to its last unoccupied placement,
    retaining movement already spent. The correction is part of the recorded move.
    Callers capture willing distance before recovery extends the path: returning
    to a free space cannot qualify willing-movement triggers or Afterimage.
    """
    # Inactive creatures have no occupied volume. In particular, dying during
    # transit can end a rider/mount sharing grant: the surviving mount then
    # occupies every traversed cell, but the dead rider needs no free endpoint.
    if not mover.active:
        return
    from .opening_passage import legal_transit_position
    if legal_transit_position(engine, mover):
        return
    from .terrain_materials import placement_legal
    if placement_legal(engine, mover, mover.position, mode):
        return
    for i in range(len(traversed) - 2, -1, -1):
        cell = traversed[i]
        if placement_legal(engine, mover, cell, mode):
            traversed.extend(reversed(traversed[i:-1]))
            mover.position = cell
            engine._remove_zone_leave_conditions(mover)
            engine._append_event('PASSIVE_TRIGGERED', 'system:combat.move', actor_id=mover.entity_id,
                payload={'log': f'{mover.display_name} cannot stop in the occupied or blocked space and returns to the last free space.'})
            return
    raise engine._intent_error('GATE2_PASSAGE_NO_EXIT', 'No free space remains along this movement; choose a different move.', intent)


def entered(engine, mover, previous, intent):
    """Transactional passage notices for the step just taken.

    The first-entry notices run once, when a mover's volume begins overlapping
    a creature it may pass through.
    """
    from .ext.creature_passage import named_entered, remember_crossing
    from .ext.move_attack import crossed_hostile
    from .ext.rider_movement import consume_crossing
    before, after = set(engine._actor_volume(mover, previous)), set(engine._actor_volume(mover))
    for other in sorted(engine.state.actors.values(), key=lambda a: a.entity_id):
        if not other.active or other.entity_id == mover.entity_id:
            continue
        cells = set(engine._actor_volume(other))
        if not grants(engine, mover, other):
            continue
        if cells & after and not cells & before:
            named_entered(engine, mover, other, intent)
            remember_crossing(engine, mover, other, intent)
            crossed_hostile(engine, mover, other, intent)
            consume_crossing(engine, mover, other, intent)
