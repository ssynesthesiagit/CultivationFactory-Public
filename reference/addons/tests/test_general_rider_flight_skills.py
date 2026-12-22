"""P20261005-11: printed riders become bounded, evented general behavior.

The fixtures own real talents from several spheres. Conversion tests start from
the unsupplemented build; table tests use the generated authority and saved
bundles, including a baseline bundle created before the new conversions.
"""
from __future__ import annotations

import copy
import hashlib
import json
import zipfile
from pathlib import Path

import pytest

from combat import flight
from combat.ability_checks import skill_bonus
from combat.canonical import canonical_bytes
from combat.ext.effect_durations import parse_round
from combat.ext.general_flight_skills import FLIGHT_CONDITION, grant_flight
from combat.factory_compiler import compile_character, compiled_skill_sheet
from combat.gate2_runtime_content import AN
from combat.gate2_runtime_models import ActionIntent, Position
from combat.gate4_engine import Gate4ControllerEngine
from combat.gate4_models import DecisionContext
from combat.gate5_service import CombatService
from combat.typed_executor import Context, resolve_opposed_check
from factory_authoring.rider_patterns_flight_skills import convert
from tests.test_auto_docket import ME, _my_turn, _sheet
from tools.build_typed_mechanics_authority import build, source_texts
from tools.convert_rider_patterns import conversions

ROOT = Path(__file__).resolve().parents[1]
LEFT, RIGHT = "actor:factory.left", "actor:factory.right"
QI = "resource:core.qi"
VENOM = "tianxia.talent.poison.venom_sovereign_incarnation"
DAWN = "tianxia.talent.radiance.heavenly_radiance"
TRAINER = "tianxia.talent.beastmastery.trainer"
GRIFTER = "tianxia.talent.scoundrel.grifter_s_hands"
JESTER = "tianxia.talent.jester.words_without_offense"
GRANT = "Gain Expertise in Wisdom (Animal Handling)."
FLIGHTS = [(VENOM, 40), (DAWN, 60), ("TAL_SHADOW_SHADOW_SOVEREIGN_INCARNATION", 60),
           ("tianxia.talent.stars.star_sovereign_incarnation", 80)]
SKILLS = [(TRAINER, "Animal Handling", "WIS"), (GRIFTER, "Sleight of Hand", "DEX"),
          (JESTER, "Performance", "CHA")]


@pytest.fixture(scope="module")
def baseline():
    authority = build(include_general_riders=False)
    # Sphere plug-ins now implement these grants. Exercise the converter's
    # residual-rider input explicitly, rather than require current authority to
    # keep a second implementation of the same flight.
    for source, speed in FLIGHTS:
        row = authority['mechanics'][source]
        row['effects'] = [effect for effect in row['effects']
                          if not (effect.get('condition_data') or {}).get('fly_speed_ft')]
        row['riders'] = [*(row.get('riders') or []), f'Fly Speed {speed} feet and Hover.']
    return authority, source_texts()


def sheet(talents=(), skills=()):
    value = copy.deepcopy(_sheet(list(talents), []))
    value["spheres_and_talents"]["sphere_record_ids"] = []
    value["identity"]["cultivation_level"] = 17
    stats = value["ability_scores_and_statistics"]
    stats["primary_resource"]["maximum"] = 50
    stats["skills"] = copy.deepcopy(list(skills))
    return value


def fight(value, *, authority=None):
    engine = Gate4ControllerEngine(
        ROOT, match_seed="GENERAL-FLIGHT-SKILLS",
        typed_bundles=(compile_character(value, actor_id=ME, typed_authority=authority),),
        roster_setup={"primary_actor_ids": [ME, AN], "team_by_actor": {ME: "team:a", AN: "team:b"},
                      "starting_positions": {ME: {"x": 3, "y": 6}, AN: {"x": 14, "y": 6}}},
    )
    _my_turn(engine)
    return engine


def do(engine, name):
    candidate = next(c for c in engine.legal_candidates() if c.display_name == name)
    engine.execute_intent(ActionIntent(
        intent_id="general-rider-" + name, decision_id=candidate.decision_id,
        candidate_id=candidate.candidate_id, state_version=candidate.state_version,
        actor_id=candidate.actor_id, target_ids=candidate.target_ids,
        destination=candidate.destination,
    ))


def held_flights(actor):
    return [c for c in actor.conditions.values() if c.condition_id == FLIGHT_CONDITION]


def context(engine, actor_id, name=None):
    action = next(a for a in engine.action_catalog.values()
                  if a.owner_id == actor_id and a.parameters.get("typed")
                  and (name is None or a.display_name == name))
    actor = engine.state.actors[actor_id]
    return Context(engine, actor, action, None, action.parameters["typed"], [])


def portable(root, project, value):
    folder = root / "portable_characters" / project
    folder.mkdir(parents=True)
    with zipfile.ZipFile(folder / "current.zip", "w") as archive:
        archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(value))


def service_match(root, left_sheet):
    portable(root, "left", left_sheet)
    portable(root, "right", sheet())
    service = CombatService(ROOT, root)
    match_id = service.create_factory_match(
        project_ids=["left"], opponent_actor_ids=[RIGHT], match_seed="GENERAL-RIDER-COMMIT",
        control_modes={LEFT: "MANUAL", RIGHT: "MANUAL"},
    )["match_id"]
    session = service._load_session(match_id)
    for _ in range(2):
        decision = DecisionContext.model_validate(service.decision(match_id, session=session)["context"])
        if decision.active_actor_id == LEFT:
            return service, match_id, session, decision
        end = next(c for c in decision.legal_candidates if c.kind == "END_TURN")
        submit(service, match_id, session, decision, end)
    raise AssertionError("The two-actor fixture must reach the owner's turn")


