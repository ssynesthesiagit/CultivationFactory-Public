"""Abilities that change a d20 after it is rolled: roll it again, add to it, or succeed instead.

The ability's own data is the whole rule (combat/rules/feature_blocks.d, block "d20_rewrite", one entry in "rules" for
each printed option). Nothing here knows an ability by name. An entry says:

  name             the printed option, shown in the question
  rolls            "save", "attack", "check" (default: saves); "death_save": only death saving throws
  who              whose roll: self, ally, team (self or ally), enemy, any, or a group of the owner's creatures
                   ("beast_ally", "spirit"); for another creature also range_ft and see
                   (or_mark: the range also counts from whatever bears this mark of the owner)
  when             bad (default: a friend's roll failed or a foe's succeeded), hit (an attack roll that hits the owner),
                   hits (the owner's own attack roll, when it hits), natural (a friend's 1, a foe's 20),
                   good (a friend's success, a foe's failure), before (whatever the die shows, which the question does not tell; it
                   never counts as a natural 1 or 20), always (whatever the die shows)
  abilities, skills, against, concentration, own_talent      which rolls qualify; "against" names conditions, causes,
                   an ability's id or "aspect:hunger" for all that comes from one Aspect; or_blast: beside "against", a
                   save against an area that deals one of these damage types
  of               only what these abilities of the owner asked for: ids, tags or the words of event_filters ("shove")
  mode             "ADVANTAGE": only a roll made with it, and one of its two dice is rolled again
  aspect           only a save the owner's own ability of this Aspect forced
  spend_mark       only against a creature that bears this mark of the owner's: whoever rolls, or on the owner's own roll the
                   other creature; the mark is spent
  while            only while the owner is in this named state
  self             a state the owner must be in (the states of combat/event_filters.py: "wielding reach")
  powered          true: only a roll one of the owner's own Qi-powered techniques asked for
  scoped           true: only what the owner's own technique or attack asked for, of a kind its Foundation names
  roller           a state (or several) whoever rolls must be in (the states of combat/event_filters.py: "outdoors", "inside <the owner's
                   area>", ...). With when
                   "hit" and a bonus this is "+2 AC against the creatures that ...", which takes 2 off their attack rolls
  other            a state the other creature must be in, an attack's or check's target or whoever forced the save ("marked"; the
                   states of combat/event_filters.py)
  on_me            only a roll made against the owner: a Search for it
  op               reroll (default), advantage, disadvantage, penalty (what a bonus would add is taken off; a price the roller pays), better (roll again, the owner keeps the die they like),
                   set (a friend's die becomes a 20, a foe's a 1; "value" names another number, "stored" a die the owner
                   rolled and kept, which is offered while it is good for the owner, or the owner's pool that holds a die
                   rolled earlier; "keeps": the kept die isn't used up), succeed (a foe fails), bonus,
                   none (the roll stands; a successful roll is only the moment for "then"), plain (a friend's roll with Disadvantage, or a foe's with Advantage, stands as its first die; with a "bonus" that is added too, and it may be used without Disadvantage)
  low_die          with Advantage only, a die that shows this or less: that one die is rolled again
  weapon           what the weapon of an attack roll is, as "with" of combat/event_filters.py
  under_passive    only a roll that does not beat the owner's passive score in this Dexterity skill
  bonus            what is added, a list of "pb", "key_mod" and numbers; taken off a foe's roll. A reroll may carry one too
  half_if_trained  true: half the bonus when the roller is proficient in the skill it rolls
  twice            true: roll the bonus twice and keep the higher result
  flat_by_cl       a bonus that grows, [[from CL, to CL, amount], ...]
  plus             {state: [amounts]}: more bonus while the owner is in that state
  dice_by_cl       dice added the same way, [[from CL, to CL, count, sides], ...]
  costs            the ways to pay, each {pool: amount}; reaction: it also spends the Reaction
  release          the owner's blessing on the roller that this ends: the roller chooses and it is the roller's Reaction.
                   With range_ft, the blessing of any creature that near to the roller, who then chooses and reacts
  sacrifice        the owner's mark on the roller that this ends, with all its technique put there: the owner chooses
  straight         a reroll leaves out the Disadvantage the roll was made with
  limit, uses      "turn", "round" or "fight" ("target_fight", "target_turn": once for each creature; the latter is not asked about), and how many times (a number or "pb")
  shared           true: every option of the ability spends the same uses
  once, once_group the use it shares with other abilities (typed_reactions._once_left)
  unwilling        the save a foe makes first; its success leaves the roll alone, and what follows is only then "resisted"
  resisted         on a friend's roll: whoever forced it makes the "unwilling" save, and its success leaves only this bonus;
                   on a foe's: its success leaves only these dice, [count, sides]
  counter          the save a foe of the owner's Cultivation Level or higher makes with its Reaction: its success halves the dice
  menu             {"before": "Move"} offers that option early; "options" adds choices after the roll against "other".
  triggering_type  use the matched save condition as "$triggering_type" in what follows
  then             what follows: {"success" | "success_by_5" (that much over the DC) | "natural_20" | "failure" | "always" | "resisted": effect rows;
                   "success_against": [[causes], effect rows]: on a success, only if the roll was against one of these}; their target is
                   whoever rolled, and applies_to "attacker" is who forced the roll. When a foe resists a friend’s rewrite,
                   the effects target that foe and only the outcome effects survive resistance.

An upgrade (combat/factory_compiler.py upgraded) changes such an ability with "plus", which adds to the bonus, and with
"rewrite": any field above, set anew; its "before" leads the always effects, its "then" adds effect rows, and its "plus" {state: [amounts]} adds to the bonus
while the owner is in that state. "for" selects rules by their fields ({"op": "advantage"}); "option" offers a variant first.
"shared": true on an upgrade pays once per activation. "heal_instead": true turns a successful save's damage into healing.

Everything happens between the roll and its result, so whoever asked for the roll only ever sees the final one.
"""
from __future__ import annotations

from path_keys import CORE_IDS
from typing import Any

