"""What a question about a moment says: what happened, what it does to the reactor if they pass, and what each answer does
now; and what the list of a fighter's reactions says: the price and the moment of each. Every sentence is finished here,
with the numbers as they stand; the page words nothing itself. Nothing is rolled."""
from __future__ import annotations

import re
from typing import Any

STEPS = {"ATTACK_DECLARED": 0, "ATTACK_ROLLED_BEFORE_DAMAGE": 1, "ATTACK_HIT_BEFORE_DAMAGE": 1, "DAMAGE_APPLICATION": 2}
_CUTS = ("damage_modifier", "defer_damage")
_HALVES = ("half_damage", "resistance")
_UNSAID = ("response_use", "state", "spend_mark", "paid_option", "on_event")  # bookkeeping, or an answer of its own
# The moment of a reaction whose text names none, by what it answers (combat/reaction_triggers.py); "you" are its owner.
_WHEN = {
    "attacked": "you are attacked", "hit": "you are hit", "missed": "an attack misses you", "damaged": "you take damage",
    "hit_ac": "you are hit", "damage_reduction": "you take damage", "damage_soak": "you take damage", "critical_hit": "you take a critical hit",
    "ally_attacked": "an ally is attacked", "ally_hit": "an ally is hit", "ally_missed": "an attack misses an ally",
    "ally_damaged": "an ally takes damage", "ally_critical_hit": "an ally takes a critical hit", "opportunity": "a foe leaves your reach",
    "drop_to_zero": "you would drop to 0 HP", "ally_drop_to_zero": "an ally would drop to 0 HP", "any_drop_to_zero": "a creature drops to 0 HP",
    "bloodied": "you drop to half your HP", "aimed": "you aim an attack", "own_hit": "you hit", "follow_up_misses": "your follow-up misses",
    "own_kill": "you drop a foe", "damage_landed": "you deal damage", "damage_reduced": "you reduce damage", "creature_hit": "a creature near you hits",
    "save": "you make a saving throw", "save_forced": "you have to make a saving throw", "own_save_succeeded": "you succeed on a saving throw",
    "save_rescue": "you fail a saving throw", "creature_save_failed": "a creature fails a saving throw",
    "creature_save_succeeded": "a creature succeeds on a saving throw", "creature_d20": "a creature rolls a d20",
    "creature_nat": "a creature rolls a 1 or a 20", "own_d20_fail": "you fail a roll", "roll_raised": "a roll is raised", "roll_lowered": "a roll is lowered",
    "death_save_failed": "you fail a death saving throw", "strength_contest_failed": "a creature fails a Strength check against you",
    "technique_targets": "a technique targets you", "technique_used": "a creature uses a technique", "technique_paid": "you pay for a technique",
    "technique_free": "you use a technique for free", "technique_countered": "you counter a technique", "pattern_unwoven": "you unweave a pattern",
    "reaction_used": "a creature uses its Reaction", "own_ability": "you use the ability it belongs to", "own_action": "you take an action",
    "weapon_method": "you use a weapon method", "creature_acts": "a creature begins to act", "creature_acted": "a creature has acted",
    "paid": "you spend points", "pool_raised": "one of your pools rises", "cp_restored": "points are restored", "before_recovery": "points would be restored",
    "moved": "a creature moves", "enters_range": "a creature comes near", "leaves_reach": "a foe leaves your reach", "left_reach": "you leave a foe's reach",
    "entered_reach": "a foe enters your reach", "moves_in_reach": "a foe moves within your reach", "leaves_space": "a creature leaves its place",
    "line_crossed": "a creature crosses your line", "enters_hazard": "a creature enters a hazard", "displaced": "you are moved",
    "teleported": "a creature teleports", "teleported_another": "you teleport another creature", "forced_moved": "a creature is moved against its will",
    "ally_forced_moved": "an ally is moved against its will", "push_stopped": "a push is stopped", "collided": "a creature collides",
    "starts_falling": "a creature starts to fall", "descends": "a creature descends", "stood_up": "a creature stands up",
    "condition_gained": "you would gain a condition", "ally_condition_gained": "an ally would gain a condition", "effect_ended": "an effect ends",
    "healed": "a creature is healed", "temp_hp_gained": "a creature gains Temporary HP", "became_hidden": "a creature hides", "emerged": "a creature appears",
    "mark_applied": "you place a mark", "mark_removed": "a mark is removed", "spend_mark": "you spend a mark", "delivered": "it is delivered",
    "grapple_failed": "a Grapple fails", "ally_grapple_succeeded": "an ally grapples a foe", "escaped": "a creature escapes a hold",
    "losing_concentration": "you would lose Concentration", "area_made": "an area appears", "converged": "your areas meet",
    "structure_damaged": "a structure is damaged", "structure_would_break": "a structure would break", "structure_destroyed": "a structure breaks",
    "object_would_break": "an object would break", "bound_object_broken": "your bound object breaks", "shield_breaking": "your shield would break",
    "cracked": "an item cracks", "would_crack": "an item would crack", "trap_triggered": "a trap is triggered", "ruin_backlash": "your ruin strikes back",
    "initiative": "Initiative is rolled", "own_turn_start": "your turn starts", "turn_start": "a turn starts", "ally_turn_start": "an ally's turn starts",
    "creature_turn_start": "a creature's turn starts", "turn_end": "a turn ends", "on_release": "an ally releases a charge",
    "save_charge": "a creature beside you fails a saving throw", "resist_charge": "a creature beside you takes damage",
    "charged_weapons": "a foe takes up your charged weapon",
}
_ROLLS = {"save": "a saving throw", "attack": "an attack roll", "check": "an ability check", "death_save": "a death saving throw"}
_ROLLER = {"self": "you", "ally": "an ally", "team": "you or an ally", "enemy": "a foe", "spirit": "your spirit", "beast_ally": "your beast"}
_NOT_TOLD = re.compile(r"(?:Ability Increase|Restriction|Requirement|Requires|Saving Throw|Passive)\b|.{0,30}$", re.I)  # lines that tell no effect
_WHO = "{who}"  # stands for the other creature while the clauses are joined, so that its name keeps its capital


