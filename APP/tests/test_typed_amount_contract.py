"""One numeric contract for execution, generic reactions and pre-roll estimates.

The regressions protect values a second reader previously replaced with zero,
and reject non-integer Python operations that could not be justified by the
existing query grammar. The variable-cost table keeps each generated "up to N" cost
row honest: its cap matches the Bible line, its spend scales per unit, and the
spent total is readable by the row's own effects as ``pool_spent``.
No live model, owner save or generated data is needed.
"""
import json
import re

import pytest

from combat import factory_compiler, typed_amounts, typed_executor
from tests.h1_support import ME, FOE, duel, give


@pytest.mark.parametrize("formula,expected", [
    ("double_pb", 6), ("triple_pb", 9), ("cl_x5", 40),
    ("key_ability_modifier", -2), ("key_mod", -2), ("con_mod", 4),
])
def test_named_amounts_agree_across_execution_reactions_and_bounds(formula, expected):
    numbers = {"pb": 3, "cl": 8, "key_mod": -2, "con_mod": 4}
    assert typed_amounts.formula_value(formula, numbers, unknown=None) == (expected, None)
    assert typed_amounts.static_bonus({"formula": formula, "flat": 1}, numbers) == expected + 1
    assert typed_amounts.amount_bounds({"formula": formula, "flat": 1}, numbers) == (expected + 1, expected + 1)


def test_weapon_modifier_and_ordinary_formulas_retain_their_values():
    numbers = {"pb": 3, "cl": 8, "key_mod": 2}
    for formula, expected in (("none", 0), ("pb", 3), ("cl", 8),
                              ("half_pb", 1), ("key_ability_modifier", 2), ("pb+key", 5)):
        assert typed_amounts.static_bonus({"formula": formula}, numbers) == expected
    assert typed_amounts.static_bonus({"formula": "attack_ability_modifier"}, numbers,
                                     weapon={"ability_modifier": 0}) == 0


def test_native_hit_reaction_uses_the_same_named_amount_as_its_menu_estimate():
    from combat import typed_reactions
    from tests.generic_reactions_support import FOE, _engine, REACTOR

    engine = _engine()
    reactor, attacker = engine.state.actors[REACTOR], engine.state.actors[FOE]
    effect = {"type": "ac_bonus", "formula": "double_pb"}
    row = {"feature_id": "amount_contract_guard", "block": "generic", "name": "Amount guard",
           "kind": "hit", "costs": [], "effects": [effect], "numbers": {"pb": 3}}
    engine.typed_reaction_rows[REACTOR] = [row]
    reactor.reaction_available = True

    assert typed_amounts.amount_bounds(effect, row["numbers"]) == (6, 6)
    new_ac, hit = typed_reactions.on_attack_hit(
        engine, attacker, reactor, {"range_ft": None}, total=17, natural=17, effective_ac=13,
    )
    assert (new_ac, hit) == (19, False)
    assert not reactor.reaction_available
    receipt = next(event for event in engine.events if event.event_type == "REACTION_RESOLVED"
                   and event.source_definition_id == "amount_contract_guard")
    assert receipt.payload["hit_after_recheck"] is False


# -- the one general variable-cost form (VARSPEND1): printed minimum, typed cap, per-unit spend --

POOL = "resource:named.test_pool"


def context(engine, numbers=None):
    action = next(iter(engine.action_catalog.values()))
    actor, foe = engine.state.actors[ME], engine.state.actors[FOE]
    return typed_executor.Context(engine, actor, action, None,
                                  {"numbers": {"pb": 4, **(numbers or {})}}, [foe], foe, {})


def paid(engine, held):
    """Give the pool held units and pay the counted minimum the action's own cost pays before its effects run."""
    give(engine, ME, test_pool=held)
    engine._spend_resource(engine.state.actors[ME], POOL, 1, "test:printed-cost")


def spend_row(*, maximum=4, counted=1, per_unit=None, effects=None):
    return {"type": "spend_pool_scaled", "resource_id": POOL, "counted_cost": counted,
            "maximum": maximum, "per_unit": per_unit or {"count": 2, "sides": 8},
            "effects": effects or [{"type": "damage", "applies_to": "target",
                                    "dice": {"count": 2, "sides": 8}, "damage_types": ["force"]}]}


