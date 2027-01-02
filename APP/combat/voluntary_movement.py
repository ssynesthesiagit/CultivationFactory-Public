"""Pure physical-path restrictions shared by native and granted movement.

Any condition whose own rule carries ``no_approach`` (combat/rules/typed_conditions.json) keeps a
creature from taking a willing step closer to the creature that applied it: Frightened ("It can't
willingly take a step closer while that source is visible", whose rule also carries
``no_approach_requires_source_visible``) and a printed "cannot willingly move closer to you"
(Name-Striking Tone's Kept at Distance, World-Transfixing Point, Sever the Battle Line, Consume
Fear), which has no such sight exception. The set and the exception are read from the shared rules
table, so a new ability needs no code here. Projected viewers are copies, never substitutions in
state. Forced displacement never uses this query, and neither does a teleport -- see
``approach_restriction``, which gates a voluntary teleport on the rules that do not
require sight.
"""

from typing import Any

from .relation_models import opposed
from .history_feed import note
from . import movement_steps, zones


def _blocking_conditions():
    """Condition name -> whether its rule also needs that source in sight."""
    from .typed_executor import rules

    return {name: bool(rule.get("no_approach_requires_source_visible"))
            for name, rule in (rules()["conditions"] or {}).items()
            if isinstance(rule, dict) and rule.get("no_approach")}


def turned_back(engine, actor, candidate):
    """The walk it really takes: under a rule ``turns_back_ft`` its first of each turn leads up to that far the opposite way instead."""
    from .gate2_runtime_models import Position
    from .typed_executor import condition_rules

    feet = max((int(rule["turns_back_ft"]) for rule in condition_rules(actor) if rule.get("turns_back_ft")), default=0)
    path = candidate.canonical_path
    if not feet or len(path) < 2 or actor.turn_flags.get("turned_back"):
        return candidate
    actor.turn_flags["turned_back"] = True
    start, end = path[0], path[-1]
    step_x, step_y = (start.x > end.x) - (start.x < end.x), (start.y > end.y) - (start.y < end.y)
    back, size = [start], engine.grid.square_size_ft
    while len(back) * size <= feet and back[-1].x + step_x >= 0 and back[-1].y + step_y >= 0:
        square = Position(x=back[-1].x + step_x, y=back[-1].y + step_y, z=start.z)
        if not engine.grid.volume_step_legal(back[-1], square, occupied_cells=engine._occupied_volumes_except(actor.entity_id),
                                             footprint=engine._footprint(actor)):
            break
        back.append(square)
    note(engine, "RULE:TURNED_BACK", actor, f"{actor.display_name} is turned around and walks {(len(back) - 1) * size} feet the other way.", ())
    return candidate.model_copy(update={"canonical_path": tuple(back), "destination": back[-1], "movement_cost_ft": (len(back) - 1) * size})


def nearest_foes(engine, actor, at=None):
    """The hostile creatures it perceives that stand nearest to it: more than one when they are equally near."""
    from .target_knowledge import can_see

    feet = {other.entity_id: engine._distance_actor_to_actor(actor, other, actor_position=at or actor.position)
            for other in engine.state.actors.values()
            if other.active and opposed(other, actor) and can_see(engine, actor, other)}
    return tuple(engine.state.actors[key] for key in sorted(feet) if feet[key] == min(feet.values()))


def held_to_nearest(actor):
    """A state's or condition's rule ``held_to_nearest_foe``: Disadvantage on attacks against any other creature, and no
    willing step farther from the nearest one."""
    return any(((c.data or {}).get("rule") or {}).get("held_to_nearest_foe") for c in actor.conditions.values())


