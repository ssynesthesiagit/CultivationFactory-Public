"""Re-homed fallible-healing recovery case for APP tests (REFHELPB3).

_recovery_case is verbatim from the donor test module moved to
reference/addons/tests/; its Spirit Awakening bundle/harness symbols
come from tests/thrum_grave_support.py (the APP home the donor's C8
module re-exported) and its scenario bundle from the surviving
test_auto_lane2 sheet builder (the donor reached it via the moved
test_auto_h3_life module). service_commit is verbatim from the C8
review module already under reference/. Used by
test_sol123_regressions.py. Imports nothing under reference/.
"""
import copy
import json
from functools import lru_cache
from pathlib import Path

import pytest

import combat.factory_compiler as factory_compiler
from combat import life_state
from combat.ext import spirit_traditions as st
from combat.factory_compiler import compile_character
from combat.gate2_runtime_models import ActionIntent
from combat.gate5_service import CombatService
from tests.fixture_actions import declare_free
from tests.thrum_grave_support import ROOT, ME, TG_ALL, MIND_SPIKE, bundle, held

DEATHLESS = "TAL_BERSERKER_DEATHLESS"
ENEMY = "actor:factory.c8_recovery_enemy"
ALLY = "actor:factory.c8_recovery_ally"

KIT = {"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon.fu", "name": "Fu (Short Axe)", "quantity": 1}]}}


@lru_cache(maxsize=4)
def _load_mechanics(path):
    return json.loads(Path(path).read_bytes())["mechanics"]


def _mechanics():
    return _load_mechanics(str(factory_compiler.TYPED_AUTHORITY))


