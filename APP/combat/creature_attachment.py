"""One creature climbs onto a much bigger one and rides on its body ({"type": "cling", "guarded": true}).

The climber has Advantage on attack rolls against what it clings to; "guarded" also gives that creature Disadvantage on its
attack rolls against the climber. With ``share_space`` instead, neither has an attack advantage, they move independently,
and another creature’s missed melee attack tests its roll against the host.

Only an explicit receipt waives the carrier/attached creature's mutual collision.
Native collision against all other creatures remains unchanged. Carried position
changes retain integer offsets and publish normal movement receipts. Moving out
of the carrier's volume ends the attachment; removing the carrier ends it too.
"""

CONDITION = 'condition:typed.creature_attachment'


def receipt(actor):
    return next((c for c in actor.conditions.values() if c.condition_id == CONDITION), None)


def carrier(engine, actor):
    c = receipt(actor)
    other = engine.state.actors.get(c.data['carrier_id']) if c else None
    return other if other and other.active and actor.active else None


def contained(engine, actor, other, at=None):
    """Whether the smaller of the two is wholly inside the larger one's space: who shares a space may be the larger."""
    mine, theirs = set(engine._actor_volume(actor, at)), set(engine._actor_volume(other))
    return mine <= theirs or theirs <= mine


def _spot(engine, climber, host):
    """The nearest place for the climber in the host's space that no third creature holds, or None."""
    here, shape = climber.position, engine._footprint(climber)
    taken = engine._occupied_volumes_except(climber.entity_id, ignore_actor_ids=(host.entity_id,))
    reach = range(1 - shape.width_cells, engine._footprint(host).width_cells)
    at = host.position
    spots = (at.model_copy(update={'x': at.x + x, 'y': at.y + y, 'z': at.z + z}) for x in reach for y in reach for z in reach
             if min(at.x + x, at.y + y, at.z + z) >= 0)
    return min((spot for spot in spots if contained(engine, climber, host, spot) and engine.grid.volume_legal(spot, footprint=shape, occupied_cells=taken)),
               key=lambda spot: max(abs(spot.x - here.x), abs(spot.y - here.y), abs(spot.z - here.z)), default=None)


def cling(ctx, row):
    from .mounts import mount_of, unbind
    engine, climber, host = ctx.engine, ctx.actor, ctx.target
    if row.get("passenger"):
        climber, host = host, climber
    spot = _spot(engine, climber, host)
    if spot is None:
        return
    if mount := mount_of(engine, climber):
        unbind(engine, climber, mount)  # it leaps from the saddle; the mount stays where it stands
    if held := receipt(climber):
        engine._remove_condition(climber, CONDITION, held.source_definition_id)  # it lets go of the last one
    before = climber.position
    bind(engine, climber, host, ctx.source, bool(row.get('guarded')), row.get('share_space', False), row.get('passenger', False))
    climber.position = spot
    engine._append_event('MOVEMENT_COMMITTED', ctx.source, actor_id=climber.entity_id, payload={
        'destination': climber.position.model_dump(mode='json'), 'cost_ft': 0, 'without_provoking': True,
        'path': [before.model_dump(mode='json'), climber.position.model_dump(mode='json')]})


def attack_mode(engine, actor, target):
    if carrier(engine, actor) is target and not (receipt(actor).data.get('passenger') or receipt(actor).data.get('share_space')):
        return 'ADVANTAGE'
    if carrier(engine, target) is actor and receipt(target).data['guarded']:
        return 'DISADVANTAGE'


def bind(engine, actor, other, source, guarded=False, share_space=False, passenger=False):
    engine._apply_condition(actor, CONDITION, source, actor.entity_id, expires_on='UNTIL_REMOVED',
        data={'carrier_id': other.entity_id, 'guarded': guarded, 'share_space': share_space, 'offset_x': 0, 'offset_y': 0, 'offset_z': 0,
              'name': 'Passenger' if passenger else 'Sharing space' if share_space else 'Clinging',
              'label': f'Sharing space with {other.display_name}' if share_space else f'Clinging to {other.display_name}; move outside its space or be dislodged to let go.',
              **({'passenger': True, 'label': f'Carried on {other.display_name}’s back'} if passenger else {})})


def shared(engine, left, right):
    if (left.summon or {}).get("swarm") or (right.summon or {}).get("swarm"):
        small, large = sorted((left, right), key=lambda a: len(engine._actor_cells(a)))
        return {"rider_id": small.entity_id, "mount_id": large.entity_id}
    for actor, other in ((left, right), (right, left)):
        if carrier(engine, actor) is other:
            small, large = sorted((actor, other), key=lambda a: len(engine._actor_cells(a)))
            return {'rider_id': small.entity_id, 'mount_id': large.entity_id}


def reconcile(engine, moved):
    c = receipt(moved)
    host = carrier(engine, moved)
    if c:
        if host and contained(engine, moved, host):
            data = {**c.data, **{f'offset_{axis}': getattr(moved.position, axis) - getattr(host.position, axis)
                               for axis in ('x', 'y', 'z')}}
            if data != c.data:
                engine._update_condition_data(moved, c, data, c.source_definition_id)
        else:
            engine._remove_condition(moved, CONDITION, c.source_definition_id)
    for actor in list(engine.state.actors.values()):
        if actor is moved or carrier(engine, actor) is not moved:
            continue
        c = receipt(actor)
        if c.data.get('share_space'):
            if not contained(engine, actor, moved):
                engine._remove_condition(actor, CONDITION, c.source_definition_id)
            continue
        at = moved.position.model_copy(update={axis: getattr(moved.position, axis) + c.data[f'offset_{axis}']
                                              for axis in ('x', 'y', 'z')})
        if at != actor.position:
            before = actor.position
            actor.position = at
            engine._append_event('MOVEMENT_COMMITTED', c.source_definition_id, actor_id=actor.entity_id,
                payload={'destination': at.model_dump(mode='json'), 'cost_ft': 0, 'forced': True,
                         'carried_by': moved.entity_id, 'path': [before.model_dump(mode='json'), at.model_dump(mode='json')]})
            # Placement is forced: entry/leave effects apply, willing-travel
            # thresholds do not. This strict seam preserves transaction pauses.
            from . import zones
            zones.on_moved(engine, actor, before, at, forced=True)


def committed_position(engine, kind, kwargs):
    if kind not in ('MOVEMENT_COMMITTED', 'ENTITY_DEFEATED', 'SUMMON_DISMISSED'):
        return
    actor = engine.state.actors.get(kwargs.get('actor_id'))
    if actor is None:
        return
    if actor.active:
        if (kwargs.get('payload') or {}).get('teleport'):
            # A self-teleport does not also teleport another creature clinging
            # to the caster. The caster's selected destination stays unchanged.
            for other in engine.state.actors.values():
                c = receipt(other)
                if c and c.data['carrier_id'] == actor.entity_id and not contained(engine, other, actor):
                    engine._remove_condition(other, CONDITION, c.source_definition_id)
        reconcile(engine, actor)
    else:
        for other in engine.state.actors.values():
            c = receipt(other)
            if c and c.data['carrier_id'] == actor.entity_id:
                engine._remove_condition(other, CONDITION, c.source_definition_id)
