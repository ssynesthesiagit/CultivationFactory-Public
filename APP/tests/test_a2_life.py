"""Second-pass Life: real service/table intents, patient choices and cold reload."""
import pytest
from tests.worker2_support import OWNER, ALLY, FOE, fixture, candidate, settle, reload, turn
from tests.cw2_service_support import add_action

P = 'tianxia.talent.life.'
PULSE_ARRAY = P + 'greater_mend_greater_invigorate_pulse_array_treatment#pulse_array_treatment'
SHARED_HAND = P + 'shared_infirmary_hand_1_cp'
OTHER = 'actor:factory.worker2-ally3'
QI = 'resource:core.qi'


def find(combat, mid, *words, target=ALLY):
    e = combat._load_session(mid).engine
    return next(c for c in e.legal_candidates() if c.target_ids == (target,)
                and (a := e.action_catalog.get(c.source_definition_id)) and all(w in a.display_name for w in words))


def setup(bundles):
    for b in bundles:
        add_action(b, 'Injury', [{'type': 'damage', 'flat': 30, 'damage_types': ['force'], 'applies_to': 'target'}])
        add_action(b, 'Blind', [{'type': 'condition', 'condition': 'blinded', 'applies_to': 'target', 'expires_on': 'UNTIL_REMOVED'}])
        add_action(b, 'Poison', [{'type': 'condition', 'condition': 'poisoned', 'applies_to': 'target', 'expires_on': 'UNTIL_REMOVED'}])
        add_action(b, 'Seal', [{'type': 'mark', 'mark': 'Pulse Seal', 'applies_to': 'target', 'duration': {'kind': 'until_removed'}}])


def use(combat, table, mid, name, target, picks=None):
    return settle(table, mid, candidate(combat, mid, name, target=target).candidate_id, picks)


def conditions(e, target):
    return {r.condition_id for r in e.state.actors[target].conditions.values()}

















@pytest.mark.parametrize('blocked',['unsealed','hidden','full_hp'])
def test_array_excludes_unavailable_patients(tmp_path,blocked):
    def prepare(bundles):
        setup(bundles)
        add_action(bundles[0],'Invisible',[{'type':'condition','condition':'invisible','applies_to':'target','expires_on':'UNTIL_REMOVED'}])
    combat,table,mid=fixture(tmp_path,[PULSE_ARRAY],extra_allies=1,bundle_transform=prepare)
    use(combat,table,mid,'Seal',ALLY)
    use(combat,table,mid,'Injury',ALLY)
    if blocked!='unsealed':
        use(combat,table,mid,'Seal',OTHER)
    if blocked!='full_hp':
        use(combat,table,mid,'Injury',OTHER)
    if blocked=='hidden':
        use(combat,table,mid,'Invisible',OTHER)
    prompts=settle(table,mid,find(combat,mid,'Borrowed Breath','Pulse Array').candidate_id,{'choice:needle.life_patients':None})
    options=[o['id'] for p in prompts if p['context']['reaction_source_id']=='choice:needle.life_patients' for o in p['choice']['options']]
    assert OTHER not in options
    e=reload(tmp_path,mid)
    assert e.state.actors[OTHER].temporary_hp==0



@pytest.mark.parametrize('talent,label',[(PULSE_ARRAY,'Pulse Array Treatment'),(SHARED_HAND,'Shared Infirmary Hand')])
@pytest.mark.parametrize('malformed',[None,[], 'unrecorded permission'])
def test_malformed_body_contact_permission_fails_closed(tmp_path,talent,label,malformed):
    from combat.factory_compiler import compile_character
    from tests.h1_support import sheet
    doc=sheet([talent],cl=15)
    doc['identity']['path']='Body Refining'
    doc['path_and_subpath']={'life_contact_permissions':malformed}
    doc['ability_scores_and_statistics']['primary_resource']['maximum']=100
    bundle=compile_character(doc,actor_id=OWNER,reaction_plan={'ask':True})
    combat,table,mid=fixture(tmp_path,[talent],owner_path='Body Refining',owner_bundle=bundle,extra_allies=1,
        positions={OWNER:{'x':3,'y':6},ALLY:{'x':4,'y':6},FOE:{'x':6,'y':6},OTHER:{'x':7,'y':6}},bundle_transform=setup)
    for patient in (ALLY,OTHER):
        use(combat,table,mid,'Seal',patient)
        use(combat,table,mid,'Injury',patient)
    prompts=settle(table,mid,find(combat,mid,'Mend the Pulse',label).candidate_id,{'choice:needle.life_patients':None})
    options=[o['id'] for p in prompts if p['context']['reaction_source_id']=='choice:needle.life_patients' for o in p['choice']['options']]
    assert OTHER not in options
    e=reload(tmp_path,mid)
    assert e.state.actors[OTHER].current_hp==30
    assert not getattr(e,'_ext_failures_logged',set())
