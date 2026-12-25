"""Authored materials and opt-in material traversal, shared by maps and movement.

Materials describe matter, never sight, breath or a permission by themselves.
Unknown/unlabelled obstacles and sealed regions remain obstacles. A capability
publishes {mode, materials, difficult_materials}; search and execution use the
same volume/edge law. All queries are pure and use observed occupancy in menus.
Supported connections outside the granted medium, at any altitude, obey ordinary
walking costs, including posture; flight.step_cost applies that law to preview
and execution.
"""
from __future__ import annotations

import copy
import heapq
from itertools import combinations, product
from typing import Any

from .gate2_runtime_models import Position
from .movement_history import willing_feet
from .space import point

# One mapping for existing editor ground kinds. Decorative artwork is not a
# material claim. Painted floors are surfaces, not solid walls above the floor.
EDITOR_MATERIALS = {
    'grass': 'soil', 'forest_loam': 'soil', 'packed_dirt': 'soil',
    'sand': 'sand', 'dunes': 'sand', 'snow': 'snow', 'snowfield': 'snow',
    'wood': 'wood', 'flagstone': 'stone', 'tiles': 'stone', 'cave': 'stone',
    'temple_court': 'stone', 'swamp_mud': 'loose earth',
}


def material_tag(value):
    """Canonical map-data spelling; absent material stays absent."""
    return str(value or '').strip().lower().replace('_', ' ').replace('-', ' ')


def at(grid, cell):
    """Public query: all material records intersecting one integer 3-D cell.

    Records include material, terrain_type and sealed, with authored vertical
    spans. The immutable grid index preserves overlapping independent sources.
    """
    x, y, z = point(cell)
    return tuple(row for row in grid.material_regions.get((x, y), ())
                 if z * 5 >= row['bottom'] and (row['top'] is None or z * 5 < row['top']))


def query(engine, cell):
    """Map and active zone material records; independent sources stay separate.

    Zones may author material/sealed in their profile or wall rule. Named
    terrains use terrain.json's material. Missing matter never opens a wall.
    Sight/obscurement visuals alone are not a solid traversal permission.
    """
    from .zones import typed_zones, terrain_rules
    from .read_queries import memo
    x, y, z = point(cell)
    def collect():
        records = list(at(engine.grid, cell))
        for zone in typed_zones(engine):
            if not any(c.x == x and c.y == y for c in zone.affected_cells):
                continue
            spec = zone.trigger_profile or {}
            if any(tuple(row['cell']) == (x, y) for row in spec.get('openings') or []):
                continue
            wall = spec.get('wall') or {}
            bottom, height = int(wall.get('base_altitude_ft', 0)), wall.get('height_ft')
            if not wall and z:
                continue
            if height is not None and not bottom <= z * 5 < bottom + height:
                continue
            names = spec.get('terrain') or ()
            materials = [wall.get('material') or spec.get('material')]
            materials.extend((terrain_rules().get('terrains', {}).get(name) or {}).get('material') for name in names)
            # An unlabelled wall must remain an independent blocking source.
            materials = [material_tag(tag) for tag in materials if tag] or ['']
            records.extend({'material': tag, 'terrain_type': 'BLOCKED' if wall.get('blocks_movement') else 'OPEN',
                            'sealed': bool(wall.get('sealed') or spec.get('sealed')),
                            'bottom': bottom, 'top': bottom + height if height is not None else None,
                            'magical': zone.owner_id != 'map'} for tag in materials)
        return tuple(records)
    return memo(engine, ('material_records', x, y, z), collect)


