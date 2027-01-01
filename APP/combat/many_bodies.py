"""A creature that is many small ones: it loses bodies, not Hit Points.

A state's rule  "swarm": {"of": 20, "pool": "resource:item.a_coat", "size": "Large", "critical": 2, "area": 5, "saved": 2}
One body is that part of its maximum Hit Points. It has as many as its Hit Points make up, never more than the pool holds,
and every one that dies is taken from the pool. An attack that hits kills one (``critical`` on a Critical Hit), an area ``area``
of them or ``saved`` on a successful save, a fall nobody, anything else one; what is added to the same blow is part of it.
It shares its space with everybody, as a called swarm does, and has that size meanwhile."""


def swarm_row(actor):
    return next((rule["swarm"] for held in actor.conditions.values() if (rule := (held.data or {}).get("rule") or {}).get("swarm")), None)


def swarm(actor):
    return (actor.summon or {}).get("swarm") or swarm_row(actor)


def alive(actor, row=None):
    row = row or swarm_row(actor)
    return min(actor.resources[row["pool"]], -(-actor.current_hp * row["of"] // actor.maximum_hp)) if row else 1


def within_reach(engine, actor):
    """How many bodies it has, or would have if it took the form one of its own abilities offers."""
    return alive(actor, swarm_row(actor) or next(
        (rule["swarm"] for key in actor.action_ids for effect in engine.action_catalog[key].parameters.get("typed", {}).get("effects") or ()
         if (rule := effect.get("rule") or {}).get("swarm")), None))


def _same_blow(engine, target, actor_id):
    """Whether this damage is added to a blow that has killed already: a save an attack brings with it is part of that attack."""
    blows = ("ATTACK_ROLLED", "INTENT_ACCEPTED", "TURN_STARTED", "MOVEMENT_COMMITTED", *(() if engine.damage_context() else ("SAVE_ROLLED",)))
    for event in reversed(engine.events):
        if event.event_type in blows:
            return False
        if event.event_type == "DAMAGE_COMMITTED" and target.entity_id in event.target_ids and event.payload["hp_damage"] and event.actor_id == actor_id:
            return True
    return False


def _deaths(engine, target, row, source, actor_id):
    from .damage_context import AREA, FALLING, LASTING, frame
    from .save_context import damage_save
    from .typed_reactions import _typed

    hazard = frame(engine)["hazard"]
    if hazard == FALLING or _same_blow(engine, target, actor_id):
        return 0
    if attack := engine.damage_context():
        return row["critical"] if attack.critical else 1
    save = damage_save(engine, target.entity_id, source)
    if hazard == AREA or save and save.area or hazard != LASTING and (_typed(engine, source).get("area") or {}).get("size_ft"):
        return row["saved"] if save and not save.failed else row["area"]
    return 1


def struck(engine, target, source, actor_id):
    """The Hit Points that go with the bodies this damage kills."""
    row, before = swarm_row(target), alive(target)
    dead = min(before, _deaths(engine, target, row, source, actor_id))
    if not dead:
        return 0
    engine._spend_resource(target, row["pool"], dead, source)
    return target.current_hp - (before - dead) * target.maximum_hp // row["of"]
