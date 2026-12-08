"""One cost form for a printed "spend up to N" (VARSPEND1).

A variable cost part keeps the printed minimum in its action cost and carries ``amount_max`` or
``amount_max_formula``; the compiler turns it into the one general spend effect
(combat/ext/pool_spend.py), which spends the chosen extra units and publishes the total as
``pool_spent`` for the row's effects.
"""
from __future__ import annotations

import json
import re

from combat import factory_compiler, typed_executor
from tests.h1_support import ME, FOE, duel, give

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


def spend_row(*, maximum=4, counted=1, effects=None):
    return {"type": "spend_pool_scaled", "resource_id": POOL, "counted_cost": counted,
            "maximum": maximum, "per_unit": {"count": 2, "sides": 8},
            "effects": effects or [{"type": "damage", "applies_to": "target",
                                    "dice": {"count": 2, "sides": 8}, "damage_types": ["force"]}]}


def test_up_to_n_spends_the_chosen_amount_and_scales_per_unit():
    engine = duel([])
    paid(engine, 10)
    ctx = context(engine)
    before = engine.roller.counter
    typed_executor.run_effects(ctx, [spend_row()])
    # The action cost already paid the counted minimum; the effect adds the chosen 3, never all 10.
    assert engine.state.actors[ME].resources[POOL] == 6
    # 2 base dice + 2 dice per unit spent x 4 units.
    assert engine.roller.counter - before == 10


def test_up_to_n_cannot_spend_more_than_the_actor_holds():
    engine = duel([])
    paid(engine, 2)
    ctx = context(engine)
    typed_executor.run_effects(ctx, [spend_row(maximum=4, counted=1)])
    assert engine.state.actors[ME].resources[POOL] == 0


def test_pool_spent_is_a_formula_variable_for_the_rows_effects():
    engine = duel([])
    paid(engine, 10)
    ctx = context(engine)
    typed_executor.run_effects(ctx, [spend_row(effects=[
        {"type": "temp_hp", "applies_to": "self", "formula": "pool_spent"}])])
    assert engine.state.actors[ME].temporary_hp == 4


def test_pool_spent_works_inside_a_formula_expression():
    engine = duel([])
    paid(engine, 10)
    ctx = context(engine)
    typed_executor.run_effects(ctx, [spend_row(effects=[
        {"type": "temp_hp", "applies_to": "self", "formula": "pool_spent * 2 + 1"}])])
    assert engine.state.actors[ME].temporary_hp == 9


def test_each_typed_variable_cost_cap_matches_its_bible_line():
    root = factory_compiler.APP
    authority = json.loads(factory_compiler.TYPED_AUTHORITY.read_text(encoding="utf-8"))["mechanics"]
    checked = 0
    for mechanic_id, record in authority.items():
        variable = [part for alternative in record.get("cost") or [] for part in alternative
                    if isinstance(part, dict) and (part.get("amount_max") is not None or part.get("amount_max_formula"))]
        if not variable:
            continue
        source = record["source"]
        lines = (root / source["path"]).read_text(encoding="utf-8").splitlines()
        section = "\n".join(lines[source["line"] - 1:source.get("end_line") or source["line"]])
        printed = re.search(r"up to (your Proficiency Bonus|\d+)", section, re.I)
        assert printed, f"{mechanic_id}: its Bible section prints no spend cap"
        expected = "pb" if printed[1].lower() == "your proficiency bonus" else int(printed[1])
        for part in variable:
            cap = part["amount_max"] if part.get("amount_max") is not None else part["amount_max_formula"]
            assert cap == expected, f"{mechanic_id}: typed cap {cap!r}, Bible prints {printed[0]!r}"
            checked += 1
    assert checked, "no typed variable cost to check"
