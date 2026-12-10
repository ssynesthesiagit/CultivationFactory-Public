"""Shared offline menu-embedding fixture, placement payload and AUTO driver for the menuspeed3 tests."""

import pytest

from combat import placement_menu
from tests.worker2_support import OWNER


@pytest.fixture(autouse=True)
def offline_menu_embeddings(monkeypatch):
    from types import SimpleNamespace
    from combat import menu_rank
    monkeypatch.setattr(menu_rank, '_CLIENT', SimpleNamespace(
        embed=lambda texts: [[1.0, 0.0] for _ in texts],
        prefetch=lambda *args, **kwargs: None))


def payload(root, aim=None):
    result = {key: root.model_dump(mode='json')[key] for key in (
        'candidate_id', 'decision_id', 'state_version', 'actor_id',
        'target_ids', 'destination', 'option_ids')}
    if aim is not None:
        result['placement_destination'] = aim.model_dump(mode='json')
    return result


def drive_auto(combat, mid, root, monkeypatch, mode, aim=None):
    """Select through the real AUTO transport, with an offline decision source."""
    from types import SimpleNamespace
    from combat.gate2_runtime_models import ActionIntent
    from combat.gate5_service import AI_RESPONSE_SCHEMA
    combat.set_controller_mode(mid, actor_id=OWNER, controller_mode=mode)
    submitted = payload(root, aim)
    if mode == 'LOCAL_AUTO':
        original = combat.controller.choose_primary_action
        def choose(context):
            choice = original(context)
            intent = ActionIntent(intent_id='intent:placement-regression', **submitted)
            return choice.model_copy(update={'intent': intent, 'record': choice.record.model_copy(
                update={'selected_candidate_id': root.candidate_id, 'selected_option_ids': ()})})
        monkeypatch.setattr(combat.controller, 'choose_primary_action', choose)
    else:
        calls = []
        def complete(**kwargs):
            import json
            calls.append(kwargs)
            answer = submitted
            if kwargs['purpose'] == 'combat_placement':
                frame = json.loads(kwargs['prompt_text'].split('\n\n', 1)[1])
                from combat.candidate_knowledge import query as observed
                engine = combat._load_session(mid).engine
                with observed(engine):
                    native = list(placement_menu.cells(engine, root))
                assert frame['legal_placements']
                assert [p['placement_destination'] for p in frame['legal_placements']] == [
                    c.destination.model_dump(mode='json') for c in native]
                answer = {**submitted, 'placement_destination': native[-1].destination.model_dump(mode='json')}
            return {'value': {'schema': AI_RESPONSE_SCHEMA, 'action_intent': answer},
                    'provider_id': 'test:offline', 'model': 'fake'}
        combat.ai_provider = SimpleNamespace(status=lambda: {'ready': True}, complete_json=complete)
    result = combat.auto_step(mid)
    assert result['status'] == 'COMMITTED', result
    if mode == 'API_AUTO':
        assert len(calls) == (1 if aim is not None else 2)
