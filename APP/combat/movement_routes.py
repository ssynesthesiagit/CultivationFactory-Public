"""Pure route selection/admission shared by native movement and the table API.

Movement execution remains Gate2's per-step executor. No state is cached here
between queries, and previews never interpolate missing waypoint squares.
"""
from .gate2_runtime_models import CandidateKind, Position


def merge_modes(preferred, incoming, alternatives):
    """Keep the cheapest endpoint quote and each distinct native movement mode.

    Roof climbs and high jumps can share a destination with flight but trigger
    different rules. Alternatives are route-bound candidates, so their paths
    and modes participate in identity; the preferred quote keeps its usual ID.
    All containers are local to one read-only candidate query.
    """
    for destination, route in incoming.items():
        previous = preferred.get(destination)
        if previous is None:
            preferred[destination] = route
            continue
        old_mode = previous[2] if len(previous) > 2 else 'walk'
        new_mode = route[2] if len(route) > 2 else 'walk'
        if route[1] < previous[1]:
            preferred[destination] = route
            if old_mode != new_mode:
                alternatives.append((destination, previous))
        elif old_mode != new_mode:
            alternatives.append((destination, route))


def traversal_routes(engine, actor, *, grant_ft=None, path_selector=None):
    """Yield the native climb route set for ordinary or granted movement.

    Material traversal capabilities were stripped with the add-ons STRIPALL
    removed (``terrain_materials.profile`` now publishes no capability), so
    climbing is the one native traversal set a position offers beyond its
    walk/flight reach. An independent grant replaces the movement allowance,
    not the capabilities, terrain costs or geometry. Scoped crossing searches
    must not merge this set: their own transit progress and edge constraints
    bind every step.
    """
    from .roof_movement import profile, routes as climb_routes, surfaces

    if surfaces(engine, actor) or profile(engine, actor).virtual_wall:
        yield climb_routes(engine, actor, grant_ft=grant_ft, path_selector=path_selector)


def ordered_candidates(candidates):
    """Keep native endpoint ordering, with its cheapest quote before alternatives.

    Path-bound alternative IDs are hashes, not a price ranking. Group them at
    the preferred route's existing ID so adding a mode cannot make the first
    offered route more expensive or reorder unrelated actions/destinations.
    """
    anchors = {(c.actor_id, c.destination): c.candidate_id for c in candidates
               if c.kind == CandidateKind.MOVE and not c.metadata.get('explicit_movement_path')}

    def key(candidate):
        if candidate.kind != CandidateKind.MOVE:
            return candidate.candidate_id, False, candidate.candidate_id
        return (anchors.get((candidate.actor_id, candidate.destination), candidate.candidate_id),
                bool(candidate.metadata.get('explicit_movement_path')), candidate.candidate_id)

    return tuple(sorted(candidates, key=key))


def native_selector(engine, actor):
    selector = select(engine, actor)
    if selector is not None and not callable(selector):
        raise ValueError('Native route selection needs at most one pure selector')
    return selector


def validate_path(engine, actor, path, mode):
    from .granted_movement import native_path_cost
    from .terrain_materials import profile as material_profile
    if mode not in {'walk', 'fly', 'jump', 'climb', 'jump_down'} and material_profile(engine, actor, mode) is None:
        raise ValueError('Choose walking, flying, climbing or jumping for this route')
    if len(path) < 2:
        raise ValueError('Choose at least one adjacent space to move to')
    from .movement_speeds import can_move
    if not actor.active or not can_move(engine, actor):
        raise ValueError('This creature cannot move right now')
    return native_path_cost(engine, actor, path, mode=mode, check_budget=True)


def _observed_reactors(engine, actor):
    from .target_knowledge import actors_for
    return tuple(actors_for(engine, actor))


def expected_attacks(engine, actor, path, *, cache=None, reactors=None):
    reactors = _observed_reactors(engine, actor) if reactors is None else reactors
    free = int(actor.turn_flags.get('oa_free_ft') or 0)
    attacks = set()
    for a, b in zip(path, path[1:]):
        key = ('oa_edge', a.x, a.y, a.z, b.x, b.y, b.z, bool(free))
        if cache is None:
            eligible = engine.opportunity_eligible(actor, a, b, free_ft=free, reactors=reactors)
        else:
            if key not in cache:
                cache[key] = engine.opportunity_eligible(actor, a, b, free_ft=free, reactors=reactors, cache=cache)
            eligible = cache[key]
        attacks.update(eligible)
        free = max(0, free - engine.grid.square_size_ft)
    return sorted(attacks)


