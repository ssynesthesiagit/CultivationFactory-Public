"""Read-only flight facts for the built-in controller, shared with recovery.

These are decision annotations, never new movement or attack permissions.  The
native menu remains authoritative.  Ordinary grounded decisions return their
original candidates unchanged, including their metadata and serialized bytes.

Only the acting creature's own capabilities/deadlines and currently perceived
creatures enter this projection.  A remembered enemy is not a current threat.
No expiry callbacks, turn execution, observations, or dice are run here.

Unmeasured routes carry evaluated=False and no fall/block verdict. They are never
vetoed (the native menu stays complete) and the controller prices them below every
measured move, so an unchecked route cannot beat a checked one.

While a standing action (standing_cost_ft) is on offer there are no flight forecasts: the
flier stands first and plans from there (ai_tactics.annotate_flight).
"""
from __future__ import annotations

from copy import copy
from dataclasses import dataclass

from .gate2_runtime_models import CandidateKind
from .read_queries import candidate_pass, pure
from .relations import ALLY, ENEMY, ordinary_turn, relation
from .falling import required, supported
from .flight import profile
from .attack_reach import maximum
from .target_knowledge import is_attack
from .effect_endings import NATIVE_SOURCE_START, NATIVE_HOLDER_END, NATIVE_SOURCE_TURN


METADATA_KEY = 'flight_tactics'
POSITION_LIMIT = 64
DESCENT_ROUTE_LIMIT = 16
DESCENT_STEP_LIMIT = 128
FORECAST_TURN_LIMIT = 16
EXPIRY_SUBSET_LIMIT = 8
_LEGACY_EXPIRIES = {
    'START_OF_TURN': {'START_OF_SELF_NEXT_TURN', 'START_OF_TARGET_NEXT_TURN'},
    'END_OF_TURN': {'END_OF_CURRENT_TURN', 'END_OF_TARGET_NEXT_TURN_OR_CONSUMED'},
}


# A route whose safety was not measured: no fall or block verdict either way.
_UNEVALUATED_ROUTE = {'evaluated': False, 'fall_required': False,
                      'path_requires_fall': False, 'path_blocked': False}


@dataclass(frozen=True)
class _Expiry:
    movement_ft: tuple[int, ...]
    states: tuple


def _clear_query_memos(view):
    # Service menu closures retain their originating live engine.  AI restraint
    # memos predate altitude and do not include z in their position keys.
    for name in ('legal_candidates', '_ai_close_in_memo', '_ai_strike_memo',
                 '_cf_availability', '_cf_state_key'):
        view.__dict__.pop(name, None)


def query_copy(engine):
    """Isolate query-local state, geometry caches and any native read caches.

    Native query methods execute on this ordinary engine copy; no methods or
    imports are replaced.  In particular a service's cached legal_candidates
    closure is never used by these prospective per-action queries.
    """
    view = copy(engine)
    view.state = engine.state.model_copy(deep=True)
    view.grid = copy(engine.grid)  # walls replace a grid's tables, never edit them, so the tables are shared
    view.events = list(engine.events)
    view.rolls = list(engine.rolls)
    view.roller = copy(engine.roller)
    view._gate4_reaction_provider = None
    view._effect_origin = None
    view._shot_geometry = None
    _clear_query_memos(view)
    return view


def project_at(view, actor_id, candidate):
    from .flight import spend
    projected = copy(view)
    current = view.state.actors[actor_id]
    actor = current.model_copy(update={'position': candidate.destination, 'turn_flags': dict(current.turn_flags)})
    spend(actor, candidate.movement_cost_ft)
    projected.state = view.state.model_copy(update={
        'actors': {**view.state.actors, actor_id: actor}})
    _clear_query_memos(projected)
    return projected, actor


def _damaging(action):
    return bool(is_attack(action) or action.damage is not None
                or int(action.parameters.get('expected_damage') or 0) > 0)


def attacks_of(view, actor, *, own):
    """Possessed targeted strikes; prices are checked only for the actor itself.

    Enemy threat geometry deliberately does not inspect its private resource
    reserves, present action economy, or effect deadlines to predict a turn.
    Area placement and future riders remain the ordinary controller's concern.
    """
    from .attack_reach import melee
    from . import loadout
    from .typed_executor import condition_rules
    from .carry import weapon_allowed
    if own and (not actor.active or actor.life_state in {'DYING', 'STABLE'}
                or any(row.get('no_actions') for row in condition_rules(actor))):
        return ()
    hidden = loadout.hidden(view, actor)
    disabled = {row.data.get('disables_action') for row in actor.conditions.values()}
    held = {row.data.get('disables_action') for holder in view.state.actors.values()
            for row in holder.conditions.values() if row.data.get('held_by') == actor.entity_id}
    out = []
    for source in sorted(set(actor.action_ids) - set(hidden)):
        action = view.action_catalog.get(source)
        if (action is None or action.target_kind not in
                {'HOSTILE_ENTITY', 'ANY_CREATURE'}
                or not _damaging(action)):
            continue
        if action.parameters.get('inert') or action.parameters.get('player_only'):
            continue
        # These specialized menu families have further top-level native gates.
        # Do not predict their availability through a per-action geometry query.
        if any(action.parameters.get(key) for key in
               ('requires_wall', 'item_action', 'stealth', 'shape_costs')):
            continue
        if not own and not melee(action):
            continue
        # Public physical possession/grip rules apply even when predicting a
        # foe's next turn. A stowed, dropped or taken long weapon is not reach.
        required_weapon = action.parameters.get('requires_held_weapon')
        if (source.split('#', 1)[0] in disabled
                or required_weapon and required_weapon not in held
                or weapon_allowed(view, actor, action) is False):
            continue
        if own:
            economy = str(getattr(action.economy, 'value', action.economy))
            if (economy == 'ACTION' and not actor.action_available
                    or economy == 'BONUS_ACTION' and not actor.bonus_action_available
                    or economy not in {'ACTION', 'BONUS_ACTION'}):
                continue
            if not view._can_pay(actor, action.costs, source_id=source):
                continue
        out.append(action)
    return tuple(out)


