"""A second source exercises the general native journey declaration contract.

The plug-in hook registry (``combat.ext.hook``) was retired, so a new admission source is no longer registered by
decorating a function: ``combat.fact_consent_admission._schemas`` asks its three native providers directly, and a
source that is not one of them has to supply its own provider to that same list.  This test installs its second
source's schema the same way a real consumer would -- by adding a provider to the lookup -- and then exercises the
unchanged declaration contract (consent, privacy, expiry, refusal, world-owner input, cold reload) through the public
service surface.
"""

import pytest

from tests.hook_docs import catalogue
from tests.source_checkpoint_support import source_checkpoint
from combat import fact_consent_admission
from combat.fact_consent_admission import read
from combat.gate5_service import CombatService
from tests.h1_support import ROOT, sheet

SOURCE = 'tianxia.path.qi_cultivation.feature.qi_armor'
HOST = 'actor:factory.host'
GUEST = 'actor:factory.guest'


def install_source(monkeypatch, *providers):
    """Add this test's admission sources beside the native ones (the retired hook registry's only job)."""
    original = fact_consent_admission._schemas

    def _schemas(session, source, subject, kind):
        specs = list(original(session, source, subject, kind))
        specs.extend(spec for spec in (p(session, source, subject, kind) for p in providers) if spec is not None)
        return specs

    monkeypatch.setattr(fact_consent_admission, '_schemas', _schemas)


@pytest.mark.parametrize('signature', [
    'journey_source_sheet(sheet, session, actor_id)',
    'journey_acquisition(session, actor_id, source, payload, sheet)',
    'journey_initialize(session, actor_id)',
    'journey_initialized(session)',
    'journey_snapshot_actor(creature, session, actor_id, engine)',
    'journey_encounter_settled(session, actor_id, engine, creature)',
    'journey_scene_end(session, previous_scene_id, current_scene_id)',
    'fact_admission_schema(session, source, subject, kind)',
])
def test_native_admission_and_continuation_contracts_are_in_registry(signature):
    """New providers must find the native contracts in the catalogue itself."""
    registry = catalogue()
    assert signature in registry


def source_owned(session, source, subject, kind):
    """The source is owned when some live creature's compiled sheet carries it.

    Qi Armor is a compiled reaction, so it appears as a typed_reactions feature rather than as an
    action row's typed source; the ownership question is the same one the sheet answers.
    """
    if source != SOURCE:
        return False
    for actor in session.state['actors'].values():
        bundle = actor['bundle']
        if any(row.get('feature_id') == SOURCE for row in bundle.get('typed_reactions') or ()):
            return True
        if any(row.get('feature_id') == SOURCE for row in bundle.get('typed_passives') or ()):
            return True
        if any((row.get('parameters') or {}).get('typed', {}).get('source') == SOURCE
               for row in bundle.get('action_catalog') or ()):
            return True
    return False


def hospitality_schema(session, source, subject, kind):
    if source != SOURCE or kind != 'hospitality':
        return None
    if not source_owned(session, source, subject, kind):
        return None
    return {'value_type': 'flag', 'maximum_seconds': 60, 'description': 'Accept this exact hospitality offer.'}


def session_game(tmp_path, monkeypatch, owner=True):
    monkeypatch.setattr(CombatService, '_factory_owner_sheet',
                        lambda self, pid: sheet([SOURCE] if pid == 'host' and owner else [], cl=18, name=pid))
    arena = {'stable_id': 'battlefield:hospitality', 'display_name': 'Tea garden', 'width_squares': 8,
             'height_squares': 8, 'square_size_ft': 5, 'terrain_regions': [], 'starting_positions': {}}
    monkeypatch.setattr(CombatService, 'factory_arenas', lambda self: {'garden': arena})
    service = CombatService(ROOT, tmp_path)
    state = service.create_journey(project_ids=['host', 'guest'], arena_id='garden',
                                   positions={HOST: {'x': 2, 'y': 2}, GUEST: {'x': 3, 'y': 2}},
                                   base_paces={HOST: 5, GUEST: 5})
    jid = state['journey_id']

    def cold():
        return CombatService(ROOT, tmp_path)

    def act(payload, *, actor=GUEST):
        before = cold().journey_state(jid)
        return cold().journey_act(jid, before['revision'], actor, 'declare_fact', payload)

    payload = {'source': SOURCE, 'subject': GUEST, 'kind': 'hospitality', 'scope': 'tea-service-offer-one',
               'value': 1, 'expires_at': 60, 'readers': [HOST]}
    return cold, jid, act, payload


