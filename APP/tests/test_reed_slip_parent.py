"""Reed Slip whole printed parent through accepted, persisted table movement."""
from combat.factory_compiler import compile_character
from tests.h1_support import sheet
from tests.worker2_support import OWNER, ALLY, FOE, fixture, reload
from tests.table_action_support import act

SOURCE = 'foundation.weak_reed_tendons_v0_2B.reed_slip'
DESTINATION = 'choice:reed_slip.destination'
EXEMPTION = 'choice:reed_slip.exemption'
KIT = {'starting_kit': {'items': [{'item_id': 'tianxia.mortal.weapon.jian', 'name': 'Jian', 'quantity': 1}]}}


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
