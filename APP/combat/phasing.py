"""Moving through solid matter.

A state rule ``phases`` lets its holder move through walls, floors and objects as Difficult Terrain. Matter that is ``sealed``, an
artifact, and whatever locks its holder against teleporting still stop it: ``phases: true`` never passes them, ``phases: "contest"``
tries each with an opposed Cultivation Check, once a turn, and passes a sealed barrier of its own Cultivation Level or lower;
``phases: 10`` is ``true`` through solids at most that many feet thick. The rule
``no_phasing`` takes phasing away. Movement asks ``grid`` for the map as its mover crosses it; a move still has to end in a free space
of the real map, and ``ejected`` moves out whoever is stopped inside one.

on_event: ``emerged`` (out of matter or a creature's space), ``ejected`` (it could not go on and was moved out).
"""
from __future__ import annotations

from typing import Any

from .gate2_grid import SquareGrid
from .read_queries import memo, shared_query
from .roof_geometry import RoofGeometry
from .space import point

LOCK = "phase:lock"


class PhaseGrid(SquareGrid):
    """The battle map without the solids one creature passes; ``shut`` tells which cells still stop it."""

    def __init__(self, original: SquareGrid, shut: Any) -> None:
        self.__dict__.update(original.__dict__)
        self.original, self.shut, self.roof_geometry = original, shut, RoofGeometry()

    def terrain_at(self, cell: Any, kind: str) -> bool:
        return self.original.terrain_at(cell, kind) and (kind != "BLOCKED" or self.shut(point(cell)))


def _rule(mover: Any) -> Any:
    rows = [one.data["rule"] for one in mover.conditions.values() if one.data.get("rule")]
    for row in rows:
        if isinstance(row.get("phases"), dict):
            return row["phases"]
    found = [row["phases"] for row in rows if row.get("phases")]
    return None if not found or any(row.get("no_phasing") for row in rows) else "contest" if "contest" in found else True if True in found else max(found)


def _locked(mover: Any) -> bool:
    from .granted_movement import CONDITION
    from .typed_executor import teleport_blocked

    return teleport_blocked(mover) or any(one.condition_id == CONDITION for one in mover.conditions.values())


def _walls(engine, cell):
    from .zones import typed_zones
    def index():
        walls = {}
        for zone in typed_zones(engine):
            if (zone.trigger_profile.get("wall") or {}).get("blocks_movement"):
                for p in zone.affected_cells:
                    walls.setdefault((p.x, p.y), []).append(zone)
        return walls
    return shared_query(engine, ("phase_walls",), index).get(cell[:2], ())


def _holders(engine: Any, mover: Any, cell: Any, rule: Any) -> list[tuple[str, Any]]:
    """What would still stop this creature in a cell: (turn-flag key, the barrier's area or None for the map's own)."""
    from .source_authority import effective_level
    from .terrain_materials import at

    found = [("phase:map", None)] if any(row["sealed"] and row["terrain_type"] == "BLOCKED" for row in at(engine.grid, cell)) else []
    for zone in _walls(engine, cell):
        wall = zone.trigger_profile["wall"]
        thing = engine.state.objects.get(zone.trigger_profile.get("object") or "")
        sealed = wall.get("sealed") or zone.trigger_profile.get("sealed")
        if sealed and rule == "contest" and zone.trigger_profile["numbers"].get("cl", 0) <= effective_level(engine, mover):
            sealed = False
        if sealed or thing is not None and thing.component.get("artifact"):
            found.append((f"phase:{zone.zone_id}", zone))
    return found


def _thicker(grid: Any, cell: Any, feet: int) -> bool:
    """Whether the solid around this cell is thicker than that in every direction."""
    most = feet // grid.square_size_ft

    def run(dx: int, dy: int) -> int:
        length = 1
        for way in (1, -1):
            x, y = cell[0] + way * dx, cell[1] + way * dy
            while length <= most and grid.in_bounds((x, y)) and grid.terrain_at((x, y, *cell[2:]), "BLOCKED"):
                length, x, y = length + 1, x + way * dx, y + way * dy
        return length
    return min(run(1, 0), run(0, 1)) > most


