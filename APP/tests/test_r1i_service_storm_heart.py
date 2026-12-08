"""Storm-Heart table choices with legal Charges and interrupted-strike controls.

riders/c13 (14cd285f, C13r3.review.md) requires hostile precharging by a
real hit. lock7-punishment-aegis (e48f3767, L7aegis2.review.md) stops the
strike when a pre-effect paralyzes its attacker. Both reviews approve the lanes.
"""
import pytest
from combat.gate5_service import CombatService
from tests.h1_support import ROOT
from tests.r1i_service_support import fixture, candidate, force_ai_candidate, charge_setup, commit_charge, immobilize_on_action, OWNER, FOE
from tests.test_auto_martial import AXE_KIT

STORM = "TAL_LIGHTNING_STORM_HEART_ENGINE"




def test_storm_step_respects_effective_zero_speed_off_turn(tmp_path):
    test_storm_step_is_immediate_table_choice_and_reload(tmp_path, True, True, False, "speed_zero")




def test_storm_step_paralyzed_during_triggering_action_commit_reload(tmp_path):
    """lock7-punishment-aegis, approved L7aegis2.review.md: no strike while Paralyzed."""
    def setup(bundles):
        charge_setup(bundles)
        immobilize_on_action("Lightning Lash: Jolt", "paralyzed")(bundles)
    combat, table, mid, send, commit = fixture(tmp_path, [STORM, "TAL_LIGHTNING_CRACKLING_ARROW"],
        foe_ac=0, bundle_transform=setup)
    commit_charge(table, mid, send, FOE)
    before = combat._load_session(mid).engine.state.actors[OWNER].model_copy(deep=True)
    sequence = combat._load_session(mid).engine.state.event_sequence
    cid = candidate(table, mid, "Lightning Lash: Jolt", FOE)
    answers, seen = [], []
    for _ in range(12):
        result = send(cid, answers)
        if result["status"] == "COMMITTED":
            break
        assert result["status"] == "REACTION_REQUIRED", result
        p = result["reaction"]
        source = p["context"]["reaction_source_id"]
        seen.append(source)
        assert not source.endswith("storm_heart_step")
        a = {**p["context"], "selection": "USE"}
        if p.get("choice"):
            a["option_ids"] = ["move"] if source.endswith("storm_heart") else [p["choice"]["options"][0]["id"]]
        answers.append(a)
    # As in the Black Claw case, lock7-punishment-aegis (e48f3767,
    # L7aegis2.review.md) prevents a strike after its pre-effect paralyzes us.
    assert result["status"] == "COMMITTED" and "choice:needle.storm_heart" not in seen
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    owner = loaded.engine.state.actors[OWNER]
    assert owner.position == before.position and owner.movement_remaining_ft == before.movement_remaining_ft
    assert any(c.condition_id == "condition:typed.paralyzed" for c in owner.conditions.values())
    assert not any(e.event_type == "ATTACK_ROLLED" and e.actor_id == OWNER
                   for e in loaded.engine.events if e.sequence > sequence)
    assert loaded.mechanical.replay()["status"] == "PASS"
