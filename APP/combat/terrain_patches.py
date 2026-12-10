"""Generic named terrain creation and duration transitions.

Shared by combat/ext/docket_terrain.terrain_patch, zones.expire_owned_zones,
and combat/ext/magma_crust.shape (one-square cooling with its own duration).
create_patch stores only JSON rules/numbers and emits the ordinary zone event.
A transition reuses the surviving cells, owner, source and geometry, but builds
the destination terrain's own hazards and difficulty rather than copying them.
"""
from __future__ import annotations

import copy
from typing import Any

from .gate2_runtime_models import ZoneState


def create_patch(engine: Any, *, owner_id: str, source: str, center: Any,
                 radius_ft: int, cells: Any, effect: dict[str, Any],
                 numbers: dict[str, Any], effects=(), ctx=None) -> ZoneState:
    from . import zones
    from .ext.terrain_damage import own_damage_rows, terrain_triggers

    name = str(effect.get("terrain") or "").lower()
    terrain = (zones.terrain_rules().get("terrains") or {}).get(name) or {}
    zone_id = f"zone:typed:{owner_id}:{engine.state.event_sequence + 1}"
    label = str(effect.get("name") or (name.title() if name else "Difficult terrain"))
    ability_damage = (own_damage_rows(effects, ctx=ctx)
                      if (terrain.get("enter_start") or {}).get("from_ability") or effect.get("becomes") else [])
    profile = {
        "kind": zones.KIND, "name": label, "terrain": [name] if terrain else [],
        "difficult": effect.get("difficult") or terrain.get("difficult"),
        "obscured": terrain.get("obscured"),
        "color": terrain.get("color") or zones.terrain_rules().get("default_color"),
        "follows_owner": False, "shape": "sphere" if radius_ft else "square",
        "size_ft": radius_ft or 5,
        "triggers": terrain_triggers(zone_id, label, terrain, ability_damage),
        "move_through": copy.deepcopy(terrain.get("move_through")),
        "talents": [], "inside": [],
        "visual": {"material": terrain.get("material") or "cracked"},
        "numbers": dict(numbers),
    }
    if effect.get("becomes"):
        profile["becomes"] = copy.deepcopy(effect["becomes"])
        # A destination with from_ability needs the original ability tree, too.
        profile["terrain_effects"] = copy.deepcopy(ability_damage)
    duration = effect.get("duration") or {}
    zone = ZoneState(
        zone_id=zone_id, source_definition_id=source, owner_id=owner_id,
        center=center, radius_cells=radius_ft // engine.grid.square_size_ft,
        affected_cells=tuple(cells), concentration_link=False,
        duration_rounds=zones._duration_rounds(duration) if duration else None,
        created_round=engine.state.round_number, trigger_profile=profile,
    )
    engine.state.zones[zone_id] = zone
    engine._append_event("ZONE_CREATED", source, actor_id=owner_id,
                         payload={"zone": zone.model_dump(mode="json")})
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
    from .ext.needle import ask, checkpoint_id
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
    from .ext.needle import ask, checkpoint_id
    from .state_events import record_zone_update
    zone = next((z for z in reversed(list(ctx.engine.state.zones.values()))
                 if z.active and z.owner_id == ctx.actor.entity_id and z.source_definition_id == ctx.source), None)
    if zone is None:
        return
    pool = [a for a in sorted(ctx.engine.state.actors.values(), key=lambda a:a.entity_id)
            if a.active and a.team_id != ctx.actor.team_id and can_see(ctx.engine,ctx.actor,a)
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


def terrain_repair_options(engine, actor):
    from . import carry, senses, targeting
    items = (carry.carrying_of(engine, actor.entity_id) or {}).get('items') or []
    held = {item.get('item_id') for item in items if carry.holds(engine, actor, item['key'])}
    pool = {}
    for zone in engine.state.zones.values():
        profile = (zone.trigger_profile or {}).get('profile') or {}
        tools = profile.get('repair_tools') or []
        if not zone.active or not tools or not held.intersection(tools):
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
    from .ext.needle import ask, checkpoint_id
    from .state_events import record_zone_update
    from . import zones
    pool = terrain_repair_options(ctx.engine, ctx.actor)
    chosen = ask(ctx.engine, ctx.intent, checkpoint_id(ctx.engine, 'REPAIR_TERRAIN', ctx.actor.entity_id),
                 ctx.actor, 'choice:needle.repair_terrain', list(pool),
                 labels={key: f'Clear square {entry["cell"].x},{entry["cell"].y}' for key, entry in pool.items()},
                 name='Clear broken ground', prompt='Choose one reachable square to clear with your tools and Action.')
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
