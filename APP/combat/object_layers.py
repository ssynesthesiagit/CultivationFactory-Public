"""Temporary changes to a standing object or a wall's shared Integrity pool."""
from . import effect_cover, object_interaction, object_rules, zones
from .state_events import record_zone_update


def _bonus(ctx, row):
    from .typed_executor import _roll
    return row.get('flat', 0) + (_roll(ctx, ctx.dice(row['dice']), 'INTEGRITY') if row.get('dice') else 0)


def improved(ctx, spec):
    """Roll the additional Integrity once, when the thing is made."""
    made = dict(spec)
    for row in made.pop('improve'):
        made['hp'] = object_interaction.formula(made['hp'], ctx.numbers) + _bonus(ctx, row)
        if 'damage_types' in row:
            made['resist'] = [*made.get('resist', []), row['damage_types'][0]]
        if 'turn_end' in row:
            made['turn_end'] = row['turn_end']
        if 'cover' in row:
            made['cover'] = row['cover']
    return made


def _standing(engine, changed_only=False):
    for obj in engine.state.objects.values():
        if changed_only and not (obj.component or {}).get("layers_on_object"):
            continue
        if not obj.destroyed and obj.maximum_hp and obj.ac is not None and obj.component and obj.unattended and not object_rules.has_tag(obj, 'artifact'):
            yield obj, obj.component
    for zone in zones.typed_zones(engine):
        if changed_only and not zone.trigger_profile.get("layers_on_object"):
            continue
        if (effect_cover.stats(zone) or {}).get('scope') == 'wall':
            yield effect_cover.WallSection(zone, effect_cover.sections_of(zone)[0]), zone.trigger_profile


def _apply(engine, obj, data, layers, source, owner):
    """Recompute from the original traits. Losing bonus HP never heals damage."""
    if isinstance(obj, effect_cover.WallSection):
        zone = obj.zone
        zone.trigger_profile = {**data, 'layers_on_object': layers}
        record_zone_update(engine, zone)
        if obj.current_hp <= 0 and not any('pending' in r for r in layers):
            zones.remove(engine, zone, 'DESTROYED')
        return
    base = data.get('original_traits') or dict(ac=obj.ac, maximum_hp=obj.maximum_hp, damage_threshold=obj.damage_threshold,
                                              material=data.get('material'), cover=data.get('cover'), resist=data.get('resist', []))
    traits = dict(base)
    for row in layers:
        if 'material' in row:
            traits['material'] = row['material']
            traits['ac'] = object_rules.rules()['materials'][row['material']]
        traits['ac'] = max(1, traits['ac'] + row.get('ac', 0))
        traits['maximum_hp'] += row['hp']
        if 'threshold' in row:
            traits['damage_threshold'] = max(traits['damage_threshold'] or 0, row['threshold'])
        if 'cover' in row:
            traits['cover'] = row['cover']
        if 'damage_types' in row and not row.get('ruin'):
            traits['resist'] = [*traits['resist'], row['damage_types'][0].upper()]
    component = {**data, 'original_traits': base, 'layers_on_object': layers}
    for key in ('material', 'cover', 'resist'):
        component[key] = traits.pop(key)
    hp = min(obj.current_hp + max(0, traits['maximum_hp'] - obj.maximum_hp), traits['maximum_hp'])
    gone = not hp and not any('pending' in r for r in layers)
    engine._update_object(obj.model_copy(update={**traits, 'current_hp': hp, 'destroyed': gone, 'component': component}), source, owner)
    if gone or component['cover'] != data.get('cover'):
        zones.sync_walls(engine)


def break_dc(obj, data):
    numbers = (object_interaction.bound(obj) or data).get('numbers', {})
    return data.get('break_dc', numbers.get('save_dc', data.get('original_traits', {}).get('ac', obj.ac))) + sum(r.get('dc', 0) for r in data.get('layers_on_object', ()))


