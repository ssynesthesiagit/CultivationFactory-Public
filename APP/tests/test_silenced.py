"""Silencing is real (owner 2026-09-29): Silenced blocks abilities that need a voice (combat/speech.py), Breath Seal and
Locked Breath Method silence and press Concentration (combat/concentration.py save_mode), Speech-Knot Point fails the next
voiced ability. combat/ext/speech.py."""

import json

from combat import concentration, speech, typed_executor
from combat.factory_compiler import TYPED_AUTHORITY
from tests.h1_support import FOE as H1_FOE
from tests.test_auto_docket import DARK, ME, _fight, _names, _sheet

MECH = json.loads(TYPED_AUTHORITY.read_bytes())["mechanics"]


def _ctx(engine, actor_id, target_id):
    action = next(iter(engine.action_catalog.values()))
    return typed_executor.Context(engine, engine.state.actors[actor_id], action, None, {"numbers": {"pb": 4, "save_dc": 15}},
                                  [engine.state.actors[target_id]], engine.state.actors[target_id], {})


def _voiced(monkeypatch, record):
    monkeypatch.setattr(speech, "rules", lambda: {"needs_voice": {record: {"name": "test", "why": "you roar"}}})


def test_a_silenced_fighter_is_not_offered_an_ability_that_needs_its_voice(monkeypatch):
    engine = _fight(_sheet([*DARK]))
    _voiced(monkeypatch, "DARK_BASE_DARKNESS")
    assert "Darkness" in _names(engine)
    typed_executor.run_effects(_ctx(engine, H1_FOE, ME), [{"type": "condition", "condition": "silenced", "applies_to": "target", "expires_on": "UNTIL_REMOVED"}])
    assert speech.silenced(engine.state.actors[ME]) and "Darkness" not in _names(engine)


def test_breath_seal_silences_and_presses_concentration():
    engine = _fight(_sheet([*DARK]))
    foe = engine.state.actors[H1_FOE]
    seal = MECH["tianxia.talent.pressure_points.seal_talents_consume_1_point_on_target#breath_seal"]["effects"][0]
    typed_executor.run_effects(_ctx(engine, ME, H1_FOE), seal["on_fail"])
    assert speech.silenced(foe)
    engine._start_concentration(foe, "action:held")
    engine._concentration_check(foe, 4)
    rolled = next(e for e in reversed(engine.events) if e.event_type == "SAVE_ROLLED")
    assert rolled.payload["mode"] == "DISADVANTAGE"


def test_a_next_concentration_disadvantage_is_used_up():
    engine = _fight(_sheet([*DARK]))
    foe = engine.state.actors[H1_FOE]
    typed_executor.run_effects(_ctx(engine, ME, H1_FOE), [{"roll_target": {'kind': 'concentration', 'next': True, 'preview': {'kind': 'save', 'group': 'its next concentration saving throw'}}, "type": "disadvantage", "applies_to": "target", "on": "its next Concentration saving throw"}])
    assert concentration.save_mode(engine, foe) == "DISADVANTAGE"
    assert concentration.save_mode(engine, foe) is None



def test_locked_breath_forces_a_concentration_save_that_can_end_it(monkeypatch):
    engine = _fight(_sheet([*DARK]))
    foe = engine.state.actors[H1_FOE]
    engine._start_concentration(foe, "action:held")

    class Low:
        total = 1
    monkeypatch.setattr(engine, "_roll_save", lambda *args, **kwargs: Low())
    locked = MECH["tianxia.talent.pressure_points.foundation_points_seals_counterpoints#locked_breath_method"]["effects"][0]
    typed_executor.run_effects(_ctx(engine, ME, H1_FOE), locked["on_fail"])
    assert speech.silenced(foe) and foe.concentration is None