def _out_of_reach(engine, foe):
    """The lowest height above this foe that its melee attacks do not reach."""
    reach = max((maximum(engine, foe, action) or 0 for action in attacks_of(engine, foe, own=False)), default=0)
    return foe.position.z + engine._footprint(foe).width_cells + reach // engine.grid.square_size_ft


def highest_useful(engine, actor):
    """The highest square the computer's own flyer has any use for.

    Height earns nothing by itself (gate4_controller._flight_move_value), so the search stops above every wall,
    roof and perceived foe, one square out of that foe's melee reach. People keep the whole sky.
    """
    from .candidate_knowledge import roster
    top = max(actor.position.z, engine.grid.altitude_ceiling_z)
    for foe in roster(engine):
        if foe.active and relation(engine, actor, foe) == ENEMY:
            top = max(top, _out_of_reach(engine, foe))
    return top


def useful_heights(engine, actor):
    """The heights a computer's flyer weighs: the ground, the roofs, its own, as low as it gets this turn,
    level with each creature it knows, and just out of each foe's melee reach."""
    from .flight import remaining
    from .target_knowledge import actors_for
    z = actor.position.z
    levels = {0, z, max(0, z - remaining(engine, actor, "fly") // engine.grid.square_size_ft),
              *(roof.walk_ft // 5 for roof in engine.grid.roof_surfaces)}
    for other in actors_for(engine, actor):
        if other.active:
            levels.add(other.position.z)
            if relation(engine, actor, other) == ENEMY:
                levels.add(_out_of_reach(engine, other))
    return levels


def _expiry_due(view, holder, row, checkpoint):
    """Ask the native deadline reader about this row's own skipped-slot clock.

    engine_due also supports combined-record callers by taking their greatest
    skipped offset.  Isolating this one row avoids shortening a second grant
    that happens to have the same token but a different lifetime offset.
    """
    from .effect_endings import engine_due
    if row.expires_on in _LEGACY_EXPIRIES[checkpoint]:
        if checkpoint == "START_OF_TURN":
            # SELF/TARGET names wait for the holder's turn start alone, as in
            # gate2_engine._expire_for_checkpoint; the end-of-turn legacy names
            # below keep their source-or-holder sweep.
            return view.state.current_actor_id == holder.entity_id
        return (view.state.current_actor_id in {row.source_actor_id, holder.entity_id}
                or (not hasattr(row, 'condition_id') and row.expires_on == 'END_OF_CURRENT_TURN'))
    isolated = copy(view)
    condition = hasattr(row, 'condition_id')
    actor = holder.model_copy(update={
        'conditions': {row.instance_id: row} if condition else {},
        'modifiers': {} if condition else {row.modifier_id: row}})
    isolated.state = view.state.model_copy(update={
        'actors': {**view.state.actors, actor.entity_id: actor}})
    return engine_due(isolated, row.expires_on, checkpoint,
                      source_id=row.source_actor_id, holder_id=holder.entity_id,
                      ending_id=view.state.current_actor_id if checkpoint == 'END_OF_TURN' else None)


def _expiry_family(row, checkpoint):
    """Native sweep order: legacy rows, source/holder rows, then named hooks."""
    if row.expires_on in _LEGACY_EXPIRIES[checkpoint]:
        return 0
    if (row.expires_on in {NATIVE_SOURCE_START, NATIVE_HOLDER_END}
            or str(row.expires_on or '').startswith(NATIVE_SOURCE_TURN + ':')):
        return 1
    return 2


def _clocked(row):
    """Whether any native sweep can ever end this row at a turn boundary (_expiry_due answers False for every other)."""
    from .effect_endings import NATIVE_SOURCE_START, NATIVE_HOLDER_END, NATIVE_SOURCE_TURN, parse, parse_round
    name = row.expires_on
    return (name in _LEGACY_EXPIRIES['START_OF_TURN'] or name in _LEGACY_EXPIRIES['END_OF_TURN']
            or name in {NATIVE_SOURCE_START, NATIVE_HOLDER_END} or str(name or '').startswith(NATIVE_SOURCE_TURN + ':')
            or parse(name) is not None or parse_round(name) is not None)


def _snapshot(state, actor_id):
    """This state as it stands now: the forecast only ever moves its clocks and the flyer's own rows."""
    actors = {key: other.model_copy() for key, other in state.actors.items()}
    flyer = actors[actor_id]
    actors[actor_id] = flyer.model_copy(update={
        field: dict(getattr(flyer, field)) for field in ('conditions', 'modifiers', 'turn_flags')})
    return state.model_copy(update={'actors': actors})


def _expiry_can_fall(view, actor, field, keys):
    """Whether any native same-phase removal order could lose support.

    Canonical saves sort mapping keys, so warm insertion order is not stable
    across a cold load. Every removed subset is a prefix of some legal order.
    Inspect all subsets of at most eight due rows; larger simultaneous batches
    conservatively warn instead of depending on incidental mapping order.
    """
    if len(keys) > EXPIRY_SUBSET_LIMIT:
        return True
    from .candidate_knowledge import perceived_ids, query
    records = getattr(actor, field)
    permitted = perceived_ids(view)
    for mask in range(1, 1 << len(keys)):
        removed = {key for index, key in enumerate(keys) if mask & (1 << index)}
        projected = copy(view)
        holder = actor.model_copy(update={field: {key: row for key, row in records.items() if key not in removed}})
        projected.state = view.state.model_copy(update={'actors': {**view.state.actors, actor.entity_id: holder}})
        _clear_query_memos(projected)
        with query(projected, perceived_actor_ids=permitted):
            if required(projected, holder):
                return True
    return False


def _nominal_clock(holder, omitted_id):
    """Advance only this holder's counted deadlines on an omitted native slot."""
    from .effect_endings import expiry_key, parse, skipped_expiry_slots
    for row in (*holder.conditions.values(), *holder.modifiers.values()):
        parsed = parse(row.expires_on)
        anchored = (parsed is not None and parsed[1] == omitted_id) or (
            (str(row.expires_on or '').startswith('END_OF_SOURCE_TURN_AT:')
             or row.expires_on in {'START_OF_MARKER_NEXT_TURN', 'END_OF_MARKER_NEXT_TURN'})
            and row.source_actor_id == omitted_id)
        if anchored:
            holder.turn_flags[expiry_key(row)] = skipped_expiry_slots(holder, row) + 1


def _flight_expiry(engine, actor_id, air_position, perceived_actor_ids, *, budget=None):
    """Future movement allowances before a known loss of airborne support.

    Project only stored clocks and the actor's own expiring rows through this
    turn's end and at most sixteen further own turns.  A surviving overlapping
    grant, permanent flight, Hover, or suspension prevents the support-loss warning.
    Future damage, concentration saves, recasts and unknown custom expiry
    mechanisms are not forecast.  None means no known support loss in the
    bounded horizon; an empty movement tuple means no future opportunity.
    Isolated snapshots retain the known movement modifiers at each future
    opportunity, so a discount ending before descent cannot buy extra time.
    """
    if budget is not None and not budget.step():
        return None  # expired before any expiry was read: unknown, not a loss
    from .candidate_knowledge import query
    view = query_copy(engine)
    with query(view, perceived_actor_ids=perceived_actor_ids):
        return _expiry_plan(view, actor_id, air_position, budget=budget)


def _expiry_plan(view, actor_id, air_position, *, budget=None):
    from .turn_decisions import omits_turn
    actor = view.state.actors[actor_id]
    clocked = {field: [key for key, row in getattr(actor, field).items() if _clocked(row)]
               for field in ('conditions', 'modifiers')}
    actor.position = air_position
    if not any(clocked.values()) or required(view, actor):
        return None  # nothing it carries ends on a clock, or it is unsupported already

    def boundary(checkpoint):
        for family in range(3):
            for field in ('conditions', 'modifiers'):
                records = getattr(actor, field)
                expired = sorted(key for key in clocked[field]
                                 if _expiry_family(records[key], checkpoint) == family
                                 and _expiry_due(view, actor, records[key], checkpoint))
                if expired and _expiry_can_fall(view, actor, field, expired):
                    return True
                for key in expired:
                    del records[key]
                    clocked[field].remove(key)
        return False

    if boundary('END_OF_TURN'):
        return _Expiry((), ())
    order = view.state.initiative_order
    if not order:
        return None
    budgets, states = [], []
    for _ in range(len(order) * FORECAST_TURN_LIMIT):
        if not any(clocked.values()):
            return None
        if budget is not None and not budget.step():
            return None  # unverified future allowances: unknown, not a loss
        slot = view.state.current_slot_index + 1
        if slot == len(order):
            slot = 0
            view.state.round_number += 1
        view.state.current_slot_index = slot
        current_id = order[slot]
        view.state.current_actor_id = current_id
        current = view.state.actors.get(current_id)
        if current is None:
            continue
        omitted = omits_turn(view, current_id)
        if omitted:
            _nominal_clock(actor, current_id)
        else:
            current.turns_started += 1
            # Mirror only the stored start-of-turn flags, without running
            # callbacks, decisions, saves, or gaining new capabilities.
            current.turn_flags = {key: value for key, value in current.turn_flags.items()
                                  if '_round_' in key or key.startswith('once_per_round:')}
        if boundary('START_OF_TURN'):
            return _Expiry(tuple(budgets), tuple(states))
        if current_id == actor_id and not omitted:
            # No future Dash or recast is assumed.  Native Fly Speed after that
            # boundary's expirations is the allowance for its next own turn.
            allowance = profile(view, actor).speed_ft
            budgets.append(allowance)
            if allowance > 0:
                states.append(_snapshot(view.state, actor_id))
        if boundary('END_OF_TURN'):
            return _Expiry(tuple(budgets), tuple(states))
    return None


def _descent_steps(view, actor, prefix, *, epochs=(), budget=None):
    """Quote one explicit path to support with the native path validator.

    Only a vertical extension is proposed; geometry, fear, creature passage,
    terrain, dragging, and payment are all the engine's own answers.  This is
    a known route, not a claim to have found the globally shortest landing.
    """
    path = list(prefix)
    if not path or path[0] != actor.position:
        return None
    while not supported(view, actor, path[-1]):
        if budget is not None and not budget.step():
            return None
        if len(path) > DESCENT_STEP_LIMIT or path[-1].z <= 0:
            return None
        path.append(path[-1].model_copy(update={'z': path[-1].z - 1}))
    if len(path) == 1:
        return ()
    if len(path) - 1 > DESCENT_STEP_LIMIT:
        return None
    if budget is not None and not budget.step():
        return None
    costs = _path_steps(view, actor, path, budget=budget)
    if costs is None:
        return None
    from .candidate_knowledge import perceived_ids, query
    permitted = perceived_ids(view)
    for state in epochs:
        if budget is not None and not budget.step():
            return None
        projected = copy(view)
        mover = state.actors[actor.entity_id].model_copy(update={'position': actor.position})
        projected.state = state.model_copy(update={'actors': {**state.actors, actor.entity_id: mover}})
        _clear_query_memos(projected)
        with query(projected, perceived_actor_ids=permitted):
            future = _path_steps(projected, mover, path, budget=budget)
        if future is None:
            return None
        # Each step must remain affordable when known movement discounts end.
        # The maximum per step is deliberately conservative; it never assumes
        # a current cheap route remains cheap in a later movement allowance.
        costs = tuple(max(now, later) for now, later in zip(costs, future))
    return costs


@pure
def _path_steps(view, actor, path, *, budget=None):
    from .granted_movement import native_path_cost
    from .flight import Steps
    from .motion import repriced
    # Native whole-path admission keeps the actor at the path origin. Actual
    # flight rechecks local support/capabilities after each committed step. A
    # future landing quote must also survive every waypoint in every epoch.
    safety = _route_safety(view, actor, ((None, path[-1], path, True),), budget=budget)[None]
    if required(view, actor) or any(safety[key] for key in
                                    ('fall_required', 'path_requires_fall', 'path_blocked')):
        return None
    # A route may pass through a creature without being allowed to stop there.
    # Future turn budgets must never buy such an impossible intermediate stop.
    # Requiring every sampled step to be a legal endpoint is conservative and
    # keeps the bounded packing below independent of future creature movement.
    occupied = view._occupied_volumes_except(actor.entity_id, observed=True)
    footprint = view._footprint(actor)
    if any(not view.grid.volume_legal(position, footprint=footprint, occupied_cells=occupied)
           for position in path[1:]):
        return None
    try:
        cost = native_path_cost(view, actor, tuple(path), mode='fly', check_budget=False)
    except ValueError:
        return None  # no asserted route through a blocked or forbidden segment
    with repriced(view, actor):
        steps = Steps(view, actor)
        costs = tuple(steps.cost(a, b, 'fly') for a, b in zip(path, path[1:]))
    if sum(costs) != cost:
        return None
    return costs


def _landing_plan(view, actor, moves, *, epochs=(), budget=None):
    """Best of at most sixteen native descent quotes, with distinct columns."""
    if supported(view, actor):
        return ()
    plans = []
    direct = _descent_steps(view, actor, (actor.position,), epochs=epochs, budget=budget)
    if direct is not None:
        plans.append(direct)
    def key(candidate):
        floor = candidate.destination.model_copy(update={'z': 0})
        return (candidate.movement_cost_ft + view.grid.distance_ft(candidate.destination, floor),
                bool(candidate.metadata.get('hazard_exposure')), candidate.destination.z,
                candidate.movement_cost_ft, candidate.destination.x, candidate.destination.y,
                candidate.candidate_id)
    columns = {(actor.position.x, actor.position.y)}
    for candidate in sorted(moves, key=key):
        if budget is not None and not budget.step():
            break
        column = (candidate.destination.x, candidate.destination.y)
        if column in columns or not candidate.canonical_path:
            continue
        if len(columns) == DESCENT_ROUTE_LIMIT:
            break
        columns.add(column)
        plan = _descent_steps(view, actor, candidate.canonical_path, epochs=epochs, budget=budget)
        if plan is not None:
            plans.append(plan)
    return min(plans, key=lambda costs: (sum(costs), len(costs), costs), default=None)


def _fits_before_loss(steps, budgets):
    """Unused feet do not carry into the next turn; each native step must fit."""
    if steps is None:
        return False
    index = 0
    for allowance in budgets:
        while index < len(steps) and steps[index] <= allowance:
            allowance -= steps[index]
            index += 1
    return index == len(steps)


def _movement_safety(view, actor, moves, *, budget=None):
    """Cheap native support checks for every offered endpoint and fly waypoint."""
    return _route_safety(view, actor, (
        (candidate.candidate_id, candidate.destination, candidate.canonical_path,
         candidate.metadata.get('movement_mode') == 'fly') for candidate in moves), budget=budget)


@pure
def _position_safety(view, actor, flight_start):
    """Share pure inputs only for one unchanged projected creature/position.

    required() already queries flight when support is absent. Its condition
    gates and the explicit departure capability query use the same derived
    zones. Every such answer is keyed by the creature and its square, so the
    caller may change only mover.position between squares of one read frame.
    """
    return required(view, actor), profile(view, actor) if flight_start else None


def _route_safety(view, actor, routes, *, budget=None):
    """Native local flight safety for offered paths or bounded landing quotes.

    Each row contains a key, endpoint, explicit path and whether it uses flight.
    The 64-position attack budget must not turn unchecked positions into safe
    urgent descents. A route can also enter a flight-suppressing area before
    reaching an otherwise supported endpoint. Query each distinct position
    once, retaining full effect-owner records and the original perception cap.
    No movement callbacks, new conditions, observations or dice are simulated.
    """
    from .candidate_knowledge import perceived_ids, query
    from .space import point
    rows, positions, flight_starts = [], {}, set()
    for key, destination, path, flying in routes:
        end, cells = point(destination), [point(position) for position in path] if flying else []
        rows.append((key, end, cells))
        positions[end] = destination
        positions.update(zip(cells, path))
        flight_starts.update(cells[:-1])
    checks = {}
    permitted = perceived_ids(view)
    from .read_queries import read_frame
    # One projected engine and one projected creature serve every square: only
    # the position changes. A single read-only frame then shares the facts that
    # do not depend on the square (condition rows, flight grants, Speed hooks
    # that read no position) while every position-keyed answer stays its own.
    projected = copy(view)
    # _position_safety only reads the projected creature (support, Speed, flight
    # capability), so a shallow copy is enough and never shares mutable state.
    mover = actor.model_copy()
    projected.state = view.state.model_copy(update={'actors': {**view.state.actors, actor.entity_id: mover}})
    with read_frame(projected), query(projected, perceived_actor_ids=permitted):
        for key, position in sorted(positions.items()):
            if budget is not None and not budget.step():
                break
            mover.position = position
            checks[key] = _position_safety(projected, mover, key in flight_starts)
    out = {}
    falls = {cell for cell, (fall, _) in checks.items() if fall}
    starts = {cell: checks[cell][1] for cell in flight_starts if cell in checks}
    grounded = {cell for cell, flight in starts.items() if not flight.speed_ft}
    capped = {cell for cell, flight in starts.items() if not flight.can_ascend}
    for key, end, cells in rows:
        if end not in checks or not all(cell in checks for cell in cells):
            # Unchecked geometry is unevaluated, not proven dangerous: it carries
            # no fall/block verdict, so the controller prices it as unevaluated.
            out[key] = dict(_UNEVALUATED_ROUTE)
            continue
        path_fall = not falls.isdisjoint(cells[1:])
        blocked = bool(grounded or capped) and any(
            previous in grounded or (following[2] > previous[2] and previous in capped)
            for previous, following in zip(cells, cells[1:]))
        out[key] = {'evaluated': True, 'fall_required': checks[end][0],
                    'path_requires_fall': path_fall, 'path_blocked': blocked}
    return out


def _geometric(view, actor, position, foes, own_attacks, enemy_attacks,
               own_limits=None, enemy_limits=None):
    """Cheap native volume/reach facts used to bound the expensive sight work.

    Reach/range limits depend on the creature and weapon, not on the square
    being priced, so the caller computes them once for all destinations.
    """
    distances = {foe.entity_id: view._distance_actor_to_actor(actor, foe, actor_position=position)
                 for foe in foes}
    if own_limits is None:
        own_limits = tuple(maximum(view, actor, action) for action in own_attacks)
    if enemy_limits is None:
        enemy_limits = {foe.entity_id: tuple(maximum(view, foe, action)
                                             for action in enemy_attacks[foe.entity_id])
                        for foe in foes}
    in_reach = any(limit is None or distance <= limit
                   for distance in distances.values() for limit in own_limits)
    # Named here, not only counted: a square past the exact assessment's limit keeps
    # these, so stepping beside an enemy never reads as getting away from it.
    threats = sorted(foe.entity_id for foe in foes
                     if any(limit is None or distances[foe.entity_id] <= limit
                            for limit in enemy_limits[foe.entity_id]))
    return {'altitude_ft': position.z * view.grid.square_size_ft,
            'supported': supported(view, actor, position),
            'evaluated': False,
            'nearest_hostile_ft': min(distances.values(), default=None),
            'distances_ft': distances,
            'attack_target_ids': [], 'ranged_target_ids': [], 'melee_threat_ids': threats,
            'safe_attack': False,
            '_in_reach': in_reach, '_threats': len(threats)}


def _unassessed_geometry(view, position, foes):
    """Cheap distance-only fallback, never attack, support or safety credit.

    Used only when the optional annotation work budget is exhausted. All native
    candidates remain offered/scored; actual movement still validates its path.
    """
    distances = {foe.entity_id: view.grid.distance_ft(position, foe.position) for foe in foes}
    return {"altitude_ft": position.z * view.grid.square_size_ft,
            "supported": False, "evaluated": False,
            "nearest_hostile_ft": min(distances.values(), default=None),
            "distances_ft": distances, "attack_target_ids": [], "ranged_target_ids": [],
            "melee_threat_ids": [], "safe_attack": False, "_in_reach": False, "_threats": 0}


def _selected_moves(rows, facts, *, ending):
    """At most 64 exact endpoints, retaining landing and altitude diversity.

    Cheap range tests use native complete-volume geometry; they grant no safe
    attack credit.  All ordering is integer/coordinate/ID based, never a die.
    """
    def key(candidate):
        row = facts[candidate.candidate_id]
        risk = bool(candidate.metadata.get('hazard_exposure'))
        reactions = len(candidate.metadata.get('reaction_exposure') or ())
        return (not (row['_in_reach'] and row['_threats'] == 0), not row['_in_reach'],
                row['_threats'], risk, reactions, candidate.destination.z,
                candidate.movement_cost_ft, row['nearest_hostile_ft'] or 0,
                candidate.destination.x, candidate.destination.y, candidate.candidate_id)

    selected = {}
    ranked = sorted(rows, key=key)
    # First reserve low-risk supported endpoints before tactical preferences.
    if ending:
        landings = sorted((c for c in rows if facts[c.candidate_id]['supported']),
                          key=lambda c: (bool(c.metadata.get('hazard_exposure')),
                                         len(c.metadata.get('reaction_exposure') or ()),
                                         c.movement_cost_ft, c.destination.z, c.destination.x,
                                         c.destination.y, c.candidate_id))
        for candidate in landings[:8]:
            selected[candidate.candidate_id] = candidate
    levels = {}
    for candidate in ranked:
        levels.setdefault(candidate.destination.z, candidate)
    for level in sorted(levels)[:16]:
        candidate = levels[level]
        selected[candidate.candidate_id] = candidate
    for candidate in ranked:
        if len(selected) == POSITION_LIMIT:
            break
        selected[candidate.candidate_id] = candidate
    return tuple(selected.values())


@pure
def native_attack_candidates(view, actor, foes, own_attacks):
    """Legal prospective strikes against already perceived foes.

    Shared by flight and ordinary walking decisions. The caller freezes the
    original perceived roster with candidate_knowledge.query; native generation
    rechecks sight, prices, economy and engine vetoes at the projected origin.
    Returned candidates are estimates only, never execution permissions.
    """
    from .action_legality import action_vetoed, vetoed
    from .ai_tactics import restraint
    from .area_safety import ai_only_against_foes
    from .carry import ai_grip_choice
    from .life_state import dead_ai
    from .mounts import offered_ai
    from .spatial_areas import useful_translation
    from .target_knowledge import can_see
    # Prospective actions use the same call-local query sharing as an ordinary
    # native menu. Each projected view owns a fresh scope (a caller's pass on
    # this same view, such as _assess', is joined); no replies survive to
    # another position or enter the live engine's enumeration.
    with candidate_pass(view):
        visible_ids = {foe.entity_id for foe in foes if can_see(view, actor, foe)}
        result = []
        for action in own_attacks:
            # Actor-and-ability vetoes are the same for every candidate of this
            # action: ask once here, then reuse the answer in the loop below.
            blocked = action_vetoed(view, actor, action)
            for candidate in view._action_candidates(actor, action):
                if not visible_ids.intersection(candidate.target_ids):
                    continue
                if vetoed(view, actor, candidate, action, action_blocked=blocked):
                    continue
                # The AI's own restraint: every rule is asked, then any refusal drops the strike.
                args = (view, actor, candidate, action)
                ai_replies = (restraint(*args), ai_only_against_foes(*args), ai_grip_choice(*args),
                              dead_ai(*args), offered_ai(*args), useful_translation(*args))
                if any(reply is False for reply in ai_replies):
                    continue
                result.append((action, candidate))
        return tuple(result)


@pure
def _assess(view, actor, foes, own_attacks, own_limits, enemy_attacks, basic, *, budget=None):
    """Exact prospective native attacks plus perceived melee threat geometry."""
    from .action_geometry import choices
    from .attack_reach import melee
    from .target_knowledge import can_see, knowledge
    from .targeting import in_range, reason
    from .shot_geometry import scope
    visible_ids = {foe.entity_id for foe in foes if can_see(view, actor, foe)}
    attack_ids, ranged_ids = set(), set()
    complete = True
    # One candidate pass for every action at this position: each per-action
    # native query below joins it (candidate_pass is re-entrant), exactly as one
    # native_attack_candidates call over all own_attacks would share it. The
    # per-action loop stays so the work budget can stop between actions.
    with candidate_pass(view):
        for action, limit in zip(own_attacks, own_limits):
            if budget is not None and not budget.step():
                complete = False
                break
            # Only who can be struck counts here: an attack that can add nobody new is not worked out,
            # nor one whose new targets all stand beyond its reach from here.
            missing = visible_ids - (attack_ids if melee(action) else ranged_ids)
            if not missing or (limit is not None
                               and all(basic['distances_ft'][foe_id] > limit for foe_id in missing)
                               and choices(view, actor, action) == [None]):
                continue
            # Native generation includes current economy, price, stance, weapon and
            # recipient rules; no made-up geometry or free future action is offered.
            for _, candidate in native_attack_candidates(view, actor, foes, (action,)):
                targets = visible_ids.intersection(candidate.target_ids)
                attack_ids.update(targets)
                if not melee(action):
                    ranged_ids.update(targets)
    threats = []
    for foe in foes:
        for action in enemy_attacks[foe.entity_id]:
            if budget is not None and not budget.step():
                complete = False
                break
            with scope(view, foe, action):
                known = knowledge(view, foe, actor, action)
                if (known is not None and known.position == actor.position
                        and reason(view, foe, actor, action) is None
                        and in_range(view, foe, actor, action)):
                    threats.append(foe.entity_id)
                    break
    fall_required = required(view, actor)
    # An unevaluated route carries no fall/block verdict, so it earns no safe
    # attack credit either (the annotate contract): unchecked geometry must
    # not read as a checked-safe route merely because this endpoint assesses.
    route_risk = bool(basic.get('path_requires_fall') or basic.get('path_blocked')
                      or ('path_requires_fall' in basic and not basic.get('evaluated')))
    return {**basic, 'evaluated': complete, 'fall_required': fall_required,
            'attack_target_ids': sorted(attack_ids), 'ranged_target_ids': sorted(ranged_ids),
            'melee_threat_ids': sorted(threats),
            'safe_attack': complete and bool(attack_ids) and not threats and not fall_required and not route_risk}


def annotate(engine, candidates, actor_id, known_actors, *, budget=None):
    """Attach optional flight_tactics dictionaries to detached AI candidates.

    Every assessment supplies native distances, altitude and terrain support.
    Up to POSITION_LIMIT move endpoints plus the current position are evaluated
    for actual attack geometry.  Unevaluated rows explicitly receive no safe
    attack credit.  No capability, timer, or current location of an unperceived
    enemy is read into the annotation.  Supported roofs alone are not flight.

    Optional work budget (see work_budget) bounds refinement, never the legal menu. Unknown
    route/expiry/attack facts earn no safety credit. None preserves native
    ordering and all assessments for ordinary callers.
    """
    if not ordinary_turn(candidates):
        return candidates
    from .target_knowledge import knowledge
    actor = engine.state.actors[actor_id]
    capability = profile(engine, actor)
    current = [other for other in known_actors if other.entity_id == actor_id
               or relation(engine, actor, other) == ALLY
               or ((known := knowledge(engine, actor, engine.state.actors[other.entity_id])) is not None
                   and known.mode == 'DIRECT')]
    foes = tuple(sorted((other for other in current if other.active and relation(engine, actor, other) == ENEMY),
                        key=lambda other: other.entity_id))
    if (not capability.speed_ft and supported(engine, actor)
            and not any(other.position.z and not supported(engine, other) for other in foes)):
        return candidates
    view = query_copy(engine)
    # Retain full source records for ongoing effects, while an explicit native
    # knowledge scope freezes which bodies can enter prospective geometry.
    # A move may lose sight of a known foe, but cannot discover an unknown one
    # until its real execution records the new observation.
    from .candidate_knowledge import query
    ids = frozenset(other.entity_id for other in current)
    with query(view, perceived_actor_ids=ids), candidate_pass(view):
        return _annotate_view(view, engine, candidates, actor_id, foes, capability, ids, budget=budget)


def _annotate_view(view, engine, candidates, actor_id, foes, capability, ids, *, budget=None):
    from .candidate_knowledge import query
    from .flight import remaining
    actor = view.state.actors[actor_id]
    foes = tuple(view.state.actors[other.entity_id] for other in foes)
    moves = [candidate for candidate in candidates
             if candidate.kind == CandidateKind.MOVE and candidate.destination is not None]
    destinations = dict.fromkeys(c.destination for c in moves)
    # Safety charges one checkpoint per distinct endpoint plus any other fly
    # waypoints. If endpoints alone exhaust the budget, no verdict survives.
    if budget is not None and len(destinations) >= budget.left:
        budget.exhaust()
    else:
        safety = _movement_safety(view, actor, moves, budget=budget)
    assessed = budget is None or budget.open()
    if assessed:
        from .motion import movement_row
        # A charge can leave this square to strike. It cannot tell us this square is safe to attack from.
        own_attacks = tuple(a for a in attacks_of(view, actor, own=True) if not movement_row(a))
        enemy_attacks = {foe.entity_id: attacks_of(view, foe, own=False) for foe in foes}
        own_limits = tuple(maximum(view, actor, action) for action in own_attacks)
        enemy_limits = {foe.entity_id: tuple(maximum(view, foe, action)
                                             for action in enemy_attacks[foe.entity_id])
                        for foe in foes}
        geometry = {at: _geometric(view, actor, at, foes, own_attacks, enemy_attacks,
                                   own_limits=own_limits, enemy_limits=enemy_limits) for at in destinations}
        facts = {c.candidate_id: {**geometry[c.destination], **safety[c.candidate_id]} for c in moves}
    else:
        geometry = {at: {**_unassessed_geometry(view, at, foes), **_UNEVALUATED_ROUTE} for at in destinations}
        facts = {c.candidate_id: geometry[c.destination] for c in moves}
    air = actor.position if not supported(view, actor) else None
    if air is None and assessed:
        for candidate in sorted(moves, key=lambda c: (c.destination.z, c.candidate_id)):
            if budget is not None and not budget.step():
                break
            if facts[candidate.candidate_id]['supported']:
                continue
            projected, mover = project_at(view, actor_id, candidate)
            with query(projected, perceived_actor_ids=ids):
                if not required(projected, mover):
                    air = candidate.destination
                    break
    expiry = _flight_expiry(engine, actor_id, air, ids, budget=budget) if air is not None else None
    budgets = expiry.movement_ft if expiry is not None else None
    epochs = expiry.states if expiry is not None else ()
    plan = (_landing_plan(view, actor, moves, epochs=epochs, budget=budget)
            if budgets is not None and (budget is None or budget.open()) else None)
    # A landing plan skipped for time is unknown, not a missing landing: only a
    # checked plan can end the flight.
    landing_checked = budgets is not None and (budget is None or budget.open())
    ending = budgets is not None and (not budgets or (landing_checked and not _fits_before_loss(plan, budgets)))
    if budget is None or budget.open():
        # The current position is priced the same way as a destination, in the
        # one pass _assess opens for every action (never one pass per action).
        # It is deliberately not derived from the move candidates: no candidate
        # stands for staying put, so deriving would mean reading the answer off
        # a different origin, which changes metadata['flight_tactics']['current']
        # and with it AI choices and the byte-identical journals.
        basic = _geometric(view, actor, actor.position, foes, own_attacks, enemy_attacks,
                           own_limits=own_limits, enemy_limits=enemy_limits)
        here = _assess(view, actor, foes, own_attacks, own_limits, enemy_attacks, basic, budget=budget)
    else:
        here = _unassessed_geometry(view, actor.position, foes)
        here["supported"] = supported(view, actor)
    selected = _selected_moves(moves, facts, ending=ending) if budget is None or budget.open() else ()
    for candidate in selected:
        if budget is not None and not budget.step():
            break
        projected, mover = project_at(view, actor_id, candidate)
        with query(projected, perceived_actor_ids=ids):
            facts[candidate.candidate_id] = _assess(projected, mover, foes, own_attacks, own_limits,
                                                   enemy_attacks, facts[candidate.candidate_id], budget=budget)
            if budgets is not None:
                descent = _descent_steps(projected, mover, (mover.position,), epochs=epochs, budget=budget)
                risk = not _fits_before_loss(descent, (remaining(projected, mover, 'fly'), *budgets))
                facts[candidate.candidate_id]['expiry_risk'] = risk
                if risk:
                    facts[candidate.candidate_id]['safe_attack'] = False
    def public(row):
        return {key: value for key, value in row.items() if not key.startswith('_')}
    common = {'can_fly': capability.speed_ft > 0, 'flight_ending': ending, 'current': public(here)}
    if budgets is not None:
        common.update(landing_cost_ft=sum(plan) if plan is not None else None,
                      future_movement_ft=list(budgets))
    return tuple(candidate.model_copy(update={'metadata': {
        **candidate.metadata, METADATA_KEY: {
            **common, **({'destination': public(facts[candidate.candidate_id])}
                         if candidate.candidate_id in facts else {})}}})
                 for candidate in candidates)
