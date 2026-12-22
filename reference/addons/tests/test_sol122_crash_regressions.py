"""SOL122: execute every stale affordability caller through an actual fight path."""
import inspect

import pytest

from combat import ext, typed_reactions


@pytest.mark.parametrize("caller", [
    "misdirected_attack", "harmonious_body", "turn_the_pursuer", "evade",
    "_consents_to_payment", "_offer_grip",
])
def test_all_affordability_callers_reach_the_engine_aware_contract(caller, tmp_path, monkeypatch):
    original = typed_reactions._generic_affordable
    seen = []

    def affordable(engine, actor, row):
        seen.append(inspect.currentframe().f_back.f_code.co_name)
        assert engine.state.actors[actor.entity_id] is actor
        return original(engine, actor, row)

    monkeypatch.setattr(typed_reactions, "_generic_affordable", affordable)
    if caller == "misdirected_attack":
        from tests.test_h2_redirect_reactions import test_misdirected_attack_turns_the_opportunity_attack_on_the_attackers_ally as run
        run()
    elif caller == "harmonious_body":
        from tests.test_h2_redirect_reactions import test_harmonious_body_on_a_failed_save_sends_the_attack_to_the_attackers_ally as run
        run()
    elif caller == "turn_the_pursuer":
        from tests import test_hunt22_pursuer as pursuer
        from combat.canonical import canonical_sha256
        create = pursuer.table_fixture
        def legacy_fixture(*args, configure=None, **kwargs):
            def with_legacy_row(bundles):
                configure(bundles)
                bundle = next(b for b in bundles if b["actor_id"] == pursuer.ME)
                # Old saved fights retain the generic row; new sheets use a
                # specialized passive. Exercise the retained loading path too.
                bundle["typed_reactions"].append({"block": "generic", "kind": "attack_declared",
                    "feature_id": pursuer.PURSUER, "costs": [
                        {"resource_id": "resource:core.resonance", "amount": 2}]})
                bundle.pop("bundle_sha256", None)
                bundle["bundle_sha256"] = canonical_sha256(bundle)
            return create(*args, configure=with_legacy_row, **kwargs)
        monkeypatch.setattr(pursuer, "table_fixture", legacy_fixture)
        pursuer.test_pursuer_attack_branch_table(tmp_path, False, False, False)
    elif caller == "evade":
        from tests.test_lock4_flowing_evasion import test_flowing_evasion_halves_only_positive_post_defense_attack_damage as run
        run(None, "R11-FLOWING")
    elif caller == "_consents_to_payment":
        from tests.test_sys_resources_states import test_karmic_exchange_turns_an_untyped_attackers_hit_into_a_miss_after_the_roll as run
        run()
    else:
        from tests.test_riders_c4 import test_thousand_grain_grip_worsens_the_escape_and_cuts_on_failure as run
        run()
    assert caller in seen, f"the fight did not exercise {caller}"


