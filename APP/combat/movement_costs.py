"""Pure per-square surcharges shared by walking, flight and granted movement.

Mounted crawling supplies a surcharge; other movement providers may use the
same query without changing Speed or storing a second movement allowance.
"""


def surcharge(engine, actor, mode="walk"):
    from .ext.mounts import mounted_crawling_cost

    value = mounted_crawling_cost(engine, actor, mode)
    if value is None:
        return 0
    if type(value) is not int or value < 0:
        raise ValueError("Movement step surcharges require nonnegative integer feet")
    return value


def elevation_surcharge(engine, actor, previous, destination, mode):
    """Pure additional price for a segment that changes height; level is inert."""
    if previous.z == destination.z:
        return 0
    from .ext.general_combat_riders import elevation_extra
    value = elevation_extra(engine, actor, previous, destination, mode)
    if value is None:
        return 0
    if type(value) is not int or value < 0:
        raise ValueError("Elevation surcharges require nonnegative integer feet")
    return value


def walk_edge_surcharge(engine, actor):
    """Per-edge price callable for a ground walking search (SquareGrid.reachable's and shortest_path's edge_surcharge).

    Every walking search whose cost is spent as movement passes this (flight.reachable, granted movement and the
    portable Combustive Step), so the offered price of an edge equals what the committed step charges. The gate2 step
    loop needs no callable: it prices each committed edge with flight.step_cost, which already includes the same
    swimming term. Forced displacements charge no movement and do not pass it."""
    def price(previous, destination):
        from .swimming import surcharge as swimming_surcharge
        return swimming_surcharge(engine, actor, previous, destination, 'walk')
    return price
