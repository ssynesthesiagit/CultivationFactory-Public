"""Profile-flag zone clocks for reviewed fields with conditional recipients: CP spent, fire damage, grappler and
center approach, with the profile-flag recipient filter. Profile flags are opt-in reviewed data; unflagged fields and
characters are unchanged.

The old Avatar of the Element / Burn Incense add-on is kept read-only in
reference/addons/combat/ext/zone_tick_producers.py (STRIPALL 2026-12-07).
"""
from . import hook


def profiled_zones(engine, flag):
    """Skip derived-area work unless a stored source field opts into this clock."""
    if not any(z.active and (z.trigger_profile.get('profile') or {}).get(flag)
               for z in engine.state.zones.values()):
        return []
    from .. import zones
    return [z for z in zones.typed_zones(engine) if (z.trigger_profile.get('profile') or {}).get(flag)]


@hook('zone_recipient_allowed')
def conditional_recipient(engine, zone, actor, spec):
    profile = zone.trigger_profile.get('profile') or {}
    if profile.get('requires_kinds'):
        from .creature_kinds import matches
        if not matches(actor, profile['requires_kinds']):
            return False
    if profile.get('grappling_owner'):
        owner = engine.state.actors.get(zone.owner_id)
        return owner is not None and any(c.condition_id.rsplit('.', 1)[-1] == 'grappled'
            and c.source_actor_id == actor.entity_id for c in owner.conditions.values())
    if profile.get('incense_formula'):
        from ..physiology import trait
        from .creature_kinds import labels
        formula = profile.get('formula')
        if formula == 'Bitter Smoke':
            return trait(actor, 'breath_dependent') is True
        if formula in ('Calming Sandalwood', 'Dreaming Jasmine'):
            from .creature_kinds import matches
            if formula == 'Calming Sandalwood' and spec.get('who') == 'ally' and actor.entity_id not in profile.get('beneficiaries', []):
                return False
            if formula == 'Dreaming Jasmine' and matches(actor, ['mindless']):
                return False
            return trait(actor, 'breath_dependent') is True or matches(actor, ['spirit'])
        if formula == 'Mourning Myrrh':
            return bool(set(labels(actor)) & {'spirit', 'undead', 'incorporeal', 'possession entity', 'possessing'})
    return None


@hook('state_event')
def spent_in_field(engine, event):
    if event.event_type == 'TURN_STARTED':
        from .. import zones
        actor = engine.state.actors.get(event.actor_id)
        if actor is not None:
            for zone in profiled_zones(engine, 'grappling_owner'):
                if (zone.trigger_profile.get('profile') or {}).get('grappling_owner'):
                    # A long-reach grappler need not stand in the mantle's
                    # ten-foot LIGHT. Its actual hold is the printed trigger.
                    zones.fire_trigger(engine, zone, actor, 'grappler_start')
        return
    if event.event_type == 'DAMAGE_COMMITTED' and str((event.payload or {}).get('damage_type') or '').upper() == 'FIRE':
        from .. import zones
        from ..spatial_areas import zone_contains
        if int(event.payload.get('hp_damage') or 0) + int(event.payload.get('temporary_hp_absorbed') or 0) > 0:
            for zone in profiled_zones(engine, 'fire_damage_tick'):
                if (zone.trigger_profile.get('profile') or {}).get('fire_damage_tick'):
                    for aid in event.target_ids:
                        target = engine.state.actors.get(aid)
                        if target is not None and zone_contains(engine, target, zone):
                            zones.fire_trigger(engine, zone, target, 'fire_damage')
        return
    if event.event_type != 'RESOURCE_SPENT' or int((event.payload or {}).get('amount') or 0) <= 0:
        return
    if (event.payload or {}).get('resource_id') not in {'resource:core.qi', 'resource:core.stamina', 'resource:core.resonance'}:
        return
    from .. import zones
    from ..spatial_areas import zone_contains
    actor = engine.state.actors.get(event.actor_id)
    if actor is None:
        return
    for zone in profiled_zones(engine, 'cp_spent_tick'):
        if (zone.trigger_profile.get('profile') or {}).get('cp_spent_tick') and zone_contains(engine, actor, zone):
            zones.fire_trigger(engine, zone, actor, 'cp_spent')


@hook('movement_step')
@hook('forced_movement_step')
def center_approach(engine, mover, previous, destination, intent):
    from .. import zones
    from .retained_updates import record_zone_update
    for zone in profiled_zones(engine, 'center_impact'):
        if zone.owner_id != mover.entity_id or not (zone.trigger_profile.get('profile') or {}).get('center_impact'):
            continue
        # The source says the center must MOVE ten feet, then enter the
        # creature's five-foot reach. Initial placement never reaches this
        # hook, and a pushed or pulled center moves the same printed way,
        # so this producer subscribes to both step hooks. They are mutually
        # exclusive; once-per-turn accounting is shared below.
        key = 'center_impact_distance'
        clock = next((e.sequence for e in reversed(engine.events) if e.event_type == 'TURN_STARTED'), 0)
        amount = (int(zone.per_turn_triggered.get(key, 0)) if zone.per_turn_triggered.get(key + ':clock') == clock else 0)
        amount += engine.grid.distance_ft(previous, destination)
        zone.per_turn_triggered[key] = amount
        zone.per_turn_triggered[key + ':clock'] = clock
        record_zone_update(engine, zone)
        profile = zone.trigger_profile.get('profile') or {}
        if amount < int(profile.get('impact_min_ft', 10)):
            continue
        reach = int(profile.get('impact_reach_ft', 5))
        for target in list(engine.state.actors.values()):
            # Distances use the engine's occupied-footprint metric: a Large
            # creature is every square it occupies, not its anchor alone.
            near = engine._distance_actor_to_cell(target, destination) <= reach
            entered = engine._distance_actor_to_cell(target, previous) > reach
            if target.active and near and (entered or profile.get('impact_pass_within')):
                zones.fire_trigger(engine, zone, target, 'center_approach')