from .event_filters import widest
from . import blessings
from .reaction_moment import Answer, Moment, roll_store
from .reaction_plan import off, player_decision
from .cultivation_access import cl
from .paid_relocation import activation

BLOCK = "d20_rewrite"
_STORED = "condition:typed.stored_"
_DICE = {"reroll", "advantage", "disadvantage", "better", "set", "plain", "higher"}  # a die is changed once: no reroll of a reroll
_ORDER = {"bonus": 0, "succeed": 2}  # what is certain first, a rare "succeed instead" last
_POOLS = {**CORE_IDS, "focus": "resource:core.martial_focus"}


def compile_rows(spec: dict[str, Any], row: dict[str, Any], numbers: dict[str, Any], record: dict[str, Any]) -> list[dict[str, Any]]:
    """One passive row for each printed option, with the owner's numbers and its upgrades filled in.
    ``substitute`` offers the same rewrite without a Reaction, e.g. ``less: 1`` for a matching stored type."""
    def total(parts: list[Any]) -> int:
        return sum(numbers[part] if part in numbers else int(part) for part in parts)

    from .typed_amounts import effect_flat

    changes = record.get("rewrite") or []
    made = []
    options = [{**rule, **change["option"], "share_payment": change["option"].get("shared")}
               for change in changes if "option" in change for rule in spec["rules"] if change["for"].items() <= rule.items()]
    payment = record.get("substitute")
    if payment:
        for rule in spec["rules"]:
            price, = rule["costs"]
            options.append({**rule, "name": payment["name"], "reaction": False, "optional": True, "where": payment["where"],
                            "costs": [{key: amount - payment["less"] for key, amount in price.items()}], "pay_effects": payment["effects"]})
    for index, rule in enumerate([*options, *spec["rules"]]):
        then = {name: list(effects) for name, effects in (rule.get("then") or {}).items()}
        for change in changes:
            if "option" in change or change.get("for") and not change["for"].items() <= rule.items():
                continue
            if change.get("shared"):
                rule = {**rule, "share_payment": True}
            rule = {**rule, **{name: value for name, value in change.items() if name not in ("then", "plus", "before")}}
            if change.get("before"):
                then.setdefault("always", [])[:0] = change["before"]
            for name, effects in (change.get("then") or {}).items():
                then.setdefault(name, []).extend(effects)
        made.append({**row, "op": "reroll", "rolls": ["save"], "who": "self", "when": "bad",
                     **{name: value for name, value in rule.items() if name != "costs"}, "ways": rule.get("costs") or [{}],
                     "key": f"{row['feature_id']}/{index}", "numbers": numbers, "then": then,
                     "uses": total([rule.get("uses", 1)]),
                     "dice": next((dice for low, high, *dice in rule.get("dice_by_cl") or [] if low <= numbers["cl"] <= high), None),
                     "bonus": effect_flat(rule, numbers) + total([*(rule.get("bonus") or []), *(record.get("plus") or [])]),
                     "bonus_while": [(state, total(parts)) for change in (rule, *changes) for state, parts in (change.get("plus") or {}).items()]})
    return made


def pool_id(actor: Any, name: str) -> str | None:
    """The resource a cost names on this creature: "cp" (its fullest pool), a core pool, an Aspect's or Foundation's own, or a treasure's charges."""
    from .typed_executor import CP_POOLS

    if name == "cp":
        return max((pool for pool in CP_POOLS if actor.resource_maximums.get(pool, 0) > 0),
                   key=lambda pool: actor.resources.get(pool, 0), default=None)
    names = [_POOLS[name]] if name in _POOLS else [f"resource:named.{name}", f"resource:foundation.{name}", f"resource:item.{name}"]
    return next((resource for resource in names if resource in actor.resources), None)


def _price(actor: Any, row: dict[str, Any]) -> list[tuple[str, int]] | None:
    """The first printed way to pay that the creature can afford; None when there is none."""
    for way in row["ways"]:
        price = [(pool_id(actor, name), amount) for name, amount in way.items()]
        if all(pool is not None and actor.resources.get(pool, 0) >= amount for pool, amount in price):
            return price
    return None


def _limit_key(row: dict[str, Any], roller: Any) -> str:
    if row["limit"] in ("turn", "target_turn"):  # cleared as each turn begins
        return f"typed_once_turn:d20:{row['key']}" + (f":{roller.entity_id}" if row["limit"] == "target_turn" else "")
    return f"_round_d20:{row['feature_id'] if row.get('shared') else row['key']}" + (f":{roller.entity_id}" if row["limit"] == "target_fight" else "")


def _used(engine: Any, actor: Any, row: dict[str, Any], roller: Any) -> int:
    spent = int(actor.turn_flags.get(_limit_key(row, roller)) or 0)
    if row["limit"] != "round":
        return spent
    round_number, times = divmod(spent, 10)
    return times if round_number == engine.state.round_number else 0


def _uses(engine: Any, actor: Any, row: dict[str, Any]) -> int:
    """How often the limit allows it: once more where a state of the user grants this very ability an additional Reaction."""
    from .typed_reactions import named_again

    return row["uses"] + named_again(engine, actor, row)


def succeeded(engine: Any, context: dict[str, Any], roll: Any) -> bool | None:
    """How the roll stands now; None when nobody has said what it must reach."""
    settled = engine._typed_roll_outcome.get(roll.actor_id)
    if context["kind"] != "attack" and settled in ("success", "failure"):
        return settled == "success"
    if context["kind"] == "attack":
        from .critical_attacks import hits

        return None if context["ac"] is None else hits(
            int(roll.natural_result), roll.total, context["ac"], (context["spec"] or {}).get("critical_threshold", 20))
    return None if context["dc"] is None else roll.total >= context["dc"]


def _user(engine: Any, row: dict[str, Any], actor: Any, roller: Any) -> Any | None:
    """Whose choice and Reaction it is: the owner's, or that of whoever bears the owner's blessing the row Releases."""
    if not row.get("release"):
        return actor
    near = [who for who in engine.state.actors.values()
            if engine._distance_actor_to_actor(who, roller) <= row["range_ft"]] if row.get("range_ft") else [roller]
    return next((who for who in near if blessings.held(who, row["release"], actor.entity_id)), None)


