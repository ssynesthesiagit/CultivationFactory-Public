"""Native roof climbing, grip, and deliberate drops.

Routes use the ordinary MOVE transaction and observed occupancy. A climb costs
one extra foot per foot unless the creature uses a Climb Speed. Slippery walls
and walls with few handholds may require the map's DC 15 Athletics check;
ordinary walls never draw a check. Grid routes include the step onto the roof.
"""
from dataclasses import dataclass
from contextlib import contextmanager
from functools import cached_property
from itertools import product
from typing import NamedTuple
import heapq

from .gate2_runtime_models import Position
from .space import point


@contextmanager
def climb_route_capability(engine, actor, path, speed_ft):
    """A physical climbing aid for one chosen route, shared by rope/ladder riders.

    Supplies handholds and an already-effective Climb Speed (for example, live
    walking Speed) only while this exact route executes. Speed bonuses must not
    be added again. Native geometry, posture, carrying limits, allowance, hazards
    and reactions still apply.
    Transient state unwinds on choice pauses and errors; it is never persisted.
    """
    if type(speed_ft) is not int or speed_ft < 0:
        raise ValueError('A climbing aid requires nonnegative integer Speed')
    scopes = engine.__dict__.setdefault('_climb_route_capabilities', [])
    scopes.append((actor.entity_id, tuple(path), speed_ft))
    try:
        yield
    finally:
        scopes.pop()


def route_capability(engine, actor):
    """Innermost scoped physical climbing aid for this actor, or None."""
    return next((row for row in reversed(engine.__dict__.get('_climb_route_capabilities', []))
                 if row[0] == actor.entity_id), None)


@dataclass(frozen=True)
class ClimbSurface:
    """A provider's explicit vertical surface; collision remains native."""
    id: str
    walk_ft: int
    cells: frozenset
    climb_check: str = 'none'
    handholds: bool = False
    bottom_ft: int = 0
    catch_dc: int | None = None

    def __post_init__(self):
        if (not isinstance(self.id, str) or not self.id or type(self.walk_ft) is not int or self.walk_ft < 0
                or not isinstance(self.cells, frozenset) or any(not isinstance(cell, tuple) or len(cell) != 2
                or any(type(n) is not int for n in cell) for cell in self.cells)
                or self.climb_check not in {'none', 'slippery', 'few_handholds'} or type(self.handholds) is not bool
                or type(self.bottom_ft) is not int or not 0 <= self.bottom_ft <= self.walk_ft
                or (self.catch_dc is not None and (type(self.catch_dc) is not int or self.catch_dc < 0))):
            raise ValueError('ClimbSurface needs an id, nonnegative integer height, frozen x/y cells, a native check kind and an optional nonnegative integer catch DC')


def physical_wall_surfaces(engine, actor):
    """Public authored wall geometry for run/climb providers; no inferred grips."""
    result = []
    for region in engine.grid._occluder_regions:
        if region['terrain_type'] != 'BLOCKED' or not region['region_id'].startswith(('wall.', 'roof.wall.')):
            continue
        cells = frozenset((c['x'], c['y']) for c in region['cells'])
        height = region.get('height_ft')
        result.append(ClimbSurface(region['region_id'], height if height is not None else
            actor.position.z * 5 + actor.movement_remaining_ft, cells, handholds=region.get('handholds') == 1))
    return tuple(result)


def walkways(engine):
    """How high the ramps, stairs, bridges and platforms raised in this fight carry a creature, square by square (a wall
    area's ``walk_ft``)."""
    from .read_queries import shared_query
    from .zones import placed_zones

    def heights():
        found = {}
        for zone in placed_zones(engine):
            top = (zone.trigger_profile.get('wall') or {}).get('walk_ft')
            for cell in zone.affected_cells if top else ():
                found[cell.x, cell.y] = max(top, found.get((cell.x, cell.y), 0))
        return found
    return shared_query(engine, ('roof_movement.walkways',), heights)


