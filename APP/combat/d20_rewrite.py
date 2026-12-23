"""Abilities that change a d20 after it is rolled: roll it again, add to it, or succeed instead.

The ability's own data is the whole rule (combat/rules/feature_blocks.d, block "d20_rewrite", one entry in "rules" for
each printed option). Nothing here knows an ability by name. An entry says:

  name             the printed option, shown in the question
  rolls            "save", "attack", "check" (default: saves)
  who              whose roll: self, ally, team (self or ally), enemy, any; for another creature also range_ft and see
  when             bad (default: a friend's roll failed or a foe's succeeded), hit (an attack roll that hits the owner),
                   natural (a friend's 1, a foe's 20)
  abilities, skills, against, concentration, own_talent      which rolls qualify
  while            only while the owner is in this named state
  scoped           true: only what the owner's own technique or attack asked for, of a kind its Foundation names
  other            a state the other creature must be in, an attack's target or whoever forced the save ("marked"; the
                   states of combat/event_filters.py)
  roller           a state whoever rolls must be in ("inside <the owner's area>": it stands in that area)
  op               reroll (default), advantage, disadvantage, better (roll again, the owner keeps the die they like),
                   set (a friend's die becomes a 20, a foe's a 1; "value" names another number), succeed, bonus
  bonus            what is added, a list of "pb", "key_mod" and numbers; taken off a foe's roll. A reroll may carry one too
  dice_by_cl       dice added the same way, [[from CL, to CL, count, sides], ...]
  costs            the ways to pay, each {pool: amount}; reaction: it also spends the Reaction
  release          the owner's blessing on the roller that this ends: the roller chooses and it is the roller's Reaction
  limit, uses      "round" or "fight" ("target_fight": once for each creature), and how many times
  unwilling        the save a foe makes first; its success leaves the roll alone
  then             what follows: {"success" | "failure" | "always": effect rows}

An upgrade (combat/factory_compiler.py upgraded) changes such an ability with "plus", which adds to the bonus, and with
"rewrite": any field above, set anew; its "then" adds effect rows, and its "plus" {state: [amounts]} adds to the bonus
while the owner is in that state.

Everything happens between the roll and its result, so whoever asked for the roll only ever sees the final one.
"""
from __future__ import annotations

from typing import Any

from .paid_relocation import activation

BLOCK = "d20_rewrite"
_DICE = {"reroll", "advantage", "disadvantage", "better", "set"}  # a die is changed once: no reroll of a reroll
_ORDER = {"bonus": 0, "succeed": 2}  # what is certain first, a rare "succeed instead" last
_POOLS = {"qi": "resource:core.qi", "stamina": "resource:core.stamina", "resonance": "resource:core.resonance",
          "focus": "resource:core.martial_focus"}


def compile_rows(spec: dict[str, Any], row: dict[str, Any], numbers: dict[str, Any], record: dict[str, Any]) -> list[dict[str, Any]]:
    """One passive row for each printed option, with the owner's numbers and its upgrades filled in."""
    def total(parts: list[Any]) -> int:
        return sum(numbers[part] if part in numbers else int(part) for part in parts)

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
                     "dice": next((dice for low, high, *dice in rule.get("dice_by_cl") or [] if low <= numbers["cl"] <= high), None),
                     "bonus": total([*(rule.get("bonus") or []), *(record.get("plus") or [])]),
                     "bonus_while": [(state, total(parts)) for change in changes for state, parts in (change.get("plus") or {}).items()]})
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
    return f"_round_d20:{row['key']}" + (f":{roller.entity_id}" if row["limit"] == "target_fight" else "")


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


def _blessing(row: dict[str, Any], actor: Any, roller: Any) -> Any | None:
    """The owner's grant on whoever rolls that the row Releases."""
    return next((held for held in roller.conditions.values() if held.source_actor_id == actor.entity_id
                 and held.condition_id.endswith("." + row["release"])), None)


def _shifted(roll: Any, amount: int) -> Any:
    return roll.model_copy(update={"modifier": roll.modifier + amount, "total": roll.total + amount})


def _signed(engine: Any, row: dict[str, Any], actor: Any, roller: Any, rolled: int | None = None) -> int:
    """What is added to the roll; before its dice are rolled, the most they can give."""
    from .typed_executor import active

    count, sides = row.get("dice") or (0, 0)
    bonus = row["bonus"] + (count * sides if rolled is None else rolled) + sum(amount for state, amount in row["bonus_while"] if active(engine, actor, state) is not None)
    return bonus if roller.team_id == actor.team_id else -bonus


