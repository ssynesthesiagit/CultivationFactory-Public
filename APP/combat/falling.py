"""Transactional vertical displacement and falling, independent of ability ids.

Native descent dispatches each committed arrival through zones.on_moved as
forced movement. Area entry may revoke a support surface; descent then resumes
within the same transaction and round budget, with one cumulative damage packet.
The existing zone dispatcher owns trigger limits, recipient rules and choices.
"""
from dataclasses import dataclass

from . import damage_context
from .flight import profile
from .gate2_runtime_models import DiceSpec, Position
from .movement_passage import incapacitated
from .read_queries import shared_query
from .space import point
from .roof_movement import on_walkway

SOURCE = "system:combat.falling"


@dataclass(frozen=True)
class Fall:
    actor_id: str
    distance_ft: int
    cause: str


def supported(engine, actor, position=None):
    """The ground, a raised structure one can walk on, or the top of an explicitly finite solid terrain column.

    Support is a pure query over one projected creature and one square. A
    read-only frame shares it between the route check and every later quote that
    asks about the same square; outside a frame every call computes afresh.
    """

    target = position or actor.position
    if not target.z and not engine.grid.drops:
        return True
    key = ('falling.supported', id(actor), point(target))
    return shared_query(engine, key, lambda: _supported(engine, actor, target), refs=(actor,))


def _supported(engine, actor, position):
    if position.z == 0 and not engine.grid.drop_at(position, engine._footprint(actor)):
        return True
    if on_walkway(engine, position):
        return True
    if not engine.grid.volume_legal(position, footprint=engine._footprint(actor)):
        return False
    if any(z.active and (z.trigger_profile.get("profile") or {}).get("lift_ft") and z.center.z == position.z
           and engine.grid.distance_ft(z.center, position) <= z.trigger_profile["size_ft"] for z in engine.state.zones.values()):
        return True
    if engine.grid.roof_supported(position, engine._footprint(actor)):
        return True
    return any(engine.grid.terrain_at((x, y, position.z-1), "BLOCKED")
               for x, y in engine._actor_cells(actor, position))


def can_stand(engine, actor, position, aloft=None):
    """Whether actor may end its move at ``position`` without falling from it.

    The one rule for every landing (teleport, Flash Step, forced routes, the
    Gate4 menu): ground, support (a roof, a raised top), or a means to
    stay aloft (flight with speed, Hover, suspension, or a held grip). A free
    volume is not yet a standing place. ``required`` is the separate question
    of whether a creature is falling right now. ``aloft`` is the actor's own
    ``remains_aloft`` answer, which a loop over many squares asks once.
    """
    if aloft or not position.z and not engine.grid.drops:
        return True
    if aloft is None:
        aloft = shared_query(engine, ('remains_aloft', id(actor), point(actor.position)),
                             lambda: remains_aloft(engine, actor), refs=(actor,))
    if aloft or supported(engine, actor, position):
        return True
    from .roof_movement import can_hold
    return bool(can_hold(engine, actor, at=position))


def required(engine, actor):
    if not engine._on_battlefield(actor):
        return False
    if supported(engine, actor):
        return False
    if actor.entity_id in getattr(engine, "_deliberate_falls", ()):
        return True
    # Ask the creature's capability before the climbing hold: Hover or
    # suspension answers False on every square, and a route check visits many
    # of them. The answer is the same either way, and supported squares and
    # deliberate falls keep their original precedence above.
    if remains_aloft(engine, actor):
        return False
    from .roof_movement import can_hold
    if can_hold(engine, actor):
        return False
    from .links import partners
    return not any(remains_aloft(engine, other) and not supported(engine, other) for other in partners(engine, actor))  # it hangs from a flyer


