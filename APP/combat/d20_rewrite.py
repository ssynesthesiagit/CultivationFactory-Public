"""Abilities that change a d20 after it is rolled: roll it again, add to it, or succeed instead.

The ability's own data is the whole rule (combat/rules/feature_blocks.d, block "d20_rewrite", one entry in "rules" for
each printed option). Nothing here knows an ability by name. An entry says:

  name             the printed option, shown in the question
  rolls            "save", "attack", "check" (default: saves)
  who              whose roll: self, ally, team (self or ally), enemy, any, or a group of the owner's creatures
                   ("beast_ally", "spirit"); for another creature also range_ft and see
                   (or_mark: the range also counts from whatever bears this mark of the owner)
  when             bad (default: a friend's roll failed or a foe's succeeded), hit (an attack roll that hits the owner),
                   natural (a friend's 1, a foe's 20)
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
  scoped           true: only what the owner's own technique or attack asked for, of a kind its Foundation names
  roller           a state whoever rolls must be in (the states of combat/event_filters.py: "outdoors", "inside <the owner's
                   area>", ...). With when
                   "hit" and a bonus this is "+2 AC against the creatures that ...", which takes 2 off their attack rolls
  other            a state the other creature must be in, an attack's or check's target or whoever forced the save ("marked"; the
                   states of combat/event_filters.py)
  on_me            only a roll made against the owner: a Search for it
  op               reroll (default), advantage, disadvantage, better (roll again, the owner keeps the die they like),
                   set (a friend's die becomes a 20, a foe's a 1; "value" names another number), succeed (a foe fails), bonus,
                   plain (a friend's roll with Disadvantage, or a foe's with Advantage, stands as its first die)
  low_die          with Advantage only, a die that shows this or less: that one die is rolled again
  weapon           what the weapon of an attack roll is, as "with" of combat/event_filters.py
  under_passive    only a roll that does not beat the owner's passive score in this Dexterity skill
  bonus            what is added, a list of "pb", "key_mod" and numbers; taken off a foe's roll. A reroll may carry one too
  flat_by_cl       a bonus that grows, [[from CL, to CL, amount], ...]
  plus             {state: [amounts]}: more bonus while the owner is in that state
  dice_by_cl       dice added the same way, [[from CL, to CL, count, sides], ...]
  costs            the ways to pay, each {pool: amount}; reaction: it also spends the Reaction
  release          the owner's blessing on the roller that this ends: the roller chooses and it is the roller's Reaction.
                   With range_ft, the blessing of any creature that near to the roller, who then chooses and reacts
  sacrifice        the owner's mark on the roller that this ends, with all its technique put there: the owner chooses
  straight         a reroll leaves out the Disadvantage the roll was made with
  limit, uses      "turn", "round" or "fight" ("target_fight": once for each creature), and how many times (a number or "pb")
  shared           true: every option of the ability spends the same uses
  once, once_group the use it shares with other abilities (typed_reactions._once_left)
  unwilling        the save a foe makes first; its success leaves the roll alone
  then             what follows: {"success" | "failure" | "always": effect rows}

An upgrade (combat/factory_compiler.py upgraded) changes such an ability with "plus", which adds to the bonus, and with
"rewrite": any field above, set anew; its "then" adds effect rows, and its "plus" {state: [amounts]} adds to the bonus
while the owner is in that state.

Everything happens between the roll and its result, so whoever asked for the roll only ever sees the final one.
"""
from __future__ import annotations

from typing import Any

from . import blessings
from .paid_relocation import activation

BLOCK = "d20_rewrite"
_DICE = {"reroll", "advantage", "disadvantage", "better", "set", "plain"}  # a die is changed once: no reroll of a reroll
_ORDER = {"bonus": 0, "succeed": 2}  # what is certain first, a rare "succeed instead" last
_POOLS = {"qi": "resource:core.qi", "stamina": "resource:core.stamina", "resonance": "resource:core.resonance",
          "focus": "resource:core.martial_focus"}