def threat_metadata(engine, actor, path, *, cache=None, reactors=None):
    reactors = _observed_reactors(engine, actor) if reactors is None else reactors
    ids = expected_attacks(engine, actor, path, reactors=reactors, cache={} if cache is None else cache)
    names = {r.entity_id: r.display_name for r in reactors}
    return {'expected_opportunity_attack_count': len(ids),
            'expected_opportunity_attacks': [{'actor_id': aid, 'display_name': names[aid]} for aid in ids]}


def explicit_candidate(engine, actor_id, path, mode='walk'):
    """Reconstruct a route-bound MOVE from current state, without trusting a token."""
    if engine.state.terminal_result is not None or engine.state.pending_resolution is not None or engine.state.setup_tasks:
        raise ValueError('Finish the current decision before choosing a movement route')
    if actor_id != engine.state.current_actor_id or actor_id not in engine.state.actors:
        raise ValueError('Choose a route for the creature whose turn it is')
    from .zones import sync_walls, hazard_test
    sync_walls(engine)
    actor = engine.state.actors[actor_id]
    path = tuple(path)
    from .motion import terrain_for
    with terrain_for(engine, actor):
        cost = validate_path(engine, actor, path, mode)
    hazard = hazard_test(engine, actor)
    # One OA pass over this path: reaction_exposure and the threat names are
    # the same attack set, so share the edge cache and reactor list instead
    # of eligibility-checking every step twice.
    reactors = _observed_reactors(engine, actor)
    oa_cache = {}
    metadata = {'explicit_movement_path': True, 'movement_mode': mode,
                'compressed_path': [p.model_dump(mode='json') for p in engine.grid.compress_path(path)],
                'reaction_exposure': expected_attacks(engine, actor, path, cache=oa_cache, reactors=reactors),
                'hazard_exposure': engine._path_intersects_cells(actor, path[1:], engine.grid.qi_hazard),
                **threat_metadata(engine, actor, path, cache=oa_cache, reactors=reactors)}
    if hazard is not None:
        metadata['zone_hazard_exposure'] = any(hazard(p) for p in path[1:])
        metadata['hazard_exposure'] |= metadata['zone_hazard_exposure']
    if mode != 'walk':
        metadata['altitude_ft'] = path[-1].z * 5
    candidate = engine._candidate(CandidateKind.MOVE, actor, 'system:combat.movement',
        'Move along your chosen route', destination=path[-1], path=path,
        movement_cost_ft=cost, metadata=metadata)
    from .action_legality import vetoed as candidate_vetoed
    if candidate_vetoed(engine, actor, candidate, None):
        raise ValueError('This creature cannot take that movement right now')
    return candidate


def parse_waypoints(waypoints):
    """UI paths use integer squares, never rounding/coercing coordinates."""
    try:
        return tuple(Position.model_validate(p, strict=True) for p in waypoints)
    except ValueError as exc:
        raise ValueError('Choose valid whole-number grid squares for every step of your route.') from exc


def context_for_payload(engine, context, payload):
    """General service seam: add only the validated route bound to this request."""
    if payload.get('movement_path') is None:
        if payload.get('movement_mode') is not None:
            raise ValueError('A movement mode requires a chosen route')
        return context
    path = parse_waypoints(payload['movement_path'])
    candidate = explicit_candidate(engine, payload.get('actor_id'), path, payload.get('movement_mode') or 'walk')
    return context.model_copy(update={'legal_candidates': (*context.legal_candidates, candidate)})


class SelectedPaths(dict):
    """Selected DAG paths and safety ranks for equivalent endpoint states.

    Receipt searches have several resource/history states at one placement.
    Ranks let them apply the same native safety preference between those states.
    """

    def __init__(self):
        super().__init__()
        self.ranks = {}


