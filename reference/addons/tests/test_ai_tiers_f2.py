"""Offline native F2 regressions; synthetic sheets, export-held combat runtime."""
from combat.ai_tactics import TurnPlan
from combat.gate4_controller import LocalDeterministicController
from tests.ai_tiers_native_support import fight, context_for, selected, OWNER, ROOT








def test_area_attack_spends_for_a_finishing_release_and_commits_reload(tmp_path):
    from combat.gate5_service import CombatService
    combat, mid, session = fight(tmp_path, ["FIRE_TAL_FIREBALL_ART"],
                                 foe_at={"x": 10, "y": 5}, foe_hp=25)
    combat.set_controller_mode(mid, actor_id=OWNER, controller_mode="LOCAL_AUTO")
    context = combat.ai_decision_context(combat._load_session(mid), progress_guard=True)
    choice, candidate = selected(context)
    assert "Fireball" in candidate.display_name and "Overheat" in candidate.display_name
    assert candidate.metadata["hostile_damage_by_id"]
    # Negative control: the old square-only estimate does not know which
    # enemy can be finished, and conserves the two extra CP instead.
    blind = context.model_copy(update={"legal_candidates": tuple(
        c.model_copy(update={"metadata": {k: v for k, v in c.metadata.items()
            if k not in {"hostile_damage_by_id", "placement_evaluation"}}})
        for c in context.legal_candidates)})
    assert "Overheat" not in selected(blind)[1].display_name
    assert combat.local_step(mid)["status"] == "COMMITTED"
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    assert loaded.engine.state.actors[OWNER].resources["resource:core.qi"] == 23
    assert loaded.verify()["status"] == loaded.mechanical.replay()["status"] == "PASS"










