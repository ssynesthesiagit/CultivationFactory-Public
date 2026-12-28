"""Public object landing geometry used by transfer_object's explicit radius.

Objects occupy their own footprint (one cell by default), never the controller's
body. This query is read-only; perception and line of effect are the shared table
policies. Creature teleport restrictions and movement routes do not apply.
"""
from __future__ import annotations
from typing import Any


def destinations(engine: Any, viewer: Any, feet: int, *, footprint: Any = None) -> list[Any]:
    """Unoccupied ground placements within range that the controller perceives.

    Explicit footprints may be supplied for larger modeled objects. A carried
    object without footprint metadata occupies one cell, including Tiny objects.
    All creature bodies, including the viewer's, block an unoccupied landing.
    """
    from .gate2_runtime_models import Position
    from .senses import perceives_cell
    from .targeting import line_of_effect
    occupied = {cell for actor in engine.state.actors.values() if actor.active
                for cell in engine.grid.footprint_cells(actor.position, engine._footprint(actor))}
    reach = max(0, int(feet)) // engine.grid.square_size_ft
    cells = []
    for y in range(max(0, viewer.position.y-reach), min(engine.grid.height, viewer.position.y+reach+1)):
        for x in range(max(0, viewer.position.x-reach), min(engine.grid.width, viewer.position.x+reach+1)):
            cell = Position(x=x, y=y)
            if (engine.grid.distance_ft(viewer.position, cell) <= feet
                    and engine.grid.placement_legal(cell, footprint=footprint, occupied_cells=occupied)
                    and perceives_cell(engine, viewer, cell)
                    and line_of_effect(engine, viewer, destination=cell)):
                cells.append(cell)
    return cells


def displacement_destinations(engine: Any, obj: Any, feet: int) -> list:
    """Straight object routes, independent of creature speed and movement pools."""
    from itertools import product

    from .effect_cover import rays
    from .gate2_runtime_models import Position
    start = obj.position
    occupied = {tuple(c) for actor in engine.state.actors.values() if actor.active
                for c in engine._actor_volume(actor)}
    occupied.update((o.position.x, o.position.y, o.position.z)
                    for o in engine.state.objects.values()
                    if o.object_id != obj.object_id and not o.destroyed and (o.component or {}).get('blocks'))
    reach = feet // engine.grid.square_size_ft
    found = [start]
    for dx, dy, dz in product(range(-reach, reach + 1), repeat=3):
        steps = max(abs(dx), abs(dy), abs(dz))
        if not steps or start.z + dz < 0:
            continue
        end = Position(x=start.x + dx, y=start.y + dy, z=start.z + dz)
        if engine.grid.distance_ft(start, end) > feet or not engine.grid.volume_legal(end, occupied_cells=occupied):
            continue
        if next(rays(engine, (start,), (end,), purpose='effect'), None) is None:
            continue
        route = [Position(x=start.x + round(dx * i / steps), y=start.y + round(dy * i / steps),
                          z=start.z + round(dz * i / steps)) for i in range(steps + 1)]
        if all(engine.grid.volume_step_legal(a, b, occupied_cells=occupied) for a, b in zip(route, route[1:])):
            found.append(end)
    return found


def _move_bound(ctx: Any, row: dict[str, Any], name: str) -> None:
    from . import needle, zones

    engine, owner = ctx.engine, ctx.actor
    obj = next((o for o in engine.state.objects.values() if not o.destroyed and (o.component or {}).get('name') == row['bound']
                and (o.component.get('bound') or {}).get('owner') == owner.entity_id), None)
    if obj is None:
        return
    holder = engine.state.actors.get(obj.component['bound'].get('holder') or '')
    cells = {needle.cell_id(cell): cell for cell in displacement_destinations(engine, obj, int(row['distance_ft']))
             if holder is None or engine.grid.distance_ft(holder.position, cell) <= int(row['holder_ft'])}
    chosen = needle.ask(engine, ctx.intent, needle.checkpoint_id(engine, 'displace_object_destination', ctx.source, obj.object_id), owner,
                        'choice:needle.displace_object_destination', list(cells), name=name, target_id=obj.object_id, allow_decline=True,
                        labels={key: f'({cell.x}, {cell.y})' for key, cell in cells.items()}, prompt=f"{name}: where the {row['bound']} goes.")
    if chosen:
        moved = obj.model_copy(update={'position': cells[chosen[0]]})
        engine._update_object(moved, ctx.source, owner.entity_id)
        zones.follow_object(engine, moved)


