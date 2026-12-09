"""Public Shield fixtures restore semantic inputs, not production functions."""
import copy

from combat.factory_compiler import compile_character
from tests.active_defense_authority_support import DEFENSE, TRIGGER, fixture_authority, install
from tests.h1_support import sheet


def test_fixture_repairs_replaced_prose_without_mutating_other_records():
    public = {"mechanics": {
        DEFENSE: {"activation": {"trigger": "[public prose replacement]"}, "effects": []},
        "other": {"activation": {"trigger": "unchanged"}, "effects": []}}}
    before = copy.deepcopy(public)
    restored = fixture_authority(public)
    assert public == before
    assert restored["mechanics"]["other"] == before["mechanics"]["other"]
    record = restored["mechanics"][DEFENSE]
    assert record["activation"]["trigger"] == TRIGGER
    assert record["effects"][0]["flat"] == 2


