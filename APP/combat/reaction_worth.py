"""Auto's judgement over the one Reaction of a round: is an answer worth it now, or is it better kept?

``choose`` takes the answers possible at one moment and returns the one to use, or None to keep the Reaction. It does not know
who asks: a player's fighter on Auto and a computer fighter are judged alike. Worth is counted as in combat/ai_worth.py (LIFE =
one creature taken out of the fight): the harm an answer does, the harm it spares, what it costs. An answer that keeps its
owner standing is worth a whole life. What is kept is weighed by how likely its moment still comes before the Reaction is back.
Only what the fighter perceives counts.
"""
from __future__ import annotations

from .ai_worth import CALLED_HIT, CONTROL, FOE_TURN, LIFE, Worth, effect_worth
from .relations import ALLY, ENEMY, relation
from .typed_amounts import average_amount

# How likely one enemy's turn brings the moment of an answer: measured over fights between computer fighters.
_CHANCE = {**dict.fromkeys((
    "damaged", "moved", "enters_range", "leaves_reach", "leaves_space", "technique_used", "technique_targets", "save", "save_forced",
    "creature_acts", "creature_acted", "creature_d20", "creature_save_failed", "creature_save_succeeded", "creature_turn_start",
    "ally_turn_start", "ally_damaged", "damage_reduction", "damage_soak"), 0.4), **dict.fromkeys((
    "attacked", "hit", "missed", "hit_ac", "creature_hit", "ally_attacked", "ally_hit", "ally_missed",
    "save_rescue"), 0.15), "opportunity": 0.02}
_SELDOM = 0.08
# One blow, in the order its answers are asked; a later one can still come to the same blow.
_BLOW = {"attacked": 0, "hit": 1, "hit_ac": 1, "damaged": 2, "damage_reduction": 2, "damage_soak": 2, "drop_to_zero": 3}
_WHOLE = {"immunity", "avert_hit", "negate_attack", "counter_technique", "fail_act", "redirect_attack", "redirect_hit",
          "redirect_damage_to_self", "set_outcome"}
# The moments when harm is on its way; at any other an answer spares nothing.
_HARM = {*_BLOW, "critical_hit", "save", "save_rescue", "save_forced", "d20_rewrite", "creature_d20", "creature_acts", "technique_used",
         "technique_targets", "condition_gained", "before_area_save", "creature_save_failed"}
_HALF = {"resistance", "half_damage"}


def _kind(row):
    return row["kind"] if row.get("block", "generic") == "generic" else row["block"]


def _life(creature):
    return max(1, creature.current_hp + creature.temporary_hp)


def _loss(creature, damage):
    return Worth._share(damage, _life(creature), creature.maximum_hp)