def remains_aloft(engine, actor):
    """Whether recorded flight can keep this creature aloft under its posture/rules.

    Shared by actual fall resolution and hypothetical landing checks so a
    landing cannot offer a square from which this creature immediately falls.
    """
    capability = profile(engine, actor)
    if capability.hover or capability.suspended:
        return True
    blocking = shared_query(engine, ('falling.ground_condition', id(actor)),
                            lambda: _blocks_flight(actor), refs=(actor,))
    return (bool(capability.speed_ft) and actor.active and actor.current_hp > 0
            and not blocking and not engine._has_condition(actor, "condition:core.prone"))


def _blocks_flight(actor):
    from .typed_executor import condition_rules
    return any(row.get("no_actions") or row.get("speed_zero") or row.get("ends_on_stand_up")
               for row in condition_rules(actor))


def plan_distance(engine, actor):
    """The distance this creature's pending fall would cover, in feet."""
    return _depth(engine, actor, landing(engine, actor))


def _depth(engine, actor, ground):
    """Feet from here down to ``ground``. Over a drop one falls to its bottom too, and climbs out at the nearest edge."""
    start = actor.position
    if ground is not None and (ground.x, ground.y) == (start.x, start.y):
        return (start.z - ground.z) * 5
    return start.z * 5 + engine.grid.drop_at(start, engine._footprint(actor))


def settings(actor):
    """Recorded generic protection data, e.g. an active Featherfall effect."""
    held = [{**c.data, **(c.data.get("rule") or {})} for c in actor.conditions.values()]  # its own, and those of the areas it is in
    caps = [data["fall_speed_ft"] for data in held if "fall_speed_ft" in data]
    if any(type(value) is not int or value < 5 or value % 5 for value in caps):
        raise ValueError("fall_speed_ft must be positive five-foot increments")
    return (min(caps) if caps else None,
            any(data.get("fall_damage_immune") for data in held),
            any(data.get("fall_lands_upright") for data in held))


def cushion(engine, actor, distance, less_by="fall_damage_less"):
    """(feet of a fall that do not count, damage taken off it): the rules ``fall_ignored_ft`` and ``fall_damage_less``
    (a number or a formula of whoever grants it) of its conditions and the areas it is in. A fall its trait ``safe_fall``
    covers does not count at all. ``less_by`` "slam_damage_less": what the damage of being slammed into something loses."""
    from .needle import numbers_of
    from .source_compilation import _traits
    from .typed_executor import condition_rule_instances, formula_value
    from .unmaking import cultivation_level

    feet, less = 0, 0
    for held, rule in condition_rule_instances(actor):
        rule = {**(held.data or {}), **rule}
        value = lambda key: formula_value(rule[key], numbers_of(engine, engine.state.actors[held.source_actor_id]))[0] if rule.get(key) else 0  # noqa: E731
        feet, less = max(feet, value("fall_ignored_ft")), less + value(less_by)
    if less_by == "fall_damage_less" and actor.turn_flags.pop("_round_climbing_grant", False):
        for other in engine.state.actors.values():
            if engine._distance_actor_to_actor(actor, other) <= 5:
                for held in other.conditions.values():
                    if held.source_actor_id == actor.entity_id:
                        feet = max(feet, held.data.get("placement", {}).get("landing_allowance", 0))
    for row in _traits(engine, actor, "safe_fall"):
        feet = max(feet, row["distance_ft"] if row.get("first") else distance if distance <= row.get("distance_ft", distance) else 0)
    for row in _traits(engine, actor, less_by):
        less += row.get("per_cl", 0) * cultivation_level(engine, actor) + formula_value(row.get("amount", 0), numbers_of(engine, actor))[0]
    return feet, less