def source_in_range(engine, actor, _candidate, action):
    """Candidate rule for "0 CP from a Source, 1 CP conjured": each way of paying says which materials are the source (``of``)
    and whether it needs one in range (``there``) or is the way without; a carried one (``carried``) is always there."""
    from .read_queries import memo

    drawn = action and (action.parameters.get('typed') or {}).get('drawn_from')
    if not drawn:
        return None
    reach, here, wanted = int(action.range_ft or 5) // 5, actor.position, set(drawn['of'])

    def found():
        from .event_filters import natural_ground

        if drawn.get('ground') and natural_ground(engine, here, drawn['ground'], reach * 5):  # a floor that is the source
            return True
        return any(row['material'] in wanted
                   for x in range(max(0, here.x - reach), min(engine.grid.width, here.x + reach + 1))
                   for y in range(max(0, here.y - reach), min(engine.grid.height, here.y + reach + 1))
                   for row in query(engine, (x, y, 0)))
    there = drawn.get('carried') or memo(engine, ('source_in_range', here.x, here.y, reach, drawn.get('ground'), *sorted(wanted)), found)
    return None if bool(there) == drawn['there'] else False


def profiles(engine, actor):
    """Published material traversal capabilities.

    Every material_traversal provider was an ability add-on (STRIPALL), so a
    creature has none. flight._first_medium_steps iterates this list.
    """
    return ()


def profile(engine, actor, mode):
    return next((row for row in profiles(engine, actor) if row['mode'] == mode), None)


def passable(engine, cell, capability):
    grid = engine.grid
    records = query(engine, cell)
    if any(row['sealed'] for row in records):
        return False
    blocked = [row for row in records if row['terrain_type'] == 'BLOCKED']
    if not grid.terrain_at(cell, 'BLOCKED'):
        return True
    if not blocked or any(row['material'] not in capability['materials'] for row in blocked):
        return False
    return True


def supported(engine, actor, destination, capability=None):
    """Matter that can carry this creature in a published swimming mode.

    Used by falling and material route admission. This is support in the
    medium, not Hover, a sight grant, or a way to swim through empty air.
    """
    capabilities = (capability,) if capability is not None else ()
    return any(all(any(row['material'] in cap['materials'] for row in query(engine, cell))
                   and passable(engine, cell, cap)
                   for cell in engine._actor_volume(actor, destination)) for cap in capabilities)


def step_allowed(engine, actor, previous, destination, mode, *, observed=False, occupied=None):
    capability = profile(engine, actor, mode)
    if capability is None:
        return False
    start, end = point(previous), point(destination)
    axes = [i for i in range(3) if start[i] != end[i]]
    if not axes or any(abs(start[i] - end[i]) > 1 for i in axes):
        return False
    from .creature_passage import volume_geometry
    if occupied is None:
        occupied = volume_geometry(engine, actor, observed=observed)[0]
    footprint = engine._footprint(actor)
    if engine.grid.roof_step_blocked(previous, destination, footprint):
        return False
    for count in range(1, len(axes) + 1):
        for selected in combinations(axes, count):
            anchor = tuple(end[i] if i in selected else start[i] for i in range(3))
            position = Position(x=anchor[0], y=anchor[1], z=anchor[2])
            if anchor[2] != start[2] and not supported(engine, actor, position, capability):
                return False  # swimming grants vertical travel only inside its medium
            if anchor[2] and anchor[2] == start[2]:
                from .falling import supported as ordinary_support
                if not supported(engine, actor, position, capability) and not ordinary_support(engine, actor, position):
                    return False
            if engine.grid.roof_geometry.volume_blocked(anchor, footprint):
                return False
            for cell in engine._actor_volume(actor, Position(x=anchor[0], y=anchor[1], z=anchor[2])):
                if (not engine.grid.in_bounds(cell[:2]) or cell in occupied
                        or not passable(engine, cell, capability)):
                    return False
    return True


def placement_legal(engine, actor, destination, mode, *, observed=False):
    """End in an owned medium with the shared, scoped endpoint permissions."""
    capability = profile(engine, actor, mode)
    footprint = engine._footprint(actor)
    from .creature_passage import endpoint_volumes, own_grid
    occupied = endpoint_volumes(engine, actor, observed=observed)
    if capability is None:
        return own_grid(engine, actor).volume_legal(destination, footprint=footprint, occupied_cells=occupied)
    from .falling import supported as ordinary_support
    return ((not destination.z or supported(engine, actor, destination, capability)
             or ordinary_support(engine, actor, destination))
            and not engine.grid.roof_geometry.volume_blocked(destination, footprint)
            and all(engine.grid.in_bounds(cell[:2]) and cell not in occupied
                    and passable(engine, cell, capability)
                    for cell in engine._actor_volume(actor, destination)))


