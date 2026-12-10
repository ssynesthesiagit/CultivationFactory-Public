"""Service regressions for stored native-save grants and Speech bonus transport."""
import pytest

from tests.cw2_service_support import add_action
from tests.worker2_support import ALLY, FOE, candidate, fixture, reload, settle, turn


@pytest.mark.parametrize('forced_mode, expected', [(None, 'ADVANTAGE'), ('DISADVANTAGE', 'NORMAL')])
def test_speech_concentration_save_keeps_numeric_support_and_unsimplified_modes(
        tmp_path, monkeypatch, forced_mode, expected):
    """A fake scalar provider isolates transport; ownership policy is tested separately.

    Stable Modulation creates the real held grant. The scenario action invokes
    Speech's production concentration_save effect, as Locked Breath Method does.
    No engine/save/collector is replaced, and no live client is involved.
    """
    from combat import support_values
    from combat.concentration import MODE
    from combat.gate2_engine import SYSTEM_CONCENTRATION

    calls = []

    def bonus(engine, provider, beneficiary, source, purpose):
        calls.append((provider.entity_id, beneficiary.entity_id, source, purpose))
        return 4

    monkeypatch.setattr(support_values, 'resolve_save_bonus', bonus)

    def prepare(bundles):
        add_action(bundles[2], 'Press held breath', [
            {'type': 'concentration_save', 'applies_to': 'target',
             **({'mode': forced_mode} if forced_mode else {})}])
        if forced_mode:
            add_action(bundles[0], 'Persistent save support', [
                {"roll_target": {'kind': 'save', 'next': False, 'against': [], 'abilities': ['CON'], 'preview': {'kind': 'save', 'group': 'constitution saving throws'}, 'inside': {'saves': ['CON']}}, 'type': 'advantage', 'on': 'Constitution saving throws', 'applies_to': 'target',
                 'duration': {'kind': 'until_removed'}}])

    talents = ['TAL_QIWEAVING_TURBULENT_FIELD', 'TAL_QIWEAVING_STABLE_MODULATION']
    combat, table, mid = fixture(tmp_path, [], ally_talents=talents,
                                bundle_transform=prepare, named=True, seed='VESSEL-REVIEW-SPEECH')
    if forced_mode:
        settle(table, mid, candidate(combat, mid, 'Persistent save support', target=ALLY).candidate_id)
    turn(table, mid, ALLY)
    settle(table, mid, candidate(combat, mid, 'Turbulent Field + Stable Modulation', target=ALLY).candidate_id)
    before = reload(tmp_path, mid)
    held = {iid for iid, c in before.state.actors[ALLY].conditions.items() if c.condition_id == MODE}
    assert held and before.state.actors[ALLY].concentration is not None
    turn(table, mid, FOE)
    settle(table, mid, candidate(combat, mid, 'Press held breath', target=ALLY).candidate_id)
    engine = reload(tmp_path, mid)
    rolled = [r for r in engine.rolls if r.actor_id == ALLY and r.reason == f'SAVE:{SYSTEM_CONCENTRATION}:CON']
    assert len(rolled) == 1 and rolled[0].mode == expected
    assert calls and calls[0][:2] == (ALLY, ALLY) and calls[0][3] == 'concentration'
    assert rolled[0].modifier == engine.state.actors[ALLY].saving_throws['CON'] + 4
    assert not held.intersection(engine.state.actors[ALLY].conditions)


