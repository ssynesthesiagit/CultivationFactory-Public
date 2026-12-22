"""Archived with the Kensei add-on (STRIPALL): Severing Palm's Arm effect and
its generated status reading lived in reference/addons/combat/ext/kensei.py
and generated_status_text.py, so this test no longer runs in APP. Main's
MAINREDEMB12 also cut the Sand Grip escape test (its Dig free action was
sand_burial add-on only), so APP/tests/test_sphb1relf_integration.py is
gone entirely after the merge of main.
Function body verbatim from APP at f37b854cb0.
"""
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT
from tests.worker2_support import FOE, fixture, candidate, settle


def test_severing_arm_keeps_its_printed_rules_after_commit_and_reload(tmp_path):
    from combat.condition_text import all_conditions
    from tests.cw2_service_support import add_action, seal

    source = 'tianxia.subpath.body.kensei.feature.severing_palm'

    def prepare(bundles):
        # Seal a producer for the exact existing Arm effect/source used by
        # Severing Palm. This checks presentation, not its attack/save eligibility.
        bundle = bundles[0]
        add_action(bundle, 'Prepare severed arm', [{'type': 'severing_arm',
                   'expires_on': 'END_OF_SOURCE_NEXT_TURN'}])
        action = bundle['action_catalog'][-1]
        old = action['source_definition_id']
        action['source_definition_id'] = source + '#arm'
        action['parameters']['typed']['source'] = source + '#arm'
        bundle['actor_template']['action_ids'] = [source + '#arm' if a == old else a
                                                  for a in bundle['actor_template']['action_ids']]
        seal(bundle)

    combat, table, mid = fixture(tmp_path, [source], primary='Stamina', bundle_transform=prepare)
    settle(table, mid, candidate(combat, mid, 'Prepare severed arm', target=FOE).candidate_id)
    saved = combat._load_session(mid).engine.state.model_dump(mode='json')
    resumed = TabletopService(CombatService(ROOT, tmp_path), tmp_path)
    for current in (table, resumed):
        foe = next(a for a in current.state(mid)['presentation']['actors'] if a['entity_id'] == FOE)
        row = next(c for c in foe['conditions'] if c['condition_id'] == 'condition:typed.severing_arm')
        assert row['rule_text']
        assert 'Disadvantage on' in row['rule_text'] and 'weapon attacks' in row['rule_text']
        assert 'cannot suffer multiple instances of the same Severing Palm effect' in row['rule_text']
        assert current.combat._load_session(mid).engine.state.model_dump(mode='json') == saved
    assert 'cannot suffer multiple instances of the same Severing Palm effect' in all_conditions()['severing_arm']['reading']
    cold = resumed.combat._load_session(mid)
    assert cold.verify()['status'] == cold.mechanical.replay()['status'] == 'PASS'