def safe_selector(engine, actor):
    """Minimize OA crossings, then hazardous steps, within the native cost DAG.

    Dynamic programming retains projected free-movement feet as a state key.
    Work is bounded by DAG edges and the actor's exemption, never by the number
    of complete paths. Ties keep the original native path wherever possible.
    All eligibility/hazard memoization is local to this one actor query.
    """
    from .zones import hazard_test
    from .gate2_grid import SquareGrid
    reactors = _observed_reactors(engine, actor)
    zone_hazard = hazard_test(engine, actor)
    cache, edge_cache, hazard_cache = {}, {}, {}
    initial_free = int(actor.turn_flags.get('oa_free_ft') or 0)
    positions = {}
    def pos(cell):
        if cell not in positions:
            positions[cell] = Position(x=cell[0], y=cell[1], z=cell[2] if len(cell) > 2 else 0)
        return positions[cell]
    def score(a, b, free):
        a, b = a[:3], b[:3]
        key = (a, b, bool(free))
        if key not in edge_cache:
            if b not in hazard_cache:
                p = pos(b)
                hazard_cache[b] = int(engine._path_intersects_cells(actor, (p,), engine.grid.qi_hazard)
                                     or (zone_hazard is not None and zone_hazard(p)))
            edge_cache[key] = (len(engine.opportunity_eligible(actor, pos(a), pos(b),
                free_ft=free, reactors=reactors, cache=cache)), hazard_cache[b])
        return edge_cache[key]
    def select(start, previous, costs, legacy_parents=None):
        from .spatial_routes import horizontal_steps, projected_path
        out = SelectedPaths()
        order = sorted(previous, key=lambda c: (costs[c], c))
        # A square no dangerous step leads to keeps its native path: nothing can rank below no danger at all.
        native = len(start) == 2 or legacy_parents is not None
        exposed = set() if native else set(order)
        for cell in order if native else ():
            if any(parent in exposed or score(parent, cell, 0) != (0, 0) for parent in previous[cell]):
                exposed.add(cell)
        out.ranks.update(dict.fromkeys(order, (0, 0)))
        needed = set(exposed)
        for cell in reversed(order):
            if cell in needed:
                needed.update(previous[cell])
        horizontal = horizontal_steps(start, previous, costs) if exposed and legacy_parents is not None else None
        states = {start: {initial_free: ((0, 0), (start,))}}
        for cell in order:
            if cell not in needed:
                continue
            states[cell] = {}
            for parent in sorted(previous[cell]):
                for free, (rank, path) in states[parent].items():
                    edge = score(parent, cell, free)
                    nxt_free = max(0, free - engine.grid.square_size_ft)
                    item = ((rank[0] + edge[0], rank[1] + edge[1]), (*path, cell))
                    if nxt_free not in states[cell] or item < states[cell][nxt_free]:
                        states[cell][nxt_free] = item
            if cell not in exposed:
                continue
            chosen = min(states[cell].values())
            out.ranks[cell] = chosen[0]
            if native:
                if legacy_parents is not None:
                    legacy = tuple(reversed(projected_path(start, cell, previous, horizontal)))
                else:
                    legacy = tuple(SquareGrid._straight_path(start, cell, previous))
                free, rank = initial_free, (0, 0)
                for a, b in zip(legacy, legacy[1:]):
                    edge = score(a, b, free)
                    rank = (rank[0] + edge[0], rank[1] + edge[1])
                    free = max(0, free - engine.grid.square_size_ft)
                if rank <= chosen[0]:
                    continue
            out[cell] = chosen[1]
        return out
    return select


def select(engine, actor):
    if actor.entity_id not in getattr(engine, 'typed_actor_ids', set()):
        return None
    return safe_selector(engine, actor)



from contextlib import contextmanager
from dataclasses import dataclass

from .granted_movement import Route


@dataclass(frozen=True)
class PassageRoute(Route):
    """Query-only route entitlement; never serialized as fight state."""
    through: str | None = None
    passage_cost: str = 'difficult'


@contextmanager
def crossing(engine, actor, occupant_id, cost='difficult'):
    """Scope one passage grant, not terrain immunity, for this mover only."""
    previous = getattr(engine, '_rider_crossing', None)
    engine._rider_crossing = {'actor_id': actor.entity_id, 'occupant_id': occupant_id, 'entered': False, 'cost': cost}
    try:
        yield
    finally:
        engine._rider_crossing = previous


def route_permission(engine, mover, occupant):
    scope = getattr(engine, '_rider_crossing', None) or {}
    if scope.get('actor_id') != mover.entity_id or scope.get('occupant_id') != occupant.entity_id:
        return None
    if not scope['entered'] or set(engine._actor_volume(mover)) & set(engine._actor_volume(occupant)):
        return scope['cost']
    return None


