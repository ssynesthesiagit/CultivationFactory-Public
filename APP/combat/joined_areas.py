"""Areas that work together: lines between a maker's areas, the ground they close in, and the facets each one carries.

  zone field "joins": {"feet": 30}   two of the owner's areas of one name this close, with a clear way between them, are
                                     joined by a line. "enclosed <area>" (event_filters) is a creature the lines close in;
                                     the event "line_crossed" is a creature stepping over one ("line": one of its ends is
                                     an area of this name).
  zone field "parts": 3              the area is divided into three by three parts; a creature stepping from one part into another
                                     is a "line_crossed" too ("line": a name of the area).
  zone field "line": true            the area is itself such a line: a creature stepping onto it crosses it.
  A mark named in rules/typed_conditions.json "mark_lines" is a line from its maker to its bearer: "line_crossed" for anyone else.
  zone field "closed_in": "<area>"   this area is the ground those lines close in: it changes with them and ends when they are broken.
  zone field "along": "<area>"       this area is the squares those lines run over, likewise. "along_ft": 120 joins all
                                     the maker's areas of that name this close, whatever they are. Stepping over a line is entering it; the
                                     effect "move_typed_area" with "sweeps": "<this area>" takes its lines over whoever is in the way.
  zone field "around": {"mark": "<mark>", "feet": 10}   this area is the ground this near to everyone standing who bears the
                                     owner's mark: it goes where they go and ends with the last of them.
  zone field "facets": {"name": "Shape", "count": 1, "of": [{"label", "inside", "triggers", "difficult", "visual"}, ...]}
                                     what its maker chooses for this one area; a chosen label is also one of the area's
                                     names. The effect "change_facets" {"area", "count": 1 | "all"} chooses again. With
                                     "of_areas": "<area>" instead of "of", the choices are what the maker's areas of that name
                                     do for their own side.
"""
from __future__ import annotations

import copy
import itertools
import math
from typing import Any

from .relation_models import opposed

QUESTION = "area_facets:"


def lines(engine: Any, owner: Any, name: str, feet: int | None = None) -> list[tuple[Any, Any]]:
    """Each pair of the owner's areas of this name that a line joins: those that say so, or all of them this close."""
    from . import zones
    from .effect_cover import rays

    ends = [zone for zone in zones.owned(engine, owner, name) if (feet or zone.trigger_profile.get("joins")) and zone.affected_cells]
    return [(one, two) for number, one in enumerate(ends) for two in ends[number + 1:]
            if engine.grid.distance_ft(one.center, two.center) <= (feet or one.trigger_profile["joins"]["feet"])
            and next(rays(engine, (one.center,), (two.center,), purpose="effect"), None) is not None]


def _joined(engine: Any, owner: Any, name: str) -> dict[str, list[Any]]:
    joined: dict[str, list[Any]] = {}
    for one, two in lines(engine, owner, name):
        joined.setdefault(one.zone_id, []).append(two)
        joined.setdefault(two.zone_id, []).append(one)
    return joined


def enclosed(engine: Any, owner: Any, who: Any, name: str) -> bool:
    """Whether the lines close around the creature."""
    return _closes(_joined(engine, owner, name), who.position)


def ground_within(engine: Any, owner: Any, name: str) -> list[Any]:
    """Every square the lines close in."""
    from .gate2_runtime_models import Position

    joined = _joined(engine, owner, name)
    ends = [zone.center for row in joined.values() for zone in row]
    return [cell for x in range(min((e.x for e in ends), default=0), max((e.x for e in ends), default=-1) + 1)
            for y in range(min(e.y for e in ends), max(e.y for e in ends) + 1) if _closes(joined, cell := Position(x=x, y=y, z=ends[0].z))]


def line_ground(engine: Any, owner: Any, name: str, feet: int | None = None) -> list[Any]:
    """Every square the lines run over."""
    from .gate2_runtime_models import Position

    return [Position(x=x, y=y, z=z) for x, y, z in dict.fromkeys(
        (x, y, one.center.z) for one, two in lines(engine, owner, name, feet) for x, y in engine.grid.ray_cells(one.center, two.center))]


