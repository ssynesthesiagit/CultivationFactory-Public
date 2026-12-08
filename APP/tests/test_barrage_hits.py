"""Owner Barrage and Scorching Ray sequence rules, exercised with compiled characters."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from combat.gate4_engine import Gate4ControllerEngine
from combat.gate2_runtime_content import AN
from combat.gate2_runtime_models import ActionIntent

_spec = importlib.util.spec_from_file_location("sweep_athletics_helpers", Path(__file__).with_name("test_review_sw-athletics.py"))
helpers = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(helpers)

BOW = "Barrage: Gong Jian (Bow and Arrow)"
FOLLOW = "Barrage follow-up: Gong Jian (Bow and Arrow)"


def _fight(*talents, dc=50, hp=400, foe_at=(4, 6)):
    bundle = helpers._bundle(helpers.BARRAGE, list(talents), helpers.BOW_KIT, dc=dc)
    return helpers._engine(bundle, foe_hp=hp, foe_at=foe_at)


def _use(engine, name):
    from tests.equipment_readiness import ready_weapon
    ready_weapon(engine, name)
    return helpers._use(engine, name)


def _use_target(engine, name, target):
    from tests.equipment_readiness import ready_weapon
    ready_weapon(engine, name)
    candidate = next(row for row in engine.legal_candidates() if row.display_name == name and row.target_ids == (target,))
    before = len(engine.events)
    engine.execute_intent(ActionIntent(intent_id=f"test:{name}:{target}", decision_id=candidate.decision_id,
                                       candidate_id=candidate.candidate_id, state_version=candidate.state_version,
                                       actor_id=helpers.ME, target_ids=candidate.target_ids, destination=candidate.destination))
    return engine.events[before:]
























def test_scorching_rays_burns_on_second_ray_not_first():
    engine = helpers._engine(helpers._bundle("tianxia.sphere.fire", ["FIRE_TAL_SCORCHING_RAY_ART"], helpers.BOW_KIT), foe_hp=400)
    rows = [name for name in helpers._legal(engine) if "Scorching Ray Art" in name]
    assert rows
    events = _use(engine, rows[0])
    attacks = [idx for idx, event in enumerate(events) if event.event_type == "ATTACK_ROLLED"]
    burns = [idx for idx, event in enumerate(events) if event.event_type == "CONDITION_APPLIED"
             and (event.payload or {}).get("condition_id") == "condition:typed.burning"]
    assert len(attacks) >= 2 and len(burns) == 1 and attacks[1] < burns[0]


