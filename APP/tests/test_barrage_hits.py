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


RETURNING_KIT = {"starting_kit": {"items": [], "resolved_treasure_weapon": {
    "chassis": {"item_id": "tianxia.mortal.weapon.fei_biao", "name": "Returning Fei Biao",
                "damage": "1d4 Piercing", "properties": "Thrown 20/60"},
    "refinement_bonus": 0,
    "enchantments": [{"enchantment_id": "tianxia.treasure.enchantment.returning_inscription",
                      "name": "Returning Inscription",
                      "text": "Irsgsydcrpa hcasb you csbm a nwpmkv wpvvkp ahvd the gykrlw, it rwawdyg to onbc kils if you fefh a ssnu bhms."}]}}}


def test_unrolled_misses_return_returning_inscription_weapon():
    """An automatic-miss volley (Barrage evasion) must give a Returning Inscription
    weapon back instead of leaving it on the ground."""
    from combat import typed_executor
    from combat.ext.hand_occupancy import weapon_grips
    from combat.ext.weapon_actions import unrolled_weapon_misses
    from tests.equipment_readiness import ready_weapon

    bundle = helpers._bundle(helpers.BARRAGE, [], RETURNING_KIT)
    engine = helpers._engine(bundle, foe_at=(4, 6))
    actor, target = helpers._me(engine), helpers._foe(engine)
    action = next(row for row in engine.action_catalog.values()
                  if row.owner_id == helpers.ME and row.display_name == "Returning Fei Biao thrown")
    typed = action.parameters["typed"]
    assert typed["thrown_equipment"]["returning_inscription"] is True
    ready_weapon(engine, "Returning Fei Biao thrown", helpers.ME)
    assert any("fei_biao" in weapon for weapon in weapon_grips(engine, actor))
    attack = next(effect for effect in typed["effects"] if effect.get("type") == "attack")
    intent = ActionIntent(intent_id="test:unrolled-return", decision_id="d-test",
                          candidate_id="c-test", state_version=engine.state.state_version,
                          actor_id=helpers.ME, target_ids=(target.entity_id,))
    ctx = typed_executor.Context(engine, actor, action, intent, typed, [target], target, {})
    fired = unrolled_weapon_misses(ctx, target, attack, 2)
    assert fired == 2
    # The single inscribed dart came back after each automatic miss: still gripped,
    # and no dropped-copy record is left on the ground.
    assert any("fei_biao" in weapon for weapon in weapon_grips(engine, actor))
    assert not any(c.data.get("dropped_at") for c in actor.conditions.values())
    assert sum("Returning Inscription" in str((e.payload or {}).get("rider") or "")
               for e in engine.events if e.event_type == "GM_RIDER") == 2