def _points(row, blow):
    """The points a soak spends on that blow."""
    return min(row["max_spend"], -(-2 * blow // (row["die"] + 1)))


def _steps(effects, chance=1):
    """Every effect with the chance that it happens: what waits for a failed save or a won contest comes half the time."""
    for effect in effects:
        yield effect, chance
        yield from _steps(effect.get("effects") or (), chance)
        if effect["type"] == "choose_effects":
            for option in effect["options"]:
                yield from _steps(option.get("effects") or (), chance)
        yield from _steps(effect.get("on_success" if effect["type"] == "contest_against" else "on_fail") or (), chance / 2)


def _spared(row, friend, blow):
    """(how much of one blow the answer takes off, how much of that is sure, how likely it makes the whole blow miss): no life is
    staked on what dice roll on average."""
    from .typed_reactions import _dice
    kind, numbers = _kind(row), row.get("numbers") or {}
    if row.get("kind") in ("save_charge", "resist_charge"):  # a charged item helps with the save or halves the damage
        return blow / 2, blow / 2, 0
    if kind.removeprefix("ally_") not in _HARM:
        return 0, 0, 0
    if kind in ("hit_ac", "save_rescue", "d20_rewrite"):
        return blow, blow, 0
    if kind in ("damage_reduction", "damage_soak"):
        count, sides = _dice(row["dice"]) if kind == "damage_reduction" else (_points(row, blow), row["die"])
        average = row.get("bonus", 0) + count * (sides + 1) // 2
        return average, average * 3 // 4, 0
    spared = sure = miss = 0
    for effect, chance in _steps(row["effects"]):
        what, part, rolled = effect["type"], 0, False
        if what == "damage_modifier":
            part, rolled = (blow / 2, False) if effect.get("half") else (average_amount(effect, numbers), True)
        elif (what in _WHOLE or "this_save" in effect or what in ("ac_bonus", "attack_modifier") and kind in ("hit", "ally_hit", "save")  # asked only when it turns the roll
              or what in ("prevent_condition", "remove_condition") and kind.endswith("condition_gained")):
            part = blow
        elif what == "hold_at_1hp":
            part = max(0, blow - _life(friend) + 1)
        elif what in _HALF:
            part = blow / 2
        elif what in ("advantage", "disadvantage") and str(effect.get("roll")).startswith("triggering"):
            miss += chance / 4
        elif what in ("ac_bonus", "attack_modifier"):
            miss += chance * average_amount(effect, numbers) / 20
        spared += chance * part
        sure += (part * 3 // 4 if rolled else part) * (chance == 1)
    return spared, sure, min(1, miss)


def _strike(engine, actor, row):
    """The damage of a blow with the fighter's own weapon."""
    from .typed_reactions import _opportunity_action, _opportunity_row, _reaction_strike
    effects = row.get("effects") or ()
    if row["block"] == "opportunity" or any(e["type"] in ("opportunity_attack", "granted_weapon_attack") for e in effects):
        row = _opportunity_row(engine, actor)
        weapon = row and _opportunity_action(engine, actor, row)
    else:
        weapon = _reaction_strike(engine, actor, effects)
    return weapon.parameters.get("expected_damage") or 0 if weapon else 0


def _forms(effects):
    """The effects as they would run: one list for each option of a menu among them."""
    menu = next((e for e in effects if e["type"] == "choose_effects"), {"options": [{"effects": ()}]})
    rest = [e for e in effects if e is not menu]
    return [[*rest, *option["effects"]] for option in menu["options"]]


def worth(engine, actor, row, foe, friend, blow):
    """What the answer is worth against ``foe`` (None: nobody known) for ``friend``, who is about to take ``blow``."""
    from .ai_tactics import renewing
    from .effect_kinds import blow_rolls, fell_short
    from .typed_reactions import _listed_costs, _takes_the_attack, generic_reaction_context
    costs = [(row["resource_id"], _points(row, blow) if "max_spend" in row else row["cost"])] if row.get("resource_id") else [
        (pool, amount) for pool, amount in _listed_costs(row) if pool != "movement"]
    ctx = generic_reaction_context(engine, actor, friend, row, engine._active_intent)
    value = -Worth._cost(actor, costs, actor.resource_maximums, renewing(engine, actor)) if costs else 0
    if _kind(row).endswith("condition_gained"):
        blow = min(blow, _life(friend) - 1)  # a state fells nobody
    spared, sure, miss = _spared(row, friend, blow)
    whole = _loss(friend, blow) + LIFE * (blow >= _life(friend))
    value += miss * whole + (1 - miss) * (_loss(friend, blow) - _loss(friend, blow - spared) + LIFE * (blow - sure < _life(friend) <= blow))
    if row.get("heal_instead"):  # what a made save would still let through heals
        value += Worth._share(min(blow // 2, friend.maximum_hp - friend.current_hp), _life(friend), friend.maximum_hp)
    if _kind(row).startswith("ally_") and (_takes_the_attack(row) or any(e["type"] == "redirect_damage_to_self" for e in row["effects"])):
        value -= _loss(actor, blow) + LIFE * (_life(actor) <= blow)
    turned = blow if any(e["type"] in ("redirect_hit", "redirect_miss") for e in row.get("effects") or ()) else 0  # it strikes another foe
    if foe and (damage := _strike(engine, actor, row) + turned):
        value += CALLED_HIT * Worth._share(damage, _life(foe), foe.maximum_hp)
    effects = [e for e in row.get("effects") or () if e["type"] not in _WHOLE and e["type"] != "hold_at_1hp"]
    if fuller := next((e for e in effects if e["type"] == "maximize"), None):  # what the dice of the blow that landed fell short of
        short = fell_short(blow_rolls(engine, foe), fuller["of_the_blow"])
        return value + _loss(foe, short) + LIFE * (short >= _life(foe))
    ours = [e for e in effects if e.get("applies_to") in ("ally", "allies_in_area")]
    theirs = [e for e in effects if e not in ours]
    does = effect_worth(ctx, actor, friend, {"effects": ours}) if ours else 0
    if foe and theirs:
        does += max(effect_worth(ctx, actor, foe, {"effects": form}) for form in _forms(theirs))
    # A mark, a step, a push: worth a little whatever it costs, never as much as a real answer.
    return max(value + does, CONTROL if row.get("effects") and not spared and not miss else value)


def _to_come(engine, actor):
    """The known enemies that still act before the Reaction is back; the one acting now counts while its Action is unspent."""
    from .target_knowledge import located
    state, order = engine.state, engine.state.initiative_order
    now = order.index(state.current_actor_id) if state.current_actor_id in order else 0
    ahead = [*order[now:], *order[:now]]
    if state.current_actor_id == actor.entity_id:
        ahead = ahead[1:]
    elif not state.actors[ahead[0]].action_available:
        ahead = ahead[1:]
    if actor.entity_id in ahead:
        ahead = ahead[:ahead.index(actor.entity_id)]
    return [foe for foe in map(state.actors.get, ahead) if foe.active and foe.current_hp > 0
            and relation(engine, actor, foe) == ENEMY and located(engine, actor, foe)]


def _friend(engine, actor, row):
    """Whom an answer of that kind will shield: the ally nearest to falling, or its owner."""
    if not _kind(row).startswith("ally_"):
        return actor
    friends = [a for a in engine.state.actors.values() if a is not actor and a.active and a.current_hp > 0 and relation(engine, actor, a) == ALLY]
    return min(friends, key=lambda a: a.current_hp / a.maximum_hp, default=None)


def _better_to_come(engine, actor, now, moment, foe, shielded, blow):
    """Whether another answer is likely enough to bring more than ``now`` before the Reaction is back."""
    from .typed_reactions import _answer_ready, _can_react, _can_trigger, _generic_affordable, _holds, _rows, _uses_reaction
    from .typed_executor import bears_mark
    foes = _to_come(engine, actor)
    for block in ("generic", "damage_soak", "damage_reduction", "hit_ac", "save_rescue", "opportunity"):
        for row in _rows(engine, actor.entity_id, block):
            kind = _kind(row)
            if not _uses_reaction(row) or kind.startswith("own_"):
                continue
            mark = row.get("requires_mark")
            able = [f for f in foes if bears_mark(f, actor.entity_id, mark)] if mark else foes
            same_blow = shielded is actor and moment in _BLOW and _BLOW.get(kind, 0) > _BLOW[moment]
            friend = _friend(engine, actor, row)
            if friend is None or not able and not same_blow:
                continue
            if block == "generic":
                if not _can_trigger(engine, actor, row) or not _generic_affordable(engine, actor, row):
                    continue
            elif not _can_react(engine, actor, row) or row.get("resource_id") and not _holds(engine, actor, row["resource_id"], row.get("cost") or 1):
                continue
            if able:
                struck, chance = _usual(friend), _CHANCE.get(kind, _SELDOM)
                if kind in ("drop_to_zero", "ally_drop_to_zero"):  # only a blow that fells
                    struck, chance = _life(friend), _CHANCE["damaged"] * min(1, struck / _life(friend)) ** 3
                if (1 - (1 - chance) ** len(able)) * worth(engine, actor, row, able[0], friend, struck) > now:
                    return True
            if same_blow and (blow >= _life(actor) if kind == "drop_to_zero" else
                              _answer_ready(engine, actor, foe, row, _BLOW[moment], {"ranged": None, "pending": blow})):
                if (CALLED_HIT if moment == "attacked" else 1) * worth(engine, actor, row, foe, actor, blow) > now:
                    return True
    return False


def _usual(friend):
    return int(FOE_TURN * friend.maximum_hp)


def _facts(engine, actor, event):
    """Who is answered, who is shielded and the blow on its way: the damage or the technique declared, else the usual blow."""
    actors, pending = engine.state.actors, getattr(engine, "_typed_pending_technique", None)
    other, friend = actors.get(event.get("actor_id")), actors.get(event.get("target_id")) or actor
    foe = next((a for a in (other, friend) if a and relation(engine, actor, a) == ENEMY), None)
    if relation(engine, actor, friend) != ALLY:
        friend = actor
    declared = pending["context"].action.parameters.get("expected_damage") if foe and pending and pending["actor"] == foe.entity_id else 0
    return foe, friend, event.get("damage_amount") or declared or _usual(friend)


def choose(engine, actor, answers, event):
    """The one of the possible ``answers`` to use now, or None to keep the Reaction. ``event`` says what happened: actor_id,
    target_id and damage_amount, as far as they are known."""
    facts = _facts(engine, actor, event)
    now, _place, row = max((worth(engine, actor, row, *facts), -place, row) for place, row in enumerate(answers))
    return row if now >= 0 and not _better_to_come(engine, actor, now, _kind(row), *facts) else None
