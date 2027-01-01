"""What one creature's own level is, and the conditions that end with the scene."""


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
    if engine.state.zones:
        from .formation_people import bonus
        level += bonus(engine, actor)
    return level


def damage_multiplier(dealer_level, target_level):
    return 2 if dealer_level - target_level >= 3 else 1