def stepped_over(engine: Any, zone: Any, start: Any, end: Any) -> bool:
    """Whether this step goes over one of the lines an "along" area runs on."""
    return bool(along := zone.trigger_profile.get("along")) and any(
        _crosses(one.center, two.center, start, end) for one, two in lines(engine, engine.state.actors[zone.owner_id], along, zone.trigger_profile.get("along_ft")))


def _clear(engine: Any, one: Any, two: Any) -> bool:
    from .effect_cover import rays

    return next(rays(engine, (one,), (two,), purpose="effect"), None) is not None


def _bodies(engine: Any, creatures: Any) -> dict[str, set[Any]]:
    return {who.entity_id: set(engine._actor_cells(who)) for who in creatures}


def best_ends(engine: Any, owner: Any, name: str, feet: int, cells: list[Any], foes: list[Any], count: int) -> tuple[list[Any], set[str]]:
    """Where up to ``count`` new areas go so that the lines between them, and to those that stand, run over the most of these foes; and
    whom all the lines then run over."""
    from . import zones

    bodies, grid = _bodies(engine, foes), engine.grid
    near = [cell for cell in cells if any(grid.distance_between_cell_sets_ft({(cell.x, cell.y)}, body) == 5 for body in bodies.values())]
    ground = {(cell.x, cell.y) for cell in line_ground(engine, owner, name, feet)}
    ends, under = [zone.center for zone in zones.owned(engine, owner, name)], {key for key, body in bodies.items() if ground & body}
    placed: list[Any] = []
    while len(placed) < count:
        ways = [(end, cell) for end in ends + placed for cell in cells]
        if count - len(placed) > 1:
            ways += itertools.combinations(near, 2)
        reached = [(way, {key for key, body in bodies.items() if key not in under and not body.isdisjoint(grid.ray_cells(*way))})
                   for way in ways if grid.distance_ft(*way) <= feet]
        way, caught = next((row for row in sorted(reached, key=lambda row: -len(row[1])) if not row[1] or _clear(engine, *row[0])), (None, None))
        if not caught:
            break
        under |= caught
        placed += [cell for cell in way if cell not in ends + placed]
    return placed, under


def swept(engine: Any, owner: Any, row: dict[str, Any], zone: Any, cell: Any, creatures: Any) -> list[str]:
    """Whom of these the lines of one area run over on its way to this square."""
    from . import zones

    lit = next(iter(zones.owned(engine, owner, row["sweeps"])), None)
    way = [cell.model_copy(update={"x": x, "y": y}) for x, y in engine.grid.ray_cells(zone.center, cell)[1:]]
    found: dict[str, None] = {}
    for end in [other.center for other in zones.owned(engine, owner, row["area"]) if other is not zone]:
        if lit and engine.grid.distance_ft(cell, end) <= lit.trigger_profile["along_ft"]:
            ground = {square for at in way for square in engine.grid.ray_cells(at, end)}
            under = [key for key, body in _bodies(engine, creatures).items() if ground & body]
            if under and _clear(engine, cell, end):
                found.update(dict.fromkeys(under))
    return list(found)


def best_sweep(engine: Any, owner: Any, row: dict[str, Any], foes: list[Any]) -> tuple[Any, Any, list[str]]:
    """Which of the owner's areas to move, and where, so that its lines go over the most of these foes: the area, the square, and whom."""
    from . import zones
    from .gate2_engine import area_destinations

    return max(((zone, cell, swept(engine, owner, row, zone, cell, foes)) for zone in zones.owned(engine, owner, row["area"])
                for cell in area_destinations(engine, zone, row["distance_ft"])[0]), key=lambda found: len(found[2]))


