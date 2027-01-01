"""Causal activation scopes for accepted transactions.

The engine knows actual assignments and payments, not ability names or which
resources a rule calls CP. The activation tracker is engine behaviour: live play
always had it on (an ability guard happened to switch it on), so an accepted
transaction installs it unconditionally. Nothing in this module is serialized.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, NamedTuple

from .control_flow import CheckpointError, ControllerPause
from .typed_executor import sightless
from . import falling, senses, zones, motion


@dataclass(frozen=True)
class ActivationView:
    actor_id: str | None
    source_id: str
    payments: tuple[tuple[str, int], ...]
    refunds: tuple[tuple[str, int], ...] = ()

    @property
    def net_payments(self):
        refunded = dict(self.refunds)
        return tuple((key, max(0, value - refunded.get(key, 0))) for key, value in self.payments)


@dataclass(eq=False)
class _Activation:
    actor: Any
    source_id: str
    payments: dict[str, int] = field(default_factory=dict)
    refunds: dict[str, int] = field(default_factory=dict)
    payment_sources: dict[tuple[str, str], int] = field(default_factory=dict)
    refunded_sources: dict[tuple[str, str], int] = field(default_factory=dict)

    def view(self):
        return ActivationView(getattr(self.actor, "entity_id", None), self.source_id,
                              tuple(sorted(self.payments.items())), tuple(sorted(self.refunds.items())))


@dataclass(frozen=True)
class _CapturedOwner:
    tracker: Any
    owner: _Activation | None


class _Tracker:
    def __init__(self, engine, actor, source_id):
        self.engine = engine
        self.state = engine.state
        self.owner = _Activation(actor, source_id)
        # Retain actor references as well as IDs: replacing an actor or projecting
        # a copy cannot accidentally reuse a position or fall receipt.
        self.eligibility = {}
        self.fall_owners = {}
        self.retained = {}
        self.pending_before = {}
        self.completed_techniques = []
        self.completed_context_ids = set()
        self.sampling = False

    def bound(self, actor):
        return self.state.actors.get(getattr(actor, "entity_id", None)) is actor

    def sample(self, *, baseline=False):
        if self.sampling:
            return
        from .falling import required
        self.sampling = True
        try:
            live = set()
            for actor in tuple(self.state.actors.values()):
                key = id(actor)
                live.add(key)
                due = required(self.engine, actor)
                previous = self.eligibility.get(key)
                if due and (previous is None or not previous[1]):
                    # A fall already due when the transaction started is not
                    # caused by the newly accepted action.
                    self.fall_owners[key] = None if baseline else self.owner
                elif not due:
                    self.fall_owners.pop(key, None)
                self.eligibility[key] = (actor, due)
            for key in set(self.eligibility) - live:
                self.eligibility.pop(key, None)
                self.fall_owners.pop(key, None)
        finally:
            self.sampling = False


_TRACKER = ContextVar("combat_paid_relocation", default=None)


_TRACKER = ContextVar("combat_paid_relocation", default=None)
_MISSING = object()


def _copy_pending(value, memo):
    """Copy pending container structure without cloning live actors or contexts."""
    key = id(value)
    if key in memo:
        return memo[key]
    if type(value) is dict:
        result = {}
        memo[key] = result
        result.update((name, _copy_pending(child, memo)) for name, child in value.items())
        return result
    if type(value) is list:
        result = []
        memo[key] = result
        result.extend(_copy_pending(child, memo) for child in value)
        return result
    if type(value) is tuple:
        children = [_copy_pending(child, memo) for child in value]
        if key in memo:
            return memo[key]
        result = tuple(children)
        memo[key] = result
        return result
    if type(value) in {set, frozenset}:
        result = type(value)(value)
        memo[key] = result
        return result
    return value



def _tracker(engine):
    tracker = _TRACKER.get()
    # Native character adapters share the real state through __dict__.update;
    # read-only projected engines and other concurrent fights do not.
    return tracker if tracker is not None and tracker.state is getattr(engine, "state", None) else None


def current_activation(engine):
    tracker = _tracker(engine)
    return tracker.owner.view() if tracker is not None and tracker.owner is not None else None


def technique_completed(ctx):
    """Queue a successfully resolved technique for its transaction's settlement.

    Call only after all effects/final riders. Failed, canceled, or partially run
    contexts must not call this. Keep the actual accounting owner, so attached
    effects and late refunds are included without guessing from resource gains.
    """
    tracker = _tracker(ctx.engine)
    if (tracker is not None and tracker.owner is not None
            and id(ctx) not in tracker.completed_context_ids
            and tracker.owner.source_id == ctx.action.source_definition_id):
        tracker.completed_context_ids.add(id(ctx))
        tracker.completed_techniques.append((ctx, tracker.owner))


def settle_techniques(engine):
    """Drain the just-completed queue (no technique_resolved consumer remains)."""
    tracker = _tracker(engine)
    if tracker is None:
        return
    tracker.completed_techniques = [(ctx, owner) for ctx, owner in tracker.completed_techniques
                                    if (owner is not tracker.owner)]


def settle_activation(engine, source_id, intent):
    """Finish opted-in contexts before the next independent activation starts.

    Attached effects share their parent's accounting owner. Independently paid
    reactions settle their own contexts and never flush the interrupted parent.
    Unowned actions have no queued contexts and retain their exact old timing.
    """
    tracker = _tracker(engine)
    if tracker is None or not any(owner is tracker.owner for _ctx, owner in tracker.completed_techniques):
        return
    from .falling import settle
    settle(engine, source_id, intent)
    settle_techniques(engine)


def capture(engine):
    """Opaque transient owner receipt for effects deliberately deferred by core."""
    tracker = _tracker(engine)
    return _CapturedOwner(tracker, tracker.owner) if tracker is not None else None


def retain(engine, key, receipt):
    """Retain ownership beside an existing deferred effect, never inside state."""
    tracker = _tracker(engine)
    if tracker is not None:
        if receipt is not None and (not isinstance(receipt, _CapturedOwner) or receipt.tracker is not tracker):
            raise CheckpointError("A deferred effect belongs to a different transaction.")
        tracker.retained[key] = receipt


def preserve_pending(engine, attribute):
    """Before changing a deferred engine binding, enroll it in guard rollback.

    Core restores MatchState already. This covers explicit engine-side callback
    markers/queues, including nested dict/list edits, without a per-plugin key
    list or copying unrelated engine state. Non-container leaves keep identity.
    Producers and consumers call before their first write/removal. It is inert
    without a guard; successful activations keep the native binding unchanged.
    """
    tracker = _tracker(engine)
    if tracker is None:
        return
    # Native adapters alias the live state and may share mutable pending
    # containers, then copy new bindings back to the canonical engine. Enroll
    # both before either object can mutate or publish that deferred marker.
    bindings = (tracker.engine, engine) if engine is not tracker.engine else (engine,)
    for pending_engine in bindings:
        key = (id(pending_engine), attribute)
        if key not in tracker.pending_before:
            value = pending_engine.__dict__.get(attribute, _MISSING)
            tracker.pending_before[key] = (pending_engine, attribute, _copy_pending(value, {}))


def retain_effect(engine, effect, receipt):
    tracker = _tracker(engine)
    if tracker is not None:
        if not isinstance(receipt, _CapturedOwner) or receipt.tracker is not tracker:
            raise CheckpointError("A deferred effect belongs to a different transaction.")
        tracker.retained[("effect_owner", id(effect))] = (effect, receipt)


def take_effect(engine, effect):
    tracker = _tracker(engine)
    if tracker is None:
        return None
    saved = tracker.retained.pop(("effect_owner", id(effect)), None)
    return saved[1] if saved is not None and saved[0] is effect else None


def observe_falls(engine):
    """Observe eligibility, without moving a creature or changing settle timing."""
    tracker = _tracker(engine)
    if tracker is not None:
        tracker.sample()


@contextmanager
def transaction(engine, actor, source_id):
    """Own the entire accepted transaction, including its final settlement.

    The tracker is engine behaviour (live play always had it on), so it is
    installed unconditionally; a failed or paused transaction rolls back the
    deferred bindings enrolled through preserve_pending.
    """
    tracker = _Tracker(engine, actor, source_id)
    token = _TRACKER.set(tracker)
    try:
        # The native deferred queue may legitimately be absent or None.
        preserve_pending(engine, "_typed_after_commit")
        tracker.sample(baseline=True)
        yield
    except BaseException:
        for pending_engine, attribute, previous in tracker.pending_before.values():
            if previous is _MISSING:
                pending_engine.__dict__.pop(attribute, None)
            else:
                pending_engine.__dict__[attribute] = previous
        raise
    finally:
        _TRACKER.reset(token)


@contextmanager
def _owned(tracker, owner):
    # Attribute any unrecorded parent change before opening a child. Attribute
    # the child's final change BEFORE restoring its parent, even when actual
    # falling is postponed until transaction settlement.
    tracker.sample()
    previous = tracker.owner
    tracker.owner = owner
    try:
        yield owner.view() if owner is not None else None
    except BaseException as original:
        # Observational extension dispatch may catch ordinary plugin errors and
        # keep the mutation that preceded them. Attribute that child's final
        # eligibility before restoring its parent, even on exceptional exit.
        try:
            tracker.sample()
        except BaseException as sampling_error:
            if (isinstance(original, (CheckpointError, ControllerPause))
                    or not isinstance(original, Exception)):
                raise original from sampling_error
            raise CheckpointError("Could not retain falling ownership after an activation failed.") from sampling_error
        raise
    else:
        tracker.sample()
    finally:
        tracker.owner = previous


@contextmanager
def activation(engine, actor, source_id, *, independent=True, continuation=False):
    """Scope an accepted independent activation, before costs through aftermath.

    ``independent=False`` joins only an already matching actor/source owner.
    ``continuation=True`` explicitly joins the same actor's owning activation
    even when a named attached rider has a different source ID.
    ``actor=None`` explicitly identifies an independent environmental effect.
    Callers still own legality, consent, economy, costs, events and rollback.
    """
    tracker = _tracker(engine)
    if tracker is None:
        yield None
        return
    if actor is not None and not tracker.bound(actor):
        raise CheckpointError("An activation must bind the exact live actor object.")
    owner = tracker.owner
    if (owner is not None and owner.actor is actor
            and (continuation or (not independent and owner.source_id == source_id))):
        yield owner.view()
        return
    opened = _Activation(actor, source_id)
    with _owned(tracker, opened) as view:
        yield view
        _paid(engine, opened)


def announce(engine):
    """The accepted action itself has resolved: say what its user paid for it."""
    tracker = _tracker(engine)
    if tracker is not None:
        _paid(engine, tracker.owner)


def paid(engine, actor):
    """What the running activation has cost this creature, by resource: what it paid, less what was refunded."""
    tracker = _tracker(engine)
    owner = tracker and tracker.owner
    return dict(owner.view().net_payments) if owner and owner.actor is actor else {}


def give_back(engine, actor, resource_id, amount, source_id):
    """"Costs 1 less, minimum 1": returns that much of what the running activation has cost, never the last point."""
    amount = min(amount, paid(engine, actor).get(resource_id, 0) - 1)
    if amount > 0:
        engine._gain_resource(actor, resource_id, amount, source_id)
        refunds = _tracker(engine).owner.refunds
        refunds[resource_id] = refunds.get(resource_id, 0) + amount


def _paid(engine, owner):
    """The "paid" on_event: an activation that spent its actor's own resources resolved. A refused, interrupted or
    rolled-back one raises before reaching here."""
    if owner.actor is not None and owner.payments:
        from .typed_reactions import on_event
        on_event(engine, {"kind": "paid", "actor": owner.actor, "subject": owner.actor, "source_id": owner.source_id,
                          "spent": tuple(sorted(owner.payments)), "amounts": dict(owner.payments)})


@contextmanager
def causal_scope(engine, receipt):
    """Resume a retained owner; never turn deferred paid effects into free ones."""
    tracker = _tracker(engine)
    if tracker is None:
        yield
        return
    if receipt is not None and (not isinstance(receipt, _CapturedOwner) or receipt.tracker is not tracker):
        raise CheckpointError("A deferred effect belongs to a different transaction.")
    with _owned(tracker, receipt.owner if receipt is not None else None):
        yield


@contextmanager
def falling_scope(engine, actor):
    tracker = _tracker(engine)
    if tracker is None:
        yield
        return
    tracker.sample()
    with _owned(tracker, tracker.fall_owners.get(id(actor))):
        yield


def payment(engine, actor, resource_id, amount, source_id=None):
    """Account a successful resource debit before its RESOURCE_SPENT callbacks.

    A drain of another creature is not the current activation owner's payment.
    Refunds do not erase having paid. Zero/negative amounts never classify a use.
    """
    tracker = _tracker(engine)
    if tracker is None or amount <= 0 or not tracker.bound(actor):
        return
    owner = tracker.owner
    if owner is None or owner.actor is not actor:
        return
    owner.payments[resource_id] = owner.payments.get(resource_id, 0) + amount
    key = (resource_id, owner.source_id if source_id is None else source_id)
    owner.payment_sources[key] = owner.payment_sources.get(key, 0) + amount


def refund(engine, actor, resource_id, amount, cost_source_id):
    """Record only explicit actual cost refunds; ordinary recovery is not a refund."""
    tracker = _tracker(engine)
    if tracker is None or amount <= 0 or not tracker.bound(actor):
        return
    owner = tracker.owner
    if owner is not None and owner.actor is actor:
        key = (resource_id, cost_source_id)
        actual = min(amount, max(0, owner.payment_sources.get(key, 0) - owner.refunded_sources.get(key, 0)))
        if actual:
            owner.refunded_sources[key] = owner.refunded_sources.get(key, 0) + actual
            owner.refunds[resource_id] = owner.refunds.get(resource_id, 0) + actual

from .destination_labels import destination_label, same_square_heights
from .read_queries import pure

#: What a destination question produced. ``square`` is the chosen cell, or None to stay put; ``asked`` says a
#: player was actually put on the spot (True for both using a square and declining to). A caller that has to word
#: its "nothing happened" line needs to tell a decline apart from a fight nobody is answering in, and only the
#: transport knows that: ``needle.ask`` returns an empty list for both.
Destination = NamedTuple("Destination", [("square", Any), ("asked", bool)])

#: The choice ids this module asks a square through, so a table picks the square on the map (see ``map_pick``).
DESTINATION_CHOICES = ("choice:needle.teleport_destination", "choice:needle.reaction_teleport", "choice:needle.shadow_slip_spot",
                       "choice:needle.subject_destination")


@pure
def destinations(engine: Any, actor: Any, feet: int, *, where: Any = None, action: Any = None,
                 viewer: Any = None, requires_sight: bool = True,
                 include_altitude: bool = False) -> list[Any]:
    """The picker's query: landings() kept only where the owning candidate restrictions allow the action there."""
    from .read_queries import candidate_pass
    with candidate_pass(engine):  # what does not depend on the square is asked once
        cells = landings(engine, actor, feet, where=where, action=action, viewer=viewer,
                         requires_sight=requires_sight, include_altitude=include_altitude)
        if not cells or action is None or action.target_kind != "SELF":
            return list(cells)
        from .action_legality import action_vetoed, vetoed
        from .gate2_runtime_models import CandidateKind
        if action_vetoed(engine, actor, action):
            return []
        kind = {"BONUS_ACTION": CandidateKind.BONUS_ACTION, "REACTION": CandidateKind.REACTION,
                "NONE": CandidateKind.OPTIONAL_RIDER}.get(str(action.economy), CandidateKind.ACTION)
        # This is a veto query, never an issued candidate. Only its destination varies.
        # landings already applied the teleport rule, and payment has already happened.
        row = engine._candidate(kind, actor, action.source_definition_id, action.display_name,
                                target_ids=(actor.entity_id,), destination=cells[0], metadata={"expected_damage": 0})
        return [cell for cell in cells if not vetoed(engine, actor, row.model_copy(update={"destination": cell}),
                                                     action, action_blocked=False)]


