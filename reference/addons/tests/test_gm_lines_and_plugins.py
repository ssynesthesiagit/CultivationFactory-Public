"""Compiler: plug-in effect types count as doing something (not "inert": the AI's menu, the "not automated" log line), and
leftover printed lines the typing already carries are not GM-only lines (playtest 2026-09-29)."""

from combat.factory_compiler import _does_something, _gm_lines


def test_a_plug_in_effect_is_not_inert():
    assert _does_something([{"type": "bodyb_choice_pick", "group": "turn_the_foot", "choice": "slow"}])  # a choice toggle
    assert _does_something([{"type": "if_approached", "min_ft": 10}])
    assert not _does_something([{"type": "an_unknown_effect"}])