def on_walkway(engine, at):
    return at.z * engine.grid.square_size_ft <= walkways(engine).get((at.x, at.y), -1)


def surfaces(engine, actor):
    return tuple(engine.grid.roof_surfaces)


@dataclass(frozen=True)
class Climbing:
    speed_ft: int = 0
    without_check: bool = False
    disabled: bool = False
    check_abilities: tuple[str, ...] = ('STR',)
    check_modes: tuple[str, ...] = ()
    check_choice_name: str = ''
    check_choice_source: str = ''
    ceiling: bool = False
    virtual_wall: bool = False
    virtual_hold: bool = False
    physical_disabled: bool = False
    as_difficult_ground: bool = False
    virtual_hold_condition: str = ''
    virtual_hold_turns: int = 0
    virtual_hold_label: str = ''
    virtual_hold_source: str = ''
    walkway: bool = False  # only a raised structure lets it climb here, as high as that structure is


def profile(engine, actor):
    """The climbing capabilities of one projected creature at its square.

    A route search asks this at every step, face and edge, and the providers behind it (hand occupancy among them)
    are costly; a candidate pass or pure frame shares the answer for one unchanged creature, as flight capability
    does. The held actor keeps its identity alive. Outside a pass or frame every call computes afresh.
    """
    from .read_queries import shared_query
    from .space import point
    from .movement_speeds import grant_basis

    def held():
        with grant_basis(engine, actor):
            return actor, _profile(engine, actor)
    return shared_query(engine, ('roof_movement.profile', id(actor), point(actor.position)), held)[1]


def _profile(engine, actor):
    """Recorded capabilities, with the passive traits' climb grant and climb_capability rows.

    Condition data, that grant and those rows carry climb_speed_ft, climb_without_check, climbing_disabled,
    climb_physical_disabled (physical grips only, preserving virtual walls),
    climb_check_abilities (STR/DEX), climb_check_modes (Advantage/Disadvantage)
    and, for an owned ability that opens a Strength/Dexterity choice,
    climb_check_choice_name (a readable ability name) and
    climb_check_choice_source (its source id). No ability name is interpreted by
    the movement engine; the readable name is only shown to the player.
    """
    from . import carry
    from .source_compilation import climb_capabilities, movement_speed_grant
    without_check = disabled = ceiling = virtual_wall = virtual_hold = physical_disabled = False
    as_difficult_ground = False
    abilities, modes = {'STR'}, set()
    choice_name, choice_source = '', ''
    hold_condition = hold_label = hold_source = ''
    hold_turns = 0
    rows = [{**condition.data, **(condition.data.get('rule') or {})} for condition in actor.conditions.values()]  # its own, and those of the areas it is in
    grant = movement_speed_grant(engine, actor)
    if grant is not None:
        rows.append(grant)
    rows.extend(climb_capabilities(engine, actor))
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('Climbing providers must return a capability dictionary')
        value = row.get('climb_speed_ft', 0)
        if type(value) is not int or value < 0:
            raise ValueError('Climb Speed must be nonnegative integer feet')
        without_check |= bool(row.get('climb_without_check'))
        as_difficult_ground |= bool(row.get('climb_as_difficult_ground'))
        disabled |= bool(row.get('climbing_disabled'))
        physical_disabled |= bool(row.get('climb_physical_disabled'))
        ceiling |= bool(row.get('climb_ceiling'))
        virtual_wall |= bool(row.get('climb_virtual_wall'))
        virtual_hold |= bool(row.get('climb_hold_virtual'))
        hold_row_condition = row.get('climb_virtual_hold_condition', '')
        hold_row_turns = row.get('climb_virtual_hold_turns', 0)
        # The first provider's hold terms govern, as the choice name/source below
        # already do; a second virtual-wall provider never removes the first grip.
        if hold_row_condition and type(hold_row_turns) is int and hold_row_turns > 0 and not hold_condition:
            hold_condition, hold_label = hold_row_condition, str(row.get('climb_virtual_hold_label') or '')
            hold_source = str(row.get('climb_virtual_hold_source') or '')
            hold_turns = hold_row_turns
        offered = row.get('climb_check_abilities', ())
        check_modes = row.get('climb_check_modes', ())
        if (not isinstance(offered, (tuple, list)) or any(value not in {'STR', 'DEX'} for value in offered)
                or not isinstance(check_modes, (tuple, list))
                or any(value not in {'ADVANTAGE', 'DISADVANTAGE'} for value in check_modes)):
            raise ValueError('Climbing checks require STR/DEX choices and valid Advantage/Disadvantage modes')
        for key in ('climb_check_choice_name', 'climb_check_choice_source'):
            text = row.get(key, '')
            if text and not isinstance(text, str):
                raise ValueError('Climbing choice provenance must be strings')
        abilities.update(offered)
        modes.update(check_modes)
        choice_name = choice_name or str(row.get('climb_check_choice_name') or '')
        choice_source = choice_source or str(row.get('climb_check_choice_source') or '')
    from .movement_speeds import speed as mode_speed
    scope = route_capability(engine, actor)
    speed = mode_speed(engine, actor, 'climb', native=actor.climb_speed_ft, rows=rows,
                       route_speed=scope[2] if scope is not None else 0)
    if scope is not None:
        speed = max(speed, carry.speed_limit(engine, actor, scope[2]))
    walkway = not virtual_wall and bool(walkways(engine))
    virtual_wall |= walkway
    held = bool(virtual_wall and hold_condition
                and any(condition.condition_id == hold_condition for condition in actor.conditions.values()))
    return Climbing(speed, without_check, disabled,
                    tuple(value for value in ('STR', 'DEX') if value in abilities), tuple(sorted(modes)),
                    choice_name, choice_source, ceiling, virtual_wall, virtual_hold or held,
                    physical_disabled, as_difficult_ground, hold_condition, hold_turns, hold_label, hold_source, walkway)