def difficult(engine, actor, previous, destination, mode):
    capability = profile(engine, actor, mode)
    if capability is None:
        return False
    from .motion import mover_exempt_cells, ignores_area_difficult, exempt_cells
    exempt = mover_exempt_cells(engine, actor)
    return any(row['material'] in capability.get('difficult_materials', ())
               and ((not ignores_area_difficult(engine, actor) and cell[:2] not in exempt_cells(engine, actor, 'magical'))
                    if row.get('magical') else (exempt is not None and cell[:2] not in exempt))
               for cell in engine._actor_volume(actor, destination)
               for row in query(engine, cell))


def step_anchors(grid, origin, *, ceiling=None):
    """Adjacent anchors for a material route before terrain and admission checks."""
    x, y, z = point(origin)
    for dx, dy, dz in product((-1, 0, 1), repeat=3):
        if ((dx or dy or dz) and z + dz >= 0 and (ceiling is None or z + dz <= ceiling)
                and grid.in_bounds((x + dx, y + dy))):
            yield Position(x=x + dx, y=y + dy, z=z + dz)


def routes(engine, actor, mode, *, grant_ft=None, path_selector=None):
    """Every reachable endpoint in a material mode, without truncating options."""
    from . import flight
    from .voluntary_movement import edge_predicate
    if profile(engine, actor, mode) is None or (mode != 'walk' and not flight.allowance(engine, actor, mode, grant_ft)):
        return {}
    budget, edge_limit = flight.route_limits(engine, actor, mode, grant_ft)
    if not budget:
        return {}
    restriction = edge_predicate(engine, actor)
    from .creature_passage import geometry
    extra_difficult = geometry(engine, actor, observed=True)[2]
    difficult_cells = engine._hostile_difficult_cells(actor) | extra_difficult
    start = point(actor.position)
    costs, paths, queue = {start: 0}, {start: (actor.position,)}, [(0, start)]
    ceiling = start[2] + budget // engine.grid.square_size_ft
    parents, predecessors = {}, {}
    while queue:
        cost, cell = heapq.heappop(queue)
        if cost != costs[cell]:
            continue
        previous = paths[cell][-1]
        for nxt in step_anchors(engine.grid, cell, ceiling=ceiling):
            if (restriction is not None and not restriction(previous, nxt)) or not flight.step_allowed(engine, actor, previous, nxt, mode=mode, observed=True):
                continue
            price = cost + flight.step_cost(engine, actor, previous, nxt, mode,
                                            difficult_cells)
            if price > (edge_limit(previous, nxt) if edge_limit else budget):
                continue
            key = point(nxt)
            if price == costs.get(key):
                predecessors[key].add(cell)
                continue
            if price >= costs.get(key, budget + 1):
                continue
            costs[key], paths[key] = price, (*paths[cell], nxt)
            parents[key], predecessors[key] = cell, {cell}
            heapq.heappush(queue, (price, key))
    if path_selector:
        from types import MappingProxyType
        selected = path_selector(start, MappingProxyType({cell: frozenset(rows) for cell, rows in predecessors.items()}),
                                 MappingProxyType(costs), MappingProxyType(parents))
        for cell, chosen in selected.items():
            if chosen[0] != start or chosen[-1] != cell or any(a not in predecessors.get(b, ()) for a, b in zip(chosen, chosen[1:])):
                raise ValueError('Material route selection must use an equal-cost native path')
            paths[cell] = tuple(Position(x=x, y=y, z=z) for x, y, z in chosen)
    from .creature_passage import endpoint_volumes
    occupied = endpoint_volumes(engine, actor, observed=True)
    return {path[-1]: (path, costs[cell], mode) for cell, path in paths.items()
            if cell != start and not set(engine._actor_volume(actor, path[-1])) & occupied}


# ---- folded from combat/ext/docket_terrain.py (ENGINFINAL2) ----
AURA_ACTIVE = "condition:typed.aura_active"   # data: feature_id, until_round -- an aura switched on by using its ability


