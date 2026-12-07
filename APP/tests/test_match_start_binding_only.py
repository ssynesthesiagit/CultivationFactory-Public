"""Rebuilding the combat engine must preserve a committed fight and its journal."""

from combat import ext
from combat.canonical import canonical_sha256
from combat.ext import blacksmith_kit, mudang_ritual, talismans
from combat.factory_compiler import compile_character
from combat.gate2_runtime_content import AN
from combat.gate2_runtime_models import ActionIntent
from combat.gate3_reducer import canonical_state_sha256
from combat.gate5_service import CombatService
from combat.typed_executor import mark_condition_id
from tests.h1_support import ME, ROOT, sheet


def test_binding_preserves_committed_fight_and_journal(tmp_path):
    sword = "tianxia.mortal.weapon.jian"
    character = sheet(
        [blacksmith_kit.KIT, mudang_ritual.GUT, "tianxia.talent.talismans.qi_storage_talisman"],
        primary="Resonance", cl=15,
        kit={"starting_kit": {"items": [{"item_id": sword, "name": "Jian", "quantity": 1}]}},
    )
    character["ability_scores_and_statistics"]["initiative"] = {"bonus": 30}
    service = CombatService(ROOT, tmp_path)
    bundle = service._with_prefight(compile_character(character, actor_id=ME),
                                    {ME: ["setup-choice:gut_ritual_completed:1"]})
    arena = service.factory_arenas(include_retired=True)["battlefield:factory_pillar_arena"]
    door = {"id": 1, "kind": "door", "x": 4, "y": 6, "interaction": "simple_door",
            "door_open": 0, "door_locked": 0, "door_jammed": 0}
    session = service.persistence.create_match(
        match_seed="BIND-SAVED-FIGHT", typed_bundles=(bundle,), battlefield={**arena, "map_objects": [door]},
        roster_setup={"primary_actor_ids": [ME, AN], "team_by_actor": {ME: "team:a", AN: "team:b"},
                      "starting_positions": {ME: {"x": 3, "y": 6}, AN: {"x": 8, "y": 6}}},
    )
    engine = session.engine
    actor = engine.state.actors[ME]
    forge_mark = mark_condition_id("Forge Mark", ME)
    assert any(c.condition_id == forge_mark for c in actor.conditions.values())
    assert mudang_ritual.anchor(engine, actor) is not None
    assert actor.resources[mudang_ritual.RESONANCE] == actor.resource_maximums[mudang_ritual.RESONANCE] - 4
    assert any(c.condition_id.startswith(talismans.QI_STORAGE) for c in actor.conditions.values())
    assert actor.equipment_readiness[bundle["carrying"]["starting_loadout"]["primary_weapon"]] == 1
    assert engine.state.objects["object:map.1"].component["door_open"] == 0

    # Spend the prepared mark so a seeder that checks for an existing mark is observable on reload.
    use = next(c for c in engine.legal_candidates() if c.source_definition_id.endswith("blacksmith.set_edge"))
    intent = ActionIntent(
        intent_id="test:spend-prepared-mark", actor_id=use.actor_id, candidate_id=use.candidate_id,
        decision_id=use.decision_id, state_version=use.state_version, target_ids=use.target_ids,
        option_ids=use.option_ids,
    )
    session.submit_intent(intent, primary_decision_record=None, reaction_provider=None)
    assert all(c.condition_id != forge_mark for c in engine.state.actors[ME].conditions.values())
    committed_hash = canonical_state_sha256(engine.state)
    committed_sequence = engine.state.event_sequence

    reloaded = CombatService(ROOT, tmp_path).persistence.load_match(session.match_id).engine
    assert canonical_state_sha256(reloaded.state) == committed_hash
    assert reloaded.state.event_sequence == committed_sequence
    assert "system:door.open.free" in reloaded.action_catalog
    assert (door["x"], door["y"]) in reloaded.grid.blocked

    history = canonical_sha256([e.model_dump(mode="json") for e in reloaded.events])
    ext.run_strict("match_start", reloaded)
    assert canonical_state_sha256(reloaded.state) == committed_hash
    assert reloaded.state.event_sequence == committed_sequence
    assert canonical_sha256([e.model_dump(mode="json") for e in reloaded.events]) == history
