"""Shared Daemonic bundle preparation for the second-pass and Ironroot tests.

Copied verbatim (one copy) from the donor test module moved to
reference/addons/tests, so its two remaining APP importers
(test_a2_daemonic_second.py and test_auto_ironroot.py) keep the same
bundle-sealing contract without importing a moved test module.
"""
from tests.cw2_service_support import add_action, seal
from tests.worker2_support import sealed_native_attack

ESSENCE = 'resource:named.devoured_essence'
CORRUPTION = 'resource:named.corruption'


def prepare(bundles):
    for r in bundles[0]['actor_template']['resources']:
        if r['resource_id'] == ESSENCE: r.update(initial=4, maximum=12)
        if r['resource_id'] == CORRUPTION: r.update(initial=3, maximum=10)
    bundles[2]['actor_template']['maximum_hp'] = 100
    bundles[2]['actor_template']['armor_class'] = 1
    bundles[2]['actor_template']['creature_types'] = ['Undead']
    sealed_native_attack(bundles[0], 'Native claws', count=1, sides=2, modifier=2, attacks=2)
    add_action(bundles[0], 'Wound', [{'type':'damage','flat':60,'applies_to':'target','damage_types':['force']}])
    add_action(bundles[0], 'Typed claws', [{'type':'damage','flat':3,'applies_to':'target','damage_types':['force']}])
    seal(bundles[0]); seal(bundles[2])


def form_prepare(b):
    prepare(b)
    add_action(b[0], 'Gain Essence', [{'type':'gain_resource','applies_to':'self','resource_id':ESSENCE,'flat':1}], target='SELF')
    add_action(b[0], 'Spend Essence', [{'type':'spend_resource','applies_to':'self','resource_id':ESSENCE,'flat':1}], target='SELF')
    add_action(b[0], 'End Incarnation', [{'type':'remove_condition','applies_to':'self','condition':'a2_inner_incarnation'}], target='SELF')
