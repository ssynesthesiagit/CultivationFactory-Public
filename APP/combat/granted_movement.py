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
from typing import Any
from dataclasses import dataclass, replace
from collections.abc import Callable, Sequence
from .relation_models import opposed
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


def moving_intent(engine, actor, source):
    """The action under way, or one of the mover's own: before the first turn nothing is under way."""
    from .gate2_runtime_models import ActionIntent
    return getattr(engine, '_active_intent', None) or ActionIntent(
        intent_id=f'granted-move:{engine.state.event_sequence}', decision_id='granted-move', candidate_id=source,
        state_version=engine.state.state_version, actor_id=actor.entity_id)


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
    ``this module``.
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


def routes(engine, actor, feet, mode=None, *, crossing=None, edge_allowed=None, flight_end_z=None):
    """Separate-budget movement uses the same receipt inventory as native routes."""
    from . import flight
    from .passage_routes import Resources, reachable
    if (crossing is None and edge_allowed is None and (mode == 'walk' or not _spatial(engine, actor))
            and Resources(engine, actor).groups):
        budget, edge_limit = flight.route_limits(engine, actor, mode or 'walk', feet)
        limited = reachable(engine, actor, budget, mode or 'walk', edge_limit=edge_limit)
        if limited is not None:
            return limited
    return _routes(engine, actor, feet, mode, crossing=crossing, edge_allowed=edge_allowed, flight_end_z=flight_end_z)


def _routes(engine, actor, feet, mode=None, *, crossing=None, edge_allowed=None, flight_end_z=None, exchange=False):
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
    from .voluntary_movement import approach_bar, path_allowed
    from . import flight
    bar = approach_bar(engine, actor)
    if mode in {'fly', 'impulse'} or actor.position.z or (mode is None and _spatial(engine, actor)):
        return {cell: (tuple(path), cost, flown)
                for cell, (path, cost, flown) in flight.reachable(engine, actor, grant_ft=feet, mode=mode,
                    crossing=crossing, edge_allowed=edge_allowed, flight_end_z=flight_end_z).items()
                if cell != actor.position and path_allowed(engine, actor, path, bar=bar)}
    feet, edge_limit = flight.route_limits(engine, actor, 'walk', feet)
    if not feet:
        return {}
    from .voluntary_movement import edge_predicate
    from . import phasing
    from .movement_costs import surcharge, walk_edge_surcharge
    from .posture import walking_extra
    from .creature_passage import geometry
    occupied, end_blocked, extra_difficult, _ = geometry(engine, actor, observed=True)
    if exchange:
        for ally in engine.state.actors.values():
            if ally.team_id == actor.team_id and ally is not actor:
                end_blocked.difference_update(engine._actor_cells(ally))
                extra_difficult.difference_update(engine._actor_cells(ally))
    restriction = edge_predicate(engine, actor)
    def allowed(a, b):
        return ((restriction is None or restriction(a, b))
                and (edge_allowed is None or edge_allowed(a, b)))
    reachable = phasing.grid(engine, actor).reachable(actor.position, movement_ft=feet // drag,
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
            if cell != actor.position and cost * drag <= feet and path_allowed(engine, actor, path, bar=bar)}


