"""RW172 batch (Sol review F2R findings 1-3), real-engine regressions.

Finding 2: the gap-bearing riders must stay visible (GM-rider rule, NEEDS-SYSTEM backlog).

The two Golden Sea Guard next-save Advantage tests were removed in MAINREDMUSE28:
their behaviour lived only in combat/ext/golden_sea_guard_advantage.py, which
STRIPALL moved to reference/addons/. No general typed form yet expresses an
attacker-keyed next-save grant after a corruptive-damage reaction reduction;
the printed clause is recorded NEEDS-SYSTEM.
"""
from __future__ import annotations

from combat.typed_numbers import authority_mechanics


def test_perfected_tyrant_declaration_and_womb_keep_rider_text_while_gaps_remain():
    """Finding 2: the gap-bearing riders must stay visible (GM-rider rule, NEEDS-SYSTEM backlog)."""
    mechanics = authority_mechanics()
    for key in ('foundation.heaven_tyrant_body_v0_2D.perfected_heaven_tyrant_blood_declaration',
                'foundation.heaven_devouring_shedding_womb_v0_2B.perfected_imperishable_heaven_womb'):
        riders = mechanics[key].get('riders') or []
        assert len(riders) == 1, (key, riders)