def _sacrificed(row: dict[str, Any], actor: Any, roller: Any) -> Any | None:
    """The owner's mark on whoever rolls that the row ends."""
    from .typed_executor import mark_condition_id

    held = roller.conditions.values()
    return next((c for c in held if c.source_actor_id == actor.entity_id
                 and c.condition_id == mark_condition_id(row["sacrifice"], actor.entity_id)), None)


def _kept(actor: Any, row: dict[str, Any], friend: bool) -> tuple[str, int] | None:
    """The kept die (its condition and its number) that serves best: the highest for a friend's roll, the lowest for a foe's."""
    dice = [(c.data["stored_die"], c.condition_id) for c in actor.conditions.values() if (c.data or {}).get("stored_die")
            and c.condition_id.startswith(_STORED + row["stored"])] if row.get("stored") else []
    die, name = (max if friend else min)(dice, default=(None, None))
    return name and (name, die)


def held_offer(ctx: Any, name: str, rule: dict[str, Any]) -> dict[str, Any]:
    """A condition offers one change to its bearer's roll. Keep the grantor's numbers until it is used."""
    offer, = compile_rows({"rules": [rule]}, {"feature_id": ctx.source, "name": name, "ask": True}, ctx.numbers, {})
    if die := rule.get("amount"):
        offer["dice"] = list(map(int, die.split("d")))
    return offer


def store_roll(ctx: Any, row: dict[str, Any]) -> None:
    """"Roll a d20 and record the result": kept as a condition until a rule with this "stored" name uses it. ``most_by_cl`` at a
    time; the least telling one makes room for a new one. ``formula``: this number in place of a new roll ("fallen_d20").
    ``every_d20``: each d20 of its keeper shows it from now on (``only_die``).
    ``on`` ("state.blessing" or "mark:Seal"): attach the replacement to that condition for its bearer's roll."""
    from .typed_amounts import by_cl
    from .typed_executor import effect_subjects, mark_condition_id

    engine, actor = ctx.engine, ctx.actor
    if on := row.get("on"):
        bearer, = effect_subjects(ctx, row, harmful=False)
        name = mark_condition_id(on[5:], actor.entity_id) if on.startswith("mark:") else "condition:typed." + on
        held = next(c for c in bearer.conditions.values() if c.condition_id == name and c.source_actor_id == actor.entity_id)
        die = ctx.formula(row["formula"])
        rule = {**row, "op": "set", "value": die, "name": f"{row['label']}: {die}"}
        offer, = compile_rows({"rules": [rule]}, {"feature_id": ctx.source, "optional": True, "ask": True}, ctx.numbers, {})
        engine._update_condition_data(bearer, held, {**held.data, "rewrite": offer}, ctx.source)
        return
    most = by_cl(row["most_by_cl"], ctx.numbers, 1)
    names = [f"{_STORED}{row['name']}.{number}" for number in range(most)]
    held = {c.condition_id: c.data["stored_die"] for c in actor.conditions.values() if c.condition_id in names}
    spot = next((name for name in names if name not in held), None) or min(held, key=lambda name: abs(held[name] - 10.5))
    if row.get("formula"):
        die = ctx.formula(row["formula"])
    else:
        die = engine.roller.raw_d20(modifier=0, actor_id=actor.entity_id, reason="STORED_ROLL", mode="NORMAL").natural_result
        engine.state.roll_counter = engine.roller.counter
    engine._remove_condition(actor, spot, ctx.source)
    engine._apply_condition(actor, spot, ctx.source, actor.entity_id, expires_on=None, data={"label": f"{row['label']}: {die}", "stored_die": die,
                            "every_d20": bool(row.get("every_d20"))})


def only_die(creature: Any) -> int | None:
    """The number each of this creature's d20s shows: a stored die with ``every_d20``. Advantage, a second roll and a number
    put in its place do nothing to it; what is added to the roll counts."""
    return next((c.data["stored_die"] for c in creature.conditions.values() if (c.data or {}).get("every_d20")), None)


def unthrown(engine: Any, request: dict[str, Any]) -> Any | None:
    """The roll of a creature that has its number already; it is never a natural 1 or 20."""
    die = only_die(engine.state.actors[request["actor_id"]])
    return die and engine.roller.raw_d20(**{**request, "mode": "NORMAL"}).model_copy(update={
        "dice": (die,), "total": die + request["modifier"], "natural_result": min(19, max(2, die))})


def _shifted(roll: Any, amount: int) -> Any:
    return roll.model_copy(update={"modifier": roll.modifier + amount, "total": roll.total + amount})


def _signed(engine: Any, row: dict[str, Any], actor: Any, roller: Any, roll: Any, rolled: int | None = None) -> int:
    """What is added to the roll; before its dice are rolled, the most they can give."""
    from .event_filters import _in_state
    from .roll_modifiers import eased

    count, sides = row.get("dice") or (0, 0)
    fixed = row["bonus"]
    if row.get("half_if_trained"):
        from .ability_checks import roll_skill_proficiency

        fixed = fixed // 2 if roll_skill_proficiency(engine, roller, roll) else fixed
    bonus = fixed + (count * sides if rolled is None else rolled) + sum(amount for state, amount in row["bonus_while"] if _in_state(engine, actor, actor, state))
    if row["op"] == "penalty":
        return -bonus
    return bonus if roller.team_id == actor.team_id else eased(engine, roller, -bonus) if rolled is not None else -bonus


def _origin(engine: Any, source_id: Any) -> set[str]:
    """What a roll is against besides its conditions and causes: the ability that asked for it and that ability's Aspect."""
    from .typed_reactions import _aspect, _typed

    ability = str(_typed(engine, source_id).get("source") or source_id)
    aspect = _aspect(ability).rpartition(".")[2]
    return {ability, "aspect:" + aspect} if aspect else {ability}


