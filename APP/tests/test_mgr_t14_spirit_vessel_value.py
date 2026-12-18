"""Unlisted Life support never qualifies for the Origin-Spirit vessel bonus.

The positive vessel bonus (prompt, +PB temporary HP, one-per-round receipt)
was automated by the foundations3 hook add-on, which STRIPALL moved to
reference/addons/combat/ext/foundations3.py. No engine provider remains:
combat/support_values.py and combat/temp_hp_offers.py return the original
value, and the vessel record in reviewed_final.d keeps the bonus as a rider.
The positive tests for that add-on behaviour were removed from APP; they
belong with the stripped add-on as accepted STRIPALL debt. What stays is the
negative contract that needs no provider.
"""
from tests.worker2_support import OWNER, ALLY, FOE, fixture, candidate, settle, reload
from tests.cw2_service_support import add_action

VESSEL = 'foundation.origin_spirit_body_v0_2B.origin_spirit_vessel'
LIFE = 'tianxia.talent.life.greater_mend_greater_invigorate_pulse_array_treatment#greater_invigorate'
CHOICE = 'choice:needle.origin_spirit_support_value'
ROUND = 'foundation_round_origin_spirit_support_value'


def test_unlisted_source_and_unrelated_damage_never_qualify(tmp_path):
    def prepare(bundles):
        add_action(bundles[0], 'Unlisted support', [{'type': 'temp_hp', 'flat': 7, 'applies_to': 'target'}],
                   typed={'aspect': 'tianxia.aspect.life'})
        add_action(bundles[0], 'Unrelated damage', [{'type': 'damage', 'flat': 3,
                   'damage_types': ['force'], 'applies_to': 'target'}])
    combat, table, mid = fixture(tmp_path, [VESSEL, LIFE], bundle_transform=prepare)
    settle(table, mid, candidate(combat, mid, 'Unlisted support', target=ALLY).candidate_id)
    settle(table, mid, candidate(combat, mid, 'Unrelated damage', target=FOE).candidate_id)
    engine = reload(tmp_path, mid)
    assert engine.state.actors[ALLY].temporary_hp == 7
    assert ROUND not in engine.state.actors[OWNER].turn_flags
    assert not [e for e in engine.events if e.payload.get('receipt_kind') == 'origin_spirit_support_value']
