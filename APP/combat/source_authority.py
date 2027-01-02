"""What one creature's own level is, and the conditions that end with the scene."""
from .realm_bands import rank


def scene_conditions_end(engine):
    """Remove only explicitly scene-bound conditions before the terminal event."""
    for holder in list(engine.state.actors.values()):
        for key, condition in list(holder.conditions.items()):
            data = condition.data or {}
            original = next((data[k] for k in ("condition", "model") if isinstance(data.get(k), dict)), {})
            if data.get("ends_with_scene") == 1 or (original.get("data") or {}).get("ends_with_scene") == 1:
                if data.get("on_expire"):  # a state that lasts the scene does what it delayed when the scene ends
                    from .typed_executor import expired
                    expired(engine, holder, condition)
                engine._remove_condition_instance(holder, key, "system:scene_end", expected=condition)
        if holder.active and holder.summon:
            from .field_pickups import went_home
            went_home(engine, holder)


def effective_level(engine, actor):
    from .prefight import numbers
    level = int(numbers(engine, actor).get("cl") or 1)
    if level == 1 and actor.summon:  # a servant that has no attack prints no level: it is its summoner's
        level = int(numbers(engine, engine.state.actors[actor.summon["owner"]]).get("cl") or 1)
    if engine.state.zones:
        from .formation_people import bonus
        level += bonus(engine, actor, level)
    for condition in actor.conditions.values():
        if climbs := ((condition.data or {}).get("rule") or {}).get("gap_levels"):  # {"mark", "each"}: so many levels for each such mark of its own on it
            from .mark_limits import count
            level += climbs["each"] * count(engine, actor, actor, climbs["mark"])
    return level


def damage_multiplier(dealer_level, target_level):
    """The Gap of Cultivation: each realm between them adds the damage once more."""
    return 1 + max(0, rank(dealer_level) - rank(target_level))