@pure
def landings(engine: Any, actor: Any, feet: int, *, where: Any = None, action: Any = None,
             viewer: Any = None, requires_sight: bool = True,
             include_altitude: bool = False) -> list[Any]:
    """Legal landings for actor's body/origin, visible to viewer (default actor), by landing_allowed alone.

    Gate4's AI menu uses this and applies candidate_allowed once, to each real offered candidate, in its own filter;
    destinations() adds that hook for the picker and every other caller.

    Self menus and subject_repositioning share this query. requires_sight
    defaults to True for every existing caller. Physical subject movement may
    explicitly waive sight when its printed rule only requires a legal space;
    geometry, occupancy and footprint checks still apply. include_altitude opts
    subject menus into full-volume landings at every height within range.
    Without include_altitude the self-teleport query walks the same standing
    levels as Gate4's menu (range(altitude_ceiling_z + 1) on a finite-height map,
    ground only otherwise). A square is offered only when falling.can_stand
    accepts it. One rule feeds the picker, the reaction teleport, the AI menu and
    the canonical menu.
    """
    from .read_queries import shared_query
    from .space import point
    viewer = actor if viewer is None else viewer
    anchors = landing_cells(engine, actor, action, where, viewer=viewer)
    walk = lambda: _landings(engine, actor, feet, where, action, viewer, requires_sight, include_altitude, anchors)
    if anchors is not None:
        return walk()
    # Without an anchor rule only the reach, the place words and the sight rule matter, so the price options of one
    # ability, and any other ability of the same reach, share one walk over the map.
    sighted = requires_sight and not sightless((getattr(action, "parameters", None) or {}).get("typed") or {})
    key = ("landings", id(actor), point(actor.position), id(viewer), point(viewer.position), feet, repr(where), sighted, include_altitude)
    return shared_query(engine, key, walk, refs=(actor, viewer))