def name(engine: Any, reader: Any, actor: Any) -> str:
    """A creature as the reactor's player may know it."""
    from .target_knowledge import located

    if actor is reader:
        return "you"
    return actor.display_name if actor.team_id == reader.team_id or located(engine, reader, actor) else "a creature"


def uses(engine: Any, reader: Any, actor: Any, action: str | None, targets: list[Any]) -> str:
    """"Ash Hound uses Ember Breath on you": who, what and on whom, if it is aimed at anybody else."""
    by = name(engine, reader, actor)
    whom = [name(engine, reader, one) for one in targets if one is not None and one is not actor]
    return f"{by[:1].upper() + by[1:]} uses {action or 'an ability'}" + (f" on {', '.join(whom)}" if whom else "")


def average(count: int, sides: int, bonus: int = 0) -> str:
    """What the dice show on average; a single die falls between two numbers."""
    low = count * (sides + 1) // 2 + bonus
    return f"{low} or {low + 1}" if count == 1 and not sides % 2 else str(low)


def _dice(count: int, sides: int, bonus: int = 0) -> str:
    return f"{count}d{sides}" + (f" {'+' if bonus > 0 else '-'} {abs(bonus)}" if bonus else "")


def _less(terms: list[tuple[int, int, int]], what: str) -> str:
    """ "3d6 + 3 less, 13 on average." """
    bonus, dice = sum(term[2] for term in terms), [term[:2] for term in terms if term[0] and term[1] > 1]
    if not dice:
        return "No damage." if bonus > 999 else f"{bonus} {what}."
    if len(dice) == 1:
        return f"{_dice(*dice[0], bonus)} {what}, {average(*dice[0], bonus)} on average."
    shown = " + ".join(_dice(*one) for one in dice) + (f" + {bonus}" if bonus else "")
    return f"{shown} {what}, {sum(count * (sides + 1) // 2 for count, sides in dice) + bonus} on average."


def _needed(armor: int, bonus: int, critical: int = 20) -> str:
    """What the d20 has to show against this Armor Class."""
    least = armor - bonus
    return "on anything but a 1" if least <= 2 else f"on {'an' if least in (8, 11, 18) else 'a'} {least} or more" if least < critical \
        else f"only on a {critical}{' or more' if critical < 20 else ''}"


def _armor(m: Any, more: int, me: Any) -> str:
    """So much more Armor Class against the attack of this moment."""
    whose = "" if m.target is me else f"{m.target.display_name}: "
    if m.checkpoint == "ATTACK_DECLARED":
        armor = _armor_class(m) + more
        return f"{whose}Armor Class {armor} against this attack: it hits {_needed(armor, m.spec['attack_bonus'], m.threshold)}."
    total, _natural, armor = _roll(m)
    return f"{whose}Armor Class {armor + more} against the {total}: it {'still hits' if total >= armor + more else 'misses'}."