def ground_around(engine: Any, owner: Any, mark: str, feet: int) -> list[Any]:
    """Every square this near to a standing creature that bears the owner's mark."""
    from .gate2_runtime_models import Position
    from .typed_executor import bears_mark

    steps = feet // engine.grid.square_size_ft
    return [Position(x=x, y=y, z=z) for x, y, z in dict.fromkeys(
        (x, y, who.position.z) for who in engine.state.actors.values() if who.active and bears_mark(who, owner.entity_id, mark)
        for x in range(max(0, who.position.x - steps), min(engine.grid.width, who.position.x + steps + 1))
        for y in range(max(0, who.position.y - steps), min(engine.grid.height, who.position.y + steps + 1)))]


def followed(engine: Any, owner_id: str, spec: dict[str, Any]) -> list[Any] | None:
    """The ground an area that follows lines or creatures covers now; None for any other area (a map's own areas have no actor)."""
    if spec.get("around"):
        return ground_around(engine, engine.state.actors[owner_id], spec["around"]["mark"], spec["around"]["feet"])
    if spec.get("closed_in"):
        return ground_within(engine, engine.state.actors[owner_id], spec["closed_in"])
    return line_ground(engine, engine.state.actors[owner_id], spec["along"], spec.get("along_ft")) if spec.get("along") else None


def redraw(engine: Any) -> None:
    """An area that follows lines or creatures ("closed_in", "along", "around") changes with them and ends when nothing of them is left;
    one its maker concentrates on waits for them to come back."""
    from . import zones

    for zone in list(zones.typed_zones(engine)):
        cells = followed(engine, zone.owner_id, zone.trigger_profile) if zone.active else None
        if cells is not None:
            if not cells and not zone.concentration_link:
                zones.remove(engine, zone, "BROKEN")
            elif {(c.x, c.y) for c in cells} != {(c.x, c.y) for c in zone.affected_cells}:
                zone.affected_cells = cells
                engine._append_event("ZONE_CREATED", zone.source_definition_id, actor_id=zone.owner_id, payload={"zone": zone.model_dump(mode="json")})


def _closes(joined: dict[str, list[Any]], at: Any) -> bool:
    """Walking round some ring of the lines turns once around the place."""
    angle = {zone.zone_id: math.atan2(zone.center.y - at.y, zone.center.x - at.x) for ends in joined.values() for zone in ends}
    turned: dict[str, float] = {}
    for start in joined:
        if start in turned:
            continue
        turned[start] = 0.0
        waiting = [start]
        while waiting:
            here = waiting.pop()
            for other in joined[here]:
                step = (angle[other.zone_id] - angle[here] + math.pi) % math.tau - math.pi
                if other.zone_id not in turned:
                    turned[other.zone_id] = turned[here] + step
                    waiting.append(other.zone_id)
                elif abs(turned[here] + step - turned[other.zone_id]) > 1:
                    return True
    return False


def part_at(zone: Any, at: Any) -> tuple[int, int] | None:
    """Which part of a divided area a square is in: the column and the row."""
    if not any((cell.x, cell.y) == (at.x, at.y) for cell in zone.affected_cells):
        return None
    return tuple(_band(zone, axis, getattr(at, axis)) for axis in "xy")


def _band(zone: Any, axis: str, value: int) -> int:
    every, parts = [getattr(cell, axis) for cell in zone.affected_cells], zone.trigger_profile["parts"]
    return (value - min(every)) * parts // (max(every) - min(every) + 1)