def hold_virtual_wall(engine, actor, path):
    """Record a chosen climb into the air as a held grip, for the data row's length.

    One generic rule for every virtual-wall capability that names a hold
    condition and a positive length in owner turns: a route that leaves the
    ground (any square on it above the ground) records that condition on the
    climber before the first step, expiring at the end of the owner's
    ``climb_virtual_hold_turns``-th turn end after the climb -- with length 1,
    the end of the turn in progress when the climb is made on the owner's own
    turn, or of the owner's next turn when it is made off-turn. Without a
    named condition/length the capability confers no hold, and falling
    settles the climber as it settles anyone unsupported. The expiry itself
    is the engine's END_OF_SOURCE_TURN_AT:<N> clock (gate2_engine); when it
    comes down at a turn end, the ordinary condition-removal settlement in
    _append_event drops anyone the grip was keeping aloft.
    """
    capability = profile(engine, actor)
    if (not capability.virtual_wall or not capability.virtual_hold_condition
            or capability.virtual_hold_turns <= 0
            or not any(getattr(square, 'z', 0) for square in path)):
        return
    boundary = (actor.turns_started + capability.virtual_hold_turns - 1
                + int(engine.state.current_actor_id != actor.entity_id))
    engine._apply_condition(actor, capability.virtual_hold_condition, capability.virtual_hold_source or 'system:combat.climbing',
                            actor.entity_id, expires_on=f'END_OF_SOURCE_TURN_AT:{boundary}',
                            data={'label': capability.virtual_hold_label})


def eligible(engine, actor):
    """One posture/capability gate for climbing menus, quotes and execution."""
    # A scoped rope/ladder route supplies its own handholds for exactly that route (climb_route_capability).
    from .movement_speeds import can_move
    aided = route_capability(engine, actor) is not None
    if ((not surfaces(engine, actor) and not profile(engine, actor).virtual_wall and not aided) or not actor.active or actor.current_hp <= 0
            or not can_move(engine, actor) or profile(engine, actor).disabled):
        return False
    from .typed_executor import condition_rules
    return (not engine._has_condition(actor, 'condition:core.prone')
            and not engine._has_condition(actor, 'condition:typed.prone')
            and not any(row.get('no_actions') or row.get('speed_zero') or row.get('ends_on_stand_up')
                        for row in condition_rules(actor, engine=engine)))


