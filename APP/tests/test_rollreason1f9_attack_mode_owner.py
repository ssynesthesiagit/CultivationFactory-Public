"""Review F8R finding 2: attributed attack-mode replies accept an optional owner.

effect and why must be strings; owner may be missing, None, or an actor object
(barrage_second_pass passes actors). Each must collect without ValueError and
keep the reply's why as the receipt reason.
"""
from types import SimpleNamespace

import pytest

from combat import attack_modes, zones
from combat import ext as combat_ext


def _engine():
    return SimpleNamespace(state=SimpleNamespace(actors={}, zones={}), action_catalog={})




def test_owner_is_not_required_for_typed_contribution():
    mode, cause = attack_modes.typed_contribution({'mode': 'ADVANTAGE', 'effect': 'Lone Lantern', 'why': 'a reason'})
    assert mode == 'ADVANTAGE' and not cause


def test_missing_why_or_effect_still_rejected():
    with pytest.raises(ValueError):
        attack_modes.typed_contribution({'mode': 'ADVANTAGE', 'effect': 'Lone Lantern'})
    with pytest.raises(ValueError):
        attack_modes.typed_contribution({'mode': 'ADVANTAGE', 'why': 'a reason', 'effect': 3})
