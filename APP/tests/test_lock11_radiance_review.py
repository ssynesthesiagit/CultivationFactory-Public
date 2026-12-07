"""Searing Halo observes native turn-boundary repeat-save provenance."""
import json
import zipfile

import pytest

from combat.gate2_engine import Gate2Engine
from combat.gate5_service import CombatService
from combat.tabletop import ButtonStore
from combat.tabletop_service import TabletopService
from tests import event_hook_support
from tests.h1_support import ROOT, sheet
from tests.r10_fixup_support import cast_sender, commit
from tests.test_hidden_targeting import turn
from tests.test_lock2_persistence import act

OWNER, FOE = 'actor:factory.aaaaaaaa', 'actor:factory.ffffffff'
P = 'tianxia.talent.radiance.'


def table(tmp_path, features, *, mode='ask', hp=100, kind='Undead'):
    for pid in ['aaaaaaaa', 'ffffffff']:
        doc = sheet(features if pid == 'aaaaaaaa' else ['SAND_BASE_SCOURING_HAND'], cl=20)
        doc['identity']['display_name'] = 'Lightkeeper' if pid == 'aaaaaaaa' else 'Grave sentinel'
        doc['ability_scores_and_statistics']['hit_points']['maximum'] = hp if pid == 'aaaaaaaa' else 100
        if pid == 'ffffffff' and kind:
            doc['identity']['creature_type'] = kind
        folder = tmp_path / 'portable_characters' / pid
        folder.mkdir(parents=True)
        with zipfile.ZipFile(folder / 'current.zip', 'w') as z:
            z.writestr('Tianxia_Owner_Character_Sheet_v1.json', json.dumps(doc))
    ButtonStore(tmp_path / 'tabletop_buttons').save_reactions('aaaaaaaa', {'mode': mode}, set(features))
    service = CombatService(ROOT, tmp_path)
    service.tabletop_maps.save({'display_name': 'Review light yard', 'width_squares': 12, 'height_squares': 8,
        'walls': [], 'starts': {'team1': [[3, 4]], 'team2': [[6, 4]]}})
    mid = service.create_factory_match(project_ids=['aaaaaaaa'], opponent_actor_ids=[FOE],
        control_modes={OWNER: 'MANUAL', FOE: 'MANUAL'}, arena_id='battlefield:map.review-light-yard',
        match_seed='L9-RADIANCE')['match_id']
    ui = TabletopService(service, tmp_path)
    turn(ui, mid, OWNER)
    return service, ui, mid


def checked(tmp_path, mid):
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    assert loaded.verify()['status'] == loaded.mechanical.replay()['status'] == 'PASS'
    return loaded.engine


def add_save_mode_observer(monkeypatch, callback):
    """The donor's save_mode hook ran inside the engine's own save-mode collection."""
    original = Gate2Engine._save_mode_contributions

    def wrapper(self, target, ability, dc, source_id, context):
        if source_id == 'test:original_fear':
            callback(self, target, ability, dc, source_id, dict(context))
        return original(self, target, ability, dc, source_id, context)

    monkeypatch.setattr(Gate2Engine, '_save_mode_contributions', wrapper)


@pytest.mark.parametrize('when', ['start', 'end'])
@pytest.mark.parametrize('kind,penalty,expected', [
    ('Undead', False, 'ADVANTAGE'), (None, False, 'NORMAL'),
    ('Undead', True, 'NORMAL'), (None, True, 'DISADVANTAGE')])
def test_native_repeat_fear_save_retains_source_and_uncancelled_modes(monkeypatch, tmp_path, when, kind, penalty, expected):
    service, ui, mid = table(tmp_path, [P + 'searing_halo'], kind=kind)
    commit(cast_sender(service, ui, mid, 'Searing Halo'))
    seen = []
    def observe(engine, target, ability, dc, source, context):
        if source == 'test:original_fear':
            seen.append(context)
    add_save_mode_observer(monkeypatch, observe)
    def fear(engine, event, kwargs):
        if event == 'HOLD_POSITION_COMMITTED' and kwargs.get('actor_id') == OWNER:
            a = engine.state.actors[OWNER]
            engine._apply_condition(a, 'condition:typed.frightened', 'test:original_fear', FOE,
                expires_on='UNTIL_REMOVED', data={'repeat_save': {'ability': 'WIS', 'dc': 100, 'when': when}})
            if penalty:
                engine._apply_condition(a, 'condition:typed.review_save_penalty', 'test:penalty', FOE,
                    expires_on='UNTIL_REMOVED', data={'rule': {'save_mode': {'WIS': 'DISADVANTAGE'}}})
    event_hook_support.after_each_event(monkeypatch, fear)
    assert act(ui, mid, 'system:combat.hold_position')['status'] == 'COMMITTED'
    assert act(ui, mid, 'end')['status'] == 'COMMITTED'
    if when == 'start':
        turn(ui, mid, OWNER)
    e = checked(tmp_path, mid)
    saves = [ev for ev in e.events if ev.event_type == 'SAVE_ROLLED' and ev.source_definition_id == 'test:original_fear']
    assert saves and all(ev.payload['mode'] == expected for ev in saves)
    assert seen and all(c['source_actor_id'] == FOE and c['named'] == ['frightened'] for c in seen)
    assert all(c['save_modes'] == (['DISADVANTAGE'] if penalty else []) for c in seen)
