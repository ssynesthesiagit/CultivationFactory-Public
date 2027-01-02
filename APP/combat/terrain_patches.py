"""Generic named terrain creation and duration transitions.

Shared by combat/terrain_materials.terrain_patch, and zones.expire_owned_zones.
create_patch stores only JSON rules/numbers and emits the ordinary zone event.
A transition reuses the surviving cells, owner, source and geometry, but builds
the destination terrain's own hazards and difficulty rather than copying them.
"""
from __future__ import annotations

import copy
from typing import Any

from .relation_models import opposed
from .gate2_runtime_models import ZoneState


def ground_profile(zone_id: str, effect: dict[str, Any]) -> dict[str, Any]:
    """What a named terrain does to whoever is on it, as an area's fields; the effect's own words come before the terrain's,
    its own ``triggers`` after them. A terrain tag without hazards still counts for "on ground".
    ``light``: it sheds that ability's printed light."""
    from . import zones
    from .light_sources import light

    name = str(effect.get("terrain") or "").lower()
    terrain = zones.terrain_rules()["terrains"].get(name) or {}
    label = str(effect.get("name") or (name.title() if name else "Difficult terrain"))
    return {"name": label, "terrain": [name] if name else [],
            "difficult": effect.get("difficult") or terrain.get("difficult"), "obscured": effect.get("obscured") or terrain.get("obscured"),
            "color": terrain.get("color") or zones.terrain_rules().get("default_color"),
            "triggers": [*terrain_triggers(zone_id, label, terrain), *copy.deepcopy(effect.get("triggers") or [])], "move_through": copy.deepcopy(terrain.get("move_through")),
            "inside": [], "visual": {"material": terrain.get("material") or "cracked", **({"light": light(effect["light"])} if effect.get("light") else {})}}


def create_patch(engine: Any, *, owner_id: str, source: str, center: Any,
                 radius_ft: int, cells: Any, effect: dict[str, Any],
                 numbers: dict[str, Any]) -> ZoneState:
    from . import zones

    zone_id = f"zone:typed:{owner_id}:{engine.state.event_sequence + 1}"
    profile = {
        "kind": zones.KIND, **(effect.get("profile") or ground_profile(zone_id, effect)), "follows_owner": False, "shape": "sphere" if radius_ft else "square",
        "size_ft": radius_ft or 5, "talents": [], "numbers": dict(numbers),
    }
    if wall := effect.get("wall"):
        profile.update(shape="wall", wall=wall)
    if effect.get("opens_walls"):
        profile["opens_walls"] = effect["opens_walls"]
    if effect.get("only"):
        profile["difficult_target_ids"] = effect["only"]
    if effect.get("closed"):
        profile["closed_to"] = effect["only"]
    if effect.get("becomes"):
        profile["becomes"] = copy.deepcopy(effect["becomes"])
    if effect.get("with_area"):
        profile["with_area"] = effect["with_area"]
    duration = effect.get("duration") or {}
    duration = {} if duration == "concentration" else duration
    if duration.get("kind") == "until_end_of_your_next_turn":
        profile["end_after_owner_turn"] = engine.state.actors[owner_id].turns_started + 1
    zone = ZoneState(
        zone_id=zone_id, source_definition_id=source, owner_id=owner_id,
        center=center, radius_cells=radius_ft // engine.grid.square_size_ft,
        affected_cells=tuple(cells), concentration_link=effect.get("duration") == "concentration",
        duration_rounds=zones._duration_rounds(duration) if duration else None,
        created_round=engine.state.round_number, trigger_profile=profile,
    )
    engine.state.zones[zone_id] = zone
    if zone.concentration_link:
        engine.state.actors[owner_id].concentration.zone_id = zone_id
    engine._append_event("ZONE_CREATED", source, actor_id=owner_id,
                         payload={"zone": zone.model_dump(mode="json")})
    if wall and wall.get("blocks_movement"):
        from .movement_paths import to_nearest_space
        avoid = {(cell.x, cell.y) for cell in zone.affected_cells}
        for actor in engine.state.actors.values():
            if actor.active and avoid.intersection(engine._actor_cells(actor)):
                to_nearest_space(engine, actor, source, by=engine.state.actors[owner_id], avoid=avoid)
    if wall or effect.get("opens_walls"):
        zones.sync_walls(engine)
    zones.sync_inside(engine, source)
    return zone