def displace_object(ctx: Any, row: dict[str, Any]) -> None:
    """Move an unattended object of a listed size and, with materials (e.g. ["wood"]), material."""
    from . import object_rules
    from . import needle
    from .senses import perceives_cell
    engine, owner = ctx.engine, ctx.actor
    target = ctx.target or engine.state.objects.get(str(row.get('recipient_object_id') or ''))
    near = target.position if target else getattr(ctx.intent, 'destination', None) or owner.position  # the square aimed at
    name = str(row['name'])
    target_id = getattr(target, 'entity_id', None) or getattr(target, 'object_id', None) or owner.entity_id
    where = getattr(target, 'display_name', None) or (object_rules.label(target) if target else 'the chosen square')
    if row.get('bound'):  # the user's own standing object of that name, which stays ``holder_ft`` from the creature it holds
        return _move_bound(ctx, row, name)
    sizes = [row['size']] if isinstance(row['size'], str) else row['size']
    feet, radius = int(row['distance_ft']), int(row['within_ft'])
    eligible = {o.object_id: o for o in sorted(engine.state.objects.values(), key=lambda o: o.object_id)
                if not o.destroyed and o.unattended and (o.component or {}).get('size') in sizes
                and (not row.get("materials") or o.component.get("material") in row["materials"])
                and engine.grid.distance_ft(near, o.position) <= radius}
    selected = needle.ask(engine, ctx.intent,
        needle.checkpoint_id(engine, 'displace_object_subject', ctx.source, target_id), owner,
        'choice:needle.displace_object_subject', list(eligible),
        labels={key: object_rules.label(obj) for key, obj in eligible.items()}, name=name,
        prompt=f'{name}: choose one {" or ".join(sizes)} unattended object within {radius} feet of {where} to move up to {feet} feet, at no additional cost.',
        target_id=target_id, allow_decline=True,
        automatic_options=[key for key, obj in eligible.items() if perceives_cell(engine, owner, obj.position)])
    if not selected:
        return
    move_object(ctx, eligible[selected[0]], feet, name)


def move_object(ctx, obj, feet, name):
    from . import needle, object_rules
    from .history_feed import note
    from .senses import perceives_cell
    engine, owner = ctx.engine, ctx.actor
    cells = {needle.cell_id(cell): cell for cell in displacement_destinations(engine, obj, feet)}
    # A direction does not require destination sight. Prefer actual movement,
    # then perceived endpoints, without removing unseen directions or staying put.
    preferred = sorted((key for key, cell in cells.items() if cell != obj.position),
                       key=lambda key: not perceives_cell(engine, owner, cells[key]))
    chosen = needle.ask(engine, ctx.intent,
        needle.checkpoint_id(engine, 'displace_object_destination', ctx.source, obj.object_id), owner,
        'choice:needle.displace_object_destination', list(cells), name=name,
        labels={key: f'({cell.x}, {cell.y}, {cell.z}) — {engine.grid.distance_ft(obj.position, cell)} feet'
                for key, cell in cells.items()},
        prompt=f'{name}: move {object_rules.label(obj)} up to {feet} feet in which direction? Choose its destination, or keep it in place; no additional cost.',
        target_id=obj.object_id, allow_decline=True, preferred=preferred)
    if not chosen:
        return
    destination = cells[chosen[0]]
    if destination == obj.position:
        return
    moved = obj.model_copy(update={'position': destination})
    engine._update_object(moved, ctx.source, owner.entity_id)
    from . import zones
    zones.follow_object(engine, engine.state.objects.get(obj.object_id, moved))
    note(engine, ctx.source, owner,
         f'{name}: {object_rules.label(obj)} moves to ({destination.x}, {destination.y}, {destination.z}).',
         targets=(obj.object_id,))