def part_centres(zone: Any) -> list[Any]:
    """The middle square of each part of a divided area."""
    squares: dict[Any, list[Any]] = {}
    for cell in zone.affected_cells:
        squares.setdefault(tuple(_band(zone, axis, getattr(cell, axis)) for axis in "xy"), []).append(cell)
    return [sorted(cells, key=lambda cell: (cell.x, cell.y))[len(cells) // 2] for _, cells in sorted(squares.items())]


def stepped(engine: Any, mover: Any, start: Any, end: Any) -> None:
    """One step of a creature: it crosses a line when it comes onto it, or over it from one side to the other."""
    from .typed_reactions import on_creature_event
    from .zones import ground_names, typed_zones

    def crossed_line(owner_id: str, names: list[str]) -> None:
        on_creature_event(engine, mover, "line_crossed", line_owner=owner_id, line=names)

    for zone in [zone for zone in typed_zones(engine) if zone.trigger_profile.get("parts")]:
        was, now = part_at(zone, start), part_at(zone, end)
        if was and now and was != now:
            crossed_line(zone.owner_id, sorted(ground_names(zone)))
    for zone in [zone for zone in typed_zones(engine) if zone.trigger_profile.get("line")]:
        if [(cell.x, cell.y) in {(on.x, on.y) for on in zone.affected_cells} for cell in (start, end)] == [False, True]:
            crossed_line(zone.owner_id, sorted(ground_names(zone)))
    owners = {zone.owner_id: zone.trigger_profile["name"] for zone in typed_zones(engine) if zone.trigger_profile.get("joins")}
    for owner_id, name in owners.items():
        owner = engine.state.actors[owner_id]
        crossed = [pair for pair in lines(engine, owner, name) if _crosses(pair[0].center, pair[1].center, start, end)]
        if crossed:
            crossed_line(owner_id, sorted(set().union(*(ground_names(zone) for pair in crossed for zone in pair))))


def stepped_over_marks(engine: Any, mover: Any, start: Any, end: Any) -> None:
    """One step of a creature over the line between a maker and a bearer of a "mark_lines" mark, or between two of a team
    within reach of whoever answers the line "two allies" (``within_ft``, ``wider``)."""
    from .event_filters import widest
    from .typed_executor import mark_condition_id, rules
    from .typed_reactions import _rows, on_creature_event, on_event

    for owner in [who for who in engine.state.actors.values() if who.active and opposed(who, mover)]:
        for row in [row for row in _rows(engine, owner.entity_id, "on_event") if row.get("line") == "two allies"]:
            feet = widest(engine, owner, row, "within_ft")
            line = [who.position for who in engine.state.actors.values() if who.active and who.team_id == owner.team_id
                    and engine._distance_actor_to_actor(owner, who) <= feet]
            if any(_crosses(a, b, start, end) for a, b in itertools.combinations(line, 2)):
                on_event(engine, {"kind": "line_crossed", "actor": mover, "subject": mover, "line_owner": owner.entity_id, "line": ["two allies"]})

    for name in rules()["mark_lines"]:
        prefix = mark_condition_id(name, "")
        for maker_id, bearer in [(mark.condition_id[len(prefix):], bearer) for bearer in engine.state.actors.values()
                                 for mark in bearer.conditions.values() if mark.condition_id.startswith(prefix)]:
            if mover.entity_id not in (maker_id, bearer.entity_id) and _crosses(engine.state.actors[maker_id].position, bearer.position, start, end):
                on_creature_event(engine, mover, "line_crossed", line_owner=maker_id, line=[name], line_bearer=bearer)


def _side(a: Any, b: Any, p: Any) -> int:
    turn = (b.x - a.x) * (p.y - a.y) - (b.y - a.y) * (p.x - a.x)
    return (turn > 0) - (turn < 0)


def _crosses(a: Any, b: Any, start: Any, end: Any) -> bool:
    was, now = _side(a, b, start), _side(a, b, end)
    return was != 0 and was != now and _side(start, end, a) * _side(start, end, b) <= 0


def _choose(ctx: Any, facets: dict[str, Any], subject: str, key: str) -> list[str]:
    from .save_context import pick

    labels, count = [row["label"] for row in facets["of"]], facets.get("count", 1)
    return pick(ctx.engine, ctx.actor, QUESTION + key, subject, labels, subject=ctx.actor, preferred=(facets.get("picked") or labels)[:count],
                maximum=count, minimum=count, optional=False, choose=f"Choose {count}: {facets['name']}.")


def _dress(profile: dict[str, Any], facets: dict[str, Any], picked: list[str]) -> None:
    rows = [row for row in facets["of"] if row["label"] in picked]
    profile["facets"] = {**facets, "picked": picked}
    for part in ("inside", "triggers"):
        profile[part] = copy.deepcopy([*facets["base"][part], *(rule for row in rows for rule in row.get(part) or ())])
    for part in ("difficult", "visual"):
        profile[part] = next((copy.deepcopy(row[part]) for row in rows if row.get(part)), facets["base"][part])


def dress(ctx: Any, zone: Any, spec: dict[str, Any]) -> None:
    """A new area's facets are chosen as it is made."""
    profile = zone.trigger_profile
    facets = {**copy.deepcopy(spec["facets"]), "base": {part: profile.get(part) for part in ("inside", "triggers", "difficult", "visual")}}
    if facets.get("of_areas"):
        facets["of"] = _borrowed(ctx.engine, ctx.actor, facets["of_areas"])
    _dress(profile, facets, _choose(ctx, facets, f"{profile['name']} at {zone.center.x},{zone.center.y}", "new"))


def _borrowed(engine: Any, owner: Any, name: str) -> list[dict[str, Any]]:
    """What the owner's areas of this name do for their side, each as a choice. A borrowed rule keeps whose it is ("of"),
    so a creature also standing in that area has it once."""
    from . import concentration, zones

    return [{"label": zone.trigger_profile["name"],
             **{part: [{**row, "of": concentration.technique_of(engine, zone.source_definition_id)}
                       for row in zone.trigger_profile.get(part) or [] if row.get("who") == "ally"] for part in ("inside", "triggers")}}
            for zone in zones.owned(engine, owner, name)]


def inside_ring(ring, at):
    """Strictly inside the closed circuit, not on one of its edges."""
    edges = list(zip(ring, ring[1:] + ring[:1]))
    return all(_side(a.center, b.center, at) or not (min(a.center.x, b.center.x) <= at.x <= max(a.center.x, b.center.x)
               and min(a.center.y, b.center.y) <= at.y <= max(a.center.y, b.center.y)) for a, b in edges) and _closes({a.zone_id: [b] for a, b in edges}, at)


def change_facets(ctx: Any, row: dict[str, Any]) -> None:
    from . import zones
    from .effect_kinds import republish
    from .save_context import pick

    engine, actor = ctx.engine, ctx.actor
    mine = {zone.zone_id: zone for zone in zones.owned(engine, actor, row["area"]) if zone.trigger_profile.get("facets")}
    if eyes := row.get("eyes"):
        from itertools import combinations
        linked = _joined(engine, actor, row["area"])
        pairs = {}
        for a, b in combinations(zones.owned(engine, actor, eyes), 2):
            others = [z for z in mine.values() if z not in (a, b)]
            for n in range(len(others), 2, -1):
                for subset in combinations(others, n):
                    ring = sorted(subset, key=lambda z: math.atan2(z.center.y-a.center.y, z.center.x-a.center.x))
                    if all(y in linked.get(x.zone_id, ()) for x, y in zip(ring, ring[1:]+ring[:1])) and all(inside_ring(ring, z.center) for z in (a,b)):
                        pairs[f"{a.center.x},{a.center.y} and {b.center.x},{b.center.y}"] = (a, b, ring)
                        break
                else:
                    continue
                break
        chosen = pick(engine, actor, "eyes", ctx.action.display_name, list(pairs), subject=actor) if pairs else []
        if chosen:
            a, b, ring = pairs[chosen[0]]
            for z in mine.values():
                zones.reshape(engine, z, profile={"eye": [p.zone_id for p in ring] if z in (a,b) else None,
                    "replacements": [a.zone_id,b.zone_id] if z in ring else None})
        return
    labels = {key: f"{zone.trigger_profile['name']} at {zone.center.x},{zone.center.y} ({', '.join(zone.trigger_profile['facets']['picked'])})"
              for key, zone in mine.items()}
    most = len(mine) if row.get("count") == "all" else 1
    chosen = pick(engine, actor, QUESTION + "which", ctx.action.display_name, list(mine), subject=actor, labels=labels, maximum=most) if mine else []
    for key in chosen:
        zone = mine[key]
        _dress(zone.trigger_profile, zone.trigger_profile["facets"], _choose(ctx, zone.trigger_profile["facets"], labels[key], key))
        republish(engine, zone, ctx.source)