CLEAR = 'system:combat.clear_growth'


def options(engine, actor):
    from . import targeting, senses
    out = {}
    for zone in engine.state.zones.values():
        if not zone.active or (zone.trigger_profile.get('profile') or {}).get('clear_square_action') != 1:
            continue
        for cell in zone.affected_cells:
            if (engine._distance_actor_to_cell(actor, cell) <= 5
                    and targeting.line_of_effect(engine, actor, destination=cell)
                    and senses.perceives_cell(engine, actor, cell)):
                out[f'{zone.zone_id}|{cell.x}|{cell.y}'] = (zone, cell)
    return out


def add_clear_action(engine):
    from .gate2_runtime_models import ActionDefinition
    if not any(((((a.parameters or {}).get('typed') or {}).get('zone_spec') or {}).get('profile') or {}).get('clear_square_action') == 1
               for a in engine.action_catalog.values()):
        return
    engine.action_catalog[CLEAR] = ActionDefinition(
        source_definition_id=CLEAR, display_name='Clear a square of growth', owner_id='*',
        economy='ACTION', resolution_kind='TYPED', target_kind='SELF', parameters={
            'typed': {'effects': [{'type': 'clear_growth_square'}], 'numbers': {}, 'riders': []},
            'description': 'Spend your Action to clear one 5-foot square of growth within 5 feet. '
                           'That square stops hindering movement or applying the area’s effects.'})


def offer_clear_action(engine, actor):
    return [CLEAR] if CLEAR in engine.action_catalog and options(engine, actor) else []


def clear_allowed(engine, actor, candidate, action):
    if action is not None and action.source_definition_id == CLEAR:
        return bool(options(engine, actor))
    return None


def clear_square(ctx, row):
    from .needle import ask, checkpoint_id
    from .state_events import record_zone_update
    from . import zones
    pool = options(ctx.engine, ctx.actor)
    labels = {key: f'{zone.trigger_profile.get("name") or "Growth"}: clear square {cell.x},{cell.y}'
              for key, (zone, cell) in pool.items()}
    chosen = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, 'CLEAR_GROWTH', ctx.actor.entity_id),
                 ctx.actor, 'choice:needle.clear_growth', list(pool), labels=labels,
                 name='Clear a square of growth', prompt='Choose one reachable 5-foot square to clear with your Action.')
    if len(chosen) != 1 or chosen[0] not in pool:
        return
    zone, cell = pool[chosen[0]]
    zone.affected_cells = tuple(p for p in zone.affected_cells if (p.x, p.y) != (cell.x, cell.y))
    record_zone_update(ctx.engine, zone)
    zones.sync_inside(ctx.engine, ctx.source)
    if not zone.affected_cells:
        zones.remove(ctx.engine, zone, 'CLEARED')


