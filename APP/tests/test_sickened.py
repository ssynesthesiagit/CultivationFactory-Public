"""Sickened (Disease; fight audit 2026-09-29: "Condition not in the rules file: sickened"): Disadvantage on Constitution
checks and Concentration saves, and healing halved."""

from combat import concentration, typed_executor
from tests.generic_reactions_support import REACTOR as ME, _engine


def _ctx(engine, actor, target):
    action = next(iter(engine.action_catalog.values()))
    return typed_executor.Context(engine, actor, action, None, {"numbers": {"pb": 4, "save_dc": 15}}, [target], target, {})


def test_sickened_presses_concentration_con_checks_and_halves_healing():
    engine = _engine()
    me = engine.state.actors[ME]
    typed_executor.run_effects(_ctx(engine, me, me), [{"type": "condition", "condition": "sickened", "applies_to": "self", "expires_on": "UNTIL_REMOVED"}])
    assert not any(e.event_type == "GM_RIDER" and "not in the rules file" in str(e.payload) for e in engine.events)
    assert concentration.save_mode(engine, me) == "DISADVANTAGE"
    assert typed_executor.check_mode(me, "CON") == "DISADVANTAGE" and typed_executor.check_mode(me, "STR") == "NORMAL"
    assert typed_executor._reduced_healing(engine, me, 10) == 5