def fear_sources(engine, actor):
    """Resolve owned conditions, without treating remembered positions as sight."""
    from types import SimpleNamespace

    blocking = _blocking_conditions()
    sources = list(nearest_foes(engine, actor)) if held_to_nearest(actor) else []
    for aid in sorted({approach_source_id(c) for c in actor.conditions.values() if c.condition_id[len('condition:typed.'):] in blocking}):
        if aid in engine.state.actors:
            sources.append(engine.state.actors[aid])
        elif zone := engine.state.zones.get(aid):
            sources.append(SimpleNamespace(entity_id=aid, position=zone.center, display_name=zone.trigger_profile["name"]))
    return tuple(sources)


def approach_source_id(condition):
    """The creature an approach bar protects; defaults to the condition's user.

    General movement_bar rows store a chosen creature in data['avoid']. Shared
    path and teleport queries must use that same identity, rather than imposing
    an additional bar around the caster. An area can instead name its zone id for a fixed source.
    """
    return (condition.data or {}).get('avoid') or condition.source_actor_id


def unconditional_sources(engine, actor):
    """The subset of :func:`fear_sources` whose rule forbids the step with or without sight."""
    blocking = _blocking_conditions()
    return tuple(engine.state.actors[aid] for aid in sorted({
        approach_source_id(c) for c in actor.conditions.values()
        if blocking.get(c.condition_id[len('condition:typed.'):]) is False and approach_source_id(c) in engine.state.actors}))


def approach_bar(engine, actor):
    """What keeps this creature from a willing step, as one question for one read-only query: ``bar(previous,
    destination)`` says why the step is refused, or None. None instead of a question when nothing holds it.

    A source that carries at least one rule which needs no sight forbids the step wherever the step starts; a source
    whose only rules require sight (Frightened) forbids it only while it is visible from the step's starting space.
    A hold at a distance (movement_steps) refuses the steps that cross its line, an area (zones.edges_refused) those over its edge.
    A route search asks about thousands of steps between a few hundred squares, so the question remembers what is seen
    and how far each source is from each square.
    """
    sources = fear_sources(engine, actor)
    holds = [(row, engine.state.actors[row["anchor_id"]]) for row in movement_steps.records(engine, actor)
             if row["anchor_id"] in engine.state.actors and row["anchor_id"] != actor.entity_id]
    edges = zones.edges_refused(engine, actor)
    if not sources and not holds and edges is None:
        return None
    from .condition_requirements import source_visible
    from .space import point
    held, blocking = held_to_nearest(actor), _blocking_conditions()
    bars = []
    for source in sources:
        rules = [flag for flag in (blocking.get(c.condition_id[len('condition:typed.'):])
                                   for c in actor.conditions.values() if approach_source_id(c) == source.entity_id)
                 if flag is not None]
        if rules:
            bars.append((source, all(rules)))
    feet, seen, nearest = {}, {}, {}

    def distance(source, position):
        key = (source.entity_id, point(position))
        if key not in feet:
            feet[key] = (engine._distance_actor_to_cell(actor, source.position, actor_position=position)
                         if source.entity_id in engine.state.zones else engine._distance_actor_to_actor(actor, source, actor_position=position))
        return feet[key]

    def visible(source, position):
        key = (source.entity_id, point(position))
        if key not in seen:
            viewer = actor if actor.position == position else actor.model_copy(update={'position': position})
            seen[key] = source_visible(engine, viewer, source.entity_id)
        return seen[key]

    def bar(previous, destination):
        if held:
            here = point(previous)
            if here not in nearest:
                nearest[here] = nearest_foes(engine, actor, previous)
            foes = nearest[here]
            if foes and all(distance(foe, destination) > distance(foe, previous) for foe in foes):
                return movement_steps.refusal("farther", actor.display_name, foes[0].display_name)
        for source, needs_sight in bars:
            if distance(source, destination) < distance(source, previous) and (not needs_sight or visible(source, previous)):
                return (f"{actor.display_name} stops: Frightened prevents a step closer to {source.display_name} while it is visible."
                        if needs_sight else movement_steps.refusal("closer", actor.display_name, source.display_name))
        for row, anchor in holds:
            mode = row["mode"]
            if mode == "threshold":
                crossed = zones.crosses_threshold(engine, actor, previous, destination)
            else:
                was, now = distance(anchor, previous), distance(anchor, destination)
                crossed = now > (row.get("within_ft") or 0) and (now < was and mode != "farther" or now > was and mode != "closer")
            if crossed:
                return movement_steps.refusal(mode, actor.display_name, anchor.display_name)
        stop = edges and edges(previous, destination)
        return stop["label"] if stop else None
    return bar