def compile_rows(spec: dict[str, Any], row: dict[str, Any], numbers: dict[str, Any], record: dict[str, Any]) -> list[dict[str, Any]]:
    """One passive row for each printed option, with the owner's numbers and its upgrades filled in."""
    def total(parts: list[Any]) -> int:
        return sum(numbers[part] if part in numbers else int(part) for part in parts)

    from .typed_amounts import effect_flat

    changes = record.get("rewrite") or []
    made = []
    for index, rule in enumerate(spec["rules"]):
        then = {name: list(effects) for name, effects in (rule.get("then") or {}).items()}
        for change in changes:
            rule = {**rule, **{name: value for name, value in change.items() if name not in ("then", "plus")}}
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
    """The resource a cost names on this creature: "cp" (its fullest pool), a core pool, or an Aspect's or Foundation's own."""
    from .typed_executor import CP_POOLS

    if name == "cp":
        return max((pool for pool in CP_POOLS if actor.resource_maximums.get(pool, 0) > 0),
                   key=lambda pool: actor.resources.get(pool, 0), default=None)
    names = [_POOLS[name]] if name in _POOLS else [f"resource:named.{name}", f"resource:foundation.{name}"]
    return next((resource for resource in names if resource in actor.resources), None)


def _price(actor: Any, row: dict[str, Any]) -> list[tuple[str, int]] | None:
    """The first printed way to pay that the creature can afford; None when there is none."""
    for way in row["ways"]:
        price = [(pool_id(actor, name), amount) for name, amount in way.items()]
        if all(pool is not None and actor.resources.get(pool, 0) >= amount for pool, amount in price):
            return price
    return None


def _limit_key(row: dict[str, Any], roller: Any) -> str:
    if row["limit"] == "turn":
        return f"typed_once_turn:d20:{row['key']}"  # cleared as each turn begins
    return f"_round_d20:{row['feature_id'] if row.get('shared') else row['key']}" + (f":{roller.entity_id}" if row["limit"] == "target_fight" else "")


def _used(engine: Any, actor: Any, row: dict[str, Any], roller: Any) -> int:
    spent = actor.turn_flags.get(_limit_key(row, roller)) or 0
    return int(spent == engine.state.round_number) if row["limit"] == "round" else int(spent)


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


def _shifted(roll: Any, amount: int) -> Any:
    return roll.model_copy(update={"modifier": roll.modifier + amount, "total": roll.total + amount})


def _signed(engine: Any, row: dict[str, Any], actor: Any, roller: Any, rolled: int | None = None) -> int:
    """What is added to the roll; before its dice are rolled, the most they can give."""
    from .event_filters import _in_state

    count, sides = row.get("dice") or (0, 0)
    bonus = row["bonus"] + (count * sides if rolled is None else rolled) + sum(amount for state, amount in row["bonus_while"] if _in_state(engine, actor, actor, state))
    return bonus if roller.team_id == actor.team_id else -bonus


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
    """The creature whose mark this use spends."""
    from .typed_executor import bears_mark

    return next((one for one in (roller, *(engine.state.actors.get(context[key]) for key in ("source_actor_id", "target_id")))
                 if one is not None and bears_mark(one, actor.entity_id, row["spend_mark"])), None)


def _qualifies(engine: Any, actor: Any, row: dict[str, Any], roller: Any, context: dict[str, Any], roll: Any) -> bool:
    """Whether the printed text lets this creature change this roll now."""
    from . import concentration, event_filters, stealth
    from .action_geometry import gap_ft
    from .gate2_engine import SYSTEM_CONCENTRATION
    from .typed_executor import active
    from .typed_reactions import _can_react, _once_used, _typed

    own, friend = roller is actor, roller.team_id == actor.team_id
    if not actor.active or actor.life_state in ("DYING", "STABLE"):
        return False
    if not event_filters._related(engine, actor, roller, row["who"]):
        return False
    if row.get("abilities") and str(context["ability"] or "").upper()[:3] not in row["abilities"]:
        return False
    if row.get("skills") and str(context["skill"] or "").lower() not in row["skills"]:
        return False
    source = _typed(engine, context["source_id"])
    if row.get("against") and not set(row["against"]) & {  # what is at stake for a save, whatever an attack can bring, and where either comes from
            *context["named"], *_origin(engine, context["source_id"]), *(event_filters.brings(source) if context["kind"] == "attack" else ())} \
            and not _blast(engine, row, context):
        return False
    if row.get("of") and not (context["source_actor_id"] == actor.entity_id
                              and event_filters._names(source) & set(row["of"])):
        return False
    if row.get("mode") and roll.mode != row["mode"]:
        return False
    if row.get("while") and active(engine, actor, row["while"]) is None:
        return False
    if row.get("self") and not event_filters._in_state(engine, actor, actor, row["self"]):
        return False
    if row.get("concentration") and not (context["source_id"] == SYSTEM_CONCENTRATION and (
            row["concentration"] is True or any(row["concentration"] in source for source in concentration.sources(actor)))):
        return False
    if row.get("own_talent") and not (context["source_actor_id"] == actor.entity_id
                                      and len(_origin(engine, context["source_id"])) == 2):  # a talent belongs to an Aspect
        return False
    if row.get("aspect") and not (context["source_actor_id"] == actor.entity_id
                                  and source.get("aspect") == row["aspect"]):
        return False
    if row.get("spend_mark") and _marked(engine, actor, row, roller, context) is None:
        return False
    if row.get("scoped") and not (context["source_actor_id"] == actor.entity_id
                                  and event_filters.in_scope(engine, actor, source)):
        return False
    if row.get("roller") and not event_filters._in_state(engine, actor, roller, row["roller"]):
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
    if row["when"] == "natural":
        if roll.natural_result != (1 if friend else 20):
            return False
    elif row["when"] == "hit":
        if context["target_id"] != actor.entity_id or not result:
            return False
    elif result is not (not friend):
        return False
    if row["op"] == "plain" and roll.mode != ("DISADVANTAGE" if friend else "ADVANTAGE"):
        return False
    if (row["op"] in ("bonus", "plain") or row.get("value")) and succeeded(
            engine, context, _changed(engine, actor, row, _signed(engine, row, actor, roller), context, roll)) is result:
        return False  # it would not change the outcome
    if row.get("limit") and _used(engine, actor, row, roller) >= row["uses"]:
        return False
    if not own and row.get("range_ft") and user is actor and gap_ft(engine, actor, roller, row.get("or_mark")) > row["range_ft"]:
        return False
    if not own and row.get("see") and not stealth.sees(engine, actor, roller):
        return False
    return not row.get("reaction") or _can_react(engine, user)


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