def _blast(engine: Any, row: dict[str, Any], context: dict[str, Any]) -> bool:
    """Whether the save is against an area that deals one of the row's ``or_blast`` damage types."""
    from .objects import technique_damage_row
    from .typed_reactions import _typed

    typed = _typed(engine, context["source_id"])
    dealt = technique_damage_row(typed.get("effects")) if row.get("or_blast") and (typed.get("area") or {}).get("size_ft") else None
    return bool(dealt and set(row["or_blast"]) & set(dealt.get("damage_types") or ()))


def _marked(engine: Any, actor: Any, row: dict[str, Any], roller: Any, context: dict[str, Any]) -> Any | None:
    """The creature whose mark this use spends; with ``mark_near_ft`` another ally of the roller within that many feet of it."""
    from .typed_executor import bears_mark

    if row.get("mark_near_ft"):
        return next((one for one in engine.state.actors.values() if one is not roller and one.active and one.team_id == roller.team_id
                     and engine._distance_actor_to_actor(one, roller) <= row["mark_near_ft"] and bears_mark(one, actor.entity_id, row["spend_mark"])), None)
    return next((one for one in (roller, *(engine.state.actors.get(context[key]) for key in ("source_actor_id", "target_id")))
                 if one is not None and bears_mark(one, actor.entity_id, row["spend_mark"])), None)


def _qualifies(engine: Any, actor: Any, row: dict[str, Any], roller: Any, context: dict[str, Any], roll: Any) -> bool:
    """Whether the printed text lets this creature change this roll now.
    ``except_against`` excludes saves with their own price, e.g. ["petrified"]."""
    from . import concentration, event_filters, stealth
    from .action_geometry import gap_ft
    from .activation_settlement import profile
    from .gate2_engine import SYSTEM_CONCENTRATION
    from .typed_executor import active
    from .typed_reactions import _can_react, _once_used, _typed

    own, friend = roller is actor, roller.team_id == actor.team_id
    if not actor.active or actor.life_state in ("DYING", "STABLE"):
        return False
    if not event_filters._related(engine, actor, roller, row["who"]):
        return False
    if row.get("heal_instead") and not context["save_damage_at_stake"]:
        return False
    if row.get("abilities") and str(context["ability"] or "").upper()[:3] not in row["abilities"]:
        return False
    if row.get("except_against") and set(row["except_against"]) & set(context["named"]):
        return False
    if row.get("skills") and context["kind"] == "check" and str(context["skill"] or "").lower() not in row["skills"]:
        return False
    source = _typed(engine, context["source_id"])
    if row.get("where") and not event_filters.fits(engine, actor, row["where"], {"subject": roller, "typed": source}):
        return False
    if row.get("against") and not set(row["against"]) & {  # what is at stake for a save, whatever an attack can bring, and where either comes from
            *context["named"], *_origin(engine, context["source_id"]),
            *(_origin(engine, getattr(engine, "_active_action_source_id", None)) if context["source_id"] == SYSTEM_CONCENTRATION else ()), *(event_filters.brings(source) if context["kind"] == "attack" else ())} \
            and not _blast(engine, row, context):
        return False
    if row.get("of") and not (context["source_actor_id"] == actor.entity_id
                              and event_filters._names(source) & set(row["of"])):
        return False
    if row.get("mode") and roll.mode != row["mode"] or row["op"] in ("advantage", "disadvantage") and roll.mode == row["op"].upper():
        return False
    if row.get("while") and active(engine, actor, row["while"]) is None:
        return False
    if row.get("self") and not event_filters._in_state(engine, actor, actor, row["self"]):
        return False
    if row.get("concentration") and not (context["source_id"] == SYSTEM_CONCENTRATION and (
            row["concentration"] is True or any(row["concentration"].lower() in source.lower() for source in concentration.sources(actor)))):
        return False
    if row.get("own_talent") and not (context["source_actor_id"] == actor.entity_id
                                      and len(_origin(engine, context["source_id"])) == 2):  # a talent belongs to an Aspect
        return False
    if row.get("powered"):
        action = engine.action_catalog.get(context["source_id"])
        if context["source_actor_id"] != actor.entity_id or action is None or not profile(engine, actor, action)["qi_powered"]:
            return False
    if row.get("aspect") and not (context["source_actor_id"] == actor.entity_id
                                  and source.get("aspect") == row["aspect"]):
        return False
    if row.get("spend_mark") and _marked(engine, actor, row, roller, context) is None:
        return False
    if row.get("scoped") and not (context["source_actor_id"] == actor.entity_id
                                  and event_filters.in_scope(engine, actor, source)):
        return False
    if row.get("roller") and not all(event_filters._in_state(engine, actor, roller, state) for state in (
            [row["roller"]] if isinstance(row["roller"], str) else row["roller"])):
        return False
    if row.get("on_me") and context["target_id"] != actor.entity_id:
        return False
    user = _user(engine, row, actor, roller)
    if user is None or row.get("sacrifice") and _sacrificed(row, actor, roller) is None:
        return False
    if row.get("once") and _once_used(engine, actor, row):
        return False
    if row.get("other"):
        other = engine.state.actors.get(context["source_actor_id" if context["kind"] == "save" else "target_id"])
        if other is None or not event_filters._in_state(engine, actor, other, row["other"]):
            return False
    if row.get("weapon") and not event_filters.suits(_typed(engine, context["source_id"]), set(row["weapon"])):
        return False
    if row.get("low_die") and (roll.mode != "ADVANTAGE" or min(*roll.dice, *roll.discarded) > row["low_die"]):
        return False
    if row.get("under_passive"):
        from .ability_checks import ordinary_check_bonus, passive_score

        if roll.total > passive_score(ordinary_check_bonus(engine, actor, "DEX", row["under_passive"], numbers=row["numbers"]) or 0):
            return False
    result = succeeded(engine, context, roll)
    if row["op"] == "none":
        if not result:
            return False
    elif row["when"] == "below_value":
        if roll.natural_result >= row["value"]:
            return False
    elif row.get("choose_extreme") and actor.entity_id in (getattr(engine, "typed_ask_reactors", None) or ()):
        pass
    elif row["when"] == "can_crit":
        if not roll.natural_result < (context["spec"] or {}).get("critical_threshold", 20) <= 20:
            return False
    elif row["when"] == "always":
        pass
    elif row["when"] == "natural":
        if roll.natural_result != (1 if friend else 20):
            return False
    elif row["when"] == "hit":
        if context["target_id"] != actor.entity_id or not result:
            return False
    elif row["when"] == "hits":
        if not own or not result:
            return False
    elif row["when"] == "before":
        kept = _kept(actor, row, friend)
        if row.get("stored") and (kept is None or (kept[1] > 10) is not friend):
            return False
    elif result is not (friend if row["when"] == "good" else not friend):
        return False
    if row["op"] == "plain" and not row.get("bonus") and not _hampered(roll, friend):
        return False
    if row.get("limit") and _used(engine, actor, row, roller) >= _uses(engine, actor, row):
        return False
    if not own and row.get("range_ft") and user is actor and gap_ft(engine, actor, roller, row.get("or_mark")) > widest(engine, actor, row, "range_ft"):
        return False
    if not own and row.get("see") and not (row.get("choose_extreme") and context.get("target_id") == actor.entity_id) and not stealth.sees(engine, actor, roller):
        return False
    return not row.get("reaction") or _can_react(engine, user, row)


