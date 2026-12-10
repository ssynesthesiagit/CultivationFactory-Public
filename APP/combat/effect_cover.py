"""Read-only origin-cell cover shared by native attacks and spatial saves.

Terrain/objects, zone cover and directional edges use the same ray helpers.
Attack queries retain historical visibility and ability restrictions. Effect
queries separate physical blockage from obscurement and may originate at a
single point instead of impersonating a creature with its whole footprint.
"""
from .space import SurfacePoint, point, position, projection, ray as spatial_ray, surface_ray

CONDITION = 'condition:typed.target_cover_ignored'


def apply(ctx, row):
    from .typed_executor import effect_expiry, effect_subjects
    for target in effect_subjects(ctx, row, harmful=True):
        expiry = effect_expiry(ctx, row, target, condition=True)
        deadline = f" Until the start of {ctx.actor.display_name}'s next turn." if expiry == "START_OF_SOURCE_NEXT_TURN" else ""
        ctx.engine._apply_condition(target, CONDITION, ctx.source, ctx.actor.entity_id,
            expires_on=expiry,
            data={'by_sphere': row.get('by_sphere') or '',
                  'label': f'{ctx.actor.display_name} ignores Half and Three-Quarters Cover when using '
                           f'{str(row.get("by_sphere") or "").rsplit(".", 1)[-1].title() or "their"} talents against {target.display_name}.{deadline}'})


def reduction(engine, attacker, target, cover):
    from .shot_geometry import action
    current = action(engine, attacker)
    if current is None or cover > 5:
        return None
    return covered_levels(attacker, target, current, cover)


def covered_levels(attacker, target, current, cover):
    """Pure shared query for attack and spatial-save cover consumers."""
    if attacker is None or current is None or cover > 5:
        return None
    sphere = (current.parameters.get('typed') or {}).get('sphere')
    for condition in target.conditions.values():
        if (condition.condition_id == CONDITION and condition.source_actor_id == attacker.entity_id
                and (not condition.data.get('by_sphere') or condition.data['by_sphere'] == sphere)):
            return 2
    return None


def restricted_wall_cover(engine, attacker, target, ray):
    attack = ray.get('attack')
    if not ray.get('ranged') or not attack or attack['delivery'] != 'weapon':
        return None
    cells = engine.__dict__.get('_cover_ranged_weapon', set())
    if not cells:
        return None
    crossed = {tuple(row['cell']) for row in ray.get('crossed_edges') or ()}
    return 5 if cells & crossed else None


def rays(engine, origins, targets, *, purpose='attack'):
    grid = engine.grid
    for a in sorted({point(cell) for cell in origins}):
        for b in sorted({point(cell) for cell in targets}):
            start, end = position(a), position(b)
            if isinstance(start, SurfacePoint) or isinstance(end, SurfacePoint):
                from .terrain_occlusion import segment_clear
                clear = segment_clear(grid, start, end, physical=purpose!='attack',
                                      obscured_cells=engine._obscured_cells() if purpose=='attack' else ())
                if clear:
                    yield start, end, surface_ray(start,end)
                continue
            ray = spatial_ray(start, end) if start.z or end.z else grid.ray_cells(start, end)
            if purpose == 'attack':
                clear = grid.line_of_sight(start, end, obscured_cells=engine._obscured_cells())
            else:
                clear = (not grid.roof_ray_blocked(start, end)
                         and not any(grid.terrain_at(cell, 'BLOCKED') for cell in ray[1:]))
            if clear:
                yield start, end, ray


def ray_bonus(engine, ray, *, deep=False):
    grid = engine.grid
    deep_cells = engine.__dict__.get('_cover_three_quarters', set()) if deep else set()
    terrain = max((5 if projection(cell) in deep_cells else 2
                   for cell in ray[1:-1] if grid.terrain_at(cell, 'SIMPLE_COVER')), default=0)
    roof = grid.roof_cover_bonus(position(ray[0]), position(ray[-1])) if ray else 0
    return max(terrain, roof)


def terrain_bonus(engine, origins, targets, *, purpose='attack', deep=False):
    return min((ray_bonus(engine, ray, deep=deep) for _, _, ray in
                rays(engine, origins, targets, purpose=purpose)), default=0)


def ability_cover(engine, source, target, context):
    """Shared per-ray ability cover for actual attacks and explicit queries.

    The caller combines replies by maximum with terrain, then takes the least
    covered clear ray. Legacy scalar attack cover remains the caller's floor.
    """
    context = {**context, 'origin_cells': context.get('origin_cells') or [context['start']]}
    wall = restricted_wall_cover(engine, source, target, context)
    return [] if wall is None else [wall]


def query(engine, origin_cells, source_actor_id, target, *, purpose='effect', target_cells=None):
    """Return {bonus: 0|2|5, blocked: bool}; empty origins are unknown, never inferred."""
    from .directional_cover import crossed_edges
    if purpose not in ('attack', 'effect'):
        raise ValueError('cover purpose must be attack or effect')
    origins = tuple(sorted({point(cell) for cell in origin_cells}))
    targets = tuple(engine._actor_volume(target) if target_cells is None else target_cells)
    if not origins or not targets:
        return {'bonus': 0, 'blocked': False}
    source = engine.state.actors.get(source_actor_id)
    physical = list(rays(engine, origins, targets, purpose='effect'))
    selected = physical if purpose == 'effect' else list(rays(engine, origins, targets))
    values = []
    bodies = {cell for actor in engine.state.actors.values()
              if actor.active and actor.entity_id not in (source_actor_id, target.entity_id)
              for cell in engine._actor_volume(actor)} if purpose == 'effect' else set()
    for a, b, ray in selected:
        context = {'start': list(point(a)), 'end': list(point(b)), 'crossed_edges': crossed_edges(point(a), point(b)),
                   'purpose': purpose, 'ranged': purpose == 'attack', 'source_actor_id': source_actor_id,
                   'origin_cells': [list(cell) for cell in origins]}
        answers = ability_cover(engine, source, target, context)
        if any(type(v) is not int or v not in (0, 2, 5) for v in answers):
            raise ValueError('effect cover must be 0, 2 or 5')
        body = 2 if any(point(cell) in bodies for cell in ray[1:-1]) else 0
        values.append(max([ray_bonus(engine, ray, deep=True), body, *answers]))
    bonus = min(values, default=0)
    # Aura cover is attack-only protection; do not silently broaden it to saves.
    if purpose == 'attack' and source is not None:
        from .ext.docket_terrain import aura_cover
        bonus = max(bonus, int(aura_cover(engine, source, target) or 0))
    return {'bonus': bonus, 'blocked': not physical}