def kick_weapon(ctx: Any, row: dict[str, Any]) -> None:
    """A weapon somebody dropped within 5 feet of the user slides up to ``kick_ft`` feet to a square the user chooses."""
    from types import SimpleNamespace

    from . import needle
    from .gate2_runtime_models import Position
    from .typed_executor import _reapply_weapon_state
    engine, user = ctx.engine, ctx.actor
    for owner, iid in engine._dropped_weapons_near(user)[:1]:
        held = owner.conditions[iid]
        spot = held.data["dropped_at"]
        start = Position(x=int(spot["x"]), y=int(spot["y"]), z=int(spot.get("z") or 0))
        cells = {needle.cell_id(cell): cell for cell in displacement_destinations(engine, SimpleNamespace(object_id=iid, position=start), int(row["kick_ft"]))
                 if cell.z == start.z}
        name = str(row["name"])
        chosen = needle.ask(engine, ctx.intent, needle.checkpoint_id(engine, "kick_weapon", ctx.source, iid), user, "choice:needle.kick_weapon", list(cells),
                            name=name, labels={key: f"({cell.x}, {cell.y})" for key, cell in cells.items()}, allow_decline=True,
                            preferred=sorted(cells, key=lambda key: -engine.grid.distance_ft(owner.position, cells[key])),
                            space_cells={key: {"x": cell.x, "y": cell.y} for key, cell in cells.items()},
                            prompt=f"{name}: where the weapon goes.", target_id=owner.entity_id)
        if chosen:
            _reapply_weapon_state(ctx, owner, iid, {**held.data, "dropped_at": cells[chosen[0]].model_dump(mode="json")})


def mend_object(ctx: Any, row: dict[str, Any]) -> None:
    """"The Anchor regains 2d8 Hit Points", up to its maximum: the user's own object of this name ("bound"), or one of the
    placed things that carry its areas called "areas" ("a|b")."""
    from . import effect_cover, needle, zones
    from .history_feed import note
    from .state_events import record_zone_update
    from .typed_executor import _roll

    engine, owner = ctx.engine, ctx.actor
    hurt = {o.object_id: (o.component["name"], o) for o in engine.state.objects.values()
            if row.get("bound") and not o.destroyed and (o.component or {}).get("name") == row["bound"]
            and (o.component.get("bound") or {}).get("owner") == owner.entity_id and o.current_hp < o.maximum_hp}
    hurt.update({z.zone_id: (z.trigger_profile["name"], z) for z in zones.owned(engine, owner, row.get("areas", ""))
                 if z.trigger_profile.get(effect_cover.WALL_KEY)})
    chosen = needle.ask(engine, ctx.intent, needle.checkpoint_id(engine, "mend_object", ctx.source), owner, "choice:needle.mend_object",
                        list(hurt), labels={key: f"{name} {number}" for number, (key, (name, _thing)) in enumerate(hurt.items(), 1)},
                        name=ctx.action.display_name, prompt=f"{ctx.action.display_name}: which one regains Hit Points?") if hurt else None
    if not chosen:
        return
    name, thing = hurt[chosen[0]]
    amount = _roll(ctx, ctx.dice(row.get("dice"), formula=row.get("formula")), "HEALING")
    if chosen[0] in engine.state.objects:
        engine._update_object(thing.model_copy(update={"current_hp": min(thing.maximum_hp, thing.current_hp + amount)}), ctx.source, owner.entity_id)
    else:
        taken = thing.trigger_profile[effect_cover.WALL_KEY]
        thing.trigger_profile = {**thing.trigger_profile, effect_cover.WALL_KEY: max(0, taken - amount)}
        record_zone_update(engine, thing)
    note(engine, ctx.source, owner, f"The {name} regains {amount} Hit Points.")