def _matters(engine: Any, actor: Any, row: dict[str, Any], roller: Any, context: dict[str, Any], roll: Any, open_rows: list) -> bool:
    """Whether a fixed change turns the outcome, alone or together with the others open as well: a paid one with those that cost
    nothing, a free one with every one its owner can pay for, so that the free one comes first and the paid one decides."""
    if row["when"] == "below_value":
        return True
    if row.get("branches"):
        return not row.get("within_die") or context["ac"] - roll.total <= _signed(engine, row, actor, roller, roll)
    if row["op"] not in ("bonus", "plain") and (not row.get("value") or row["when"] in ("before", "always")):
        return True
    changed, now = _changed(engine, actor, row, _signed(engine, row, actor, roller, roll), context, roll), succeeded(engine, context, roll)
    if succeeded(engine, context, changed) is not now:
        return True
    more = sum(_signed(engine, other, owner, roller, roll) for owner, other in open_rows
               if other is not row and other["op"] == "bonus" and (not _paid(other) or not _paid(row) and _price(owner, other) is not None)
               and _qualifies(engine, owner, other, roller, context, roll))
    return bool(more) and succeeded(engine, context, _shifted(changed, more)) is not now


def _paid(row: dict[str, Any]) -> bool:
    return any(row.get(price) for price in ("costs", "reaction", "release", "sacrifice"))


def _worth_it(engine: Any, actor: Any, row: dict[str, Any], roller: Any, context: dict[str, Any], roll: Any) -> bool:
    """The AI keeps what it can use once a fight until someone is hurt, the fight has gone on, or the roll matters more."""
    if row.get("limit") != "fight" or engine.state.round_number >= 2 or context["named"] or roll.natural_result == 20:
        return True
    helped = roller if roller.team_id == actor.team_id else actor
    return helped.current_hp * 10 <= helped.maximum_hp * 9


def _roll_name(engine: Any, context: dict[str, Any]) -> str:
    """What the roll was for: the action's name, else its source id in plain words."""
    source = str(context["source_id"] or "")
    action = engine.action_catalog.get(source) or engine.action_catalog.get(source.rpartition(":")[0])
    if action is not None:
        return action.display_name
    return source.split("#", 1)[0].rsplit(":", 1)[-1].rsplit(".", 1)[-1].replace("_", " ").replace("-", " ").title()


def _about(engine: Any, roller: Any, context: dict[str, Any], roll: Any, hidden: bool = False) -> dict[str, Any]:
    """What a question about this roll tells; ``hidden``: not what the die shows."""
    kind = context["kind"]
    return {"actor_id": context["source_actor_id"] if kind == "save" else roller.entity_id if kind == "attack" else None,
            "target_id": roller.entity_id, "source_id": context["source_id"], "roll_kind": kind, "action_name": _roll_name(engine, context),
            "roll_record_id": roll.roll_id, "roll_roller_id": roller.entity_id, "roll_ability": context["ability"],
            "roll_dc": context["dc"], **({} if hidden else {"roll_natural": roll.natural_result, "roll_total": roll.total}),
            "roll_outcome": {True: "success", False: "failure", None: "unknown"}[None if hidden else succeeded(engine, context, roll)],
            "roll_victim_id": context["target_id"] if kind == "attack" else None}


def _answer(engine: Any, actor: Any, row: dict[str, Any], roller: Any, context: dict[str, Any], roll: Any, price: list[tuple[str, int]]) -> Answer:
    """The option as an answer to the roll; one that is always there ("+2 AC against it") is nobody's choice."""
    uses, friend = row["uses"], roller.team_id == actor.team_id
    left = f" ({uses - _used(engine, actor, row, roller)} of {uses} uses left this fight)" if uses > 1 else ""
    kept = f": {_kept(actor, row, friend)[1]}" if row.get("stored") else ""
    return Answer({**row, "costs": [{"resource_id": pool, "amount": amount} for pool, amount in price]}, _user(engine, row, actor, roller),
                  lambda: not _worth_it(engine, actor, row, roller, context, roll), settled=not player_decision(row), name=row["name"] + kept + left,
                  **({"choose": {"20": "Make it a 20", "1": "Make it a 1"}, "usual": "20" if friend else "1"} if row.get("choose_extreme") else {}))


def _hampered(roll: Any, friend: bool) -> bool:
    return roll.mode == ("DISADVANTAGE" if friend else "ADVANTAGE")


