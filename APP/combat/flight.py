"""Native flight capabilities and shared movement accounting.

Ability owners grant flat, recorded condition data. The engine owns geometry, movement payment, opportunity attacks and falls.
Zero/default capabilities do not change ground movement or serialized saves.
"""
from dataclasses import dataclass
from functools import cached_property
import heapq
from typing import Any
from itertools import product, combinations

from . import phasing
from .gate2_runtime_models import Position
from .space import heights, point, room, touching
from .read_queries import memo, pure, shared_query
from .passage_routes import Reachability, Resources, extend_cost, path_cost, reachable as receipt_routes
from .creature_passage import geometry, own_grid
from .movement_costs import approach_surcharge, area_toll, elevation_surcharge, nearness_priced, surcharge
from .movement_speeds import grant_basis, has_swim_speed
from .posture import walking_extra
from .roof_movement import Climber, profile as climbing_profile, step_allowed as climb_step
from .spatial_areas import difficult_at
from .swimming import in_water, surcharge as swimming_surcharge
from .zones import current_inside_grants


@dataclass(frozen=True)
class Profile:
    speed_ft: int = 0
    hover: bool = False
    suspended: bool = False
    can_ascend: bool = True


@pure
def profile(engine, actor, *, excluding_conditions=()):
    """Query flight while optionally excluding selected recorded condition data.

    Lifecycle consumers can check for independent support before removing their
    own receipt, since a removal event immediately settles unsupported falls.
    One call shares pure zone/perception answers between its condition and
    provider checks. Standalone frames end on return; nested callers retain
    their existing pure scope.

    Within one read-only query frame the capability of one unchanged projected
    creature is shared by all its squares (flight promotion asks for every route
    endpoint and waypoint); only what the areas there forbid is asked per square.
    Held objects keep their identity alive; outside a frame, or after a recorded
    change, every call computes afresh. This query does not mutate the actor. Native flight, provider answers and
    effective-speed restrictions remain authoritative.
    """

    excluded = frozenset(excluding_conditions)
    # The effective Speed restriction below is re-read live.
    def capability():
        with grant_basis(engine, actor):
            return _capability(engine, actor, excluded)
    speed, hover, suspended, disabled, cannot_ascend, wing_grant = shared_query(
        engine, ('flight_capability', id(actor), excluded), capability, refs=(actor,))
    if disabled:
        return Profile(0, False, False, not cannot_ascend)
    # Powerful Wings' Hover is "while you have a Fly Speed through your own
    # wings": it lapses with that Fly Speed, whether a recorded row zeroes it or
    # the creature's effective Speed is 0. A native Hover trait answers
    # actor.hover above and keeps the engine's general rule that Hover survives
    # a zeroed Fly Speed (tests/test_auto67_gravity.py).
    if wing_grant and speed > 0 and not hover:
        with grant_basis(engine, actor):
            hover = engine._effective_speed(actor) > 0
    if actor.active and _grounded_here(engine, actor, hover):
        return Profile(0, False, False, not cannot_ascend)
    return Profile(speed, hover, suspended, not cannot_ascend)


def _grounded_here(engine, actor, hovers):
    """Whether an area it is in forbids it to fly (rule ``flight_disabled``; with ``flight_disabled_unless_hover`` only a creature
    that cannot Hover). Asked for the square it occupies, so a projected creature answers for where it would land, not for where
    the saved condition was synced."""
    return any(not (hovers and row["rule"].get("flight_disabled_unless_hover"))
               for _zone, row in current_inside_grants(engine, actor, "flight_disabled").values())


def _capability(engine, actor, excluded):
    hover = actor.hover
    suspended = disabled = cannot_ascend = wing_grant = False
    # Independent support: a named condition the caller is about to remove must not
    # count as support for itself.
    from .source_compilation import _traits, speed_grants

    rows = [condition.data for iid, condition in actor.conditions.items() if iid not in excluded]
    rows += speed_grants(engine, actor, ("fly",))
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("flight providers must return a capability dictionary")
        amount = row.get("fly_speed_ft", 0)
        if type(amount) is not int or amount < 0:
            raise ValueError("Fly Speed must be nonnegative integer feet")
        hover |= bool(row.get("flight_hover", 0))
        rule = row.get("rule") or {}  # "It cannot fly": the word on a condition's rule; "unless it can Hover" is an area's (_grounded_here)
        suspended |= bool(row.get("flight_suspended", 0) or rule.get("flight_suspended"))  # held aloft
        disabled |= bool(row.get("flight_disabled", 0) or rule.get("flight_disabled") and not rule.get("flight_disabled_unless_hover"))
        cannot_ascend |= bool(row.get("cannot_gain_altitude", 0))
    from .movement_speeds import speed as mode_speed
    speed = mode_speed(engine, actor, 'fly', native=actor.fly_speed_ft, rows=rows)
    if any(_traits(engine, actor, "hover_with_wings")):
        from .physiology import trait
        wing_grant = (actor.fly_speed_ft > 0 and trait(actor, 'physical_wings') is True) or any(
            row.get('physical_wings') == 1 and row.get('fly_speed_ft', 0) > 0 for row in rows)
    return speed, hover, suspended, disabled, cannot_ascend, wing_grant


def dash_count(actor):
    # Existing native flags also cover a Dash taken before gaining flight.
    native = int(bool(actor.turn_flags.get("dash_used"))) + int(bool(actor.turn_flags.get("stomping_step_dash")))
    return max(native, int(actor.turn_flags.get("flight_native_dashes", 0))) + int(actor.turn_flags.get("flight_typed_dashes", 0))


def _walking_pool(engine, actor, available):
    from .movement_speeds import speed as mode_speed
    # A keyed stop can arrive mid-route, after the turn granted its feet. The
    # unspent shared pool still funds other modes, but this mode cannot use it.
    return 0 if available > 0 and mode_speed(engine, actor, 'walk').keyed_zero else available


def _independent_speed(engine, actor, mode):
    """Return None when this mode uses the walking pool, 0 when it is stopped."""
    if mode not in {'fly', 'climb', 'swim', 'burrow'}:
        return None
    from .movement_speeds import speed as mode_speed
    speed = mode_speed(engine, actor, mode)
    # An existing Swim Speed (even at zero) and Fly never borrow from Walk.
    # Ordinary climbing can borrow, but not past a keyed stop.
    if (speed > 0 or mode == 'fly' or getattr(speed, 'keyed_zero', False)
            or (mode == 'swim' and has_swim_speed(engine, actor))):
        return speed
    return None


def allowance(engine, actor, mode, grant_ft=None):
    """A separate grant replaces the pool, not the mode's live admission."""
    mode = _medium_payer(engine, actor, mode)
    if grant_ft is None:
        return remaining(engine, actor, mode)
    if grant_ft <= 0:
        return 0
    speed = _independent_speed(engine, actor, mode)
    if speed is not None:
        return grant_ft if speed > 0 else 0
    if mode in {'walk', 'jump_down'}:
        return grant_ft if engine._effective_speed(actor) > 0 else 0
    if mode == 'impulse':
        return grant_ft  # the grant supplies its own scoped movement capability
    return _walking_pool(engine, actor, grant_ft)


def route_limits(engine, actor, mode, grant_ft=None, *, steps=None):
    """Return a search ceiling and, for mixed routes, a cumulative per-edge limit.

    The largest usable pool bounds the search, not the price of any particular
    edge. The edge limit is a read-only snapshot for one search; settlement
    rechecks the same paying mode with the mover's live allowance.
    """
    modes = {_medium_payer(engine, actor, mode)}
    if mode == 'climb':
        modes.add('walk')
    if 'walk' in modes and engine.grid.terrain_spans.get('WATER') and has_swim_speed(engine, actor):
        modes.add('swim')
    allowances = {step: allowance(engine, actor, step, grant_ft) for step in modes}

    steps = steps or Steps(engine, actor)

    def limit(previous, destination):
        return allowances[steps.pool(previous, destination, mode)]

    return max(allowances.values()), limit if len(modes) > 1 else None