def _qualifies(engine: Any, actor: Any, row: dict[str, Any], roller: Any, context: dict[str, Any], roll: Any) -> bool:
    """Whether the printed text lets this creature change this roll now."""
    from . import concentration, event_filters, stealth
    from .gate2_engine import SYSTEM_CONCENTRATION
    from .typed_executor import active
    from .typed_reactions import _can_react, _typed

    own, friend = roller is actor, roller.team_id == actor.team_id
    if not actor.active or actor.life_state in ("DYING", "STABLE"):
        return False
    if not {"self": own, "ally": friend and not own, "team": friend, "enemy": not friend, "any": True}[row["who"]]:
        return False
    if row.get("abilities") and str(context["ability"] or "").upper()[:3] not in row["abilities"]:
        return False
    if row.get("skills") and str(context["skill"] or "").lower() not in row["skills"]:
        return False
    if row.get("against") and not set(row["against"]) & set(context["named"]):
        return False
    if row.get("while") and active(engine, actor, row["while"]) is None:
        return False
    if row.get("concentration") and not (context["source_id"] == SYSTEM_CONCENTRATION and (
            row["concentration"] is True or any(row["concentration"] in source for source in concentration.sources(actor)))):
        return False
    if row.get("own_talent") and not (context["source_actor_id"] == actor.entity_id
                                      and str(context["source_id"]).startswith("tianxia.talent.")):
        return False
    if row.get("scoped") and not (context["source_actor_id"] == actor.entity_id
                                  and event_filters.in_scope(engine, actor, _typed(engine, context["source_id"]))):
        return False
    if row.get("roller") and not event_filters._in_state(engine, actor, roller, row["roller"]):
        return False
    if row.get("release") and _blessing(row, actor, roller) is None:
        return False
    if row.get("other"):
        other = engine.state.actors.get(context["target_id" if context["kind"] == "attack" else "source_actor_id"])
        if other is None or not event_filters._in_state(engine, actor, other, row["other"]):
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
    if (row["op"] == "bonus" or row.get("value")) and succeeded(
            engine, context, _changed(engine, actor, row, _signed(engine, row, actor, roller), context, roll)) is result:
        return False  # it would not change the outcome
    if row.get("limit") and _used(engine, actor, row, roller) >= row.get("uses", 1):
        return False
    if not own and row.get("range_ft") and engine._distance_actor_to_actor(actor, roller) > row["range_ft"]:
        return False
    if not own and row.get("see") and not stealth.sees(engine, actor, roller):
        return False
    return not row.get("reaction") or _can_react(engine, roller if row.get("release") else actor)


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

    chooser = roller if row.get("release") else actor
    if chooser.entity_id not in (getattr(engine, "typed_ask_reactors", None) or ()):
        return _worth_it(engine, actor, row, roller, context, roll)
    from .decision_text import costs_text

    kind, uses = context["kind"], row.get("uses", 1)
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
    if op == "succeed":
        return _shifted(roll, max(0, context["dc"] - roll.total))
    friend = engine.state.actors[roll.actor_id].team_id == actor.team_id
    if op == "set":
        die = row.get("value") or (20 if friend else 1)
        return roll.model_copy(update={"natural_result": die, "total": die + roll.modifier})
    if op != "bonus":
        mode = op.upper() if op in ("advantage", "disadvantage") else roll.mode
        drawn = engine.roller.raw_d20(modifier=roll.modifier, actor_id=roll.actor_id, reason=roll.reason, mode=mode)
        engine.state.roll_counter = engine.roller.counter
        if op != "better" or (drawn.natural_result > roll.natural_result) is friend:
            roll = drawn.model_copy(update={"roll_id": roll.roll_id, "counter_start": roll.counter_start})
    return _shifted(roll, bonus)


def _use(engine: Any, actor: Any, row: dict[str, Any], roller: Any, context: dict[str, Any], roll: Any,
         price: list[tuple[str, int]]) -> Any:
    """Pay for the accepted option and return the roll it leaves."""
    from .history_feed import note
    from .typed_reactions import _open

    source = row["feature_id"]
    with engine._response_consequence(actor, source, "d20 response"), activation(engine, actor, source):
        if row.get("reaction"):
            _open(engine, row, roller if row.get("release") else actor, (roller.entity_id,), "D20_REWRITE_ROLL", {"roll_id": roll.roll_id})
        if row.get("release"):
            from .concentration import end_recipient

            held = _blessing(row, actor, roller)
            end_recipient(engine, actor, held.source_definition_id, roller, "RELEASED", applied_sequence=held.applied_sequence)
        for pool, amount in price:
            engine._spend_resource(actor, pool, amount, source)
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
            "operation": row["op"] if row["op"] in ("bonus", "succeed", "set") else "reroll", "original": roll.model_dump(mode="json"),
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
                  key=lambda pair: (_ORDER.get(pair[1]["op"], 1), pair[0].entity_id, pair[1]["key"]))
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
        roller = engine.state.actors[payload["result"]["actor_id"]]
        source = engine.state.actors.get((engine.d20_context() or {}).get("source_actor_id"))
        _run_generic_effects(engine, actor, roller if roller is not actor else source, row, effects)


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
