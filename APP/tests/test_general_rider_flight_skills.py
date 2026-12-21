"""P20261005-11: flight and expertise from talents are live general behavior.

The fixtures own real talents from several aspects and read the shipped
authority. The flight test uses the shipped Death-Sovereign Incarnation flight
as it is, and types one 60 ft flight grant for Heavenly Radiance by hand.
"""
from __future__ import annotations

import copy
import json
import zipfile
from pathlib import Path

import pytest

from combat import flight
from combat.ability_checks import skill_bonus
from combat.canonical import canonical_bytes
from combat.effect_endings import parse_round
from combat.flight import FLIGHT_CONDITION, grant_flight
from combat.factory_compiler import TYPED_AUTHORITY, compile_character, compiled_skill_sheet
from combat.gate2_runtime_models import ActionIntent, Position
from combat.gate4_engine import Gate4ControllerEngine
from combat.gate4_models import DecisionContext
from combat.gate5_service import CombatService
from combat.typed_executor import Context, resolve_opposed_check
from tests.generic_reactions_support import FOE, foe_bundle
from tests.test_auto_docket import ME, _my_turn, _sheet

ROOT = Path(__file__).resolve().parents[1]
LEFT, RIGHT = "actor:factory.left", "actor:factory.right"
QI = "resource:core.qi"
DEATH = "tianxia.talent.death.death_sovereign_incarnation_sovereign_form"
DAWN = "tianxia.talent.radiance.heavenly_radiance"
TRAINER = "tianxia.talent.beastmastery.trainer"
GRIFTER = "tianxia.talent.scoundrel.grifter_s_hands"
SKILLS = [(TRAINER, "Animal Handling", "WIS"), (GRIFTER, "Sleight of Hand", "DEX")]
GREATER_BRUTE = "TAL_BRUTE_GREATER_BRUTE"


def sheet(talents=(), skills=()):
    value = copy.deepcopy(_sheet(list(talents), []))
    value["aspects_and_talents"]["aspect_record_ids"] = []
    value["identity"]["cultivation_level"] = 17
    stats = value["ability_scores_and_statistics"]
    stats["primary_resource"]["maximum"] = 50
    stats["skills"] = copy.deepcopy(list(skills))
    return value


