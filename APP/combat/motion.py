"""Movement passives (Tabik Damu's Athletics, Flowing
River and Shinobi features).

Each is a "motion" row in the bundle's typed_passives (combat/rules/feature_blocks.json, compiled by
combat/typed_reactions.py compile_blocks); the engine asks this module at the moments below. A fight saved before these
rows existed has none, so it replays unchanged.

  speed_bonus       +ft to its Speed (Swift Movement, "while holding Martial Focus")
  ignore_difficult  nonmagical difficult terrain costs it nothing extra (Unimpeded Positioning, while holding Martial
                    Focus; Silent Step, while obscured) -- the map's own difficult squares and painted terrain, never an
                    area made by an ability; with ``"magical": true`` (Juggernaut: "ignore difficult terrain", no
                    "nonmagical" in the text) an area's difficult ground costs it nothing extra either
  difficult_exempt  an AREA-scoped benefit publishes the squares it ignores here (Formations'
                    Court of the Ninefold Array, Sand Step, Death's Court of the Ninth Grave), so a servant
                    that walked out of the area pays again on its next step
  terrain_immunity  named terrain exemptions and their owner and parts
  oa_disadvantage   opportunity attacks against it have Disadvantage
  no_oa             no opportunity attack against it while it moves in this ``gait`` (["fly"]); in any, without one
  no_oa_marked      no opportunity attack against it from a creature bearing its "mark"
  regain_focus      taking one of these as its Action regains Martial Focus (Coordinated Movement: Dash, Disengage;
                    Gather the Current: Dodge, Disengage)
  hide_advantage    Advantage on checks to Hide while obscured (Silent Step)
  hide_shared       allies within ``range_ft`` that may hide, up to its Proficiency Bonus, share its Stealth roll
  hide_kept         an attack does not give it away: ``on`` "drop" (it dropped the target) or "miss" (once a turn), ``of`` these abilities only
  hidden_also       what its Stalker talents count beside Hidden (combat/stealth.py stalks)
  found_worse       a searcher bearing its ``mark`` has Disadvantage to find it
  speed_floor       ordinary effects cannot reduce its Speed below its normal value (Juggernaut): a typed Speed penalty or
                    "halve its Speed" is not applied to it (typed_executor _modifier); an effect that sets its Speed to 0,
                    and the Grappled / Restrained conditions, still work

"While" conditions: "martial_focus" (it holds Martial Focus), "obscured" (it stands in Dim Light or darkness -- an
unlit square of the map -- or in smoke, fog or an area that is lightly or heavily obscured; FD-19 made the light part
of that answer, combat/lighting.py), "condition:<id>" (it bears that condition: Juggernaut's Adrenaline marker,
"condition:typed.body_adrenaline_juggernaut"), "inside <area>" / "near <area>" (event_filters: an area of its own) and "holds 1 <pool>".
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from itertools import combinations
from typing import Any, Iterator, NamedTuple
from .relation_models import opposed
from . import typed_executor
from .read_queries import memo, shared_query
from .source_compilation import has_trait
from .space import point
from .movement_sequences import enabled

FOCUS = "resource:core.martial_focus"
ACTIONS = {"system:combat.dash": "dash", "system:combat.disengage": "disengage", "system:combat.dodge": "dodge"}


def _rows(engine: Any, actor: Any, kind: str) -> list[dict[str, Any]]:
    from .borrowed_abilities import loan_rows
    return [row for row in [*(getattr(engine, "typed_passive_rows", {}) or {}).get(actor.entity_id, []), *loan_rows(engine, actor)]
            if row.get("block") == "motion" and row.get("kind") == kind
            and enabled(engine, actor, row.get('feature_id'))]


def _obscuring(engine: Any) -> list[Any]:
    """The areas of darkness, smoke, fog or any obscurement, walls aside."""
    from . import zones

    def dims(profile: dict[str, Any], visual: dict[str, Any]) -> bool:
        return not profile.get("wall") and (profile.get("obscured") in ("light", "heavy") or bool(visual.get("darkness"))
                                            or visual.get("material") in ("darkness", "smoke", "fog"))

    return [zone for zone in zones.typed_zones(engine) if dims(zone.trigger_profile, zone.trigger_profile.get("visual") or {})]


def obscured(engine: Any, actor: Any) -> bool:
    from . import lighting, zones

    # An unlit square is obscurity too: Dim Light is lightly obscured and Dark is heavily obscured
    # (docs/specs/LIGHTING_SPEC.md §2.4, §5.2 row 6). With no light data on the map every square is Bright.
    # Where the creature stands is one fact for every landing it is offered.
    return shared_query(engine, ("obscured", id(actor), point(actor.position)), lambda: (
        any(zones._inside(engine, actor, zone) for zone in _obscuring(engine))
        or lighting.obscured(engine, actor, actor.position)), refs=(actor,))


def obscured_at(engine: Any, position: Any) -> bool:
    """Whether a square lies in darkness, smoke, fog or an obscured area (Step Through Darkness's destination)."""
    from . import lighting

    squares = shared_query(engine, ("obscured_squares",), lambda: {
        (cell.x, cell.y) for zone in _obscuring(engine) for cell in zone.affected_cells})
    return (position.x, position.y) in squares or lighting.obscured(engine, None, position)


def resource_gate(row: dict[str, Any], resources: dict[str, int]) -> bool | None:
    """Whether the resources allow this motion; None when it asks for something else than a resource."""
    need = row.get("while")
    if not need:
        return True
    if need == "martial_focus":
        return resources.get(FOCUS, 0) >= 1
    return None


def _holds(engine: Any, actor: Any, row: dict[str, Any]) -> bool:
    if row.get("self"):  # states the creature must be in, as on the other blocks (an item's part: it is borne)
        from .event_filters import _in_state

        if not _in_state(engine, actor, actor, row["self"]):
            return False
    gate = resource_gate(row, actor.resources)
    if gate is not None:
        return gate
    need = row.get("while")
    if need == "obscured":
        return obscured(engine, actor)
    if need in ("below_half", "bloodied"):
        from . import effect_eligibility

        return effect_eligibility.holds(actor, need)
    if isinstance(need, str) and need.startswith("condition:"):
        return any(condition.condition_id == need for condition in actor.conditions.values())
    if need == "armored" or need.startswith(("inside ", "near ", "holds ")):
        from .event_filters import _in_state

        return _in_state(engine, actor, actor, need)
    return True


def _active(engine: Any, actor: Any, kind: str) -> list[dict[str, Any]]:
    return [row for row in _rows(engine, actor, kind) if _holds(engine, actor, row)]


def speed_adjustment(engine: Any, actor: Any, *, replacing_source: str | None = None,
                     movement_mode: str | None = None) -> int:
    """Live fixed Speed adjustments, before zero floors, halving and passive bonuses.

    Shared by base Speed, Speed-setting effects and bonuses derived from walking
    Speed. movement_mode selects only that mode's keyed modifiers; None selects
    legacy WALK-scoped rows and conditions. ADD speed_ft modifiers and condition speed_delta sum normally. Negative
    Speed rows from one activation combine; across activations only that
    source's strongest (most negative) application contributes.

    A setting effect may pass replacing_source to omit the integer ADD modifiers
    its first effect is about to refresh. Conditions still count. This query does
    not apply grapple/life-state/Speed-zero overrides or call Speed hooks: deriving
    an adjustment must not bake temporary immobilization into a later bonus, or
    recursively ask a bonus for itself. No state, events or rolls are changed.
    """
    speed_modifiers = [m for m in actor.modifiers.values()
                        if m.target_field == "speed_ft" and m.operation == "ADD"
                        and m.movement_mode == movement_mode
                        and (movement_mode is None or not m.consumed)
                        and not (replacing_source is not None and m.source_definition_id == replacing_source
                                 and isinstance(m.value, int))]
    # Negative Speed rows from one source definition are non-stacking across
    # activations: keep that source's strongest active application, while
    # retaining every row for independent expiry. Rows created by one typed
    # activation share an application identity and applier and combine first,
    # as required by typed_executor._modifier. One activation is identified
    # by its application identity *and* its applier, because one table intent
    # can carry deliveries from several owners -- each arriving area runs its
    # own save under the movement intent that brought the creature in
    # (combat/zones.py) -- so two owners failing under that one intent are
    # two independent activations, not one doubled penalty. Rows with no
    # identity fall back to the applier alone, which keeps directly applied
    # rows owned by different creatures from merging as well.
    applications: dict[tuple[str, str | None, str | None], int] = {}
    for modifier in speed_modifiers:
        value = int(modifier.value)
        if value < 0:
            key = (modifier.source_definition_id, modifier.application_id, modifier.source_actor_id)
            if modifier.application_id is None:
                applications[key] = min(applications.get(key, value), value)
            else:
                applications[key] = applications.get(key, 0) + value
    source_penalties: dict[str, int] = {}
    for (source, _application, _applier), value in applications.items():
        source_penalties[source] = min(source_penalties.get(source, value), value)
    delta = sum(int(m.value) for m in speed_modifiers
                if int(m.value) >= 0) + sum(source_penalties.values())
    if movement_mode is not None:
        return delta  # keyed rows never borrow WALK-scoped condition adjustments
    from . import tempers
    delta += tempers.speed(engine, actor)
    delta += sum(int(condition.data.get("speed_delta", 0)) for condition in actor.conditions.values())
    delta += sum(row.get("speed_delta", 0) for row in typed_executor.condition_rules(actor))
    delta -= 5 * (typed_executor.counted_level(actor) - typed_executor.level(actor))  # its own levels stand in "speed_delta"
    return delta


def speed_bonus(engine: Any, actor: Any) -> int:
    from . import carry

    if any(condition.condition_id == carry.ENCUMBERED for condition in actor.conditions.values()):
        return 0  # over its carrying capacity: Speed at most 5 feet
    return sum(actor.speed_ft if row["ft"] == "speed" else row["ft"] for row in _active(engine, actor, "speed_bonus"))  # "speed": doubled


def firm_ground(engine: Any, actor: Any, material: str | None) -> bool:
    """A condition rule's ``firm_ground``: the materials the creature crosses as stable ground during its own turn; the passive trait
    "walk_on_liquids" stands for water."""
    return engine.state.current_actor_id == actor.entity_id and (material == "water" and has_trait(engine, actor, "walk_on_liquids") or any(
        material in (row.get("firm_ground") or ()) for row in typed_executor.condition_rules(actor, engine=engine)))


def ignores_difficult(engine: Any, actor: Any) -> bool:
    if _active(engine, actor, "ignore_difficult"):
        return True
    # A temporary effect ("until the end of your turn, ignore nonmagical difficult terrain": Lotus Step) is a typed condition
    # whose rule carries ``ignore_difficult`` (combat/rules/typed_conditions.json).  The engine is passed so an ability
    # that RETIRED such a condition may keep a stale saved instance from granting it: a save written during the actor's own
    # turn resumes before the next turn start that would have removed it, and this read is what resumed movement asks
    # (combat/typed_executor.py condition_rules, ``condition_excluded``).
    return any(row.get("ignore_difficult") for row in typed_executor.condition_rules(actor, engine=engine))


def terrain_free_ft(actor: Any) -> int:
    """Feet of a granted movement that still ignore Difficult Terrain (``ignore_difficult_terrain`` movement rows).

    ``combat/typed_executor.py`` ``block_movement`` credits the granted feet here, beside ``oa_free_ft``;
    ``combat/movement_steps.py`` spends them square by square as the creature actually moves, so the benefit
    lasts only for the granted movement itself, not the rest of the turn.
    """
    return max(0, int(actor.turn_flags.get("ignore_difficult_ft") or 0))


def spend_terrain_free(actor: Any, feet: int) -> None:
    """Spend ``feet`` of the granted terrain-free movement balance; never below zero, inert when none is held."""
    left = terrain_free_ft(actor)
    if left and feet > 0:
        actor.turn_flags["ignore_difficult_ft"] = max(0, left - int(feet))


def ignores_area_difficult(engine: Any, actor: Any) -> bool:
    """Whether difficult ground made by an ability (a zone) costs ``actor`` nothing extra as well (Juggernaut).

    A typed condition whose own rule carries ``magical`` with ``ignore_difficult`` (Starpath Step:
    the Bible prints bare "ignores Difficult Terrain", unlike Lotus Step's nonmagical scope) covers
    ability-made ground too, but only while granted glide feet remain (``terrain_free_ft``): ground an
    ability made is excused for the glide that ignores it, not for the ordinary movement and Dash that
    follow it in the same turn. ``condition_rules`` drops retired instances, as ``ignores_difficult``
    already relies on.
    """
    if any(row.get("magical") for row in _active(engine, actor, "ignore_difficult")):
        return True
    if not terrain_free_ft(actor):
        return False

    return any(row.get("magical") and row.get("ignore_difficult")
               for row in typed_executor.condition_rules(actor, engine=engine))


class TerrainExemption(NamedTuple):
    """What one ``difficult_exempt`` subscriber publishes: the squares, and how much terrain they cover.

    ``nonmagical_only`` separates the two printed scopes the rules distinguish.  "move through nonmagical Difficult
    Terrain without extra movement" (Death's Court of the Ninth Grave) covers ordinary ground only; "ignore difficult
    terrain" with no "nonmagical" in the text (Juggernaut, whose condition rule carries ``magical``) also covers ground an
    ability made.  A subscriber returns this instead of a bare set to say which one it is; a bare set keeps the original
    meaning (both), so every existing subscriber is unchanged.
    """
    cells: frozenset[tuple[int, int]] = frozenset()
    nonmagical_only: bool = False


def _published(row: Any) -> tuple[frozenset[tuple[int, int]], bool]:
    """One ``difficult_exempt`` answer as (squares, nonmagical_only).  A bare iterable of squares is the original
    unrestricted scope; a TerrainExemption says so itself; anything else is read as no squares."""
    if isinstance(row, TerrainExemption):
        return frozenset(row.cells), bool(row.nonmagical_only)
    if row is None:
        return frozenset(), False
    cells = frozenset((int(cell[0]), int(cell[1])) for cell in row if len(cell) >= 2)
    return cells, False


def exempt_cells(engine: Any, actor: Any, terrain: str = "nonmagical") -> set[tuple[int, int]]:
    """The squares this creature does not pay extra movement to enter, published square by square by an ability whose
    benefit is scoped to an AREA (the ``difficult_exempt`` subscribers).

    ``terrain`` says which ground is being priced, because the printed scopes differ: ``"nonmagical"`` (the default --
    the map's own painted terrain, which is never magic) returns every published square, while ``"magical"`` (ground an
    ability made) returns only the squares published by an ability whose benefit ignores ALL difficult terrain.  A
    subscriber that says "nonmagical" therefore stops granting inside a Domain, a burning field or a spell's own rough
    ground, while Juggernaut and the Ninefold Array keep working there.

    A live per-call query, so the squares follow the creature: a Death servant that stepped out of its master's Domain
    is charged again on its next step, and one that walked back in is not.  Used by combat/zones.py ``difficult_cells``
    and combat/spatial_areas.py ``difficult_at`` (an ability's or the map's own terrain areas), by
    ``mover_exempt_cells``/``repriced`` below for the map's own difficult squares, and therefore by every reader of
    those two.  No subscriber, no squares, no change.
    """
    from .motion import terrain as move_attack_terrain

    def collect():
        published = move_attack_terrain(engine, actor)
        answers = [scoped for scoped in (_published(row) for row in ([] if published is None else [published]))
                   if scoped[0]]
        if terrain == "magical":
            answers = [scoped for scoped in answers if not scoped[1]]
        return frozenset(cell for cells, _ in answers for cell in cells)

    # Route search keeps the actor at its real origin while pricing hypothetical
    # edges. Real movement has no read frame, so every actual step still asks
    # again. Projected actors/origins and terrain scopes have distinct keys.
    return set(memo(engine, ('movement_exempt', id(actor), point(actor.position), terrain),
                    lambda: (actor, collect()))[1])


def mover_exempt_cells(engine: Any, actor: Any) -> frozenset[tuple[int, int]] | None:
    """The squares on which ``actor``'s map terrain costs are stripped while it moves: every square (``None``) for an
    ordinary whole-creature exemption, only the published squares for an area-scoped one, and an empty set when neither
    applies.  ``None`` and an empty set are different answers, so callers that only strip "named squares" test for None.
    """
    if actor is None:
        return None
    if ignores_difficult(engine, actor):
        return None
    return frozenset(exempt_cells(engine, actor))


def ignore_loss(ctx: Any, effect: dict[str, Any]) -> None:
    """Nerve Circuit, "ignore up to 10 feet of Speed loss": the loss it just suffered takes that much less, for as long as it lasts."""
    from .movement_budget import speed_changed

    engine, who = ctx.engine, ctx.actor
    for key, row in reversed(list(who.modifiers.items())):
        if row.target_field == "speed_halved" or row.target_field == "speed_ft" and row.value < 0:
            before = engine._effective_speed(who)
            del who.modifiers[key]
            keep = engine._effective_speed(who) - before - int(effect["feet"])
            if keep > 0:
                who.modifiers[key] = row.model_copy(update={"target_field": "speed_ft", "value": -keep})
            speed_changed(engine, who, engine._effective_speed(who) - before, ctx.source)
            return


def floors_speed(engine: Any, actor: Any) -> bool:
    """Whether ordinary effects cannot reduce ``actor``'s Speed below its normal value (Juggernaut, while Adrenaline)."""
    return bool(_active(engine, actor, "speed_floor"))


@contextmanager
def terrain_for(engine: Any, actor: Any) -> Iterator[None]:
    """Install one mover's price input, never a modified map.

    Whole-creature exemptions discount every square, including wall prices as
    before. Area-scoped exemptions retain the live wall layer. Nested listings
    keep the outer move's input; repriced refreshes area coverage for each step.
    sync_walls may rebuild the map during execution without losing this input.
    """
    current = _TERRAIN_PRICE.get()
    if current is not None and current.engine is engine:
        yield
        return
    cells = mover_exempt_cells(engine, actor)
    if cells is not None and not cells:
        yield
        return
    token = _TERRAIN_PRICE.set(TerrainPrice(engine, actor, cells))
    try:
        yield
    finally:
        _TERRAIN_PRICE.reset(token)


@contextmanager
def repriced(engine: Any, actor: Any) -> Iterator[None]:
    """Refresh only the mover's area-scoped price input for one actual step.

    Query readers always see the unchanged map. The whole-creature exemption
    installed by terrain_for lasts for the move; area coverage follows the
    actor's current position. No read frame is opened during execution.
    """
    current = _TERRAIN_PRICE.get()
    if (actor is None or ignores_difficult(engine, actor)
            or (current is not None and current.engine is engine and current.cells is None)):
        yield
        return
    token = _TERRAIN_PRICE.set(TerrainPrice(engine, actor, frozenset(exempt_cells(engine, actor))))
    try:
        yield
    finally:
        _TERRAIN_PRICE.reset(token)


class TerrainPrice(NamedTuple):
    """Transient price input: mover, exempt squares, and the live wall layer.

    None covers the whole map (and discounts walls); a set preserves walls.
    The layer is read from the engine's current grid, not captured before a
    mid-move sync. Only price consumers below read this context, never a memo
    reader. It is neither map paint nor persisted fight state.
    """
    engine: Any
    mover: Any
    cells: frozenset[tuple[int, int]] | None

    @property
    def preserved(self) -> dict | None:
        return wall_traversal_cost(self.engine.grid) if self.cells is not None else None


_TERRAIN_PRICE: ContextVar[TerrainPrice | None] = ContextVar('movement_terrain_price', default=None)


def terrain_cost(grid: Any, cell: tuple[int, int]) -> int:
    """Price one map cell under the current mover's input, defaulting to map cost.

    Used by SquareGrid movement multipliers. Movement-only
    OpeningGrid projections retain their original grid's price input too.
    """
    price = _TERRAIN_PRICE.get()
    if price is not None and getattr(grid, 'original', grid) is price.engine.grid:
        if price.cells is None:
            cost = grid.base_movement_cost.get(cell, 1)
            return cost if int(cost) <= 1 else 1
        if cell in price.cells:
            return max(1, int(price.preserved.get(cell, 1)))
    return grid.base_movement_cost.get(cell, 1)


def terrain_costs(grid: Any) -> dict:
    """The mover's map prices for movement explanations; never a map replacement."""
    price = _TERRAIN_PRICE.get()
    if price is not None and getattr(grid, 'original', grid) is price.engine.grid:
        return unimpeded(grid.base_movement_cost, price.cells, price.preserved)
    return dict(grid.base_movement_cost)


def wall_traversal_cost(grid: Any) -> dict:
    """The squares an ability-raised wall charges its own extra movement cost for, and how much each one costs to
    cross: Dune Wall's "4 feet of movement for every 1 foot moved", a humble wall's double.  combat/zones.py sync_walls
    rebuilds this on every zone change, and ``unimpeded`` keeps these prices out of a terrain exemption's discount.

    A wall is not ground.  The AREA-scoped terrain benefits ("nonmagical Difficult Terrain costs no extra movement", "ignore
    difficult terrain", each limited to the area that published it) are about the floor a creature walks over; a wall's
    price is what climbing or wading through it costs, and no area-scoped exemption claims to remove that.  Kept as its own
    layer rather than folded into the map's costs so the two can be discounted independently.  A whole-creature exemption,
    whose reach is the entire map, still takes the wall's price with it -- that pre-existing behaviour is untouched here.

    Read by ``terrain_cost`` against the live grid, including after a mid-move wall sync.
    """
    return getattr(grid, "wall_traversal_cost", None) or {}


def unimpeded(costs: dict, cells: frozenset | None = None, preserved: dict | None = None) -> dict:
    """The costs an unimpeded mover pays: the map's difficult squares cost it nothing extra on ``cells`` (every square
    when ``cells`` is None).

    With ``cells`` a set of squares (an AREA-scoped exemption) ``preserved`` is a second layer the discount does not
    reach -- the walls' own traversal prices, ``wall_traversal_cost`` above.  Each COVERED square then costs 1, or the
    wall's own price where one is raised on it; every square OUTSIDE ``cells`` keeps the price the map gave it, wall or
    not, because this exemption says nothing about it.  Pass ``preserved`` only in that AREA-scoped case: a
    whole-creature "ignore difficult terrain" benefit (``cells`` None) keeps its printed reach over everything, walls
    included, which is the pre-existing behaviour.
    """
    kept = {} if preserved is None else {cell: int(cost) for cell, cost in preserved.items() if int(cost) > 1}
    if cells is None:
        return {cell: cost for cell, cost in costs.items() if int(cost) <= 1}
    # Only a square the exemption actually covers is repriced.  A square outside ``cells`` keeps exactly the price the map
    # built, which is already the greater of its ground and its wall (combat/zones.py sync_walls): a cheap wall overlapping
    # dearer ground must not make an UNCOVERED square cheaper merely by being underfoot -- x2 ground under a Humble Wall's
    # x4 stays x2 out here, and x4 ground under a Humble Wall's x2 stays x4.
    return {cell: (kept[cell] if cell in kept else 1) if cell in cells else cost for cell, cost in costs.items()}


def hide_mode(engine: Any, actor: Any) -> str | None:
    return "ADVANTAGE" if _active(engine, actor, "hide_advantage") else None


def allows_opportunity_attack(engine: Any, reactor: Any, mover: Any) -> bool:
    from . import senses
    from .movement_steps import context
    from .typed_executor import bears_mark

    mode = context(engine, mover).get("mode")
    if any(mode in row.get("gait", [mode]) for row in _rows(engine, mover, "no_oa")):
        return False
    if any(bears_mark(reactor, mover.entity_id, row["mark"]) for row in _rows(engine, mover, "no_oa_marked")):
        return False
    # Only against a creature it can see.
    return senses.perceives(engine, reactor, mover) and not senses.false_images(engine, reactor, mover)


def focus_regain_source(rows: Any, resources: dict, economy: str, source_definition_id: str) -> str | None:
    """Owned Action-triggered Focus provider for combat and persisted map actions.

    Pure query: callers must invoke it only after real completion and commit the
    returned source with the actual resource gain. No row, missing pool, held
    Focus or Bonus Action means no grant. Meridian's combat receipt stays intact.
    """
    action = ACTIONS.get(source_definition_id)
    if not action or economy != "ACTION" or FOCUS not in resources or resources[FOCUS] >= 1:
        return None
    row = next((row for row in rows if row.get("block") == "motion" and row.get("kind") == "regain_focus"
                and action in (row.get("actions") or [])), None)
    if row is not None:
        return f"passive:{row['feature_id']}"
    return None


def after_action(engine: Any, actor: Any, economy: str, source_definition_id: str) -> None:
    source = focus_regain_source(_rows(engine, actor, "regain_focus"), actor.resources, economy, source_definition_id)
    if source is not None:
        engine._gain_resource(actor, FOCUS, 1, source)


def opportunity_disadvantage(engine: Any, attacker: Any, target: Any) -> list[dict[str, Any]]:
    """The target's rows that give this Opportunity Attack against it Disadvantage."""
    from .typed_reactions import opportunity_trigger

    if not opportunity_trigger(engine, attacker, target):
        return []
    if source := target.turn_flags.get("step_disadvantage"):
        return [{"feature_id": source}]
    return _active(engine, target, "oa_disadvantage")


_SCOPE = ContextVar("move_attack_traits", default=None)


def movement_row(action):
    return next((row for row in (action.parameters.get("typed") or {}).get("effects") or []
                 if isinstance(row, dict) and row.get("type") == "move_then_attack"), None)


@contextmanager
def traits(engine, actor, row, through):
    exemption = (TerrainExemption(frozenset((x, y) for x in range(engine.grid.width)
                                          for y in range(engine.grid.height)), nonmagical_only=True)
                 if row.get("ignore_nonmagical_difficult") else None)
    crossed = set()
    token = _SCOPE.set((engine, actor.entity_id, row, frozenset(through), exemption, crossed))
    try:
        yield crossed
    finally:
        _SCOPE.reset(token)


def active_traits(engine, actor):
    scope = _SCOPE.get()
    return scope if scope is not None and scope[0] is engine and scope[1] == actor.entity_id else None


def passage(engine, actor, occupant):
    scope = active_traits(engine, actor)
    if scope and occupant.entity_id in scope[3]:
        return "difficult"


def crossed_hostile(engine, actor, occupant, intent):
    scope = active_traits(engine, actor)
    if scope and occupant.entity_id in scope[3]:
        scope[5].add(occupant.entity_id)


def terrain(engine, actor):
    scope = active_traits(engine, actor)
    if scope:
        return scope[4]


def allowance(engine, actor, row):
    """A charge with ``mount_speed`` uses the mount's Speed when riding."""
    if row.get("mount_speed"):
        from .mounts import mount_of
        actor = mount_of(engine, actor) or actor
    distance = row.get("distance_ft", "speed")
    return (int(engine._effective_speed(actor)) * int(row.get("speed_numerator", 1))
            // int(row.get("speed_denominator", 1)) + int(row.get("plus_ft", 0))) if distance == "speed" else int(distance)


def routes(engine, actor, row, feet, used=(), *, flight_end_z=None):
    """Share one immutable route search across weapon/target geometry queries."""
    used = frozenset(used)
    from .granted_movement import Route
    # A strike from the current square needs no movement search.
    yield actor.position, (Route((actor.position,), "walk"), 0, used)
    yield from memo(engine, ("move_attack_routes", id(actor), id(row), feet, used, flight_end_z),
                     lambda: (actor, row, search_routes(engine, actor, row, feet, used, flight_end_z=flight_end_z)))[2].items()


def search_routes(engine, actor, row, feet, used=(), *, flight_end_z=None):
    """Every legal endpoint with its cheapest native route and passage grant.

    Search each allowed set of at most N hostile creatures independently.
    This retains routes that go around a second blocker instead of rejecting
    the unconstrained shortest path. Unknown occupants remain native contacts.
    Passage never authorizes an occupied stopping square.
    """
    from . import granted_movement, motion
    from .relations import relation, ENEMY
    from .target_knowledge import actors_for, knowledge
    used = frozenset(used)
    hostiles = [other.entity_id for other in actors_for(engine, actor)
                if other.active and other.entity_id not in used
                and relation(engine, actor, other) == ENEMY
                and (known := knowledge(engine, actor, other)) is not None and known.mode == "DIRECT"]
    remaining = max(0, int(row.get("hostile_spaces", 0)) - len(used))
    out = {}
    for count in range(min(remaining, len(hostiles)) + 1):
        for subset in combinations(hostiles, count):
            through = used | frozenset(subset)
            # A distinct projected actor also isolates native pure-query memo
            # keys across terrain/passage scopes in the same menu.
            projected = actor.model_copy()
            with traits(engine, projected, row, through), motion.terrain_for(engine, projected):
                mode = "impulse" if row.get("leap_ft") else None
                found = granted_movement.routes(engine, projected, feet, mode=mode, flight_end_z=flight_end_z)
            for cell, (path, cost, mode) in found.items():
                if cell != actor.position and (cell not in out or cost < out[cell][1]):
                    out[cell] = (granted_movement.Route(tuple(path), mode), cost, through)
    return out


def attack_action(engine, actor, action, weapon=None):
    """Use the real current reach of the weapon, or of a beast's own strike, not an activation radius."""
    if weapon is None:
        own = next((effect["reach_ft"] for effect in (action.parameters.get("typed") or {}).get("effects") or []
                    if isinstance(effect, dict) and effect.get("type") == "attack" and "reach_ft" in effect), None)
        return action if own is None else action.model_copy(update={"range_ft": own, "reach_ft": own})
    from .attack_reach import current_reach
    return action.model_copy(update={"range_ft": current_reach(engine, actor, weapon),
                                     "reach_ft": weapon.reach_ft})


def attack_routes(engine, actor, target, action, row, weapon=None, destination=None):
    """Cheapest route cells from which this action can strike, by cell."""
    return dict(striking_routes(engine, actor, target, action, row, weapon, destination))


def parallel_routes(engine, ally, speed, start, path):
    from . import granted_movement
    # Constrain the companion's legal route search to the same sequence of horizontal steps.
    dx, dy = ally.position.x - start.x, ally.position.y - start.y
    edges = {(a.x + dx, a.y + dy, b.x + dx, b.y + dy) for a, b in zip(path, path[1:])}
    return granted_movement.routes(engine, ally, speed, edge_allowed=lambda a, b: (a.x, a.y, b.x, b.y) in edges)


def _straight_run(path, square_ft, feet):
    """A single direction over at least the required distance."""
    return ((len(path) - 1) * square_ft >= feet
            and len({(b.x - a.x, b.y - a.y, b.z - a.z) for a, b in zip(path, path[1:])}) == 1)


def striking_routes(engine, actor, target, action, row, weapon=None, destination=None):
    """Each cell from which this action can strike, with its cheapest route, worked out one at a time:
    a caller who only asks whether there is one stops at the first.

    With ``destination`` the strike is checked against a known square (a
    remembered target) instead of the creature's current hidden position.
    """
    from .targeting import line_of_effect
    strike = attack_action(engine, actor, action, weapon)
    feet = allowance(engine, actor, row)
    from .attack_reach import maximum
    limit, square, end_z = maximum(engine, actor, strike), engine.grid.square_size_ft, None
    wings = []
    if row.get('carry_center') and destination is None:
        wings = [a for a in engine.state.actors.values() if a.active and a is not actor and a.team_id == actor.team_id
                 and engine._distance_actor_to_actor(actor, a) <= row['formation']['within_ft']]
    if limit is not None and not wings:
        if destination is None and engine._effect_distance(actor, target) > limit + feet:
            return  # out of reach even after the whole movement
        top = max(z for _, _, z in engine._effect_volume(target)) if destination is None else destination.z
        end_z = top + limit // square  # nobody strikes from farther above
    if descent := row.get("descent_ft"):  # a strike out of a dive ends so much lower; movement left after it is unrestricted
        low = actor.position.z - (descent + square - 1) // square
        if low < 0:
            return
        end_z = low if end_z is None else min(end_z, low)
    for cell, route in routes(engine, actor, row, feet, flight_end_z=end_z):
        if (end_z is not None and cell.z > end_z) or (row.get("straight_ft") and not _straight_run(route[0], square, row["straight_ft"])):
            continue
        at = actor.model_copy(update={"position": cell})
        if destination is not None:
            from .action_geometry import valid as origin_valid
            limit = maximum(engine, at, strike)
            legal = (origin_valid(engine, at, strike)
                     and (limit is None or engine._effect_distance_to_cell(at, destination) <= limit)
                     and line_of_effect(engine, at, destination=destination))
        else:
            legal = (engine._target_in_range(at, target, strike)
                     and line_of_effect(engine, at, target=target))
        if not legal and wings:
            for ally in wings:
                offset = cell.model_copy(update={'x': cell.x + ally.position.x - actor.position.x,
                                                 'y': cell.y + ally.position.y - actor.position.y})
                at = actor.model_copy(update={'position': offset})
                if (engine._target_in_range(at, target, strike) and line_of_effect(engine, at, target=target)
                        and offset in parallel_routes(engine, ally, engine._effective_speed(ally), actor.position, route[0])):
                    legal = True
                    break
        if legal and (leap := row.get("leap_ft")):
            # A visible point on the way divides the launch from the descent.
            from .senses import perceives_cell
            path = route[0]
            legal = any(p.z >= cell.z and (len(path) - 1 - i) * square <= feet - leap and perceives_cell(engine, actor, p)
                        for i, p in enumerate(path[:leap // square + 1]))
        if legal:
            yield cell, route


def weapon_matches_attack(action, weapon):
    """A melee attack cannot borrow a ranged-only weapon profile's range."""
    attacks = [effect for effect in (action.parameters.get("typed") or {}).get("effects") or []
               if isinstance(effect, dict) and effect.get("type") == "attack"]
    melee = any("melee" in str(effect.get("attack_kind") or "") for effect in attacks)
    typed = weapon.parameters.get("typed") or {}
    return not melee or (typed.get("range_ft") is None
                         and (typed.get("weapon") or {}).get("attack_delivery") != "ranged")


def legal_weapons(engine, actor, target, action, row, destination=None):
    """Shared with Spear's existing attachment chooser; no duplicate binding."""
    return dict(_weapons_that_reach(engine, actor, target, action, row, destination))


def _weapons_that_reach(engine, actor, target, action, row, destination):
    from .weapon_delivery import ready_weapons
    weapons = ready_weapons(engine, actor, tuple(row.get("weapon_words") or ()))
    for key, weapon in weapons.items():
        if not weapon_matches_attack(action, weapon):
            continue
        if any(True for _ in striking_routes(engine, actor, target, action, row, weapon, destination)):
            yield key, weapon


def activation_geometry(engine, actor, target, action, *, destination=None):
    row = movement_row(action)
    if row is None:
        return None
    if row.get("weapon_words"):
        return any(True for _ in _weapons_that_reach(engine, actor, target, action, row, destination))
    return any(True for _ in striking_routes(engine, actor, target, action, row, destination=destination))


def choose_route(ctx, row, options, feet, stage, target=None):
    from . import needle
    if not options:
        return None
    target = target if target is not None else ctx.target
    labels = {needle.cell_id(cell): f"Move to {cell.x},{cell.y}"
              + (f", {cell.z * 5} feet high" if cell.z else "")
              + f" ({route[1]} feet of this ability's {feet}-foot movement)"
              for cell, route in options.items()}
    cells = {needle.cell_id(cell): cell for cell in options}
    # AI prefers the least movement that puts the chosen target in reach.
    # All squares stay available to human and automatic decision adapters.
    preferred = min(options, key=lambda cell: (options[cell][1], cell.z, cell.y, cell.x))
    if row.get("strike_passed") and stage == "attack":
        # Every foe the move goes by is struck, so say how many each square takes in and prefer the most.
        passed = {cell: len(passed_foes(ctx, [ctx.actor.position, *route[0]])) for cell, route in options.items()}
        labels = {needle.cell_id(cell): f"{labels[needle.cell_id(cell)]}, passing {passed[cell]} within reach" for cell in options}
        preferred = min(options, key=lambda cell: (-passed[cell], options[cell][1], cell.z, cell.y, cell.x))
    chosen = needle.ask(ctx.engine, ctx.intent,
        needle.checkpoint_id(ctx.engine, "MOVE_ATTACK_" + stage, ctx.source), ctx.actor,
        "choice:needle.move_attack_" + stage, list(labels), labels=labels,
        preferred=[needle.cell_id(preferred)], allow_decline=False,
        name=ctx.action.display_name, target_id=target.entity_id if target else ctx.actor.entity_id,
        prompt=f"{ctx.action.display_name}: {ctx.actor.display_name}, choose where to "
               + (f"attack {target.display_name}" if stage == "attack" else "finish moving after the attack")
               + f". Move up to {feet} feet using this ability's own movement, not your Move action."
               + (" No opportunity attacks." if row.get("no_oa") else
                  f" No opportunity attacks from {target.display_name}; other creatures can react normally."
                  if _exempt(ctx, row, target) else " Opportunity attacks apply normally."))
    return options[cells[chosen[0]]] if chosen else None


def _exempt(ctx, row, target):
    """Whether the creature aimed at makes no Opportunity Attack against this movement; a word: only while it is in that state."""
    from .event_filters import _in_state

    says = row.get("no_oa_from_target")
    return bool(target and says) and (says is True or _in_state(ctx.engine, ctx.actor, target, says))


def traverse(ctx, row, route, feet, target=None):
    from .movement_paths import resolve
    path, _cost, through = route
    if row.get("retrace"):
        ctx.damage_cache.setdefault("outward", [ctx.actor.position]).extend(path[1:])
    target = target if target is not None else ctx.target
    with traits(ctx.engine, ctx.actor, row, through) as crossed:
        spent = resolve(ctx.engine, ctx.actor, path, ctx.source, kind="granted", feet=feet,
                        intent=ctx.intent, provokes=not bool(row.get("no_oa")),
                        ignore_oa_from=(target.entity_id,) if _exempt(ctx, row, target) else ())
        return spent, crossed


def missed_aim(ctx):
    """The aimed creature and its remembered square when the aim was missed (typed_executor drops it from
    ctx.targets and keeps its id in ctx.missed_target_ids). Uses only the known square, never a hidden position."""
    missed = getattr(ctx, "missed_target_ids", ())
    if ctx.targets or not missed:
        return None, None
    target = ctx.engine.state.actors.get(missed[0])
    square = ctx.damage_cache.get("_checkpoint_aim")
    if square is None:
        square = ctx.engine.state.observations.get(ctx.actor.team_id, {}).get(missed[0])
    return (target, square) if target is not None and square is not None else (None, None)


def choose_aim_weapon(ctx, row, destination):
    """The delivering weapon for an empty remembered square, chosen from the same legal set activation offered.

    The executor skips a recipient-bound weapon-binding effect when every aim was missed (nothing there to bind
    to), so an empty aim arrives without ``weapon_source_id``. Asking ``legal_weapons`` with the remembered square
    answers exactly the query ``activation_geometry`` answers, so execution reach can never be shorter than the
    reach that offered the action. Only legal weapons are listed; the player is asked when more than one remains.
    """
    from . import needle
    target, _ = missed_aim(ctx)
    legal = legal_weapons(ctx.engine, ctx.actor, target, ctx.action, row, destination)
    if not legal:
        ctx.rider("No approved weapon can reach the remembered square.")
        return None
    choices = list(legal)
    picked = choices if len(choices) == 1 else needle.ask(
        ctx.engine, ctx.intent, needle.checkpoint_id(ctx.engine, "MOVE_ATTACK_WEAPON", ctx.source), ctx.actor,
        "choice:needle.move_attack_weapon", choices,
        labels={key: weapon.display_name for key, weapon in legal.items()},
        prompt=f"{ctx.action.display_name}: {ctx.actor.display_name}, choose the weapon for the attack on the "
               f"remembered square at {destination.x},{destination.y}. Only weapons that can reach it are listed.",
        name=ctx.action.display_name, target_id=target.entity_id if target else ctx.actor.entity_id,
        preferred=choices[:1], allow_decline=False)
    return legal.get(picked[0]) if picked else None


def move(ctx, row):
    engine, actor, target = ctx.engine, ctx.actor, ctx.target
    destination = None
    if target is None:
        # Empty remembered square: the grant still moves the user toward it; the strike then hits nothing there.
        target, destination = missed_aim(ctx)
        if target is None:
            return
    weapon = engine.action_catalog.get(ctx.typed.get("weapon_source_id", ""))
    bindings = {}
    if weapon is None and destination is not None and row.get("weapon_words"):
        weapon = choose_aim_weapon(ctx, row, destination)
        if weapon is None:
            return
        bindings.update(weapon=weapon.parameters["typed"]["weapon"],
                        weapon_source_id=weapon.source_definition_id.split("#", 1)[0])
    ctx.action = attack_action(engine, actor, ctx.action, weapon)
    if weapon is not None and row.get("weapon_attack"):
        bindings["numbers"] = {**ctx.numbers, "attack_bonus": int(
            weapon.parameters["typed"]["numbers"].get("attack_bonus") or 0)}
    if bindings:
        # The single activation-local rebinding: never write into the action's shared
        # parameters["typed"] dict, or the bound weapon and bonus would leak into every
        # later menu build, seat and cold reload.
        ctx.typed = {**ctx.typed, **bindings}
    feet = allowance(engine, actor, row)
    options = attack_routes(engine, actor, target, ctx.action, row, weapon, destination)
    route = choose_route(ctx, row, options, feet, "attack", target)
    if route is None:
        return
    start = actor.position
    if row.get("safe_landing"):
        # The leap supports its user through the strike, even if the strike costs all their Speed.
        engine._apply_condition(actor, "condition:typed.leaping", ctx.source, actor.entity_id, expires_on=None,
                                data={"flight_suspended": 1, "safe_landing": True})
        ctx.damage_cache["leaping"] = True
    paths = ()
    meetings = {}
    if formation := row.get('formation'):
        from . import granted_movement, zones
        from .save_context import pick
        from .typed_executor import active, run_effects
        from .typed_reactions import on_event

        labels = {a.entity_id: a.display_name for a in engine.state.actors.values() if a.active and a.team_id == actor.team_id
                  and a is not actor and engine._distance_actor_to_actor(actor, a) <= formation['within_ft']}
        companions = pick(engine, actor, 'formation', ctx.action.display_name, list(labels), subject=actor, labels=labels,
                          maximum=formation['count'], preferred=list(labels)[:formation['count']]) if labels else []
        areas = zones.owned(engine, actor, formation['area'])
        center = areas[0] if areas else None
        original = center.trigger_profile.get('anchor_id') if center else None
        share = center and row.get('share_impact') and active(engine, actor, row['share_impact'])
        for key in companions:
            ally = engine.state.actors[key]
            speed = engine._effective_speed(ally)
            options = parallel_routes(engine, ally, speed, start, route[0])
            if not options:
                continue
            path, _, mode = max(options.values(), key=lambda part: len(part[0]))
            if center and not paths and row.get('carry_center'):
                run_effects(ctx.on_hit_context(ally), row['carry_center'])
            carries = center and zones.rides(engine, center, ally)
            if carries:
                paths = path
            if share:
                for a, b in zip(route[0][1:], path[1:]):
                    for enemy in list(engine.state.actors.values()):
                        if enemy.active and opposed(enemy, actor) and all(engine._distance_actor_to_cell(enemy, square) <= formation['within_ft'] for square in (a, b)):
                            meetings[ally.entity_id, enemy.entity_id] = (ally, enemy, a, b)
            granted_movement.resolve_path(engine, ally, path, ctx.source, feet=speed, intent=ctx.intent, mode=mode, provokes=False)
            if share and not carries:
                for a, b in zip(path, path[1:]):
                    zones.center_moved(engine, [center], a, b)
    spent, crossed = traverse(ctx, row, route, feet, target)
    for ally, enemy, a, b in meetings.values():
        on_event(engine, {'kind': 'converged', 'actor': ally, 'subject': enemy, 'source_id': ctx.source,
                          'lead': a.model_dump(), 'wing': b.model_dump()})
    if paths:
        zones.reshape(engine, center, profile={'anchor_id': original, 'follows_owner': not original})
        back = engine.state.zones[original[5:]].center if original and original.startswith('zone:') else engine.state.actors[original or actor.entity_id].position
        zones._recenter(engine, center, back, actor.entity_id)
        zones.sync_inside(engine, ctx.source)
    if row.get("strike_passed"):
        strike_passed(ctx, row, [start, *route[0], *paths], target)
    if row.get("attack_during"):
        ctx.damage_cache["move_attack_remainder"] = (row, max(0, feet - spent), crossed, target.entity_id)


def passed_foes(ctx, squares):
    """The foes the user could strike from any of these squares."""
    from .target_knowledge import actors_for
    from .targeting import line_of_effect

    engine, actor = ctx.engine, ctx.actor
    standing = [actor.model_copy(update={"position": square}) for square in squares]
    return [foe for foe in actors_for(engine, actor) if foe.active and opposed(foe, actor)
            and any(engine._target_in_range(at, foe, ctx.action) and line_of_effect(engine, at, target=foe) for at in standing)]


def strike_passed(ctx, row, squares, first):
    """"Striking up to PB enemies passed within reach": every foe the move went by joins the attack that follows,
    the one aimed at first, each with Advantage when the row prints it (``advantage_each``)."""
    engine, actor = ctx.engine, ctx.actor
    foes = passed_foes(ctx, squares)
    foes.sort(key=lambda foe: (foe.entity_id != first.entity_id, foe.entity_id))
    ctx.targets = foes[:int(ctx.numbers[str(row["strike_passed"])])]
    ctx.damage_cache["_struck_in_passing"] = {foe.entity_id for foe in ctx.targets}
    ctx.target = None  # the single aimed target would otherwise narrow the attack to one foe
    for foe in ctx.targets if row.get("advantage_each") else ():
        engine._add_modifier(actor, ctx.source, "attack_mode_vs", "SET", f"ADVANTAGE:{foe.entity_id}", "NEXT_ATTACK",
                             expires_on=None)


def finish(ctx):
    if ctx.damage_cache.pop("leaping", False):
        ctx.engine._remove_condition(ctx.actor, "condition:typed.leaping", ctx.source)
    pending = ctx.damage_cache.pop("move_attack_remainder", None)
    if pending is None or not ctx.actor.active or ctx.engine.state.terminal_result is not None:
        return
    row, feet, used, target_id = pending
    target = ctx.engine.state.actors.get(target_id)
    if feet >= ctx.engine.grid.square_size_ft:
        options = dict(routes(ctx.engine, ctx.actor, row, feet, used))
        route = choose_route(ctx, row, options, feet, "finish", target)
        if route is not None:
            _, crossed = traverse(ctx, row, route, feet, target)
            used = used | crossed
    if back := row.get("retrace"):
        retrace(ctx, row, back, used)


def retrace(ctx, row, back, used):
    """Pay for missed foes after the last leg, then strike them as the return passes them."""
    from .save_context import pick
    from .typed_executor import run_effects
    from .movement_paths import resolve

    engine, actor, pool = ctx.engine, ctx.actor, back["pool"]
    path = ctx.damage_cache["outward"][::-1]
    missed = {a.entity_id: a.display_name for a in ctx.damage_cache.get("missed_foes", ()) if a.active}
    limit = min(len(missed), actor.resources.get(pool, 0))
    if not limit or actor.position != path[0]:
        return
    chosen = pick(engine, actor, "retrace", back["name"], list(missed), labels=missed, subject=actor,
                  maximum=limit, preferred=list(missed)[:limit], choose="Choose enemies to attack on the way back.")
    if not chosen:
        return
    engine._spend_resource(actor, pool, len(chosen), ctx.source)
    pending = [engine.state.actors[key] for key in chosen]
    start = 0
    with traits(engine, actor, {**row, "without_gain": pool}, used):
        for i, cell in enumerate(path):
            if cell in [engine.state.actors[key].position for key in used]:
                continue
            here = [foe for foe in pending if engine._distance_actor_to_cell(foe, cell) <= (ctx.action.reach_ft or 5)]
            if not here and i < len(path) - 1:
                continue
            if i > start:
                resolve(engine, actor, path[start:i+1], ctx.source, kind="granted", feet=2 * engine._effective_speed(actor),
                        intent=ctx.intent, provokes=False)
                if actor.position != cell or not actor.active:
                    break
                start = i
            for foe in here:
                pending.remove(foe)
                run_effects(ctx.on_hit_context(foe, damage_cache={"delivery": ctx.damage_cache.get("delivery")}), back["effects"])
