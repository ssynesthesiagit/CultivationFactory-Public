from __future__ import annotations

import copy
import importlib
import json
import zipfile
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core import FoundryError
from combat.canonical import canonical_sha256
from combat.character_adapter_service import CharacterCombatAdapter
from combat.character_runtime_adapter import (
    CharacterCombatRuntimeAdapter,
    CharacterCombatRuntimeEngine,
    RuntimeActionRequest,
    RuntimeResourceInitialization,
    SOURCE_ACTOR_ID,
    dummy_actor_template,
)
from combat.gate2_runtime_models import (
    ActionIntent,
    CandidateKind,
    ConditionInstance,
    LegalCandidate,
    Position,
    ReactionDecision,
    RuntimeObjectState,
)
from combat.gate3_reducer import Gate3EventReducer, enrich_committed_events
from combat.diagnostics import CombatGate1Error

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "fixtures/c3a/C1A_Clean_Fire_Qi_Proof_Character.zip"


@pytest.fixture(scope="session")
def runtime_package(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("c3ar-runtime-package")
    output = root / "candidate.zip"
    CharacterCombatAdapter().compile(SOURCE, output_dir=root / "artifacts", output_package=output)
    return output


@pytest.fixture(scope="session")
def adapter(runtime_package: Path) -> CharacterCombatRuntimeAdapter:
    return CharacterCombatRuntimeAdapter(runtime_package)


@pytest.fixture(scope="session")
def bundle(adapter: CharacterCombatRuntimeAdapter):
    return adapter.build_bundle(
        RuntimeResourceInitialization(
            qi_current=15,
            martial_focus_current=1,
            provenance_kind="TEST_FIXTURE",
            provenance_id="pytest:c3ar",
        )
    )


def runtime_engine(bundle, *, seed: str = "C3AR-TEST", target_team: str = "team:dummy", objects=(), target_reactions=()):
    target = dummy_actor_template(
        "dummy:target",
        team_id=target_team,
        armor_class=0,
        maximum_hp=1000,
        reaction_ids=target_reactions,
    ).model_copy(
        update={
            "saving_throws": {"STR": -100, "DEX": -100, "CON": 100, "INT": 0, "WIS": 0, "CHA": 0},
            "skills": {"Athletics": -100, "Acrobatics": -100, "Perception": -100, "Sleight of Hand": -100},
        }
    )
    return CharacterCombatRuntimeEngine(
        ROOT,
        bundle,
        match_seed=seed,
        additional_actors=(target,),
        positions={SOURCE_ACTOR_ID: Position(x=2, y=2), "dummy:target": Position(x=3, y=2)},
        objects=tuple(objects),
    )


def req(action_id: str, **kwargs) -> RuntimeActionRequest:
    return RuntimeActionRequest(
        request_id=f"request:{action_id}",
        actor_id=SOURCE_ACTOR_ID,
        action_id=action_id,
        **kwargs,
    )


def event_types(result) -> list[str]:
    return [row["event_type"] for row in result.events]


MECHANIC_IDS = (
    "action:core.dash", "action:core.disengage", "action:core.dodge", "action:core.unarmed_strike",
    "action:fire.burning_weapon", "action:fire.combustive_step", "action:fire.conflagration",
    "action:fire.fireball_art", "action:fire.flame_lash", "action:fire.ignite",
    "action:qi.meridian_regulation", "action:scoundrel.dirty_trick", "action:scoundrel.steal",
    "augment:fire.heat_haze", "augment:fire.lingering_conflagration", "augment:fire.overheat_ignite",
    "passive:cinder.fire_resistance", "passive:cinder.revealing_ember", "passive:cinder.touch_damage",
    "passive:fire.core_rules", "passive:origin.street_hardened", "passive:qi.qi_sensing",
    "passive:qi.technique_potency", "passive:scoundrel.exploited_opening",
    "passive:scoundrel.martial_focus_rules", "reaction:core.opportunity_attack",
    "reaction:fire.fire_ward", "reaction:qi.qi_armor", "resource:core.martial_focus", "resource:core.qi",
)
















def test_burning_weapon_ignite_flame_lash_and_once_per_turn_scopes(bundle):
    engine = runtime_engine(bundle, seed="burning-weapon")
    result = engine.execute_action(req("action:fire.burning_weapon"))
    assert engine.state.actors[SOURCE_ACTOR_ID].resources["resource:core.qi"] == 14
    assert engine.state.actors[SOURCE_ACTOR_ID].concentration is not None
    assert {"RESOURCE_SPENT", "CONCENTRATION_STARTED", "CONDITION_APPLIED"} <= set(event_types(result))

    # Use a deterministic hit seed for Flame Lash and Cinder Touch.
    lash = runtime_engine(bundle, seed="seed-8")
    result = lash.execute_action(req(
        "action:fire.flame_lash", target_id="dummy:target",
        option_ids=("PUSH_10_FT", "USE_CINDER_TOUCH"),
    ))
    assert {"ATTACK_ROLLED", "DAMAGE_COMMITTED", "MOVEMENT_COMMITTED", "ONCE_PER_TURN_CLAIMED"} <= set(event_types(result))
    actor = lash.state.actors[SOURCE_ACTOR_ID]
    with pytest.raises(CombatGate1Error):
        lash._claim_once_per_turn(actor, "passive:cinder.touch_damage")
    reset = lash.advance_isolated_turn_boundary(SOURCE_ACTOR_ID)
    assert "once_per_turn:passive:cinder.touch_damage" in reset
    lash._claim_once_per_turn(actor, "passive:cinder.touch_damage")

    # Find a deterministic hit without weakening attack rules.
    ignite = None
    for index in range(50):
        candidate = runtime_engine(bundle, seed=f"ignite:{index}")
        result = candidate.execute_action(req(
            "action:fire.ignite", target_id="dummy:target",
            option_ids=("INCREASE_BURN", "AUGMENT_OVERHEAT"),
        ))
        if "DAMAGE_COMMITTED" in event_types(result):
            ignite = candidate, result
            break
    assert ignite is not None
    candidate, result = ignite
    assert candidate.state.actors[SOURCE_ACTOR_ID].resources["resource:core.qi"] == 14
    assert any(row.condition_id == "condition:core.burning" for row in candidate.state.actors["dummy:target"].conditions.values())
    assert {"RESOURCE_SPENT", "PASSIVE_TRIGGERED", "DAMAGE_COMMITTED", "CONDITION_APPLIED"} <= set(event_types(result))


