def soft_fall(ctx, row):
    """A harmless fall for the falling target (``feet_per_round``: a slow one), and for up to ``count`` creatures in all: each
    further faller is the user's choice and pays ``each`` (resource, amount) of its own, if the ability asks for it."""
    from .needle import ask, checkpoint_id
    from .typed_executor import effect_expiry

    engine, user = ctx.engine, ctx.actor
    chosen, each = [ctx.target], row.get("each")
    others = {a.entity_id: a.display_name for a in engine.state.actors.values()
              if a is not ctx.target and a.team_id == user.team_id and required(engine, a) and not settings(a)[1]
              and plan_distance(engine, a) >= 10 and engine._distance_actor_to_actor(user, a) <= row["range_ft"]}
    most = min(len(others), ctx.formula(row.get("count", 1)) - 1, *([user.resources[each["resource_id"]] // each["amount"]] if each else ()))
    if most > 0:
        picked = ask(engine, ctx.intent, checkpoint_id(engine, "soft_fall", user.entity_id), user, "choice:needle.soft_fall",
                     list(others), labels=others, maximum=most, allow_decline=True, name=ctx.action.display_name,
                     prompt=f"{ctx.action.display_name}: choose who else to catch" + (f", for {each['amount']} {each['name']} each." if each else "."))
        for key in picked:
            if each:
                engine._spend_resource(user, each["resource_id"], each["amount"], ctx.source)
            chosen.append(engine.state.actors[key])
    if row.get("glide"):
        _glide(ctx, row["glide"], [user])
    for faller in chosen:
        engine._apply_condition(faller, "condition:typed.soft_fall", ctx.source, user.entity_id,
                                expires_on=effect_expiry(ctx, row, faller, condition=True),
                                data={"label": ctx.action.display_name, **({"fall_speed_ft": row["feet_per_round"]} if "feet_per_round" in row else {}),
                                      "fall_damage_immune": True, "fall_lands_upright": True})


def remaining_packet(engine, target, amount, damage_type, source, intent):
    """Record the landing outcome of the final falling-damage packet; the amount is unchanged."""
    context = getattr(engine, "_fall_packet", None)
    if context is None or source != SOURCE or context.actor_id != target.entity_id:
        return amount
    prone = bool(getattr(engine, "_fall_land_prone", True))
    # Avoiding all falling damage also avoids Prone. Temporary HP is applied
    # later and does not change this damage-based landing rule.
    engine._fall_land_prone = prone and amount > 0
    engine._fall_damage_taken = amount
    return amount


def landing(engine, actor):
    """Nearest empty ground footprint; falling never commits an overlapping token.

    A occupied landing square deflects to the nearest legal one, with stable grid
    ordering. If the entire map has no ground space, stop above the obstruction
    and record that exceptional blocked landing instead of crashing the fight.
    """
    start = actor.position
    occupied = engine._occupied_volumes_except(actor.entity_id)
    for z in range(start.z-1, -1, -1):
        candidate = start.model_copy(update={"z": z})
        if supported(engine, actor, candidate) and engine.grid.volume_legal(candidate, footprint=engine._footprint(actor), occupied_cells=occupied):
            return candidate
        if engine.grid.roof_supported(candidate, engine._footprint(actor)):
            # An occupied roof cannot be skipped to land in the room below it.
            # Keep the existing blocked-landing outcome until space is clear.
            return None
    candidates = sorted((max(abs(x-start.x), abs(y-start.y)), (x-start.x)**2 + (y-start.y)**2, x, y)
                        for x in range(engine.grid.width) for y in range(engine.grid.height))
    for *_, x, y in candidates:
        candidate = Position(x=x, y=y)
        if supported(engine, actor, candidate) and engine.grid.volume_legal(candidate, footprint=engine._footprint(actor), occupied_cells=occupied):
            return candidate
    return None


def came_down(engine, actor, feet):
    """It has just come down this far and stands: whoever has an ability for that moment may answer, before any falling damage."""
    if feet > 0 and actor.active and supported(engine, actor):
        from .typed_reactions import on_creature_event

        engine._typed_trigger_damage = feet
        on_creature_event(engine, actor, "descends", moved_ft=feet)


def settle(engine, cause="system:combat.effect", intent=None, *, dice=None, safe_landing=None):
    """``dice``: what a printed launch says this fall deals, [count, sides], in place of the height's own.
    A condition with ``safe_landing: true`` releases its holder without damage or Prone."""
    if getattr(engine, "_settling_falls", False) or not hasattr(engine, "state"):
        return
    from .paid_relocation import observe_falls, falling_scope
    observe_falls(engine)
    def due(actor):
        if actor.current_hp == 0 and actor.life_state is None:
            return False  # struck down this moment: it falls once its life state is settled (LIFE_STATE_CHANGED)
        if not required(engine, actor):
            return False
        rate, _, _ = settings(actor)
        return rate is None or actor.turn_flags.get("fall_round_number") != engine.state.round_number or int(actor.turn_flags.get("fall_round_ft", 0)) < rate
    actors = tuple(actor for actor in engine.state.actors.values() if due(actor))
    if not actors:
        return
    engine._settling_falls = True
    try:
        intent = intent if intent is not None else getattr(engine, "_active_intent", None)
        for actor in actors:
            if not required(engine, actor):
                continue
            if actor.entity_id != safe_landing and plan_distance(engine, actor) >= 10 and not settings(actor)[1]:
                from .typed_reactions import on_creature_event

                engine._typed_trigger_damage = plan_distance(engine, actor)  # the feet of the fall, for an effect that spends them
                on_creature_event(engine, actor, "starts_falling")
                if not required(engine, actor):
                    continue  # caught
            with falling_scope(engine, actor):
                _fall(engine, actor, cause, intent, dice, actor.entity_id == safe_landing)
    finally:
        engine._settling_falls = False


def _glide(ctx, feet, group):
    from .movement_paths import to_nearest_space
    from .needle import ask, cell_id, checkpoint_id
    from .terrain_materials import placement_legal

    engine, first = ctx.engine, group[0]
    at = first.position
    cells = {cell_id(p): p for p in engine.grid.cells_in_radius(at, feet) if p.z == at.z and placement_legal(engine, first, p)
             and engine._line_of_sight_actor_to_cell(first, p)}
    if cells:
        pick = ask(engine, ctx.intent, checkpoint_id(engine, "glide", ctx.source), ctx.actor, "choice:needle.glide", list(cells),
                   prompt="Glide where?", allow_decline=True, default="decline", space_cells={k:p.model_dump() for k,p in cells.items()})
        if pick:
            for a in group:
                to_nearest_space(engine, a, ctx.source, by=ctx.actor, near=cells[pick[0]])


def catch_fall(ctx, row):
    from .movement_paths import to_nearest_space
    from .needle import ask, checkpoint_id

    engine, owner, first = ctx.engine, ctx.actor, ctx.target
    group = [first]
    if row.get("second"):
        others = [a.entity_id for a in engine.state.actors.values() if a not in (owner, first) and a.team_id == owner.team_id
                  and required(engine, a) and engine.grid.distance_ft(first.position, a.position) <= 5]
        if others:
            picked = ask(engine, ctx.intent, checkpoint_id(engine, "catch", ctx.source), owner, "choice:needle.catch",
                         others, prompt="Catch another faller?", allow_decline=True)
            group.extend(engine.state.actors[k] for k in picked)
    at = first.position
    to_nearest_space(engine, owner, ctx.source, by=owner, near=at)
    group.append(owner)
    if row.get("glide"):
        _glide(ctx, row["glide"], group)
    if "ignore_ft" in row:
        for a in group:
            _fall(engine, a, ctx.source, ctx.intent, None, False, ignore_ft=row["ignore_ft"])
        return
    catch = [owner, row["amount"]]
    for a in group:
        _fall(engine, a, ctx.source, ctx.intent, None, False, catch)


def _fall(engine, actor, cause, intent, dice, safe, catch=None, ignore_ft=0):
    """Report fall_damage_less as damage_reduced by the fall's end, e.g. 4 points prevented on landing."""
    # Each arrival is a native forced entry, in the accepted action transaction.
    # Entry may remove provisional support. Continue below it before calculating
    # one damage packet for the complete descent; zone receipts still enforce
    # their own per-turn limits. A choice/error unwinds movement and entry alike.
    from . import zones
    rate, immune, upright = settings(actor)
    spent = int(actor.turn_flags.get("fall_round_ft", 0)) if actor.turn_flags.get("fall_round_number") == engine.state.round_number else 0
    distance = 0
    while True:
        previous = actor.position
        ground = landing(engine, actor)
        segment = _depth(engine, actor, ground)
        over = engine.grid.drop_at(previous, engine._footprint(actor))
        if rate is not None:
            segment = min(segment, max(0, rate-spent-distance) // 5 * 5)
        if not segment:
            break
        end_z = previous.z - segment // 5
        destination = previous.model_copy(update={"z": end_z}) if ground is not None and end_z > ground.z else ground
        if destination is None:
            engine._append_event("PASSIVE_TRIGGERED", SOURCE, actor_id=actor.entity_id,
                payload={"log": f"{actor.display_name}'s fall cannot land: no space can fit the creature. Clear a landing space.",
                         "blocked_landing": True})
            return
        # A slow descent also stops above a newly occupied volume rather than overlapping it.
        occupied = engine._occupied_volumes_except(actor.entity_id)
        if not engine.grid.volume_legal(destination, footprint=engine._footprint(actor), occupied_cells=occupied):
            return
        distance += segment
        if rate is not None:
            actor.turn_flags.update(fall_round_number=engine.state.round_number, fall_round_ft=spent+distance)
        actor.position = destination
        actor.climbing = False
        engine._append_event("MOVEMENT_COMMITTED", SOURCE, actor_id=actor.entity_id,
            payload={"destination": destination.model_dump(mode="json"),
                     "path": [previous.model_dump(mode="json"), destination.model_dump(mode="json")],
                     "cost_ft": 0, "forced": True, "fall_distance_ft": segment})
        zones.on_moved(engine, actor, previous, destination, forced=True)
        # Nested entry movement owns its destination. Never continue a stale
        # descent after a relocation, lost eligibility, or restored flight.
        if actor.position != destination or not actor.active or engine.state.terminal_result is not None or not required(engine, actor):
            break
    if not distance:
        return
    came_down(engine, actor, distance)
    land(engine, actor, distance, cause, intent, dice, safe, safe, catch, ignore_ft, over)


def land(engine, actor, distance, cause, intent, dice=None, immune=False, upright=False, catch=None, ignore_ft=0, over=0, sideways=False):
    """The end of a fall of so many feet, in whatever direction it went: its damage, and Prone."""
    _, unhurt, on_its_feet = settings(actor)
    immune, upright = immune or unhurt, upright or on_its_feet
    from .source_compilation import _traits
    upright = upright or any(_traits(engine, actor, "lands_upright")) and not incapacitated(actor)
    amount = prevented = 0
    if not immune:
        from .typed_executor import condition_rules
        ignored, less = cushion(engine, actor, distance)
        counted = distance - max(ignored, ignore_ft)
        if counted >= 10:
            roll = engine.roller.roll(DiceSpec(count=dice[0], sides=dice[1]) if dice else DiceSpec(count=min(20, counted//10), sides=6), actor_id=actor.entity_id, reason="FALLING_DAMAGE")
            engine._record_roll(roll)
            engine._append_event("DAMAGE_ROLLED", SOURCE, actor_id=actor.entity_id, target_ids=(actor.entity_id,), payload=roll.model_dump(mode="json"))
            prevented = min(less, roll.total)
            amount = max(0, roll.total - less) // (2 if any(rule.get("fall_damage_half") for rule in condition_rules(actor)) else 1)
    if catch:
        saved = min(amount, catch[1])
        amount -= saved
        catch[1] -= saved
    receiver = catch[0] if catch else actor
    prior = (getattr(engine, "_fall_packet", None), getattr(engine, "_fall_land_prone", True), getattr(engine, "_fall_damage_taken", 0))
    engine._fall_packet, engine._fall_land_prone, engine._fall_damage_taken = Fall(receiver.entity_id, distance, cause), not upright and receiver is actor, amount
    # A fall commits its damage outside the typed executor, so it opens the same transient frames a
    # typed commit opens: the damage TYPE it is committing (Bludgeoning), which lets a printed "when
    # you take bludgeoning damage" limit answer a fall instead of standing off, and the delivery
    # record (combat/damage_context.py), which lets a printed "damage from a trap, a collapse,
    # falling stone ..." limit tell a fall from a sword. Both read-only and restored, so nothing is
    # written to the journal or the fight state.
    previous_type = getattr(engine, "_typed_pending_damage_type", None)
    try:
        engine._typed_pending_damage_type = "BLUDGEONING"
        with damage_context.delivering(engine, SOURCE, hazard=damage_context.FALLING):
            engine._commit_damage(receiver, amount, "BLUDGEONING", SOURCE, actor.entity_id, intent, reaction_depth=0)
    finally:
        prone, taken = engine._fall_land_prone, engine._fall_damage_taken
        engine._fall_packet, engine._fall_land_prone, engine._fall_damage_taken = prior
        engine._typed_pending_damage_type = previous_type
    landed = sideways or supported(engine, actor)
    if landed and prone and not engine._has_condition(actor, "condition:typed.prone"):
        engine._apply_condition(actor, "condition:typed.prone", SOURCE, actor.entity_id, expires_on=None)
    if landed and prevented:
        from .typed_reactions import on_amount
        on_amount(engine, {"kind": "damage_reduced", "actor": actor, "subject": actor, "amount": prevented, "left": amount,
                           "damage_type": "BLUDGEONING", "source_id": SOURCE})
    suffix = f" It is still {actor.position.z*5} ft. above the ground." if not landed else " It climbs out at the nearest edge." if over else ""
    subject = "and" if actor is receiver else f"and {receiver.display_name}"
    engine._append_event("PASSIVE_TRIGGERED", SOURCE, actor_id=actor.entity_id,
        payload={"log": f"{actor.display_name} falls {distance} ft. {subject} takes {taken} Bludgeoning damage.{suffix}",
                 "fall_distance_ft": distance, "damage_taken": taken})


def drop(engine, actor, intent=None):
    """Deliberately release support, retaining normal falling protections/hooks."""
    prior = getattr(engine, '_deliberate_falls', ())
    engine._deliberate_falls = (*prior, actor.entity_id)
    actor.climbing = False
    try:
        settle(engine, 'system:combat.jump_down', intent)
    finally:
        engine._deliberate_falls = prior


def displace(engine, actor, steps, source, *, intent=None, settle_after=True, trigger_entry=False, willing=False):
    """An explicitly authorized launch/descent; no payment or OA. ``willing`` counts it as the follower’s own movement."""
    if type(steps) is not int or type(trigger_entry) is not bool:
        raise ValueError("vertical displacement requires integer five-foot steps and boolean entry policy")
    if steps > 0 and not profile(engine, actor).can_ascend:
        return 0
    previous = actor.position
    path = [previous]
    occupied = engine._occupied_volumes_except(actor.entity_id)
    direction = 1 if steps > 0 else -1
    for _ in range(abs(steps)):
        z = path[-1].z + direction
        if z < 0:
            break
        nxt = path[-1].model_copy(update={"z": z})
        if not engine.grid.volume_step_legal(path[-1], nxt, footprint=engine._footprint(actor), occupied_cells=occupied):
            engine._record_movement_collision(actor, nxt)
            break
        path.append(nxt)
    actor.position = path[-1]
    if len(path) > 1:
        engine._append_event("MOVEMENT_COMMITTED", source, actor_id=actor.entity_id,
            payload={"destination": actor.position.model_dump(mode="json"), "path": [p.model_dump(mode="json") for p in path],
                     "cost_ft": 0, "forced": not willing})
        if trigger_entry:
            from . import zones
            zones.on_moved(engine,actor,previous,actor.position,forced=True)
    if settle_after:
        settle(engine, source, intent)
    return (len(path)-1)*5