def fight(value, *, authority=None):
    engine = Gate4ControllerEngine(
        ROOT, match_seed="GENERAL-FLIGHT-SKILLS",
        typed_bundles=(compile_character(value, actor_id=ME, typed_authority=authority), foe_bundle()),
        roster_setup={"primary_actor_ids": [ME, FOE], "team_by_actor": {ME: "team:a", FOE: "team:b"},
                      "starting_positions": {ME: {"x": 3, "y": 6}, FOE: {"x": 14, "y": 6}}},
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


def test_flight_shares_movement_refreshes_without_a_fall_and_expires_by_source():
    authority = json.loads(TYPED_AUTHORITY.read_text())
    row = authority["mechanics"][DAWN]
    # Heavenly Radiance's shipped fly-speed condition is dropped, so its one hand-typed grant is the only flight.
    row["effects"] = [effect for effect in row["effects"]
                      if not (effect.get("condition_data") or {}).get("fly_speed_ft")]
    row["effects"].append({"type": "general_flight", "applies_to": "self", "speed_ft": 60,
                           "hover": True, "duration": copy.deepcopy(row["duration"])})
    engine = fight(sheet([DEATH, DAWN]), authority=authority)
    me = engine.state.actors[ME]
    do(engine, "Death-Sovereign Incarnation")
    [first] = held_flights(me)
    destination = Position(x=me.position.x, y=me.position.y, z=1)
    candidate = next(c for c in engine.legal_candidates() if c.kind == "MOVE" and c.destination == destination)
    engine.execute_intent(ActionIntent(intent_id="fly-five-feet", decision_id=candidate.decision_id,
                                       candidate_id=candidate.candidate_id, state_version=candidate.state_version,
                                       actor_id=ME, target_ids=candidate.target_ids, destination=destination))
    assert me.position == destination and me.movement_remaining_ft == 25
    assert flight.remaining(engine, me, "fly") == 35
    engine.state.round_number += 1
    _my_turn(engine)
    do(engine, "Heavenly Radiance")
    assert len(held_flights(me)) == 2 and flight.profile(engine, me).speed_ft == 60
    ctx = context(engine, ME, "Heavenly Radiance")
    row = next(r for r in ctx.typed["effects"] if r["type"] == "general_flight")
    hp, at = me.current_hp, me.position
    grant_flight(ctx, row)
    assert len(held_flights(me)) == 2 and me.position == at and me.current_hp == hp
    assert flight.profile(engine, me).hover
    due_round, due_slot = parse_round(first.expires_on)
    engine.state.round_number, engine.state.current_slot_index = due_round, due_slot
    _my_turn(engine)
    [last] = held_flights(me)
    assert last.source_definition_id != first.source_definition_id and flight.profile(engine, me).speed_ft == 60
    due_round, due_slot = parse_round(last.expires_on)
    engine.state.round_number, engine.state.current_slot_index = due_round, due_slot
    _my_turn(engine)
    assert not held_flights(me) and flight.profile(engine, me).speed_ft == 0
    assert me.position.z == 0  # Native falling settles removal of the last grant.
    canonical_bytes(engine.state.model_dump(mode="json"))


@pytest.mark.parametrize("source,skill,ability", SKILLS)
@pytest.mark.parametrize("rank,adjustment", [(0, 3), (1, 3), (2, 3), (1, -3), (2, -3)])
def test_expertise_replaces_only_the_proficiency_component(source, skill, ability, rank, adjustment):
    original_bonus = 2 + 4 * rank + adjustment
    value = sheet([source], [{"skill": skill, "bonus": original_bonus, "proficiency_multiplier": rank},
                             {"skill": "History", "bonus": 17, "proficiency_multiplier": 1}])
    original = copy.deepcopy(value)
    bundle = compile_character(value, actor_id=ME)
    assert value == original
    assert bundle["skills"][skill] == 10 + adjustment
    assert bundle["skills"]["History"] == 17
    assert not bundle["diagnostics"]["skipped"]["passive"]
    control = compile_character(sheet([], original["ability_scores_and_statistics"]["skills"]), actor_id=ME)
    assert control["skills"][skill] == original_bonus and control["skills"]["History"] == 17


@pytest.mark.parametrize("rank", [0, 1, 2])
def test_greater_brute_typed_expertise_applies_once(rank):
    """Greater Brute is typed directly in reviewed data, not by rider conversion:
    owning it grants Athletics Expertise once, replacing the proficiency
    component instead of stacking on an existing Expertise rank."""
    from combat.factory_compiler import TYPED_AUTHORITY

    original_bonus = 2 + 4 * rank + 3
    value = sheet([GREATER_BRUTE], [{"skill": "Athletics", "bonus": original_bonus,
                                     "proficiency_multiplier": rank}])
    bundle = compile_character(value, actor_id=ME)
    assert bundle["skills"]["Athletics"] == 13
    assert bundle["skill_proficiency"]["Athletics"] == 2
    assert GREATER_BRUTE not in bundle["diagnostics"]["skipped"]["passive"]
    # The bonus number alone cannot show the grant at rank 2 (13 == 13), so
    # the projected row carries the grant's provenance and the handled list
    # names Greater Brute as the feature that supplied it. A GM rider
    # produces neither.
    mechanics = json.loads(TYPED_AUTHORITY.read_text())["mechanics"]
    projected, handled = compiled_skill_sheet(value, [GREATER_BRUTE], mechanics,
                                              {"STR": 2, "DEX": 2, "CON": 2, "INT": 2, "WIS": 2, "CHA": 2}, 4, [])
    row = next(r for r in projected["ability_scores_and_statistics"]["skills"] if r["skill"] == "Athletics")
    assert row["bonus"] == 13 and row["proficiency_multiplier"] == 2
    assert row["proficiency"] == "expertise" and row["expertise"] is True
    assert row["expertise_source"] == GREATER_BRUTE and handled == [GREATER_BRUTE]
    control = compile_character(
        sheet([], copy.deepcopy(value["ability_scores_and_statistics"]["skills"])), actor_id=ME)
    assert control["skills"]["Athletics"] == original_bonus
    assert control["skill_proficiency"]["Athletics"] == rank


@pytest.mark.parametrize("source,skill,ability", SKILLS)
def test_expertise_is_used_by_actual_opposed_checks_and_survives_service_reload(tmp_path, source, skill, ability):
    value = sheet([source], [{"skill": skill, "bonus": 8, "proficiency_multiplier": 1}])
    engine = fight(value)
    ctx = context(engine, ME)
    opposed = resolve_opposed_check(ctx, engine.state.actors[FOE],
                                    {"kind": "check", "skill": skill, "ability": ability},
                                    {"kind": "check", "ability": ability})
    assert opposed.actor.modifier == 12
    assert skill_bonus(engine, engine.state.actors[FOE], skill, 2) == 2
    service, match_id, session, decision = service_match(tmp_path, value)
    assert skill_bonus(session.engine, session.engine.state.actors[LEFT], skill, 2) == 12
    end = next(c for c in decision.legal_candidates if c.kind == "END_TURN")
    result = submit(service, match_id, session, decision, end)
    assert result["match"]["state"]["state_version"] > decision.state_version
    state = session.engine.state.model_dump(mode="json")
    canonical_bytes(state)
    restored = CombatService(ROOT, tmp_path)._load_session(match_id).engine
    assert restored.state.model_dump(mode="json") == state
    assert skill_bonus(restored, restored.state.actors[LEFT], skill, 2) == 12
    assert skill_bonus(restored, restored.state.actors[RIGHT], skill, 2) == 2


@pytest.mark.parametrize("bonus", [3, 7, 9, 15])
def test_legacy_skill_totals_without_rank_stay_unchanged_and_unresolved(bonus):
    value = sheet([TRAINER], [{"skill": "Animal Handling", "bonus": bonus, "proficient": True}])
    bundle = compile_character(value, actor_id=ME)
    assert bundle["skills"]["Animal Handling"] == bonus
    assert "Trainer" in bundle["diagnostics"]["skipped"]["passive"]
    assert any("explicit proficiency rank" in note and "unchanged" in note for note in bundle["diagnostics"]["notes"])


def test_new_skill_is_rank_zero_and_existing_named_rank_metadata_is_respected():
    missing = compile_character(sheet([TRAINER]), actor_id=ME)
    assert missing["skills"]["Animal Handling"] == 10
    present = compile_character(sheet([GRIFTER], [{"skill": "sleight of hand", "bonus": 12,
                                                 "proficiency": "expertise"}]), actor_id=ME)
    assert present["skills"] == {"Sleight of Hand": 12}


@pytest.mark.parametrize("source,skill,ability", SKILLS)
def test_factory_owner_skill_projection_preserves_provenance_and_adjustments(source, skill, ability):
    from character_sheet.service import CharacterSheetService
    from combat.factory_compiler import TYPED_AUTHORITY

    # The production owner-sheet snapshot calls this renderer, and Command 5
    # writes that snapshot verbatim to the portable owner's sheet member. Its
    # rank metadata distinguishes one PB from Expertise even with another +3.
    core = {"skills": {skill: 9, "History": 17},
            "skill_proficiency_multipliers": {skill: 1, "History": 2},
            "skill_ability_map": {skill: ability, "History": "INT"},
            "skill_sources": {skill: ["training", "independent adjustment"], "History": ["background"]}}
    rows = CharacterSheetService._skills(core)
    actual = next(row for row in rows if row["skill"] == skill)
    assert actual["proficiency"] == "proficient" and actual["proficiency_multiplier"] == 1
    value = sheet([source], rows)
    before = copy.deepcopy(value)
    mechanics = json.loads(TYPED_AUTHORITY.read_text())["mechanics"]
    projected, handled = compiled_skill_sheet(value, [source], mechanics,
                                              {"STR": 2, "DEX": 2, "CON": 2, "INT": 2, "WIS": 2, "CHA": 2}, 4, [])
    changed = next(row for row in projected["ability_scores_and_statistics"]["skills"] if row["skill"] == skill)
    assert changed["bonus"] == 13 and changed["proficiency_multiplier"] == 2
    assert changed["ability"] == actual["ability"] and changed["sources"] == actual["sources"]
    assert changed["expertise_source"] == source and handled == [source]
    assert next(row for row in projected["ability_scores_and_statistics"]["skills"] if row["skill"] == "History") == \
        next(row for row in rows if row["skill"] == "History")
    assert value == before
    assert compile_character(value, actor_id=ME)["skills"] == {skill: 13, "History": 17}


def test_no_owned_typed_expertise_preserves_original_sheet_object():
    trainer = json.loads(TYPED_AUTHORITY.read_text())["mechanics"][TRAINER]
    mechanics = {TRAINER: {**trainer, "effects": []}}
    value = sheet([TRAINER], [{"skill": "Animal Handling", "bonus": 6}])
    notes = []
    projected, handled = compiled_skill_sheet(value, [TRAINER], mechanics, {"WIS": 2}, 4, notes)
    assert projected is value and handled == [] and notes == []

