"""Ink's printed creature effects through table commits and deterministic replay."""
import pytest

from combat import typed_executor as te, zones
from tests.r1i_service_support import fixture, candidate, force_ai_candidate, OWNER, FOE, SECOND
from tests.test_r1i_round3 import resolve, reload

INK = "tianxia.talent.ink."






def owner_turn(table, mid, commit, who=OWNER):
    while table.state(mid)["menu"]["actor_id"] != who:
        commit(table.state(mid)["menu"]["end_turn"])






def test_press_mark_successful_hostile_save_leaves_no_mark(tmp_path):
    combat, table, mid, send, commit = fixture(tmp_path, ["INK_BASE_PRESS_MARK"], owner_dc=-40)
    resolve(combat, mid, send, candidate(table, mid, "Press Mark", FOE), {})
    engine = reload(tmp_path, mid)
    assert not te.bears_mark(engine.state.actors[FOE], OWNER, "ink_mark")


def test_scripture_prison_success_penalties_end_on_targets_turn(tmp_path):
    combat, table, mid, send, commit = fixture(tmp_path, [INK + "scripture_prison"], owner_dc=-40)
    commit(candidate(table, mid, "Scripture Prison", FOE))
    engine = reload(tmp_path, mid)
    target = engine.state.actors[FOE]
    denied = next(c for c in target.conditions.values() if c.condition_id == "condition:typed.reaction_denied")
    assert denied.expires_on.startswith(f"START_OF_TURN_AT:{FOE}:")
    assert engine._effective_speed(target) == 20
    commit(table.state(mid)["menu"]["end_turn"])
    owner_turn(table, mid, commit, FOE)
    engine = reload(tmp_path, mid)
    assert engine._effective_speed(engine.state.actors[FOE]) == 30
    assert not [c for c in engine.state.actors[FOE].conditions.values() if c.condition_id == "condition:typed.reaction_denied"]


@pytest.mark.parametrize("dc", [1, 50])
def test_scripture_prison_action_escape_success_and_failure(tmp_path, dc):
    combat, table, mid, send, commit = fixture(tmp_path, [INK + "scripture_prison"], owner_dc=dc,
        foe_score=30, bundle_transform=lambda bs: bs[1]["actor_template"]["saving_throws"].update(DEX=-100))
    commit(candidate(table, mid, "Scripture Prison", FOE))
    engine = reload(tmp_path, mid)
    restraint = next(c for c in engine.state.actors[FOE].conditions.values() if c.condition_id == "condition:typed.restrained")
    assert restraint.data["action_escape"]["dc"] == dc
    assert restraint.data["repeat_save"]["ability"] == "DEX"
    commit(table.state(mid)["menu"]["end_turn"])
    owner_turn(table, mid, commit, FOE)
    before, prompts = resolve(combat, mid, send, candidate(table, mid, "Escape source restraint"),
                              {"choice:needle.restraint_escape": "$first"})
    engine = reload(tmp_path, mid)
    assert bool([c for c in engine.state.actors[FOE].conditions.values() if c.condition_id == "condition:typed.restrained"]) == (dc == 50)
    checks = [e.payload for e in engine.events if e.event_type == "CHECK_ROLLED"]
    assert checks[-1]["ability"] == "STR" and checks[-1]["dc"] == dc
    assert any("Scripture Prison" in o["label"] for p in prompts for o in p["choice"]["options"])










