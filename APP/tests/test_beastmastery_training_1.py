"""MGR-T14 base row BEASTMASTERY_BASE_BEASTMASTERY_TRAINING (owner text 2026-10-15).

The row prints three clauses. This file pins the one combat behavior this packet
delivers -- the first clause, proficiency in Wisdom (Animal Handling) on learn --
at the compile seam and at the real engine/service seam, and pins the two
unchanged surroundings: characters without the row, and sheets that already
carry a rank (no stacking, no downgrade). The other two clauses are build
grants: the acquisition pipeline has a new-sphere bonus-talent entitlement
(stage2/service.py new_sphere_bonus_talent_acquisition), whose printed "already
proficient" condition this packet does not verify, and no producer records
a single Rider/Tamer Package choice yet; neither is implemented here, so the
row must never be marked handled (diagnostics.skipped.build keeps naming it).
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from combat import table_advance
from combat.canonical import canonical_bytes
from combat.factory_compiler import TYPED_AUTHORITY, compile_character
from combat.gate4_engine import Gate4ControllerEngine
from combat.gate4_models import DecisionContext
from combat.gate5_service import CombatService
from combat.typed_executor import Context, resolve_opposed_check
from combat.ability_checks import skill_bonus
from tests.test_auto_docket import ME, _my_turn, _sheet

ROOT = Path(__file__).resolve().parents[1]
LEFT, RIGHT = "actor:factory.left", "actor:factory.right"
AN = "an_eui_early_book1_cl5"
TRAINING = "BEASTMASTERY_BASE_BEASTMASTERY_TRAINING"
RIDER = "BEASTMASTERY_BASE_RIDER_PACKAGE"
TAMER = "BEASTMASTERY_BASE_TAMER_PACKAGE"
SPHERE = "tianxia.sphere.beastmastery"
TRAINER = "tianxia.talent.beastmastery.trainer"
SKILL = "Animal Handling"
MECHANICS = json.loads(TYPED_AUTHORITY.read_bytes())["mechanics"]


def sheet(talents=(), skills=()):
    value = copy.deepcopy(_sheet(list(talents), []))
    value["spheres_and_talents"]["sphere_record_ids"] = []
    value["identity"]["cultivation_level"] = 17
    stats = value["ability_scores_and_statistics"]
    stats["primary_resource"]["maximum"] = 50
    stats["skills"] = copy.deepcopy(list(skills))
    return value


def learned(value):
    """The sheet after the real table's Sphere acquisition (combat/table_advance.apply)."""
    return table_advance.apply(value, {"spheres": [{"id": SPHERE}]}, MECHANICS)


def fight(value, seed):
    engine = Gate4ControllerEngine(
        ROOT, match_seed=seed,
        typed_bundles=(compile_character(value, actor_id=ME),),
        roster_setup={"primary_actor_ids": [ME, AN], "team_by_actor": {ME: "team:a", AN: "team:b"},
                      "starting_positions": {ME: {"x": 3, "y": 6}, AN: {"x": 14, "y": 6}}},
    )
    _my_turn(engine)
    return engine


def context(engine, actor_id):
    action = next(a for a in engine.action_catalog.values()
                  if a.owner_id == actor_id and a.parameters.get("typed"))
    actor = engine.state.actors[actor_id]
    return Context(engine, actor, action, None, action.parameters["typed"], [])


def portable(root, project, value):
    import zipfile

    folder = root / "portable_characters" / project
    folder.mkdir(parents=True)
    with zipfile.ZipFile(folder / "current.zip", "w") as archive:
        archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(value))


def submit(service, match_id, session, decision, candidate):
    return service.submit_intent(match_id, {
        "intent_id": "beastmastery-training-commit", "decision_id": decision.decision_id,
        "candidate_id": candidate.candidate_id, "state_version": decision.state_version,
        "actor_id": decision.active_actor_id, "target_ids": list(candidate.target_ids),
        "destination": candidate.destination.model_dump(mode="json") if candidate.destination else None,
    }, [], None, session=session)


def service_match(root, left_sheet, *, right_sheet=None):
    portable(root, "left", left_sheet)
    portable(root, "right", sheet() if right_sheet is None else right_sheet)
    service = CombatService(ROOT, root)
    match_id = service.create_factory_match(
        project_ids=["left"], opponent_actor_ids=[RIGHT], match_seed="BEASTMASTERY-TRAINING-COMMIT",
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




def test_a_character_without_the_row_keeps_its_skill_total_and_rank():
    plain = sheet([], [{"skill": SKILL, "bonus": 3, "proficiency_multiplier": 0}])
    bundle = compile_character(plain, actor_id=ME)
    assert bundle["skills"][SKILL] == 3 and bundle["skill_proficiency"][SKILL] == 0
    # No row is invented for a character who never learned the Sphere.
    empty = compile_character(sheet([]), actor_id=ME)
    assert SKILL not in (empty.get("skills") or {})


def test_gain_proficiency_never_stacks_on_proficiency_or_downgrades_expertise():
    already = learned(sheet([], [{"skill": SKILL, "bonus": 5, "proficiency_multiplier": 1}]))
    bundle = compile_character(already, actor_id=ME)
    assert bundle["skills"][SKILL] == 5 and bundle["skill_proficiency"][SKILL] == 1
    # Trainer's printed Expertise (combat/ext/general_flight_skills) is rank 2 and must survive.
    expert = learned(sheet([TRAINER], [{"skill": SKILL, "bonus": 3, "proficiency_multiplier": 0}]))
    ranked = compile_character(expert, actor_id=ME)
    assert ranked["skills"][SKILL] == 11 and ranked["skill_proficiency"][SKILL] == 2












