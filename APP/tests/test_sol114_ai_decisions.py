"""AI reaction and area decisions through Table commit, reload and replay."""
import pytest

from combat.gate2_runtime_models import ActionDefinition, EconomyKind
from combat.gate4_context import build_decision_context
from combat.gate4_controller import LocalDeterministicController
from combat.gate4_adapters import ManualControllerAdapter
from combat.gate4_models import ReactionContext
from combat.gate4_policy import PolicyLibrary
from combat.gate5_service import CombatService
from tests import test_tabletop_hunt6 as H

GUARD = 'tianxia.path.body_refining.feature.stamina_guard'
FORM = 'tianxia.talent.destruction.calamity_form'


@pytest.mark.parametrize('pending', [0, 1, 3, 5, 7, 8])
def test_generic_reaction_selection_agrees_with_scores(pending):
    policy = PolicyLibrary(H.ROOT).fallback()
    ctx = ReactionContext(match_id='m', state_version=1, decision_id='d', checkpoint='cp',
        reactor_id='r', reaction_source_id='reaction:practice', pending_damage=pending,
        legal_reaction_ids=('reaction:practice',), resources={}, conditions=(), policy=policy)
    choice = LocalDeterministicController().choose_reaction(ctx)
    scores = {s.candidate_id: s.total for s in choice.record.scored_alternatives}
    assert choice.decision.selection == 'USE'
    assert scores[choice.record.selected_candidate_id] == max(scores.values())
    reserved = ctx.model_copy(update={'policy': policy.model_copy(update={
        'reaction_rules': {'reaction:practice': {'minimum_packet': 8}}})})
    choice = LocalDeterministicController().choose_reaction(reserved)
    assert choice.decision.selection == ('USE' if pending >= 8 else 'DECLINE')
    scores = {s.candidate_id: s.total for s in choice.record.scored_alternatives}
    assert scores[choice.record.selected_candidate_id] == max(scores.values())


def checked(combat, mid, tmp_path):
    loaded = CombatService(H.ROOT, tmp_path)._load_session(mid)
    assert loaded.engine.state == combat._load_session(mid).engine.state
    assert loaded.verify()['status'] == loaded.mechanical.replay()['status'] == 'PASS'
    return loaded.engine


def test_calamity_family_uses_safe_shape_on_actual_ai_turn(tmp_path, monkeypatch):
    combat, table, mid = H.table_fight(tmp_path, [FORM], ally_talents=[])
    combat.set_controller_mode(mid, actor_id=H.LEFT, controller_mode='LOCAL_AUTO')
    # Give the printed ability priority; placement still comes entirely from
    # production candidate generation, risk classification and controller.
    fallback = combat.policies.fallback()
    engine = combat._load_session(mid).engine
    form_ids = {sid for sid in engine.action_catalog if '.calamity_form.' in sid}
    policy = fallback.model_copy(update={'action_priorities': {
        sid: 2000 if sid.endswith('.line') else 1000 for sid in form_ids}})
    monkeypatch.setattr(combat.policies, 'for_actor', lambda _: (policy, True))
    ctx = build_decision_context(engine, policy, for_ai=True)
    placements = [c for c in ctx.legal_candidates if c.source_definition_id in form_ids]
    assert any(c.metadata.get('unavoidable_allies_in_area') for c in placements)
    assert any(c.metadata.get('hostiles_in_area') and not c.metadata.get('unavoidable_allies_in_area') for c in placements)
    choice = combat.controller.choose_primary_action(ctx)
    chosen = next(c for c in placements if c.candidate_id == choice.intent.candidate_id)
    state = table.state(mid)
    sequence = engine.state.event_sequence
    assert table.auto_step(mid, state['last_sequence'])['status'] == 'COMMITTED'
    loaded = checked(combat, mid, tmp_path)
    events = [e for e in loaded.events if e.sequence > sequence and '.calamity_form.' in (e.source_definition_id or '')]
    assert any(e.event_type == 'SAVE_ROLLED' and e.actor_id == H.RIGHT for e in events)
    assert not any(e.event_type == 'SAVE_ROLLED' and e.actor_id in {H.LEFT, H.ALLY} for e in events)
    assert not chosen.metadata.get('unavoidable_allies_in_area')
    assert '.sphere' in chosen.source_definition_id