def candidates(engine, actor, feet, intent, source, *, native=False, native_modes=False, mode=None, straight=False, obstacle=False):
    """Legal separate-budget routes as offered candidates, each stamped with the grant that built it.

    ``metadata['movement_allowance_ft']`` is the grant's own budget, so a whole-route rule consulted for a
    candidate (``candidate_allowed``) can price itself against the movement actually being made instead of the
    mover's unrelated ordinary allowance. Native callers keep all the actor's
    movement modes and native route metadata, with the same independent cap.
    The default keeps the existing walking/flying grant query and option IDs.
    Callers committing full candidates can also opt into the native traversal
    routes (``native_modes``: climbing, the one native traversal set) through the same route seam the native
    menu uses. Path-only and scoped crossing callers retain their existing
    route contract, so a ``crossing`` or ``edge_allowed`` grant stays bounded.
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
    origin = actor.position

    def outward(a, b):
        return (a == origin or (b.x-a.x, b.y-a.y, b.z-a.z) == tuple((d > 0)-(d < 0) for d in
                (a.x-origin.x, a.y-origin.y, a.z-origin.z)))

    crossing = CrossingConstraint(lambda c: c[:2] in engine.grid.blocked) if obstacle else None
    preferred = routes(engine, actor, feet, mode=mode, crossing=crossing, edge_allowed=outward if straight else None)
    alternatives = []
    if native_modes and mode is None and not (straight or obstacle):
        from .movement_routes import merge_modes, native_selector, traversal_routes
        from .read_queries import read_frame
        from .voluntary_movement import approach_bar, path_allowed

        bar = approach_bar(engine, actor)
        with read_frame(engine):
            preferred = dict(preferred)
            for incoming in traversal_routes(engine, actor, grant_ft=feet, path_selector=native_selector(engine, actor)):
                merge_modes(preferred, {cell: route for cell, route in incoming.items()
                    if cell != actor.position
                    and path_allowed(engine, actor, route[0], bar=bar)}, alternatives)

    out = {}
    for alternative, offered in ((False, preferred.items()), (True, alternatives)):
        for cell, (path, cost, way) in offered:
            altitude = spatial or (native_modes and bool(cell.z))
            suffix = f'{cell.x},{cell.y},{cell.z}' if altitude else f'{cell.x},{cell.y}'
            key = f'route:{suffix}:{way}' if alternative else f'step:{suffix}'
            out[key] = LegalCandidate(candidate_id=f'grant:{suffix}' + (f':{way}' if alternative else ''),
                decision_id=intent.decision_id, state_version=intent.state_version, kind='MOVE',
                actor_id=actor.entity_id, source_definition_id=source,
                display_name=f'Move to {cell.z * 5} ft. altitude' if altitude else 'Step',
                destination=cell, canonical_path=tuple(path), movement_cost_ft=cost,
                metadata={'movement_allowance_ft': feet,
                          **({'movement_mode': way} if native_modes or spatial else {})})
    return out


def path_cost(engine, actor, path):
    """Granted movement remains limited to walking/flying, never native jumps.

    A quote only: the caller supplies the grant's own distance, so the ordinary
    allowance of each step is not an admission limit here.
    """
    _validate_origin(actor, path)
    return native_path_cost(engine, actor, path, mode=movement_mode(engine, actor, path),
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
    ground = geometry(engine, actor, observed=True)
    difficult = engine._hostile_difficult_cells(actor) | ground[2]
    from .terrain_materials import placement_legal
    if not placement_legal(engine, actor, path[-1], observed=True):
        raise ValueError('Movement must end in a free legal space')
    from . import flight
    if mode not in {'walk', 'fly', 'impulse', 'jump', 'climb', 'jump_down'}:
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
    from .motion import repriced
    from .read_queries import read_frame, shared_query

    def passage(query):
        if query is geometry:
            return ground
        return shared_query(engine, ('path_volume', id(actor), actor.position),
                            lambda: query(engine, actor, observed=True), refs=(actor,))

    # The mover stays at the origin throughout this quote. Only execution moves it.
    cost = 0
    with read_frame(engine), repriced(engine, actor):
        steps = flight.Steps(engine, actor, difficult)
        for a, b, limit in zip(path, path[1:], repeat(None) if limits is None else limits):
            if not flight.step_allowed(engine, actor, a, b, mode=mode, observed=True, passage=passage):
                raise ValueError('Granted movement requires a legal path of adjacent spaces')
            cost += steps.cost(a, b, mode)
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
    intent = intent or moving_intent(engine, actor, source)
    candidate = LegalCandidate(candidate_id='grant:path', decision_id=intent.decision_id,
        state_version=intent.state_version, kind='MOVE', actor_id=actor.entity_id,
        source_definition_id=source, display_name='Granted movement', destination=path[-1],
        canonical_path=path, movement_cost_ft=cost, metadata={'movement_mode': mode})
    return _commit_candidate(engine, actor, candidate, source, feet, intent, provokes, ignore_oa_from, use_movement)


def _commit_candidate(engine, actor, candidate, source, feet, intent, provokes, ignore_oa_from, use_movement):
    """Shared settlement for path grants and full native candidate grants."""
    exempt = tuple(ignore_oa_from) if provokes else tuple(engine.state.actors)
    start = len(engine.events)
    engine._resolve_movement(actor, candidate, intent, granted_ft=None if use_movement else feet,
                             ignore_oa_from=exempt, grant_source=source)
    receipt = next((e for e in reversed(engine.events[start:]) if e.event_type == 'MOVEMENT_COMMITTED'
                    and e.actor_id == actor.entity_id and e.source_definition_id == source), None)
    return int(receipt.payload['cost_ft' if use_movement else 'granted_cost_ft']) if receipt is not None else 0


from typing import Any


CONDITION = "condition:typed.deny_teleport"


def deny_teleport(ctx: Any, row: dict[str, Any]) -> None:
    from .typed_executor import effect_subjects, effect_expiry, parent_instance_id

    for subject in effect_subjects(ctx, row, harmful=True):
        if subject.active:
            data = {"label": "Cannot teleport"}
            if row.get("parent_condition"):
                parent = parent_instance_id(subject, row["parent_condition"], ctx.source, ctx.actor.entity_id)
                if parent is not None:
                    data["ends_with_instance"] = parent
            ctx.engine._apply_condition(subject, CONDITION, ctx.source, ctx.actor.entity_id,
                                        expires_on=effect_expiry(ctx, row, subject, condition=True) or "START_OF_SOURCE_NEXT_TURN",
                                        data=data)


def gate(ctx: Any, start: Any, destination: Any) -> bool | None:
    held = any(c.condition_id == CONDITION for c in ctx.actor.conditions.values())
    if not held:
        return None
    from .zones import note

    note(ctx.engine, ctx.source, ctx.actor, f"{ctx.actor.display_name} cannot teleport and stays where it is.")
    return False



from contextvars import ContextVar
from typing import Any


_VISIBLE_STEP: ContextVar[tuple[int, str, str] | None] = ContextVar(
    "general_rider_visible_step", default=None
)


def step(ctx: Any, row: dict[str, Any]) -> None:
    """Execute a new typed self step; old ``movement`` and ``rider_step`` rows are inert here."""

    if row.get("applies_to") == "protected":
        ctx = replace(ctx, actor=ctx.engine.state.actors[ctx.typed["protects"]])
    if row.get("replaces_step"):
        ctx.damage_cache["instead_of_step"] = True
    elif row.get("no_oa_from_target") and ctx.damage_cache.pop("instead_of_step", False):
        return
    if row.get("double_on_hit") and ctx.damage_cache.get("last_hit"):
        row = {**row, "distance_ft": 2 * row["distance_ft"]}
    if row.get("now") and (row.get("converge") or row.get("exchange") or row.get("choose_order") or row.get("applies_to") == "ally"):
        from .save_context import pick, pick_creature
        me, ally = ctx.actor, ctx.target or next(iter(ctx.targets), ctx.actor)
        movers = [me]
        if row.get("release"):
            from .typed_executor import run_effects
            from .wheel_moves import stand
            for one in ([me, ally] if row.get("choose_order") else [me]):
                run_effects(replace(ctx, actor=one, target=one, targets=[one]),
                            [{"type": "remove_condition", "applies_to": "self", "conditions": row["release"], "count": 1}])
                stand(ctx, one)
            if row.get("choose_order"):
                _rider_step(replace(ctx, actor=ally), {"distance_ft": row["gather_ft"], "toward_id": me.entity_id, "closer": True, "no_oa": True, "now": True})
        if row.get("toward") == "caster":
            row = {**row, "toward_id": me.entity_id}
        if row.get("away_from_user"):
            row = {**row, "away_id": me.entity_id}
        if row.get("choose_order"):
            order = pick(ctx.engine, me, "first", ctx.action.display_name, [me.entity_id, ally.entity_id],
                         labels={a.entity_id: a.display_name for a in (me, ally)}, subject=ally, optional=False,
                         choose="Who moves first?")
            movers = [me, ally] if order == [me.entity_id] else [ally, me]
        elif row.get("vacated_by"):
            if not (answer := ctx.damage_cache.get(row["vacated_by"])):
                return
            movers = [ctx.engine.state.actors[answer]]
            row = {**row, "exact_cell": ctx.damage_cache["teleport_departure", ctx.source]}
        elif row.get("toward_owner"):
            movers = [ctx.engine.state.actors[ctx.typed["protects"]] if ctx.typed.get("protects") else ally]
            row = {**row, "toward_id": me.entity_id, "closer": True}
        elif row.get("converge"):
            if ally is me:
                mover = pick_creature(ctx, "approach", row["range_ft"])
                if not mover:
                    return
                movers = [mover]
            row = {**row, "toward_id": ally.entity_id, "closer": True}
        elif not row.get("exchange"):
            movers = [ally]
        for mover in movers:
            start = mover.position
            if row.get("stay_hidden"):
                mover.turn_flags["stay_hidden"] = True
            try:
                _rider_step(replace(ctx, actor=mover), row)
            finally:
                mover.turn_flags.pop("stay_hidden", None)
        if row.get("ally_shield") and (ally is not me or mover.position != start):
            from .wheel_moves import protected
            protected(ctx, ally if ally is not me else mover, row["ally_shield"])
        return
    token = None
    try:
        if row.get("visible_destination"):
            token = _VISIBLE_STEP.set((id(ctx.engine), ctx.actor.entity_id, ctx.source))
        start = ctx.actor.position
        _rider_step(ctx, row)
        if after := ctx.damage_cache.pop("after_step", None):
            from .typed_executor import run_effects
            run_effects(replace(ctx, target=after[0], targets=[after[0]]), after[1])
        if row.get("vacated") and ctx.actor.position != start:
            from .creature_passage import draw_ally
            draw_ally(ctx, start, row["vacated"])
    finally:
        if token is not None:
            _VISIBLE_STEP.reset(token)


def visible_destination(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    scope = _VISIBLE_STEP.get()
    if scope != (id(engine), actor.entity_id, candidate.source_definition_id) \
            or action is not None or candidate.kind != "MOVE" or candidate.destination is None:
        return None
    from . import senses, zones

    p = candidate.destination
    if not engine._line_of_sight_actor_to_cell(actor, p):
        return False
    # Restrict only visibility. Native granted candidates already preserve
    # altitude, footprint, path and observed occupancy. Re-enumerating teleport
    # destinations would flatten flight and disclose an unseen occupant.
    seen = actor.model_copy(update={"position": p, "conditions": {}})
    blinded_conditions = set(senses.rules().get("blinded_conditions") or [])
    blinded = any(c.condition_id in blinded_conditions for c in actor.conditions.values())
    if blinded and not senses.perceives_without_sight(engine, actor, seen):
        return False
    return False if zones.hidden_from(engine, actor, seen) else None



from typing import Any



def _route(engine: Any, actor: Any, aim: Any, distance: int) -> list[Any] | None:
    from .movement_routes import routes

    paths = routes(engine, actor, distance)
    if not paths:
        return None
    exact = next((path for path in paths.values() if path[-1] == aim), None)
    if exact is not None:
        return exact
    return min(paths.values(), key=lambda path: (engine.grid.distance_ft(path[-1], aim), len(path), path[-1].y, path[-1].x))


def follow(ctx, start, end):
    """Follow a displacement by the distance actually travelled, on a free legal route."""
    engine, actor = ctx.engine, ctx.actor
    feet = engine.grid.distance_ft(start, end)
    aim = actor.position.model_copy(update={"x": actor.position.x + end.x - start.x, "y": actor.position.y + end.y - start.y})
    intent = moving_intent(engine, actor, ctx.source)
    routes = candidates(engine, actor, feet, intent, ctx.source, native_modes=True)
    route = next((c for c in routes.values() if c.destination == aim), None)
    if route:
        engine._resolve_movement(actor, route, intent, granted_ft=feet, ignore_oa_from=tuple(engine.state.actors))


def _walk_line(ctx, path):
    """Only the traversed part counts if the mover is stopped inside another creature."""
    from .creature_passage import finish
    from .movement_routes import step

    if len(path) > 1:
        step(ctx.engine, ctx.actor, path, ctx.source)
        if ctx.actor.position in path:
            path = path[:path.index(ctx.actor.position) + 1]
            finish(ctx.engine, ctx.actor, path)
    return path


def _rush(ctx: Any, row: dict[str, Any]) -> None:
    """"straight": the user crosses its own line to the aimed square, through creatures, liquids and open air, and stops in the
    last free space of it. What it does to objects comes first; something solid that still stands there ends the way, and
    the "stopped" effects follow. "barrier": what it does to each object or raised wall in its way before going on; each one
    counts against the most targets it may choose. "aim_again" asks for a new endpoint, e.g. a second leg. "beside_ft": the creatures that near the way it went become the targets.
    ``defer_while``: in this state select them along the route before moving, then ``follow`` the route later in the action."""
    from .gate2_runtime_models import Position
    from .objects import technique_used
    from .movement_speeds import can_move
    from .typed_executor import movement_distance_ft, run_effects

    engine, actor, grid = ctx.engine, ctx.actor, ctx.engine.grid
    held = not can_move(engine, actor)
    if held:
        _held_fast(ctx)
    reach = 0 if held else movement_distance_ft(engine, actor, row["distance_ft"], ctx.numbers)
    if row.get("barrier"):
        ctx.damage_cache["_targets_used"] = 0
    technique_used(ctx)
    ctx.damage_cache["_objects_struck"] = True
    here, aim = actor.position, ctx.damage_cache["_checkpoint_aim"]
    if row.get("aim_again"):
        from .zones import _asked_place
        aim = _asked_place(ctx, {"name": ctx.action.display_name, "ask_place": reach, "visible": True, "asks": "choose where your next line ends,"})
        if not aim:
            ctx.targets, ctx.target = [], None
            return
        ctx.typed["_area_aim"] = (aim.x, aim.y)
    ways = [getattr(aim, axis) - getattr(here, axis) for axis in "xyz"]
    steps = max(map(abs, ways))
    if row.get("on_contact") and steps:
        length = reach // grid.square_size_ft
        ways, steps = [round(n * length / steps) for n in ways], length
    path, free, stopped = [here], 1, False
    shape, taken = engine._footprint(actor), engine._occupied_volumes_except(actor.entity_id)
    for number in range(1, steps + 1):
        cell = Position(**{axis: round(getattr(here, axis) + way * number / steps) for axis, way in zip("xyz", ways)})
        if grid.distance_ft(here, cell) > reach:
            break
        if row.get("barrier") and not grid.volume_step_legal(path[-1], cell, footprint=shape):
            _strike_barrier(ctx, cell, row["barrier"])
            grid = engine.grid
        if not grid.volume_step_legal(path[-1], cell, footprint=shape):
            stopped = True
            break
        if row.get("on_contact"):
            from .swimming import in_water
            if cell.z or in_water(engine, actor, cell):
                break
            swept = set(engine._actor_volume(actor, cell))
            for other in ctx.targets:
                if swept.intersection(engine._actor_volume(other)):
                    run_effects(replace(ctx, target=other, targets=[other]), row["on_contact"])
            taken = engine._occupied_volumes_except(actor.entity_id)
            if not grid.volume_legal(cell, footprint=shape, occupied_cells=taken):
                break
        path.append(cell)
        if grid.volume_legal(cell, footprint=shape, occupied_cells=taken):
            free = len(path)
    went = path[:free]
    if row.get('defer_while'):
        from .event_filters import _in_state
        if _in_state(engine, actor, actor, row['defer_while']):
            ctx.damage_cache['planned_route'] = went
            free = 0
    if free > 1:
        went = _walk_line(ctx, went)
    if stopped:
        run_effects(ctx, row.get("stopped") or [])
    if row.get("beside_ft") is not None:
        ctx.typed.pop("_area_recipients_preselected", None)
        ctx.targets = [other for other in sorted(engine.state.actors.values(), key=lambda a: a.entity_id)
                       if other.active and other is not actor
                       and min(engine._distance_actor_to_cell(other, cell) for cell in went) <= row["beside_ft"]]
        if 'planned_route' in ctx.damage_cache:
            ctx.targets.sort(key=lambda other: engine._distance_actor_to_cell(other, here))
        ctx.target = None


def _strike_barrier(ctx: Any, cell: Any, effects: list[dict[str, Any]]) -> None:
    from .effect_cover import WallSection, section_at
    from .objects import blocker_at
    from .typed_executor import run_effects

    wall = blocker_at(ctx.engine, cell)
    if wall is None:
        found = section_at(ctx.engine, cell)
        wall = WallSection(*found) if found else None
    if wall is not None:
        ctx.damage_cache["_object"] = wall
        run_effects(ctx, effects)
        del ctx.damage_cache["_object"]
        ctx.damage_cache["_targets_used"] += 1


def _held_fast(ctx: Any) -> None:
    from .history_feed import note

    note(ctx.engine, ctx.source, ctx.actor, f"{ctx.action.display_name}: {ctx.actor.display_name} cannot move right now and stays put.")


def move_to_aim(ctx: Any, row: dict[str, Any]) -> None:
    from .movement_routes import step

    engine, actor = ctx.engine, ctx.actor
    if row.get("retrace"):  # keep the order actually walked, including turns and repeated squares
        from .event_filters import walked_routes
        ctx.damage_cache["return_path"] = _walk_line(ctx, walked_routes(engine, actor)[0][::-1])
        return
    if row.get("follow"):
        _walk_line(ctx, ctx.damage_cache.pop('planned_route'))
        return
    if row.get("straight"):
        return _rush(ctx, row)
    aim = ctx.damage_cache.get("_checkpoint_aim")
    if aim is not None and aim != actor.position:
        path = _route(engine, actor, aim, int(row.get("distance_ft") or 0))
        if path and path[-1] != actor.position and engine.grid.distance_ft(path[-1], aim) < engine.grid.distance_ft(actor.position, aim):
            step(engine, actor, path, ctx.source)
        elif path is None:
            _held_fast(ctx)
    radius = row.get("radius_ft")
    if radius is None or not actor.active:
        return
    ctx.damage_cache["_checkpoint_aim"] = actor.position
    from .targeting import line_of_effect
    found = [other for other in sorted(engine.state.actors.values(), key=lambda a: a.entity_id)
             if other.active and other.entity_id != actor.entity_id
             and (row.get('chosen_after_arrival') or opposed(other, actor))
             and engine._distance_actor_to_actor(actor, other) <= int(radius)
             and (not row.get('chosen_after_arrival') or line_of_effect(engine, actor, target=other))]
    if row.get('chosen_after_arrival'):
        ctx.typed.pop('_area_recipients_preselected', None)
    ctx.targets = found
    ctx.target = found[0] if len(found) == 1 else None



from typing import Any


def move_without_provoking(ctx: Any, spec: dict[str, Any]) -> None:
    """Walk the printed few feet now, skipping the opportunity attack of the printed creature only.

    ``exempt_from: "nobody"`` is a plain granted walk up to ``distance_ft`` feet (``"speed"``
    for up to the creature's Speed): nobody's opportunity attack is skipped, so the walk
    provokes normally.  ``through_target``: only ways that cross the target's space, as Difficult Terrain, and end beyond it.
    """
    from . import needle

    engine, actor = ctx.engine, ctx.actor
    from .typed_executor import movement_distance_ft

    feet = movement_distance_ft(engine, actor, spec.get("distance_ft"), ctx.numbers)
    intent = ctx.intent or getattr(engine, "_active_intent", None)
    if feet <= 0 or intent is None:
        return
    if spec.get("through_target"):
        from .movement_routes import crossing, routes as ways

        with crossing(engine, actor, ctx.target.entity_id):
            moves = {key: (path, path_cost(engine, actor, path))
                     for key, path in ways(engine, actor, feet, through=(ctx.target.entity_id,), require_through=True).items()}
    else:
        moves = {key: (Route(move.canonical_path, move.metadata.get("movement_mode", "walk")), move.movement_cost_ft)
                 for key, move in candidates(engine, actor, feet, intent, ctx.source).items()}
    if not moves:
        ctx.rider(f"{ctx.action.display_name}: {actor.display_name} has no legal {feet}-foot step, so it does not move.")
        return
    exempt = [] if spec.get("exempt_from") == "nobody" else [row.entity_id for row in (ctx.targets or ([ctx.target] if ctx.target else []))]
    spared = ", ".join(engine.state.actors[key].display_name for key in exempt)
    ordered = sorted(moves, key=lambda key: (moves[key][1], moves[key][0][-1].y, moves[key][0][-1].x))
    picked = needle.ask_movement(engine, intent, needle.checkpoint_id(engine, "quiet_step", ctx.source), actor,
                        needle.CHOICE + "move_without_provoking",
                        {moves[key][0][-1]: moves[key] for key in ordered},
                        option_ids={moves[key][0][-1]: key for key in ordered}, allow_decline=bool(spec.get("optional")), default="decline" if spec.get("optional") else "first",
                        prompt=f"{ctx.action.display_name}: {actor.display_name} may step up to {feet} feet"
                               + (f" without provoking an opportunity attack from {spared}" if spared else "") + ".",
                        target_id=exempt[0] if len(exempt) == 1 else None,
                        name=ctx.action.display_name, feature_id=ctx.source)
    if not picked:
        return
    from .movement_routes import checkpoint_step

    checkpoint_step(engine, actor, moves[picked[0]][0], ctx.source, distance=feet,
                    intent=intent, ignore_oa_from=tuple(exempt))


from dataclasses import replace
from typing import Any


def walk_in_step(ctx: Any, row: dict[str, Any]) -> None:
    """The targets walk the way the user has just walked, square for square and without provoking; the first step that one of them
    can't take stops them all."""
    from .movement_history import _turn_paths

    engine, walkers = ctx.engine, [who for who in ctx.targets if who is not ctx.actor]
    way = next(path for _, path in _turn_paths(engine, ctx.actor))
    for start, end in zip(way, way[1:]):
        dx, dy = end.x - start.x, end.y - start.y
        for who in sorted(walkers, key=lambda who: -(who.position.x * dx + who.position.y * dy)):  # the foremost first
            at = (who.position.x + dx, who.position.y + dy, who.position.z)
            one = next((one for one in engine._movement_candidates(who, movement_grant_ft=10)
                        if (one.destination.x, one.destination.y, one.destination.z) == at and len(one.canonical_path) == 2), None)
            if one is None or not move(engine, who, one, ctx.intent, 10, [], nonprovoking=True):
                return


def compelled_walk(ctx: Any, row: dict[str, Any]) -> None:
    """"It uses its movement to move toward you by the safest available route" (``direction`` "toward" or "away"): the creature
    walks with its own movement, never into a danger it can see, and has no movement left afterwards. ``from`` "area": away from the
    area's middle instead of the user; ``spends`` "reaction": it runs its Speed with its Reaction, and only if it has one;
    ``dazed``: even one that is held or can't act walks, as far as its Speed would carry it otherwise, straight through any danger."""
    from .event_filters import _in_state
    from .gate2_runtime_models import Position
    from .typed_executor import condition_immune

    engine, walker, aim = ctx.engine, ctx.target, ctx.actor.position
    if condition_immune(engine, walker, "compelled_walk", int(ctx.numbers.get("cl") or 1), ctx.actor):
        return
    if row["direction"] == "back":
        from .movement_history import _turn_paths

        # Match a prefix of the reversed route, not a new path to the old origin.
        feet = row["distance_ft"]
        back = [walker.position]
        for _, path in _turn_paths(engine, walker):
            if path[-1] != back[-1]:
                break
            back.extend(reversed(path[:-1]))
        choices = [c for c in engine._movement_candidates(walker, movement_grant_ft=feet)
                   if not c.metadata["hazard_exposure"] and list(c.canonical_path) == back[:len(c.canonical_path)]]
        if choices:
            move(engine, walker, max(choices, key=lambda c: len(c.canonical_path)), ctx.intent, feet, [], nonprovoking=True)
        return
    if row.get("from") == "area" and ctx.typed.get("_area_centre"):
        aim = Position(x=ctx.typed["_area_centre"][0], y=ctx.typed["_area_centre"][1])
    if row.get("spends") == "reaction":
        if not _in_state(engine, ctx.actor, walker, "can_react"):
            return
        from .reaction_spent import take
        take(engine, walker, ctx.source)
        walker.movement_remaining_ft = engine._effective_speed(walker)
    toward, dazed = row["direction"] == "toward", row.get("dazed")
    gap = lambda square: max(5, engine.grid.distance_ft(square, aim)) if toward else -engine.grid.distance_ft(square, aim)  # noqa: E731
    routes = [move for move in engine._movement_candidates(walker, movement_grant_ft=walker.speed_ft if dazed else None)
              if gap(move.destination) < gap(walker.position) and (dazed or not move.metadata["hazard_exposure"])]
    if dazed:
        if routes:
            move(engine, walker, min(routes, key=lambda one: (gap(one.destination), one.movement_cost_ft)), ctx.intent, walker.speed_ft, [], nonprovoking=True)
        return
    if routes:
        best = min(routes, key=lambda move: (gap(move.destination), len(move.metadata["reaction_exposure"]), move.movement_cost_ft))
        engine._resolve_movement(walker, best, ctx.intent or engine._active_intent)
    walker.movement_remaining_ft = 0


def pull_self(ctx: Any, row: dict[str, Any]) -> None:
    from .typed_executor import _push

    subject = ctx.target or (ctx.targets[0] if ctx.targets else None)
    distance = int(row.get("distance_ft") or 0)
    if subject is None or not subject.active or distance <= 0 or not ctx.actor.active:
        return
    from . import needle

    chosen = needle.ask(ctx.engine, ctx.intent,
        needle.checkpoint_id(ctx.engine, 'LODGE_PULL', ctx.source, subject.entity_id), ctx.actor,
        'choice:needle.lodge_pull', ['pull'], labels={'pull': f'Pull yourself {distance} feet'},
        prompt=f'Lodged Axe Pull: {ctx.action.display_name} — pull {ctx.actor.display_name} toward {subject.display_name}?',
        name='Lodged Axe Pull', target_id=subject.entity_id, maximum=1, allow_decline=True)
    if not chosen:
        return
    # _push(ctx, mover, ...) pulls ``mover`` toward ``ctx.actor``: swap the two so the caster is the one that moves.
    _push(replace(ctx, actor=subject), ctx.actor, distance, pull=True)


def declare_hazard_permission(action, info):
    """Explicit printed GM permission opts into the existing GM choice transport."""
    from .typed_executor import _walk_rows
    typed = (action.parameters or {}).get("typed") or {}
    if not any(row.get("unsafe_destination_requires_gm") for row in _walk_rows(typed.get("effects") or [])):
        return None
    return action.model_copy(update={"parameters": {**action.parameters,
        "typed": {**typed, "gm_adjudication": True}}})


def record_policy(engine):
    for event in engine.events:
        if event.event_type == "MATCH_CREATED":
            event.payload["subject_repositioning_policy"] = 1
            return


def enabled(engine):
    """Read the recorded fight policy; never adopt today's default on reload."""
    return any(event.event_type == "MATCH_CREATED" and
               event.payload.get("subject_repositioning_policy") == 1 for event in engine.events)


def physical_routes(engine, subject, cells, feet, occupiable=None):
    """Fewest-square legal routes from subject to each cell, within feet of physical distance.

    Every step validates the full footprint, volumes, roof geometry and observed
    occupancy the same way the forced resolver does, and every square must be one
    the subject can stand on (falling.can_stand unless a predicate is given). Terrain
    multipliers and Speed are ignored, matching forced movement. Routes are keyed by (x, y, z)
    and end at the exact requested cell, including vertical/diagonal steps.
    """
    from collections import deque
    from .falling import can_stand, remains_aloft
    from .gate2_runtime_models import Position
    if occupiable is None:
        aloft = remains_aloft(engine, subject)
        occupiable = lambda cell: can_stand(engine, subject, cell, aloft)
    grid = engine.grid
    budget = max(0, int(feet)) // grid.square_size_ft
    start = subject.position
    occupied = engine._occupied_volumes_except(subject.entity_id)
    footprint = engine._footprint(subject)
    def key(cell):
        return (cell.x, cell.y, cell.z)
    paths = {key(start): (start,)}
    queue = deque([start])
    while queue:
        cell = queue.popleft()
        path = paths[key(cell)]
        if len(path) - 1 >= budget:
            continue
        for dz in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if (dx, dy, dz) == (0, 0, 0):
                        continue
                    nx, ny, nz = cell.x + dx, cell.y + dy, cell.z + dz
                    if nx < 0 or ny < 0 or nz < 0 or (nx, ny, nz) in paths:
                        continue
                    nxt = Position(x=nx, y=ny, z=nz)
                    if not grid.volume_step_legal(cell, nxt, occupied_cells=occupied, footprint=footprint) or not occupiable(nxt):
                        continue
                    paths[key(nxt)] = (*path, nxt)
                    queue.append(nxt)
    routes = {}
    for cell in cells:
        route = paths.get(key(cell))
        if route is not None and cell != start and route[-1] == cell:
            routes[key(cell)] = route
    return routes


def reposition(ctx, row):
    """``toward_link: "10 60 beacon"`` requires a landing closer to another connected area.
    "nearest_center": true lands at the nearest open space to the aim; "beside_center" within 5 feet of a named center.
    ``in_my_zone``: only in one of the controller’s areas of this name.
    ``saved_cell``: land beside the first target ("first") or a spent mark ("destination"), at the user's previous position ("left"), or at the position kept in a named condition.
    ``strand``: the square proposed for an enemy is one where the ground hurts it, else one far from the user's side.
    ``chooser: "target"`` lets the moving creature pick its destination; ``on_arrival`` runs there on reaching it."""
    if row.get("applies_to") in (None, "self") and not row.get("arrival") or not enabled(ctx.engine):
        return None
    teleport = row.get("type") == "teleport" or row.get("mode") == "teleport"
    from .event_filters import _in_state
    from .typed_executor import _declared_subjects, bears_mark, condition_immune, movement_distance_ft, teleport_blocked, teleport_subject
    from .movement_paths import resolve
    from .movement_steps import measured_from
    from .choice_checkpoints import InvalidChoiceOptions
    from . import zones
    from .destination_labels import destination_label, same_square_heights
    from .paid_relocation import destinations, payment_text
    from . import needle

    engine, controller = ctx.engine, ctx.actor
    token = row.get("distance_ft")
    by_cl = next((int(value) for low, high, value in row.get("distance_ft_by_cl") or [] if low <= int(ctx.numbers.get("cl") or 1) <= high), None)
    for subject in _declared_subjects(ctx, row, harmful=False):
        feet = by_cl if by_cl is not None else movement_distance_ft(engine, subject, token, ctx.numbers)
        if not subject.active or feet <= 0:
            continue
        if row.get("carry_first"):
            from .attack_reach import natural_reach_ft
            passenger = engine.state.actors[ctx.damage_cache["_first_target"]]
            passenger_start = passenger.position
            if engine._distance_actor_to_actor(subject, passenger) > natural_reach_ft(engine, subject):
                continue  # A response to the hit moved the quarry out of reach.
        hop = f"subject:{subject.entity_id}:{ctx.source}:{feet}:{'teleport' if teleport else 'move'}"
        if hop in ctx.hop_completed:
            continue
        unwilling = bool(row.get("unwilling", row.get("applies_to") == "target"))
        if teleport and (teleport_blocked(subject, unwilling=unwilling) or unwilling and subject.team_id != controller.team_id
                         and condition_immune(engine, subject, "teleport", int(ctx.numbers.get("cl") or 1))):
            ctx.rider(f"{ctx.action.display_name}: {subject.display_name} cannot teleport while sealed.")
            continue
        # Only the explicit air-displacement row (destination_requires_sight=false) opens
        # altitude landings and physical-square routes. Every other subject row keeps
        # its ground-plane enumeration and terrain-cost routes.
        altitude = row.get("destination_requires_sight", True) is False
        requires_sight = not altitude and (not row.get("arrival") or row.get("visible_only"))
        cells = destinations(engine, subject, feet, where=row.get("where"), viewer=controller, requires_sight=requires_sight,
                             include_altitude=altitude)
        if row.get("toward") in ("target", "first"):
            aim = engine.state.actors[ctx.damage_cache["_first_target"]] if row["toward"] == "first" else ctx.target
            cells = [p for p in cells if engine._distance_actor_to_cell(aim, p) < engine._distance_actor_to_actor(subject, aim)]
        if row.get("in_pending"):
            from .typed_executor import in_area
            start, aim, area = ctx.damage_cache["_remaining"]
            cells = [p for p in cells if in_area(engine, start, aim, p, area)]
        if price := row.get("speed_pool_ft"):
            pool = "jump:" + row["beside_center"]
            spent = controller.turn_flags.get(pool, 0)
            if spent + price > engine._effective_speed(controller):
                continue
        if radius := row.get("across_breach_ft") or row.get("across_target"):
            gap = ctx.target.position if row.get("across_target") else engine._broken_at
            dx, dy = subject.position.x - gap.x, subject.position.y - gap.y
            cells = [p for p in cells if engine.grid.distance_ft(p, gap) <= radius
                     and (p.x - gap.x) * dx + (p.y - gap.y) * dy < 0]
        if row.get("outside_here"):
            from .action_geometry import here
            zone, = here(engine, controller)
            cells = [cell for cell in cells if engine.grid.distance_ft(zone.center, cell) == zones.spec_size_ft(zone.trigger_profile) + 5]
        if area := row.get("in_my_zone"):
            from .action_geometry import here
            fields = here(engine, controller) if area == "here" else zones.owned(engine, controller, area)
            cells = [cell for cell in cells if any(zones._inside(engine, subject, zone, position=cell) for zone in fields)]
            if row.get("on_top"):
                cells = [cell for cell in cells if cell.z * 5 == engine.grid.roof_height_at(cell.x, cell.y)]
        if saved := row.get("saved_cell"):
            if saved == "promoted":
                cells = [p for p in cells if engine.grid.distance_ft(p, ctx.damage_cache["_promoted"]) <= row["within_ft"]]
            elif saved == "first":
                first = engine.state.actors[ctx.damage_cache["_first_target"]]
                cells = [cell for cell in cells if engine.grid.distance_ft(first.position, cell) == 5]
            elif saved in ("destination", "linked"):
                ends = ctx.typed["linked"] if saved == "linked" else [ctx.destination]
                cells = [cell for cell in cells if any(engine.grid.distance_ft(end, cell) == 5 for end in ends)]
            elif saved == "remaining":  # from where the return first passed this passenger
                path = ctx.damage_cache["return_path"]
                start = next((i for i, at in enumerate(path) if engine._distance_actor_to_cell(subject, at) <= 5), len(path))
                cells = [cell for cell in cells if any(engine.grid.distance_ft(cell, at) <= 5 for at in path[start:])]
            elif saved == "left":
                from .movement_history import latest_start
                start = latest_start(engine, controller)
                cells = [cell for cell in cells if cell == start]
            else:
                places = [held.data["position"] for held in subject.conditions.values() if held.condition_id == "condition:typed." + saved]
                cells = [cell for cell in cells if cell.model_dump() in places]
        if nearest := row.get("nearest_center"):
            center = ctx.destination
            if nearest == "outside":
                boundary = next((zone for zone in zones.typed_zones(engine) if zones._inside(engine, subject, zone)), None)
                if not boundary:
                    continue
                center = subject.position
                cells = [cell for cell in cells if not zones._inside(engine, subject, boundary, cell)]
            if cells:
                closest = min(cells, key=lambda cell: engine.grid.distance_ft(center, cell))
                cells = [closest] if not row.get("within_ft") or engine.grid.distance_ft(center, closest) <= ctx.formula(row["within_ft"]) else []
        if row.get("beside_center"):
            ends = zones.owned(engine, controller, row["beside_center"], inside=row.get("inside"), linked_from=subject if row.get("through") else None)
            if row.get("other"):
                ends = [end for end in ends if not zones._inside(engine, subject, end)]
            cells = [cell for cell in cells if any(engine.grid.distance_ft(cell, end.center) <= 5 for end in ends)]
            if row.get("engage"):
                cells = [cell for cell in cells if engine._distance_actor_to_cell(ctx.target, cell) <= row["engage"]]
        if row.get("beside_target"):
            cells = [cell for cell in cells if engine._distance_actor_to_cell(ctx.target, cell) <= 5]
        if row.get("beside_user") or row.get("within_user_ft"):
            radius = row.get("within_user_ft", 5)
            cells = [cell for cell in cells if engine._distance_actor_to_actor(controller, subject.model_copy(update={"position": cell})) <= radius]
        if row.get("toward_link"):
            ends = zones.owned(engine, controller, row["toward_link"], linked_from=subject)
            distance = engine.grid.distance_ft
            cells = [cell for cell in cells if any(distance(cell, end.center) < distance(subject.position, end.center) for end in ends)]
        if row.get("heading"):  # "away"/"toward": it ends farther from / nearer to the user (``anchor`` "chosen": a creature the user points out)
            origin = measured_from(ctx, row).position
            began = engine.grid.distance_ft(origin, subject.position)
            cells = [cell for cell in cells if (engine.grid.distance_ft(origin, cell) - began) * (1 if row["heading"] == "away" else -1) > 0]
        # A physical reposition needs a legal continuous path, unlike a teleport.
        mark = row.get("oa_unless_marked")
        free_walk = row.get("chooser") == "target" and row.get("no_opportunity_attacks")
        paths = {}
        if not teleport and altitude:
            paths = physical_routes(engine, subject, cells, feet)
            cells = [cell for cell in cells if (cell.x, cell.y, cell.z) in paths]
        elif not teleport:
            around, body = engine._occupied_volumes_except(subject.entity_id), engine._footprint(subject)
            def fits(a, b):
                if row.get("continuous") and not any(zones._inside(engine, subject, zone, position=b) for zone in fields):
                    return False
                if row.get("water_only"):
                    from .swimming import in_water
                    if not in_water(engine, subject, b):
                        return False
                return engine.grid.volume_step_legal(a, b, occupied_cells=around, footprint=body)
            if mark or free_walk:
                # Granted walks pay terrain costs, even when they provoke no attacks.
                paths = {(cell.x, cell.y, cell.z): path for cell, (path, _, _) in
                         routes(engine, subject, feet, mode="walk", edge_allowed=fits).items()}
            elif feet == engine.grid.square_size_ft:
                paths = {(cell.x, cell.y, cell.z): (subject.position, cell) for cell in cells if fits(subject.position, cell)}
            elif subject.position.z == 0:
                paths = {(cell.x, cell.y, cell.z): route for cell, (route, _) in engine.grid.reachable(subject.position, movement_ft=feet,
                         occupied_cells=engine._occupied_cells_except(subject.entity_id), footprint=body, edge_allowed=fits).items()}
            cells = [cell for cell in cells if (cell.x, cell.y, cell.z) in paths]
        # The settled save, not an unrelated latest journal roll, owns the
        # printed failure-margin exception. Absent metadata remains safe-only.
        margin = (int(ctx.save_dc) - int(ctx.save_result.total)
                  if ctx.failed_save and ctx.save_dc is not None and ctx.save_result is not None else 0)
        unsafe_at = row.get("unsafe_on_failure_margin")
        allow_hazard = type(unsafe_at) is int and unsafe_at > 0 and margin >= unsafe_at
        if row.get("destination_must_be_safe"):
            hazard = zones.hazard_test(engine, subject, movement_mode="teleport", immediate_only=True)
            unsafe = [cell for cell in cells if set(engine._actor_cells(subject, cell)) & engine.grid.qi_hazard
                      or (hazard and hazard(cell))]
            permitted = unsafe if allow_hazard else []
            if permitted and row.get("unsafe_destination_requires_gm"):
                # This is the printed GM's choice of permitted terrain, not a
                # confirmation of the player's move. The owner still chooses
                # the destination below, including every legal safe square.
                ids = [needle.cell_id(cell) for cell in permitted]
                allowed = []
                # ExtensionChoice permits at most 64 selections per answer.
                # Visit every batch: this is not a cap on legal destinations.
                for offset in range(0, len(ids), 64):
                    batch = ids[offset:offset + 64]
                    allowed.extend(needle.ask(engine, ctx.intent,
                        needle.checkpoint_id(engine, "hazard_permission", hop, str(offset)),
                        controller, "choice:needle.hazard_permission", batch,
                        labels={needle.cell_id(cell): f"Permit the immediate hazard at {cell.x},{cell.y}" for cell in permitted
                                if needle.cell_id(cell) in batch},
                        maximum=len(batch), allow_decline=True, automatic=False,
                        default="decline", gm_adjudication=True,
                        name=str(ctx.action.display_name), target_id=subject.entity_id,
                        prompt=f"{ctx.action.display_name}: as GM, choose any hazardous squares in this group into which "
                               f"{subject.display_name} may be teleported after failing its save by {margin}. "
                               f"All {len(ids)} hazardous squares are offered in groups of up to 64; "
                               f"{controller.display_name} then chooses the landing square, or leaves the creature in place. "
                               "This permission costs no extra action or resource."))
                permitted = [cell for cell in permitted if needle.cell_id(cell) in allowed]
            cells = [cell for cell in cells if cell not in unsafe or cell in permitted]
        if not cells:
            ctx.rider(f"{ctx.action.display_name}: no legal visible square is available for {subject.display_name}.")
            continue
        # Harmful displacement separates the hostile from its allies; a friendly
        # subject retreats from enemies. Legal cells and deterministic ties only.
        from .target_knowledge import can_see
        peers = [other for other in engine.state.actors.values() if other.active
                 and other.entity_id != subject.entity_id and opposed(other, controller)]
        peers = [other for other in peers if can_see(engine, controller, other)]
        prey = [aim] if row.get("to_strike") and row.get("toward") in ("target", "first") else [other for other in peers if row.get("to_strike") and (row["to_strike"] is True or _in_state(engine, controller, other, row["to_strike"]))]
        def score(cell):
            return min((engine.grid.distance_ft(cell, other.position) for other in peers),
                       default=engine.grid.distance_ft(cell, controller.position))
        # "move and make one attack" (``to_strike``: true, or the state of the one it is to strike): the square nearest to its prey comes first.
        near = (lambda cell: min(engine.grid.distance_ft(cell, other.position) for other in prey)) if prey else (lambda cell: -score(cell))
        automatic = None
        if row.get("through") and row.get("chooser") == "target":
            # A gate is a shortcut only if it advances the walk already chosen.
            goal = ctx.intent.destination if ctx.intent and ctx.intent.actor_id == subject.entity_id else None
            near = lambda cell: engine.grid.distance_ft(cell, goal) if goal else 0
            automatic = [needle.cell_id(cell) for cell in cells if near(cell) < near(subject.position)]
        if row.get("strand") and opposed(subject, controller):  # an enemy is set down where the ground hurts it, else far from whoever it could strike
            hurts, ours = zones.hazard_test(engine, subject, movement_mode="teleport") or (lambda cell: False), [
                other for other in engine.state.actors.values() if other.active and not opposed(other, controller)]
            near = lambda cell: (not hurts(cell), -min(engine.grid.distance_ft(cell, other.position) for other in ours))
        order = sorted(cells, key=lambda cell: (near(cell), cell.y, cell.x, cell.z))
        verb = "teleport" if teleport else "move"
        heights = same_square_heights(order)
        try:
            chosen = needle.ask(engine, ctx.intent,
                needle.checkpoint_id(engine, "subject_destination", hop),
                subject if row.get("chooser") == "target" else controller, "choice:needle.subject_destination", [needle.cell_id(cell) for cell in order],
                labels={needle.cell_id(cell): destination_label(f"{verb.title()} {subject.display_name} to {cell.x},{cell.y}", cell,
                                                                levels=heights[(cell.x, cell.y)]) for cell in order},
                preferred=[needle.cell_id(order[0])], allow_decline=True, automatic_options=automatic,
                name=str(ctx.action.display_name), target_id=subject.entity_id,
                prompt_context={"affected_id": subject.entity_id, "action_name": str(ctx.action.display_name)},
                prompt=f"{ctx.action.display_name}: choose an unoccupied square "
                       + (f"{controller.display_name} can see " if requires_sight else "") + f"within {feet} feet of "
                       f"{subject.display_name}'s starting square. {verb.title()} {subject.display_name} there without spending movement"
                       + (" or provoking Opportunity Attacks" if teleport or row.get("no_opportunity_attacks") else "")
                       + f", or leave them in place; {payment_text(ctx)}.")
        except (InvalidChoiceOptions, needle.InvalidCellOption) as exc:
            # Only typed answer rejections are controller errors; unrelated
            # ValueErrors retain their original identity and error policy.
            # An invalid controller destination aborts the whole transaction,
            # including any already-previewed reaction payment.
            from .control_flow import CheckpointError
            raise CheckpointError('Choose a legal destination from the listed squares.') from exc
        if not chosen:
            ctx.hop_completed.add(hop)
            continue
        destination = needle.position_of(chosen[0])
        if destination not in cells:
            continue
        if teleport:
            if travel := row.get("arrival"):
                from .routes import arrive
                destination = arrive(ctx, subject, destination, cells, travel)
                if destination is None:
                    ctx.hop_completed.add(hop)
                    continue
            forced = row.get("forced") if isinstance(row.get("forced"), bool) else None
            teleport_subject(ctx, subject, destination,
                             unwilling=unwilling, forced=forced)
            if row.get("through") is True and subject.position == destination:
                from .effect_cover import hit_points_left
                end = min(ends, key=lambda zone: engine.grid.distance_ft(destination, zone.center))
                zones.remove(engine, end, "SPENT")
                engine._heal(subject, hit_points_left(end, end.center), ctx.source, controller.entity_id, notify_healed=True)
        else:
            # "without Opportunity Attacks from marked foes": it walks by itself, and only those foes let it go
            walks = {"kind": "granted", "provokes": True, "ignore_oa_from": tuple(
                other.entity_id for other in engine.state.actors.values() if bears_mark(other, controller.entity_id, mark))} if mark else {"kind": "forced"}
            if free_walk:
                walks = {"kind": "granted", "provokes": False}
            path = paths[(destination.x, destination.y, destination.z)]
            resolve(engine, subject, path, ctx.source, **walks, feet=feet, intent=ctx.intent, source_actor_id=controller.entity_id, ctx=ctx)
            if row.get("carry_first") and passenger.position == passenger_start and subject.position in path:
                from .space import ray
                steps = path.index(subject.position)
                if steps:
                    # With long reach the first vacated square can be more than one step away.
                    lead = [Position(x=x, y=y, z=z) for x, y, z in ray(passenger_start, path[0])]
                    trail = (lead + list(path[1:steps]))[:steps + 1]
                    resolve(engine, passenger, trail, ctx.source, kind="forced", intent=ctx.intent,
                            source_actor_id=subject.entity_id, ctx=ctx)
        ctx.hop_completed.add(hop)
        if "arrivals" in ctx.damage_cache and subject.position == destination:
            ctx.damage_cache["arrivals"].add(subject.entity_id)
        if price and subject.position == destination:
            controller.turn_flags[pool] = spent + price
        if row.get("on_arrival") and subject.position == destination:
            from .typed_executor import run_effects
            run_effects(ctx, row["on_arrival"])
    return True


from typing import Any

from .typed_executor import effect_rows


def consumed(ctx: Any, name: str, subject: Any) -> None:
    if name.lower() == "bite":
        ctx.damage_cache['_rider_bite_consumed'] = subject.entity_id


def ends_no_farther(engine: Any, actor: Any, candidate: Any, toward_id: str, *, closer: bool = False) -> bool:
    """Shared "toward it" test for granted steps: whether a destination keeps this creature no farther from ``toward_id``
    than its own square is (``closer`` requires a strict decrease), so "toward it" may not be spent walking away. Consumers: this module's ``toward_id`` rows
    (Unyielding Advance) and daemonic_riders' Consume Fear approach.  A creature that is already adjacent can be followed (there is no closer square than its own),
    which is the ordinary reading of "move 5 feet toward the creature that entered your reach"."""
    toward = engine.state.actors.get(str(toward_id))
    if toward is None:
        return True  # the creature it stepped toward is gone: ordinary movement
    before = engine.grid.distance_ft(actor.position, toward.position)
    after = engine.grid.distance_ft(candidate.destination, toward.position)
    return after < before if closer else after <= before


def step_choices(ctx, mover, option, **fields):
    """Turn a move and its destination into a single choice beside other effects."""
    step, *rest = option["effects"]
    paths = {}
    _rider_step(replace(ctx, actor=mover), {**step, "offer": paths})
    choices = []
    for key, (label, cell) in paths.items():
        move = {**option, **fields, "walk": True, "cell": cell, "label": option["label"] + " · " + label,
                "effects": [{**step, "destination_key": key, "carry": fields.get("carry")}, *rest]}
        choices.append(move)
        for extra in option.get("also", []):
            choices.append({**move, **extra, "label": move["label"] + " · " + extra["label"],
                            "effects": move["effects"] + extra["effects"]})
    return choices


def _rider_step(ctx: Any, row: dict[str, Any]) -> None:
    """A distance may include a stored amount (held_in_<state>), spent by the following effects."""
    engine, actor = ctx.engine, ctx.actor
    if row.get('after_attack'):
        ctx.damage_cache.setdefault('_rider_pending_steps', []).append((ctx.target.entity_id if ctx.target else None, row))
        return
    if not actor.active:
        return
    intent = ctx.intent or moving_intent(engine, actor, ctx.source)
    cl = int(ctx.numbers.get('cl') or 1)
    from .typed_executor import movement_distance_ft

    printed = row.get('distance_ft')
    feet = next((int(value) for low, high, value in row.get('distance_by_cl') or [] if low <= cl <= high),
                ctx.formula(printed) if isinstance(printed, str) and "held_in_" in printed else movement_distance_ft(engine, actor, printed, ctx.numbers))
    if row.get('after_bite_ft') and ctx.target is not None and ctx.damage_cache.get('_rider_bite_consumed') == ctx.target.entity_id:
        feet = int(row['after_bite_ft'])
    if not isinstance(printed, str) and row.get('mode') != 'fly' and not row.get('now'):  # extra movement cannot override effective Speed; "2*speed" already counts it
        feet = min(max(0, feet), engine._effective_speed(actor))
    if feet < engine.grid.square_size_ft:
        return
    if row.get('carry_held'):
        feet *= engine._drag_multiplier(actor)
    if row.get('straight_up'):
        _vault(ctx, row, intent, feet)
        return
    # A step too short to drag anyone (each foot would cost 1 extra) is taken alone: a grappler may let go at any time
    # (2024): it is not dragged, and a hold the step leaves out of reach ends (moved_out_of_reach).
    held = engine._dragged_by(actor)
    if held and feet < engine._drag_multiplier(actor) * engine.grid.square_size_ft:
        actor.turn_flags['steps_alone'] = True
        try:
            names = " and ".join(other.display_name for other, _ in held)
            _take_step(ctx, row, intent, feet, f" The step is too short to drag {names}: leaving reach lets go.")
        finally:
            del actor.turn_flags['steps_alone']
        return
    from .event_filters import _in_state
    from .typed_executor import block_temp_hp
    from .movement_paths import to_nearest_space
    from .save_context import pick

    def opened(key):
        return row.get(key) and _in_state(engine, actor, ctx.target, "stage " + row[key])

    start = actor.position
    passenger = ctx.target if row.get("carry_target") else None
    if row.get("carry") or opened("escort_stage"):
        passenger = _passenger(engine, actor, row.get("carry") or row["carry_name"], intent)
    cross = row.get("through_enemies") or opened("cross_stage")
    if cross:
        actor.turn_flags["through_enemies"] = True
    if row.get("climb"):
        actor.turn_flags["climbing_step"] = engine._effective_speed(actor)
    try:
        if row.get("exchange"):
            from .effect_kinds import swap_places
            from .save_context import pick_creature
            other = pick_creature(ctx, "exchange", feet, cells=_routes(engine, actor, feet, exchange=True))
            if other and pick(engine, other, "trade", ctx.action.display_name, ["Trade places"], subject=actor,
                              prompt=f"{ctx.action.display_name}: trade places with {actor.display_name}? Decline to stay here."):
                return swap_places(replace(ctx, target=other, targets=[other]), {"applies_to": "target"})
        _take_step(ctx, row, intent, feet)
    finally:
        if cross:
            actor.turn_flags.pop("through_enemies", None)
        if row.get("climb"):
            actor.turn_flags.pop("climbing_step")
    if "offer" in row:
        return
    if row.get("climb") and actor.climbing:
        actor.turn_flags["_round_climbing_grant"] = True
    if passenger and start != actor.position:
        to_nearest_space(engine, passenger, ctx.source, by=actor, near=actor.position)
    if row.get("on_landing"):
        from .typed_executor import run_effects
        run_effects(ctx, row["on_landing"])
    if row.get("adjacent_buffer") and engine._distance_actor_to_actor(actor, ctx.target) <= 5:
        doubled = _in_state(engine, actor, ctx.target, "stage " + row["adjacent_buffer"])
        block_temp_hp(ctx, {"applies_to": "self", "formula": "2*pb" if doubled else "pb", "duration": "until_start_of_your_next_turn"})


def _vault(ctx: Any, row: dict[str, Any], intent: Any, feet: int) -> None:
    """A leap straight up ("straight_up"): onto a place to stand one square over and up to ``feet`` higher."""
    from . import needle
    from .falling import can_stand

    engine, actor = ctx.engine, ctx.actor
    here, footprint, occupied = actor.position, engine._footprint(actor), engine._occupied_volumes_except(actor.entity_id)
    spots = [at for up in range(1, feet // engine.grid.square_size_ft + 1) for dx in (-1, 0, 1) for dy in (-1, 0, 1)
             if engine.grid.volume_legal(at := here.model_copy(update={'x': here.x + dx, 'y': here.y + dy, 'z': here.z + up}),
                                         footprint=footprint, occupied_cells=occupied) and can_stand(engine, actor, at)]
    if not spots:
        return
    stay = needle.cell_id(here)
    options = {needle.cell_id(at): at for at in spots}
    labels = {stay: 'Stay where you are', **{key: f'Up to {at.x},{at.y} at {at.z * 5} feet altitude' for key, at in options.items()}}
    name = row.get('label') or ctx.action.display_name
    chosen = needle.ask(engine, intent, needle.checkpoint_id(engine, 'RIDER_STEP', ctx.source), actor,
        'choice:needle.rider_step', list(labels), labels=labels, preferred=[stay], allow_decline=True,
        prompt=f'{name}: {actor.display_name} may vault up to {feet} feet straight up. No movement is spent and no Opportunity Attack is provoked.',
        name=name, positions=options)
    if chosen and chosen[0] in options:
        actor.position = options[chosen[0]]
        engine._append_event('MOVEMENT_COMMITTED', ctx.source, actor_id=actor.entity_id,
                             payload={'destination': actor.position.model_dump(mode='json'), 'cost_ft': 0,
                                      'path': [here.model_dump(mode='json'), actor.position.model_dump(mode='json')]})


def sweep_between(ctx, row):
    """The lines between two linked movers, advancing one square per route at a time; the shorter waits at its end."""
    from .action_geometry import marked_partner
    from .movement_history import willing_route
    from .relation_models import opposed
    from .typed_executor import bears_mark, run_effects

    engine, owner, first = ctx.engine, ctx.actor, ctx.target
    partner = marked_partner(engine, owner.entity_id, row['mark'], first)
    route = next(willing_route(e.payload) for e in reversed(engine.events) if e.event_type == 'MOVEMENT_COMMITTED' and e.actor_id == first.entity_id)
    before = len(engine.events)
    run_effects(ctx.on_hit_context(partner), row['alongside'])
    other = next((willing_route(e.payload) for e in engine.events[before:] if e.event_type == 'MOVEMENT_COMMITTED' and e.actor_id == partner.entity_id), [partner.position])
    for step in range(1, max(len(route), len(other))):
        a, b = route[min(step, len(route)-1)], other[min(step, len(other)-1)]
        cells = set(engine.grid.ray_cells(a, b))
        for foe in list(engine.state.actors.values()):
            if foe.active and opposed(foe, owner) and (foe.position.x, foe.position.y) in cells and not bears_mark(foe, owner.entity_id, row['crossed']):
                run_effects(ctx.on_hit_context(foe), row['effects'])


def converge(ctx, row):
    """Chosen friends close on a target, then follow in order if they moved it."""
    from .extra_targets import _pick
    from .typed_executor import run_effects
    movers = _pick(ctx, row["participants"])
    foe, place = ctx.target, ctx.target.position
    step_row = {"type": "rider_step", "applies_to": "self", "mode": "move", "distance_ft": row["distance_ft"],
                "no_oa": True, "now": True}
    for ally in movers:
        if ctx.engine._distance_actor_to_actor(ally, foe) > 5:
            run_effects(replace(ctx, actor=ally), [{**step_row, "beside_target": True}])
    close = [ally for ally in movers if ctx.engine._distance_actor_to_actor(ally, foe) <= 5]
    if not close:
        return
    modes = {foe.entity_id: "DISADVANTAGE"} if len(close) > 1 else {}
    run_effects(replace(ctx, actor=close[0], typed={**ctx.typed, "reaction_save_modes": modes}), row["effects"])
    if foe.position != place and row.get("follow"):
        for ally in [close[0], *(a for a in movers if a is not close[0])]:
            start = ally.position
            run_effects(replace(ctx, actor=ally), [{**step_row, "exact_cell": place}])
            if ally.position != place:
                break
            place = start


def _passenger(engine, mover, name, intent):
    from .save_context import pick
    allies = {a.entity_id: a.display_name for a in engine.state.actors.values() if a.active and a is not mover
              and a.team_id == mover.team_id and engine._distance_actor_to_actor(a, mover) <= 5}
    if allies and (chosen := pick(engine, mover, "carry", name, list(allies), subject=mover, labels=allies, intent=intent)):
        return engine.state.actors[chosen[0]]


def split_step(ctx, row):
    """Spend one step around a benefit or through a portal. An adjacent passenger follows both legs."""
    from . import zones
    from .movement_paths import to_nearest_space
    from .typed_executor import default_subjects, run_effects

    engine = ctx.engine
    for mover in default_subjects(ctx, row):
        feet = row['distance_ft']
        step_ctx = replace(ctx, actor=mover, target=mover, targets=[mover])
        intent = ctx.intent or moving_intent(engine, mover, ctx.source)
        passenger = _passenger(engine, mover, "Carry an ally", intent) if row.get("carry") else None
        for leg in range(2):
            start = mover.position
            mark = len(engine.events)
            _take_step(step_ctx, {**row, 'no_oa': True}, intent, feet)
            path = next((e.payload for e in engine.events[mark:] if e.actor_id == mover.entity_id
                         and e.event_type == 'MOVEMENT_COMMITTED' and 'granted_cost_ft' in e.payload), {})
            if passenger and mover.position != start:
                to_nearest_space(engine, passenger, ctx.source, by=mover, near=mover.position)
            if leg:
                break
            if gate := row.get('through'):
                gates = {z.source_definition_id for z in zones.owned(engine, ctx.actor, gate)}
                boarding = {p for z in zones.owned(engine, ctx.actor, row['inside']) for p in z.affected_cells}
                if not any(e.event_type == 'MOVEMENT_COMMITTED' and e.actor_id == mover.entity_id
                           and e.source_definition_id in gates and e.payload.get('teleport')
                           and Position.model_validate(e.payload['path'][0]) in boarding for e in engine.events[mark:]):
                    break
            run_effects(ctx, row['between'])
            feet -= path.get('granted_cost_ft', 0)
            if feet < engine.grid.square_size_ft or not mover.active:
                break


def set_down(ctx, row):
    """After a step's along_path effects, drop a passenger on the remaining route or nearest the mover."""
    from .movement_paths import to_nearest_space
    from .terrain_materials import placement_legal
    from . import needle

    engine, actor, passenger = ctx.engine, ctx.actor, ctx.target
    near = actor.position
    if row.get('on_route'):
        cells = {needle.cell_id(c): c for c in ctx.damage_cache['_route'] if placement_legal(engine, passenger, c)}
        if not cells:
            return
        chosen = needle.ask(engine, ctx.intent, needle.checkpoint_id(engine, 'drop', ctx.source, passenger.entity_id),
                            actor, 'choice:needle.subject_destination', list(cells), preferred=[next(reversed(cells))],
                            labels={k: f'Drop {passenger.display_name} at {c.x},{c.y},{c.z}' for k, c in cells.items()},
                            allow_decline=True, name=ctx.action.display_name, target_id=passenger.entity_id,
                            prompt=f'Where along the route do you set down {passenger.display_name}?')
        if not chosen:
            return
        near = cells[chosen[0]]
    to_nearest_space(engine, passenger, ctx.source, by=actor, near=near)


def _take_step(ctx: Any, row: dict[str, Any], intent: Any, feet: int, note: str = '') -> None:
    """Move to the chosen square. along_path runs ally or hostile effects once each, in encounter order."""
    from .action_legality import vetoed
    from . import falling, flight, needle

    engine, actor = ctx.engine, ctx.actor
    smooth = actor.turn_flags.get('ignore_difficult_ft')
    if row.get('ignore_difficult_terrain'):
        actor.turn_flags['ignore_difficult_ft'] = feet
    aloft = row.get('mode') == 'fly'  # through open air on the grant's own power: it lands on something, unless it can fly
    routes = candidates(engine, actor, feet, intent, ctx.source, native_modes=True, mode='impulse' if aloft else None,
                        straight=row.get("straight"), obstacle=row.get("obstacle"))
    if aloft and not flight.profile(engine, actor).speed_ft:
        routes = {key: c for key, c in routes.items() if falling.supported(engine, actor, c.destination)}
    options = {key.replace('step:', 'cell:', 1): c for key, c in routes.items()
               if c.destination != actor.position and not vetoed(engine, actor, c, None)}
    if row.get('where'):
        from .paid_relocation import landing_cells
        cells = landing_cells(engine, actor, ctx.action, row['where'])
        options = {key: c for key, c in options.items() if (c.destination.x, c.destination.y, c.destination.z) in cells}
    if row.get('straight'):
        from .motion import _straight_run
        options = {key: c for key, c in options.items() if _straight_run(c.canonical_path, engine.grid.square_size_ft, 5)}
    if row.get("away_id"):
        origin = engine.state.actors[row["away_id"]]
        options = {k: c for k, c in options.items() if engine._distance_actor_to_cell(origin, c.destination) >
                   engine._distance_actor_to_actor(origin, actor)}
    if row.get("exact_distance"):
        options = {k: c for k, c in options.items() if engine.grid.distance_ft(actor.position, c.destination) == feet}
    if row.get("obstacle"):
        from .phasing import solid
        options = {k: c for k, c in options.items()
                   if sum(solid(engine, actor, p) for p in c.canonical_path) == 1}
    if row.get('beside_area'):  # it ends next to the area this activation laid
        from .typed_executor import area_cells
        cells = area_cells(engine, actor.position, ctx.damage_cache['_checkpoint_aim'], ctx.typed['area'])
        options = {key: c for key, c in options.items()
                   if min(engine.grid.distance_ft(c.destination, cell) for cell in cells) == engine.grid.square_size_ft}
    toward_id = str(row.get('toward_id') or (ctx.target.entity_id if row.get('toward') == 'target' and ctx.target else ''))
    if row.get("toward") == "first":
        toward_id = ctx.damage_cache["_first_target"]
    if row.get("toward") == "source_or_ally":
        people = {ctx.typed.get("triggering_source_id"), ctx.typed.get("protects"), ctx.target and ctx.target.entity_id} - {None, actor.entity_id}
        options = {key: candidate for key, candidate in options.items()
                   if any(ends_no_farther(engine, actor, candidate, who, closer=True) for who in people)}
    if toward_id and options:
        options = {key: candidate for key, candidate in options.items() if ends_no_farther(engine, actor, candidate, toward_id, closer=row.get("closer"))}
    if row.get('toward_mark'):  # nearer to a creature or place that bears the user's mark
        from .action_geometry import mark_cells

        cells = mark_cells(engine, actor, row['toward_mark'])
        options = {key: candidate for key, candidate in options.items()
                   if any(engine.grid.distance_ft(candidate.destination, cell) < engine.grid.distance_ft(actor.position, cell) for cell in cells)}
    if row.get("exact_cell"):
        options = {key: c for key, c in options.items() if c.destination == row["exact_cell"]}
    if row.get('inside_area'):
        from .typed_executor import in_area
        source = engine.state.actors[ctx.action.owner_id]
        options = {key: c for key, c in options.items()
                   if in_area(engine, source.position, ctx.intent.destination, c.destination, ctx.typed['area'])}
    if row.get('beside_target') and ctx.target is not None:
        from .attack_reach import melee_reach
        reach = melee_reach(engine, actor) if row['beside_target'] == 'melee' else engine.grid.square_size_ft
        options = {key: candidate for key, candidate in options.items()
                   if engine._distance_actor_to_actor(actor, ctx.target, actor_position=candidate.destination) <= reach}
    if row.get('way') and ctx.target is not None:  # approached, orbited or departed: this step goes that way around the target
        from .movement_history import goes
        options = {key: candidate for key, candidate in options.items()
                   if goes(engine, row['way'], actor.position, candidate.destination, ctx.target.position)}
    if row.get('direct'):
        origin, anchor = actor.position, ctx.target.position
        if row['way'] == 'departed':
            scale = feet // engine.grid.square_size_ft
            anchor = origin.model_copy(update={'x': origin.x + scale * (origin.x - anchor.x),
                                               'y': origin.y + scale * (origin.y - anchor.y)})
        ray = engine.grid.ray_cells(origin, anchor)
        options = {key: c for key, c in options.items()
                   if tuple((p.x, p.y) for p in c.canonical_path) == tuple(ray[:len(c.canonical_path)])}
    if not options:
        return
    stay = needle.cell_id(actor.position)
    labels = {stay: f'Stay where you are at {actor.position.z * 5} feet altitude; no movement'}
    for key, candidate in options.items():
        position = candidate.destination
        mode = 'Leap' if aloft else str(candidate.metadata.get('movement_mode') or 'walk').capitalize()
        labels[key] = (f'{mode} to {position.x},{position.y} at {position.z * 5} feet altitude '
                       f'({candidate.movement_cost_ft} feet of movement)')
    # What set the step off, in rules words: a Reaction names the action that triggered it instead of
    # repeating its own name, so the prompt names the ability, the triggering action and the creature.
    # combat/reaction_trigger supplies the action actually in flight (and who used it) -- the accepted
    # candidate, else an attack inside the resolution being answered right now, never an earlier turn's;
    # the row's own phrase is kept and the action is added beside it, so a row that names the printed
    # reaction still says so. On the user's own turn no other creature's action is in flight, so the step
    # keeps its own name exactly as before.
    from . import reaction_trigger

    trigger = reaction_trigger.described(ctx, str(row.get('trigger') or ''),
                                       label=str(row.get('label') or ctx.action.display_name)) or ctx.action.display_name
    # A step is exempt from the triggering creature's Opportunity Attack unless the row says otherwise,
    # so ``no_oa_from_target`` only says so out loud; ``no_oa`` exempts everyone and is unchanged.
    exempt = (' No opportunity attacks are provoked.' if row.get('no_oa')
              else (f" {ctx.target.display_name} cannot make an Opportunity Attack against you because of this step."
                    if row.get('no_oa_from_target') and ctx.target else ''))
    excluded = (ctx.target.entity_id,) if ctx.target else ()
    if row.get("oa_disadvantage"):
        excluded = ()
        exempt = " Opportunity Attacks against you have Disadvantage during this move."
    if row.get("only_oa_target"):
        excluded = tuple(k for k in engine.state.actors if k != ctx.target.entity_id)
    if row.get("no_oa_from_first"):
        excluded = (ctx.damage_cache["_first_target"],)
    if isinstance(group := row.get('no_oa_from_target'), str):
        from .event_filters import _in_state
        excluded += tuple(w.entity_id for w in engine.state.actors.values() if w is not ctx.target and _in_state(engine, actor, w, group))
        exempt = f" Creatures you {group} cannot make Opportunity Attacks against you during this step."
    # Nobody asked: it stays, unless the walk leads through foes (a technique that lets it pass creatures).
    foes = {other.position for other in engine.state.actors.values() if other.active and other.current_hp > 0 and opposed(other, actor)}
    best = max(options, key=lambda key: (len(foes.intersection(options[key].canonical_path)), -options[key].movement_cost_ft))
    preferred = best if foes.intersection(options[best].canonical_path) else stay
    if row.get('now') and (row.get('way') or row.get('closer') or row.get('where') or row.get('beside_target') or row.get('carry_held') or row.get('exact_cell') or row.get('this_save') or row.get('carry_target') or row.get('prefer_distance')):
        if toward_id:
            goal = engine.state.actors[toward_id].position
            preferred = min(options, key=lambda key: (engine.grid.distance_ft(goal, options[key].destination), options[key].movement_cost_ft))
        else:
            preferred = max(options, key=lambda key: engine.grid.distance_ft(actor.position, options[key].destination))
    if row.get("prefer_enemy") and foes:
        spots = {stay: actor.position, **{key: c.destination for key, c in options.items()}}  # beside one already: it stays
        preferred = min(spots, key=lambda k: min(engine.grid.distance_ft(spots[k], f) for f in foes))
    if row.get("obstacle") or row.get("exact_distance"):
        preferred = best
    if 'offer' in row:
        row['offer'].update({key: (labels[key], candidate.destination.model_dump()) for key, candidate in options.items()})
        return
    chosen = [row['destination_key']] if row.get('destination_key') else needle.ask(engine, intent, needle.checkpoint_id(engine, 'RIDER_STEP', ctx.source), actor,
        'choice:needle.rider_step', list(labels), labels=labels, preferred=[preferred], allow_decline=True,
        prompt=f"{row.get('label') or ctx.action.display_name}: after {trigger}"
               f" against {ctx.target.display_name if ctx.target else actor.display_name},"
               f" {actor.display_name} may move up to {feet} feet ({feet // 5} square{'' if feet // 5 == 1 else 's'})"
               + (f" toward {engine.state.actors[toward_id].display_name}"
                  if toward_id and toward_id in engine.state.actors else "")
               + ". No extra action, resource or ordinary movement is spent."
               + exempt + note,
        name=row.get('label') or ctx.action.display_name,
        target_id=ctx.target.entity_id if ctx.target else actor.entity_id,
        positions={key: c.destination for key, c in options.items() if key.startswith('route:')})
    if chosen and chosen[0] in options:
        ignored = tuple(engine.state.actors) if row.get('no_oa') else excluded
        route = options[chosen[0]]
        if row.get("oa_disadvantage"):
            actor.turn_flags["step_disadvantage"] = ctx.source
        try:
            engine._resolve_movement(actor, route, intent, granted_ft=feet, ignore_oa_from=ignored)
        finally:
            if row.get("oa_disadvantage"):
                del actor.turn_flags["step_disadvantage"]
        if row.get("on_arrival") and actor.position == route.destination:
            from .typed_executor import run_effects
            run_effects(ctx, row["on_arrival"])
        if row.get("obstacle") and actor.position in route.canonical_path:
            from . import phasing
            from .typed_executor import run_effects
            path = route.canonical_path[:route.canonical_path.index(actor.position)+1]
            for i, cell in enumerate(path[:-1]):
                if phasing.solid(engine, actor, cell):
                    if row.get("follow_through"):
                        phasing.follow(ctx, path[i-1], cell, row["follow_through"])
                    if row.get("return_through_ft"):
                        phasing.return_through(ctx, row, path)
                    run_effects(ctx, row.get("on_exit", []))
                    break
        if row.get('keep_passed') and actor.position in route.canonical_path[1:]:
            from .typed_reactions import physical_melee_reach
            path = route.canonical_path[:route.canonical_path.index(actor.position)+1]
            reach = physical_melee_reach(engine, actor) or 5
            ctx.damage_cache['_passed'] = {a.entity_id for a in engine.state.actors.values()
                                           if any(engine._distance_actor_to_cell(a, p) <= reach for p in path)}
        if row.get("along_path") or row.get("record_crossings"):
            path = route.canonical_path
            if actor.position in path:
                along_route(ctx, row, path[:path.index(actor.position)+1])
        from .typed_reactions import on_event
        on_event(engine, {"kind": "shifted", "actor": actor, "subject": actor, "source_id": ctx.source})
    if row.get('ignore_difficult_terrain'):
        actor.turn_flags['ignore_difficult_ft'] = smooth or 0


def after_riders(ctx: Any) -> None:
    from dataclasses import replace

    for target_id, row in ctx.damage_cache.pop('_rider_pending_steps', []):
        target = ctx.engine.state.actors.get(target_id)
        step(replace(ctx, targets=[target] if target else [], target=target), {**row, 'after_attack': False})
    ctx.damage_cache.pop('_rider_bite_consumed', None)


def step_after_a_finishing_hit(ctx: Any, target: Any, kind: str) -> None:
    # The core omits the target's on-hit effects once it is defeated. Splitting
    # Step is the attacker's benefit and still applies to that successful hit.
    if target.active:
        return
    for row in effect_rows(ctx.typed.get('effects') or []):
        if row.get('type') == 'rider_step' and row.get('after_attack'):
            ctx.damage_cache.setdefault('_rider_pending_steps', []).append((target.entity_id, row))


# --- Shared immediate granted movement ---

def choices(engine: Any, actor: Any, feet: int) -> list[Any]:
    """Native legal paths using only the caller's printed grant; listing is read-only.

    A fixed-distance feature may grant more movement than the creature's current
    Speed. Speed-based callers pass their current Speed as ``feet`` themselves.
    """
    if not actor.active:
        return []
    grant = max(0, int(feet))
    if grant <= 0:
        return []
    budget = actor.movement_remaining_ft
    try:
        actor.movement_remaining_ft = grant
        from .action_legality import vetoed
        return [c for c in engine._movement_candidates(actor)
                if int(c.movement_cost_ft or 0) <= grant
                if not vetoed(engine, actor, c,
                              engine.action_catalog.get(c.source_definition_id))]
    finally:
        actor.movement_remaining_ft = budget


def move(engine: Any, actor: Any, candidate: Any, intent: Any, feet: int,
         ignored: list[str], *, name: str = "Granted movement", nonprovoking: bool = False,
         movement_context: dict | None = None) -> bool:
    """Resolve one separately capped path; report movement and restore scoped state."""
    grant = max(0, int(feet))
    if grant <= 0 or int(candidate.movement_cost_ft or 0) > grant:
        return False
    start = actor.position
    previous = getattr(engine, "_granted_movement_oa", None)
    free = actor.turn_flags.pop("oa_free_ft", None)
    single = actor.turn_flags.pop("spark_step_ignore_oa_from", None)
    # Unrestricted nonprovoking grants use the native all-reactor hook, rather
    # than the historical limited named-creature legacy preflight.
    if nonprovoking:
        ignored = list(engine.state.actors)
    try:
        engine._granted_movement_oa = (actor.entity_id, tuple(ignored))
        # Cost revalidation must never see or borrow ordinary movement; the
        # shared contract exposes the grant and keeps anything the mover gains
        # while it resolves in the ordinary pool.
        with granted_pool(engine, actor, grant):
            engine._resolve_movement(actor, candidate, intent, granted_ft=grant,
                                     movement_context=movement_context)
    finally:
        engine._granted_movement_oa = previous
        actor.turn_flags.pop("oa_free_ft", None)
        if free is not None:
            actor.turn_flags["oa_free_ft"] = free
        actor.turn_flags.pop("spark_step_ignore_oa_from", None)
        if single is not None:
            actor.turn_flags["spark_step_ignore_oa_from"] = single
    return actor.position != start


def reaction_budget(ctx: Any, effect: dict[str, Any]) -> Any:
    """Shared Reeling Step/Swaying Guard accounting during nested typed effects."""
    budget = getattr(ctx.engine, "_granted_movement_budget", None)
    if budget is None or budget["committed"] or budget["exposed"]:
        return None
    return _reaction_pool(budget)


@contextmanager
def _reaction_pool(budget: dict[str, Any]):
    actor = budget["actor"]
    allowance = actor.movement_remaining_ft
    budget["exposed"] = True
    actor.movement_remaining_ft += budget["ordinary"]
    try:
        yield
    finally:
        remaining = actor.movement_remaining_ft
        # Gains belong to ordinary movement, never to the selected grant.
        # Spend ordinary movement first, then the separate grant. The native
        # resolver reads this remaining grant on its next path step.
        before = allowance + budget["ordinary"]
        # A nested effect can change the mover's pool in either direction.
        # Positive changes are ordinary movement; they never enlarge the
        # separately selected grant.
        budget["ordinary"] += max(0, remaining - before)
        loss = max(0, before - remaining)
        ordinary_loss = min(budget["ordinary"], loss)
        budget["ordinary"] -= ordinary_loss
        budget["grant"] = max(0, budget["grant"] - (loss - ordinary_loss))
        actor.movement_remaining_ft = min(allowance, remaining)
        budget["exposed"] = False


def granted_path_committed(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    """Restore ordinary feet at this grant's own commit, before other observers."""
    budget = getattr(engine, "_granted_movement_budget", None)
    # Nested native movement can commit for a different creature. It neither
    # consumes nor restores this mover's extension pool.
    if (budget is None or event_type != "MOVEMENT_COMMITTED"
            or kwargs.get("actor_id") != budget["actor"].entity_id):
        return
    if budget["committed"] or budget["exposed"]:
        return
    from .gate2_engine import SYSTEM_MOVE
    event = engine.events[-1]
    payload = kwargs.get("payload") or {}
    if (kwargs.get("actor_id") != budget["actor"].entity_id
            or event.source_definition_id != SYSTEM_MOVE or payload.get("forced")
            or "planned_cost_ft" not in payload):
        return
    budget["committed"] = True
    # Legacy attacks can enter the native dying/stable lifecycle without a
    # typed effect scope. That lifecycle explicitly ends all turn movement.
    budget["actor"].movement_remaining_ft = 0 if budget["actor"].life_state is not None else budget["ordinary"]


def exempt(engine: Any, reactor: Any, mover: Any) -> bool | None:
    scope = getattr(engine, "_granted_movement_oa", None)
    if scope is not None and scope[0] == mover.entity_id and reactor.entity_id in scope[1]:
        return False
    return None


def along_route(ctx, row, path):
    """Collect each actual contact once. Some returns select enemies before companions strike."""
    from .save_context import pick
    from .typed_executor import run_effects
    engine, actor = ctx.engine, ctx.actor
    along = row.get("along_path", {})
    contacts = {}
    for i, cell in enumerate(path[1:], 1):
        for other in list(engine.state.actors.values()):
            if other is actor or not other.active or other.entity_id in contacts or along.get('exclude_target') and other is ctx.target:
                continue
            side = "hostile" if opposed(actor, other) else "ally"
            reach = 0 if side == "ally" and along.get("cross_allies") else along.get("within_ft", 0)
            if engine._distance_actor_to_cell(other, cell) <= reach:
                contacts[other.entity_id] = (side, i)
    enemies = [key for key, (side, _) in contacts.items() if side == "hostile"]
    if name := row.get("record_crossings"):
        ctx.damage_cache[name] = enemies
    if along.get("shelter"):
        return shelter(ctx, contacts, along["shelter"])
    if along.get("most") and enemies:
        selected = pick(engine, actor, "crossings", ctx.action.display_name, enemies, subject=actor, maximum=min(along["most"], len(enemies)),
                        labels={key: engine.state.actors[key].display_name for key in enemies})
        ctx.damage_cache["chosen"] = selected
        contacts = {**{key: contacts[key] for key in selected}, **{k: v for k, v in contacts.items() if v[0] == "ally"}}
    for key, (side, i) in contacts.items():
        if side == "hostile" and along.get("only_attacker") and key != ctx.typed["triggering_source_id"]:
            continue
        other = engine.state.actors[key]
        run_effects(replace(ctx, target=other, targets=[other], damage_cache={**ctx.damage_cache, "_route": path[i+1:]}), along.get(side, []))


def shelter(ctx, contacts, effect):
    from .save_context import pick
    from .typed_executor import run_effects
    options = [k for k, (side, _) in contacts.items() if side == "ally"]
    if options or set(contacts).intersection(ctx.damage_cache["holders"]):
        options.insert(0, ctx.actor.entity_id)
        who = pick(ctx.engine, ctx.actor, "shelter", ctx.action.display_name, options, subject=ctx.actor, optional=False,
                   labels={key: ctx.engine.state.actors[key].display_name for key in options})
        ally = ctx.engine.state.actors[who[0]]
        run_effects(replace(ctx, target=ally, targets=[ally]), [{**effect, "applies_to": "target"}])