def _armor_class(m: Any) -> int:
    return m.engine._attack_defense(m.attacker, m.target, m.spec, m.spec.get("source_definition_id"))[1]


def _roll(m: Any) -> tuple[int, int, int]:
    return getattr(m, "rolled", None) or (m.total, m.natural, m.effective_ac)


def price(row: dict[str, Any]) -> str:
    """What using the row costs besides the Reaction."""
    from .decision_text import costs_text, resource_name
    from .typed_reactions import _listed_costs

    if row["block"] == "damage_soak":
        return f"1 to {row['max_spend']} {resource_name(row['resource_id'], 2)}"
    costs = [{"resource_id": row["resource_id"], "amount": row["cost"]}] if row.get("cost") else _listed_costs(row)
    marks = [row["spend_mark"]] if row.get("spend_mark") else [effect["mark"] for effect in row.get("effects") or ()
                                                               if isinstance(effect, dict) and effect.get("type") == "spend_mark" and effect.get("mark")]
    return " + ".join(part for part in (costs_text(costs), *(f"the {mark}" for mark in dict.fromkeys(marks))) if part)


def when(rows: list[dict[str, Any]], printed: str) -> str:
    """The moment of an ability's reaction in one line: as its own text names it, else by what its rows answer."""
    if printed:
        said = printed.strip().rstrip(".")
        return said[:1].upper() + said[1:]
    told = list(dict.fromkeys(_moment(row) for row in rows))
    return "When " + (", ".join(told[:-1]) + " or " + told[-1] if len(told) > 1 else told[0]) if told else ""


def _moment(row: dict[str, Any]) -> str:
    if row["block"] != "d20_rewrite":
        kind = row["event"] if row["block"] == "on_event" else row["kind"] if row["block"] in ("generic", "path_rider") else row["block"]
        return " or ".join(_WHEN.get(one, "") for one in ([kind] if isinstance(kind, str) else kind))
    who, at = _ROLLER.get(row["who"], "a creature"), row["when"]
    rolls = "a d20" if len(row["rolls"]) > 2 else " or ".join(_ROLLS[roll] for roll in row["rolls"])
    if at == "hit":
        return "an attack hits you"
    if at == "natural":
        return f"{who} {'roll' if who == 'you' else 'rolls'} a {20 if row['who'] == 'enemy' else '1 or a 20' if who == 'a creature' else 1}"
    if at in ("before", "can_crit") or who == "a creature" or len(row["rolls"]) > 2:
        return f"{who} {'roll' if who == 'you' else 'rolls'} {rolls}" if len(row["rolls"]) > 2 else f"{who} {'make' if who == 'you' else 'makes'} {rolls}"
    well = (at in ("good", "hits")) == (row["who"] != "enemy")
    return f"{who} {'succeed' if well else 'fail'}{'' if who == 'you' else 's'} on {rolls}" if well else f"{who} fail{'' if who == 'you' else 's'} {rolls}"


def printed(rules: str, answer: str) -> str:
    """What the ability's own text says about this answer: the line of its option, else the first of its lines that tells an
    effect; its first sentences, the rest stands under its rules."""
    from .decision_text import effect_lines, plain

    lines = [line.removeprefix("- ") for line in plain(rules).splitlines()]
    option = re.escape(answer.split(" (")[0].rpartition(" — ")[2])
    own = next((line[head.end():] for line in lines if (head := re.match(rf"{option}[^:(]*(\([^)]*\))?[^:(]*:\s*", line, re.I))), "")
    told = own or next((line for line in effect_lines("\n".join(lines)) if not line.endswith(":") and not _NOT_TOLD.match(line)), "")
    short = ""
    for sentence in re.split(r"(?<=[.!]) ", told):
        if short and len(short) + len(sentence) > 200:
            break
        short += (" " if short else "") + sentence
    return short