# ------------------------------------------------------------------------------------------------ ground from a blow
def terrain_patch(ctx: Any, eff: dict[str, Any]) -> None:
    from . import zones
    from .gate2_runtime_models import Position
    from .terrain_patches import create_patch

    engine, target = ctx.engine, ctx.actor if eff.get("applies_to") == "self" else ctx.target
    if eff.get("applies_to") == "attacker":  # in an answer: whoever set it off
        target = engine.state.actors.get(ctx.typed.get("triggering_source_id") or "", target)
    if target is None:
        return
    if eff.get("only") == "target":  # hard ground for this creature alone ("closed": it cannot walk in at all)
        eff = {**eff, "only": [target.entity_id]}
    center = Position.model_validate(eff["center"]) if eff.get("center") else target.position
    if eff.get("two_if_large") and not eff.get("center") and engine._footprint(target).width_cells > 1:
        for cell in engine._actor_cells(target)[:2]:
            terrain_patch(ctx, {**eff, "center": {"x": cell[0], "y": cell[1], "z": center.z}, "square": True})
        return
    if eff.get("within_ft") or eff.get("inside"):
        center = free_square(ctx, eff, center)
        if center is None:
            return
    radius = int(eff.get("radius_ft") or 0)
    if eff.get("of_wall"):  # that many feet of the wall fall open, and the rubble lies ``radius_ft`` around
        solid = sorted(engine.grid.blocked, key=lambda cell: (max(abs(cell[0] - center.x), abs(cell[1] - center.y)), cell))
        gap = solid[:eff["of_wall"] // engine.grid.square_size_ft]
        if eff.get("through"):  # a tunnel: straight on from that square, away from its user
            dx, dy = center.x - ctx.actor.position.x, center.y - ctx.actor.position.y
            step = ((dx > 0) - (dx < 0), 0) if abs(dx) >= abs(dy) else (0, (dy > 0) - (dy < 0))
            gap = [cell for n in range(len(gap)) if (cell := (center.x + n * step[0], center.y + n * step[1])) in engine.grid.blocked]
        around = {(cell.x, cell.y) for x, y in gap for cell in engine.grid.cells_in_radius(Position(x=x, y=y), radius // engine.grid.square_size_ft)}
        cells = tuple(Position(x=x, y=y) for x, y in sorted({*gap, *(around - engine.grid.blocked)}))
        eff = {**eff, "opens_walls": [list(cell) for cell in gap]}
    elif radius:
        cells = zones._cells(engine, center, {"shape": "sphere", "size_ft": radius})
    else:
        cells = (center,) if eff.get("square") or center is not target.position else tuple(engine.grid.footprint_cells(center, engine._footprint(target.entity_id)))
        cells = tuple(Position(x=cell[0], y=cell[1]) if isinstance(cell, tuple) else cell for cell in cells)
    if eff.get("at_once"):  # how many of these its owner may have: the oldest goes
        most = ctx.numbers["pb"] if eff["at_once"] == "pb" else eff["at_once"]
        mine = sorted(zones.owned(engine, ctx.actor, str(eff["name"]).lower()), key=lambda zone: int(zone.zone_id.rsplit(":", 1)[1]))
        for old in mine[:max(0, len(mine) + 1 - most)]:
            zones.remove(engine, old, "REPLACED")
    create_patch(engine, owner_id=ctx.actor.entity_id, source=ctx.source, center=center,
                 radius_ft=radius, cells=cells, effect=eff, numbers=ctx.numbers)


def free_square(ctx: Any, eff: dict[str, Any], near: Any) -> Any:
    """The empty square the owner picks for a patch: ``within_ft`` of the creature it is about, or ``inside`` one of the owner's
    areas. ``of_wall``: a square of the map's own walls instead; ``beside_user``: it also lies next to the owner."""
    from . import zones
    from .gate2_engine import MOVE_QUESTION, _legal_center
    from .needle import cell_id
    from .object_interaction import bound
    from .save_context import pick

    engine, owner = ctx.engine, ctx.actor
    known = [cell for zone in zones.owned(engine, owner, eff["inside"]) for cell in zone.affected_cells] if eff.get("inside") \
        else engine.grid.cells_in_radius(near, eff["within_ft"] // engine.grid.square_size_ft)
    if eff.get("beside_user"):
        known = [cell for cell in known if engine.grid.distance_ft(owner.position, cell) <= 5]
    filled = {cell for other in engine.state.actors.values() if other.active for cell in engine._actor_cells(other)}
    filled |= {(obj.position.x, obj.position.y) for obj in engine.state.objects.values() if bound(obj) and not obj.destroyed}
    mine = {(cell.x, cell.y) for zone in zones.owned(engine, owner, str(eff["name"]).lower()) for cell in zone.affected_cells}
    free = {cell_id(cell): cell for cell in known if (cell.x, cell.y) not in filled | mine
            and ((cell.x, cell.y) in engine.grid.blocked if eff.get("of_wall") else _legal_center(engine, cell))}
    if not free:
        return None
    chosen = pick(engine, owner, MOVE_QUESTION + "ground", str(eff["name"]), sorted(free), subject=owner, optional=False,
                  preferred=[min(sorted(free), key=lambda key: engine.grid.distance_ft(near, free[key]))],
                  labels={key: f"{eff['name']} at {cell.x},{cell.y}" for key, cell in free.items()},
                  trigger=f"{ctx.action.display_name}: where the {eff['name']} goes", prompt_context={"action_name": ctx.action.display_name})
    return free[chosen[0]]


def break_through(ctx: Any, cell: Any) -> bool:
    """Whatever solid thing fills this square gives way: a raised wall loses that section, the map's own wall falls open."""
    from . import effect_cover
    from .terrain_patches import create_patch

    engine = ctx.engine
    if found := effect_cover.section_at(engine, cell):
        effect_cover._damage(engine, *found, effect_cover.hit_points_left(*found), ctx.source, "BLUDGEONING")
    elif (cell.x, cell.y) in engine.grid.blocked:
        create_patch(engine, owner_id=ctx.actor.entity_id, source=ctx.source, center=cell, radius_ft=0, cells=(cell,), numbers=ctx.numbers,
                     effect={"name": "Rubble", "difficult": "all", "opens_walls": True})
    else:
        return False
    return (cell.x, cell.y) not in engine.grid.blocked


def if_target(ctx: Any, eff: dict[str, Any]) -> None:
    target = ctx.target
    wanted = f"condition:typed.{str(eff.get('condition') or '').lower()}"
    if target is None or not any(condition.condition_id == wanted for condition in target.conditions.values()):
        return
    from . import typed_executor

    typed_executor.run_effects(ctx, copy.deepcopy(eff.get("effects") or []))


def damage_then(ctx: Any, eff: dict[str, Any]) -> None:
    target = ctx.target
    if target is None or not target.active:
        return
    from . import typed_executor

    before = int(target.current_hp)
    typed_executor.run_effects(ctx, [copy.deepcopy(eff.get("damage") or {})])
    if before > 0 and int(target.current_hp) <= 0:
        typed_executor.run_effects(ctx, copy.deepcopy(eff.get("if_dropped") or []))


# ------------------------------------------------------------------------------------------------ auras
def aura_block(block: str, spec: dict[str, Any], row: dict[str, Any], numbers: dict[str, Any]) -> list[dict[str, Any]] | None:
    if block != "aura":
        return None
    # ``radius_ft``: feet, or "reach" (its owner's melee reach now). ``while``: only in this state (of combat/event_filters.py);
    # ``radius_while`` [[state, feet], ...]: wider in that one; ``around_summon``: around each of the owner's creatures of that
    # group instead of around the owner; ``centre``: an own area of this name is the aura instead.
    # ``inside``: what it does to those in it, as an area's own "inside" rows (combat/zones.py). ``squares``: its owner's square
    # and that many minus one beside it.
    return [{**row, "block": "aura", "radius_ft": spec.get("radius_ft", 10), "difficult": spec.get("difficult"),
             **{key: copy.deepcopy(spec[key]) for key in ("while", "radius_while", "inside", "keeps_compiling", "around_summon", "centre", "squares") if spec.get(key)},
             "while_stance": spec.get("while_stance"), "while_active": bool(spec.get("while_active")),
             "ally_cover": copy.deepcopy(spec.get("ally_cover")), "name": spec.get("name") or row.get("name")}]


def _aura_rows(engine: Any) -> list[tuple[str, dict[str, Any]]]:
    cached = engine.__dict__.get("_aura_rows")
    if cached is None:
        cached = [(actor_id, row) for actor_id, rows in sorted((getattr(engine, "typed_passive_rows", {}) or {}).items())
                  for row in rows if row.get("block") == "aura"]
        engine.__dict__["_aura_rows"] = cached
    return cached


def _on(engine: Any, owner: Any, row: dict[str, Any]) -> bool:
    if not owner.active:
        return False
    if row.get("while"):
        from .event_filters import _in_state

        if not _in_state(engine, owner, owner, row["while"]):
            return False
    if row.get("while_stance"):
        from . import stances

        slug = "condition:typed.stance." + stances._slug(row["while_stance"])
        if not any(condition.condition_id == slug for condition in owner.conditions.values()):
            return False
    if row.get("while_active"):
        return any(condition.condition_id == AURA_ACTIVE and (condition.data or {}).get("feature_id") == row.get("feature_id")
                   for condition in owner.conditions.values())
    return True


def stilled(owner: Any, source: str) -> bool:
    """Whether a condition on the owner stills what this ability sends out (rule ``auras_off``: words of the abilities' names)."""
    from .typed_executor import condition_rules

    return any(word in source.lower() for rule in condition_rules(owner) for word in rule.get("auras_off") or ())


def commands(engine: Any, who: Any) -> bool:
    """Whether the creature leads others: a war standard's aura is up around it, or a creature of its own fights for it."""
    from .summons import owned_by

    return any(zone.owner_id == who.entity_id and "warleader" in zone.source_definition_id.lower() for zone in aura_zones(engine)) \
        or any(one.active for one in owned_by(engine, who.entity_id))


def aura_zones(engine: Any) -> list[Any]:
    rows = _aura_rows(engine)
    if not rows:
        return []
    from . import zones
    from .attack_reach import melee_reach
    from .event_filters import _in_state
    from .gate2_runtime_models import Position, ZoneState
    from .summons import owned_by

    cache = engine.__dict__.setdefault("_aura_zone_cache", {})
    out = []
    for n, (actor_id, row) in enumerate(rows):  # one feature may carry two rings
        owner = engine.state.actors.get(actor_id)
        if owner is None or not _on(engine, owner, row) or stilled(owner, str(row.get("feature_id"))):
            continue
        own = melee_reach(engine, owner) if row["radius_ft"] == "reach" else int(row["radius_ft"])
        reach = max([own, *(feet for state, feet in row.get("radius_while") or () if _in_state(engine, owner, owner, state))])
        around = next((zone for zone in engine.state.zones.values() if zone.active and zone.owner_id == actor_id
                       and zone.trigger_profile.get("name") == row["centre"]), None) if row.get("centre") else None  # an own placed area of this name is the aura instead
        for seat in (one for one in owned_by(engine, actor_id, row["around_summon"]) if one.active) if row.get("around_summon") else (owner,):
            key = (actor_id, row.get("feature_id"), row.get("name"), reach, seat.position.x, seat.position.y, around and around.zone_id)
            zone = cache.get(key)
            if zone is None:
                cells = around.affected_cells if around else tuple(Position(x=x, y=y) for y in range(engine.grid.height) for x in range(engine.grid.width)
                                                                   if engine._distance_actor_to_cell(seat, Position(x=x, y=y)) <= reach)
                if row.get("squares"):  # "your body counts as 3 contiguous spaces": its own square and the ones beside it
                    x, y = seat.position.x, seat.position.y
                    cells += tuple([Position(x=a, y=b) for a, b in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))
                                    if 0 <= a < engine.grid.width and 0 <= b < engine.grid.height][:row["squares"] - 1])
                zone = ZoneState(
                    zone_id=f"zone:aura:{seat.entity_id}:{row.get('feature_id')}:{n}", source_definition_id=f"passive:{row.get('feature_id')}", owner_id=actor_id,
                    center=around.center if around else seat.position, radius_cells=reach // engine.grid.square_size_ft, affected_cells=cells, concentration_link=False,
                    duration_rounds=None, created_round=0,
                    trigger_profile={"kind": zones.KIND, "name": str(row.get("name") or "Aura"), "terrain": [], "difficult": row.get("difficult"),
                                     "obscured": None, "color": zones.terrain_rules().get("default_color"), "follows_owner": True, "shape": "emanation",
                                     "size_ft": reach, "triggers": [], "move_through": None, "talents": [], "inside": row.get("inside") or [], "aura": True,
                                     "visual": {"material": "aura"}, "numbers": {}})
                cache[key] = zone
            out.append(zone)
    return out


def aura_cover(engine: Any, attacker: Any, target: Any, *, melee: bool = False) -> int | None:
    """Yokozuna Presence: "An ally gains Half Cover against a ranged attack when it is within 5 feet of you and the line
    from attacker to ally crosses your space". Cover from any side (Court of the Unbroken Gate) also answers a melee attack."""
    best = None
    for actor_id, row in _aura_rows(engine):
        cover = row.get("ally_cover") or {}
        guard = engine.state.actors.get(actor_id)
        if not cover or melee and not cover.get("any_side"):
            continue
        if guard is None or guard.entity_id == target.entity_id or guard.team_id != target.team_id or not _on(engine, guard, row):
            continue
        if engine._distance_actor_to_actor(guard, target) > int(cover.get("within_ft") or 5):
            continue
        space = {(cell.x, cell.y) if hasattr(cell, "x") else tuple(cell) for cell in engine._actor_cells(guard)}
        if cover.get("any_side") or space & set(engine.grid.ray_cells(attacker.position, target.position)[1:-1]):
            best = max(best or 0, int(cover.get("bonus") or 2))
    return best


def aura_switched_on(ctx: Any) -> None:
    """An aura that lasts for its ability's duration (Nine-Star Incarnation's minute)."""
    typed = ctx.typed or {}
    record = str(typed.get("option_of") or typed.get("source") or "")
    rows = [row for actor_id, row in _aura_rows(ctx.engine) if actor_id == ctx.actor.entity_id and row.get("while_active") and row.get("feature_id") == record]
    if not rows:
        return
    from .effect_endings import until_round

    until = until_round(ctx.engine, dict(typed.get("duration") or {}))
    for iid, condition in list(ctx.actor.conditions.items()):
        if condition.condition_id == AURA_ACTIVE and (condition.data or {}).get("feature_id") == record:
            ctx.actor.conditions.pop(iid)
            ctx.engine._append_event("CONDITION_REMOVED", ctx.source, actor_id=ctx.actor.entity_id, target_ids=(ctx.actor.entity_id,),
                                     payload={"condition_id": condition.condition_id, "instance_id": iid})
    ctx.engine._apply_condition(ctx.actor, AURA_ACTIVE, ctx.source, ctx.actor.entity_id, expires_on="UNTIL_REMOVED",
                                data={"feature_id": record, "label": f"{rows[0].get('name')} (aura)", **({"until_round": until} if until else {})})


def nominal_aura_expires(engine: Any, actor: Any, checkpoint: str) -> None:
    if checkpoint == "START_OF_TURN":
        aura_expires(engine, actor)


def aura_expires(engine: Any, actor: Any) -> None:
    for iid, condition in list(actor.conditions.items()):
        until = (condition.data or {}).get("until_round")
        if condition.condition_id == AURA_ACTIVE and until is not None and engine.state.round_number >= int(until):
            actor.conditions.pop(iid)
            engine._append_event("CONDITION_REMOVED", "aura", actor_id=actor.entity_id, target_ids=(actor.entity_id,),
                                 payload={"condition_id": condition.condition_id, "instance_id": iid, "reason": "ended"})
