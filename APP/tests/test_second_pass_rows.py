"""The printed follow-ups retyped from one-off dead types to the general engine forms.

The printed-rule tests read the printed rule from the pinned Bible and run the reviewed typed row through
the general executor, so the row is proven to be a form the engine actually runs (SECONDPASS1F1). The zone and
veto tests check engine behavior on a constructed engine and do not read the Bible.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

from combat import factory_compiler, zones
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
    assert "immediate repeat save" in _bible("Antidote Pill & Calming Heart Pill")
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


EFFECT_FRIGHTENED = {"type": "repeat_save", "conditions": ["frightened"], "count": "pb"}
ADVANTAGE_ON_POISON = {"type": "advantage", "roll_target": {"kind": "save", "next": True, "against": ["poisoned"]}}
REPEAT_POISON = {"type": "repeat_save", "applies_to": "self", "conditions": ["poisoned"], "count": "1"}


def _ally_frightened(engine, dc: int):
    """AN joins ME's team and bears a Frightened that remembers its save (as a real effect does)."""
    ally = engine.state.actors[AN]
    ally.team_id = engine.state.actors[ME].team_id
    engine._apply_condition(ally, "condition:typed.frightened", "test:fright", ME, expires_on="UNTIL_REMOVED",
                            data={"origin_save": {"ability": "WIS", "dc": dc}})
    return ally


def _repeat_from(engine, effect: dict, *, target, zone: bool) -> list:
    """Run one repeat_save as an ability aimed at target, or as a zone trigger on target when zone is True."""
    me = engine.state.actors[ME]
    action = next(iter(engine.action_catalog.values()))
    cache = {zones.DELAYED_ZONE_KEY: object()} if zone else {}
    ctx = Context(engine, me, action, None, {"numbers": {"pb": 4, "save_dc": 10}, "effects": [effect]}, [target], target, cache)
    before = len(engine.events)
    repeat_saves.repeat_save(ctx, effect)
    return [e for e in engine.events[before:] if e.event_type == "SAVE_ROLLED"]


def test_control_an_ordinary_ability_repeats_for_an_ally_in_range():
    engine = helpers._engine(helpers._bundle("", [], BOW_KIT))  # AN starts close to ME
    _ally_frightened(engine, -100)
    rolls = _repeat_from(engine, EFFECT_FRIGHTENED, target=engine.state.actors[ME], zone=False)
    assert len(rolls) == 1


def test_zone_repeat_never_reaches_an_ally_the_area_did_not_choose():
    engine = helpers._engine(helpers._bundle("", [], BOW_KIT), foe_at=(40, 40))  # AN far outside the area
    ally = _ally_frightened(engine, -100)
    assert _repeat_from(engine, EFFECT_FRIGHTENED, target=engine.state.actors[ME], zone=True) == []
    assert any(c.condition_id.endswith("frightened") for c in ally.conditions.values())  # untouched
    # The creature the area chose is the one that repeats.
    assert len(_repeat_from(engine, EFFECT_FRIGHTENED, target=ally, zone=True)) == 1


def _action(*effects) -> SimpleNamespace:
    return SimpleNamespace(display_name="Test ability", range_ft=30, parameters={"typed": {"effects": list(effects)}})


def test_an_action_with_other_effects_stays_offered_when_nothing_can_repeat():
    engine = helpers._engine(helpers._bundle("", [], BOW_KIT))
    me = engine.state.actors[ME]
    candidate = SimpleNamespace(target_ids=(ME,))  # nothing poisoned
    # Antidote Pill: the Advantage clause still applies, so the action is not vetoed (None = no veto).
    assert repeat_saves.bell_candidate(engine, me, candidate, _action(ADVANTAGE_ON_POISON, REPEAT_POISON)) is None
    # A repeat that is the whole action has nothing to do, so it is vetoed as before.
    assert repeat_saves.bell_candidate(engine, me, candidate, _action(REPEAT_POISON)) is False


def test_printed_citations_point_at_the_clause_they_quote():
    alchemy = BIBLE.read_text(encoding="utf-8").splitlines()
    radiance = (APP / "authority" / "bible" / "02_aspects_of_the_dao" / "55_radiance.md").read_text(encoding="utf-8").splitlines()
    assert "Enduring Morning" in radiance[125]  # 55_radiance.md:126
    assert "Medicinal Smoke" in alchemy[48]  # 02_alchemy.md:49
    reviewed = APP / "authority" / "typed_mechanics" / "reviewed_final.d"
    for name in ("riders_c12.json", "review_sw-air.json"):
        cited = (reviewed / name).read_text(encoding="utf-8")
        assert "55_radiance.md:132" not in cited and "02_alchemy.md:50" not in cited, name