class Square(NamedTuple):
    """What one square offers a climber."""
    ground: bool  # it carries the creature
    face: bool  # a real wall, ledge or ceiling is in reach
    walkway: bool  # a raised structure carries it


class Climber:
    """One creature's steps up, down and along walls, from one unchanged state.

    What depends only on the creature is read once and what depends on a square once per square, so a search over
    many steps and a single executed step go by the same rules.
    """

    def __init__(self, engine, actor):
        self.engine, self.actor, self.squares = engine, actor, {}

    @cached_property
    def own(self):
        return profile(self.engine, self.actor)

    @cached_property
    def eligible(self):
        return eligible(self.engine, self.actor)

    @cached_property
    def can_ascend(self):
        from .flight import profile as flight_profile
        return flight_profile(self.engine, self.actor).can_ascend

    @cached_property
    def aided(self):
        """The steps of a chosen rope or ladder route, which supplies the handholds itself."""
        scope = route_capability(self.engine, self.actor)
        return frozenset(zip(scope[1], scope[1][1:])) if scope is not None else frozenset()

    @cached_property
    def sure_footed(self):
        from .motion import ignores_difficult
        return ignores_difficult(self.engine, self.actor)

    def square(self, at):
        key = point(at)
        found = self.squares.get(key)
        if found is None:
            from .falling import supported
            found = self.squares[key] = Square(supported(self.engine, self.actor, at),
                bool(faces(self.engine, self.actor, at, include_virtual=False)), on_walkway(self.engine, at))
        return found

    def climbs(self, previous, destination):
        """Whether a step is climbed. A level supported approach is walked, at walking Speed and with walking surcharges.

        Leaving or regaining a grip uses the climbing allowance, including the
        level lip step onto a roof. A Climb Speed cannot pay for a long ground walk.
        """
        return previous.z != destination.z or not (self.square(previous).ground and self.square(destination).ground)

    def holds(self, previous, destination):
        """The creature has ground or a grip at both ends of this step; whether its body fits is ``step_allowed``'s question."""
        rises = previous.z != destination.z
        if not self.eligible or destination.z > previous.z and not self.can_ascend:
            return False
        before, after, air = self.square(previous), self.square(destination), self.own.virtual_wall
        if self.own.walkway and destination.z and not after.walkway:
            return False
        if (previous, destination) in self.aided:
            return True
        if rises:  # climb the face, then step onto the top; no diagonal wall clipping
            return air or previous.x == destination.x and previous.y == destination.y and before.face and after.face
        return air or (before.ground or before.face) and (after.ground or after.face)

    def extra(self, previous, destination):
        """How many times over a climbed step costs its length again."""
        before, after = self.square(previous), self.square(destination)
        if before.walkway and after.walkway or self.own.walkway and previous.z == destination.z == 0:
            return 0  # up a ramp or a stair is a walk
        if self.own.virtual_wall and not (before.face and after.face):
            return 0 if self.sure_footed else 1
        return int(not self.own.speed_ft and (previous.z != destination.z or not before.ground and not after.ground))


def max_remaining(engine, actor):
    """Maximum shared allowance for a route that mixes walking and climbing."""
    from .flight import remaining
    walking = remaining(engine, actor, 'walk')
    return max(walking, remaining(engine, actor, 'climb')) if eligible(engine, actor) else walking


def step_remaining(engine, actor, previous, destination):
    """Remaining allowance for this actual edge, after already executed steps."""
    from .flight import edge_allowance
    return edge_allowance(engine, actor, previous, destination, 'climb')


