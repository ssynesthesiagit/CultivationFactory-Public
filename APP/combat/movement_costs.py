"""Pure per-square surcharges shared by walking, flight and granted movement.

Mounted crawling supplies a surcharge; other movement providers may use the
same query without changing Speed or storing a second movement allowance.
"""

from contextvars import ContextVar
from dataclasses import replace
from functools import cache
from .swimming import surcharge as swimming_surcharge
from .typed_executor import condition_rule_instances


def surcharge(engine, actor, mode="walk"):
    from .mounts import mounted_crawling_cost
    from .typed_executor import condition_rules

    value = mounted_crawling_cost(engine, actor, mode) or 0
    if type(value) is not int or value < 0:
        raise ValueError("Movement step surcharges require nonnegative integer feet")
    rules = condition_rules(actor)
    if mode == "walk":
        value += sum(rule.get("walk_extra_ft", 0) for rule in rules)
    # What an area charges goes by the square each step leaves (area_toll), not by where the walk began.
    return value + max((rule.get("step_extra_ft", 0) for held, rule in condition_rule_instances(actor) if "zone_modifiers" not in held.data), default=0)


def area_toll(engine, actor):
    """What a step costs on top in areas whose rule gives ``step_extra_ft``, by the square it leaves."""
    from .zones import _inside, continuous_rule_applies, cut_off, typed_zones

    charged = [(zone, row["rule"]["step_extra_ft"]) for zone in typed_zones(engine) for row in zone.trigger_profile.get("inside") or ()
               if (row.get("rule") or {}).get("step_extra_ft") and continuous_rule_applies(engine, zone, actor, row) and not cut_off(engine, zone, actor)]

    @cache
    def toll(position):
        there = actor.model_copy(update={"position": position})
        return max((feet for zone, feet in charged if _inside(engine, there, zone)), default=0)
    return toll if charged else lambda position: 0


def approach_surcharge(engine, actor, previous, destination):
    """The extra feet of a step that brings it nearer to the creature a condition holds it far from (``approach_to`` "source", else
    whichever creature is nearest), or that takes it farther from the creature behind a condition with ``away_extra_ft``."""
    if not actor.conditions:
        return 0

    extra = 0
    for held, rule in condition_rule_instances(actor):
        if rule.get("west_extra_ft") and destination.x < previous.x:
            extra = max(extra, rule["west_extra_ft"])
        if rule.get("exit_ft"):
            center = type(previous)(**rule["center"])
            if engine.grid.distance_ft(previous, center) <= rule["radius_ft"] < engine.grid.distance_ft(destination, center):
                extra = max(extra, rule["exit_ft"])
        if rule.get("approach_extra_ft"):
            others = [engine.state.actors[held.source_actor_id]] if rule.get("approach_to") == "source" else [
                other for other in engine.state.actors.values() if other is not actor and other.active]
            gap = lambda cell: min((engine.grid.distance_ft(cell, other.position) for other in others), default=0)  # noqa: E731
            if gap(destination) < gap(previous):
                extra = max(extra, int(rule["approach_extra_ft"]))
        if rule.get("away_extra_ft"):
            source = engine.state.actors[held.source_actor_id].position
            if engine.grid.distance_ft(destination, source) > engine.grid.distance_ft(previous, source):
                extra = max(extra, int(rule["away_extra_ft"]))
    return extra


def nearness_priced(actor):
    """Whether any condition on this creature prices a step by whom it brings it nearer to or farther from."""
    from .typed_executor import condition_rules
    return any(rule.get("west_extra_ft") or rule.get("exit_ft") or rule.get("approach_extra_ft") or rule.get("away_extra_ft") for rule in condition_rules(actor))


def elevation_surcharge(actor):
    """What each step that changes height costs on top; a level step costs nothing."""
    return max((int(c.data.get("elevation_extra_ft", 0)) for c in actor.conditions.values()
                if c.condition_id == BURDEN), default=0)