def select_terrain_enemies(ctx, row):
    """Choose hostile recipients of this activation's Difficult Terrain only."""
    from . import zones
    from .target_knowledge import can_see
    from .needle import ask, checkpoint_id
    from .state_events import record_zone_update
    zone = next((z for z in reversed(list(ctx.engine.state.zones.values()))
                 if z.active and z.owner_id == ctx.actor.entity_id and z.source_definition_id == ctx.source), None)
    if zone is None:
        return
    if row.get('spare_ally'):
        from .save_context import pick
        key = 'once_per_round:scene.spare.' + ctx.source
        if key not in ctx.actor.turn_flags:
            allies = {a.entity_id:a.display_name for a in ctx.engine.state.actors.values() if a.active and a is not ctx.actor and a.team_id == ctx.actor.team_id}
            ctx.actor.turn_flags[key] = pick(ctx.engine, ctx.actor, 'terrain', ctx.action.display_name, list(allies), subject=ctx.actor, labels=allies, optional=False)
        zone.trigger_profile['difficult_target_ids'] = [aid for aid in ctx.engine.state.actors if aid not in ctx.actor.turn_flags[key]]
        record_zone_update(ctx.engine, zone)
        return
    pool = [a for a in sorted(ctx.engine.state.actors.values(), key=lambda a:a.entity_id)
            if a.active and opposed(a, ctx.actor) and can_see(ctx.engine,ctx.actor,a)
            and zones._inside(ctx.engine,a,zone)]
    ids = [a.entity_id for a in pool]
    picked = ask(ctx.engine,ctx.intent,checkpoint_id(ctx.engine,'GROWTH_TERRAIN',ctx.source),ctx.actor,
                 'choice:needle.growth_terrain',ids,
                 labels={a.entity_id:f'{a.display_name}: growth becomes Difficult Terrain for this enemy' for a in pool},
                 preferred=ids,minimum=0,maximum=len(ids),allow_decline=True,default='all',default_count=len(ids),
                 name='Cultivated Overgrowth',prompt='Choose enemies in the growth whose movement costs twice as much. '
                 'You may choose none. All enemies still gain a Growth Mark when they enter or start their turn here.')
    zone.trigger_profile['difficult_target_ids'] = [aid for aid in picked if aid in ids]
    record_zone_update(ctx.engine,zone)



terrain_repair_CLEAR = 'system:combat.repair_terrain'


def terrain_repair_options(engine, actor, *, bare=False):
    from . import carry, senses, targeting
    items = (carry.carrying_of(engine, actor.entity_id) or {}).get('items') or []
    held = {item.get('item_id') for item in items if carry.holds(engine, actor, item['key'])}
    pool = {}
    for zone in engine.state.zones.values():
        profile = (zone.trigger_profile or {}).get('profile') or {}
        tools = profile.get('repair_tools') or []
        if not zone.active or not tools or not bare and not held.intersection(tools):
            continue
        for cell in zone.affected_cells:
            if (engine._distance_actor_to_cell(actor, cell) <= 5
                    and targeting.line_of_effect(engine, actor, destination=cell)
                    and senses.perceives_cell(engine, actor, cell)):
                key = f'{cell.x}|{cell.y}|{cell.z}'
                entry = pool.setdefault(key, {'cell': cell, 'zones': []})
                if zone not in entry['zones']:
                    entry['zones'].append(zone)
    return pool


def add_repair(engine):
    from .gate2_runtime_models import ActionDefinition
    if not any((((a.parameters.get('typed') or {}).get('zone_spec') or {}).get('profile') or {}).get('repair_tools')
               for a in engine.action_catalog.values()):
        return
    engine.action_catalog[terrain_repair_CLEAR] = ActionDefinition(
        source_definition_id=terrain_repair_CLEAR, display_name='Clear broken ground', owner_id='*',
        economy='ACTION', resolution_kind='TYPED', target_kind='SELF', parameters={
            'typed': {'effects': [{'type': 'repair_terrain_square'}], 'numbers': {}, 'riders': []},
            'description': 'Use a shovel or masonry tools and your Action to clear one 5-foot square of broken ground within 5 feet.'})


def offer_repair(engine, actor):
    return [terrain_repair_CLEAR] if terrain_repair_CLEAR in engine.action_catalog and terrain_repair_options(engine, actor) else []


def repair_allowed(engine, actor, candidate, action):
    if action is not None and action.source_definition_id == terrain_repair_CLEAR:
        return bool(terrain_repair_options(engine, actor))
    return None