def _landings(engine: Any, actor: Any, feet: int, where: Any, action: Any, viewer: Any, requires_sight: bool,
              include_altitude: bool, anchors: Any) -> list[Any]:
    from .gate2_runtime_models import Position
    from .falling import can_stand, remains_aloft
    from .candidate_knowledge import active as observed_query
    reach = max(0, int(feet)) // engine.grid.square_size_ft
    occupied = engine._occupied_volumes_except(actor.entity_id, observed=observed_query(engine))
    ys = range(max(0, actor.position.y - reach), min(engine.grid.height, actor.position.y + reach + 1))
    xs = range(max(0, actor.position.x - reach), min(engine.grid.width, actor.position.x + reach + 1))
    heights = range(max(0, actor.position.z - reach), actor.position.z + reach + 1) if include_altitude else standing_levels(engine)
    if anchors is None:
        spots = ((x, y, z) for y in ys for x in xs for z in heights)
    else:  # a printed anchor rule: walk only its cells, in the same (y, x, z) order
        spots = sorted((c for c in anchors if c[1] in ys and c[0] in xs and c[2] in heights), key=lambda c: (c[1], c[0], c[2]))
    out = []
    footprint, aloft = engine._footprint(actor), remains_aloft(engine, actor)
    for x, y, z in spots:
        cell = Position(x=x, y=y, z=z)
        if not engine.grid.volume_legal(cell, footprint=footprint, occupied_cells=occupied):
            continue
        if not can_stand(engine, actor, cell, aloft):
            continue  # a landing needs ground or a solid top; free air is never a landing
        if landing_allowed(engine, actor, cell, feet, where=where, action=action, viewer=viewer,
                           requires_sight=requires_sight, volume_checked=True, anchors_checked=True):
            out.append(cell)
    return out