def walk_edge_surcharge(engine, actor):
    """Per-edge price callable for a ground walking search (SquareGrid.reachable's edge_surcharge).

    Every walking search whose cost is spent as movement passes this (flight.reachable, granted movement and the
    portable Combustive Step), so the offered price of an edge equals what the committed step charges. The gate2 step
    loop needs no callable: it prices each committed edge with flight.step_cost, which already includes the same
    swimming term. Forced displacements charge no movement and do not pass it."""
    toll = area_toll(engine, actor)

    def price(previous, destination):
        return toll(previous) + swimming_surcharge(engine, actor, previous, destination, 'walk') + approach_surcharge(engine, actor, previous, destination)
    return price


_DIRECTION = ContextVar("directed_forced_movement", default=None)
BURDEN = "condition:typed.standing_burden"
DIRECTIONS = {"north": (0, -1), "northeast": (1, -1), "east": (1, 0),
              "southeast": (1, 1), "south": (0, 1), "southwest": (-1, 1),
              "west": (-1, 0), "northwest": (-1, -1)}


def speed_based_step(ctx, row):
    from .granted_movement import step

    basis = row.get("distance_ft")
    if basis not in {"speed", "half_speed"}:
        raise ValueError("speed_based_step requires speed or half_speed")
    feet = ctx.engine._effective_speed(ctx.actor)
    step(ctx, {**row, "distance_ft": feet // 2 if basis == "half_speed" else feet})


def standing_burden(ctx, row):
    from .typed_executor import effect_expiry
    from .condition_requirements import remove_instance

    feet = row.get("extra_ft")
    if type(feet) is not int or feet < 0:
        raise ValueError("standing_burden.extra_ft must be nonnegative integer feet")
    for subject in [ctx.target] if ctx.target is not None else ctx.targets:
        for held in list(subject.conditions.values()):
            if (held.condition_id == BURDEN and held.source_actor_id == ctx.actor.entity_id
                    and held.source_definition_id == ctx.source):
                remove_instance(ctx.engine, subject, held.instance_id, ctx.source)
        ctx.engine._apply_condition(subject, BURDEN, ctx.source, ctx.actor.entity_id,
            expires_on=effect_expiry(ctx, row, subject, condition=True),
            data={"extra_ft": feet, **({"elevation_extra_ft": feet} if row.get("elevation") else {}),
                  "label": f"{ctx.action.display_name}: standing costs {feet} extra feet"})


def standing_extra(engine, actor):
    # Repeated instances of the same named burden do not stack.
    return max((int(c.data["extra_ft"]) for c in actor.conditions.values()
                if c.condition_id == BURDEN), default=0) or None


def directed_forced_movement(ctx, row):
    from .typed_executor import block_forced_movement

    for subject in [ctx.target] if ctx.target is not None else ctx.targets:
        token = _DIRECTION.set((id(ctx.engine), ctx.source, subject.entity_id,
                                tuple(row.get("relative_directions") or ()), None, row.get("direction_axis")))
        try:
            block_forced_movement(replace(ctx, targets=[subject], target=subject),
                                  {**row, "type": "forced_movement", "direction": "away"})
        finally:
            _DIRECTION.reset(token)


def choose_direction(ctx, subject, distance_ft):
    request = _DIRECTION.get()
    if not request or request[:3] != (id(ctx.engine), ctx.source, subject.entity_id):
        return None
    if request[4] is not None:
        return request[4]
    relative_directions = request[3]
    from .gate2_runtime_models import Position
    from .needle import ask, checkpoint_id

    engine, actor = ctx.engine, ctx.actor
    here = subject.position
    # The caster chooses with their own knowledge. Real hidden occupancy is
    # checked only by native execution, which may stop the selected route.
    occupied = engine._occupied_volumes_except(actor.entity_id, observed=True,
                                               ignore_actor_ids=(subject.entity_id,))
    occupied.update(engine._actor_volume(actor))
    away = ((here.x > actor.position.x) - (here.x < actor.position.x),
            (here.y > actor.position.y) - (here.y < actor.position.y))
    sideways = request[5] == "sideways"  # to either side of the line from the user to the creature
    directions = ({name: v for name, v in DIRECTIONS.items() if v in ((-away[1], away[0]), (away[1], -away[0]))}
                  if sideways else DIRECTIONS)
    if isinstance(request[5], dict):  # {"from_mark": name}: away from the user or from anyone bearing that mark of theirs
        from .typed_executor import bears_mark

        guarded = [actor, *(other for other in engine.state.actors.values()
                            if other is not subject and bears_mark(other, actor.entity_id, request[5]["from_mark"]))]
        lines = [((here.x > one.position.x) - (here.x < one.position.x), (here.y > one.position.y) - (here.y < one.position.y)) for one in guarded]
        directions = {name: v for name, v in DIRECTIONS.items() if v in lines}
    options = []
    for name, (dx, dy) in directions.items():
        x, y = here.x + dx, here.y + dy
        if x < 0 or y < 0:
            continue
        end = Position(x=x, y=y, z=here.z)
        if engine.grid.volume_step_legal(here, end,
                occupied_cells=occupied,
                footprint=engine._footprint(subject)):
            options.append(name)
    if not options:
        # A constrained heading policy cannot degrade into ordinary away-from-caster movement.
        # The shared forced-movement contract treats (0, 0) as an explicit stop.
        return (0, 0) if sideways else None
    if relative_directions:
        if not set(relative_directions) <= {"away", "toward"}:
            raise ValueError("relative_directions must contain away and/or toward")
        toward = (-away[0], -away[1])
        legal_vectors = {DIRECTIONS[name] for name in options}
        relative_vectors = {name: vector for name, vector in (("away", away), ("toward", toward))
                            if name in relative_directions and vector in legal_vectors}
        if not relative_vectors:
            return None
        options = list(relative_vectors)
        preferred = ["away"] if "away" in options else []
    else:
        relative_vectors = {}
        preferred = [name for name in options if DIRECTIONS[name] == away][:1]
    labels = ({"away": f"Push {subject.display_name} away from you (up to {distance_ft} feet)",
               "toward": f"Pull {subject.display_name} toward you (up to {distance_ft} feet)"}
              if relative_directions else
              {name: f"Move {subject.display_name} {name} (up to {distance_ft} feet, stopping at obstructions)"
               for name in options})
    prompt = (f"{ctx.action.display_name}: choose to push {subject.display_name} away from you or pull them toward you, "
              f"up to {distance_ft} feet. A blocked route stops early; no extra cost."
              if relative_directions else
              f"{ctx.action.display_name}: choose one direction to move {subject.display_name} "
              f"{distance_ft} feet without provoking Opportunity Attacks. A blocked route stops early; no extra cost.")
    chosen = ask(engine, ctx.intent, checkpoint_id(engine, "directed_movement", subject.entity_id), actor,
        "choice:needle.directed_movement", options, preferred=preferred,
        labels=labels, target_id=subject.entity_id,
        name=ctx.action.display_name, feature_id=ctx.source,
        prompt=prompt)
    vector = relative_vectors[chosen[0]] if chosen and relative_directions else DIRECTIONS[chosen[0]] if chosen else None
    if vector is not None:
        _DIRECTION.set((*request[:4], vector, request[5]))
    return vector


def optional_displacement_distance(ctx, subject, row, maximum_ft):
    """An opted-in push chooses its distance in map-square increments."""
    if not (row.get('optional_distance_ft') or row.get('optional')):
        return None
    from .needle import ask, checkpoint_id
    feet = list(range(maximum_ft // 5 * 5, -1, -5))
    either = row.get('direction') == 'either'
    if either:
        gap = ctx.engine._distance_actor_to_actor(ctx.actor, subject)
        feet += [-ft for ft in feet if 0 < ft < gap]
    picked = ask(ctx.engine, ctx.intent,
        checkpoint_id(ctx.engine, 'optional_displacement', ctx.source, subject.entity_id),
        ctx.actor, 'choice:needle.displacement_distance', [str(ft) for ft in feet],
        labels={str(ft): f'{"Pull" if ft < 0 else "Push" if either else "Move"} {subject.display_name} {abs(ft)} feet' for ft in feet},
        minimum=1, maximum=1, preferred=[str(feet[0])],
        prompt=f'{ctx.action.display_name}: choose how far to {"push or pull" if either else "push"} {subject.display_name}, up to {maximum_ft} feet.')
    return int(picked[0]) if picked else 0


def _best_bearing(ctx, row, movers):
    """The bearing that carries them into most of the user's own areas, and then farthest from the user."""
    from .gate2_runtime_models import Position
    from .zones import _inside, typed_zones

    engine, steps = ctx.engine, int(row["distance_ft"]) // ctx.engine.grid.square_size_ft
    areas = [zone for zone in typed_zones(engine) if zone.owner_id == ctx.actor.entity_id and any("enter" in trigger["on"] for trigger in zone.trigger_profile.get("triggers") or ())]

    def way(body, key):
        here, (dx, dy) = body.position, DIRECTIONS[key]
        return [Position(x=here.x + dx * step, y=here.y + dy * step, z=here.z) for step in range(steps + 1) if engine.grid.in_bounds((here.x + dx * step, here.y + dy * step))]

    def worth(key):
        ways = [(body, way(body, key)) for body in movers]
        return (sum(not _inside(engine, body, zone, cells[0]) and any(_inside(engine, body, zone, cell) for cell in cells) for body, cells in ways for zone in areas),
                sum(engine.grid.distance_ft(ctx.actor.position, cells[-1]) for _, cells in ways))
    return max(DIRECTIONS, key=worth)


def shared_direction(ctx, row):
    """One bearing per activation, including vertical displacement on a three-dimensional board."""
    from .save_context import pick
    from .typed_executor import block_forced_movement, effect_subjects, in_state_now, run_effects

    in_area = row.get("applies_to") in ("creatures_in_area", "allies_in_area", "enemies_in_area")
    movers = [body for body in effect_subjects(ctx, row, harmful=True) if not row.get("only_state") or in_state_now(ctx, body, row["only_state"])] if in_area else [ctx.target]
    if not movers:
        return
    if "_bearing" not in ctx.damage_cache:
        choices = list(DIRECTIONS) if row.get("direction") == "horizontal" else [*DIRECTIONS, "up", "down"]
        bearing, = pick(ctx.engine, ctx.actor, "bearing", ctx.action.display_name, choices, subject=ctx.actor,
                        labels={key: key.title() for key in choices}, optional=False, preferred=["up" if "up" in choices else _best_bearing(ctx, row, movers)], intent=ctx.intent)
        ctx.damage_cache["_bearing"] = bearing
    bearing = ctx.damage_cache["_bearing"]
    if in_area:
        # Move the front rank first so it frees the squares the rear rank needs.
        dx, dy = DIRECTIONS[bearing]
        for body in sorted(movers, key=lambda a: a.position.x * dx + a.position.y * dy, reverse=True):
            single = ctx.on_hit_context(body)
            shared_direction(single, {**row, "applies_to": "target"})
            if row.get("stand"):
                run_effects(single, [{"type": "remove_condition", "applies_to": "target", "condition": "prone"}])
        return
    if bearing == "up" and row.get("on_ascent"):
        run_effects(ctx, row["on_ascent"])
    block_forced_movement(ctx, {**row, "type": "forced_movement", "direction": "away" if bearing in DIRECTIONS else bearing,
                                "heading": DIRECTIONS.get(bearing)})