def repair_square(ctx, row):
    from .needle import ask, checkpoint_id
    from .state_events import record_zone_update
    from . import zones
    pool = terrain_repair_options(ctx.engine, ctx.actor, bare=row.get("bare"))
    chosen = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, 'REPAIR_TERRAIN', ctx.actor.entity_id),
                 ctx.actor, 'choice:needle.repair_terrain', list(pool),
                 labels={key: f'Clear square {entry["cell"].x},{entry["cell"].y}' for key, entry in pool.items()},
                 name='Clear broken ground', prompt='Choose one reachable square to clear.')
    if len(chosen) != 1 or chosen[0] not in pool:
        return
    entry = pool[chosen[0]]
    cell = entry['cell']
    for zone in entry['zones']:
        zone.affected_cells = tuple(p for p in zone.affected_cells if p != cell)
        record_zone_update(ctx.engine, zone)
        if not zone.affected_cells:
            zones.remove(ctx.engine, zone, 'REPAIRED')
    zones.sync_inside(ctx.engine, ctx.source)


def terrain_triggers(source: str, name: str, terrain: dict[str, Any]) -> list[dict[str, Any]]:
    """A named terrain's own enter/start rule (combat/rules/terrain.json), for an area an ability
    casts, a patch an effect leaves and ground painted on a map: its listed effects, or its save. Its ``also`` rules
    name their own moments ("on": "end" of a turn there, "forced" onto it).
    """
    return [{"id": f"{source}:terrain{index or ''}", "name": name, "on": rule.get("on") or ["enter", "start"], "who": rule.get("who") or "hostile",
             "effects": copy.deepcopy(rule.get("effects") or [{
                 "type": "save", "ability": rule.get("ability") or "DEX", "on_fail": rule.get("on_fail") or [],
                 "on_success": rule.get("on_success") or []}])}
            for index, rule in enumerate(row for row in (terrain.get("enter_start"), *terrain.get("also", ())) if row)]


def veilable(engine: Any, effect: dict[str, Any]) -> list[ZoneState]:
    """The areas on the field whose terrain a veil_zone effect names."""
    from . import zones

    return [zone for zone in zones.typed_zones(engine)
            if set(effect["terrain"]) & set(zone.trigger_profile.get("terrain") or [])]


def veil_zone(ctx: Any, effect: dict[str, Any]) -> None:
    """Stir one named-terrain area into haze: the same cells become obscured until the printed duration ends.
    ``terrain`` maps each terrain name to the obscurement it gives."""
    from .needle import ask

    found = {zone.zone_id: zone for zone in veilable(ctx.engine, effect)}
    if not found:
        return
    labels = {key: f"{zone.trigger_profile.get('name')} at {zone.center.x},{zone.center.y}" for key, zone in found.items()}
    picked = list(found)[:1] if len(found) == 1 else ask(
        ctx.engine, ctx.intent, "veil_zone", ctx.actor, "veil_zone", list(found), labels=labels,
        prompt=f"{ctx.action.display_name}: which area?", name=ctx.action.display_name)
    if not picked:
        return
    zone = found[picked[0]]
    heavy = "heavy" in [effect["terrain"].get(name) for name in zone.trigger_profile.get("terrain") or []]
    create_patch(ctx.engine, owner_id=ctx.actor.entity_id, source=ctx.source, center=zone.center,
                 radius_ft=zone.radius_cells * ctx.engine.grid.square_size_ft, cells=zone.affected_cells,
                 effect={"name": ctx.action.display_name, "triggers": effect.get("triggers"), "obscured": "heavy" if heavy else "light",
                         "duration": {"kind": effect["duration"]}}, numbers=dict(ctx.numbers))