def _areas_named(engine: Any, actor: Any, name: str) -> list[Any]:
    """The areas of that name that ``actor`` or an ally of its owns."""
    if name.startswith(("same:", "other:")):
        relation, area = name.split(":", 1)
        return [zone for zone in zones.owned(engine, actor, area) if zones._inside(engine, actor, zone) == (relation == "same")]
    return [zone for owner in engine.state.actors.values() if owner.team_id == actor.team_id for zone in zones.owned(engine, owner, name)]


def landing_cells(engine: Any, actor: Any, action: Any, where: Any = None, *, viewer: Any = None) -> frozenset | None:
    """The finite set of (x, y, z) cells printed anchor rules allow this teleport to land in, or None (no anchor rule).

    ``{"center": "Beacon", "within_ft": 10, "visible_ft": 60}`` measures from allied centers visible within reach.
    A ``teleport_landing_cells`` provider answers for its own ability ("lands only next to a creature bearing your
    Blood Thread") with the (x, y, z) cells that rule allows, or None; cells past the map edge are dropped here, once. The landing queries then walk only those cells instead
    of every square in reach; several answers intersect.
    """
    typed = (getattr(action, "parameters", None) or {}).get("typed") or {}
    if where is None and isinstance(places := teleport_requirement(typed), list):
        # The canonical menu asks for anchors only. Use the same alternatives as the square picker.
        from .typed_executor import teleport_reach
        reach = teleport_reach(engine, actor, action)
        from .gate2_runtime_models import Position
        return frozenset((x, y, z) for z in standing_levels(engine) for x in range(engine.grid.width) for y in range(engine.grid.height)
                         if landing_allowed(engine, actor, Position(x=x, y=y, z=z), reach, where=places, requires_sight=False,
                                            volume_checked=True, anchors_checked=True))
    where = where or teleport_requirement(typed) or ""
    if not isinstance(where, str):  # a list of places: landing_allowed reads each square against it
        if "center" in where:
            radius = where["within_ft"] // engine.grid.square_size_ft
            return frozenset((cell.x, cell.y, cell.z) for zone in _areas_named(engine, actor, where["center"])
                             if not where.get("visible_ft") or (engine._distance_actor_to_cell(viewer, zone.center) <= where["visible_ft"]
                             and senses.perceives(engine, viewer, senses.cell_probe(zone.center)))
                             for cell in engine.grid.cells_in_radius(zone.center, radius))
        return None
    if "|" in where:  # any of these places
        return frozenset().union(*(landing_cells(engine, actor, action, one) or () for one in where.split("|")))
    from . import action_geometry
    from .read_queries import shared_query
    from .space import point
    # Every landing square on offer is checked against this same area: laid out once, not once per square.
    key = ("landing_cells", id(actor), point(actor.position), point(action_geometry.point(engine, actor)), id(action), where)
    return shared_query(engine, key, lambda: _landing_cells(engine, actor, action, where), refs=(actor, action))


