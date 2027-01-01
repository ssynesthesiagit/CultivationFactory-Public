"""Checked arrival and temporary passages through the board's obstacles."""


DIRECTIONS = ((1, 0), (-1, 0), (0, 1), (0, -1))


def open_route(ctx, row):
    from . import zones
    from .gate2_runtime_models import Position
    from .needle import ask, cell_id, checkpoint_id

    engine, actor = ctx.engine, ctx.actor
    if row.get("length"):
        paths, exits = {}, []
        def extend(at, dx, dy, path, bend):
            if (at.x + dx, at.y + dy) not in engine.grid.blocked or len(path) >= row["length"]:
                return
            p = Position(x=at.x + dx, y=at.y + dy)
            path = (*path, p)
            key = "/".join(map(cell_id, path))
            paths[key] = path
            if (p.x + dx, p.y + dy) not in engine.grid.blocked and engine.grid.in_bounds((p.x + dx, p.y + dy)):
                exits.append(key)
            extend(p, dx, dy, path, bend)
            if bend:
                for sign in (-1, 1):
                    extend(p, sign * dy, sign * dx, path, False)
        for dx, dy in DIRECTIONS:
            extend(actor.position, dx, dy, (), row.get("bend"))
        choice = ask(engine, ctx.intent, checkpoint_id(engine, "passage", ctx.source), actor, "choice:needle.passage",
                     list(paths), preferred=exits[:1], prompt="Open which passage?", name=ctx.action.display_name,
                     labels={k: " → ".join(f"{p.x},{p.y}" for p in path) for k, path in paths.items()},
                     space_areas={k: [p.model_dump() for p in path] for k, path in paths.items()})
        if choice:
            path = paths[choice[0]]
            zones.create(ctx, {**row, "size_ft": 5, "shape": "painted", "cells": path}, at=path[0])
        return
    cells = [Position(x=x, y=y) for x, y in sorted(engine.grid.blocked)]
    cells = {cell_id(p): p for p in cells if engine._distance_actor_to_cell(actor, p) <= 60}
    if not cells:
        ctx.rider('No obstacle within 60 feet.')
        return
    choice = ask(engine, ctx.intent, checkpoint_id(engine, 'passage', ctx.source), actor, 'choice:needle.passage', list(cells),
                 labels={key: f'Open {p.x},{p.y}' for key, p in cells.items()}, prompt='Where do you open the way?', name=ctx.action.display_name)
    if choice:
        center = cells[choice[0]]
        zones.create(ctx, {**row, 'size_ft': 5, 'shape': 'painted', 'cells': (center,)}, at=center)


def arrive(ctx, subject, destination, cells, travel, *, returning=False):
    """Return a legal landing or None. A visible, ordinary jump needs no roll."""
    from .on_hit_data import roll_aspect

    engine = ctx.engine
    if not returning and engine._line_of_sight_actor_to_cell(ctx.actor, destination):
        return destination
    dc = ctx.numbers['save_dc']
    margin = roll_aspect(ctx, travel['check'], dc).total - dc
    if margin >= 5 or returning and margin >= 0:
        return destination
    distance = lambda p: engine.grid.distance_ft(destination, p)
    if margin >= 0:
        return min((p for p in cells if p != destination and distance(p) <= 5 * ctx.numbers['pb']), key=distance, default=destination)
    if margin > -5:
        return None
    return _mishap(ctx, subject, destination, cells, travel)


def mishap(ctx, row):
    """A journey already underway (e.g. the first traveler crossed but the group check failed)."""
    from .paid_relocation import destinations
    from .typed_executor import teleport_subject

    cells = destinations(ctx.engine, ctx.actor, 10 * ctx.numbers['pb'], requires_sight=False)
    at = ctx.actor.position
    landing = _mishap(ctx, ctx.actor, at, [*cells, at], row)
    if landing and landing != at:
        teleport_subject(ctx, ctx.actor, landing)


def _mishap(ctx, subject, destination, cells, travel):
    from dataclasses import replace
    from .typed_executor import _roll, run_effects
    from .carry import held_possessions, drop_held_object

    engine = ctx.engine
    face = _roll(ctx, ctx.dice({'count': 1, 'sides': 6}), 'MISHAP')
    ctx.rider(f'Transport mishap: {face}.')
    rows = {2: [{'type': 'condition', 'condition': 'prone'}, {'type': 'reaction_denied', 'duration': 'until_start_of_your_next_turn'}],
            3: [{'type': 'damage', 'dice': travel['dice'], 'damage_types': ['force']}],
            6: [{'type': 'state', 'name': 'spatial_mark', 'label': 'Spatial Mark', 'duration': 'scene'}]}
    if face in rows:
        run_effects(replace(ctx, target=subject, targets=[subject]), [{**r, 'applies_to': 'target'} for r in rows[face]])
    if face == 4:
        return min(cells, key=lambda p: abs(engine.grid.distance_ft(destination, p) - 10 * ctx.numbers['pb']))
    if face == 5:
        for item in held_possessions(engine, subject):
            if drop_held_object(engine, subject, item, source=ctx.source, by=ctx.actor):
                break
    return destination if face in (2, 4, 5) else None


def close(engine, zone):
    from . import zones
    from .gate2_runtime_models import Position
    from .paid_relocation import destinations
    from .typed_executor import teleport_subject, movement_distance_ft

    owner = engine.state.actors[zone.owner_id]
    profile = zone.trigger_profile
    for actor in engine.state.actors.values():
        if not actor.active or actor.position not in zone.affected_cells:
            continue
        if profile.get("profile", {}).get("fallback") == "entry":
            from .movement_paths import to_nearest_space
            entry = profile.get("entries", {}).get(actor.entity_id)
            to_nearest_space(engine, actor, zone.source_definition_id, by=owner, near=Position(**entry) if entry else actor.position,
                             avoid={(p.x, p.y) for p in zone.affected_cells})
            continue
        ctx = zones.context(engine, owner, zone.source_definition_id, profile['numbers'], [actor])
        feet = movement_distance_ft(engine, actor, 'any', ctx.numbers)
        cells = [p for p in destinations(engine, actor, feet, requires_sight=False) if p not in zone.affected_cells]
        if not cells:
            continue
        landing = min(cells, key=lambda p: engine.grid.distance_ft(actor.position, p))
        if entry := profile.get('entries', {}).get(actor.entity_id):
            fallback = Position(**entry)
            if fallback in cells:
                landing = arrive(ctx, actor, fallback, cells, profile['profile']['fallback'], returning=True) or landing
        teleport_subject(ctx, actor, landing)