def remaining(engine, actor, mode="walk"):
    overrun = int(actor.turn_flags.get("flight_movement_overrun_ft", 0))
    available = actor.movement_remaining_ft - overrun
    speed = _independent_speed(engine, actor, mode)
    if speed is not None:
        if speed <= 0:
            return 0
        # The walking allowance was granted before later Speed changes. Never
        # subtract today's walking Speed from yesterday's granted allowance.
        basis = actor.speed_ft * (1 + dash_count(actor)) + int(actor.turn_flags.get("movement_allowance_adjustment_ft", 0))
        available += speed * (1 + dash_count(actor)) - basis
    else:
        available = _walking_pool(engine, actor, available)
        if mode in {'climb', 'swim', 'burrow'}:
            return max(0, available)
    from .movement_budget import limit
    return max(0, limit(engine, actor, available))


def edge_allowance(engine, actor, previous, destination, mode, grant_ft=None):
    """Live allowance for the next edge."""
    step = edge_mode(engine, actor, previous, destination, mode)
    return allowance(engine, actor, step, grant_ft)


def path_limits(engine, actor, path, mode, *, grant_ft=None):
    """Pure cumulative cost ceiling at each edge: an edge's mode owns the pool."""
    allowances = {}
    for previous, destination in zip(path, path[1:]):
        step = edge_mode(engine, actor, previous, destination, mode)
        if step not in allowances:
            allowances[step] = allowance(engine, actor, step, grant_ft)
        yield allowances[step]


def spend(actor, amount):
    """Spend one shared allowance; remember flight spent beyond walking capacity."""
    excess = max(0, amount - actor.movement_remaining_ft)
    actor.movement_remaining_ft = max(0, actor.movement_remaining_ft - amount)
    if excess:
        actor.turn_flags["flight_movement_overrun_ft"] = int(actor.turn_flags.get("flight_movement_overrun_ft", 0)) + excess


@dataclass(frozen=True)
class Budget:
    """What movement a creature has left this turn, over every mode it can use.

    ``available_ft`` is the most it can still travel: 0 when it lacks support, a climbing hold
    and Fly Speed, or its Speed is 0, however much allowance remains. ``allowance_ft`` is what the shared
    allowance still allows it, ignoring where it is and what its Speed is, so it exceeds
    ``available_ft`` only while some other bar to moving is in force. ``granted_ft`` is what the
    turn granted it to begin with, so :attr:`spent` can tell movement that is gone because it was
    used from movement that was never there.
    """

    available_ft: int
    allowance_ft: int
    granted_ft: int

    @property
    def spent(self) -> bool:
        """Whether its movement is gone because it used it, not because it cannot move."""
        return self.available_ft <= 0 and self.allowance_ft <= 0 and self.granted_ft > 0


@pure
def _medium_budget(engine, actor, available):
    """Count a medium's allowance only if it can pay for a live first step."""
    media = {mode: remaining(engine, actor, mode) for mode in ('swim', 'burrow')}
    largest = max(media.values())
    if largest <= available:
        return available

    from .gate2_grid import NEIGHBORS
    start = actor.position
    for dx, dy in NEIGHBORS:
        if not engine.grid.in_bounds((start.x + dx, start.y + dy)):
            continue
        destination = Position(x=start.x + dx, y=start.y + dy, z=start.z)
        feet = media.get(edge_mode(engine, actor, start, destination, 'walk'), 0)
        if feet > available and step_allowed(engine, actor, start, destination, mode='walk'):
            available = feet
            if available == largest:
                break
    return available


def budget(engine, actor) -> Budget:
    """Movement a creature can still spend this turn, over every mode it is in a position to use.

    Walking and flight draw on one allowance, so the two budgets are alternatives rather than a
    sum: :func:`reachable` keeps offering ground routes once flight is exhausted, and a creature
    whose Fly Speed is slower than its walking Speed spends its walking pool instead. A creature
    without ground or solid terrain support can fly or use an eligible recorded climbing hold,
    including a virtual wall without roofs. One whose Speed is 0 cannot move at all.
    Supported elevated creatures retain their walking pool. Swim and Burrow
    count when a legal first step would use that mode. The single contract
    behind a printed "reduce its remaining movement" outcome: the gate that offers it, the
    reduction itself and the line the table logs afterwards all read this. Used by Chains'
    ``chains_counter_success``.
    """
    walking, flying = remaining(engine, actor, "walk"), remaining(engine, actor, "fly")
    allowance = max(walking, flying)
    from .falling import supported
    supported_here = supported(engine, actor)
    available = allowance if supported_here else flying
    from .roof_movement import can_hold, eligible, faces
    if engine.grid.roof_surfaces or eligible(engine, actor):
        climbing = remaining(engine, actor, 'climb')
        allowance = max(allowance, climbing)
        if can_hold(engine, actor) or (supported_here and eligible(engine, actor) and faces(engine, actor, actor.position)):
            available = max(available, climbing)
    available = _medium_budget(engine, actor, available)
    allowance = max(allowance, available)
    from .movement_speeds import can_move
    if not can_move(engine, actor):
        available = 0
    granted = actor.speed_ft * (1 + dash_count(actor)) + int(actor.turn_flags.get("movement_allowance_adjustment_ft", 0))
    return Budget(available, allowance, max(0, granted))


def restrict(engine, actor, feet):
    """Take ``feet`` off what the creature can actually still move this turn.

    Flight draws from the same allowance: :func:`remaining` reports the walking pool less the
    flight overrun, plus the difference between the flying and walking allowances. Changing
    ``movement_remaining_ft`` alone therefore cannot reach the feet a flyer has left beyond its
    walking Speed, so the remainder is taken from the overrun instead. The request is priced
    against :func:`budget`, so a flyer slower than it walks can still lose walking feet even once
    its flight is exhausted.

    Returns the feet actually removed, which is fewer than ``feet`` once the creature's budget is
    smaller than the request; zero when it cannot move at all. Used by printed "reduce its
    remaining movement" outcomes that a flyer can be subject to (Chains'
    ``chains_counter_success``).
    """
    wanted = min(int(feet or 0), budget(engine, actor).available_ft)
    if wanted <= 0:
        return 0
    overrun = int(actor.turn_flags.get("flight_movement_overrun_ft", 0))
    from_walking = min(wanted, max(0, actor.movement_remaining_ft - overrun))
    actor.movement_remaining_ft -= from_walking
    remainder = wanted - from_walking
    if remainder:
        # What was left was only in a flying or climbing allowance beyond walking.
        # The shared overrun removes those feet without granting any new movement mode.
        actor.turn_flags["flight_movement_overrun_ft"] = overrun + remainder
    return wanted


def begin_turn(engine, actor):
    """Capture nonstandard walking allowance in the recorded turn-start state."""
    adjustment = actor.movement_remaining_ft - actor.speed_ft
    if adjustment:
        actor.turn_flags["movement_allowance_adjustment_ft"] = adjustment