def _landing_cells(engine: Any, actor: Any, action: Any, where: str) -> frozenset | None:
    from .gate2_runtime_models import Position
    levels = standing_levels(engine)

    if where == "visited":
        return frozenset((cell["x"], cell["y"], cell.get("z", 0)) for event in engine.events
                         if event.event_type == "MOVEMENT_COMMITTED" and event.actor_id == actor.entity_id
                         for cell in event.payload["path"])
    if where.startswith("next_to:"):  # "a space adjacent to any Bloodied creature": next to one in any of these states
        from .event_filters import _in_state
        from .target_knowledge import can_see

        size = engine._footprint(actor)
        near = [(other.position, engine._footprint(other)) for other in engine.state.actors.values()
                if other is not actor and can_see(engine, actor, other)
                and any(_in_state(engine, actor, other, state.strip()) for state in where[8:].split(","))]
        return frozenset((at.x + dx, at.y + dy, at.z) for at, wide in near
                         for dx in range(-size.width_cells, wide.width_cells + 1) for dy in range(-size.height_cells, wide.height_cells + 1))
    if where.startswith("marked:"):  # to one of the mover's marks: its square, or one beside the creature that bears it
        from .action_geometry import mark_cells

        return frozenset((cell.x + dx, cell.y + dy, cell.z) for cell in mark_cells(engine, actor, where[len("marked:"):])
                         for dx in (-1, 0, 1) for dy in (-1, 0, 1))
    if where == "origin":  # where the technique or attack in flight starts from
        from .action_geometry import point

        start = point(engine, actor)
        return frozenset({(start.x, start.y, start.z)})
    if where == "water":
        from .swimming import in_water

        return frozenset((x, y, z) for x in range(engine.grid.width) for y in range(engine.grid.height) for z in levels
                         if in_water(engine, actor, Position(x=x, y=y, z=z)))
    if where == "behind_barrier":  # the far side of a wall: a square no straight line reaches
        here = engine._effect_cells(actor)
        return frozenset((x, y, z) for x in range(engine.grid.width) for y in range(engine.grid.height) for z in levels
                         if not engine.grid.line_of_sight_between_cell_sets(here, (Position(x=x, y=y, z=z),)))
    if where == "remains":  # next to any of them
        from .area_safety import beside_remains
        return beside_remains(engine, actor)
    if where and where not in ("beside_ally", "darkness", "lit", "shadowed", "across a threshold") and not where.startswith(("beside:", "within_5:")):
        return frozenset((c.x, c.y, z) for zone in _areas_named(engine, actor, where) for c in zone.affected_cells
                         for z in levels if zones._inside(engine, actor, zone, position=Position(x=c.x, y=c.y, z=z)))
    if not where.startswith(("beside:", "within_5:")):
        return None
    from . import summons
    if where.startswith("within_5:"):  # beside any of these: whoever's ground of that name, a creature in that state or bearing that mark
        from .event_filters import _in_state
        from .typed_executor import bears_mark

        creatures = [who for who in engine.state.actors.values() if who.active]
        near = {(cell.x, cell.y) for name in where[9:].split(",") for owner in engine.state.actors.values()
                for zone in zones.owned(engine, owner, name) for cell in zone.affected_cells}
        near |= {(who.position.x, who.position.y) for name in where[9:].split(",") for who in creatures if who is not actor
                 and (_in_state(engine, actor, who, name) or any(bears_mark(who, owner, name) for owner in engine.state.actors))}
        return frozenset((x + dx, y + dy, z) for x, y in near for dx in (-1, 0, 1) for dy in (-1, 0, 1) for z in levels)
    # From beside one of the mover's own anchors to beside another. The row's reach is the printed distance between
    # the two anchors plus the 5 feet allowed at each end.
    from .typed_executor import teleport_reach
    team, named = where[7:].startswith("allied "), where[7:].removeprefix("allied ").replace("_", " ").replace("+", "|")  # "between their ally's anchors"
    # An area (or a summoned creature) that counts as one of the anchors is an anchor in each of its squares.
    anchors = [cell for zone in (_areas_named if team else zones.owned)(engine, actor, named)
               for cell in (zone.affected_cells if {kind.lower() for kind in zones._kinds(zone.trigger_profile)} & set(named.lower().split("|")) else (zone.center,))]
    anchors += [creature.position for creature in summons.counted_as(engine, actor, named)]
    from .event_filters import _in_state
    anchors += [holder.position for holder in engine.state.actors.values() if holder.active and _in_state(engine, actor, holder, where[7:])]
    between = (teleport_reach(engine, actor, action) or 0) - 10
    apart = engine.grid.distance_ft
    links = next((row["links"] for row in action.parameters["typed"].get("effects") or [] if row.get("links")), None)  # "Connected": [[state of the mover, feet], ...]

    def linked(first: Any) -> list[Any]:
        """The anchors a chain of links, none longer than the printed distance, joins to this one."""
        if not links:
            return anchors
        hop = next(feet for state, feet in links if not state or _in_state(engine, actor, actor, state))
        chain = [first]
        for at in chain:
            chain += [cell for cell in anchors if cell not in chain and apart(at, cell) <= hop]
        return chain

    ends = [second for first in anchors if apart(actor.position, first) <= 5 for second in linked(first)
            if first != second and apart(first, second) <= between]
    return frozenset((end.x + dx, end.y + dy, end.z) for end in ends for dx in (-1, 0, 1) for dy in (-1, 0, 1))


def anchor_denial(engine: Any, actor: Any, action: Any, base: Any) -> list[Any]:
    """An anchor rule that leaves no landing refuses the action as its candidate restriction, as the veto it replaced."""
    from .action_legality import deny
    return deny(action.source_definition_id, "CANDIDATE_UNAVAILABILITY", "There is no place in range this can take you to right now.", stage=2)


def standing_levels(engine: Any) -> range:
    """Altitude indexes a self-teleport may land on: Gate4's menu levels, shared by every menu."""
    if not getattr(engine.grid, "finite_heights", False):
        return range(1)
    return range(int(engine.grid.altitude_ceiling_z) + 1)


