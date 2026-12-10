"""Coordinated Movement through native learning, mapped actions and table replay.

The installed starting characters are deterministic, source-backed fixtures;
Athletics and Body Beyond Distance are learned through table advancement. No
owned passive, success receipt or initial Focus deficit is installed by a test.
"""
import copy
import json
import zipfile

import pytest

from canonical_catalog.service import CanonicalCatalogAuthorityService
from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.tabletop_service import TabletopService
from tests.h1_support import ROOT, sheet
from tests.auto8f1_table_support import candidate_id, reload_identical

SOURCE = 'ATHLETICS_BASE_COORDINATED_MOVEMENT'
TRAVEL = 'TAL_ATHLETICS_BODY_BEYOND_DISTANCE'
MERIDIAN = 'TAL_ATHLETICS_MERIDIAN_THREADING_DASH'
FOCUS = 'resource:core.martial_focus'
P, O = 'a1150031', 'a1150032'
A, B = FACTORY_ACTOR_PREFIX + P, FACTORY_ACTOR_PREFIX + O
BODY = 'tianxia.path.body_refining'
STOMP = 'tianxia.path.body_refining.feature.stomping_step'
ARENA = 'battlefield:map.coordinated-movement-scene'

# Explicit compiler inputs for the public export's static dependency closure.
INPUTS = ('combat/rules/feature_blocks.d/bodyb.json',
          'combat/rules/feature_blocks.d/auto8-athletics.json',
          'combat/rules/feature_blocks.d/mgr-t16-athletics-travel.json')


def table_for(combat, tmp_path):
    """A table with the real catalog the advancement APIs require."""
    table = TabletopService(combat, tmp_path)
    table.canonical_catalog = CanonicalCatalogAuthorityService(ROOT)
    return table


def scene(tmp_path, terrain=None):
    """Public synthetic battlefield built through the real owner map store.

    Earlier rounds used the retired owner arena battlefield:factory_pillar_arena,
    which new-fight creation no longer lists (it was a private fixture and the
    whole file failed at setup on public CI). The scene below is ordinary
    editor-map data saved through TabletopMapStore, so it needs no owner files.
    """
    maps = CombatService(ROOT, tmp_path).tabletop_maps
    maps.save({'display_name': 'Coordinated Movement scene', 'width_squares': 20,
               'height_squares': 12, 'terrain': list(terrain or [])})
    return ARENA


def setup(tmp_path, *, owner=True, mode='MANUAL', meridian=False, companion_traveller=False,
          positions=None, terrain=None):
    scene(tmp_path, terrain)
    for pid in (P, O):
        doc = sheet([STOMP], cl=15, name='Runner' if pid == P else 'Observer')
        doc['identity']['path_ids'] = [BODY]
        doc['path_and_subpath'] = {'path_record_id': BODY, 'path_record_ids': [BODY],
                                  'path_feature_record_ids': [STOMP]}
        folder = tmp_path / 'portable_characters' / pid
        folder.mkdir(parents=True)
        with zipfile.ZipFile(folder / 'current.zip', 'w') as archive:
            archive.writestr('Tianxia_Owner_Character_Sheet_v1.json', json.dumps(doc))
    combat = CombatService(ROOT, tmp_path)
    table = table_for(combat, tmp_path)
    table.add_advancement(P, 'sphere', 'tianxia.sphere.athletics')
    table.add_advancement(P, 'talent', TRAVEL)
    if companion_traveller:
        # The carried passenger owns the same printed travel talent, so its
        # own one-hour effect is active while it rides.
        table.add_advancement(O, 'sphere', 'tianxia.sphere.athletics')
        table.add_advancement(O, 'talent', TRAVEL)
    if meridian:
        table.add_advancement(P, 'talent', MERIDIAN)
    if not owner:
        # Remove the Sphere through the real durable learning API, after the
        # talent is learned. Its invalid dependent talent is not used below.
        table.remove_advancement(P, 'sphere', 'tianxia.sphere.athletics')
    cold = lambda: CombatService(ROOT, tmp_path)
    doc = cold()._factory_owner_sheet(P)
    assert (SOURCE in doc['spheres_and_talents']['automatic_sphere_component_record_ids']) == owner
    state = combat.create_journey(
        project_ids=[P, O], arena_id=ARENA,
        positions=positions or {A: {'x': 3, 'y': 6}, B: {'x': 10, 'y': 6}},
        base_paces={A: 3000, B: 3000}, control_modes={A: mode})
    jid = state['journey_id']

    def act(kind, payload=None, aid=A):
        service = cold()
        before = service.journey_state(jid)
        after = service.journey_act(jid, before['revision'], aid, kind, payload)
        assert cold().journey_state(jid) == after
        return after

    return cold, jid, act