def dash(engine, actor, *, typed=False):
    from .gate2_engine import lose_hp
    for key, held in list(actor.conditions.items()):
        if amount := held.data.get("lost_on_dash"):
            engine._remove_condition_instance(actor, key, held.source_definition_id, expected=held)
            lose_hp(engine, actor, amount, held.source_definition_id)
    adjustment = engine._effective_speed(actor) - actor.speed_ft
    if adjustment:
        actor.turn_flags["movement_allowance_adjustment_ft"] = int(actor.turn_flags.get("movement_allowance_adjustment_ft", 0)) + adjustment
    # Typed Dash has no legacy flag, including when flight is granted later.
    if typed or profile(engine, actor).speed_ft:
        key = "flight_typed_dashes" if typed else "flight_native_dashes"
        actor.turn_flags[key] = int(actor.turn_flags.get(key, 0)) + 1
    if typed:
        # The reusable Dash subevent receipt: any typed Dash (a movement row a
        # feature buys, or a Dash-bound teleport a feature spends) is recorded
        # here, so a provider can observe "a Dash was granted by this source"
        # without relabelling the granting Action as a normal Action.
        engine._append_event("TYPED_DASH_GRANTED", f"movement:{actor.entity_id}", actor_id=actor.entity_id,
                             payload={"actor_id": actor.entity_id, "flight_typed_dashes":
                                      int(actor.turn_flags["flight_typed_dashes"])})


def dash_reach(engine, actor) -> int:
    """The distance one Dash could move this creature across the modes it owns.

    A Dash grants the creature its own Speed again in the mode it is taken
    in, so the printed "distance you could move through the Dash" is the
    largest Speed the creature actually owns right now: its walking effective
    Speed, or the Fly or Climb Speed when that is the mode it would move
    through (a flying creature's Dash moves it by its Fly Speed, not its
    walking one). Pure read: nothing is granted, spent or persisted."""

    best = engine._effective_speed(actor)
    flying = profile(engine, actor).speed_ft
    if flying:
        best = max(best, flying)
    climbing = climbing_profile(engine, actor).speed_ft
    if climbing:
        best = max(best, climbing)
    return max(0, best)


@pure
def checked_step(engine, actor, previous, destination, mode):
    """Price one legal step and return its ground stop restrictions. Ask again after reactions.

    A flight uses the same occupied volumes for passage and price. Ground terrain and
    ground stop restrictions play no part in it, even when it flies at height zero.
    """
    if mode == 'fly':
        from .creature_passage import volume_geometry
        occupied, passage = volume_geometry(engine, actor)
        difficult = end_blocked = None
    else:
        _, end_blocked, extra, _ = geometry(engine, actor)
        difficult = engine._hostile_difficult_cells(actor) | extra
        occupied = passage = None
    if not step_allowed(engine, actor, previous, destination, mode=mode, occupied=occupied):
        return None, end_blocked
    return step_cost(engine, actor, previous, destination, mode, difficult, passage_difficult=passage), end_blocked


def step_cost(engine, actor, previous, destination, mode="walk", difficult=None, *, passage_difficult=None):
    """Price the actual segment, including a high jump's walking approach.

    Jump routes contain level walking followed by vertical ascent. Both route
    quotes and native execution use this function; the route label alone must
    not exempt the approach from walking surcharges.

    An area-scoped nonmagical-Difficult-Terrain exemption is re-read at the
    mover's current square for this one step (combat/motion.py repriced), so a
    servant that leaves its area pays and one that enters it does not.

    ``difficult`` is the caller's ground-difficult set (searches pass theirs
    once); ``None`` means none was supplied, and climb pricing then reads the
    engine's own set instead of pricing the step as clear ground.
    """
    from .motion import repriced

    with repriced(engine, actor):
        return Steps(engine, actor, difficult, passage_difficult).cost(previous, destination, mode)


def _medium_payer(engine, actor, mode):
    return 'walk' if mode == 'swim' and not has_swim_speed(engine, actor) else mode


def edge_mode(engine, actor, previous, destination, mode):
    """The mode whose Speed pays for this segment, not the route's label."""
    return Steps(engine, actor).pool(previous, destination, mode)


class Steps:
    """The steps one creature could take from one unchanged state: what kind each is, and its price.

    What depends only on the creature is read once and what depends on a square once per square, so a search over
    many steps and a single executed step go by the same rules. ``difficult`` and ``passage_difficult`` are a
    search's own ground and creature volumes; without them the engine's are read.
    """

    def __init__(self, engine, actor, difficult=None, passage_difficult=None):
        self.engine, self.actor, self.difficult = engine, actor, difficult
        self.climber, self.rough, self.flat, self.shape = Climber(engine, actor), {}, {}, None
        if passage_difficult is not None:
            self.passage_difficult = passage_difficult

    @cached_property
    def passage_difficult(self):
        from .creature_passage import volume_geometry
        return volume_geometry(self.engine, self.actor)[1]

    @cached_property
    def areas(self):
        return difficult_at(self.engine, self.actor)

    @cached_property
    def ground(self):
        return self.engine._hostile_difficult_cells(self.actor) if self.difficult is None else self.difficult

    @cached_property
    def phases(self):
        return phasing.passes(self.engine, self.actor) and not self.climber.sure_footed

    @cached_property
    def nearness(self):
        return nearness_priced(self.actor)

    @cached_property
    def toll(self):
        return area_toll(self.engine, self.actor)

    def travel(self, previous, destination, mode):
        """Which kind of traversal prices this edge, independent of its paying pool."""
        if (mode == "jump" and previous.z == destination.z) or mode == "jump_down":
            mode = "walk"
        elif mode == 'climb':
            mode = 'climb' if self.climber.climbs(previous, destination) else 'walk'
        return mode

    def pool(self, previous, destination, mode):
        """The mode whose Speed pays for this segment, not the route's label."""
        mode = self.travel(previous, destination, mode)
        if mode == 'walk' and in_water(self.engine, self.actor, destination):
            mode = 'swim'
        return _medium_payer(self.engine, self.actor, mode)

    def crowded(self, destination):
        """Whether its body would brush a creature it may pass only with difficulty."""
        footprint, anchor = self.engine._space(self.actor, destination)
        if footprint is not self.shape:
            self.shape, self.brushes = footprint, touching(footprint, lambda square, marks=heights(self.passage_difficult): marks.get(square, 0))
        return self.brushes(point(anchor))

    def rough_air(self, destination):
        """Whether a square entered off the ground costs double."""
        found = self.rough.get(destination)
        if found is None:
            engine, actor = self.engine, self.actor
            found = self.rough[destination] = bool(self.areas and self.areas(destination)
                or self.passage_difficult and self.crowded(destination)
                or self.phases and phasing.solid(engine, actor, destination))
        return found

    def every(self, mode):
        """What each step of this kind costs on top whatever square it enters: (feet, feet when it changes height, times)."""
        if mode not in self.flat:
            engine, actor = self.engine, self.actor
            self.flat[mode] = (surcharge(engine, actor, mode), elevation_surcharge(actor), engine._drag_multiplier(actor))
        return self.flat[mode]

    def cost(self, previous, destination, mode):
        engine, actor = self.engine, self.actor
        mode = self.travel(previous, destination, mode)
        if mode == "fly" or previous.z or destination.z:
            multiplier = 2 if self.rough_air(destination) else 1
        else:
            multiplier = engine.grid.movement_step_multiplier(
                previous, destination, footprint=engine._footprint(actor), difficult_cells=self.difficult)
        if mode == 'climb':
            if self.climber.own.as_difficult_ground:
                if not self.climber.sure_footed:
                    multiplier = max(2, multiplier)
            else:
                # Difficult ground doubles a climb into its square, as it doubles a
                # walking step into it; the vertical branch above only sees
                # volumetric areas, so ground sources are read here.
                if self.ground:
                    entered = set(engine._actor_cells(actor, destination))
                    if not (entered - set(engine._actor_cells(actor, previous)) or entered).isdisjoint(self.ground):
                        multiplier = max(2, multiplier)
                multiplier += self.climber.extra(previous, destination)
        elif mode == 'walk':
            multiplier += walking_extra(engine, actor)
        extra, rising, times = self.every(mode)
        return (engine.grid.square_size_ft * multiplier + extra + self.toll(previous) + swimming_surcharge(engine, actor, previous, destination, mode)
                + (approach_surcharge(engine, actor, previous, destination) if self.nearness else 0)
                + (rising if previous.z != destination.z else 0)) * times