def landing_allowed(engine: Any, actor: Any, cell: Any, feet: int, *, where: Any = None,
                    action: Any = None, viewer: Any = None, requires_sight: bool = True,
                    volume_checked: bool = False, anchors_checked: bool = False) -> bool:
    """Pure geometry/perception query, without dispatching candidate hooks.

    Player candidate validation uses this with the original action, so its
    landing policy survives rechecks without recursively validating candidates.
    Query-only projected footprints are never registered, mutated or persisted.
    requires_sight=False (physical subject movement whose printed rule only needs a legal space) skips the sight,
    blindness and hiding checks; geometry, occupancy and footprint checks still apply. volume_checked means the
    caller already ran the full-volume placement check and falling.can_stand; anchors_checked means it walked only landing_cells().
    """
    from .read_queries import shared_query
    if cell is None or cell == actor.position or engine.grid.distance_ft(actor.position, cell) > feet:
        return False
    viewer = actor if viewer is None else viewer
    if not anchors_checked and (anchors := landing_cells(engine, actor, action, where, viewer=viewer)) is not None \
            and (cell.x, cell.y, cell.z) not in anchors:
        return False
    if not volume_checked:
        from .candidate_knowledge import active as observed_query
        occupied = shared_query(engine, ("landing_occupied", id(actor), actor.position),
            lambda: engine._occupied_volumes_except(actor.entity_id, observed=observed_query(engine)), refs=(actor,))
        legal = engine.grid.volume_legal(cell, footprint=engine._footprint(actor), occupied_cells=occupied)
        # A free volume is not yet a standing place: an aerial square needs support or a
        # means to stay aloft. The one landing rule is falling.can_stand, shared with the menu.
        if not legal or not falling.can_stand(engine, actor, cell):
            return False
    if requires_sight and not sightless((getattr(action, "parameters", None) or {}).get("typed") or {}):
        if not engine._line_of_sight_actor_to_cell(viewer, cell):
            return False
        seen = shared_query(engine, ("landing_body", id(actor), cell.x, cell.y, cell.z),
                            lambda: actor.model_copy(update={"position": cell, "conditions": {}}), refs=(actor,))
        blinded = shared_query(engine, ("landing_blinded", id(viewer)), lambda: any(
            c.condition_id in senses.rules()["blinded_conditions"] for c in viewer.conditions.values()), refs=(viewer,))
        if blinded and not senses.perceives_without_sight(engine, viewer, seen):
            return False
        if zones.hidden_from(engine, viewer, seen):
            return False
    # The printed destination: "darkness" (from shadow to shadow), "shadowed" (only the landing), or the actor's or its
    # ally's own area of that name ("smoke veil").
    # A list of them: any one will do. A row {"beside": "ally"|"enemy"|"any", "within_ft": 5, "state": <who counts>,
    # "while": <the actor's own state>} is a square that near such a creature.
    if isinstance(where, list):
        return any(landing_allowed(engine, actor, cell, feet, where=one, volume_checked=True, anchors_checked=True,
                                   requires_sight=False) for one in where)
    if isinstance(where, dict):
        if "center" in where:
            return True
        from .event_filters import _in_state, _related
        return (not where.get("while") or _in_state(engine, actor, actor, where["while"])) and any(
            other.active and other is not actor and _related(engine, actor, other, where["beside"])
            and engine._distance_actor_to_cell(other, cell) <= where.get("within_ft", 5)
            and any(_in_state(engine, actor, other, one) for one in where["state"]) for other in engine.state.actors.values())
    if where == "beside_ally":
        return any(ally.active and ally is not actor and ally.team_id == actor.team_id
                   and engine._distance_actor_to_cell(ally, cell) <= 10 for ally in engine.state.actors.values())
    if where == "darkness":
        return motion.obscured(engine, actor) and motion.obscured_at(engine, cell)
    if where == "lit":
        from . import lighting
        return lighting.seen_level(engine, None, cell) > lighting.DARK
    if where == "shadowed":
        return motion.obscured_at(engine, cell)
    if where == "across a threshold":
        return zones.crosses_threshold(engine, actor, actor.position, cell)
    if where and ("|" in where or where.startswith("within_5:") or where in ("visited", "remains", "origin", "water", "behind_barrier") or where.startswith(("beside:", "next_to:", "marked:"))):
        return True  # the anchor cells above are the whole rule
    if where:
        areas = shared_query(engine, ("landing_areas", id(actor), actor.position, where),
                             lambda: _areas_named(engine, actor, where), refs=(actor,))
        return any(zones._inside(engine, actor, zone, position=cell) for zone in areas)
    return True


def player_controls(engine: Any, actor: Any) -> bool:
    """Use the native explicit-player control modes; headless/AI replays are inert."""
    return getattr(engine, "typed_control_modes", {}).get(actor.entity_id) in {
        "MANUAL", "SUGGESTED"}


def bound_destination(ctx: Any, row: dict[str, Any], reach: int) -> Destination | None:
    """A menu-bound square is a candidate default, not the player's answer."""
    if not player_controls(ctx.engine, ctx.actor):
        return None
    answer = ask_destination(ctx, reach, name=str(ctx.action.display_name))
    if not answer.asked and getattr(ctx.engine, "_gate4_reaction_provider", None) is None:
        return None  # no player transport: preserve explicit headless/replay binding
    # No legal landing cell must never fall back to the stale candidate default.
    return Destination(answer.square, True)


