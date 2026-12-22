"""Scorching Ray and Returning Inscription rules, exercised with compiled characters.

The Barrage sequence tests moved out of this file with the Barrage add-on (STRIPALL):
their actions, follow-ups and hit rules were built by reference/addons/combat/ext/
docket_maneuvers.py and barrage_hits.py, so no live typed path offers them. BOW,
FOLLOW and helpers stay here because other kept tests import them.
"""

from __future__ import annotations

from tests import athletics_sweep_support as helpers
from tests.generic_reactions_support import FOE

BOW = "Barrage: Gong Jian (Bow and Arrow)"
FOLLOW = "Barrage follow-up: Gong Jian (Bow and Arrow)"


def _use(engine, name, target=FOE):
    from tests.equipment_readiness import ready_weapon
    ready_weapon(engine, name)
    return helpers._use(engine, name, target)


def test_scorching_rays_burns_on_second_ray_not_first():
    engine = helpers._engine(helpers._bundle("tianxia.aspect.fire", ["FIRE_TAL_SCORCHING_RAY_ART"], helpers.BOW_KIT), foe_hp=400)
    rows = [name for name in helpers._legal(engine) if "Scorching Ray Art" in name]
    assert rows
    events = _use(engine, rows[0])
    attacks = [idx for idx, event in enumerate(events) if event.event_type == "ATTACK_ROLLED"]
    burns = [idx for idx, event in enumerate(events) if event.event_type == "CONDITION_APPLIED"
             and (event.payload or {}).get("condition_id") == "condition:typed.burning"]
    assert len(attacks) >= 2 and len(burns) == 1 and attacks[1] < burns[0]