def _sheet(sphere, talents, *, cl=10, dc=16, path="Body Refining", extra_spheres=(), owned_extra=()):
    spheres = [sphere, *extra_spheres] if sphere else list(extra_spheres)
    bases = [key for key, mech in _mechanics().items() if mech.get("sphere_id") in spheres and mech.get("kind") == "base_ability"]
    return {
        "identity": {"proficiency_bonus": 4, "cultivation_level": cl, "path": path, "key_ability": "STR"},
        "ability_scores_and_statistics": {
            "abilities": [{"ability": a, "score": 16, "modifier": 3} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
            "primary_resource": {"name": "Stamina", "maximum": 60}, "armor_class": {"base_value": 14}, "hit_points": {"maximum": 80},
            "speed": {"walking_ft": 30}, "technique_save_dc": dc, "technique_attack_bonus": 8,
        },
        "path_and_subpath": {"path_record_ids": ["tianxia.path.body_refining"]},
        "equipment": [KIT],
        "spheres_and_talents": {"sphere_record_ids": spheres, "learned_talent_record_ids": [*talents, *owned_extra],
                                "automatic_sphere_component_record_ids": bases},
    }


def _bundle(actor, sphere=None, talents=(), **kw):
    return compile_character(_sheet(sphere, list(talents), **kw), actor_id=actor)


def service_commit(service, session, metadata, name, target=None, *, assign=True, choose=None):
    """Answer real service choices, then persist exactly the previewed intent.

    Optional unrelated reactions are declined by the manual fixture. AI choices
    use the real local controller. No production function or die roller is replaced.
    """
    from combat.gate2_runtime_models import ReactionDecision
    from combat.gate5_service import _ReactionRequired

    candidate = next(c for c in session.engine.legal_candidates()
                     if c.display_name == name and (target is None or target in c.target_ids))
    intent = ActionIntent(intent_id=f"c8-healing-{candidate.state_version}",
                          decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
                          state_version=candidate.state_version, actor_id=candidate.actor_id,
                          target_ids=candidate.target_ids, destination=candidate.destination)
    decisions, prompts = [], []
    for _ in range(24):
        try:
            preview = service._run_preview(session, metadata, intent, tuple(decisions))
            break
        except _ReactionRequired as paused:
            context = paused.context
            prompts.append(context)
            spec = context.extension_choice
            choice = context.reaction_source_id
            if choose is not None:
                options = choose(context)
            elif choice.endswith("well.refuse"):
                options = ("refuse",) if (context.choice_trigger or {}).get("target_id") == ME else ()
            elif choice.endswith("well.deferred_healing"):
                options = ("assign",) if assign else ()
            elif spec is not None and not spec.allow_decline:
                options = spec.option_ids[:spec.minimum_selections]
            else:
                options = ()
            decisions.append(ReactionDecision(
                checkpoint=context.checkpoint, reactor_id=context.reactor_id,
                reaction_source_id=choice, selection="USE" if options else "DECLINE",
                option_ids=options))
    else:
        pytest.fail("Healing fixture produced too many service choices")
    before = len(session.engine.events)
    session.mechanical.execute_intent(ActionIntent.model_validate(preview["intent"]))
    events = session.engine.events[before:]
    assert [e.model_dump(mode="json") for e in events] == preview["events"]
    return events, prompts, preview["resolved_reactions"]


def _recovery_case(tmp_path, control, recovery, restriction, *, failures=1, early=False):
    mine = _bundle(ME, "tianxia.sphere.berserker", [DEATHLESS])
    other = bundle(TG_ALL, actor_id=ENEMY, dc=40 if restriction == "denied" else -40)
    ally = _bundle(ALLY)
    # Keep the enemy immediately before ME, with the standing ally after ME.
    other["actor_template"]["initiative_bonus"] = 100
    mine["actor_template"]["initiative_bonus"] = 50
    ally["actor_template"]["initiative_bonus"] = 0
    setup = copy.deepcopy(next(a for a in other["action_catalog"] if a["display_name"] == "Mind Spike"))
    setup["source_definition_id"] = "test:c8.recovery_setup"
    setup["display_name"] = "Test recovery setup"
    setup["economy"] = "BONUS_ACTION"
    effects = [{"type": "damage", "flat": mine["actor_template"]["maximum_hp"],
                "damage_types": ["necrotic"], "applies_to": "target"}]
    if recovery == "stable":
        # An already-due persisted deadline isolates the caller without advancing
        # 1d4 minutes (which would let the one-minute Drum expire first).
        effects.extend([
            {"type": "condition", "condition": "deathless_recovery", "applies_to": "target",
             "expires_on": "UNTIL_REMOVED", "condition_data": {"round": 1, "slot": 0}},
            {"type": "stabilize", "applies_to": "target"}])
    if restriction in ("assigned", "assignment_declined"):
        effects.append({"type": "condition", "condition": "deferred_consequence", "applies_to": "target",
                        "expires_on": "UNTIL_REMOVED",
                        "condition_data": {"kind": "damage", "packets": [[1, "NECROTIC"]], "turn": 0,
                                           "source": MIND_SPIKE, "source_actor": ENEMY}})
    setup["parameters"]["typed"]["effects"] = effects
    other["action_catalog"].append(declare_free(setup))
    other["actor_template"]["action_ids"].append(setup["source_definition_id"])
    if early:
        immediate = copy.deepcopy(setup)
        immediate.update(source_definition_id="test:c8.early_save", display_name="Test early death save", economy="NONE", costs=[])
        # NONE is not an activation permission (combat/primary_intents.py): a
        # synthetic free activation must declare free_primary like every other
        # scenario-only setup action (tests/cw2_service_support.py::add_action).
        immediate["parameters"]["free_primary"] = True
        immediate["parameters"]["typed"]["effects"] = [{"type": "death_save_now", "applies_to": "target"}]
        other["action_catalog"].append(declare_free(immediate))
        other["actor_template"]["action_ids"].append(immediate["source_definition_id"])
    service = CombatService(ROOT, tmp_path)
    session = service.persistence.create_match(
        # The first four post-initiative d20s match the original two-actor seed.
        match_seed="C8-RECOVERY-ALLY-71020", maximum_rounds=20, typed_bundles=(mine, other, ally),
        roster_setup={"primary_actor_ids": [ME, ENEMY, ALLY],
                      "team_by_actor": {ME: "team:a", ENEMY: "team:b", ALLY: "team:a"},
                      "starting_positions": {ME: {"x": 6, "y": 6}, ENEMY: {"x": 8, "y": 6},
                                             ALLY: {"x": 2, "y": 2}}})
    metadata = {"participant_control_modes": {ME: control, ENEMY: "MANUAL", ALLY: "MANUAL"}}

    def act(name, target=None):
        events, prompts, choices = service_commit(service, session, metadata, name, target,
                                                  assign=restriction != "assignment_declined")
        if session.engine.state.current_actor_id == ALLY:
            extra_events, extra_prompts, extra_choices = service_commit(service, session, metadata, "End turn")
            events += extra_events
            prompts += extra_prompts
            choices += extra_choices
        return events, prompts, choices

    while session.engine.state.current_actor_id != ENEMY:
        act("End turn")
    if restriction in ("denied", "halved"):
        act("Burial Drum")
        act("End turn")
        act("End turn")
    act("Test recovery setup", ME)
    actor = session.engine.state.actors[ME]
    assert actor.current_hp == 0 and actor.life_state == ("STABLE" if recovery == "stable" else "DYING")
    # Compatibility input with accumulated death saves, carried by the existing
    # runtime-control snapshot; no engine class/function or roller is replaced.
    actor.turn_flags[life_state.RECORD] = {"ok": 1, "bad": failures} if recovery == "natural20" else {"ok": 0, "bad": 0}
    # Commit/reload the zero-HP setup before the resolving start-of-turn intent.
    act("Dodge")
    session = service.persistence.load_match(session.match_id)
    assert session.verify()["status"] == "PASS"
    assert session.engine.state.actors[ME].turn_flags[life_state.RECORD]["bad"] == (failures if recovery == "natural20" else 0)
    events, prompts, choices = act("Test early death save", ME) if early else act("End turn")
    success = restriction in ("none", "assignment_declined")
    # Reviewed H86 keeps the recovery boundary but passes a creature that still
    # cannot decide. Successful recovery must retain the player's actual turn.
    assert session.engine.state.current_actor_id == (ENEMY if early or not success else ME)
    if not early and not success:
        assert any(e.event_type == "TURN_STARTED" and e.actor_id == ME for e in events)
        assert any(e.event_type == "TURN_ENDED" and e.actor_id == ME for e in events)
    if recovery == "natural20":
        [save] = [e for e in events if e.event_type == "CHECK_ROLLED" and e.actor_id == ME
                  and e.payload.get("skill") == "Death Saving Throw"]
        assert save.payload["actor"]["natural_result"] == 20
    dead = early and failures == 2
    actor = session.engine.state.actors[ME]
    assert actor.current_hp == int(success)
    assert actor.active is not dead
    assert actor.life_state == (None if success or dead else "DYING" if recovery == "natural20" else "STABLE")
    assert (actor.action_available, actor.bonus_action_available, actor.reaction_available) == (success,) * 3
    assert actor.movement_remaining_ft == (session.engine._effective_speed(actor) if success else 0)
    expected_record = {"ok": 0, "bad": 0} if success or recovery == "stable" else {
        "ok": 1, "bad": failures + int(restriction == "denied")}
    # Actual healing clears the record; denied healing's nested damage adds a failure.
    if success:
        assert life_state.RECORD not in actor.turn_flags
    else:
        assert actor.turn_flags[life_state.RECORD] == expected_record
    if recovery == "stable":
        assert bool(held(actor, life_state.RECOVERY)) is not success
    if restriction in ("denied", "halved"):
        [save] = [e for e in events if e.event_type == "SAVE_ROLLED" and e.actor_id == ME]
        assert save.payload["success"] is (restriction == "halved")
    if restriction in ("assigned", "assignment_declined"):
        [choice] = [r for r in choices if r["reaction_source_id"].endswith("well.deferred_healing")]
        assert choice["reactor_id"] == ME
        assert choice["selection"] == ("USE" if restriction == "assigned" else "DECLINE")
        packets = held(actor, "condition:typed.deferred_consequence")
        if restriction == "assigned" and not early:
            # H86 also runs the skipped turn's end boundary: the fully paid
            # packet arrives and is removed, without dealing damage again.
            assert not packets
            assert any(e.event_type == "CONDITION_REMOVED" and ME in e.target_ids
                       and e.payload.get("condition_id") == "condition:typed.deferred_consequence"
                       and e.payload.get("reason") == "ARRIVED" for e in events)
            assert not any(e.event_type == "DAMAGE_COMMITTED" and ME in e.target_ids
                           and e.source_definition_id == MIND_SPIKE for e in events)
        else:
            [packet] = packets
            assert int(st.data_of(actor, packet).get("paid") or 0) == int(restriction == "assigned")
        assert bool(prompts) is (control == "MANUAL")
    after = actor.model_dump(mode="json")
    session = service.persistence.load_match(session.match_id)
    assert session.engine.state.actors[ME].model_dump(mode="json") == after
    assert session.verify()["status"] == "PASS"