def faces(engine, actor, at, *, include_virtual=True):
    """Live solid building faces within a cardinal handhold of the footprint.

    The sealed roof stays after a wall is destroyed; the destroyed wall no
    longer supplies handholds. An opening is not an invisible climbing ladder.
    At the eave, a solid roof lip can bridge the final five-foot grid step
    above a real wall. It cannot bridge a taller gap or replace a missing wall.
    """
    virtual = include_virtual and profile(engine, actor).virtual_wall
    if profile(engine, actor).physical_disabled:
        if virtual:
            from types import SimpleNamespace
            return (SimpleNamespace(id='virtual-wall', climb_check='none'),)
        return ()
    found = {}
    extra = [row for row in surfaces(engine, actor) if isinstance(row, ClimbSurface)]
    if profile(engine, actor).ceiling:
        # A ceiling grip touches the slab from below, never its top. The same
        # footprint volume is used by slab collision and route admission.
        top = (max(p[2] for p in engine._actor_volume(actor, at)) + 1) * 5
        for x, y in engine._actor_cells(actor, at):
            roof = engine.grid.roof_at(x, y)
            if roof is not None and roof.solid_at(x, y) and top == roof.walk_ft:
                found[roof.id] = roof
    for x, y in engine._actor_cells(actor, at):
        for dx, dy in ((-1, 0), (0, -1), (0, 1), (1, 0)):
            nx, ny = x + dx, y + dy
            for surface in extra:
                if (nx, ny) in surface.cells and surface.bottom_ft <= at.z * 5 <= surface.walk_ft:
                    found[surface.id] = surface
            roof = engine.grid.roof_at(nx, ny)
            if roof is None or at.z * 5 > roof.walk_ft:
                continue
            z = min(at.z, roof.walk_ft // 5 - 1)
            wall = engine.grid.terrain_at((nx, ny, z), 'BLOCKED')
            lip = (z == roof.walk_ft // 5 - 1 and z > 0 and roof.solid_at(nx, ny)
                   and engine.grid.terrain_at((nx, ny, z - 1), 'BLOCKED'))
            if wall or lip:
                found[roof.id] = roof
    physical = tuple(found[key] for key in sorted(found))
    if physical or not virtual:
        return physical
    # Optional air does not replace a real wall's checks or Climb Speed pricing.
    from types import SimpleNamespace
    return (SimpleNamespace(id='virtual-wall', climb_check='none'),)


def can_hold(engine, actor, at=None):
    """A recorded grip survives turns while the face and the creature allow it."""
    at = at or actor.position
    if not actor.climbing or not eligible(engine, actor):
        return False
    return bool(faces(engine, actor, at, include_virtual=profile(engine, actor).virtual_hold))


def step_allowed(engine, actor, previous, destination, *, observed=False, occupied=None):
    from .creature_passage import volume_geometry
    return (Climber(engine, actor).holds(previous, destination)
            and engine.grid.volume_step_legal(previous, destination, footprint=engine._footprint(actor),
                occupied_cells=occupied if occupied is not None else volume_geometry(engine, actor, observed=observed)[0]))


def valid_climb(engine, actor, path):
    from .falling import supported
    scope = route_capability(engine, actor)
    if scope is not None and tuple(path) == scope[1]:
        return eligible(engine, actor)
    if (not eligible(engine, actor) or not path
            or (not supported(engine, actor, path[0]) and not can_hold(engine, actor))):
        return False
    return any(map(Climber(engine, actor).climbs, path, path[1:])) or actor.climbing


def routes(engine, actor, path_selector=None, *, grant_ft=None):
    """Bounded native climb routes, retaining only routes that actually climb.

    Equal-cost alternatives are retained in a predecessor DAG and offered to the
    same native route selector the other movement searches use, so the safer of
    two equally short climb approaches wins here too.
    """
    from . import flight
    from .falling import supported
    from .voluntary_movement import approach_bar
    if (not eligible(engine, actor)
            or (not supported(engine, actor) and not can_hold(engine, actor))):
        return {}
    travel = flight.Steps(engine, actor)
    allowance, edge_limit = flight.route_limits(engine, actor, 'climb', grant_ft, steps=travel)
    if allowance < engine.grid.square_size_ft:
        return {}
    from .passage_routes import reachable as receipt_routes
    limited = receipt_routes(engine, actor, allowance, 'climb',
                             path_selector=path_selector, edge_limit=edge_limit)
    if limited is not None:
        return limited
    start = (*point(actor.position), bool(actor.climbing))
    costs, parents, predecessors, positions = {start: 0}, {}, {}, {start[:3]: actor.position}
    queue = [(0, start)]
    virtual = profile(engine, actor).virtual_wall
    ceiling = max((roof.walk_ft // 5 for roof in surfaces(engine, actor)), default=0)
    if virtual:
        air = actor.position.z + allowance // engine.grid.square_size_ft
        from . import candidate_knowledge
        if candidate_knowledge.active(engine):
            from .flight_decision import highest_useful
            air = min(air, highest_useful(engine, actor))
        ceiling = max(ceiling, air)
    bar = approach_bar(engine, actor)
    # Read-only search: this mover's occupancy and passage cost are fixed for every edge, so price them once.
    from .creature_passage import geometry, volume_geometry
    from .motion import repriced
    occupied = volume_geometry(engine, actor, observed=True)[0]
    with repriced(engine, actor):
        passage_difficult = volume_geometry(engine, actor)[1]
    difficult = engine._hostile_difficult_cells(actor) | geometry(engine, actor, observed=True)[2]
    offsets = tuple((x, y, 0) for x in (-1, 0, 1) for y in (-1, 0, 1) if x or y) + ((0, 0, -1), (0, 0, 1))
    if virtual:
        offsets = tuple((x, y, z) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1) if x or y or z)
    foot = engine.grid.square_size_ft
    reach = len({x for x, y in engine._actor_cells(actor, actor.position)})
    boxes = [(min(x for x, y in roof.cells) - reach, max(x for x, y in roof.cells) + reach,
              min(y for x, y in roof.cells) - reach, max(y for x, y in roof.cells) + reach)
             for roof in surfaces(engine, actor) if roof.cells]

    def squares_to_a_face(x, y):
        return min(max(left - x, x - right, top - y, y - bottom, 0) for left, right, top, bottom in boxes)
    def position(cell):
        key = cell[:3]
        if key not in positions:
            positions[key] = Position(x=key[0], y=key[1], z=key[2])
        return positions[key]
    footprint = engine._footprint(actor)
    corners = {offset: tuple(side for side in product(*({0, n} for n in offset)) if any(side) and side != offset) for offset in offsets}
    legal, steps = {}, {}

    def fits(xyz):
        if xyz not in legal:
            legal[xyz] = 0 <= xyz[2] <= ceiling and engine.grid.volume_legal(xyz, footprint=footprint, occupied_cells=occupied)
        return legal[xyz]

    # What a step takes from the square it leaves; two squares alike in this share their steps into a third. A single
    # square's own ground is all a small creature enters; a route's own aid and a price for coming nearer go by the exact step.
    travel.difficult, travel.passage_difficult = difficult, passage_difficult
    climber = travel.climber
    exact = bool(climber.aided) or travel.nearness

    def step(here, there, offset):
        """(whether it climbs, its price, how much movement may be spent by its end), or None where there is no hold."""
        a, b = position(here), position(there)
        key = (there, climber.square(a), not a.z, here if exact else None, offset if reach > 1 else offset[2] != 0)
        if key not in steps:
            steps[key] = ((climber.climbs(a, b), travel.cost(a, b, 'climb'), edge_limit(a, b))
                          if climber.holds(a, b) else None)
        return steps[key]
    with repriced(engine, actor):
        while queue:
            spent, cell = heapq.heappop(queue)
            if spent != costs[cell] or spent >= allowance:
                continue
            here = cell[:3]
            for offset in offsets:
                there = (here[0] + offset[0], here[1] + offset[1], here[2] + offset[2])
                if not fits(there):
                    continue
                if not cell[3] and not virtual and spent + foot * (1 + squares_to_a_face(*there[:2])) > allowance:
                    continue  # still on the ground, and from there no wall is in reach
                found = step(here, there, offset)
                if found is None:
                    continue
                climbs, price, limit = found
                nxt, cost = (*there, cell[3] or climbs), spent + price
                if (cost > limit or costs.get(nxt, cost) < cost
                        or not all(fits((here[0] + x, here[1] + y, here[2] + z)) for x, y, z in corners[offset])
                        or offset[2] and engine.grid.roof_step_blocked(here, there, footprint)
                        or bar is not None and bar(position(here), position(there)) is not None):
                    continue
                if costs.get(nxt) == cost:
                    predecessors[nxt].add(cell)
                else:
                    costs[nxt], parents[nxt], predecessors[nxt] = cost, cell, {cell}
                    heapq.heappush(queue, (cost, nxt))
    from types import MappingProxyType
    selected = path_selector(start, MappingProxyType({cell: frozenset(rows) for cell, rows in predecessors.items()}),
                             MappingProxyType(costs), MappingProxyType(parents)) if path_selector else {}
    from .creature_passage import endpoint_volumes
    occupied = endpoint_volumes(engine, actor, observed=True)
    result = {}
    for cell in sorted(parents):
        at = position(cell)
        if not cell[3] or at == actor.position or not engine.grid.volume_legal(at, footprint=engine._footprint(actor), occupied_cells=occupied):
            continue
        chain = [cell]
        while chain[-1] != start:
            chain.append(parents[chain[-1]])
        if cell in selected:
            chosen = selected[cell]
            if chosen[0] != start or chosen[-1] != cell or any(a not in predecessors.get(b, ()) for a, b in zip(chosen, chosen[1:])):
                raise ValueError('Route selection must use an equal-cost native path')
            chain = list(reversed(chosen))
        path = tuple(position(c) for c in reversed(chain))
        result[at] = (path, costs[cell], 'climb')
    return result


def valid_drop(engine, actor, path):
    """A deliberate jump down walks to an edge; falling owns the descent."""
    from .falling import supported
    return (len(path) >= 2 and all(p.z == path[0].z for p in path)
            and all(supported(engine, actor, p) for p in path[:-1])
            and not supported(engine, actor, path[-1]) and path[-1].z > 0)


def needs_check(engine, actor, previous, destination):
    """Only an actual marked climbing edge uses the route's one check."""
    if profile(engine, actor).without_check or not Climber(engine, actor).climbs(previous, destination):
        return False
    rows = faces(engine, actor, destination) or faces(engine, actor, previous)
    return any(row.climb_check != 'none' for row in rows)


def _check_ability(engine, actor, capability, intent, bonuses):
    if len(capability.check_abilities) == 1:
        return capability.check_abilities[0]
    from .needle import ask, answered, answerable, checkpoint_id
    intent = intent or getattr(engine, '_active_intent', None)
    if intent is None:
        raise ValueError('A climbing ability choice requires a recorded movement intent')
    checkpoint = checkpoint_id(engine, 'CLIMB_ABILITY', actor.entity_id)
    choice = 'choice:needle.climbing.ability'
    automatic = not answerable(engine, actor)
    # The owning ability (when a provider named one) is shown to the player, and the
    # climber is carried as the affected creature, so the table's question can say
    # whose ability opens the choice and who it applies to.
    ability_name = capability.check_choice_name or 'Climbing ability'
    selected = ask(engine, intent, checkpoint, actor, choice, list(capability.check_abilities),
        labels={ability: f'{"Strength" if ability == "STR" else "Dexterity"} (Athletics) {bonuses[ability]:+d}'
                for ability in capability.check_abilities},
        preferred=sorted(capability.check_abilities, key=lambda ability: (-bonuses[ability], ability)),
        automatic=automatic, allow_decline=False, target_id=actor.entity_id,
        name=ability_name, feature_id=capability.check_choice_source,
        prompt=(f'{ability_name} lets {actor.display_name} choose Strength or Dexterity for this climbing '
                'Athletics check.' if capability.check_choice_name
                else f'{actor.display_name} chooses Strength or Dexterity for this climbing Athletics check.'),
        prompt_context={'source_definition_id': 'system:combat.climbing', 'action_name': 'Climbing check',
                        'action_actor_id': actor.entity_id})
    if (not automatic and not answered(engine, checkpoint, actor, choice)) or len(selected) != 1:
        raise ValueError('Choose the ability for this climbing check before continuing')
    return selected[0]


def climb_check(engine, actor, previous, destination, intent):
    """Check once per chosen climbing route, after normal movement reactions.

    A failed attempt spends this step's movement and keeps the previous grip.
    This failure-cost convention prevents free repeated attempts in one turn.
    """
    if not needs_check(engine, actor, previous, destination):
        return True
    from .ability_checks import skill_bonus
    from .typed_executor import Context, check_modes
    from .gate2_runtime_models import ActionDefinition, EconomyKind
    from .roll_checkpoints import floored
    from .typed_executor import _exhaustion_check_penalty
    from .roll_checkpoints import rewrite_d20
    source = 'system:combat.climbing'
    capability = profile(engine, actor)
    strength_modifier = (actor.strength_score - 10) // 2
    base = skill_bonus(engine, actor, 'Athletics', strength_modifier)
    bonuses = {'STR': base, 'DEX': base + (actor.dexterity_score - 10) // 2 - strength_modifier}
    ability = _check_ability(engine, actor, capability, intent, bonuses)
    bonus = bonuses[ability]
    # An ordinary check has its own provenance. Do not borrow a weapon/spell
    # action merely to obtain a Context: scoped bonuses must see this check.
    typed = {'source': source, 'numbers': {'pb': actor.proficiency_bonus,
             'ability_mods': {'STR': strength_modifier, 'DEX': (actor.dexterity_score - 10) // 2}},
             'effects': [{'type': 'ability_check', 'ability': ability, 'skill': 'Athletics',
                          'hazards': ['climbing']}]}
    action = ActionDefinition(source_definition_id=source, display_name='Climbing check',
                              owner_id=actor.entity_id, economy=EconomyKind.NONE,
                              resolution_kind='CHECK', target_kind='SELF', parameters={'typed': typed})
    context = Context(engine, actor, action, intent, typed, [actor], actor)
    value = _exhaustion_check_penalty(context, actor)
    if value is not None:
        if type(value) is not int:
            raise ValueError('Check bonuses must be integer modifiers')
        bonus += value
    modes = check_modes(actor, ability, 'Athletics', engine=engine, hazards=('climbing',))
    modes.update(capability.check_modes)
    mode = next(iter(modes)) if len(modes) == 1 else 'NORMAL'
    with engine.d20_scope({'kind': 'check', 'actor_id': actor.entity_id, 'source_id': source,
                          'source_actor_id': actor.entity_id, 'ability': ability, 'skill': 'Athletics', 'dc': 15}):
        roll = engine.roller.raw_d20(modifier=bonus, actor_id=actor.entity_id, reason=f'CHECK:{source}:Athletics', mode=mode)
        roll = rewrite_d20(engine, roll)
        roll = floored(engine, actor, roll, 15)
    engine._record_roll(roll)
    success = roll.total >= 15
    engine._append_event('CHECK_ROLLED', source, actor_id=actor.entity_id,
        payload={'actor': roll.model_dump(mode='json'), 'dc': 15, 'success': success, 'check': 'Athletics', 'ability': ability,
                 'log': f'{actor.display_name} attempts the difficult climb (Athletics DC 15): ' + ('success.' if success else 'no progress; movement for the attempt is spent.')})
    return success
