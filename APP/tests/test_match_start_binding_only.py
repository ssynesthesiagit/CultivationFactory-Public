"""Rebuilding the combat engine must preserve a committed fight and its journal."""

from combat.canonical import canonical_sha256
from combat.factory_compiler import compile_character
from combat.gate2_runtime_content import AN
from combat.gate3_reducer import canonical_state_sha256
from combat.gate5_service import CombatService
from tests.h1_support import ME, ROOT, sheet


def test_binding_preserves_committed_fight_and_journal(tmp_path):
    sword = "tianxia.mortal.weapon.jian"
    character = sheet(
        [],
        primary="Qi", cl=15,
        kit={"starting_kit": {"items": [{"item_id": sword, "name": "Jian", "quantity": 1}]}},
    )
    character["ability_scores_and_statistics"]["initiative"] = {"bonus": 30}
    service = CombatService(ROOT, tmp_path)
    bundle = compile_character(character, actor_id=ME)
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
    assert actor.equipment_readiness[bundle["carrying"]["starting_loadout"]["primary_weapon"]] == 1
    assert engine.state.objects["object:map.1"].component["door_open"] == 0
    committed_hash = canonical_state_sha256(engine.state)
    committed_sequence = engine.state.event_sequence

    reloaded = CombatService(ROOT, tmp_path).persistence.load_match(session.match_id).engine
    assert canonical_state_sha256(reloaded.state) == committed_hash
    assert reloaded.state.event_sequence == committed_sequence
    assert "system:door.open.free" in reloaded.action_catalog
    assert (door["x"], door["y"]) in reloaded.grid.blocked

    history = canonical_sha256([e.model_dump(mode="json") for e in reloaded.events])
    reloaded._bind_engine()
    assert canonical_state_sha256(reloaded.state) == committed_hash
    assert reloaded.state.event_sequence == committed_sequence
    assert canonical_sha256([e.model_dump(mode="json") for e in reloaded.events]) == history
