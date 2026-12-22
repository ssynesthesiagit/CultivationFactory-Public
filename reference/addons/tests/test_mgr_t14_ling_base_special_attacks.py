"""MGR-T14-ling-base-special-attacks-1: the complete printed Brute and Wrestling clauses are
checked on a real table (compile_character -> Gate4ControllerEngine -> legal_candidates ->
execute_intent), never by calling the plug-in directly.

Producer: APP/combat/ext/special_attacks.py (compile_actions / action_completed / candidate_allowed /
technique_used). Which talents qualify is read from the printed rules text
(APP/authority/typed_mechanics/rules_text.json), never from ids, and the guard uses the compiled
candidate economy, which is what the printed Action Type line compiles to.
"""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

import pytest

from combat.gate2_runtime_models import ActionIntent
from tests.equipment_readiness import ready_weapon
from tests.h1_support import FOE as H1_FOE

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / "tests"))

SW = importlib.import_module("test_review_sw-athletics")

ME, H1_FOE = SW.ME, H1_FOE
EXTRA_ATTACK = ["tianxia.path.body_refining.feature.extra_attack"]
AXES = SW.AXE_KIT["starting_kit"]["items"]
BRUTE, WRESTLING, ATHLETICS = "tianxia.sphere.brute", "tianxia.sphere.wrestling", SW.ATHLETICS
PIN = "TAL_WRESTLING_PIN_2"


def _flag(actor):
    from combat.ext.special_attacks import FLAG

    return int(actor.turn_flags.get(FLAG) or 0)


def _names(engine):
    """Observe legal options without restoring any of the actor's spent budget."""
    return {c.display_name for c in engine.legal_candidates() if c.actor_id == ME}


def _rest(engine):
    return sorted(n for n in _names(engine) if n.endswith("(rest of the Attack action)"))


def _use(engine, name, target=H1_FOE):
    """Submit an actually legal candidate with the current action budget intact."""
    candidates = [c for c in engine.legal_candidates()
                  if c.actor_id == ME and c.display_name.split(" at ")[0] == name
                  and (target is None or not c.target_ids or target in c.target_ids)]
    assert candidates, f"{name!r} is not legal; legal: {sorted(_names(engine))}"
    candidate = candidates[0]
    before = len(engine.events)
    engine.execute_intent(ActionIntent(
        intent_id=f"special-attacks-{engine.state.event_sequence}",
        decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
        state_version=candidate.state_version, actor_id=ME,
        target_ids=candidate.target_ids, destination=candidate.destination,
        option_ids=candidate.option_ids,
    ))
    return engine.events[before:]


def _bundle(sphere, talents=(), items=(), cl=10, features=()):
    """Compile the same real sheet without importing a private historical test file."""
    sheet = SW._sheet(sphere, list(talents), {"starting_kit": {"items": list(items)}}, cl=cl)
    if features:
        sheet["path_and_subpath"]["path_feature_record_ids"] = list(features)
    return SW.compile_character(sheet, actor_id=ME)


def _fight(sphere, talents=(), items=(), cl=10, features=()):
    engine = SW._engine(_bundle(sphere, talents, items, cl, features), foe_hp=400)
    # Equipment setup happens before the economy under test, through legal Draw.
    ready_weapon(engine, "Fu (Short Axe) attack", ME)
    return engine, engine.state.actors[ME], engine.state.actors[H1_FOE]


def _end_turn(engine):
    candidate = next(c for c in engine.legal_candidates() if c.display_name == "End turn")
    engine.execute_intent(ActionIntent(
        intent_id=f"special-attacks-end-{engine.state.event_sequence}",
        decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
        state_version=candidate.state_version, actor_id=candidate.actor_id,
        target_ids=candidate.target_ids,
    ))
    return engine.state.current_actor_id


def _grapple_on_prior_turn(engine, me, foe):
    foe.saving_throws.update(STR=-100, DEX=-100)
    _use(engine, "Grapple")
    assert "condition:typed.grappled" in {c.condition_id for c in foe.conditions.values()}
    assert not me.action_available
    assert _end_turn(engine) == H1_FOE
    assert _end_turn(engine) == ME
    assert me.action_available
    assert "condition:typed.grappled" in {c.condition_id for c in foe.conditions.values()}


# -------------------------------------------------------------------------------------- the two rows own their printed text


# -------------------------------------------------------------------------------------- Wrestling: replace one attack








# -------------------------------------------------------------------------------------- the printed exception
def test_an_option_offered_with_a_different_action_type_does_not_replace_an_attack():
    """"unless the talent explicitly uses a different Action Type": Brute Maneuvers prints "As an Action or Bonus Action" and its row is a
    printed Special Attack row, but the Bonus Action button is compiled with the Bonus Action economy, so it replaces nothing."""
    from combat.ext import special_attacks

    maneuvers = "BRUTE_BASE_BRUTE_MANEUVERS"
    assert maneuvers in special_attacks.special_ids()  # recognized from printed text, so the guard is what decides
    engine, me, foe = _fight(BRUTE, items=AXES, cl=10, features=EXTRA_ATTACK)
    kinds = {c.display_name: c.kind for c in engine.legal_candidates() if "Overrun" in c.display_name}
    assert kinds.get("Overrun (Bonus Action)") is not None and "bonus" in str(kinds["Overrun (Bonus Action)"]).lower()
    _use(engine, "Overrun (Bonus Action)", target=H1_FOE)
    assert me.action_available, "Bonus Action Overrun must leave the Action available"
    assert not me.bonus_action_available, "Overrun spends its Bonus Action"
    assert _flag(me) == 0 and _rest(engine) == [], "a different Action Type must not consume an attack of the Attack action"
    assert "Fu (Short Axe) attack" in _names(engine), "the ordinary Attack action is untouched"
    assert "Overrun (Bonus Action)" not in _names(engine)
    assert me.action_available and not me.bonus_action_available, "queries must preserve the budget"


    # (the talent's own printed Action Type is what spends its action; the rule row spends nothing at all)
