"""Origin-Spirit Vessel native values share one table-persisted round receipt."""
import pytest

from tests.worker2_support import OWNER, ALLY, FOE, fixture, candidate, settle, reload, turn
from tests.cw2_service_support import add_action
from tests.test_mgr_t14_spirit_vessel_value import VESSEL, LIFE, CHOICE, ROUND


def receipts(engine):
    return [e for e in engine.events if e.payload.get('receipt_kind') == 'origin_spirit_support_value']


def wound(bundles):
    add_action(bundles[0], 'Prepare wound', [{'type': 'damage', 'flat': 40,
        'damage_types': ['force'], 'applies_to': 'target'}])


def source_bound_owner(talents, *, score=14, actor_id=OWNER):
    """Compile the released Foundation installation, including its real pool.

    A bare Foundation id can project feature text without declaring the Dew
    resource; it is insufficient evidence for a paid supported method.
    """
    from tests.h1_support import sheet
    from combat.factory_compiler import compile_character
    from non_sphere_authority.foundation_mechanics import resolve_initial_foundation_mechanics, verified_foundation_records
    from stage2.formulas import evaluate_formula
    identity = 'origin_spirit_body_v0_2B'
    projection = resolve_initial_foundation_mechanics(verified_foundation_records()[identity],
        ['tianxia.path.spirit_awakening'], stage='Awakened')
    document = sheet(talents, cl=15, score=score, name='Wren', foundation={
        'foundation_id': identity, 'stage': 'Awakened', 'mechanics': projection,
        'resource': projection['initial_state']['resource']})
    document['ability_scores_and_statistics']['primary_resource']['maximum'] = 100
    document['ability_scores_and_statistics']['hit_points']['maximum'] += sum(
        evaluate_formula(r['formula']['root'], {'pb': 4}).value
        for r in projection['hp_maximum_modifiers'] if r['availability'] == 'available')
    return compile_character(document, actor_id=actor_id, reaction_plan={'ask': True})












def test_initial_source_projection_preserves_one_pb_maximum_hp(tmp_path):
    from non_sphere_authority.foundation_mechanics import resolve_initial_foundation_mechanics, verified_foundation_records
    from stage2.formulas import evaluate_formula
    from tests.h1_support import sheet
    from combat.factory_compiler import compile_character
    identity = 'origin_spirit_body_v0_2B'
    record = verified_foundation_records()[identity]
    projection = resolve_initial_foundation_mechanics(record, ['tianxia.path.spirit_awakening'], stage='Awakened')
    contribution = sum(evaluate_formula(r['formula']['root'], {'pb': 4}).value
                       for r in projection['hp_maximum_modifiers'] if r['availability'] == 'available')
    assert contribution == 4
    document = sheet([VESSEL, LIFE], cl=15, foundation={'foundation_id': identity, 'stage': 'Awakened', 'mechanics': projection})
    document['ability_scores_and_statistics']['hit_points']['maximum'] = 60 + contribution
    bundle = compile_character(document, actor_id=OWNER, reaction_plan={'ask': True})
    combat, table, mid = fixture(tmp_path, [VESSEL, LIFE], owner_bundle=bundle)
    assert reload(tmp_path, mid).state.actors[OWNER].maximum_hp == 64
    turn(table, mid, FOE)
    turn(table, mid, OWNER)
    assert reload(tmp_path, mid).state.actors[OWNER].maximum_hp == 64














def test_declined_native_guard_never_selects_or_spends_a_support_value(tmp_path):
    from tests.worker2_support import sealed_native_attack
    def prepare(bundles):
        sealed_native_attack(bundles[2], 'Incoming strike', modifier=30, attack_bonus=100, range_ft=60)
    combat, table, mid = fixture(tmp_path, [VESSEL, LIFE], owner_bundle=source_bound_owner([VESSEL, LIFE]),
                                bundle_transform=prepare, named=True)
    settle(table, mid, candidate(combat, mid, 'Borrowed Breath + Greater Invigorate', target=ALLY).candidate_id,
           picks={CHOICE: None})
    turn(table, mid, FOE)
    before = reload(tmp_path, mid)
    dew = before.state.actors[OWNER].resources['resource:foundation.spirit_source_dew']
    prompts = settle(table, mid, candidate(combat, mid, 'Incoming strike', target=ALLY).candidate_id,
        picks={'reaction:typed.foundation.origin_spirit_body_v0_2B.returning_source_guard': None, CHOICE: 'increase'})
    engine = reload(tmp_path, mid)
    assert not receipts(engine) and ROUND not in engine.state.actors[OWNER].turn_flags
    assert engine.state.actors[OWNER].resources['resource:foundation.spirit_source_dew'] == dew
    assert engine.state.actors[OWNER].reaction_available
    assert not any(p['context']['reaction_source_id'] == CHOICE for p in prompts)




def test_canonical_labels_without_native_compile_snapshot_never_qualify(tmp_path):
    def prepare(bundles):
        add_action(bundles[0], 'Label-only support', [{'type': 'temp_hp', 'flat': 7, 'applies_to': 'target'}],
                   typed={'source': 'LIFE_BASE_BORROWED_BREATH', 'sphere': 'tianxia.sphere.life'})
    combat, table, mid = fixture(tmp_path, [VESSEL, LIFE], bundle_transform=prepare)
    prompts = settle(table, mid, candidate(combat, mid, 'Label-only support', target=ALLY).candidate_id,
                     picks={CHOICE: 'increase'})
    engine = reload(tmp_path, mid)
    assert engine.state.actors[ALLY].temporary_hp == 7
    assert not receipts(engine) and ROUND not in engine.state.actors[OWNER].turn_flags
    assert not any(p['context']['reaction_source_id'] == CHOICE for p in prompts)