def _typed_variable_cost_rows():
    authority = json.loads(factory_compiler.TYPED_AUTHORITY.read_text(encoding="utf-8"))["mechanics"]
    rows = []
    for mechanic_id, record in sorted(authority.items()):
        part = next((part for alternative in record.get("cost") or [] for part in alternative
                     if isinstance(part, dict)
                     and (part.get("amount_max") is not None or part.get("amount_max_formula"))), None)
        if part is not None:
            rows.append(pytest.param(mechanic_id, record, part, id=mechanic_id))
    return rows


@pytest.mark.parametrize("mechanic_id,record,part", _typed_variable_cost_rows())
def test_each_typed_variable_cost_row_caps_scales_and_reads_pool_spent(mechanic_id, record, part):
    source = record["source"]
    lines = (factory_compiler.APP / source["path"]).read_text(encoding="utf-8").splitlines()
    section = "\n".join(lines[source["line"] - 1:source.get("end_line") or source["line"]])
    printed = re.search(r"up to (your Proficiency Bonus|\d+|three)", section, re.I)
    if mechanic_id.endswith("#talisman_wall"):  # "1 CP/tag" prints no cap: every tag a character can have prepared
        expected = 14
    else:
        assert printed, f"{mechanic_id}: its Bible section prints no spend cap"
        expected = "pb" if printed[1].lower() == "your proficiency bonus" else int(printed[1].replace("three", "3"))
    cap = part["amount_max"] if part.get("amount_max") is not None else part["amount_max_formula"]
    assert cap == expected, f"{mechanic_id}: typed cap {cap!r}, expected {expected!r}"

    numbers = {"pb": 4}
    maximum = cap if isinstance(cap, int) else typed_amounts.formula_value(cap, numbers, unknown=None)[0]
    engine = duel([])
    paid(engine, maximum + 6)
    before = engine.roller.counter
    per = part.get("per_unit")  # a row whose units buy no dice (Talisman Wall's HP) only reads pool_spent
    base = [{"type": "damage", "applies_to": "target", "damage_types": ["force"],
             "dice": {"count": per["count"], "sides": per["sides"]}}] if per else []
    typed_executor.run_effects(context(engine, numbers), [spend_row(
        maximum=maximum, per_unit=per,
        effects=[*base, {"type": "temp_hp", "applies_to": "self", "formula": "pool_spent"}])])
    # The printed minimum is the action's own cost; the effect spends the chosen rest up to the cap,
    # rolls its base dice plus one per unit spent, and the row's effect reads the total as pool_spent.
    assert engine.state.actors[ME].resources[POOL] == 6
    assert engine.state.actors[ME].temporary_hp == maximum
    assert engine.roller.counter - before == (per["count"] * (1 + maximum) if per else 0)

    # Held less than the cap: it never overspends, the pool stops at zero.
    short = duel([])
    paid(short, 2)
    typed_executor.run_effects(context(short, numbers), [spend_row(maximum=maximum, per_unit=per)])
    assert short.state.actors[ME].resources[POOL] == 0


def test_one_amount_resolver_reads_every_form_typed_data_uses():
    numbers = {"pb": 5, "cl": 9, "key_mod": 3}
    for formula, expected in (("pb", 5), ("half_pb", 2), ("half_pb_up", 3),
                              ("double_pb", 10), ("pb+key", 8), ("key_mod", 3)):
        assert typed_amounts.formula_value(formula, numbers)[0] == expected, formula
    # An unknown name keeps the caller's default rather than inventing a number.
    assert typed_amounts.formula_value("not_a_number", numbers)[0] == 0
    assert typed_amounts.formula_value("not_a_number", numbers, unknown=None)[0] is None


def test_counted_durations_resolve_their_amount_through_the_same_resolver():
    numbers = {"pb": 5, "cl": 9, "key_mod": 3}
    assert typed_executor.duration_round_count("rounds", "pb", numbers) == 5
    assert typed_executor.duration_round_count("rounds", "half_pb_up", numbers) == 3
    assert typed_executor.duration_round_count("minutes", "pb", numbers) == 50
    assert typed_executor.duration_round_count("rounds", None) == 1
