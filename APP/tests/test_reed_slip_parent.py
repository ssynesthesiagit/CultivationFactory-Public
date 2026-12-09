"""Reed Slip whole printed parent through accepted, persisted table movement."""
import pytest

from combat.factory_compiler import compile_character
from tests.h1_support import sheet
from tests.worker2_support import OWNER, ALLY, FOE, fixture, reload, settle
POOL = 'resource:foundation.reed_flex'
SOURCE = 'foundation.weak_reed_tendons_v0_2B.reed_slip'
DESTINATION = 'choice:reed_slip.destination'
EXEMPTION = 'choice:reed_slip.exemption'
KIT = {'starting_kit': {'items': [{'item_id': 'tianxia.mortal.weapon.jian', 'name': 'Jian', 'quantity': 1}]}}


def act(table, mid, cid, answers=()):
    menu = table.state(mid)["menu"]
    return table.act(mid, cid, menu["decision_id"], menu["state_version"], 0, list(answers))


def setup(tmp_path, *, held=1, stage='Awakened', ask=True, prepare=False, foe_miss=False, far=False, status=None, exclusions=(), hostile=True):
    doc = sheet([], kit=KIT)
    doc['foundation'] = {'foundation_id': 'weak_reed_tendons_v0_2B', 'stage': stage,
        'resource': {'name': 'Reed Flex', 'resource_id': 'tianxia.resource.foundation.weak_reed_tendons_v0_2B',
                     'maximum': 1, 'current': held}}
    if status is not None:
        doc['foundation']['status'] = status
    if exclusions:
        doc['foundation']['suppressed_or_excluded_benefits'] = list(exclusions)
    if foe_miss:
        doc['ability_scores_and_statistics']['armor_class']['base_value'] = 100
    bundle = compile_character(doc, actor_id=OWNER, reaction_plan={'ask': ask})
    def transform(bundles):
        if foe_miss:
            from combat.canonical import canonical_sha256
            for bundle in bundles[1:]:
                for action in bundle['action_catalog']:
                    if action.get('parameters', {}).get('typed', {}).get('weapon'):
                        action['attack_bonus'] = -100
                        action['parameters']['typed']['attack_bonus'] = -100
                bundle.pop('bundle_sha256', None)
                bundle['bundle_sha256'] = canonical_sha256(bundle)
        if prepare:
            from tests.cw2_service_support import add_action
            for label, condition in [('Lie down', 'prone'), ('Bind self', 'restrained')]:
                add_action(bundles[0], label, [{'type': 'condition', 'condition': condition, 'applies_to': 'self'}], target='SELF')
    return fixture(tmp_path, [], owner_bundle=bundle, ask=ask, seed='REED-SLIP-PARENT',
        foe_kit=KIT, ally_kit=KIT, bundle_transform=transform,
        positions={OWNER: {'x': 3, 'y': 6}, FOE: {'x': 8 if far else 5, 'y': 6},
                   ALLY: {'x': 8 if far else 4, 'y': 7}},
        team_overrides={ALLY: 'team:opponents'} if hostile else {ALLY: 'team:factory', FOE: 'team:factory'})


def move_id(combat, mid, x=4, y=6):
    return next(c.candidate_id for c in combat._load_session(mid).engine.legal_candidates()
                if c.kind.value == 'MOVE' and c.destination.x == x and c.destination.y == y
                and c.destination.z == 0 and c.metadata.get('movement_mode', 'walk') == 'walk')


def drive(table, mid, cid, *, destination='step:3,5', exemption=FOE, decline=None):
    answers, prompts = [], []
    for _ in range(20):
        result = act(table, mid, cid, answers)
        if result['status'] == 'COMMITTED':
            return prompts
        assert result['status'] == 'REACTION_REQUIRED', result
        prompt = result['reaction']; prompts.append(prompt)
        rid = prompt['context']['reaction_source_id']
        selected = destination if rid == DESTINATION else exemption if rid == EXEMPTION else None
        if rid == decline:
            selected = None
        # Other creatures' native opportunity attacks remain active.
        answer = {**prompt['context'], 'selection': 'USE' if selected or 'opportunity' in rid else 'DECLINE'}
        if selected:
            answer['option_ids'] = [selected]
        answers.append(answer)
    raise AssertionError('choice loop')


def receipts(engine):
    return [e for e in engine.events if e.source_definition_id == SOURCE]


def test_paid_slip_selective_oa_commit_cold_reload_replay(tmp_path):
    combat, table, mid = setup(tmp_path)
    engine = combat._load_session(mid).engine
    assert not [r for r in engine.typed_reaction_rows[OWNER] if r.get('feature_id') == SOURCE]
    assert [r for r in engine.typed_passive_rows[OWNER] if r.get('block') == 'reed_slip']
    before = engine.state.actors[OWNER].movement_remaining_ft
    prompts = drive(table, mid, move_id(combat, mid))
    assert {DESTINATION, EXEMPTION} <= {p['context']['reaction_source_id'] for p in prompts}
    destinations = next(p['choice']['options'] for p in prompts
                        if p['context']['reaction_source_id'] == DESTINATION)
    assert not {'step:4,7', 'step:5,6', 'step:2,6'} & {option['id'] for option in destinations}
    engine = reload(tmp_path, mid)
    assert combat._load_session(mid).verify()['status'] == 'PASS'
    actor = engine.state.actors[OWNER]
    assert (actor.position.x, actor.position.y) == (3, 5)
    assert actor.resources[POOL] == 0
    assert actor.movement_remaining_ft == before - 5
    assert actor.action_available and actor.bonus_action_available and actor.reaction_available
    assert engine.state.actors[FOE].reaction_available
    assert not engine.state.actors[ALLY].reaction_available
    paid = [e for e in receipts(engine) if e.event_type == 'RESOURCE_SPENT']
    assert len(paid) == 1
    receipt = next(e for e in receipts(engine) if e.event_type == 'PASSIVE_TRIGGERED')
    assert receipt.payload['paid'] == 1 and receipt.payload['allowance_ft'] == 5
    assert receipt.payload['payment_event_sequence'] == paid[0].sequence
    assert receipt.payload['resource_id'] == POOL
    assert receipt.payload['exempt_actor_id'] == FOE
    assert not any('ignore_oa' in key for key in actor.turn_flags)
    # The scoped exception is gone: ordinary movement away from the chosen foe
    # on a later accepted path can provoke it again.
    drive(table, mid, move_id(combat, mid, 4, 5))
    drive(table, mid, move_id(combat, mid, 3, 4))
    engine = reload(tmp_path, mid)
    assert not engine.state.actors[FOE].reaction_available


@pytest.mark.parametrize('benefit,packets,enabled', [
    (SOURCE, ['packet:owner-source'], False),
    ('foundation.weak_reed_tendons_v0_2B.bend_without_breaking_guard', ['packet:owner-source'], True),
    (SOURCE, [], True),
])
def test_source_exclusion_is_specific_and_preserves_unknown(tmp_path, benefit, packets, enabled):
    exclusions = [{'benefit': benefit, 'source_packet_ids': packets, 'reason': 'Owner source exclusion.'}]
    combat, table, mid = setup(tmp_path, exclusions=exclusions)
    prompts = drive(table, mid, move_id(combat, mid))
    engine = reload(tmp_path, mid)
    source = next(b['foundation_source_status'] for b in engine.typed_bundle_documents
                  if b.get('actor_id') == OWNER)
    assert source['exclusions'] == exclusions
    assert any(p['context']['reaction_source_id'] == DESTINATION for p in prompts) is enabled
    assert engine.state.actors[OWNER].resources[POOL] == (0 if enabled else 1)