def move_ground(ctx: Any, effect: dict[str, Any]) -> None:
    """Slide up to ``squares`` of the owner's own ground (``from``: its terrain or name) up to ``distance_ft``, all the same way.

    The owner picks where the front square ends; the squares nearest to it go along. ``effects``: what happens to each enemy
    they pass over or stop on."""
    from dataclasses import replace

    from . import zones
    from .gate2_engine import MOVE_QUESTION, _legal_center
    from .needle import cell_id
    from .save_context import pick
    from .spatial_areas import actor_positions
    from .state_events import record_zone_update
    from .typed_executor import run_effects

    engine, owner = ctx.engine, ctx.actor
    reach = effect["distance_ft"] // engine.grid.square_size_ft
    ways: dict[str, tuple[Any, Any, list[Any]]] = {}  # where the front square ends -> the area, that place, the squares that go
    for zone in zones.owned(engine, owner, effect["from"]):
        held = {(cell.x, cell.y) for cell in zone.affected_cells}
        for front in zone.affected_cells:
            for cell in engine.grid.cells_in_radius(front, reach):
                if (cell.x, cell.y) in held or not _legal_center(engine, cell):
                    continue
                away = engine.grid.distance_ft(front, cell)
                known = ways.get(cell_id(cell))
                if known is None or away < engine.grid.distance_ft(known[2][0], cell):
                    ways[cell_id(cell)] = (zone, cell, [front])
    if not ways:
        return

    def slide(key: str) -> tuple[Any, list[Any], list[Any], set[tuple[int, int]]]:
        """The area, the squares that go, where they stop, and every square they pass."""
        zone, end, (front,) = ways[key]
        going = sorted(zone.affected_cells, key=lambda cell: (engine.grid.distance_ft(front, cell), cell.y, cell.x))[:effect.get("squares", 1)]
        dx, dy = end.x - front.x, end.y - front.y
        steps = max(abs(dx), abs(dy))
        passed = {(cell.x + round(dx * step / steps), cell.y + round(dy * step / steps)) for cell in going for step in range(1, steps + 1)}
        stops = [cell.model_copy(update={"x": cell.x + dx, "y": cell.y + dy}) for cell in going]
        return zone, going, [cell for cell in stops if _legal_center(engine, cell)], passed

    def caught(cells: set[tuple[int, int]]) -> list[Any]:
        return [other for other in sorted(engine.state.actors.values(), key=lambda row: row.entity_id) if other.active
                and opposed(other, owner) and any((cell.x, cell.y) in cells for cell in actor_positions(engine, other))]

    best = max(sorted(ways), key=lambda key: len(caught(slide(key)[3] if effect.get("effects") else {(cell.x, cell.y) for cell in slide(key)[2]})))
    name = str(effect.get("name") or ctx.action.display_name)
    chosen = pick(engine, owner, MOVE_QUESTION + "ground", name, sorted(ways), subject=owner, preferred=[best], optional=True,
                  labels={key: f"Slide it to {cell.x},{cell.y}" for key, (_zone, cell, _front) in ways.items()},
                  trigger=f"{name}: slide your ground up to {effect['distance_ft']} feet", prompt_context={"action_name": name})
    if not chosen:
        return
    zone, going, stops, passed = slide(chosen[0])
    gone = {(cell.x, cell.y) for cell in going}
    kept = {(cell.x, cell.y): cell for cell in [*(cell for cell in zone.affected_cells if (cell.x, cell.y) not in gone), *stops]}
    zone.affected_cells = tuple(kept.values())
    record_zone_update(engine, zone)
    zones.sync_inside(engine, ctx.source)
    for other in caught(passed) if effect.get("effects") else ():
        run_effects(replace(ctx, target=other, targets=[other]), copy.deepcopy(effect["effects"]))