def _roll_change(m: Any, row: dict[str, Any], me: Any) -> str:
    """What a row does to the d20 of this moment."""
    from .d20_rewrite import _signed

    op, friend = row["op"], m.roller.team_id == me.team_id
    if op in ("none", "higher", "plain") or row.get("branches"):
        return ""
    if op == "succeed":
        return f"The roll {'succeeds' if friend else 'fails'} instead."
    if op == "set":
        value = row.get("value")
        return f"The die becomes a {value}." if isinstance(value, int) else f"The die becomes a {20 if friend else 1}." if value is None and not row.get("stored") else ""
    count, sides = row.get("dice") or (0, 0)
    bonus = abs(_signed(m.engine, row, me, m.roller, m.roll, 0))
    more = _less([(count, sides, bonus)], "more" if friend and op != "penalty" else "off the roll") if count or bonus else ""
    if op in ("bonus", "penalty"):
        return more
    again = {"advantage": "It is rolled again with Advantage.", "disadvantage": "It is rolled again with Disadvantage.",
             "better": "It is rolled again, and the roll you like better counts."}.get(op, "It is rolled again, and the new roll counts.")
    return f"{again} {more}".strip()


def does(m: Any, answer: Any) -> str:
    """What the answer does here; empty where only the printed rule says it."""
    from .action_text import _join, _outcomes
    from .status_text import printed_rules
    from .typed_reactions import _ac_amount, _amount_terms, _state_effects, soak_dice

    engine, row, me = m.engine, answer.row, answer.reactor
    if answer.does:
        return answer.does
    block = row["block"]
    if block == "damage_soak":
        count, die = soak_dice(engine, me, row)
        return f"{_dice(count, die)} less for each {row.get('unit') or 'Stamina'}: {average(count, die)} on average."
    if block == "damage_reduction":
        from .typed_reactions import _dice as parts

        return _less([(*parts(row["dice"]), row["bonus"])], "less")
    if block == "hit_ac":
        return _armor(m, row["ac"], me)
    if block == "d20_rewrite" and hasattr(m, "roll"):
        return _roll_change(m, row, me)
    if block == "opportunity":
        from .weapon_delivery import own_strike

        strike = own_strike(engine, me, "melee")
        return "One melee attack before it is gone" + (f": {strike.attack_bonus:+d} to hit, {_damage(vars(strike))}." if strike and strike.damage else ".")
    effects = [effect for effect in _state_effects(engine, me, row) if isinstance(effect, dict)]
    kinds = {effect.get("type") for effect in effects}
    said, told = [], set(_UNSAID)
    pending = getattr(m, "pending", None)
    if "hold_at_1hp" in kinds:
        said.append("Only if you would still drop to 0: you stay at 1." if answer.reactor is getattr(m, "target", me) else
                    f"Only if {m.target.display_name} would still drop to 0: they stay at 1.")
        told.add("hold_at_1hp")
    if kinds & set(_HALVES) or any(effect.get("half") for effect in effects if effect.get("type") == "damage_modifier"):
        whose = "You take" if getattr(m, "target", me) is me else f"{m.target.display_name} takes"
        said.append(f"{whose} {pending // 2} instead of {pending}." if pending else f"{whose} half the damage.")
        told |= {*_HALVES, *_CUTS}
    elif cuts := [_amount_terms(engine, me, row, effect) for effect in effects if effect.get("type") in _CUTS]:
        waits = next((effect for effect in effects if effect.get("type") == "defer_damage"), None)
        less = "None of it lands now." if waits and not waits.get("dice") else _less(cuts, "less" if pending else "less damage")
        said.append(less + (f" It comes at the end of {'your' if getattr(m, 'target', me) is me else 'their'} next turn instead." if waits else ""))
        told |= set(_CUTS)
    if hasattr(m, "spec"):
        if more := sum(_ac_amount(engine, me, row, effect, "likely") for effect in effects if effect.get("type") == "ac_bonus"):
            said.append(_armor(m, more, me))
            told.add("ac_bonus")
        if off := [_amount_terms(engine, me, row, effect) for effect in effects if effect.get("type") == "attack_modifier" and effect.get("applies_to") != "self"]:
            said.append(_less(off, "off its roll"))
            told.add("attack_modifier")
    other = next((one for key in ("actor_id", "target_id") if (one := engine.state.actors.get(m.event.get(key))) and one is not me), None)
    who = name(engine, me, other) if other else "you"
    numbers = row.get("numbers") or {}
    def outcomes(some: list[dict[str, Any]]) -> list[str]:
        return [line for line in _outcomes(some, {"numbers": numbers, "brief": True, **row}, who=_WHO if other else who)
                if not line.startswith("Printed ") and "$" not in line]

    rest = [effect for effect in effects if effect.get("type") not in told]
    if lines := outcomes(rest):
        line = _join(lines).replace("your Cultivation Save DC", f"DC {numbers.get('save_dc')}").replace(_WHO, who)
        said.append(line[:1].upper() + line[1:] + ("" if line.endswith(".") else "."))
    if any(effect.get("type") == "save" and not outcomes([*(effect.get("on_fail") or ()), *(effect.get("on_success") or ())]) for effect in rest):
        said.append(printed(printed_rules().get(row["feature_id"], ""), answer.name or str(row.get("name") or "")))  # only the printed rule says what the save decides
    return " ".join(said)