def path_allowed(engine, actor, path, *, bar=approach_bar):
    """Check every canonical step, including a retreat followed by approach. Many paths of one query share its ``bar``."""
    if bar is approach_bar:
        bar = approach_bar(engine, actor)
    return bar is None or all(bar(a, b) is None for a, b in zip(path, path[1:]))


def edge_predicate(engine, actor):
    """Pure query-scoped restriction for native/granted route search, or None.

    Capture source identities once per query. The grid invokes this only for
    geometrically legal edges; commit still rechecks current fear and sight.
    """
    bar = approach_bar(engine, actor)
    return bar and (lambda previous, destination: bar(previous, destination) is None)


# The approach restriction's one deliberate gap: a voluntary teleport closer.
# "cannot willingly move closer to you" restricts the holder's own choices, so a
# teleport the holder chooses that lands it closer is a voluntary approach. This
# closes the gap through the engine's existing teleport_check seam, only for the
# rules that need no sight; Frightened's step rule is untouched. Forced
# displacement is not a teleport and never reaches here.

def approach_restriction(engine: Any, actor: Any, start: Any, destination: Any) -> bool | None:
    """A voluntary teleport that would land the holder next to a source of an unconditional
    no_approach condition fails, and says so in plain words. Nothing else changes."""
    from .zones import note

    sources = unconditional_sources(engine, actor)
    if not sources:
        return None
    for source in sources:
        before = engine._distance_actor_to_actor(actor, source, actor_position=start)
        after = engine._distance_actor_to_actor(actor, source, actor_position=destination)
        if after < before:
            note(engine, "condition:typed.no_approach", actor,
                 f"Kept at Distance: {actor.display_name} cannot teleport closer to {source.display_name}.")
            return False
    return None


# A creature that "cannot willingly move closer to" someone, or has Disadvantage
# on attacks against someone, plus tethers (a condition tying a creature to an
# anchor with a maximum length).
#
#   movement_bar  {"applies_to": "target", "avoid": "source" | "ally", "duration": ...}
#   attack_bar    {"applies_to": "target", "avoid": "ally", "duration": ...}
#
# avoid names the creature to keep away from: "source" is the ability's user,
# "ally" is chosen through the owner's bounded choice; with "area" that choice also holds the middle and the
# edge of the user's area that counts as this and that the creature stands in. movement_bar puts
# condition:typed.no_approach on the creature and gate rejects a Move path whose
# next step moves nearer. A typed movement and a forced push or pull are not
# "willingly move" and are untouched. attack_bar gives the next attack against
# that creature Disadvantage. Tethers: data {"tether_ft": n} (anchored at the
# applying creature while it is active, or with "tether_here": true to where it stood, with "tether_mark" at the nearest other bearer of that mark of the applier's; {"tied_together_ft": n}: to every other
# creature the same use holds), or register_tether(condition_id, reader)
# for a plug-in's own saved shape; tether/tether_to read every shape.

CONDITION = "condition:typed.no_approach"
_TETHER_READERS: dict[str, Any] = {}


def tether(engine: Any, condition: Any, holder: Any = None) -> tuple[Any, int] | None:
    """The anchor square and the length a condition ties its creature with, or None."""
    reader = _TETHER_READERS.get(condition.condition_id)
    return reader(engine, condition, holder) if reader is not None else plain_tether(engine, condition, holder)