def _changed(engine: Any, actor: Any, row: dict[str, Any], bonus: int, context: dict[str, Any], roll: Any) -> Any:
    op = row["op"]
    if op == "none":
        return roll
    friend = engine.state.actors[roll.actor_id].team_id == actor.team_id
    if row["when"] == "before" and op in ("set", "succeed"):
        die = _kept(actor, row, friend)[1] if row.get("stored") else row.get("value", 10)
        roll = roll.model_copy(update={"natural_result": min(19, max(2, die)), "total": die + roll.modifier})
    if op == "succeed":
        if context["kind"] == "attack":
            threshold = (context["spec"] or {}).get("critical_threshold", 20)
            if friend and roll.natural_result == 1 or not friend and roll.natural_result >= threshold:
                roll = roll.model_copy(update={"natural_result": 2 if friend else 1})
        short = context["ac" if context["kind"] == "attack" else "dc"] - roll.total
        return _shifted(roll, max(0, short) if friend else min(0, short - 1))
    if op == "set" and not row.get("stored") and row["when"] != "before":
        die = row.get("value") or (20 if friend else 1)
        if isinstance(die, str):
            die = actor.resources[pool_id(actor, die)]
        return roll.model_copy(update={"natural_result": die, "total": die + roll.modifier})
    if op == "set":
        return roll
    if op == "higher":
        die = max(roll.dice)
        return roll.model_copy(update={"mode": "ADVANTAGE", "discarded": (min(roll.dice),), "natural_result": die, "total": die + roll.modifier})
    if op == "plain":
        if _hampered(roll, friend):
            roll = roll.model_copy(update={"mode": "NORMAL", "natural_result": roll.dice[0], "total": roll.dice[0] + roll.modifier})
    elif op not in ("bonus", "penalty"):
        mode = op.upper() if op in ("advantage", "disadvantage") else "NORMAL" if row.get("mode") or row.get("low_die") else roll.mode
        if row.get("straight") and mode == "DISADVANTAGE":
            mode = "NORMAL"
        drawn = engine.roller.raw_d20(modifier=roll.modifier, actor_id=roll.actor_id, reason=roll.reason, mode=mode)
        engine.state.roll_counter = engine.roller.counter
        if op != "better" or (drawn.natural_result > roll.natural_result) is friend:
            roll = drawn.model_copy(update={"roll_id": roll.roll_id, "counter_start": roll.counter_start})
    return _shifted(roll, bonus)


def _use(engine: Any, actor: Any, row: dict[str, Any], roller: Any, context: dict[str, Any], roll: Any,
         price: list[tuple[str, int]]) -> Any:
    """Pay for the accepted option and return the roll it leaves."""
    from .history_feed import note
    from .effect_choose_from import picked_options
    from .typed_reactions import _open, _run_generic_effects, _spend_once, generic_reaction_context, roll_adjusted

    source, user = row["feature_id"], _user(engine, row, actor, roller)
    with engine._response_consequence(actor, source, "d20 response"), activation(engine, actor, source):
        if row.get("reaction"):
            _open(engine, row, user, (roller.entity_id,), "D20_REWRITE_ROLL", {"roll_id": roll.roll_id})
        if row.get("release"):
            blessings.end(engine, user, blessings.held(user, row["release"], actor.entity_id))
        if row.get("sacrifice"):
            from .concentration import end_recipient

            held = _sacrificed(row, actor, roller)
            end_recipient(engine, actor, held.source_definition_id, roller, "RELEASED", applied_sequence=held.applied_sequence)
        for pool, amount in price:
            engine._spend_resource(actor, pool, amount, source)
        _spend_once(engine, actor, row)
        if row.get("pay_effects"):
            _run_generic_effects(engine, actor, actor, row, row["pay_effects"])
        if row.get("spend_mark"):
            marked = _marked(engine, actor, row, roller, context)
            if (pair := row.get("paired_spend")) and engine._active_intent and marked is roller:
                from .typed_executor import active
                state = active(engine, marked, pair["state"])
                if state and state.source_actor_id == actor.entity_id:
                    engine._active_intent._shared_answers.update((actor.entity_id + ":" + roll.roll_id, other)
                        for other in pair["answers"] if other != source)
            _run_generic_effects(engine, actor, marked, row,
                                 [{"type": "spend_mark", "mark": row["spend_mark"], "applies_to": "target"}])
        if row.get("limit"):
            times = _used(engine, actor, row, roller) + 1
            actor.turn_flags[_limit_key(row, roller)] = engine.state.round_number * 10 + times if row["limit"] == "round" else times
        if row.get("unwilling") and roller.team_id != actor.team_id:
            dc = row["numbers"]["save_dc"]
            saved = engine._roll_save(roller, row["unwilling"], dc, source)
            if saved.total >= dc:
                note(engine, source, actor, f"{roller.display_name} resists {row['name']} ({saved.total} against DC {dc}).", (roller,))
                if row["then"].get("resisted"):
                    _run_generic_effects(engine, actor, roller, row, row["then"]["resisted"])
                if not row.get("resisted"):
                    return roll
                row = {**row, "dice": row["resisted"]}
        elif row.get("resisted"):
            saved = engine._roll_save(engine.state.actors[context["source_actor_id"]], row["unwilling"], row["numbers"]["save_dc"], source)
            if saved.total >= row["numbers"]["save_dc"]:
                row = {**row, "op": "bonus", "bonus": row["resisted"]}
        rolled = 0
        if row.get("dice"):
            from .gate2_runtime_models import DiceSpec

            count, sides = row["dice"]
            for _ in range(2 if row.get("twice") else 1):
                die = engine.roller.roll(DiceSpec(count=count, sides=sides, modifier=0), actor_id=actor.entity_id, reason="D20_REWRITE_DIE")
                engine._record_roll(die)
                rolled = max(rolled, die.total)
            if row.get("counter") and roller.reaction_available and cl(engine, roller.entity_id) >= row["numbers"]["cl"]:
                from .reaction_spent import take
                take(engine, roller, source, (actor.entity_id,))
                if engine._roll_save(roller, row["counter"], row["numbers"]["save_dc"], source).total >= row["numbers"]["save_dc"]:
                    rolled //= 2
        if before := (row.get("menu") or {}).get("before"):
            menu = next(effect for effect in row["then"]["always"] if effect["type"] == "choose_effects")
            early = {**menu, "allow_decline": True, "options": [option for option in menu["options"] if option["label"] == before]}
            if picked := picked_options(generic_reaction_context(engine, actor, roller, row), early):
                # A switched option can lend its old benefit only if the replacement roll works.
                if departing := row['menu'].get('departing'):
                    from .typed_numbers import authority_mechanics
                    branches = [option['effects'][0] for option in authority_mechanics()[departing['of']]['options']]
                    old = next(((one, held) for one in branches for held in actor.conditions.values()
                                if held.condition_id == 'condition:typed.' + one['otherwise'][departing['grant']]['condition']), None)
                _run_generic_effects(engine, actor, roller, row, picked[0]["effects"])
                if departing and old and old[1].instance_id not in actor.conditions:
                    branch, _ = old
                    grant = branch['otherwise'][departing['grant']]
                    lend = {'type': 'lend_choice', 'effects': [grant], 'arrival': branch['effects']}
                    to = {**departing['to'], 'effects': [lend]}
                    row = {**row, 'then': {**row['then'], 'success': [*row['then'].get('success', ()), to]}}
                row = {**row, "then": {**row["then"], "always": [effect for effect in row["then"]["always"] if effect is not menu]}}
        result = _changed(engine, actor, row, _signed(engine, row, actor, roller, roll, rolled), context, roll)
        if row.get("heal_instead") and succeeded(engine, context, result):
            engine._d20_scopes[-1]["heal_instead"] = actor.entity_id
        if row.get("stored") and not row.get("keeps"):
            engine._remove_condition(actor, _kept(actor, row, roller.team_id == actor.team_id)[0], source)
        engine._rewriting_d20 = row  # Keep the accepted offer through the event, even when its die is already spent.
        engine._append_event("D20_REWRITTEN", source, actor_id=roll.actor_id, payload={
            "operation": row["op"] if row["op"] in ("bonus", "penalty", "succeed", "set", "plain", "none", "higher") else "reroll", "original": roll.model_dump(mode="json"),
            "result": result.model_dump(mode="json"), "user_id": actor.entity_id, "rule": row["key"],
            "success": succeeded(engine, context, result)})
        if row["op"] in ("bonus", "penalty"):
            roll_adjusted(engine, actor, roller, result.total - roll.total, source)
    return result