def obstacle(engine, cell, rule):
    """Identify the object, map material or spell actually blocking this square."""
    from .object_geometry import target_cells
    from .object_interaction import seals
    from .terrain_materials import at

    for zone in _walls(engine, cell):
        wall = zone.trigger_profile["wall"]
        if zone.owner_id != "map":
            return zone if rule.get("barrier") and wall.get("thick_ft", 5) <= rule["max_ft"] else None
        if zone.trigger_profile.get("object"):
            break
        return rule.get("mundane") or not rule.get("kinds") and wall.get("material") in rule.get("materials", []) and wall.get("thick_ft", 5) <= rule.get("max_ft", 5)
    if rule.get("barrier"):
        return None
    objects = shared_query(engine, ("phase_objects",), lambda: {
        (p.x, p.y): obj for obj in reversed(engine.state.objects.values()) if not obj.destroyed for p in target_cells(engine, obj)})
    if obj := objects.get(cell[:2]):
        return (not obj.component.get("magical") and not seals(engine, obj)
                and (not rule.get("kinds") or obj.object_kind in rule["kinds"])
                and (rule.get("mundane") or obj.component.get("material") in rule["materials"]))
    if rule.get("kinds"):
        return None
    rows = [r for r in at(engine.grid, cell) if r["terrain_type"] == "BLOCKED"]
    return rule.get("mundane") or bool(rows) and all(r["material"] in rule["materials"] and not r["sealed"] for r in rows)


def permitted(engine, mover, cell, rule):
    from .source_authority import effective_level
    thing = obstacle(engine, cell, rule)
    if rule.get("barrier"):
        return thing and (thing.zone_id == rule["follow"] if "follow" in rule else
                          thing.trigger_profile["numbers"]["cl"] <= effective_level(engine, mover))
    return thing


def grid(engine: Any, mover: Any) -> SquareGrid:
    """The map as this creature may cross it. What it can still try to pass stays open until it has failed."""
    from .creature_passage import own_grid

    rule = _rule(mover)
    if not rule or (_locked(mover) and (rule != "contest" or mover.turn_flags.get(LOCK) is False)):
        return own_grid(engine, mover)

    def build() -> SquareGrid:
        known: dict[Any, bool] = {}

        def shut(cell: Any) -> bool:
            if cell not in known:
                if isinstance(rule, dict):
                    known[cell] = not permitted(engine, mover, cell, rule)
                    return known[cell]
                known[cell] = any(rule != "contest" or mover.turn_flags.get(key) is False for key, _ in _holders(engine, mover, cell, rule)) \
                    or type(rule) is int and _thicker(engine.grid, cell, rule)
            return known[cell]
        return PhaseGrid(own_grid(engine, mover), shut)
    return memo(engine, ("phase_grid", mover.entity_id, id(mover)), build)


def passes(engine: Any, mover: Any) -> bool:
    """Whether it can now cross solid matter it may not stop in."""
    return isinstance(grid(engine, mover), PhaseGrid)


def solid(engine: Any, mover: Any, position: Any = None) -> bool:
    """Whether a phasing creature is, or would be, inside solid matter."""
    return any(engine.grid.terrain_at(cell, "BLOCKED") for cell in engine._actor_volume(mover, position or mover.position))


def solids(engine: Any, mover: Any) -> set[tuple[int, int]]:
    """The ground squares it can cross and not stop in."""
    return set(engine.grid.blocked) if passes(engine, mover) else set()


def attempt(engine: Any, mover: Any, position: Any) -> dict[str, Any] | None:
    """The opposed Cultivation Check of a step into something that would hold it."""
    from .source_expressions import cultivation_check_detail, numbers_of

    rule = _rule(mover)
    if isinstance(rule, dict) and rule.get("barrier") and "follow" not in rule and solid(engine, mover, position):
        from .typed_executor import run_effects
        from .typed_reactions import generic_reaction_context
        zone = obstacle(engine, point(position), rule)
        dc = rule["dc"] + zone.trigger_profile["numbers"]["cl"] // 2
        held = next(c for c in mover.conditions.values() if c.data.get("rule", {}).get("phases") is rule)
        if not cultivation_check_detail(engine, mover, held.data["numbers"], dc, held.source_definition_id, foe=zone)[1]:
            ctx = generic_reaction_context(engine, mover, mover, {"feature_id": held.source_definition_id, "numbers": held.data["numbers"]})
            run_effects(ctx, rule["on_fail"])
            return {"stop": True, "source_id": ctx.source, "label": f"{mover.display_name} stops at the barrier."}
    if rule != "contest" or not solid(engine, mover, position):
        return None
    held = [row for cell in engine._actor_volume(mover, position) for row in _holders(engine, mover, point(cell), "contest")]
    if _locked(mover):
        held.append((LOCK, None))
    for key, zone in held:
        if key not in mover.turn_flags:
            against = engine.state.actors.get(zone.owner_id) if zone is not None else None
            source = zone.source_definition_id if zone is not None else "system:combat.move"
            dc = 15  # the Bible's Difficulty Class where nobody opposes
            if against is not None:
                dc = cultivation_check_detail(engine, against, zone.trigger_profile["numbers"], 0, source)[0].total + 1
            mover.turn_flags[key] = cultivation_check_detail(engine, mover, numbers_of(engine, mover), dc, source, foe=zone)[1]
        if not mover.turn_flags[key]:
            return {"stop": True, "source_id": "system:combat.move", "label": f"{mover.display_name} cannot pass this barrier this turn."}
    return None