def player_candidate(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    """Narrow player self-teleport menus through the same query as the picker.
    With ``landing: true`` the area aim itself must be a legal landing.

    Gate4 owns AI/canonical enumeration; this hook rechecks explicit players.
    """
    if action and ((action.parameters.get("typed") or {}).get("area") or {}).get("landing"):
        return landing_allowed(engine, actor, candidate.destination, action.range_ft, action=action)
    for row in sightless((getattr(action, "parameters", None) or {}).get("typed") or {}):  # "if no legal space exists, it is not consumed"
        return bool(landings(engine, actor, row["distance_ft"], where=row.get("where"), action=action))
    if (not player_controls(engine, actor) or not (candidate.metadata or {}).get("teleport")
            or not self_teleport_action(action)):
        return None
    from .typed_executor import teleport_reach
    reach = teleport_reach(engine, actor, action)
    if reach is None:
        return None
    typed = (action.parameters or {}).get("typed") or {}
    return landing_allowed(engine, actor, candidate.destination, reach,
                           where=teleport_requirement(typed), action=action)


def self_teleport_action(action: Any) -> bool:
    """Actual self teleports, excluding the shared picks_destination placement flag.

    Domain Armament and summon commands use that flag too; placing another
    creature/object must keep its native placement rather than submit a default.
    """
    typed = (getattr(action, "parameters", None) or {}).get("typed") or {}
    return any(isinstance(row, dict) and row.get("applies_to") in (None, "self")
               and (row.get("type") == "teleport" or
                    (row.get("type") == "movement" and row.get("mode") == "teleport"))
               for row in typed.get("effects") or [])


def chooses_landing(action: Any) -> bool:
    """A first, unconditional self hop can be aimed before the action starts."""
    effects = (action.parameters.get("typed") or {}).get("effects") or []
    if not effects:
        return False
    first = effects[0]
    return (first.get("type") == "teleport" and first.get("applies_to") in (None, "self")
            and not any(first.get(k) for k in ("on", "optional", "within_ft_of_target", "to"))
            and first.get("sight") is not False)


def hop_reach(ctx: Any, row: dict[str, Any], reach: int) -> int:
    """Resolve a range-only parser duplicate to one unambiguous self-teleport.

    Explicit distances retain their own identities. A null-distance ``within_range``
    movement row represents the explicit teleport only when all self teleport rows
    agree on its reach; ambiguous multi-hop actions keep separate identities.
    """
    if (row.get("type") != "movement" or row.get("mode") != "teleport"
            or row.get("distance_ft") is not None or not row.get("within_range")):
        return reach
    reaches = set()
    for other in ctx.typed.get("effects") or []:
        if other.get("type") != "teleport" or other.get("applies_to") not in (None, "self"):
            continue
        token = other.get("distance_ft")
        if token == "speed":
            reaches.add(ctx.engine._effective_speed(ctx.actor))
        elif token == "half_speed":
            reaches.add(ctx.engine._effective_speed(ctx.actor) // 2)
        elif str(token or "").isdigit():
            reaches.add(int(token))
    return next(iter(reaches)) if len(reaches) == 1 else reach


def teleport_requirement(typed: dict[str, Any]) -> Any:
    """Read the bound-menu contract: top-level requirement takes precedence."""
    return typed.get("teleport_where") or next(
        (row.get("where") for row in typed.get("effects") or []
         if row.get("type") == "teleport" and row.get("where")), None)


def hop_key(ctx: Any, reach: int) -> str:
    """The identity of one represented hop, so its answer is asked once and shared.

    Empty Step, Sand Burrow Step and Fold Step each carry a ``teleport`` row *and* the parser's
    ``movement(mode=teleport)`` row for one hop; the compiler copies both (combat/factory_compiler.py) and the
    executor runs both rows of one Context, so a question per row asks twice and, with the answer, teleports twice
    for one payment. The key is the use (intent), the creature that moves, the ability, the reach and the aimed
    target: every row spelling out the same teleport for that use shares it, and a second, genuinely different hop
    (the same ability again for a different target) does not.
    """
    intent = getattr(ctx, "intent", None) or getattr(getattr(ctx, "engine", None), "_active_intent", None)
    actor = getattr(ctx, "actor", None)
    return ":".join(["teleport_hop", str(getattr(intent, "intent_id", "") or ""),
                     str(getattr(actor, "entity_id", "") or ""), str(getattr(ctx, "source", "") or ""),
                     str(int(reach or 0)),
                     ",".join(str(getattr(target, "entity_id", "")) for target in (getattr(ctx, "targets", None) or []))])


def payment_text(ctx: Any) -> str:
    """Describe the compiled economy slot and resource pools paid for this use."""
    action = ctx.action
    economy = str(action.economy)
    slot = {"ACTION": "the Action", "BONUS_ACTION": "the Bonus Action", "REACTION": "the Reaction"}.get(economy)
    paid = [slot] if slot else []
    for resource, amount in action.costs:
        if amount > 0 and not resource.startswith("resource:uses."):  # how often it may be used is no payment
            name = resource.rsplit(".", 1)[-1].replace("_", " ").title()
            paid.append(f"{amount} {name} from its resource pool")
    return (" and ".join(paid) + (" remains" if len(paid) == 1 else " remain") + " spent either way") if paid else "no action or resource is spent"


def map_pick(engine: Any, choice: dict, context: dict) -> dict | None:
    """A teleport's landing square is picked by clicking the map, not from a list of squares.

    A teleport is the one decision whose options are *places* rather than creatures or
    consequences, so the main map already draws them: the table highlights every legal square and the player
    clicks one, the same way Darkness and the other area placements are placed (Esc cancels).

    This is a presentation vote, not a rule: the squares, their option ids, their labels and the
    stay-put option are the transport's, and the answer rides the same candidate/destination binding as
    before, so nothing about what is legal or what happens next changes. It fires only for the registered
    destination questions this module asks (``DESTINATION_CHOICES``), so it is inert for every other choice
    in the game, for an AI combatant (which is never asked at all) and for any table that does not run this
    plug-in. The general seam lives in ``combat/choice_presentation.py`` ``map_pick``.
    """
    if str((context or {}).get("reaction_source_id") or "") not in DESTINATION_CHOICES:
        return None
    if (context or {}).get("reaction_source_id") == "choice:needle.subject_destination":
        subject = engine.state.actors.get((context or {}).get("affected_id"))
        name = subject.display_name if subject is not None else "the affected creature"
        return {"instruction": f"Click a highlighted square to move {name} there.",
                "cancel_label": "Leave them here"}
    return {"instruction": "Click a highlighted square to land there.",
            "cancel_label": "Stay here"}


def ask_destination(ctx: Any, reach: int, *, name: str = "", destination_filter: Any = None,
                    where: Any = None) -> "Destination":
    """Ask who is asking where to land; ``Destination`` says the square and whether anyone was asked.

    Shared by every self-teleport: combat/typed_executor.py ``block_movement`` calls it when a self-scoped
    teleport row has no square bound to the action. The question is asked through the bounded choice transport, so
    it is a real player decision: it pauses, it is labelled with the ability and the creature, and a reaction that
    interrupts between paying the cost and choosing does not drop it. Only a person answers it -- an AI combatant,
    an engine with no recorded control mode, no transport, and an ability with nowhere legal to land all keep the
    caller's own behaviour, so saved fights replay unchanged. Declining stays put; payment_on_accept says the
    caller pays only if the destination is accepted, rather than spending the cost either way.
    ``asked`` tells the caller which of the two happened, so it can word its line for the case that really occurred.
    One hop is asked once, however many rows spell it out (see ``hop_key``). ``where``: the row's own place.
    """
    from .needle import CHOICE, answered, ask, cell_id, checkpoint_id, position_of

    engine, actor = getattr(ctx, "engine", None), getattr(ctx, "actor", None)
    hops = getattr(ctx, "hop_destination", None)
    key = hop_key(ctx, reach)
    if isinstance(hops, dict) and key in hops:
        return hops[key]  # another row already spelled out this same hop; the one answer stands
    nothing = Destination(None, False)
    if engine is None or actor is None or not getattr(actor, "active", False) or int(reach or 0) <= 0:
        return nothing
    # Only a person answers this question. An AI combatant keeps whatever automatic choice it already had, and an
    # engine with no recorded control mode (a headless replay, the built-in AI) keeps the old behaviour, so saved
    # fights replay unchanged. Same test combat/gate2_engine.py uses for "explicit player movement".
    if not player_controls(engine, actor):
        return nothing
    cells = destinations(engine, actor, int(reach), where=where or teleport_requirement(ctx.typed), action=ctx.action)
    if destination_filter is not None:
        cells = [cell for cell in cells if destination_filter(cell)]
    if not cells:
        return nothing
    order = sorted(cells, key=lambda cell: (cell.y, cell.x))
    options = [cell_id(cell) for cell in order]
    label = name or str(getattr(getattr(ctx, "action", None), "display_name", "") or "Teleport")
    choice_id = CHOICE + "teleport_destination"
    checkpoint = checkpoint_id(engine, "teleport_destination", actor.entity_id)
    heights = same_square_heights(order)
    labels = {cell_id(cell): destination_label(f"Teleport to {cell.x},{cell.y}", cell,
                                               levels=heights[(cell.x, cell.y)]) for cell in order}
    chosen = ask(engine, ctx.intent, checkpoint, actor, choice_id, options,
                 labels=labels,
                 preferred=options[:1], allow_decline=True, name=label, default="decline",
                 target_id=actor.entity_id, prompt_context={"affected_id": actor.entity_id, "cost": "none"},
                 prompt=(f"{label}: {actor.display_name} chooses a highlighted, unoccupied square up to {reach} feet "
                         f"away that meets this ability's destination rules, and teleports there, or stays where it is. "
                         f"A teleport costs no movement; "
                         f"{payment_text(ctx)}."))
    answer = Destination(position_of(chosen[0]) if chosen else None, answered(engine, checkpoint, actor, choice_id))
    if isinstance(hops, dict):
        hops[key] = answer
    return answer


def reaction_teleport(ctx: Any, row: dict[str, Any]) -> bool:
    """Resolve the shared hop; return whether a legal destination was accepted.

    Optional grants may commit their own cost/allowance only after True. A
    declined landing or absence of visible legal squares returns False.
    Ordinary effect callers may ignore the result; their behavior is unchanged.
    """
    from dataclasses import replace

    from .typed_executor import run_effects
    from .needle import CHOICE, ask, cell_id, checkpoint_id, position_of

    feet = int(row.get("distance_ft") or 0)
    if reach := row.get("ally_within_ft"):
        from .save_context import pick
        allies = {a.entity_id: a.display_name for a in ctx.engine.state.actors.values()
                  if a.active and a is not ctx.actor and a.team_id == ctx.actor.team_id
                  and ctx.engine._distance_actor_to_actor(ctx.actor, a) <= reach}
        if not allies or not (chosen := pick(ctx.engine, ctx.actor, "passenger", ctx.action.display_name,
                                            list(allies), subject=ctx.actor, labels=allies)):
            return False
        # The passenger chooses a landing or declines, keeping the original attack target as the anchor.
        ctx = replace(ctx, actor=ctx.engine.state.actors[chosen[0]])
    if row.get("applies_to") == "ally":  # the ally this Reaction protects; the user, when it protects itself
        ctx = replace(ctx, actor=ctx.engine.state.actors.get(ctx.typed.get("protects")) or ctx.actor)
    actor = ctx.actor
    if not actor.active or feet <= 0:
        return False
    cells = destinations(ctx.engine, actor, feet, where=row.get("where"), requires_sight=row.get("sight") is not False)
    if row.get("beside_target"):
        cells = [cell for cell in cells if ctx.engine._distance_actor_to_cell(ctx.target, cell) <= 5]
    if only := row.get("destination_filter"):
        cells = [cell for cell in cells if only(cell)]
    if not cells:
        return False
    away = ctx.target if ctx.target is not None and ctx.target is not actor else None
    order = sorted(cells, key=lambda cell: (-(ctx.engine.grid.distance_ft(cell, away.position) if away is not None else 0), cell.y, cell.x))
    if not player_controls(ctx.engine, actor):
        order = order[:16]  # retain the historical AI choice inputs exactly
    options = [cell_id(cell) for cell in order]
    name = str(row.get("name") or ctx.action.display_name)
    # A hop granted by a Reaction names what set it off, in the printed words, so the question names the
    # ability, the triggering action and the creature.  The row's own ``trigger`` is kept when it has one.
    # The action actually in flight and the creature that used it are named, so the
    # question says "after Mo Ruo's Sever the Standard" instead of the row's own generic phrase.  A row with
    # no ``trigger`` is still named by the real action in flight; without one in flight the row keeps its
    # own words exactly as before.
    from . import reaction_trigger

    trigger = reaction_trigger.described(ctx, str(row.get("trigger") or ""), label=name, with_creature=True)
    opening = f"{name}: after {trigger}," if trigger else f"{name}:"
    heights = same_square_heights(order)
    labels = {cell_id(cell): destination_label(f"Teleport to {cell.x},{cell.y}", cell,
                                               levels=heights[(cell.x, cell.y)]) for cell in order}
    chosen = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, "reaction_teleport", actor.entity_id), actor, CHOICE + "reaction_teleport",
                 options, labels=labels, preferred=options[:1], allow_decline=True,
                 name=name, prompt=f"{opening} {actor.display_name} may teleport up to {feet} feet to a square it can see (or stay where it is).")
    if not chosen:
        return False
    # This hop has its own destination, even when its parent action aimed a landing burst.
    departure = actor.position
    run_effects(ctx, [{"type": "teleport", "applies_to": "self", "distance_ft": feet, "cell": position_of(chosen[0]),
                       "evidence": row.get("evidence") or f"teleport up to {feet} feet"}])
    if row.get("then") and actor.position != departure:
        run_effects(ctx, row["then"])
    return True