def window(m: Any, me: Any) -> dict[str, Any]:
    """The head of the question: title, what is at stake, and where the reactor's hit points end if they pass."""
    from .relations import ENEMY, relation

    engine, state = m.engine, m.engine.state
    said: dict[str, Any] = {"hp": {"now": me.current_hp, "max": me.maximum_hp}}
    order = state.initiative_order
    if not me.reaction_available:
        from .reaction_spent import sign

        said["spent"] = sign(engine, me)["text"]
    if state.current_actor_id in order:  # whoever has a turn before the reactor's own
        now = order.index(state.current_actor_id) + 1
        before = [key for key in (order[now:] + order[:now]) if key in state.actors]
        before = before[:before.index(me.entity_id)] if me.entity_id in before else before
        said["to_act"] = sum(1 for key in before if state.actors[key].active and relation(engine, me, state.actors[key]) == ENEMY)
    if title := getattr(m, "title", ""):
        said["title"] = title
    cause = m.event.get("action_id") or m.event.get("source_id")
    if m.event.get("actor_id") != me.entity_id and cause in engine.action_catalog:
        said["cause"] = cause  # the page shows its card; of their own ability the reactor knows it
    if (step := STEPS.get(m.checkpoint)) is None or not hasattr(m, "target"):
        return said
    said["step"] = step
    foe, whom = getattr(m, "attacker", None), name(engine, me, m.target)
    if foe is me is m.target:
        whom = "yourself"
    by = name(engine, me, foe) if foe else ""
    By, yours = by[:1].upper() + by[1:], "your" if m.target is me else f"{whom}'s"
    if step == 2:
        from .typed_reactions import _hp_after

        kind = str(m.damage_type or "").capitalize().replace("Untyped", "")
        from .labyrinth import BEAT, beat_name

        source = engine.action_catalog.get(m.source_id)
        named = source.display_name if source else beat_name(engine) if m.source_id == BEAT else ""
        cause = " from ".join(part for part in (named, "" if foe is m.target else by) if part)
        said["title"] = f"{m.pending} damage is coming" + ("" if m.target is me else f" at {whom}")
        said["stakes"] = ", ".join(part for part in (cause[:1].upper() + cause[1:], kind) if part) + "."
        if m.target is me:
            said["hp"]["after"] = max(0, _hp_after(m))
            if me.temporary_hp:
                said["stakes"] += f" Your {me.temporary_hp} Temporary HP go first."
        return said
    art = str(m.spec.get("action_name") or "An attack")
    if step == 0:
        bonus, armor = int(m.spec["attack_bonus"]), _armor_class(m)
        said["title"] = f"{By} {_verb('aim' if m.ranged else 'swing', by)} at {whom}"
        said["stakes"] = f"{art}, {bonus:+d} to hit. Against {yours} Armor Class of {armor} it hits {_needed(armor, bonus, m.threshold)}."
        return said
    total, natural, armor = _roll(m)
    said["title"] = f"{By} {_verb('hit' if total >= armor or natural >= m.threshold else 'miss', by)} {whom}" + (": critical hit" if natural >= m.threshold else "")
    said["stakes"] = f"{art}: {total} against {yours} Armor Class of {armor}." + (f" The damage is not rolled yet: {damage}." if (damage := _damage(m.spec)) else "")
    return said


def _verb(verb: str, who: str) -> str:
    return verb if who == "you" else verb + ("es" if verb.endswith("s") else "s")


def _damage(spec: dict[str, Any]) -> str:
    """The attack's own damage, before it is rolled."""
    dice = spec.get("damage")
    if dice is None:
        return ""
    return f"{_dice(dice.count, dice.sides, dice.modifier)} {str(spec.get('damage_type') or '').capitalize()}".strip() \
        + f", {average(dice.count, dice.sides, dice.modifier)} on average"
