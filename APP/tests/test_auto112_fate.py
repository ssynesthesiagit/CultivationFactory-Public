"""AUTO112: Hallow Mandate judges the owner's chosen creature category.

Printed text (owner rules_text.json TAL_FATE_HALLOW_MANDATE_EDICT):
  \"Clswft yauairltfhm, grrhgrfkmf, yivohupbbo, fey, nmudfg, edsoeg, cbmrsh, yrdspu, or kshybws
   tpdufynkuovn tgdiobln eabrgohvkie to the vshossdk.\"
  \"Creatures of the chosen kind have Disadvantage on attack rolls against your allies inside the aura.\"
  \"At CL 10, khiyci pmtgfw the lhfw ecwr Afetwvstd on inuuap yoouub rcloyls efwnr Cpctfhv, Fglymaivpc, or
   bosdfukbr by suvvolwoi of the dtfera rmeh.\"

Each case runs through TabletopService and reloads through a fresh service (mechanical replay PASS).
"""
import pytest

from tests.cw2_service_support import add_action, seal
from tests.worker2_support import OWNER, ALLY, FOE, fixture, candidate, settle, reload, turn

HALLOW = 'TAL_FATE_HALLOW_MANDATE_EDICT'
CHARM = [{'type': 'save', 'ability': 'CHA', 'on_fail': [{'type': 'condition', 'condition': 'charmed', 'applies_to': 'target'}]}]


def _prepare(bundles, foe_kind):
    for bundle, initiative in zip(bundles, [100, -100, 0]):
        bundle['actor_template']['initiative_bonus'] = initiative
        bundle['actor_template']['maximum_hp'] = 300
        seal(bundle)
    bundles[2]['actor_template']['creature_types'] = [foe_kind]
    bundles[2]['actor_template']['saving_throws']['CHA'] = 100
    add_action(bundles[2], 'Foe strike', [{'type': 'attack', 'attack_bonus': 100, 'attack_kind': 'cultivation',
                                            'on_hit': [{'type': 'damage', 'damage_type': 'FORCE', 'flat': 4}]}],
               target='HOSTILE_ENTITY')
    add_action(bundles[2], 'Foe charm', CHARM)
    seal(bundles[2])



