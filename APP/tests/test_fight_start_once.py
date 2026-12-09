"""Count work at fight creation and exercise both wielders' saved weapon options."""

from collections import Counter
import json
from pathlib import Path
from unittest.mock import patch
import zipfile

import pytest

from combat import factory_compiler
from combat.gate2_runtime_models import ActionIntent
from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX


ROOT = Path(__file__).resolve().parents[1]
PROJECTS = ("a0000001", "b0000002")
ACTORS = tuple(FACTORY_ACTOR_PREFIX + pid for pid in PROJECTS)


@pytest.fixture(scope="module")
def fight(tmp_path_factory):
    service = CombatService(ROOT, tmp_path_factory.mktemp("fight-start"))
    for pid, weapon in zip(PROJECTS, ("dao", "bi_shou")):
        sheet = {
            "identity": {"key_ability": "INT", "name": pid, "cultivation_level": 1, "proficiency_bonus": 2},
            "ability_scores_and_statistics": {
                "abilities": [{"ability": a, "score": 10, "modifier": 0} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
                "armor_class": {"base_value": 12}, "hit_points": {"maximum": 20},
                "primary_resource": {"name": "Qi", "maximum": 8}, "speed": {"walking_ft": 30},
            },
            "equipment": [{"starting_kit": {"items": [{"item_id": "tianxia.mortal.weapon." + weapon}]}}],
        }
        folder = service.combatant_library.install_root / pid
        folder.mkdir(parents=True)
        with zipfile.ZipFile(folder / "current.zip", "w") as archive:
            archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(sheet))

    service.tabletop_maps.save({
        "map_id": "weapon-yard", "display_name": "Weapon yard", "width_squares": 8, "height_squares": 8,
        "walls": [], "starts": {"team1": [[3, 4]], "team2": [[4, 4]]},
    })
    with (
        patch.object(service, "_factory_owner_sheet", wraps=service._factory_owner_sheet) as build_sheet,
        patch.object(factory_compiler, "compile_character", wraps=factory_compiler.compile_character) as compile_fighter,
        patch.object(factory_compiler, "register_bundle", wraps=factory_compiler.register_bundle) as register_bundle,
    ):
        match = service.create_factory_match(
            project_ids=[PROJECTS[0]], opponent_actor_ids=[ACTORS[1]],
            arena_id="battlefield:map.weapon-yard", match_seed="TWO-WEAPON-OWNERS",
        )
    calls = {
        "sheet": Counter(call.args[0] for call in build_sheet.call_args_list),
        "compile": Counter(call.kwargs["actor_id"] for call in compile_fighter.call_args_list),
        "validation": Counter(call.args[2]["actor_id"] for call in register_bundle.call_args_list),
    }
    return service, match["match_id"], calls


@pytest.mark.parametrize(("phase", "owners"), [
    pytest.param("sheet", PROJECTS, id="sheet"), pytest.param("compile", ACTORS, id="compile"),
    pytest.param("validation", ACTORS, id="validation"),
])
def test_fight_start_builds_each_fighter_once(fight, phase, owners):
    _, _, calls = fight
    assert calls[phase] == Counter(owners)


def _offers_attack(engine, sources, target):
    return any(candidate.source_definition_id in sources and candidate.target_ids == (target,)
               for candidate in engine.action_candidates_for_sources(sources))


def test_each_fighter_can_attack_with_the_other_fighters_weapon_while_holding_it(fight):
    service, match_id, _ = fight
    engine = service.persistence.load_match(match_id).engine
    own_weapon = {b["actor_id"]: b["weapons"][0]["owner_action"] for b in engine.typed_bundle_documents}
    for turn, holder in enumerate(engine.state.initiative_order):
        assert engine.state.current_actor_id == holder
        owner = next(aid for aid in ACTORS if aid != holder)
        borrowed = {action.source_definition_id for action in engine.action_catalog.values()
                    if action.owner_id == holder and action.parameters.get("requires_held_weapon") == own_weapon[owner]}

        assert borrowed
        assert not _offers_attack(engine, borrowed, owner)
        engine._apply_condition(engine.state.actors[owner], "condition:typed.disarmed", "test:disarm", holder,
                                expires_on="UNTIL_REMOVED", data={"disables_action": own_weapon[owner], "held_by": holder})
        assert _offers_attack(engine, borrowed, owner)
        if turn == 0:
            end = next(c for c in engine.legal_candidates() if c.kind == "END_TURN")
            engine.execute_intent(ActionIntent(intent_id="test:next-fighter", decision_id=end.decision_id,
                                               candidate_id=end.candidate_id, actor_id=holder,
                                               state_version=end.state_version, target_ids=end.target_ids))