def spend(cold, jid, act):
    state = act('activate', {'source': TRAVEL})
    assert state['actors'][A]['resources'][FOCUS] == 0
    # Its own printed clock ends the travel effect, without recovering Focus.
    state = act('wait', {'seconds': 3600})
    assert not state['actors'][A]['travel_effects']
    assert cold().journey_state(jid)['actors'][A]['resources'][FOCUS] == 0
    return state


def declare(act, source, path=()):
    return act('map_action_declare', {'source': source, 'economy': 'ACTION', 'path': list(path)})


def complete(act, state):
    return act('map_action_complete', {'id': state['actors'][A]['map_action']['id']})








@pytest.mark.parametrize('source', ['system:combat.dash', 'system:combat.disengage'])
def test_native_nonowner_and_held_focus_controls(tmp_path, source):
    cold, jid, act = setup(tmp_path)
    # Both the owner at full Focus and the genuinely nonowning second character
    # complete real Actions. Neither gains a resource or an owned receipt.
    for aid in (A, B):
        state = act('map_action_declare', {'source': source, 'economy': 'ACTION', 'path': []}, aid)
        act('map_action_complete', {'id': state['actors'][aid]['map_action']['id']}, aid)
    state = cold().journey_state(jid)
    assert state['actors'][A]['resources'][FOCUS] > 0
    assert not [e for e in state['events'] if e['kind'] == 'RESOURCE_GAINED']




def enter_combat(cold, jid):
    state = cold().journey_state(jid)
    return cold().journey_start_combat(jid, state['revision'], {A: 'team:a', B: 'team:b'})['match_id']


def take(cold, mid, *, label=None, option=None):
    for _ in range(10):
        service = cold()
        table = TabletopService(service, service.userdata_root)
        menu = table.state(mid)['menu']
        if menu['actor_id'] == A:
            break
        result = table.act(mid, menu['end_turn'], menu['decision_id'], menu['state_version'], 0, [])
        assert result['status'] == 'COMMITTED', result
    else:
        raise AssertionError('Runner never received a turn')
    cid = candidate_id(menu, label, exact=True)
    answers = []
    for _ in range(8):
        result = table.act(mid, cid, menu['decision_id'], menu['state_version'], 0, answers)
        if result['status'] == 'COMMITTED':
            return result
        assert result['status'] == 'REACTION_REQUIRED', result
        prompt = result['reaction']
        answer = {**prompt['context'], 'selection': 'DECLINE', 'option_ids': []}
        choice = prompt.get('choice')
        if choice:
            ids = [str(o['id']) for o in choice['options']]
            answer.update(selection='USE', option_ids=[option if option in ids else ids[0]])
        answers.append(answer)
    raise AssertionError('Action did not settle')


















def test_new_file_imports_no_private_test_modules():
    """Public-CI rule: this file must not import another test module (its helpers may be private)."""
    import ast
    from pathlib import Path
    tree = ast.parse(Path(__file__).read_text())
    private = [node.module for node in ast.walk(tree)
               if isinstance(node, ast.ImportFrom) and (node.module or '').startswith('tests.test_')]
    assert private == []
