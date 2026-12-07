"""Mirror-Water Reply table harness for the kept air/elevated reply files.

Copied from the moved test_mgr_t15_close_mirror_water_reply donor. Its ``dice``
helper patched the deleted hook registry; here it patches the surviving
d20_rewrite.rewrite instead.
"""
import json
from pathlib import Path
import zipfile

import pytest

from combat import ext  # noqa: F401 -- package import order
from combat.gate5_service import CombatService
from combat.tabletop import ButtonStore
from combat.tabletop_service import TabletopService

ROOT = Path(__file__).resolve().parents[1]
REPLY = 'TAL_WATER_MIRROR_WATER_REPLY'
CURRENT = 'WATER_BASE_SHAPE_CURRENT'
LASH = 'WATER_BASE_WATER_LASH'
OWNER, ALLY, FOE = ('actor:factory.' + pid for pid in ('aaaaaaaa', 'bbbbbbbb', 'ffffffff'))
AUTHORITY_DEPENDENCIES = (REPLY, CURRENT, LASH, 'WATER_BASE_WATER_INITIATION', 'WATER_BASE_RETURN_THE_FLOW')


def cold(path, mid):
    service = CombatService(ROOT, path)
    session = service._load_session(mid)
    assert session.verify()['status'] == session.mechanical.replay()['status'] == 'PASS'
    return service, TabletopService(service, path), session.engine


def native(path, *, owned=True, auto=False, preset=0, walls=None, team1=((3, 4), (3, 5))):
    mechanics = json.loads((ROOT / 'authority/Tianxia_Typed_Mechanics_Authority_R1.json').read_text())['mechanics']
    bases = [k for k, row in mechanics.items() if row.get('sphere_id') == 'tianxia.sphere.water' and row.get('kind') == 'base_ability']
    for actor, name in ((OWNER, 'Reply owner'), (ALLY, 'Protected ally'), (FOE, 'Missed attacker')):
        doc = {'identity': {'display_name': name, 'proficiency_bonus': 2, 'cultivation_level': 1,
                           'path': 'Qi Cultivation', 'key_ability': 'CON'},
            'ability_scores_and_statistics': {
                'abilities': [{'ability': a, 'score': 14, 'modifier': 2} for a in ('STR', 'DEX', 'CON', 'INT', 'WIS', 'CHA')],
                'primary_resource': {'name': 'Qi', 'maximum': 30}, 'armor_class': {'base_value': 14},
                'hit_points': {'maximum': 60}, 'speed': {'walking_ft': 30},
                'technique_save_dc': 16, 'technique_attack_bonus': 8},
            'equipment': [{'starting_kit': {'items': [{'item_id': 'tianxia.mortal.weapon.jian'}]}}],
            'spheres_and_talents': {'sphere_record_ids': ['tianxia.sphere.water'],
                'learned_talent_record_ids': [REPLY] if actor == OWNER and owned else [],
                'automatic_sphere_component_record_ids': bases}}
        pid = actor.removeprefix('actor:factory.')
        folder = path / 'portable_characters' / pid
        folder.mkdir(parents=True)
        with zipfile.ZipFile(folder / 'current.zip', 'w') as archive:
            archive.writestr('Tianxia_Owner_Character_Sheet_v1.json', json.dumps(doc))
        ButtonStore(path / 'tabletop_buttons').save_reactions(pid, {'mode': 'auto' if auto and actor == OWNER else 'ask', 'options': {REPLY: preset}}, {REPLY}, {REPLY: 3})
    service = CombatService(ROOT, path)
    saved = service.tabletop_maps.save({'display_name': 'Reply yard', 'width_squares': 10, 'height_squares': 9,
        'walls': [{'shape': 'rect', 'points': [[x, y], [x + 1, y + 1]]} for x, y in ([[5, 5]] if walls is None else walls)], 'starts': {'team1': [list(p) for p in team1], 'team2': [[4, 5]]}})
    mid = service.create_factory_match(project_ids=['aaaaaaaa', 'bbbbbbbb'], opponent_actor_ids=[FOE],
        control_modes={a: ('LOCAL_AUTO' if auto and a == OWNER else 'MANUAL') for a in (OWNER, ALLY, FOE)},
        arena_id='battlefield:map.' + saved['map_id'], match_seed='MGR-T15-REPLY')['match_id']
    return service, TabletopService(service, path), mid


def candidate(service, table, mid, name, target=None, at=None):
    state = table.state(mid)
    choices = [c for c in service._load_session(mid).engine.legal_candidates()
               if name in c.display_name and (target is None or target in c.target_ids)
               and (at is None or c.destination and (c.destination.x, c.destination.y) == at)]
    assert choices, (name, target)
    return min(choices, key=lambda c: (len(c.display_name), c.candidate_id)), state['last_sequence']


def settle(path, mid, selected, choose=lambda p: None, *, reject_invalid=False):
    c, sequence = selected
    answers, prompts = [], []
    for _ in range(24):
        service, table, _ = cold(path, mid)
        result = table.act(mid, c.candidate_id, c.decision_id, c.state_version, sequence, answers)
        if result['status'] == 'COMMITTED':
            return prompts
        assert result['status'] == 'REACTION_REQUIRED', result
        prompt = result['reaction']
        prompts.append(prompt)
        if reject_invalid and prompt['context']['reaction_source_id'] == 'choice:needle.subject_destination':
            from combat.gate5_service import CombatServiceError
            before = service._load_session(mid).engine.state.model_dump(mode='json')
            bad = {**prompt['context'], 'selection': 'USE', 'option_ids': ['cell:99,99']}
            with pytest.raises(CombatServiceError) as refused:
                table.act(mid, c.candidate_id, c.decision_id, c.state_version, sequence, [*answers, bad])
            # Gate 5 wraps the action refusal without committing the intent.
            from combat.diagnostics import ActionRefused
            assert refused.value.diagnostic.code == 'COMBAT_AI_INTENT_INVALID'
            assert isinstance(refused.value.__cause__, ActionRefused)
            assert cold(path, mid)[2].state.model_dump(mode='json') == before
            reject_invalid = False
        option = choose(prompt)
        answers.append({**prompt['context'], 'selection': 'USE' if option is not None else 'DECLINE',
                        'option_ids': [option] if option else []})
    raise AssertionError('too many prompts')


def turn(path, mid, actor):
    for _ in range(10):
        service, table, engine = cold(path, mid)
        if engine.state.current_actor_id == actor:
            return
        settle(path, mid, candidate(service, table, mid, 'End'))
    raise AssertionError('turn did not arrive')


def dice(monkeypatch, natural=1, save_natural=None):
    from combat.ext import d20_rewrite

    def reply_fixed(engine, roll, intent):
        return {'source_id': 'test:reply-dice', 'operation': 'replace', 'natural_result': save_natural if save_natural is not None and 'SAVE' in str(roll.reason).upper() else natural}

    monkeypatch.setattr(d20_rewrite, 'rewrite', reply_fixed)