def _rows(engine: Any) -> list[tuple[Any, dict[str, Any]]]:
    return [(engine.state.actors[actor_id], row) for actor_id, rows in (getattr(engine, "typed_passive_rows", None) or {}).items()
            if actor_id in engine.state.actors for row in rows if row.get("block") == BLOCK]


def _branch(engine, actor, row, roller, context, roll):
    """The outcomes were fixed when the layer was made. Offer only ones still legal at the roll."""
    from .save_context import pick
    choices = {b["name"]: {**row, **b} for b in row["branches"] if _qualifies(engine, actor, {**row, **b}, roller, context, roll)}
    if not choices:
        return None
    chosen = pick(engine, actor, "roll_branch", row["name"], list(choices), subject=roller,
                  trigger=_roll_name(engine, context), optional=False, preferred=list(choices)[:1])
    return choices.get(chosen[0]) if chosen else None


def _group_answers(m):
    """One answer for every failure of the group: the first pays, the others follow."""
    (row, roller, context, price), *_ = m.entries
    if not (yield _answer(m.engine, m.actor, row, roller, context, m.rolls[roller.entity_id], price)):
        return
    for _, target, frame, _ in m.entries:
        with m.engine.d20_scope(frame):
            m.rolls[target.entity_id] = _use(m.engine, m.actor, row, target, frame, m.rolls[target.entity_id], price)
        row, price = {**row, "limit": None, "then": {}}, []


def grouped_saves(engine, draws, group):
    """Stream ordinary saves; hold a qualifying failure until its companions have rolled."""
    for draw in draws:
        if not group:
            yield draw
            continue
        pending = [draw, *draws]
        rolls = {item[0].entity_id: item[-2] for item in pending}
        for (owner, _), entries in group.items():
            row, roller, context, _price_ = entries[0]
            if len(entries) >= row["group_failures"] or engine.state.current_actor_id == owner:
                Moment(engine, "D20_REROLL_SAVE", _group_answers, _about(engine, roller, context, rolls[roller.entity_id]),
                       actor=engine.state.actors[owner], entries=entries, rolls=rolls).run()
        for item in pending:
            yield (*item[:-2], rolls[item[0].entity_id], item[-1])


def rewrite(engine: Any, roll: Any) -> Any:
    """The final roll, after every ability that may change it has been used or passed on."""
    rows = [pair for pair in _rows(engine) if not off(engine, pair[0].entity_id, pair[1])]
    roller = engine.state.actors.get(roll.actor_id)
    if roller:
        rows.extend((roller if rule.get("chooser") == "target" else engine.state.actors[c.source_actor_id], {**rule, "block": BLOCK, "held": c})
                    for c in roller.conditions.values() if (rule := c.data.get("rewrite")) and not c.condition_id.startswith("condition:typed.suppressed."))
    context = engine.d20_context(roll) if rows else None
    if context is None or roller is None or roll.natural_result is None or context["auto_fail"]:
        return roll
    if only_die(roller):
        rows = [pair for pair in rows if pair[1]["op"] not in _DICE]
    kinds = {context["kind"], "death_save" if roll.reason == "SAVE:death" else None}
    rows = sorted((pair for pair in rows if kinds & {*pair[1]["rolls"]}),
                  key=lambda pair: (_ORDER.get(pair[1]["op"], 1), bool(pair[1].get("dice")), _paid(pair[1]), pair[0].entity_id, pair[1]["key"]))
    done: set = set()  # one printed option is asked once, however many entries spell it out
    checkpoint = f"D20_REROLL_{context['kind'].upper()}"
    for hidden in (True, False):  # an answer that may not know the die is asked before it is told
        if not any((row["when"] == "before") is hidden for _, row in rows):
            continue
        from .typed_reactions import after_roll

        moment = Moment(engine, "D20_REROLL_HIDDEN" if hidden else checkpoint, _rewrite_answers, _about(engine, roller, context, roll, hidden),
                        store=None if hidden or context["dc"] is context["ac"] is None else roll_store(engine), ahead=None if hidden else after_roll, hidden=hidden,
                        rows=rows, roller=roller, context=context, roll=roll, done=done, rerolled=False)
        moment.run()
        roll = moment.roll
    return roll