def step_allowed(engine, actor, previous, destination, *, mode="walk", observed=False, occupied=None, passage=None):
    if mode in ("walk", "swim") and actor.conditions and in_water(engine, actor, destination):
        from .typed_executor import condition_rules
        from .motion import firm_ground
        if any(rule.get("no_swim") for rule in condition_rules(actor)) and not firm_ground(engine, actor, "water"):
            return False
    movement_grid = phasing.grid(engine, actor)
    # Every per-edge gate passes here, so the search, the jump routes and the committed step (which recheck
    # each step) all honour a source-owned boundary, including a vertical jump ascent.
    if mode == "climb":
        return climb_step(engine, actor, previous, destination, observed=observed, occupied=occupied)
    if mode == "jump_down":
        mode = "walk"
    if mode == "fly":
        capability = profile(engine, actor)
        if not capability.speed_ft or (destination.z > previous.z and not capability.can_ascend):
            return False
    elif mode == "jump":
        if not profile(engine, actor).can_ascend:
            return False
    elif mode == "impulse":
        pass  # a granted leap carries it through open air, over any drop
    elif destination.z != previous.z:
        return False  # jumps and forced vertical movement use their explicit entry points
    elif previous.z or engine.grid.drops:
        from .falling import supported
        if not supported(engine, actor, previous) or not destination.z and not supported(engine, actor, destination):
            return False  # nobody walks on air, nor over the edge of a drop
    if mode in ("fly", "impulse") or previous.z or destination.z or engine.grid.finite_heights:
        from .creature_passage import volume_geometry
        if occupied is None:
            occupied = (volume_geometry(engine, actor, observed=observed) if passage is None
                        else passage(volume_geometry))[0]
        return movement_grid.volume_step_legal(previous, destination, footprint=engine._walking_footprint(actor),
                                               occupied_cells=occupied)
    occupied = (geometry(engine, actor, observed=observed) if passage is None else passage(geometry))[0]
    return movement_grid.step_legal(previous, destination, footprint=engine._walking_footprint(actor),
                                 occupied_cells=occupied)


