"""Blackblood Refusal's GM rider must not send the GM to resolve the Venom-Dark Marrow PB.

The selected Refined expression (Venom-Dark Marrow) is added to the roll by the
game, so a GM who also applies it would add the same PB twice. Perfected
Self-Owned Impurity is also automated through the conversion provider.
"""
import json
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
KEY = 'foundation.true_blackblood_physique_v0_2C.blackblood_refusal'
REVIEWED = APP / 'authority/typed_mechanics/reviewed_final.d/a2_foundations4.json'


def _reviewed_rider():
    riders = json.loads(REVIEWED.read_text(encoding='utf-8'))['mechanics'][KEY]['riders']
    assert len(riders) == 1
    return riders[0]


def test_gm_rider_says_the_selected_refined_expression_is_already_on_the_roll():
    assert 'selected Refined Venom-Dark Marrow is already added to the roll' in _reviewed_rider()


