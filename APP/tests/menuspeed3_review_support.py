"""Shared offline menu-embedding fixture and placement payload for the menuspeed3 tests."""

import pytest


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
