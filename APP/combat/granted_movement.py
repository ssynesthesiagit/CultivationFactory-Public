"""Immediate movement granted by abilities, using native movement and reactions.

Merciful Hand uses a separate distance budget and exempts one named reactor.
Alchemy's Formula Intensification uses the same budget and exempts all reactors.
Sky-Treading's Pursuit Without Horizon uses native candidates and commits only
destinations that are closer to its visible trigger subject.
Other abilities may reuse the same path/terrain/drag/Speed checks without
changing the actor's ordinary movement allowance or suppressing every enemy.
Menus use observed occupancy and the same voluntary destination restrictions as
ordinary movement. Actual occupancy is checked only by native step execution,
which records unseen contact. Neither query mutates state or grants information.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from collections.abc import Callable, Sequence
from .gate2_runtime_models import LegalCandidate, Position


@dataclass(frozen=True)
class Route(Sequence):
    """Offered path and mode; shared by granted_moves and native validation.

    Query-only value, never stored in fight state. Iteration remains compatible
    with callers that inspect path positions; pass the route intact to commit.
    """
    positions: tuple[Position, ...]
    mode: str

    def __getitem__(self, index):
        return self.positions[index]

    def __len__(self):
        return len(self.positions)


@dataclass(frozen=True)
class CrossingConstraint:
    """Pure before/inside/after constraint for the native ground/spatial searches.

    inside(cell) tests overlap at an anchor (integer x/y[/z] tuple).
    A route may enter once, retain entry on interior steps, then exit; it may
    never re-enter or stop inside. required=False also admits routes that
    never enter. This constrains paths, not passage permission or terrain cost.
    Query-only; no creature, event or fight state is changed.
    """
    inside: Callable
    required: bool = True

    def phase(self, cell, previous=0):
        if self.inside(cell):
            return None if previous == 2 else 1
        return 2 if previous else 0

    def accepts(self, phase):
        return phase == 2 or (phase == 0 and not self.required)


def movement_mode(engine, actor, path, mode=None):
    from . import flight
    selected = mode or (path.mode if isinstance(path, Route) else None)
    if selected is None:
        selected = 'fly' if any(p.z for p in path) and flight.profile(engine, actor).speed_ft else 'walk'
    if selected not in {'walk', 'fly', 'climb', 'impulse'}:
        raise ValueError('Granted movement requires walking, flying or climbing (or an explicitly admitted impulse mode)')
    return selected


def _spatial(engine, actor):
    from . import flight
    return bool(actor.position.z or flight.profile(engine, actor).speed_ft)


@contextmanager
def granted_pool(engine, actor, feet):
    """Account one separately granted movement through the shared grant contract.

    Native traversal and the checkpoints it runs price steps against the grant
    while the creature's unrelated ordinary allowance is hidden. The live
    ``engine._granted_movement_budget`` is the same transient value the
    extension grant hooks read: nested effect scopes see the ordinary pool
    again (a gain or a spend there belongs to ordinary movement), and the
    shared event hook restores ordinary at the grant's own commit, before
    later observers, when that commit is a plain system move.

    On exit the ordinary pool keeps everything the grant gained while it
    resolved -- an award made by a ``MOVEMENT_COMMITTED`` observer, for
    example -- and the grant itself is discarded. It never restores a stale
    snapshot over those changes. Used by :func:`resolve_candidate` here and by
    the extension grant path (Reeling Step, Swaying Guard, Court) in
    ``combat/ext/granted_movement.py``.
    """
    previous = getattr(engine, '_granted_movement_budget', None)
    grant = int(feet)
    budget = {'actor': actor, 'ordinary': actor.movement_remaining_ft,
              'grant': grant, 'exposed': False, 'committed': False}
    try:
        engine._granted_movement_budget = budget
        actor.movement_remaining_ft = grant
        yield budget
    finally:
        if not budget['exposed']:
            budget['ordinary'] += max(0, int(actor.movement_remaining_ft) - grant)
        if not budget['committed']:
            actor.movement_remaining_ft = (0 if getattr(actor, 'life_state', None) is not None
                                           else budget['ordinary'])
        engine._granted_movement_budget = previous


def routes(engine, actor, feet, mode=None, *, crossing=None, edge_allowed=None):
    """Separate-budget movement uses the same receipt inventory as native routes."""
    from . import flight
    from .passage_routes import Resources, reachable
    if (crossing is None and edge_allowed is None and (mode == 'walk' or not _spatial(engine, actor))
            and Resources(engine, actor).groups):
        budget, edge_limit = flight.route_limits(engine, actor, mode or 'walk', feet)
        limited = reachable(engine, actor, budget, mode or 'walk', edge_limit=edge_limit)
        if limited is not None:
            return limited
    return _routes(engine, actor, feet, mode, crossing=crossing, edge_allowed=edge_allowed)


def _routes(engine, actor, feet, mode=None, *, crossing=None, edge_allowed=None):
    """Where a grant of ``feet`` can legally carry this creature: cell -> (path, cost, mode).

    The one reachability query behind :func:`candidates`, and the general seam a movement rule reads when it
    must know a grant's own reach rather than a route's geometric length (Set Up's endpoint exception). The
    grant budget is priced exactly as native movement prices a route -- terrain, dragging, footprint, flight
    and voluntary-movement restrictions -- and the creature's ordinary movement allowance, position and events
    are left untouched. Read-only; nothing here is stored in fight state.

    ``mode`` (optional) restricts the search to one movement mode (``'walk'`` or ``'fly'``) instead of the
    default merged every-mode answer, so a rule can price a movement against the mode that actually governs it:
    a walking grant must not count an endpoint reachable only by flying. Granting is limited to walking and
    flying (see :func:`movement_mode`), so those are the only two modes that arise here.
    Elevated walking uses the spatial search, preserving the supporting surface and native volume/cost checks.
    Optional crossing: CrossingConstraint expands the native search state
    with before/inside/after progress, so a cheaper detour cannot hide a required
    transit. It supplies no permission or discount. Optional pure
    edge_allowed(start, end) prunes edges in both modes. None preserves the
    ordinary search and tie order. Empty Cup, Flowing Evasion and White Wing use
    these through their scoped passage helper.
    """
    from .movement_speeds import can_move
    if not actor.active or not can_move(engine, actor):
        return {}
    drag = engine._drag_multiplier(actor)
    from .voluntary_movement import path_allowed
    from . import flight
    if mode in {'fly', 'impulse'} or actor.position.z or (mode is None and _spatial(engine, actor)):
        return {cell: (tuple(path), cost, flown)
                for cell, (path, cost, flown) in flight.reachable(engine, actor, grant_ft=feet, mode=mode,
                    crossing=crossing, edge_allowed=edge_allowed).items()
                if cell != actor.position and path_allowed(engine, actor, path)}
    feet, edge_limit = flight.route_limits(engine, actor, 'walk', feet)
    if not feet:
        return {}
    from .voluntary_movement import edge_predicate
    from .movement_costs import surcharge, walk_edge_surcharge
    from .posture import walking_extra
    from .creature_passage import geometry
    occupied, end_blocked, extra_difficult, _ = geometry(engine, actor, observed=True)
    restriction = edge_predicate(engine, actor)
    def allowed(a, b):
        return ((restriction is None or restriction(a, b))
                and (edge_allowed is None or edge_allowed(a, b)))
    reachable = engine.grid.reachable(actor.position, movement_ft=feet // drag,
        edge_limit=(lambda a, b: edge_limit(a, b) // drag) if edge_limit else None,
        extra_step_cost_ft=surcharge(engine, actor),
        edge_surcharge=walk_edge_surcharge(engine, actor),
        occupied_cells=occupied, end_blocked_cells=end_blocked,
        difficult_cells=engine._hostile_difficult_cells(actor) | extra_difficult,
        footprint=engine._footprint(actor),
        extra_step_multiplier=walking_extra(engine, actor),
        crossing=crossing,
        **({'edge_allowed': allowed} if restriction is not None or edge_allowed is not None else {}))
    return {cell: (tuple(path), int(cost) * drag, 'walk')
            for cell, (path, cost) in sorted(reachable.items(), key=lambda item: (item[0].y, item[0].x))
            if cell != actor.position and cost * drag <= feet and path_allowed(engine, actor, path)}


def candidates(engine, actor, feet, intent, source, *, native=False):
    """Legal separate-budget routes as offered candidates, each stamped with the grant that built it.

    ``metadata['movement_allowance_ft']`` is the grant's own budget, so a whole-route rule consulted for a
    candidate (``candidate_allowed``) can price itself against the movement actually being made instead of the
    mover's unrelated ordinary allowance. Native callers keep all the actor's
    movement modes and native route metadata, with the same independent cap.
    The default keeps the existing walking/flying grant query and option IDs.
    """
    if not actor.active:
        return {}
    if native:
        out = {}
        for candidate in engine._movement_candidates(actor, movement_grant_ft=feet):
            candidate = candidate.model_copy(update={
                'decision_id': intent.decision_id, 'state_version': intent.state_version,
                'source_definition_id': source,
                'metadata': {**candidate.metadata, 'movement_allowance_ft': feet},
            })
            out[candidate.candidate_id] = candidate
        return out
    spatial = _spatial(engine, actor)
    out = {}
    for cell, (path, cost, mode) in routes(engine, actor, feet).items():
        suffix = f'{cell.x},{cell.y},{cell.z}' if spatial else f'{cell.x},{cell.y}'
        out[f'step:{suffix}'] = LegalCandidate(candidate_id=f'grant:{suffix}',
            decision_id=intent.decision_id, state_version=intent.state_version, kind='MOVE',
            actor_id=actor.entity_id, source_definition_id=source,
            display_name=f'Move to {cell.z * 5} ft. altitude' if spatial else 'Step',
            destination=cell, canonical_path=path, movement_cost_ft=cost,
            metadata={'movement_mode': mode, 'movement_allowance_ft': feet} if spatial
                     else {'movement_allowance_ft': feet})
    return out


def path_cost(engine, actor, path, *, mode=None):
    """Granted movement remains limited to walking/flying, never native jumps.

    A quote only: the caller supplies the grant's own distance, so the ordinary
    allowance of each step is not an admission limit here.
    """
    _validate_origin(actor, path)
    return native_path_cost(engine, actor, path, mode=movement_mode(engine, actor, path, mode),
                            check_budget=False)


def _validate_origin(actor, path):
    if not path or any(not isinstance(p, Position) for p in path) or path[0] != actor.position:
        raise ValueError('Movement must start at the creature\'s current space')


def native_path_cost(engine, actor, path, *, mode, check_budget=True, grant_ft=None):
    """Validate an offered route against observed geometry; return terrain/drag cost.

    Hidden occupancy is deliberately left for native contact handling, which
    stops safely without charging the blocked step. This query never moves actors.
    Native route admission/recovery and granted movement share these checks;
    the granted wrapper restricts modes, native jumps also enforce posture/height.
    Each cumulative step is checked against the live ordinary or granted
    allowance of its governing mode; a caller that only quotes a path it funds
    itself passes check_budget=False.
    """
    _validate_origin(actor, path)
    from .creature_passage import geometry
    _, _, extra_difficult, _ = geometry(engine, actor, observed=True)
    difficult = engine._hostile_difficult_cells(actor) | extra_difficult
    footprint = engine._footprint(actor)
    from .terrain_materials import profile as material_profile
    material = material_profile(engine, actor, mode)
    from .terrain_materials import placement_legal
    if not placement_legal(engine, actor, path[-1], mode, observed=True):
        raise ValueError('Movement must end in a free legal space')
    from . import flight
    if mode not in {'walk', 'fly', 'impulse', 'jump', 'climb', 'jump_down'} and material is None:
        raise ValueError('Movement requires walking, flying or jumping')
    from .posture import allows_jumping
    if mode == 'jump' and (not allows_jumping(actor) or not flight.valid_jump(engine, actor, path, preview=True)):
        raise ValueError('This route exceeds the creature\'s jump height or prevents jumping')
    from .roof_movement import valid_climb, valid_drop
    if mode == 'climb' and not valid_climb(engine, actor, path):
        raise ValueError('Climbing requires a supported space or existing grip, usable Speed, and an upright creature')
    if mode == 'jump_down' and not valid_drop(engine, actor, path):
        raise ValueError('Jump down by stepping off a supported edge into open space')
    from .voluntary_movement import path_allowed
    if not path_allowed(engine, actor, path):
        raise ValueError('Frightened prevents this movement toward a visible source')
    from .passage_routes import Resources, path_cost
    limits = flight.path_limits(engine, actor, path, mode, grant_ft=grant_ft) if check_budget else None
    if Resources(engine, actor).groups:
        return path_cost(engine, actor, path, mode, limits=limits)
    from itertools import repeat
    cost = 0
    for a, b, limit in zip(path, path[1:], repeat(None) if limits is None else limits):
        if not flight.step_allowed(engine, actor, a, b, mode=mode, observed=True):
            raise ValueError('Granted movement requires a legal path of adjacent spaces')
        cost += flight.step_cost(engine, actor, a, b, mode, difficult)
        if limit is not None and cost > limit:
            raise ValueError('This route uses more movement than remains for one of its steps, whether walking or climbing or another movement mode, including difficult terrain')
    return cost


def resolve_path(engine, actor, path, source, *, feet, intent=None, provokes=True, ignore_oa_from=(), mode=None, use_movement=False):
    """Run a rider's route through native steps/OAs; return actual granted feet spent.

    Call inside the accepted action transaction. The caller owns its grant pool,
    consent and costs. Patrol Responses provoke; Interpose explicitly exempts all
    reactors. Merciful Hand can exempt one reactor. Ordinary movement is untouched.
    Player pauses/errors unwind the outer transaction; an interrupted grant spends
    only the returned distance. The normal recorded path remains authoritative.
    """
    if type(feet) is not int or feet < 0 or type(provokes) is not bool:
        raise ValueError('Granted movement requires a nonnegative distance and an explicit provoking rule')
    if not isinstance(source, str) or not source:
        raise ValueError('Granted movement requires its source')
    ignore_oa_from = tuple(ignore_oa_from)
    if any(not isinstance(a, str) or a not in engine.state.actors for a in ignore_oa_from):
        raise ValueError('Granted movement names an unknown exempt creature')
    mode = movement_mode(engine, actor, path, mode)
    path = tuple(path)
    _validate_origin(actor, path)
    from .movement_speeds import can_move
    if len(path) == 1 or not actor.active or not can_move(engine, actor):
        return 0
    from . import flight
    grant_ft = None if use_movement else feet
    if not flight.edge_allowance(engine, actor, path[0], path[1], mode, grant_ft):
        return 0
    cost = native_path_cost(engine, actor, path, mode=mode, check_budget=True, grant_ft=grant_ft)
    if cost > feet:
        raise ValueError('Granted movement exceeds its distance allowance')
    intent = intent or getattr(engine, '_active_intent', None)
    if intent is None:
        raise ValueError('Granted movement requires an active action')
    candidate = LegalCandidate(candidate_id='grant:path', decision_id=intent.decision_id,
        state_version=intent.state_version, kind='MOVE', actor_id=actor.entity_id,
        source_definition_id=source, display_name='Granted movement', destination=path[-1],
        canonical_path=path, movement_cost_ft=cost, metadata={'movement_mode': mode})
    return _commit_candidate(engine, actor, candidate, source, feet, intent, provokes, ignore_oa_from, use_movement)


def resolve_candidate(engine, actor, candidate, source, *, feet, intent, provokes=True, ignore_oa_from=()):
    """Commit an already offered native movement mode with a separate grant.

    Pursuit and future movement-grant consumers can retain native jump/climb
    metadata instead of flattening a selected candidate to a walk/fly path.
    Like resolve_path, this can exempt named creatures' Opportunity Attacks
    while still allowing all others. No caller means no state change.
    """
    if (type(feet) is not int or feet < 0 or type(provokes) is not bool
            or not isinstance(source, str) or not source or intent is None):
        raise ValueError('Native granted movement requires its source, intent, budget and provoking rule')
    if candidate.kind != 'MOVE' or candidate.actor_id != actor.entity_id:
        raise ValueError('Native granted movement requires the moving creature\'s candidate')
    path = tuple(candidate.canonical_path)
    mode = candidate.metadata.get('movement_mode', 'walk')
    from .movement_speeds import can_move
    if len(path) < 2 or not actor.active or not can_move(engine, actor):
        return 0
    ignore_oa_from = tuple(ignore_oa_from)
    if any(not isinstance(a, str) or a not in engine.state.actors for a in ignore_oa_from):
        raise ValueError('Granted movement names an unknown exempt creature')
    cost = native_path_cost(engine, actor, path, mode=mode, check_budget=True, grant_ft=feet)
    candidate = candidate.model_copy(update={'movement_cost_ft': cost, 'source_definition_id': source})
    # Native movement consumers still consult the actor's live allowance while
    # resolving individual steps, even though the grant is independently capped
    # by ``granted_ft``. The shared grant accounting exposes the grant for this
    # accepted movement and keeps any movement the mover gains while it
    # resolves (a completed Bearing's award, for example) in the ordinary pool.
    with granted_pool(engine, actor, feet):
        return _commit_candidate(engine, actor, candidate, source, feet, intent, provokes, ignore_oa_from, False)


def _commit_candidate(engine, actor, candidate, source, feet, intent, provokes, ignore_oa_from, use_movement):
    """Shared settlement for path grants and full native candidate grants."""
    exempt = tuple(ignore_oa_from) if provokes else tuple(engine.state.actors)
    start = len(engine.events)
    from .reaction_trigger import trigger_scope
    with trigger_scope(engine, 'LEAVE_REACH', actor_id=actor.entity_id,
                       target_id=actor.entity_id, source_id=source, roll_kind=''):
        engine._resolve_movement(actor, candidate, intent, granted_ft=None if use_movement else feet,
                                 ignore_oa_from=exempt, grant_source=source)
    receipt = next((e for e in reversed(engine.events[start:]) if e.event_type == 'MOVEMENT_COMMITTED'
                    and e.actor_id == actor.entity_id and e.source_definition_id == source), None)
    return int(receipt.payload['cost_ft' if use_movement else 'granted_cost_ft']) if receipt is not None else 0
