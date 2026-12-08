"""HUNT12-35: an inactive 2x2 Warhorse at (6,4) overlaps wall (7,5).

Use public synthetic sheets and the retained seed/geometry. The setup hook
recreates the captured destroyed actor; the table then advances an AI turn.
The hunt's private character documents are not fixtures in the repository.
"""
import copy
import json
import zipfile

import pytest

from combat.gate2_runtime_models import Position
from combat.gate5_service import CombatService
from combat.tabletop_service import TabletopService
from tests.test_factory_live_match import ROOT, _install
from tests.test_lock2_persistence import act
from tests.test_mounts import bm


def mounted_table(tmp_path):
    document = copy.deepcopy(bm.SHEET)
    document['equipment'] = []
    document['spheres_and_talents'] = {
        'sphere_record_ids': [bm.BEASTMASTERY], 'learned_talent_record_ids': [],
        'automatic_sphere_component_record_ids': ['BEASTMASTERY_BASE_RIDER_PACKAGE']}
    path = tmp_path / 'portable_characters' / 'left'
    path.mkdir(parents=True)
    with zipfile.ZipFile(path / 'current.zip', 'w') as archive:
        archive.writestr('Tianxia_Owner_Character_Sheet_v1.json', json.dumps(document))
    _install(tmp_path, 'right')
    service = CombatService(ROOT, tmp_path)
    service.tabletop_maps.save({'display_name': 'Retained mount yard', 'width_squares': 12, 'height_squares': 10,
        'walls': [{'shape': 'rect', 'points': [[7, 5], [8, 6]]}],
        'starts': {'team1': [[5, 4]], 'team2': [[3, 4]]}})
    mid = service.create_factory_match(project_ids=['left'], opponent_actor_ids=['actor:factory.right'],
        control_modes={'actor:factory.left': 'MANUAL', 'actor:factory.right': 'MANUAL'},
        match_seed='HUNT12-35', arena_id='battlefield:map.retained-mount-yard')['match_id']
    return service, TabletopService(service, tmp_path), mid


def mount(engine):
    return next(a for a in engine.state.actors.values() if a.summon and a.summon.get('mountable'))


def test_active_mount_still_must_fit_the_map(tmp_path):
    service, _, mid = mounted_table(tmp_path)
    engine = service._load_session(mid).engine
    mount(engine).position = Position(x=6, y=4)
    with pytest.raises(ValueError, match='footprint position invariant'):
        engine._assert_invariants()


def test_inactive_creature_still_obeys_resource_and_economy_invariants(tmp_path):
    service, _, mid = mounted_table(tmp_path)
    engine = service._load_session(mid).engine
    actor = mount(engine)
    engine._defeat(actor, 'test:destroy')
    actor.position = Position(x=6, y=4)
    actor.action_available = True
    with pytest.raises(ValueError, match='inactive economy invariant'):
        engine._assert_invariants()
