"""A fall in another direction than down: {"type": "fall_sideways", "most_ft": 500, "struck": [what it does to an enemy it lands on]}.

The user picks one of the directions of the map and falls that way in a straight line until something stops it, or so far. It takes
the damage of a fall of that length and lies Prone (falling.land: whatever softens falls softens this). An enemy in the way makes a
Dexterity save: if it fails it is struck, and the faller stops beside it on its feet; otherwise it has stepped aside, and the fall
goes on. Friends step aside of their own accord. ``struck`` reads the feet fallen as "trigger_tens". ``thing``: something
the user lets go of falls instead.
"""
from .movement_history import HEADINGS

LEAST_FT = 10  # a shorter fall hurts nobody


def _road(engine, actor, heading, most_ft):
    """The squares that way up to the first surface, and the enemies on them as (squares before it, enemy), nearest first."""
    from .relation_models import is_foe

    cells, met, cell = [], [], actor.position
    others = [other for other in engine.state.actors.values() if other is not actor and other.active and is_foe(engine, actor, other)]
    while len(cells) * engine.grid.square_size_ft < most_ft:
        x, y = cell.x + heading[0], cell.y + heading[1]
        if x < 0 or y < 0:
            break
        onward = cell.model_copy(update={"x": x, "y": y})
        if not engine.grid.volume_step_legal(cell, onward, occupied_cells=frozenset(), footprint=engine._footprint(actor)):
            break
        space = {(*at, onward.z) for at in engine._actor_cells(actor, onward)}
        met += [(len(cells), other) for other in others if other not in [foe for _, foe in met] and space & set(engine._actor_volume(other))]
        cells.append(onward)
        cell = onward
    return cells, met


def _roads(engine, actor, most_ft):
    """{direction: its road}, without those where something is in the way at once."""
    least = LEAST_FT // engine.grid.square_size_ft
    roads = {name: _road(engine, actor, heading, most_ft) for name, heading in HEADINGS.items()}
    return {name: (cells, met) for name, (cells, met) in roads.items() if (met[0][0] if met else len(cells)) >= least}


def _pain(engine, squares):
    return 3.5 * min(20, squares * engine.grid.square_size_ft // 10)


def _gain(engine, cells, met, thing):
    """What the computer expects of a road: harm to the first enemies on it, less its own."""
    return sum(_pain(engine, before) * .5 ** n for n, (before, _) in enumerate(met, 1)) - (0 if thing else .5 * _pain(engine, met[0][0] if met else len(cells)))


def fall_sideways(ctx, row):
    from .falling import land, settle
    from .movement_paths import forced_steps
    from .save_context import pick
    from .typed_executor import _save_each, run_effects

    engine, actor, size = ctx.engine, ctx.actor, ctx.engine.grid.square_size_ft
    roads = _roads(engine, actor, row["most_ft"])
    told = {name: f"{name}: {len(cells) * size} feet" + "".join(f", {foe.display_name} after {before * size}" for before, foe in met)
            for name, (cells, met) in roads.items()}
    best = max(roads, key=lambda name: _gain(engine, *roads[name], row.get("thing")), default=None)
    if not (chosen := best and pick(engine, actor, "way_down", ctx.action.display_name, list(roads), labels=told, subject=actor,
                                    preferred=[best], intent=ctx.intent, prompt="Which way is down?")):
        return
    cells, met = roads[chosen[0]]
    friends = [other for other in engine.state.actors.values() if other.active and other not in [foe for _, foe in met]]
    start, fallen, struck = 0, len(cells), None

    def drop(to):  # it falls on to there, past those who stepped aside
        if row.get("thing"):
            return
        forced_steps(engine, actor, cells[start:to], ctx.source, ctx.intent, to - start, source_actor_id=actor.entity_id, through=friends)

    for before, foe in met:
        drop(before)
        start, failed = before, []
        engine._typed_trigger_damage = before * size
        _save_each(ctx, {"type": "save", "ability": "dex", "dc": "technique_save_dc", "on_fail": [], "on_success": []}, [foe], failed)
        if failed:
            run_effects(failed[0], row["struck"])
            fallen, struck = before, foe
            break
        friends.append(foe)
    else:
        drop(len(cells))
    if not row.get("thing") and actor.active:
        land(engine, actor, fallen * size, ctx.source, ctx.intent, upright=struck is not None, sideways=True)
        settle(engine, ctx.source, ctx.intent)


def outlook(engine, actor, row):
    """What a computer weighs: [(enemy, damage, its chance to be hit)] on the best road, and the damage it does itself."""
    roads = _roads(engine, actor, row["most_ft"])
    if not roads:
        return {}
    cells, met = max(roads.values(), key=lambda road: _gain(engine, *road, row.get("thing")))
    return {"falls": {"met": [(foe.entity_id, _pain(engine, before), .5 ** n) for n, (before, foe) in enumerate(met, 1)],
                      "own": 0 if row.get("thing") else _pain(engine, met[0][0] if met else len(cells))}}