def plain_tether(engine: Any, condition: Any, holder: Any = None) -> tuple[Any, int] | None:
    """The generic shape every unregistered tether shares: an integer tether_ft from the active
    creature that applied the condition; "no_farther" is as long as the two stand apart now."""
    length = (condition.data or {}).get("tether_ft")
    anchor = engine.state.actors.get(condition.data.get("other_end") or condition.source_actor_id)
    if anchor is not None and condition.data.get("tether_summon") and holder is not None:  # held by the applier's nearest creature of that group
        from .summons import nearest

        anchor = nearest(engine, anchor, condition.data["tether_summon"], holder)
    if length == "no_farther" and holder is not None:
        length = max(5, engine.grid.distance_ft(holder.position, anchor.position)) if anchor is not None else None
    if type(length) is not int or length <= 0:
        return None
    if condition.data.get("tether_at"):
        from .gate2_runtime_models import Position

        return Position(**condition.data["tether_at"]), length
    if condition.data.get("tether_mark"):
        from .action_geometry import marked_partner

        anchor = marked_partner(engine, condition.source_actor_id, condition.data["tether_mark"], holder)
    return (anchor.position, length) if anchor is not None and anchor.active else None


def tether_to(engine: Any, holder: Any, held: Any) -> int | None:
    """The length in feet of a tether holder controls that holds held, or None. Pure: reads state only."""
    if holder is None or held is None or not (holder.active and held.active):
        return None
    best: int | None = None
    for condition in held.conditions.values():
        if condition.source_actor_id != holder.entity_id:
            continue
        tied = tether(engine, condition, held)
        if tied is None or tied[0] != holder.position and not condition.data.get("link"):
            continue
        feet = int(tied[1])
        best = feet if best is None else max(best, feet)
    return best


def chosen(ctx: Any, subject: Any, row: dict[str, Any]) -> Any:
    """Ask the caster which creature the other may not come closer to: an ally, or "any" (itself included); decline is inert."""
    if row.get("avoid") not in ("ally", "any"):
        return ctx.actor
    engine = ctx.engine
    from . import stealth
    from . import needle

    allies = sorted((other for other in engine.state.actors.values()
                     if other.active and other is not subject
                     and (row["avoid"] == "any" or other.team_id == ctx.actor.team_id and other is not ctx.actor)
                     and stealth.sees(engine, subject, other)),
                    key=lambda other: (engine._distance_actor_to_actor(subject, other), other.entity_id))
    places = {}
    if row.get("area"):
        for zone in zones.owned(engine, ctx.actor, row["area"]):
            if zones._inside(engine, subject, zone):
                at = zone.center.model_dump(mode="json")
                places = {"eye": {"near": at, "label": "Cannot willingly move closer to the Eye"},
                          "exit": {"far": at, "label": "Cannot willingly move closer to an exit"}}
                for gate, key in (zone.trigger_profile.get("ring") or {}).get("nodes", {}).items():
                    if not (post := engine.state.objects[key]).destroyed:
                        places[gate] = {"near": post.position.model_dump(mode="json"), "label": f"Cannot willingly move closer to the Node under {gate}"}
    ids = needle.ask(engine, ctx.intent, needle.checkpoint_id(engine, 'RED_LINE_ALLY', ctx.source, subject.entity_id),
        ctx.actor, 'choice:needle.red_line_ally', [*(a.entity_id for a in allies), *places],
        labels={**{key: f"The Node under {key}" for key in places}, "eye": "The Eye", "exit": "The way out", **{a.entity_id: a.display_name for a in allies}},
        prompt=f"{ctx.action.display_name}: whom may {subject.display_name} not move closer to?",
        name=ctx.action.display_name, target_id=subject.entity_id, maximum=1, allow_decline=True)
    return (places.get(ids[0]) or engine.state.actors[ids[0]]) if ids else None