def stepped(engine: Any, mover: Any, previous: Any) -> None:
    """``emerged``: the step just taken left matter or a creature's space for open ground."""
    from .typed_reactions import on_creature_event

    def inside(position: Any) -> bool:
        return solid(engine, mover, position) or bool(set(engine._actor_volume(mover, position)) & engine._occupied_volumes_except(mover.entity_id))
    if _rule(mover) and inside(previous) and not inside(mover.position):
        on_creature_event(engine, mover, "emerged", source_id="system:combat.move")


def ejected(engine: Any, mover: Any) -> bool:
    """A phasing creature that can go no further inside matter or a creature goes to the nearest free space."""
    from .movement_paths import to_nearest_space
    from .movement_speeds import can_move
    from .typed_reactions import on_event

    if not _rule(mover) or (mover.movement_remaining_ft and can_move(engine, mover)):
        return False
    to_nearest_space(engine, mover, "system:combat.move", by=mover)
    on_event(engine, {"kind": "ejected", "actor": mover, "subject": mover, "source_id": "system:combat.move"})
    return True


def return_through(ctx, row, outward):
    """Only open stops beyond solid matter on the route actually walked can be retraced."""
    from .movement_paths import resolve
    from .granted_movement import path_cost
    from .terrain_materials import placement_legal
    from .save_context import pick
    from .typed_executor import active

    engine, actor = ctx.engine, ctx.actor
    if actor.turn_flags.get("retraced") or not active(engine, actor, row["while_state"]):
        return
    feet = row["return_through_ft"]
    path = outward[::-1][:1 + feet // engine.grid.square_size_ft]
    labels, crossed = {}, False
    for i, cell in enumerate(path[1:], 1):
        if solid(engine, actor, cell):
            crossed = True
        elif crossed and placement_legal(engine, actor, cell) and path_cost(engine, actor, path[:i+1]) <= feet:
            labels[str(i)] = f"Return to {cell.x},{cell.y}"
    if not labels:
        return
    choice = pick(engine, actor, "return_through", ctx.action.display_name, list(labels), labels=labels,
                  subject=actor, prompt="Retrace your steps through the obstacle and return to your body?")
    if choice:
        stop = int(choice[0])
        actor.turn_flags["retraced"] = True
        resolve(engine, actor, path[:stop+1], ctx.source, kind="granted", feet=feet, intent=ctx.intent, provokes=False)
        ctx.damage_cache["retraced"] = actor.position == path[stop]


def follow(ctx, near, cell, effects):
    """A follower starts near the entry and can only use the barrier just crossed."""
    from dataclasses import replace
    from copy import deepcopy
    from .reaction_moment import offer
    from .save_context import pick
    from .typed_executor import run_effects
    from .typed_reactions import can_react

    actor, engine = ctx.actor, ctx.engine
    friends = {a.entity_id: a for a in engine.state.actors.values() if a is not actor and a.team_id == actor.team_id
               and a.active and can_react(engine, a) and engine._distance_actor_to_cell(a, near) <= 5
               and (a.position.x-cell.x)*(near.x-cell.x) + (a.position.y-cell.y)*(near.y-cell.y) > 0}
    if friends and (choice := pick(engine, actor, "follow", ctx.action.display_name, list(friends), subject=actor,
                                   labels={key: a.display_name for key, a in friends.items()})):
        ally = friends[choice[0]]
        rows = deepcopy(effects)
        for effect in rows:
            if rule := effect.get("rule", {}).get("phases"):
                rule["follow"] = obstacle(engine, point(cell), rule).zone_id
        if offer(ctx, ally, "ASKED_TO_FOLLOW", does=f"Follow {actor.display_name} through the barrier."):
            from .reaction_spent import take
            take(engine, ally, ctx.source)
            run_effects(replace(ctx, actor=ally, target=ally, targets=[ally]), rows)