def ground_trail(ctx: Any, effect: dict[str, Any]) -> None:
    """Up to ``squares`` connected 5-foot squares of ``terrain``, each picked next to the owner's ground ``from`` or to the
    trail so far; the rest is a terrain_patch row's."""
    from . import zones
    from .gate2_engine import MOVE_QUESTION, _legal_center
    from .needle import cell_id
    from .save_context import pick

    engine, actor = ctx.engine, ctx.actor
    areas = zones.owned(engine, actor, effect["from"])
    ground = {(cell.x, cell.y): cell for zone in areas for cell in zone.affected_cells}
    foes = [other.position for other in engine.state.actors.values() if other.active and opposed(other, actor)]
    name, trail = str(effect.get("name") or ctx.action.display_name), []
    for number in range(1, effect["squares"] + 1):
        ways = {cell_id(cell): cell for spot in ground.values() for cell in engine.grid.cells_in_radius(spot, 1)
                if (cell.x, cell.y) not in ground and _legal_center(engine, cell)}
        order = sorted(ways, key=lambda key: (min((engine.grid.distance_ft(ways[key], foe) for foe in foes), default=0), key))
        chosen = pick(engine, actor, f"{MOVE_QUESTION}ground:{number}", name, order, subject=actor, preferred=order[:1], optional=True,
                      labels={key: f"Carry it to {cell.x},{cell.y}" for key, cell in ways.items()},
                      trigger=f"{name}: square {number} of up to {effect['squares']}", prompt_context={"action_name": name})
        if not chosen:
            break
        trail.append(ways[chosen[0]])
        ground[(trail[-1].x, trail[-1].y)] = trail[-1]
    if trail:  # it lasts as long as the area it grows out of
        root = next(zone for zone in areas if any(abs(cell.x - trail[0].x) <= 1 and abs(cell.y - trail[0].y) <= 1 for cell in zone.affected_cells))
        create_patch(engine, owner_id=actor.entity_id, source=ctx.source, center=trail[0], radius_ft=0, cells=trail, numbers=ctx.numbers,
                     effect={**effect, "with_area": root.trigger_profile.get("with_area") or root.zone_id})


def change_ground(ctx: Any, effect: dict[str, Any]) -> None:
    """Turn the owner's own ground at the aimed square into another kind, or use it up.

    ``from``: the ground (its terrain or name). ``to``: the new terrain (a terrain_patch row's fields besides); without it the
    ground is gone. ``squares``: how many 5-foot squares, nearest to the aim first ("pb"); without it the whole patch, which
    keeps its time and Concentration unless ``duration`` states another. ``near_ft``: the ground may be this far from the aim. ``effects``: what happens to each creature standing there or within ``within_ft`` of it (``who``: hostile or any). ``set``: only these fields of the area change ({"difficult": "hostile"}).
    """
    from dataclasses import replace

    from . import zones
    from .spatial_areas import actor_positions
    from .state_events import record_zone_update
    from .typed_executor import run_effects

    engine, actor = ctx.engine, ctx.actor
    aim = getattr(ctx.intent, "destination", None) or ctx.damage_cache.get("_checkpoint_aim") or (ctx.target or actor).position
    zone = next((zone for zone in reversed(zones.owned(engine, actor, effect["from"]))
                 if any(engine.grid.distance_ft(cell, aim) <= effect.get("near_ft", 0) for cell in zone.affected_cells)), None)
    if zone is None:
        return
    if effect.get("set"):  # the same ground, with these fields of it changed
        zone.trigger_profile = {**zone.trigger_profile, **effect["set"]}
        record_zone_update(engine, zone)
        return zones.sync_walls(engine)
    cells = sorted(zone.affected_cells, key=lambda cell: (max(abs(cell.x - aim.x), abs(cell.y - aim.y)), abs(cell.x - aim.x) + abs(cell.y - aim.y), cell.x, cell.y))
    if effect.get("squares"):
        cells = cells[:ctx.numbers["pb"] if effect["squares"] == "pb" else effect["squares"]]
    taken = {(cell.x, cell.y) for cell in cells}
    left = tuple(cell for cell in zone.affected_cells if (cell.x, cell.y) not in taken)
    afresh = effect.get("to") and (left or effect.get("duration"))
    if effect.get("to") and not afresh:
        zone.trigger_profile = {**zone.trigger_profile, "becomes": None, **ground_profile(zone.zone_id, {**effect, "terrain": effect["to"]})}
        record_zone_update(engine, zone)
    elif left:
        zone.affected_cells = left
        record_zone_update(engine, zone)
    else:
        zones.remove(engine, zone, "SPENT")
    if afresh:
        rounds = zone.duration_rounds and max(1, zone.duration_rounds - (engine.state.round_number - zone.created_round))
        create_patch(engine, owner_id=actor.entity_id, source=ctx.source, center=aim, radius_ft=0, cells=cells, numbers=ctx.numbers,
                     effect={"duration": {"kind": "rounds", "amount": rounds or 10}, **effect, "terrain": effect["to"]})
    zones.sync_inside(engine, ctx.source)
    standing = [other for other in sorted(engine.state.actors.values(), key=lambda row: row.entity_id)
                if other.active and (effect.get("who") == "any" or opposed(other, actor))
                and any(engine.grid.distance_ft(cell, spot) <= effect.get("within_ft", 0) for cell in cells for spot in actor_positions(engine, other))]
    for other in standing:
        run_effects(replace(ctx, target=other, targets=[other]), copy.deepcopy(effect.get("effects") or []))