def consume_crossing(engine, mover, occupant, intent):
    scope = getattr(engine, '_rider_crossing', None) or {}
    if scope.get('actor_id') == mover.entity_id and scope.get('occupant_id') == occupant.entity_id:
        scope['entered'] = True


def crossed(engine, actor, path, occupant_id):
    """Number of separate entries into this creature's volume along a route."""
    occupant = engine.state.actors[occupant_id]
    volume = set(engine._actor_volume(occupant))
    inside = [bool(set(engine._actor_volume(actor, cell)) & volume) for cell in path]
    return sum(not before and after for before, after in zip(inside, inside[1:]))


def routes(engine, actor, distance, *, through=(), require_through=False, edge_allowed=None,
           passage_cost='difficult'):
    """Legacy grid routes by default; native search for one-creature passage.

    With no through IDs, preserve the original paths, costs and return types.
    Each named creature is considered independently, never as permission to
    cross the entire roster. Independent native passage grants still apply.
    require_through is for an ability whose ending result needs actual transit.
    passage_cost='free' waives only the creature surcharge (Empty Cup's opposite
    side alternative); real terrain, dragging and posture still cost normally.
    """
    from .needle import cell_id
    from .voluntary_movement import approach_bar, path_allowed

    if not through:
        if engine._effective_speed(actor) <= 0:
            return {}
        bar = approach_bar(engine, actor)
        found = engine.grid.reachable(actor.position, movement_ft=distance // engine._drag_multiplier(actor),
            occupied_cells=engine._occupied_cells_except(actor.entity_id),
            difficult_cells=engine._hostile_difficult_cells(actor), footprint=engine._footprint(actor))
        return {cell_id(cell): path for cell, (path, cost) in found.items()
                if cell != actor.position and cost > 0 and path_allowed(engine, actor, path, bar=bar)}

    from .granted_movement import routes as native_routes, CrossingConstraint
    from .gate2_runtime_models import Position
    from .target_knowledge import knowledge

    out, prices = {}, {}
    for occupant_id in (None, *sorted(set(through))):
        if occupant_id is None and require_through:
            continue
        if occupant_id:
            occupant = engine.state.actors.get(occupant_id)
            if occupant is None or not occupant.active or occupant is actor:
                continue
            known = knowledge(engine, actor, occupant)
            if known is None or known.mode != 'DIRECT' or engine._distance_actor_to_actor(actor, occupant) > distance:
                continue
        constraint = None
        if occupant_id:
            volume = set(engine._actor_volume(occupant))
            constraint = CrossingConstraint(lambda cell: bool(set(engine._actor_volume(actor,
                Position(x=cell[0], y=cell[1], z=cell[2] if len(cell) > 2 else 0))) & volume),
                required=require_through)
        with crossing(engine, actor, occupant_id, passage_cost):
            found = native_routes(engine, actor, distance, crossing=constraint, edge_allowed=edge_allowed)
            for cell, (path, cost, mode) in found.items():
                entries = crossed(engine, actor, path, occupant_id) if occupant_id else 0
                if entries > 1 or (require_through and entries != 1):
                    continue
                key = cell_id(cell)
                if key not in prices or cost < prices[key]:
                    out[key] = PassageRoute(tuple(path), mode, occupant_id, passage_cost)
                    prices[key] = cost
    return out


