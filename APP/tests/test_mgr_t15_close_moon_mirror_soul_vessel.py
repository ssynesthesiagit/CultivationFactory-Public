"""Moon-Mirror Soul Vessel: one Proficiency Bonus of maximum HP, not one per level."""
from non_aspect_authority.foundation_mechanics import resolve_initial_foundation_mechanics, verified_foundation_records
from stage2.service import _formula_value


def test_native_initial_hp_definition_is_one_pb_not_per_level():
    mechanics = resolve_initial_foundation_mechanics(
        verified_foundation_records()['moon_mirror_still_water_v0_2B'], ['tianxia.path.qi_cultivation'])
    assert len(mechanics['hp_maximum_modifiers']) == 1
    modifier = mechanics['hp_maximum_modifiers'][0]
    for pb in (2, 4, 6):
        assert _formula_value(modifier['formula'], {'pb': pb})[0] == pb
    assert mechanics['initial_state']['resource']['initial_current'] == 0
    assert mechanics['initial_state']['awards_stage_advancement'] is False