@pure
def reachable(engine, actor, *, grant_ft=None, path_selector=None, mode=None, crossing=None, edge_allowed=None, flight_end_z=None, prices_only=False):
    """Existing move candidates gain height; no separate altitude action or choice.

    One read-only route search shares terrain queries across its edges. The
    call-local frame is discarded on return/error; execution never inherits it.
    A path selector must obey the existing read-only query contract.

    ``mode`` (optional) restricts the search to one movement mode: ``"walk"``
    returns only walking routes (even for a creature with Fly Speed), ``"fly"``
    only flying routes. None keeps the default merged every-mode answer. A rule
    that prices a movement against the mode that actually governs it (Set Up's
    endpoint exception) passes that mode
    so a rule for a walking move never counts a route reachable only by flying.
    Optional crossing (granted_movement.CrossingConstraint) adds a fourth
    progress coordinate to spatial search nodes, never to physical geometry.
    An optional pure edge_allowed predicate also prunes both movement modes.
    None preserves the original searches and route-selector contract.
    ``flight_end_z`` tells the flight search the highest endpoint a caller
    needs. It does not bound transit or replace the caller's landing check.
    Elevated walking continues through the existing supported spatial search;
    the ground-grid answer applies only to ground starts.
    """
    movement_grid = phasing.grid(engine, actor)
    stand_grid = own_grid(engine, actor)  # what it may cross and what it may stop in differ for a phasing creature
    capability = profile(engine, actor)
    walk_budget, walk_limit = route_limits(engine, actor, 'walk', grant_ft)
    if Resources(engine, actor).groups:
        from .movement_routes import merge_modes
        walking = receipt_routes(engine, actor, walk_budget, 'walk',
                                 path_selector=path_selector, edge_limit=walk_limit) or {}
        if mode == 'walk' or not capability.speed_ft:
            return walking if mode != 'fly' else {}
        fly_budget, fly_limit = route_limits(engine, actor, 'fly', grant_ft)
        flying = Reachability(receipt_routes(engine, actor, fly_budget, 'fly',
                               path_selector=path_selector, edge_limit=fly_limit) or {})
        if mode == 'fly':
            return flying
        alternatives = []
        merge_modes(flying, walking, alternatives)
        flying.alternatives = tuple(alternatives)
        flying.runups = getattr(walking, 'runups', ())
        return flying
    requested = mode
    if mode is None:
        mode = "fly" if capability.speed_ft else "walk"
    budget, edge_limit = (walk_budget, walk_limit) if mode == 'walk' else route_limits(engine, actor, mode, grant_ft)
    walking = {}
    from .voluntary_movement import edge_predicate
    restriction = edge_predicate(engine, actor)
    def allowed(a, b):
        return ((restriction is None or restriction(a, b))
                and (edge_allowed is None or edge_allowed(a, b)))
    if not actor.position.z and walk_budget and not engine.grid.drop_at(actor.position, engine._footprint(actor)):
        from .movement_costs import walk_edge_surcharge
        occupied, end_blocked, extra_difficult, _ = geometry(engine, actor, observed=True)
        drag = engine._drag_multiplier(actor)
        walking = {destination: (path, cost * drag, "walk") for destination, (path, cost) in movement_grid.reachable(
            actor.position, movement_ft=walk_budget // drag,
            edge_limit=(lambda a, b: walk_limit(a, b) // drag) if walk_limit else None,
            extra_step_cost_ft=surcharge(engine, actor),
            occupied_cells=occupied, end_blocked_cells=end_blocked,
            difficult_cells=engine._hostile_difficult_cells(actor) | extra_difficult,
            footprint=engine._walking_footprint(actor),
            extra_step_multiplier=walking_extra(engine, actor),
            path_selector=path_selector, crossing=crossing,
            edge_surcharge=walk_edge_surcharge(engine, actor),
            **({'edge_allowed': allowed} if restriction is not None or edge_allowed is not None else {})).items()}
    if actor.position.z and engine.grid.roof_surfaces and mode == "fly":
        walking.update(_roof_walking(engine, actor, walk_budget, path_selector=path_selector,
                                     crossing=crossing, edge_allowed=edge_allowed, edge_limit=walk_limit))
    if mode == "walk" and not actor.position.z:
        return walking
    if not budget:
        return walking if requested is None else {}
    anchor = point(actor.position)
    start = (*anchor, crossing.phase(anchor)) if crossing is not None else anchor
    from .creature_passage import volume_geometry
    occupied, passage_difficult = volume_geometry(engine, actor, observed=True)
    from .creature_passage import endpoint_volumes
    endpoint_occupied = endpoint_volumes(engine, actor, observed=True)
    footprint = engine._footprint(actor)
    # Impulse (Heavenly Leap) routes rise and fall in three dimensions just like flight.
    vertical = mode in ("fly", "impulse")
    ceiling = start[2] + budget // engine.grid.square_size_ft if vertical and capability.can_ascend else start[2]
    from .typed_executor import condition_rules
    if mode == "fly":  # a rule's ``flight_ceiling_ft``: "cannot fly higher than 20 feet above the ground"; whoever is above it only comes down
        ceiling = min([ceiling, *(max(start[2], row["flight_ceiling_ft"] // engine.grid.square_size_ft)
                                  for row in condition_rules(actor, engine=engine) if "flight_ceiling_ft" in row)])
    from . import candidate_knowledge
    if candidate_knowledge.active(engine):
        from .flight_decision import highest_useful
        ceiling = min(ceiling, highest_useful(engine, actor))
    # A lazy price list reads no flight ties. Walking still needs its chosen path for jump run-ups.
    prices_only = prices_only and mode == 'fly' and crossing is None and flight_end_z is None
    # A drop walks level to the edge of a roof. Only those quotes can need a tie broken.
    drops = bool(actor.position.z and engine.grid.roof_surfaces)
    need_paths = not prices_only or drops
    legal, crossed = {}, room(movement_grid, footprint, occupied, ceiling)
    def fits(cell):
        cell = cell[:3]
        if cell not in legal:
            legal[cell] = 0 <= cell[2] <= ceiling and crossed(cell)
        return legal[cell]
    # A strike can require a low landing without limiting the height of the route.
    # Find the possible stops, not just the squares the mover can pass through.
    check_stop = stand_grid is not movement_grid or endpoint_occupied != occupied
    free = room(stand_grid, footprint, endpoint_occupied, ceiling)
    def can_stop(cell):
        return not check_stop or free(cell[:3])

    landings = None
    if flight_end_z is not None and flight_end_z < ceiling and crossing is None:
        reach = budget // engine.grid.square_size_ft
        axes = (range(max(0, n - reach), min(limit, n + reach + 1))
                for n, limit in zip(anchor, (engine.grid.width, engine.grid.height, flight_end_z + 1)))
        landings = {cell for cell in product(*axes) if fits(cell) and can_stop(cell)}
    costs, parents, predecessors = {start: 0}, {}, {}
    queue = [(0, start)]
    neighbors = tuple(offset for offset in product((-1, 0, 1), repeat=3)
                      if offset != (0, 0, 0) and (mode in ("fly", "impulse") or offset[2] == 0))
    # Geometry is constant throughout this pure search. Reuse cell Positions
    # and diagonal corner offsets rather than validating/building them on
    # every incoming edge; all native fit, price and veto checks still run.
    positions = {}
    def position(cell):
        cell = cell[:3]
        if cell not in positions:
            positions[cell] = Position(x=cell[0], y=cell[1], z=cell[2])
        return positions[cell]
    corners = {}
    for delta in neighbors:
        axes = [i for i in range(3) if delta[i]]
        corners[delta] = tuple(tuple(delta[i] if i in selected else 0 for i in range(3))
                               for size in range(1, len(axes)) for selected in combinations(axes, size))
    difficult = engine._hostile_difficult_cells(actor)
    from .falling import supported
    # A flown step's price is its destination's terrain plus one flat charge for changing height. Execution
    # prices each step through step_cost.
    fly_prices, travel = {}, Steps(engine, actor, difficult, passage_difficult)
    def search_cost(previous, destination):
        if mode != 'fly':
            return travel.cost(position(previous), position(destination), mode)
        key = destination[:3]
        if key not in fly_prices:
            square = position(key)
            fly_prices[key] = travel.cost(square, square, mode)
        return fly_prices[key] + (climbing if previous[2] != key[2] else 0)
    def search():
        steps = tuple((delta, corners[delta]) for delta in neighbors if delta[2] <= 0 or capability.can_ascend)
        roofs = engine.grid.roof_surfaces
        pending = landings.copy() if landings is not None else None
        while queue:
            spent, cell = heapq.heappop(queue)
            # Positive prices: by the first pop all equal-cost parents are known too.
            if pending is not None:
                pending.discard(cell)
                if not pending:
                    break
            if spent != costs[cell] or spent >= budget:
                continue
            if mode == "walk" and not supported(engine, actor, position(cell)):
                continue
            x, y, z = cell[:3]
            # With no path to select, matching an existing price is no improvement either.
            minimum = spent + movement_grid.square_size_ft + int(not need_paths)
            for (dx, dy, dz), corner in steps:
                nxt = (x + dx, y + dy, z + dz)
                if crossing is None and costs.get(nxt, budget + 1) < minimum:
                    continue  # even the cheapest step cannot improve this destination
                if not fits(nxt):
                    continue
                if crossing is not None:
                    phase = crossing.phase(nxt, cell[3])
                    if phase is None:
                        continue
                    nxt = (*nxt, phase)
                if edge_allowed is not None and not edge_allowed(position(cell), position(nxt)):
                    continue
                total = spent + search_cost(cell, nxt)
                if (total > (edge_limit(position(cell), position(nxt)) if edge_limit else budget)
                        or costs.get(nxt, total) < total):
                    continue
                if corner and not all(fits((x + cx, y + cy, z + cz)) for cx, cy, cz in corner):
                    continue
                if roofs and movement_grid.roof_step_blocked(cell[:3], nxt[:3], footprint):
                    continue
                # Source-owned boundaries gate every mode, not just walking: a flying
                # creature still cannot pass a wall or a sub-width opening.
                if restriction is not None and not restriction(position(cell), position(nxt)):
                    continue
                if costs.get(nxt) == total:
                    if need_paths:
                        predecessors[nxt].add(cell)
                else:
                    costs[nxt] = total
                    if need_paths:
                        parents[nxt], predecessors[nxt] = cell, {cell}
                    heapq.heappush(queue, (total, nxt))
    # Search never moves this actor. Its current-square terrain exemption is
    # fixed for the entire read-only search, including elevation providers.
    from .motion import repriced
    with repriced(engine, actor):
        climbing = elevation_surcharge(actor) * engine._drag_multiplier(actor) if mode == 'fly' else 0
        search()
    if need_paths:
        # Cost strictly increases along every edge. Keep all cost-optimal parents,
        # then minimize horizontal travel independently of flight's 3D price.
        from .spatial_routes import horizontal_parents, projected_path
        horizontal = horizontal_parents(start, predecessors, costs)
        from types import MappingProxyType
        selected = path_selector(start, MappingProxyType({cell: frozenset(rows) for cell, rows in predecessors.items()}),
                                 MappingProxyType(costs), MappingProxyType(parents)) if path_selector else {}
    result = {}
    ends = costs.keys() - {start} if prices_only else parents
    for cell in sorted(ends if landings is None else landings.intersection(ends)):
        if crossing is not None and not crossing.accepts(cell[3]):
            continue
        if landings is None and not can_stop(cell):
            continue
        if prices_only and not (drops and cell[2] == start[2]):
            result[position(cell)] = (None, costs[cell], mode)
            continue
        if cell in selected:
            chosen = selected[cell]
            if chosen[0] != start or chosen[-1] != cell or any(a not in predecessors.get(b, ()) for a, b in zip(chosen, chosen[1:])):
                raise ValueError('Route selection must use an equal-cost native path')
        else:
            chosen = reversed(projected_path(start, cell, horizontal))
        path = tuple(position(p) for p in chosen)
        if path[-1] not in result or costs[cell] < result[path[-1]][1]:
            result[path[-1]] = (path, costs[cell], mode)
    if requested is None:
        for destination, route in walking.items():
            if destination not in result or route[1] <= result[destination][1]:
                result[destination] = route
    return result


def _roof_walking(engine, actor, allowance, path_selector=None, crossing=None, edge_allowed=None, edge_limit=None):
    """Ground-speed alternatives on supported roof surfaces, even with flight.

    Equal-cost alternatives are retained in a predecessor DAG and offered to the
    same native route selector the other movement searches use, so the safer of
    two equally short roof approaches wins here too.
    """
    from .falling import supported
    from .voluntary_movement import approach_bar
    if not allowance or not supported(engine, actor):
        return {}
    anchor = point(actor.position)
    start = (*anchor, crossing.phase(anchor)) if crossing is not None else anchor
    costs, parents, predecessors, positions = {start: 0}, {}, {}, {start: actor.position}
    queue = [(0, start)]
    bar = approach_bar(engine, actor)
    # Read-only search: this mover's occupancy and passage cost are fixed for every edge, so price them once.
    from .creature_passage import volume_geometry
    from .motion import repriced
    occupied = volume_geometry(engine, actor, observed=True)[0]
    with repriced(engine, actor):
        difficult = volume_geometry(engine, actor)[1]
    while queue:
        spent, cell = heapq.heappop(queue)
        if spent != costs[cell] or spent >= allowance or not supported(engine, actor, positions[cell]):
            continue
        for dx, dy in product((-1, 0, 1), repeat=2):
            if not (dx or dy):
                continue
            nxt = (cell[0] + dx, cell[1] + dy, cell[2])
            if not (0 <= nxt[0] < engine.grid.width and 0 <= nxt[1] < engine.grid.height):
                continue
            b = positions.setdefault(nxt, Position(x=nxt[0], y=nxt[1], z=nxt[2]))
            a = positions[cell]
            if crossing is not None:
                phase = crossing.phase(nxt, cell[3])
                if phase is None:
                    continue
                nxt = (*nxt, phase)
                positions[nxt] = b
            if edge_allowed is not None and not edge_allowed(a, b):
                continue
            if not step_allowed(engine, actor, a, b, observed=True, occupied=occupied):
                continue
            if bar is not None and bar(a, b) is not None:
                continue
            cost = spent + step_cost(engine, actor, a, b, passage_difficult=difficult)
            if cost > (edge_limit(a, b) if edge_limit else allowance):
                continue
            if cost < costs.get(nxt, allowance + 1):
                costs[nxt], parents[nxt], predecessors[nxt] = cost, cell, {cell}
                heapq.heappush(queue, (cost, nxt))
            elif cost == costs.get(nxt):
                predecessors[nxt].add(cell)
    from types import MappingProxyType
    selected = path_selector(start, MappingProxyType({cell: frozenset(rows) for cell, rows in predecessors.items()}),
                             MappingProxyType(costs), MappingProxyType(parents)) if path_selector else {}
    from .creature_passage import endpoint_volumes
    occupied = endpoint_volumes(engine, actor, observed=True)
    result = {}
    for cell in sorted(parents):
        if crossing is not None and not crossing.accepts(cell[3]):
            continue
        if not engine.grid.volume_legal(positions[cell], footprint=engine._footprint(actor), occupied_cells=occupied):
            continue
        chain = [cell]
        while chain[-1] != start:
            chain.append(parents[chain[-1]])
        if cell in selected:
            chosen = selected[cell]
            if chosen[0] != start or chosen[-1] != cell or any(a not in predecessors.get(b, ()) for a, b in zip(chosen, chosen[1:])):
                raise ValueError('Route selection must use an equal-cost native path')
            chain = list(reversed(chosen))
        if positions[cell] not in result or costs[cell] < result[positions[cell]][1]:
            result[positions[cell]] = (tuple(positions[p] for p in reversed(chain)), costs[cell], 'walk')
    return result


def _running_start(engine, actor, path):
    """At least ten feet in one direction immediately before leaving support."""
    ground = list(path)
    for event in reversed(engine.events):
        if event.event_type == "TURN_STARTED":
            break
        if event.actor_id != actor.entity_id:
            continue
        if event.event_type == "MOVEMENT_COMMITTED":
            row = event.payload
            if not row.get("forced") and row.get("movement_mode", "walk") == "walk":
                prior = [Position.model_validate(p) for p in row.get("path", ())]
                if prior and ground and prior[-1] == ground[0]:
                    ground = prior[:-1] + ground
            break
    if len(ground) < 3:
        return False
    a, b, c = ground[-3:]
    return (a.z == b.z == c.z and (b.x-a.x, b.y-a.y) == (c.x-b.x, c.y-b.y)
            and engine.grid.distance_cells(a, b) == engine.grid.distance_cells(b, c) == 1)


def jump_score(engine, actor, jump="high"):
    """The ability score that measures this creature's jump (Strength, with what a condition's ``jump_score`` adds: a number
    or "pb"), and the feet added to its distance.

    ``next_jump.bonus`` quotes an accepted next-jump receipt; jump_steps adds those feet after the
    running/standing rule, so a standing start never halves them.
    """
    added = [condition.data["jump_score"] for condition in actor.conditions.values() if condition.data.get("jump_score")]
    from .source_compilation import _traits

    own = max(actor.strength_score, actor.dexterity_score if any(True for _row in _traits(engine, actor, "jump_by_dexterity")) else 0)
    return own + sum(actor.proficiency_bonus if one == "pb" else one for one in added), bonus(engine, actor, jump)


def jump_times(actor):
    """How many times its usual distance it jumps ("double Jump distance"): the largest ``jump_times`` it has; half of that
    under a condition's rule ``jump_halved``."""
    from .typed_executor import condition_rules

    times = max([1, *(condition.data.get("jump_times", 1) for condition in actor.conditions.values())])
    return times / 2 if any(rule.get("jump_halved") for rule in condition_rules(actor)) else times


def standing_share(engine, actor, running):
    """What a jump keeps of its distance: half from a standing start, or all of it for one who doubles that (trait "jump")."""
    from .source_compilation import _traits
    from .typed_executor import condition_rules

    return 1 if running else max([1, *(row.get("standing_times", 1) for row in (*_traits(engine, actor, "jump"), *condition_rules(actor)))]) / 2


def leap_ft(engine, actor):
    """How high it rises whatever its score and its start (trait "jump", "high_ft"); 0 without one."""
    from .source_compilation import _traits

    return max([0, *(row.get("high_ft", 0) for row in _traits(engine, actor, "jump"))])


def jump_base_height(engine, actor, score):
    """The score-derived height of one jump in feet, before the running/standing rule."""
    return max(0, 3 + (int(score) - 10) // 2) * jump_times(actor)


def jump_distance(engine, actor, base_ft, running):
    """One printed jump distance in feet: the score-derived distance, halved for a standing start."""
    return int(base_ft * standing_share(engine, actor, running))


def jump_steps(engine, actor, ground_path):
    """Quote whole grid steps of one high jump."""
    from .falling import supported
    if not ground_path or not supported(engine, actor, ground_path[-1]) or not profile(engine, actor).can_ascend:
        return 0
    score, next_bonus = jump_score(engine, actor)
    height = max(leap_ft(engine, actor), jump_distance(engine, actor, jump_base_height(engine, actor, score), _running_start(engine, actor, ground_path)))
    # A condition's rule may let it rise half its Speed.
    from .typed_executor import condition_rules
    if any(rule.get("jump_half_speed") for rule in condition_rules(actor, engine=engine)):
        height = max(height, engine._effective_speed(actor) // 2)
    # Next-jump receipts survive standing reduction.
    return (height + next_bonus) // 5


def gap_landings(engine, actor, ground):
    """Jump straight across unsupported cells to the first level footing."""
    from .falling import supported
    start = ground[-1]
    if not (start.z or engine.grid.drops) or not supported(engine, actor, start):
        return
    score, bonus = jump_score(engine, actor, "long")
    ordinary = jump_distance(engine, actor, score * jump_times(actor), _running_start(engine, actor, ground))
    feet = max([ordinary, *(c.data.get("leap_ft", 0) for c in actor.conditions.values())]) + bonus
    for dx, dy in product((-1, 0, 1), repeat=2):
        if not (dx or dy):
            continue
        air = []
        for step in range(1, feet // 5 + 1):
            here = start.model_copy(update={"x": start.x + dx * step, "y": start.y + dy * step})
            air.append(here)
            if supported(engine, actor, here):
                if step > 1:
                    yield air
                break


def valid_jump(engine, actor, path, *, preview=False):
    """A high jump may finish with one level step onto adjacent support.

    The ascent alone is bounded by jump height; the landing still pays movement
    and passes the ordinary step/occupancy/slab checks at admission/execution.
    No horizontal air travel or extra ascent is supplied by a landing.
    ``preview`` no longer changes the answer.
    """
    from .falling import supported
    first = next((i for i in range(1, len(path)) if path[i].z != path[i-1].z), None)
    if first is None:
        takeoff = next((i for i, cell in enumerate(path) if not supported(engine, actor, cell)), None)
        return bool(takeoff and list(path[takeoff:]) in gap_landings(engine, actor, path[:takeoff]))
    ground, air = path[:first], path[first:]
    if (len(air) >= 2 and air[-1].z == air[-2].z
            and engine.grid.distance_cells(air[-2], air[-1]) == 1
            and supported(engine, actor, air[-1])):
        air = air[:-1]
    start = ground[-1]
    return (len(air) <= jump_steps(engine, actor, ground)
            and all(p.x == start.x and p.y == start.y and p.z == start.z+i
                    for i, p in enumerate(air, 1)))


@pure
def jumps(engine, actor, walking, *, grant_ft=None, destinations=None, supported_only=False):
    """Grid high jumps: rise whole 5-ft steps, land on adjacent support or fall.

    One pure route search shares perception and terrain queries across its
    vertical steps, just like reachable(). Answers live only until the enclosing
    read frame exits; no actor is moved while these routes are priced. Run-up
    folds belong to this call's fresh Resources, so later searches cannot reuse
    them even when an outer query keeps the frame open.

    Sub-square jumps have no new grid destination. Running starts can be in this
    route or the immediately preceding recorded movement in the same turn. The minimum
    score gate is 14 for the score that measures this jump; a next-jump bonus answers the
    gate instead, because the printed increase it buys does not depend on Strength.
    jump_steps still decides how many whole steps that score and bonus actually earn, so a
    bonus too small to reach one step produces no destination either way. ``destinations``,
    when given, folds only walk routes that can land on those squares; landings on them are
    unchanged and ``None`` prices every route as before. ``supported_only`` leaves out
    jumps that end in the air, and prices only routes with support to land on.
    """
    score, bonus = jump_score(engine, actor)
    result = {}
    gaps = actor.position.z or engine.grid.drops
    if (not gaps and score < 14 and not bonus and jump_times(actor) == 1 and not leap_ft(engine, actor)) or not profile(engine, actor).can_ascend:
        return result
    from .falling import supported
    from .creature_passage import endpoint_volumes
    from .roof_movement import walkways
    # A vertical rise can only step sideways onto a roof, solid column or raised walkway.
    raised = engine.grid.roof_surfaces or engine.grid.blocked or walkways(engine)
    if supported_only and not raised and not gaps:
        return result
    endpoint_occupied = endpoint_volumes(engine, actor, observed=True)
    footprint = engine._footprint(actor)
    routes = [(actor.position,)] + [route[0] for route in getattr(walking,'runups',()) or walking.values()
                                   if len(route) == 2 or route[2] == "walk"]
    if destinations is not None and not gaps:
        # A single-destination query (one previewed square) only needs
        # landings on those squares. A jump rises vertically from a walk
        # route's endpoint and lands on or beside the top cell, so only
        # routes ending within one square of a wanted landing can reach it;
        # folding every route's receipts for other landings was pure waste.
        wanted = frozenset((d.x, d.y, d.z) for d in destinations)
        routes = [route for route in routes
                  if any(abs(route[-1].x - x) <= 1 and abs(route[-1].y - y) <= 1
                         and route[-1].z <= z for x, y, z in wanted)]
    resources = Resources(engine, actor)
    for ground in routes:
        for air in gap_landings(engine, actor, ground) if gaps else ():
            landing = air[-1]
            if not engine.grid.volume_legal(landing, footprint=footprint, occupied_cells=endpoint_occupied):
                continue
            path = (*ground, *air)
            try:
                limits = path_limits(engine, actor, path, 'jump', grant_ft=grant_ft)
                paid = path_cost(engine, actor, path, 'jump', limits=limits)
            except ValueError:
                continue
            if landing not in result or paid < result[landing][1]:
                result[landing] = (path, paid, 'jump')
        steps = jump_steps(engine, actor, ground)
        if not steps:
            continue
        end = ground[-1]
        if supported_only and not any(
                supported(engine, actor, end.model_copy(update={"x": end.x+dx, "y": end.y+dy, "z": end.z+dz}))
                for dz in range(1, steps+1) for dx, dy in product((-1, 0, 1), repeat=2)):
            continue
        # Ground routes repeat prefixes. Keep each prefix's complete receipt
        # state fold, not just its endpoint or cheapest price. Resources is fresh
        # for this pure search; extend_cost never mutates an earlier state map.
        try:
            states = {resources.initial: 0}
            prefix = (point(ground[0]),)
            limits = path_limits(engine, actor, ground, 'jump', grant_ft=grant_ft)
            for previous, destination, limit in zip(ground, ground[1:], limits):
                prefix += (point(destination),)
                states = memo(engine, ('jump_runup', resources, prefix),
                              lambda states=states, edge=(previous, destination):
                              extend_cost(engine, actor, resources, states, [edge], 'jump', limits=(limit,)))
        except ValueError:
            continue
        path = list(ground)
        for _ in range(steps):
            nxt = path[-1].model_copy(update={"z": path[-1].z+1})
            try:
                limit = edge_allowance(engine, actor, path[-1], nxt, 'jump', grant_ft)
                states = extend_cost(engine, actor, resources, states, [(path[-1], nxt)], 'jump', limits=(limit,))
            except ValueError:
                break
            path.append(nxt)
            paid = min(states.values())
            if ((not supported_only or supported(engine, actor, nxt))
                    and engine.grid.volume_legal(nxt, footprint=footprint, occupied_cells=endpoint_occupied)
                    and (nxt not in result or result[nxt][1] > paid)):
                result[nxt] = (tuple(path), paid, "jump")
            if not raised:
                continue
            # Keep every supported landing at this attainable height. As with
            # flight/climbing, rise outside the eave before stepping onto it.
            for dx, dy in product((-1, 0, 1), repeat=2):
                if not (dx or dy):
                    continue
                landing = nxt.model_copy(update={"x": nxt.x + dx, "y": nxt.y + dy})
                if (not supported(engine, actor, landing)
                        or not engine.grid.volume_legal(landing, footprint=footprint,
                                                       occupied_cells=endpoint_occupied)
                        or not step_allowed(engine, actor, nxt, landing, mode="jump", observed=True)):
                    continue
                try:
                    limit = edge_allowance(engine, actor, path[-1], landing, 'jump', grant_ft)
                    landing_states = extend_cost(engine, actor, resources, states, [(nxt, landing)], 'jump', limits=(limit,))
                except ValueError:
                    continue
                landing_cost = min(landing_states.values())
                if landing not in result or result[landing][1] > landing_cost:
                    result[landing] = (tuple(path) + (landing,), landing_cost, "jump")
    return result


FLIGHT_CONDITION = "condition:typed.general_flight"


def return_to_body(engine: Any, actor: Any, spot: dict[str, int]) -> None:
    """Put a returning projection on its body's square, or the nearest free one."""
    origin = type(actor.position)(**spot)
    taken = engine._occupied_volumes_except(actor.entity_id)
    footprint = engine._footprint(actor)
    for ring in range(8):
        for dx in range(-ring, ring + 1):
            for dy in range(-ring, ring + 1):
                x, y = origin.x + dx, origin.y + dy
                if max(abs(dx), abs(dy)) != ring or x < 0 or y < 0:
                    continue
                cell = origin.model_copy(update={"x": x, "y": y})
                if engine.grid.volume_legal(cell, footprint=footprint, occupied_cells=taken):
                    actor.position = cell
                    return


def grant_flight(ctx: Any, row: dict[str, Any]) -> None:
    from .typed_executor import effect_subjects

    for subject in effect_subjects(ctx, row, harmful=False):
        _lift(ctx, row, subject)


def _lift(ctx: Any, row: dict[str, Any], subject: Any) -> None:
    """Explicit flight for the user or whoever the ability is used on, evented and bounded by the owning ability.

    ``speed_ft`` is feet or "walk" (Fly Speed equal to live walking Speed).
    ``state`` puts the flight on that ability state, so whatever ends the state
    ends the flight. ``wings`` says it flies on wings of its own body.
    ``body_stays`` means only a projection travels: ending it
    puts the holder back where the flight began."""
    from .condition_requirements import remove_instance
    from .typed_executor import CONDITION_PREFIX, effect_expiry

    speed = row.get("speed_ft")
    if speed == "walk":
        from .movement_speeds import land_speed_grant

        grant = land_speed_grant(ctx.engine, subject)
    elif type(speed) is int:
        grant = {"fly_speed_ft": speed}
    else:
        grant = None
    if grant is None:
        raise ValueError("A flight grant requires a Speed")
    condition = f"{CONDITION_PREFIX}state.{row['state']}" if row.get("state") else FLIGHT_CONDITION
    expires = effect_expiry(ctx, row, subject, condition=True)
    if not expires:
        raise ValueError("A fixed flight grant requires a finite ability duration")
    if row.get("wings"):
        grant["physical_wings"] = 1
    if row.get("body_stays"):
        grant["returns_to"] = subject.position.model_dump(mode="json")
    # A second copy of this source refreshes it; another active flight source
    # remains independent and may outlast this one.
    previous = [instance for instance, held in subject.conditions.items()
                if held.condition_id == condition and held.source_actor_id == ctx.actor.entity_id
                and held.source_definition_id == ctx.source]
    # What that state already gives its bearer stays with it.
    kept = dict(subject.conditions[previous[-1]].data or {}) if previous else {}
    # Install before retiring the old instance: condition-removal events settle
    # native falling immediately, so a refresh must never open a flight gap.
    ctx.engine._apply_condition(subject, condition, ctx.source, ctx.actor.entity_id,
                               expires_on=expires,
                               data={**kept, **grant, "flight_hover": int(bool(row.get("hover"))),
                                     "label": kept.get("label") or (f"{row['label']}: " if row.get("label") else "")
                                              + f"Fly Speed {grant['fly_speed_ft']} feet" + ("; Hover" if row.get("hover") else "")})
    for instance in previous:
        remove_instance(ctx.engine, subject, instance, ctx.source)


def compile_expertise(info: dict[str, Any]) -> dict[str, Any] | None:
    """Upgrade only printed Expertise, preserving independent skill adjustments.

    Explicit rank replaces the proficiency component of the final sheet total.
    Legacy totals without rank remain unchanged, with a diagnostic; their
    unknown proficiency component and independent adjustments are not guessed.
    """
    from .sheet_fields import canonical_skill_name

    grants: dict[str, tuple[str, str]] = {}
    source_skills: dict[str, set[str]] = {}
    handled = []
    for source in info["owned_ids"]:
        mechanic = info["mechanics"].get(source) or {}
        effects = mechanic.get("effects") or []
        owned = [row for row in effects if isinstance(row, dict) and row.get("type") == "general_skill_expertise"]
        for row in owned:
            skill = canonical_skill_name(row["skill"])
            grants.setdefault(skill, (str(row["ability"]), source))
            source_skills.setdefault(source, set()).add(skill)
        if owned and len(owned) == len(effects) and not mechanic.get("modifier"):
            handled.append(source)
    if not grants:
        return None
    rows = info["skill_rows"]
    changed = []
    notes = []
    unresolved = set()
    pb = int(info["pb"])
    for skill, (ability, source) in sorted(grants.items()):
        listed = rows.get(skill)
        rank = listed.rank if listed is not None else 0
        if rank is None:
            unresolved.add(skill)
            notes.append(f"{skill}: Expertise needs an explicit proficiency rank to preserve independent adjustments."
                         " The legacy sheet total is unchanged; verify this skill's proficiency rank and bonus on the character sheet.")
            continue
        old = listed.total if listed is not None else info["mods"].get(ability, 0)
        changed.append({**(listed.source if listed is not None else {}), "skill": skill,
                        "bonus": old + (2 - rank) * pb, "proficiency": "expertise",
                        "proficiency_multiplier": 2, "expertise": True, "expertise_source": source})
    return {"skills": changed, "notes": notes,
            "handled_features": [source for source in handled if not source_skills[source] & unresolved]}


RECEIPT = "condition:typed.next_jump_receipt"


def grant(ctx, row):
    """Opt-in typed effect: feet, consent, label; source owns the expiry clock."""
    from .targeting import asks_consent

    subject = ctx.target
    feet = int(row.get("feet") or 0)
    if subject is None or feet <= 0:
        return
    label = str(row.get("label") or ctx.action.display_name)
    if row.get("consent") and not asks_consent(
            ctx.engine, ctx.intent, subject, label,
            f"{ctx.actor.display_name}'s {label} hit {subject.display_name}: accept a "
            f"{feet}-foot increase to your next jump before the start of "
            f"{ctx.actor.display_name}'s next turn? This costs no Reaction.",
            prefer_accept=subject.team_id == ctx.actor.team_id, asker=ctx.actor):
        return
    ctx.engine._apply_condition(
        subject, RECEIPT, ctx.source, ctx.actor.entity_id,
        expires_on="START_OF_SOURCE_NEXT_TURN",
        data={"feet": feet, "label": f"{label}: next jump increases {feet} feet; "
              f"ends at the start of {ctx.actor.display_name}'s next turn"})


def bonus(engine, actor, jump="high"):
    """Pure flat-feet quote. Repeated copies of one source do not stack. A condition's rule ``jump_ft`` (a formula of
    whoever grants it, shared or split by high and long) lengthens every jump while it lasts."""
    from .needle import numbers_of
    from .typed_executor import formula_value

    sources = {}
    for held in actor.conditions.values():
        feet = (held.data.get("rule") or {}).get("jump_ft")
        if isinstance(feet, dict):
            feet = feet[jump]
        if feet:
            sources[held.source_definition_id] = formula_value(feet, numbers_of(engine, engine.state.actors[held.source_actor_id]))[0]
        if held.condition_id == RECEIPT:
            key = held.source_definition_id
            sources[key] = max(sources.get(key, 0), int(held.data.get("feet") or 0))
    return sum(sources.values())


def prepare(engine, actor, mode, path):
    """Pure accepted-route snapshot; no receipt is reserved or spent yet."""
    if mode not in ("jump", "jump_down"):
        return ()
    return tuple(held.instance_id for held in actor.conditions.values()
                 if held.condition_id == RECEIPT)


def commit(engine, actor, mode, prepared, traversed):
    """Settle exact prepared instances only after a real takeoff/edge step.

    An interrupted jump that already took off still is that next jump. An
    interrupted run-up, zero-step route, or failed validation is not.
    """
    if not prepared:
        return
    from .falling import supported

    success = (mode == "jump" and any(b.z > a.z or not supported(engine, actor, b) for a, b in zip(traversed, traversed[1:])))
    success = success or (mode == "jump_down" and any(
        supported(engine, actor, a) and not supported(engine, actor, b)
        for a, b in zip(traversed, traversed[1:])))
    if not success:
        return
    for instance_id in prepared:
        held = actor.conditions.get(instance_id)
        if held is None or held.condition_id != RECEIPT:
            continue
        del actor.conditions[instance_id]
        engine._append_event("CONDITION_REMOVED", held.source_definition_id,
            actor_id=actor.entity_id, target_ids=(actor.entity_id,),
            payload={"condition_id": RECEIPT, "instance_id": instance_id,
                     "reason": "NEXT_JUMP_COMMITTED"})
