"""Red Lotus Cautery's below-half clause through the real compiled row.

FOUNDKEY1 2026-12-08. The Bible (04_methods_and_foundations/
02_foundations_rules_and_catalog.md:264) prints: \"If you are clouh cfke rtpv
Hit Pusdk fmsswdd or the hihsgp wceyis is ywmcv kooa its Hit Prgtt kyudrcn,
ockrtfso the codstviyc by tyel Pangirpasvl Beomm.\" The typed row now carries
that clause as a second ``pb`` damage_modifier gated by
``protected_if {below_half, source_below_half}``, read by
``combat/typed_reactions._protected_if`` against the pending packet.

This file used to hand-roll a synthetic reaction and assert the bonus did NOT
fire below half (the stripped add-on's behaviour). It now drives the real
compiled row at the table: PB 2 and a Path key modifier of -1 reduce by 1 at
full health; below half (either side) the reduction grows by PB, added before
the signed base is clamped, so a deeply negative key still leaves the +PB.
The helpers mirror test_mgr_t14_ling_cautery_sum's public table fixture.
"""
from combat.canonical import canonical_sha256
from combat.factory_compiler import compile_character
from tests.h1_support import sheet
from tests.worker2_support import OWNER, FOE, fixture, candidate, settle, turn, reload

CAUTERY = 'foundation.red_lotus_ash_returning_v0_2B.red_lotus_cautery'
CONSENT = 'reaction:typed.' + CAUTERY
SEED = 'MGR-T14-s0'


def owner_bundle(key_score=8):
    """A Red Lotus Ash Returning owner: PB 2, Path key (INT) modifier from ``key_score``.

    The shared sheet records the primary (Qi) Path key as INT
    (tests/h1_support.sheet), and the compiler reads that recorded key for
    ``pb+key`` (combat/factory_compiler._typed_numbers), so this fixture sets
    INT — mirroring tests/test_mgr_t14_ling_cautery_sum.owner_bundle.
    """
    document = sheet([CAUTERY], foundation={
        'foundation_id': 'red_lotus_ash_returning_v0_2B', 'stage': 'Awakened',
        'resource': {'name': 'Funeral Ash', 'resource_id': 'tianxia.resource.test',
                     'maximum': 1, 'current': 1}})
    document['identity']['proficiency_bonus'] = 2
    for row in document['ability_scores_and_statistics']['abilities']:
        if row['ability'] == 'INT':
            row['score'] = key_score
            row['modifier'] = (key_score - 10) // 2
    return compile_character(document, actor_id=OWNER, reaction_plan={'ask': True})


def _attack():
    source = 'action:test.cautery.qualifying_attack'
    return {'source_definition_id': source, 'display_name': 'Cautery qualifying attack',
            'owner_id': FOE, 'economy': 'ACTION', 'resolution_kind': 'TYPED',
            'target_kind': 'HOSTILE_ENTITY', 'range_ft': 60,
            'parameters': {'typed': {'source': source, 'range_ft': 60,
                'numbers': {'pb': 2, 'key_mod': -1, 'save_dc': 30, 'attack_bonus': 100},
                'effects': [{'type': 'attack', 'attack_kind': 'weapon', 'count': 1,
                    'on_hit': [{'type': 'damage', 'flat': 8, 'damage_types': ['fire'],
                               'applies_to': 'target'}]}],
                'duration': {'kind': 'instant'}, 'riders': []}, 'expected_damage': 8}}


def _hit(tmp_path, maximum_hp, consents, *, key_score=8, foe_maximum_hp=None, foe_current_hp=None):
    """The foe hits the owner once per entry in ``consents`` (True = take the Cautery reaction)."""
    def delivery(bundles):
        bundles[2]['action_catalog'].append(_attack())
        bundles[2]['actor_template']['action_ids'].append('action:test.cautery.qualifying_attack')
        bundles[0]['actor_template']['maximum_hp'] = maximum_hp
        if foe_maximum_hp is not None:
            bundles[2]['actor_template']['maximum_hp'] = foe_maximum_hp
        if foe_current_hp is not None:
            # gate2_engine starts a fighter at ``initial_hp`` when it is set.
            bundles[2]['actor_template']['initial_hp'] = foe_current_hp
        for b in bundles:
            b.pop('bundle_sha256', None)
            b['bundle_sha256'] = canonical_sha256(b)
    combat, table, mid = fixture(tmp_path, [], seed=SEED, owner_bundle=owner_bundle(key_score=key_score),
                                 bundle_transform=delivery)
    for index, take in enumerate(consents):
        turn(table, mid, FOE)
        settle(table, mid, candidate(combat, mid, 'Cautery qualifying attack',
               target=OWNER).candidate_id, {CONSENT: 'first'} if take else {})
        if index < len(consents) - 1:
            turn(table, mid, OWNER)
    return reload(tmp_path, mid)


def _resolved(engine):
    return [e.payload for e in engine.events if e.event_type == 'REACTION_RESOLVED'
            and e.source_definition_id == CAUTERY]


def _damage(tmp_path):
    engine = _hit(tmp_path / 'probe', 200, [False])
    return next(e.payload['hp_damage'] for e in engine.events
                if e.event_type == 'DAMAGE_COMMITTED'
                and e.source_definition_id == 'action:test.cautery.qualifying_attack')


def test_cautery_at_full_health_reduces_by_the_base_sum_only(tmp_path):
    engine = _hit(tmp_path, 60, [True])
    assert _resolved(engine)[-1]['reduction'] == 1


def test_cautery_below_half_self_adds_one_proficiency_bonus(tmp_path):
    # Max 2d-1: the first (declined) hit of d points leaves d-1 of 2d-1, below half.
    d = _damage(tmp_path)
    engine = _hit(tmp_path / 'run', 2 * d - 1, [False, True])
    assert _resolved(engine)[-1]['reduction'] == 1 + 2


def test_cautery_below_half_source_adds_one_proficiency_bonus(tmp_path):
    # The owner stays at full health; the foe (the damage source) starts at 2 of
    # its 5 maximum Hit Points, below half, so only the source leg can add the PB.
    engine = _hit(tmp_path, 60, [True], foe_maximum_hp=5, foe_current_hp=2)
    assert _resolved(engine)[-1]['reduction'] == 1 + 2


def test_cautery_wounded_bonus_is_added_before_the_signed_base_is_clamped(tmp_path):
    # PB 2 / key -3: the signed base is -1 (clamped to 0 alone); below half the +PB
    # is added before that clamp, so the reduction is 1, not 0.
    d = _damage(tmp_path)
    engine = _hit(tmp_path / 'run', 2 * d - 1, [False, True], key_score=4)
    assert _resolved(engine)[-1]['reduction'] == 1


def test_cautery_exactly_half_health_is_not_below_half(tmp_path):
    # Max 2d: the first hit leaves exactly d of 2d, which is not below half.
    d = _damage(tmp_path)
    engine = _hit(tmp_path / 'run', 2 * d, [False, True])
    assert _resolved(engine)[-1]['reduction'] == 1