def step(engine, actor, path, source):
    """Check the full willing route for visible fear, including direct callers.

    Forced movement uses forced_route and is exempt from this willing-path veto.
    Preserve existing entry-interruption behavior: through-creature routes may
    have intermediate occupied squares that are not legal stopping locations.
    """
    from . import typed_reactions, victory
    from .voluntary_movement import path_allowed

    if not path_allowed(engine, actor, path):
        return
    for cell in path[1:]:
        previous = actor.position
        actor.position = cell
        engine._append_event("MOVEMENT_COMMITTED", source, actor_id=actor.entity_id,
            payload={"destination": cell.model_dump(mode="json"), "cost_ft": 0,
                     "without_provoking": True, "path": [previous.model_dump(mode="json"), cell.model_dump(mode="json")]})
        dragged, drag_stopped = engine._drag_along(actor)
        for other_id, dragged_path in dragged.items():
            engine._append_event("MOVEMENT_COMMITTED", source, actor_id=other_id,
                payload={"destination": dragged_path[-1].model_dump(mode="json"), "cost_ft": 0, "forced": True,
                         "dragged_by": actor.entity_id, "path": [square.model_dump(mode="json") for square in dragged_path]})
        engine._resolve_qi_hazard(actor)
        if actor.active:
            if not victory.decided(engine):
                typed_reactions.on_creature_event(engine, actor, "moved", moved_ft=int(engine.grid.distance_ft(previous, cell)))
                typed_reactions.on_passed(engine, actor, cell)
            typed_reactions.on_moved_geometry(engine, actor, previous, cell)
        if drag_stopped or not actor.active or actor.position != cell or engine._effective_speed(actor) <= 0 or engine.state.terminal_result is not None:
            break


def checkpoint_step(engine, actor, path, source, *, distance=None, provokes=False, ignore_oa_from=(), intent=None):
    """Commit through native per-step checkpoints, preserving ordinary movement.

    The route owns only its extra passage permission. Native execution rechecks
    live geometry, consumes first-entry notices, and recovers an interrupted
    transit to a free space. Return the actual grant budget spent.
    """
    from .granted_movement import path_cost, resolve_path

    occupant_id = path.through if isinstance(path, PassageRoute) else None
    if occupant_id and crossed(engine, actor, path, occupant_id) > 1:
        raise ValueError('A route grants only one crossing of a creature')
    with crossing(engine, actor, occupant_id, path.passage_cost if isinstance(path, PassageRoute) else 'difficult'):
        feet = path_cost(engine, actor, path) if distance is None else distance
        return resolve_path(engine, actor, path, source, feet=feet,
                            provokes=provokes, ignore_oa_from=ignore_oa_from, intent=intent)


def forced_route(engine, actor, path, source, source_actor):
    """Commit a legal forced path after reactions; never overwrite interrupted movement."""
    from . import typed_reactions, zones

    if len(path) < 2 or not actor.active or actor.position != path[0]:
        return
    distance = sum(int(engine.grid.distance_ft(a, b)) for a, b in zip(path, path[1:]))
    remaining = typed_reactions.on_forced_movement(engine, actor, source_actor, distance)
    if not actor.active or actor.position != path[0] or engine.state.terminal_result is not None:
        return
    for cell in path[1:]:
        previous = actor.position
        cost = int(engine.grid.distance_ft(previous, cell))
        if cost > remaining or not engine.grid.step_legal(previous, cell,
                occupied_cells=engine._occupied_cells_except(actor.entity_id), footprint=engine._footprint(actor)):
            break
        remaining -= cost
        actor.position = cell
        engine._append_event("MOVEMENT_COMMITTED", source, actor_id=actor.entity_id,
            payload={"destination": cell.model_dump(mode="json"), "cost_ft": 0, "forced": True,
                     "path": [previous.model_dump(mode="json"), cell.model_dump(mode="json")]})
        zones.on_moved(engine, actor, previous, cell, forced=True)
        if not actor.active or actor.position != cell or engine.state.terminal_result is not None:
            break


def volume_route(engine, actor, path, source):
    """Free forced placement: reject an initially blocked route before any movement.

    The caller authorizes the path and exemption from movement payment and OAs.
    Preflight includes every segment and the full destination volume. Zone entry,
    leave and following geometry run per segment through the shared placement seam.
    Effects can interrupt travel; never overwrite their relocation or removal.
    """
    from .needle import step_to

    if len(path) < 2 or not actor.active or actor.position != path[0]:
        return False
    def legal(start, end):
        occupied = engine._occupied_volumes_except(actor.entity_id)
        return (engine.grid.volume_legal(end, footprint=engine._footprint(actor), occupied_cells=occupied)
                and engine.grid.volume_step_legal(start, end, footprint=engine._footprint(actor), occupied_cells=occupied))
    if not all(legal(start, end) for start, end in zip(path, path[1:])):
        return False
    for start, end in zip(path, path[1:]):
        if not actor.active or engine.state.terminal_result is not None or actor.position != start or not legal(start, end):
            return False
        step_to(engine, actor, end, source, forced=True)
        if not actor.active or actor.position != end:
            return False
    return actor.position == path[-1]