def submit(service, match_id, session, decision, candidate):
    return service.submit_intent(match_id, {
        "intent_id": "general-rider-commit", "decision_id": decision.decision_id,
        "candidate_id": candidate.candidate_id, "state_version": decision.state_version,
        "actor_id": decision.active_actor_id, "target_ids": list(candidate.target_ids),
        "destination": candidate.destination.model_dump(mode="json") if candidate.destination else None,
    }, [], None, session=session)










def refreshed_trainer(baseline, trailing):
    """A Trainer whose printed source and typed source agree on the new text."""
    authority, _ = baseline
    text = f"#### Trainer\n{GRANT}\n{trailing}"
    original = copy.deepcopy(authority["mechanics"][TRAINER])
    original["riders"] = [GRANT, trailing]
    original["source"] = {**original["source"],
                          "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}
    return original, text


CONDITIONAL_EXPERTISE = [
    # The restriction follows the grant in its own sentence.
    "This expertise applies only while mounted.",
    # The restriction opens with the mounted state and points back at the grant.
    "When mounted, this expertise applies.",
    # A bare state fragment is not an independent benefit either.
    "While mounted.",
    # A conditional sentence that only withdraws the grant resolves no referent
    # of its own, so it cannot prove an independent benefit.
    "If you are dismounted, it no longer applies.",
    # A bare refusal is read as a limit on the ability's other effects, so it
    # must name what it stops happening before it counts as separate.
    "You cannot use it while dismounted.",
    # Naming the covered skill is naming the grant, in a plain limit ...
    "Animal Handling cannot be used while dismounted.",
    # ... and in a triggered shape that would otherwise look independent.
    "When dismounted, treat Animal Handling as unproficient.",
    # Triggered rank withdrawals must be rejected before "becomes", "treat"
    # or "reduce" can count as an independent outcome. These use refreshed
    # source hashes and exercise both convert() and conversions() below.
    "When dismounted, your skill rank becomes untrained.",
    "Whenever you dismount, treat your skill rank as zero.",
    "After you dismount, reduce your skill rank to zero.",
    "If you are dismounted, you become untrained.",
    "When dismounted, your rank becomes unproficient.",
    # A state that withdraws the grant names neither the grant nor a benefit of
    # its own. "remove" here is a withdrawal, not the separate effect of a rule.
    "While dismounted, remove the granted skill rank.",
    # The same state restriction written so that no word of the grant, no
    # trigger and no refusal appears: "unaffected" only looks like the outcome
    # "affect" when the words are not read as whole words.
    "While dismounted, Wisdom checks are unaffected.",
]

# A trailing sentence that states a benefit of its own is not a limitation, so
# the permanent grant still converts. "treat" is only one way to say it.
INDEPENDENT_TRAILING_BENEFIT = [
    "When you finish a short rest, gain 1 temporary hit point.",
    "Whenever you gain a level, your hit point maximum increases by 5.",
    "After a successful save, heal a creature within 10 feet for 1d4 hit points.",
    # Jester's own printed limit, with its outcome in an ordinary inflection.
    "Words Without Offense does not prevent a repugnant request from succeeding automatically.",
]








@pytest.mark.parametrize("source,name,speed,cost", [
    (VENOM, "Venom-Sovereign Incarnation", 40, 10), (DAWN, "Heavenly Radiance", 60, 15),
])
def test_real_flight_cast_commits_and_reloads_on_the_table(tmp_path, monkeypatch, source, name, speed, cost):
    service, match_id, session, decision = service_match(tmp_path, sheet([source]))
    candidate = next(c for c in decision.legal_candidates if c.display_name == name)
    me, other = session.engine.state.actors[LEFT], session.engine.state.actors[RIGHT]
    assert flight.profile(session.engine, me).speed_ft == 0
    qi, walking = me.resources[QI], me.speed_ft
    committed = []
    append_record = session.store.append_record

    def observe(document):
        if document["record_type"] == "COMMIT":
            assert flight.profile(session.engine, me).hover
            assert me.speed_ft == walking and me.resources[QI] == qi - cost
            assert flight.profile(session.engine, me).speed_ft == speed
            assert flight.profile(session.engine, other).speed_ft == 0 and not held_flights(other)
            state = session.engine.state.model_dump(mode="json")
            canonical_bytes(state)
            committed.append(state)
        return append_record(document)

    monkeypatch.setattr(session.store, "append_record", observe)
    result = submit(service, match_id, session, decision, candidate)
    assert result["match"]["state"]["state_version"] == decision.state_version + 1 and len(committed) == 1
    restored = CombatService(ROOT, tmp_path)._load_session(match_id).engine
    assert restored.state.model_dump(mode="json") == committed[0]
    actor = restored.state.actors[LEFT]
    assert flight.remaining(restored, actor, "fly") == speed
    above = Position(x=actor.position.x, y=actor.position.y, z=actor.position.z + 1)
    assert flight.step_allowed(restored, actor, actor.position, above, mode="fly")
    non_owner = restored.state.actors[RIGHT]
    assert not flight.step_allowed(restored, non_owner, non_owner.position,
                                   Position(x=non_owner.position.x, y=non_owner.position.y, z=1), mode="fly")
