def _accepts(engine: Any, actor: Any, row: dict[str, Any], roller: Any, context: dict[str, Any], roll: Any,
             price: list[tuple[str, int]]) -> bool:
    """The AI decides for itself; a player who wants to be asked gets the ordinary Use / Pass question."""
    from .typed_reactions import _consent

    if not price and not row.get("reaction") and not row.get("limit"):
        return True  # always there: "+2 AC against it"
    chooser = _user(engine, row, actor, roller)
    if chooser.entity_id not in (getattr(engine, "typed_ask_reactors", None) or ()):
        return _worth_it(engine, actor, row, roller, context, roll)
    from .decision_text import costs_text

    kind, uses = context["kind"], row["uses"]
    left = f" ({uses - _used(engine, actor, row, roller)} of {uses} uses left this fight)" if uses > 1 else ""
    moment = (f"D20_REROLL_{kind.upper()}" if roller is actor or row["when"] == "hit"
              else "D20_REROLL_ALLY" if roller.team_id == actor.team_id else "D20_REWRITE_ROLL")
    return _consent(engine, {"feature_id": row["feature_id"], "ask": True}, chooser, moment, trigger={
        "actor_id": context["source_actor_id"] if kind == "save" else roller.entity_id if kind == "attack" else None,
        "target_id": roller.entity_id, "source_id": context["source_id"], "roll_kind": kind,
        "action_name": _roll_name(engine, context), "d20_rewrite_name": row["name"] + left,
        "cost": ("Reaction + " if row.get("reaction") else "") + (costs_text(price) or "no resource cost"),
        "paying_pool": next((pool for pool, _amount in price if pool != _POOLS["focus"]), ""),
        "roll_record_id": roll.roll_id, "roll_roller_id": roller.entity_id, "roll_ability": context["ability"],
        "roll_dc": context["dc"], "roll_natural": roll.natural_result, "roll_total": roll.total,
        "roll_outcome": {True: "success", False: "failure", None: "unknown"}[succeeded(engine, context, roll)],
        "roll_victim_id": context["target_id"] if kind == "attack" else None})


