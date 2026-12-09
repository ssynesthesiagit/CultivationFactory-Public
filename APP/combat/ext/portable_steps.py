"""Observed ground route of N feet, priced as movement.

Engine part kept by STRIPALL (2026-12-07). The Combustive Step add-on that
used it is kept read-only in reference/addons/combat/ext/portable_steps.py.
"""


def route(engine, actor, destination, feet=15):
    """Observed ground route, priced as movement rather than a radius or teleport.

Shared by the portable candidate hook and CharacterCombatRuntimeEngine. Hidden
occupants are handled at native contact, without disclosing them in the menu.
"""
    if destination is None or not actor.active:
        return None
    if destination == actor.position:
        return (actor.position,), 0  # "up to" permits staying for the attack rider
    if destination.z != actor.position.z or actor.position.z:
        return None
    from ..flight import route_limits
    budget, edge_limit = route_limits(engine, actor, 'walk', feet)
    if not budget:
        return None
    drag = engine._drag_multiplier(actor)
    from ..creature_passage import geometry
    from ..voluntary_movement import edge_predicate
    from ..posture import walking_extra
    from ..movement_costs import surcharge, walk_edge_surcharge
    occupied, end_blocked, difficult, _ = geometry(engine, actor, observed=True)
    return engine.grid.shortest_path(
        actor.position, destination,
        occupied_cells=occupied, end_blocked_cells=end_blocked,
        difficult_cells=engine._hostile_difficult_cells(actor) | difficult,
        max_cost_ft=budget // drag,
        edge_limit=(lambda a, b: edge_limit(a, b) // drag) if edge_limit else None,
        footprint=engine._footprint(actor),
        extra_step_multiplier=walking_extra(engine, actor),
        extra_step_cost_ft=surcharge(engine, actor),
        edge_surcharge=walk_edge_surcharge(engine, actor),
        edge_allowed=edge_predicate(engine, actor),
    )