def _rewrite_answers(m: Any) -> Any:
    engine, roller, context = m.engine, m.roller, m.context
    seen, asked_again = set(m.done), True
    while asked_again:  # after each change the roll stands differently: from the start
        asked_again = False
        for actor, row in m.rows:
            option = (actor.entity_id, row["feature_id"], row["name"])
            if (row["when"] == "before") is not m.hidden or option in seen \
                    or m.rerolled and (row["op"] in _DICE or row["when"] == "good"):  # not the roll that made the debt
                continue
            if row.get("share_payment") and engine._active_intent and (actor.entity_id, row["feature_id"]) in engine._active_intent._shared_answers:
                row = {**row, "reaction": False, "optional": True, "limit": None, "once": None, "ways": [{}], "then": {}}
            if row.get("reaction") and any(row["ways"]):
                from .typed_reactions import no_cost
                if grant := no_cost(engine, actor, row):
                    row = {**row, "ways": [{}], "waiver": grant}
            price = _price(actor, row)
            if price is None or not _qualifies(engine, actor, row, roller, context, m.roll) \
                    or not _matters(engine, actor, row, roller, context, m.roll, m.rows):
                continue
            seen.add(option)
            grouped = row.get("group_failures")
            if grouped and (engine._d20_scopes[-1].get("save_group") is None or succeeded(engine, context, m.roll)):
                continue
            used = yield Answer(row, actor, settled=True) if grouped or row.get("branches") else _answer(engine, actor, row, roller, context, m.roll, price)
            if used is None:  # only looked at
                continue
            m.done.add(option)
            if row.get("choose_extreme"):
                row = {**row, "value": int(used or 1)}
            if grouped:
                engine._d20_scopes[-1]["save_group"].setdefault((actor.entity_id, row["key"]), []).append((row, roller, context, price))
                continue
            if row.get("branches"):
                engine._remove_condition_instance(roller, row["held"].instance_id, row["feature_id"])
                row = _branch(engine, actor, row, roller, context, m.roll)
                if not row:
                    continue
                row.pop("held")
            if (held := row.get("held")) and not row.get("recurring") and (used or row.get("consume") == "next"):
                if row.get("upkeep"):
                    engine._update_condition_data(roller, held, {**held.data, "rewrite": {**held.data["rewrite"], "ways": row["upkeep"]}}, row["feature_id"])
                elif row.get("on"):  # a stored die on an independent mark or blessing
                    engine._update_condition_data(roller, held, {k: v for k, v in held.data.items() if k != "rewrite"}, row["feature_id"])
                else:
                    engine._remove_condition_instance(roller, held.instance_id, row["feature_id"])
            if used:
                m.roll = _use(engine, actor, row, roller, context, m.roll, price)
                m.rerolled = m.rerolled or row["op"] in _DICE
                m.event = _about(engine, roller, context, m.roll, m.hidden)
                m.best.clear()
                asked_again = True
                break


def after_rewrite(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    """What follows the changed roll ("team": an ally's or the user's; "opposite_replacement": 21 minus its new die)."""
    if event_type != "D20_REWRITTEN":
        return
    from .event_filters import _in_state
    from .typed_reactions import _run_generic_effects

    payload = kwargs["payload"]
    roller = engine.state.actors[payload["result"]["actor_id"]]
    actor, row = engine.state.actors[payload["user_id"]], engine._rewriting_d20
    then = row.get("then") or {}
    outcome = then.get("success" if payload["success"] else "failure", [])
    always = then.get("always", [])
    opposed = row.get("resisted") and actor.team_id == roller.team_id
    if opposed:
        # Resolve the foe's failed save before the protected roll can grant a new mark.
        effects = [*(always if row["op"] != "bonus" else ()), *outcome]
    else:
        effects = [*outcome, *always]
    if then.get("team") and actor.team_id == roller.team_id:
        effects += then["team"]
    context = engine.d20_context() or {}
    if payload["success"] and then.get("success_by_5") and payload["result"]["total"] >= context["dc"] + 5:
        effects += then["success_by_5"]
    if payload["result"].get("natural_result") == 20:
        effects += then.get("natural_20", [])
    causes, more = then.get("success_against") or ((), [])
    if payload["success"] and {*context.get("named", ()), *_origin(engine, context.get("source_id"))} & set(causes):
        effects += more
    if effects:
        if row.get("triggering_type"):
            from .typed_reactions import _of_event
            effects = _of_event(effects, {"condition": next(kind for kind in row["against"] if kind in context["named"])})
        source = engine.state.actors.get(context.get("source_actor_id"))
        if options := (row.get("menu") or {}).get("options"):
            extra = [option for option in options if source and _in_state(engine, actor, source, option["other"])]
            effects = [{**effect, "options": [*effect["options"], *extra]} if effect["type"] == "choose_effects" else effect for effect in effects]
        _run_generic_effects(engine, actor, source or roller, row, effects, protects=roller, recipient=roller if not opposed and (roller is not actor or row.get("menu")) else None,
                             attack_spec=context.get("spec"))


def decision_text(engine: Any, context: dict[str, Any], printed_rules: dict[str, str]) -> dict[str, str] | None:
    """The question names the printed option it is about and shows that option's own line."""
    from .decision_text import plain

    trigger = context.get("choice_trigger") or {}
    if not str(trigger.get("checkpoint")).startswith("D20_REROLL") or len(trigger["window"]["answers"]) > 1:
        return None
    answer, = trigger["window"]["answers"]
    name = answer["name"]
    printed = (line.removeprefix("- ") for line in plain(printed_rules.get(answer["feature_id"], "")).splitlines())
    line = next((line for line in printed if line.startswith(name.split(" (")[0] + ":")), None)
    return {"name": name, "cost": ("Reaction + " if answer["takes_reaction"] else "") + (answer["price"] or "no resource cost"),
            **({"summary": line} if line else {})}