def test_empty_summon_ai_menu_ends_only_that_turn(tmp_path, monkeypatch):
    from tests.test_mmx102_player_summons_and_prompts import _fight, _advance, _commit, _press, OWNER
    from combat.gate4_context import build_decision_context
    from combat.gate3_reducer import canonical_state_sha256
    from combat.gate5_service import CombatService

    combat, table, mid = _fight(tmp_path, "MANUAL")
    for _ in range(12):
        if table.state(mid)["menu"]["actor_id"] == OWNER:
            break
        _advance(table, mid)
    menu = table.state(mid)["menu"]
    _commit(table, mid, _press(menu["actions"], "Bone Guard Manifestation"))
    _commit(table, mid, _press(table.state(mid)["menu"]["actions"], "Command Bone Guard"))
    for _ in range(12):
        state = table.state(mid)
        if "bone_guard" in state["menu"]["actor_id"]:
            break
        _advance(table, mid)
    else:
        pytest.fail("the summoned companion never took its turn")
    summon_id = state["menu"]["actor_id"]
    combat.set_controller_mode(mid, actor_id=OWNER, controller_mode="LOCAL_AUTO")
    ext.effects()
    monkeypatch.setitem(ext._HOOKS, "ai_candidate_allowed", [
        lambda engine, actor, *args: False if actor.summon else None])
    session = combat._load_session(mid)
    policy, _ = combat.policies.for_actor(summon_id)
    assert len(build_decision_context(session.engine, policy, for_ai=False).legal_candidates) > 1
    context = build_decision_context(session.engine, policy, for_ai=True)
    assert [c.kind for c in context.legal_candidates] == ["END_TURN"]
    start = session.engine.state.event_sequence
    assert table.auto_step(mid, state["last_sequence"])["status"] == "COMMITTED"
    session = combat._load_session(mid)
    assert session.engine.state.current_actor_id != summon_id
    assert session.engine.state.terminal_result is None
    assert any(e.event_type == "TURN_ENDED" and e.actor_id == summon_id and e.sequence > start
               for e in session.engine.events)
    loaded = CombatService(combat.source_root, tmp_path)._load_session(mid)
    assert canonical_state_sha256(loaded.engine.state) == canonical_state_sha256(session.engine.state)
    assert loaded.mechanical.replay()["status"] == "PASS"


def test_flat_damage_mark_bonus_is_one_defended_packet_at_the_table(tmp_path, monkeypatch):
    from tests.hunt15_support import fight, turn, act, reload, LEFT, RIGHT
    from combat.gate5_service import CombatService

    ext.effects()
    def saves(engine, roll, intent):
        if roll.actor_id == RIGHT and "SAVE" in str(roll.reason).upper():
            return {"source_id": "test:sol122.failed_save", "operation": "replace", "natural_result": 1}
    monkeypatch.setitem(ext._HOOKS, "d20_result", [saves])
    field = "tianxia.subpath.qi.ten_thousand_sword_array_cultivator.feature.sword_array_field"
    combat, table, mid = fight(tmp_path, ["TAL_DAEMONIC_CULTIVATION_DEMON_MARK"],
        right=[field], effects=[
            {"type": "damage", "flat": 4, "damage_types": ["force"], "applies_to": "target"}],
        target="HOSTILE_ENTITY")
    turn(table, mid, LEFT)
    def finish(source, target_id=None):
        answers = []
        for _ in range(12):
            result = act(table, mid, source, answers, target_id=target_id)
            if result["status"] != "REACTION_REQUIRED":
                return result
            prompt = result["reaction"]
            choice = prompt.get("choice")
            answers.append({**prompt["context"], "selection": "USE" if choice else "DECLINE",
                            "option_ids": [choice["options"][0]["id"]] if choice else []})
        pytest.fail("unending table prompts")
    assert finish("Demon Mark", RIGHT)["status"] == "COMMITTED"
    engine = reload(combat, mid)
    assert any(m.target_field == "typed_on_hit" for m in engine.state.actors[LEFT].modifiers.values())
    turn(table, mid, RIGHT)
    assert finish(field)["status"] == "COMMITTED"
    assert reload(combat, mid).state.actors[RIGHT].concentration is not None
    turn(table, mid, LEFT)
    engine = reload(combat, mid)
    start = engine.state.event_sequence
    assert finish("Test setup", RIGHT)["status"] == "COMMITTED"
    engine = CombatService(combat.source_root, tmp_path)._load_session(mid).engine
    packets = [e for e in engine.events if e.sequence > start and e.event_type == "DAMAGE_COMMITTED"]
    assert len(packets) == 1
    assert packets[0].payload["hp_damage"] == 8
    windows = [e for e in engine.events if e.sequence > start and e.event_type == "REACTION_WINDOW_OPENED"
               and e.payload.get("checkpoint") == "DAMAGE_APPLICATION"]
    assert len(windows) == 1
    checks = [e for e in engine.events if e.sequence > start and e.event_type == "SAVE_ROLLED"
              and e.actor_id == RIGHT and "CONCENTRATION" in str(e.payload).upper()]
    assert len(checks) == 1
    assert combat._load_session(mid).mechanical.replay()["status"] == "PASS"