def dangers(engine: Any, actor: Any) -> dict[str, tuple[Any, Any]]:
    """Each square within 5 feet of the actor that does something to whoever enters it, whoever made it: {name: (area, square)}."""
    from . import zones

    return {f"{zone.zone_id}|{cell.x}|{cell.y}": (zone, cell) for zone in zones.typed_zones(engine)
            if any("enter" in (trigger.get("on") or []) and trigger.get("who") != "ally" for trigger in zone.trigger_profile.get("triggers") or [])
            for cell in zone.affected_cells if engine._distance_actor_to_cell(actor, cell) <= 5}


def lift_ground(ctx: Any, effect: dict[str, Any]) -> None:
    """Take up one square of dangerous ground beside the user (:func:`dangers`) and keep it in the state ``name`` until set_ground puts it down.
    The square is gone from an area somebody made; ground painted on the map goes deeper than one lift."""
    from . import zones
    from .save_context import pick
    from .state_events import record_zone_update

    engine, actor = ctx.engine, ctx.actor
    found = dangers(engine, actor)
    if not found:
        return
    labels = {key: f"{zone.trigger_profile['name']} at {cell.x},{cell.y}" for key, (zone, cell) in found.items()}
    zone, cell = found[pick(engine, actor, "choice:lift_ground", ctx.action.display_name, list(found), subject=actor, labels=labels, optional=False,
                            prompt="Which square do you take up?")[0]]
    if zone.owner_id != zones.MAP_OWNER:
        zone.affected_cells = tuple(one for one in zone.affected_cells if one != cell)
        if zone.affected_cells:
            record_zone_update(engine, zone)
        else:
            zones.remove(engine, zone, "SPENT")
        zones.sync_inside(engine, ctx.source)
    profile = {key: copy.deepcopy(zone.trigger_profile.get(key)) for key in ("name", "terrain", "difficult", "obscured", "color", "triggers", "move_through", "visual")}
    profile["triggers"] = [{**trigger, "who": "any"} for trigger in profile["triggers"]]
    engine._apply_condition(actor, "condition:typed.state." + effect["name"], ctx.source, actor.entity_id, expires_on=None, unavoidable=True, data={
        "label": f"{ctx.action.display_name}: {profile['name']}", "profile": {**profile, "inside": []}, "numbers": zone.trigger_profile["numbers"], "due": actor.turns_started + 1})


def set_ground(ctx: Any, effect: dict[str, Any]) -> None:
    """Put the ground that lift_ground keeps in the state ``name`` under the target, which suffers what it does to whoever enters it.
    ``overdue``: only if the user's turn after the one it was taken up in is ending."""
    from . import zones
    from .typed_executor import active

    engine, actor = ctx.engine, ctx.actor
    under, held = actor if effect.get("applies_to") == "self" else ctx.target, active(engine, actor, effect["name"])
    if held is None or effect.get("overdue") and actor.turns_started < held.data["due"]:
        return
    engine._remove_condition_instance(actor, held.instance_id, ctx.source)
    zone = create_patch(engine, owner_id=actor.entity_id, source=ctx.source, center=under.position, radius_ft=0, cells=[under.position],
                        effect={"profile": held.data["profile"]}, numbers=held.data["numbers"])
    zones.fire_trigger(engine, zone, under, "enter")