def _changed(engine: Any, actor: Any, row: dict[str, Any], bonus: int, context: dict[str, Any], roll: Any) -> Any:
    op = row["op"]
    friend = engine.state.actors[roll.actor_id].team_id == actor.team_id
    if op == "succeed":
        short = context["ac" if context["kind"] == "attack" else "dc"] - roll.total
        return _shifted(roll, max(0, short) if friend else min(0, short - 1))
    if op == "set":
        die = row.get("value") or (20 if friend else 1)
        return roll.model_copy(update={"natural_result": die, "total": die + roll.modifier})
    if op == "plain":
        return roll.model_copy(update={"mode": "NORMAL", "natural_result": roll.dice[0], "total": roll.dice[0] + roll.modifier})
    if op != "bonus":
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
    from .typed_reactions import _open, _run_generic_effects, _spend_once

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
        if row.get("spend_mark"):
            _run_generic_effects(engine, actor, _marked(engine, actor, row, roller, context), row,
                                 [{"type": "spend_mark", "mark": row["spend_mark"], "applies_to": "target"}])
        if row.get("limit"):
            actor.turn_flags[_limit_key(row, roller)] = (
                engine.state.round_number if row["limit"] == "round" else _used(engine, actor, row, roller) + 1)
        if row.get("unwilling") and roller.team_id != actor.team_id:
            dc = row["numbers"]["save_dc"]
            saved = engine._roll_save(roller, row["unwilling"], dc, source)
            if saved.total >= dc:
                note(engine, source, actor, f"{roller.display_name} resists {row['name']} ({saved.total} against DC {dc}).", (roller,))
                return roll
        rolled = 0
        if row.get("dice"):
            from .gate2_runtime_models import DiceSpec

            count, sides = row["dice"]
            die = engine.roller.roll(DiceSpec(count=count, sides=sides, modifier=0), actor_id=actor.entity_id, reason="D20_REWRITE_DIE")
            engine._record_roll(die)
            rolled = die.total
        result = _changed(engine, actor, row, _signed(engine, row, actor, roller, rolled), context, roll)
        engine._append_event("D20_REWRITTEN", source, actor_id=roll.actor_id, payload={
            "operation": row["op"] if row["op"] in ("bonus", "succeed", "set", "plain") else "reroll", "original": roll.model_dump(mode="json"),
            "result": result.model_dump(mode="json"), "user_id": actor.entity_id, "rule": row["key"],
            "success": succeeded(engine, context, result)})
    return result


def _rows(engine: Any) -> list[tuple[Any, dict[str, Any]]]:
    return [(engine.state.actors[actor_id], row) for actor_id, rows in (getattr(engine, "typed_passive_rows", None) or {}).items()
            if actor_id in engine.state.actors for row in rows if row.get("block") == BLOCK]


def rewrite(engine: Any, roll: Any) -> Any:
    """The final roll, after every ability that may change it has been used or passed on."""
    rows = [pair for pair in _rows(engine) if not pair[1].get("held_back")]
    context = engine.d20_context(roll) if rows else None
    roller = engine.state.actors.get(roll.actor_id)
    if context is None or roller is None or roll.natural_result is None or context["auto_fail"]:
        return roll
    rows = sorted((pair for pair in rows if context["kind"] in pair[1]["rolls"]),
                  key=lambda pair: (_ORDER.get(pair[1]["op"], 1), bool(pair[1].get("dice")), pair[0].entity_id, pair[1]["key"]))
    done, rerolled = set(), False
    while True:
        for actor, row in rows:
            if (actor.entity_id, row["key"]) in done or (rerolled and row["op"] in _DICE):
                continue
            price = _price(actor, row)
            if price is None or not _qualifies(engine, actor, row, roller, context, roll):
                continue
            done.add((actor.entity_id, row["key"]))
            if _accepts(engine, actor, row, roller, context, roll, price):
                roll = _use(engine, actor, row, roller, context, roll, price)
                rerolled = rerolled or row["op"] in _DICE
                break  # the roll stands differently now: ask again from the start
        else:
            return roll


def after_rewrite(engine: Any, event_type: str, kwargs: dict[str, Any]) -> None:
    """What the ability does once the roll has changed ("on a success, move 10 feet")."""
    if event_type != "D20_REWRITTEN":
        return
    from .typed_reactions import _run_generic_effects

    payload = kwargs["payload"]
    actor, row = next(pair for pair in _rows(engine)
                      if pair[0].entity_id == payload["user_id"] and pair[1]["key"] == payload["rule"])
    then = row.get("then") or {}
    effects = [*then.get("success" if payload["success"] else "failure", []), *then.get("always", [])]
    if effects:
        roller, context = engine.state.actors[payload["result"]["actor_id"]], engine.d20_context() or {}
        source = engine.state.actors.get(context.get("source_actor_id"))
        _run_generic_effects(engine, actor, roller if roller is not actor else source, row, effects, attack_spec=context.get("spec"))


def decision_text(engine: Any, context: dict[str, Any], printed_rules: dict[str, str]) -> dict[str, str] | None:
    """The question names the printed option it is about and shows that option's own line."""
    from .decision_text import plain

    name = (context.get("choice_trigger") or {}).get("d20_rewrite_name")
    if not name:
        return None
    feature = str(context.get("reaction_source_id") or "").removeprefix("reaction:typed.")
    printed = (line.removeprefix("- ") for line in plain(printed_rules.get(feature, "")).splitlines())
    line = next((line for line in printed if line.startswith(name.split(" (")[0] + ":")), None)
    return {"name": name, **({"summary": line} if line else {})}
