"""Ask-me and turn limits through the persisted table, using sealed rider data."""
import pytest

from tests.hunt36_support import LEFT, RIGHT, fight, turn, reload
IRON = 'tianxia.path.body_refining.feature.iron_fist'


@pytest.mark.parametrize('rider', ['tianxia.talent.iron_fist.form_talents_apply_1_form_per_unarmed_strike#rising_knee', 'TAL_IRON_FIST_CENTERED_BREATH'])
def test_free_ask_on_hit_riders_do_not_gate_the_composed_attack(tmp_path, rider):
    combat, table, mid = fight(tmp_path, [IRON, rider], cl=5, seed='PAYALT-FREE')
    turn(combat, table, mid)
    engine = reload(combat, mid)
    parent = next(a for a in engine.action_catalog.values() if a.display_name == 'Iron Fist attack')
    variant = next(a for a in engine.action_catalog.values()
                   if a.parameters.get('typed', {}).get('variant_of') == parent.source_definition_id
                   and a.parameters['typed'].get('modifier', {}).get('id') == rider)
    source = next(a.source_definition_id for a in engine.action_catalog.values()
                  if (a.parameters.get('attack_modifier_setting') or {}).get('family') == parent.source_definition_id
                  and a.parameters['attack_modifier_setting']['modifier'] == rider
                  and a.parameters['attack_modifier_setting']['field'] == 'on')
    menu = table.state(mid)['menu']
    payload = dict(actor_id=LEFT, decision_id=menu['decision_id'], state_version=menu['state_version'],
                   sources=[source], source_definition_id=variant.source_definition_id, request_id='free-hit')
    journal = combat._load_session(mid).store.journal_path.read_bytes()
    preview = table.preview_composition(mid, payload)
    assert any(o['target_ids'] == [RIGHT] for g in preview['menu']['actions'] for o in g['options'])
    assert combat._load_session(mid).store.journal_path.read_bytes() == journal
    # A deferred choice is not an embedded declaration-time effect. Its printed
    # hit prerequisites remain the resolver's responsibility, not attack admission.
    assert not variant.costs
    assert variant.parameters['typed']['effects'] == parent.parameters['typed']['effects']
    assert any(g['id'] == rider for g in variant.parameters['typed']['attack_modifier_loadout'])
