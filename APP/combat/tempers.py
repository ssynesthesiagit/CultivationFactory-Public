"""Live temper modifiers. Each awake source supplies its temper exactly once."""
def rule(name):
    """The temper's line in the book, for the sheet and for the fight."""
    from .living_sources import PATH
    from .status_text import printed_rules
    from .stances import slug
    return printed_rules()[f"{PATH}.temper.{slug(name)}"].partition("\n")[2]


def active(actor):
    return {c.data["temper"] for c in actor.conditions.values() if "temper" in c.data}


def initiative(stock):
    awake = {i["temper"] for i in stock.values() if i["awake"]}
    return 2 * (("Sleepless" in awake) - ("Drowsy" in awake))


def speed(engine, actor):
    held = active(actor)
    result = -5 if "Lame" in held else 0
    if "Eager" in held:
        result += {1: 5, 2: -5}.get(engine.state.round_number, 0)
    if "Timid" in held and engine._has_condition(actor, "frightened"):
        result += 5
    return result


def attack(engine, actor, target, source, ranged):
    from .typed_reactions import current_opportunity_attacker
    from .living_sources import roster
    own, theirs = active(actor), active(target)
    bonus = 0
    if "Proud" in own:
        bonus += (actor.current_hp == actor.maximum_hp) - (actor.current_hp * 2 < actor.maximum_hp)
    if "Shy" in own:
        bonus += 1 if ranged else -1
    if "Jealous" in own and (action := engine.action_catalog.get(source)) and "stock" in action.parameters:
        bonus += 1 if roster(engine, actor)[action.parameters["stock"]]["heart"] else -1
    if "Timid" in own and engine._has_condition(actor, "frightened"):
        bonus -= 1
    if current_opportunity_attacker(engine) == actor.entity_id:
        bonus += ("Twitchy" in own) + ("Twitchy" in theirs)
    if ranged and "Sulky" in theirs:
        near = any(other.active and other is not target and other.team_id == target.team_id
                   and engine._distance_actor_to_actor(target, other) <= 5 for other in engine.state.actors.values())
        bonus += 1 if near else -1
    return bonus


def save(actor, ability, concentration):
    held = active(actor)
    bonus = -int(concentration and "Sleepless" in held)
    if ability == "DEX":
        bonus += ("Skittish" in held) - ("Headstrong" in held)
    if ability == "CON" and "Fussy" in held:
        bonus += 1 if actor.temporary_hp else -1
    return bonus


def hit(engine, actor, target, kind):
    own, theirs = active(actor), active(target)
    bonus = 0
    if "Spiteful" in own and not actor.turn_flags.get("typed_once_turn:spite"):
        actor.turn_flags["typed_once_turn:spite"] = True
        bonus += 1 if target.entity_id in actor.turn_flags.get("hurt_by", ()) else -1
    if kind == "melee":
        if "Ravenous" in own and not actor.turn_flags.get("typed_once_turn:ravenous"):
            actor.turn_flags["typed_once_turn:ravenous"] = True
            bonus += 1
        if "Ravenous" in theirs and target.turn_flags.get("once_per_round:ravenous") != engine.state.round_number:
            target.turn_flags["once_per_round:ravenous"] = engine.state.round_number
            bonus += 1
    return bonus


def reduction(engine, target, kind):
    if kind in ("FIRE", "COLD") and "Cold-blooded" in active(target):
        key = "once_per_round:" + kind
        if target.turn_flags.get(key) != engine.state.round_number:
            target.turn_flags[key] = engine.state.round_number
            return 2 if kind == "COLD" else -2
    return 0