def movement_bar(ctx: Any, row: dict[str, Any]) -> None:
    from .typed_executor import effect_subjects, effect_expiry

    for subject in effect_subjects(ctx, row, harmful=True):
        if not subject.active:
            continue
        avoided = chosen(ctx, subject, row)
        if avoided is None:
            continue
        if isinstance(avoided, dict):
            ctx.engine._apply_condition(subject, CONDITION, ctx.source, ctx.actor.entity_id, data=avoided,
                                        expires_on=effect_expiry(ctx, row, subject, condition=True) or "START_OF_SOURCE_NEXT_TURN")
            continue
        ctx.engine._apply_condition(subject, CONDITION, ctx.source, ctx.actor.entity_id,
                                    expires_on=effect_expiry(ctx, row, subject, condition=True) or "START_OF_SOURCE_NEXT_TURN",
                                    data={"avoid": avoided.entity_id, "label": f"Cannot willingly move closer to {avoided.display_name}"})


def attack_bar(ctx: Any, row: dict[str, Any]) -> None:
    from .typed_executor import effect_subjects, effect_expiry

    for subject in effect_subjects(ctx, row, harmful=True):
        if not subject.active:
            continue
        avoided = chosen(ctx, subject, row)
        if avoided is None:
            continue
        ctx.engine._add_modifier(subject, ctx.source, "attack_mode_vs", "SET", f"DISADVANTAGE:{avoided.entity_id}", "NEXT_ATTACK",
                                 expires_on=effect_expiry(ctx, row, subject) or "START_OF_SOURCE_NEXT_TURN")


def gate(engine: Any, actor: Any, candidate: Any, action: Any) -> bool | None:
    if getattr(candidate.kind, "value", candidate.kind) != "MOVE" or candidate.destination is None:
        return None
    for held in actor.conditions.values():
        tied = (tether(engine, held, actor.model_copy(update={"position": candidate.destination}) if (held.data or {}).get("tether_mark") else actor)  # the partner nearest to where it goes
                if held.condition_id in _TETHER_READERS or "tether_ft" in (held.data or {}) else None)
        if tied is not None and engine.grid.distance_ft(candidate.destination, tied[0]) > tied[1]:
            return False  # beyond the tether's length
        among = (held.data or {}).get("tied_together_ft")
        if among and any(other is not actor and other.active and engine.grid.distance_ft(candidate.destination, other.position) > among
                         and any(c.data.get("tied_together_ft") and (c.source_definition_id, c.source_actor_id) == (held.source_definition_id, held.source_actor_id)
                                 for c in other.conditions.values()) for other in engine.state.actors.values()):
            return False  # too far from another creature on the same chain

    for held in actor.conditions.values():
        if edge := ((held.data or {}).get("rule") or {}).get("no_crossing"):  # the edge of an area named like this
            for zone in zones.owned(engine, engine.state.actors[held.source_actor_id], edge):
                if any(zones._inside(engine, actor, zone, step) != zones._inside(engine, actor, zone)
                       for step in (*candidate.canonical_path, candidate.destination)):
                    return False
        if held.condition_id != CONDITION:
            continue
        if at := held.data.get("near") or held.data.get("far"):  # a place: no step nearer to it, or none farther from it
            from .gate2_runtime_models import Position

            away = [engine.grid.distance_ft(step, Position(**at)) for step in (actor.position, *candidate.canonical_path, candidate.destination)]
            if any(two < one if held.data.get("near") else two > one for one, two in zip(away, away[1:])):
                return False
            continue
        avoided = engine.state.actors.get(str((held.data or {}).get("avoid") or ""))
        if avoided is None or not avoided.active:
            continue
        previous = engine.grid.distance_ft(actor.position, avoided.position)
        for step in (*candidate.canonical_path, candidate.destination):
            distance = engine.grid.distance_ft(step, avoided.position)
            if distance < previous:
                return False
            previous = distance
    return None