def alter(ctx, row):
    from . import objects
    from .needle import ask, checkpoint_id
    from .source_expressions import cultivation_check_detail
    from .typed_executor import _roll

    engine, actor = ctx.engine, ctx.actor
    found = {}
    for obj, data in _standing(engine):
        wall = isinstance(obj, effect_cover.WallSection)
        if row.get('materials') and data.get('material') not in row['materials']:
            continue
        if row.get('structure') and not (wall or data.get('structure') or data.get('blocks')):
            continue
        if row.get('creation') and not (wall or obj.object_kind == 'BOUND_CREATION'):
            continue
        if wall and ('cover' in row or 'material' in row):
            continue
        if engine._distance_actor_to_cell(actor, obj.position) <= row.get('within_ft', 60):
            found[obj.object_id] = obj, data
    if not found:
        ctx.rider('No suitable object within reach.')
        return
    labels = {key: f'{object_rules.label(obj)} ({obj.position.x},{obj.position.y}), {obj.current_hp} HP, Break DC {break_dc(obj, data)}'
              for key, (obj, data) in found.items()}
    picked = ask(engine, ctx.intent, checkpoint_id(engine, 'object', ctx.source), actor, 'choice:needle.object', list(found),
                 labels=labels, name=ctx.action.display_name, prompt='Which object?')
    if not picked:
        return
    obj, data = found[picked[0]]
    if row.get('check'):
        dc = break_dc(obj, data)
        roll, success = cultivation_check_detail(engine, actor, ctx.numbers, dc, ctx.source, row['check'], foe=getattr(obj, 'zone', None) or object_interaction.bound(obj) or data)
        if roll.total >= dc + 5:
            row = {**row, **row.get('by_five', {})}
        elif not success:
            if row.get('unstable'):
                if roll.total <= dc - 5:
                    row = {**row, 'duration': 'until_end_of_your_next_turn'}
            elif roll.total <= dc - 5 and row.get('failed'):
                row = {**row['failed'], 'duration': row['duration']}
            else:
                return
    layer = {k: row[k] for k in ('ac', 'material', 'cover', 'delay_break', 'dc', 'damage_types', 'ruin') if k in row}
    layer.update(source=ctx.source, owner=actor.entity_id, hp=_bonus(ctx, row))
    if 'threshold' in row:
        layer['threshold'] = object_interaction.formula(row['threshold'], ctx.numbers)
    if duration := row['duration']:
        rounds = zones._duration_rounds(duration) if isinstance(duration, dict) else 10 if duration == 'one_minute' else 1
        layer.update(until=actor.turns_started + (rounds or 1), end=duration == 'until_end_of_your_next_turn')
    layers = [r for r in data.get('layers_on_object', ()) if (r['owner'], r['source'], r.keys()) != (actor.entity_id, ctx.source, layer.keys())]
    _apply(engine, obj, data, [*layers, layer], ctx.source, actor.entity_id)
    if row.get('ruin'):
        damage = _roll(ctx, ctx.dice(row['ruin']), 'DAMAGE')
        objects.deal(engine, actor, engine.state.objects.get(obj.object_id, obj), [(damage, row['damage_types'][0].upper())],
                     ctx.source, reduce_threshold=5 * ctx.numbers['pb'], multiplier=2)


def defer(engine, data):
    """A repair can lift the zero-HP object out of danger, but never restores the spent protection."""
    layers = data.get('layers_on_object', ())
    if any('pending' in r for r in layers):
        return data
    for row in layers:
        if row.get('delay_break'):
            pending = dict(row, delay_break=False, pending=True, until=engine.state.actors[row['owner']].turns_started + 1, end=False)
            return {**data, 'layers_on_object': [pending if r is row else r for r in layers]}


def expire(engine, event):
    owner = event.actor_id
    actor = engine.state.actors[owner]
    for obj, data in list(_standing(engine, changed_only=True)):
        layers = data.get('layers_on_object', ())
        due = [r for r in layers if r['owner'] == owner and 'until' in r and actor.turns_started >= r['until']
               and r['end'] == (event.event_type == 'TURN_ENDED')]
        if due:
            _apply(engine, obj, data, [r for r in layers if r not in due], due[0]['source'], owner)
