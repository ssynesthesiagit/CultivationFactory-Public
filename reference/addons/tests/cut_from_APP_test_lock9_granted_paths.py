# Cut from APP/tests/test_lock9_granted_paths.py by ENGINEIN1AF1: these tests use combat.ext modules archived to reference/addons/combat/ext. Not collected by APP.
"""C16 granted movement uses native OAs, checkpoints, geometry and saved receipts."""
import pytest

from combat import ext, granted_movement
from combat.ext import granted_moves
from combat.gate2_runtime_models import ActionIntent, Position
from combat.gate5_service import CombatService
from tests import lock8_support as S
from tests.h1_support import ROOT, script
from tests.test_lock_choices import install
from tests.test_lock2_persistence import act
from tests.test_tabletop_hunt6 import table_fight, on_hold, HOLD, LEFT, ALLY, RIGHT, PROJECTS

PATROL = "GUARDIAN_BASE_PATROL_PRACTICE"
INTERPOSE = "GUARDIAN_CORE_INTERPOSE"
MERCIFUL = "TAL_IRON_FIST_MERCIFUL_HAND"


@pytest.mark.parametrize("use", [True, False])
@pytest.mark.parametrize("mover", [LEFT, ALLY])
@pytest.mark.parametrize("native_oa", [False, True])
def test_patrol_grant_oa_pause_commit_reload_and_replay(monkeypatch, tmp_path, use, mover, native_oa):
    from combat.tabletop import ButtonStore
    ButtonStore(tmp_path / "tabletop_buttons").save_reactions(PROJECTS["right"], {"mode": "ask"}, {"opportunity_attack"})
    combat, table, mid = table_fight(tmp_path, [PATROL], ally_talents=[])
    if native_oa:
        # Exercise the native legacy resolver with its actual melee profile,
        # while keeping the accepted Table fixture's actor identities/roster.
        from combat.gate2_runtime_content import BASIC_MELEE
        from tests.h1_support import FOE as H1_FOE
        monkeypatch.setitem(BASIC_MELEE, RIGHT, BASIC_MELEE[H1_FOE])
    def grant(engine):
        actor = engine.state.actors[mover]
        assert engine._active_intent.actor_id == LEFT
        if native_oa:
            engine.typed_actor_ids.remove(RIGHT)
        try:
            spent = granted_moves.commit(engine, actor, (actor.position, Position(x=2, y=actor.position.y)), PATROL,
                                         budget_ft=5, provokes=True)
        finally:
            if native_oa:
                engine.typed_actor_ids.add(RIGHT)
        assert spent == 5
    on_hold(monkeypatch, grant)
    state = table.state(mid)
    menu = state["menu"]
    cid = next(g["options"][0]["candidate_id"] for g in menu["actions"] if g["source_definition_id"] == HOLD)
    before = combat._load_session(mid).engine.state.model_dump(mode="json")
    def send(answers=()):
        return table.act(mid, cid, menu["decision_id"], menu["state_version"], state["last_sequence"], list(answers))
    paused = send()
    assert paused["status"] == "REACTION_REQUIRED"
    assert paused['reaction']['by'] == ('Left' if mover == LEFT else 'Ally')
    assert 'd20' not in paused['reaction']['moment']
    assert combat._load_session(mid).engine.state.model_dump(mode="json") == before
    response = {**paused["reaction"]["context"], "selection": "USE" if use else "DECLINE", "option_ids": []}
    answers = [response]
    for _ in range(12):
        result = send(answers)
        if result['status'] == 'COMMITTED':
            break
        assert result['status'] == 'REACTION_REQUIRED', result
        # A landed opportunity attack can expose the defender's own optional
        # defenses. Preserve the OA answer and decline those unrelated choices.
        answers.append({**result['reaction']['context'], 'selection': 'DECLINE', 'option_ids': []})
    else:
        pytest.fail('opportunity attack did not finish after its follow-up choices')
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    assert loaded.engine.state.actors[mover].position == Position(x=2, y=4 if mover == LEFT else 5)
    assert loaded.engine.state.actors[mover].movement_remaining_ft == before["actors"][mover]["movement_remaining_ft"]
    assert loaded.engine.state.actors[RIGHT].reaction_available is not use
    attacks = [ev for ev in loaded.engine.events if ev.event_type == 'ATTACK_ROLLED' and ev.actor_id == RIGHT]
    assert bool(attacks) is use
    assert all(ev.target_ids == (mover,) for ev in attacks)
    assert getattr(loaded.engine, '_reaction_trigger', None) is None
    assert loaded.mechanical.replay()["status"] == "PASS"
