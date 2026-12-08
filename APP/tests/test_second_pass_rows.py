"""The printed follow-ups retyped from one-off dead types to the general engine forms.

Each test reads the printed rule from the pinned Bible and runs the reviewed typed row through the
general executor, so the row is proven to be a form the engine actually runs (SECONDPASS1F1).
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from combat import factory_compiler
from combat.ext import repeat_saves
from combat.typed_executor import Context

_spec = importlib.util.spec_from_file_location("sweep_athletics_helpers", Path(__file__).with_name("test_review_sw-athletics.py"))
helpers = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(helpers)

ME, AN, BOW_KIT = helpers.ME, helpers.AN, helpers.BOW_KIT
APP = Path(__file__).resolve().parents[1]
BIBLE = APP / "authority" / "bible" / "02_aspects_of_the_dao" / "02_alchemy.md"


def _bible(needle: str) -> str:
    """The printed Bible line the typed row comes from (the Bible is LAW)."""
    return next(line for line in BIBLE.read_text(encoding="utf-8").splitlines() if needle in line)


def _mechanic(mechanic_id: str) -> dict:
    return json.loads(Path(factory_compiler.TYPED_AUTHORITY).read_bytes())["mechanics"][mechanic_id]


def _rows(node, kind: str):
    if isinstance(node, dict):
        if node.get("type") == kind:
            yield node
        for value in node.values():
            yield from _rows(value, kind)
    elif isinstance(node, list):
        for value in node:
            yield from _rows(value, kind)


def _poisoned(engine, dc: int) -> tuple:
    """A Poisoned ally condition that remembers the save it came from (as a real effect does)."""
    me = engine.state.actors[ME]
    engine._apply_condition(me, "condition:typed.poisoned", "test:poison", AN, expires_on="UNTIL_REMOVED",
                            data={"origin_save": {"ability": "CON", "dc": dc}})
    return me, next(i for i, c in me.conditions.items() if c.condition_id == "condition:typed.poisoned")


def _use_effect(engine, effect: dict) -> list:
    me = engine.state.actors[ME]
    action = next(iter(engine.action_catalog.values()))
    ctx = Context(engine, me, action, None,
                  {"numbers": {"pb": 4, "save_dc": 10}, "effects": [effect]}, [me], me, {})
    before = len(engine.events)
    repeat_saves.repeat_save(ctx, effect)
    return engine.events[before:]


def test_antidote_pill_repeats_one_poisoned_save_and_ends_it_on_success():
    printed = _bible("Antidote Pill & Calming Heart Pill")
    assert "immediate repeat save" in printed
    effect = next(_rows(_mechanic("TAL_ALCHEMY_ANTIDOTE_PILL"), "repeat_save"))
    assert effect["conditions"] == ["poisoned"]
    engine = helpers._engine(helpers._bundle("", [], BOW_KIT))
    me, iid = _poisoned(engine, -100)  # a DC no die can miss
    rolls = [e for e in _use_effect(engine, effect) if e.event_type == "SAVE_ROLLED"]
    assert len(rolls) == 1  # repeated exactly once
    assert iid not in me.conditions


def test_antidote_pill_failed_repeat_keeps_the_condition():
    effect = next(_rows(_mechanic("TAL_ALCHEMY_ANTIDOTE_PILL"), "repeat_save"))
    engine = helpers._engine(helpers._bundle("", [], BOW_KIT))
    me, iid = _poisoned(engine, 1000)  # a DC no die can reach
    rolls = [e for e in _use_effect(engine, effect) if e.event_type == "SAVE_ROLLED"]
    assert len(rolls) == 1
    assert iid in me.conditions


def test_field_formula_repeat_save_is_rolled_with_advantage():
    printed = _bible("Medicinal Smoke")
    assert "with Advantage" in printed
    effect = next(_rows(_mechanic("ALCHEMY_BASE_FIELD_FORMULA"), "repeat_save"))
    assert effect["advantage"] is True and "poisoned" in effect["conditions"]
    engine = helpers._engine(helpers._bundle("", [], BOW_KIT))
    _poisoned(engine, -100)
    rolls = [e for e in _use_effect(engine, effect) if e.event_type == "SAVE_ROLLED"]
    assert len(rolls) == 1 and rolls[0].payload.get("mode") == "ADVANTAGE"