def test_second_source_native_consent_privacy_expiry_and_refusal(tmp_path, monkeypatch):
    cold, jid, act, payload = session_game(tmp_path, monkeypatch)
    install_source(monkeypatch, hospitality_schema)
    after = act(payload)
    assert cold().journey_state(jid) == after
    session = cold().journeys.load(jid)
    assert read(session, SOURCE, GUEST, 'hospitality', payload['scope'], HOST)['value'] == 1
    after = act({**payload, 'value': 0, 'readers': []})
    session = cold().journeys.load(jid)
    assert read(session, SOURCE, GUEST, 'hospitality', payload['scope'], HOST) is None
    assert read(session, SOURCE, GUEST, 'hospitality', payload['scope'], GUEST)['value'] == 0
    event = after['events'][-1]
    assert event['kind'] == 'FACT_DECLARED' and 'value' not in event and 'readers' not in event
    cold().journey_act(jid, after['revision'], GUEST, 'wait', {'seconds': 60})
    assert read(cold().journeys.load(jid), SOURCE, GUEST, 'hospitality', payload['scope'], GUEST) is None


@pytest.mark.parametrize('guard', ['wrong_owner', 'unknown_source', 'wrong_subject', 'expiry', 'value_type', 'spoof_authority'])
def test_general_native_admission_guards_are_default_inert(tmp_path, monkeypatch, guard):
    cold, jid, act, payload = session_game(tmp_path, monkeypatch, owner=guard != 'wrong_owner')
    install_source(monkeypatch, hospitality_schema)
    actor = GUEST
    if guard == 'unknown_source':
        payload['source'] = 'unknown-source'
    if guard == 'wrong_subject':
        actor = HOST
    if guard == 'expiry':
        payload['expires_at'] = 61
    if guard == 'value_type':
        payload['value'] = 'yes'
    if guard == 'spoof_authority':
        payload['authority'] = 'gm'
    before = cold().journey_state(jid)
    with pytest.raises(ValueError):
        act(payload, actor=actor)
    assert cold().journey_state(jid) == before


def hospitality_world_schema(session, source, subject, kind):
    if kind != 'ambient_qi':
        return None
    if hospitality_schema(session, source, subject, 'hospitality') is None:
        return None
    return {'value_type': 'flag', 'maximum_seconds': 60, 'authority': 'table_owner',
            'description': 'The native world owner records whether ambient Qi is present.'}


def test_world_input_is_separate_from_party_consent_and_survives_reload(tmp_path, monkeypatch):
    cold, jid, act, payload = session_game(tmp_path, monkeypatch)
    install_source(monkeypatch, hospitality_schema, hospitality_world_schema)
    world = {**payload, 'kind': 'ambient_qi'}
    before = cold().journey_state(jid)
    with pytest.raises(ValueError, match='table-owner'):
        act(world)
    assert cold().journey_state(jid) == before
    after = cold().journey_world_fact(jid, before['revision'], world)
    assert cold().journey_state(jid) == after
    record = read(cold().journeys.load(jid), SOURCE, GUEST, 'ambient_qi', payload['scope'], HOST)
    assert record['authority'] == 'table_owner' and record['value'] == 1
    assert after['events'][-1]['kind'] == 'WORLD_FACT_DECLARED' and 'value' not in after['events'][-1]
    with pytest.raises(ValueError, match='private consent'):
        cold().journey_world_fact(jid, after['revision'], payload)
    assert cold().journey_state(jid) == after
    with pytest.raises(ValueError, match='changed'):
        cold().journey_world_fact(jid, before['revision'], world)
    assert cold().journey_state(jid) == after


def test_second_production_consumer_native_scene_end_without_contract_owner(tmp_path, monkeypatch):
    cold, jid, act, payload = session_game(tmp_path, monkeypatch, owner=False)
    install_source(monkeypatch, hospitality_schema)
    before = cold().journey_state(jid)
    after = cold().journey_end_scene(jid, before['revision'], 'The tea-house meeting ends and the guests leave.')
    assert cold().journey_state(jid) == after
    declarations = [r for r in after['fact_consent_admission']
                    if (r['source'], r['kind']) == ('system:journey.scene', 'scene_end')]
    assert len(declarations) == 1, 'One scene end records exactly one world fact, never a second copy.'
    record = after['fact_consent_admission'][-1]
    assert record['source'] == 'system:journey.scene' and record['kind'] == 'scene_end'
    assert record['authority'] == 'table_owner'
    assert after['events'][-1]['declaration_receipt'] == record['receipt_id']
    assert after['scene_number'] == 1
    assert after['actors'][GUEST]['resources'] == before['actors'][GUEST]['resources']
    ordinary = {k: v for k, v in record.items() if k in payload}
    ordinary['expires_at'] = 1
    with pytest.raises(ValueError, match='table-owner'):
        act(ordinary, actor=record['subject'])
