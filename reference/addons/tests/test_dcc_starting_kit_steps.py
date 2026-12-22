"""Controller starting-kit steps and the resulting equipment display."""

from __future__ import annotations

import pytest

from app.core import FoundryError
from character_creation.creative_controller.linear_menus import CommittedState, build_step_menu
from character_creation.creative_controller.linear_walk import commit_option, replay_committed_state
from character_creation.response_materialization import canonical_starting_kit

BRAT = "tianxia.background.military_brat"
QI = "tianxia.path.qi_cultivation"


def _state() -> CommittedState:
    return CommittedState(by_slot={"background_choice": [BRAT], "path_choice": [QI]})


def _pick(state: CommittedState, step_id: str, cue_fragment: str) -> CommittedState:
    menu = build_step_menu({}, {}, state, step_id=step_id)
    assert menu is not None
    option = next(option for option in menu.options if cue_fragment in option.cue)
    return commit_option(menu, option.option_id, state)














@pytest.mark.parametrize("printed_ammunition", [False, True])
def test_generated_ranged_character_gets_usable_weapon_and_printed_ammunition(monkeypatch, printed_ammunition) -> None:
    import json
    from character_creation.constructed_arts.records import validate_starting_kit_record
    from character_creation.service import CharacterCreationExecutionService
    from combat.factory_compiler import compile_character
    from factory_authoring import starting_kits

    bow = "tianxia.mortal.weapon.duan_gong"
    arrows = "tianxia.mortal.gear.arrows_20"
    if printed_ammunition:
        original = starting_kits.background_kit

        def background(background_id):
            kit = original(background_id)
            # Synthetic printed choice, not an edit to the shipped kit authority.
            kit["entries"].append({"kind": "choice", "printed": "arrows or bolts", "options": [
                {"kind": "item", "item_id": "tianxia.mortal.gear.bolts_20", "quantity": 1},
                {"kind": "item", "item_id": arrows, "quantity": 1},
            ]})
            return kit

        monkeypatch.setattr(starting_kits, "background_kit", background)
    pairs = [
        {"sphere_id": "tianxia.sphere.sniper", "talent_id": "TAL_SNIPER_DEADLY_SHOT"},
        {"sphere_id": "tianxia.sphere.barrage", "talent_id": "TAL_BARRAGE_HAMMERING_SHOTS"},
    ]
    state = CommittedState(by_slot={**_state().by_slot,
        "background_sphere_choice": ["alias:sphere"], "background_talent_choice": ["alias:talent"]}, pairs=pairs)
    request = {"owner_gear_preferences": [bow]}
    menu = build_step_menu(request, {}, state, step_id="starting_kit_option")
    state = commit_option(menu, menu.options[0].option_id, state)
    raw_menus = starting_kits.choice_menus(BRAT, QI)
    for raw in raw_menus:
        step = "starting_kit_choice:" + raw["choice_id"]
        menu = build_step_menu(request, {}, state, step_id=step)
        if raw["choice_id"] == "path:1":
            # Qi's first option is a staff; only the thrown daggers fit.
            assert [option.choice_ids for option in menu.options] == [("path:1=1",)]
        if raw["choice_id"] == "background:1":
            assert len(menu.options) == 1 and "Shortbow" in menu.options[0].cue
        state = commit_option(menu, menu.options[0].option_id, state)
    intent = {"selected_by_slot": dict(state.by_slot), "acquisition_intent": {
        "starting_kit": state.bounded["starting_kit"], "sphere_free_talent_pairs": pairs,
    }}
    if printed_ammunition:
        ammo_choice = next(raw["choice_id"] for raw in raw_menus if raw["printed"] == "arrows or bolts")
        assert state.bounded["starting_kit"]["picks"][ammo_choice] == 1
        # Even without ability requirements (e.g. gatherer), an explicit
        # incompatible pick or an omitted pick cannot silently become arrows.
        for ammo_pick in (0, None):
            picks = dict(state.bounded["starting_kit"]["picks"])
            if ammo_pick is None:
                picks.pop(ammo_choice)
            else:
                picks[ammo_choice] = ammo_pick
            with pytest.raises(FoundryError, match="Choose the ammunition your weapon uses"):
                starting_kits.resolve_starting_kit(BRAT, QI, picks=picks)
    kit, record = CharacterCreationExecutionService._starting_kit_construction(
        intent, "generated-ranged-kit", 1, owner_gear_preferences=[bow],
    )
    from weapon_requirements import item_fits_requirement, owned_weapon_requirements

    needs = owned_weapon_requirements([row["talent_id"] for row in pairs], [row["sphere_id"] for row in pairs])
    items = kit["resolved"]["items"]
    assert bow in {row["item_id"] for row in items}
    assert all(any(item_fits_requirement(starting_kits.item_definition(row["item_id"]), need)
                   for row in items) for need in needs)
    assert (arrows in {row["item_id"] for row in items}) is printed_ammunition
    assert any("ammunition" in warning for warning in kit["resolved"].get("warnings", [])) is not printed_ammunition
    assert validate_starting_kit_record(json.loads(json.dumps(record))) == kit
    # The resulting generated sheet uses the real combat compiler too.
    sheet = {
        "identity": {"cultivation_level": 1, "proficiency_bonus": 2, "path": "Qi Cultivation", "key_ability": "CON"},
        "ability_scores_and_statistics": {
            "abilities": [{"ability": ability, "score": 14, "modifier": 2}
                          for ability in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
            "primary_resource": {"name": "Qi", "maximum": 10},
            "hit_points": {"maximum": 20}, "speed": {"walking_ft": 30},
        },
        "spheres_and_talents": {"sphere_record_ids": [row["sphere_id"] for row in pairs],
                               "learned_talent_record_ids": [row["talent_id"] for row in pairs]},
        "equipment": [{"starting_kit": {"items": items}}],
    }
    actions = compile_character(sheet, actor_id="actor:generated.ranged")["action_catalog"]
    assert any(row["display_name"].startswith("Snipe Shot: Duan Gong") for row in actions)
    assert any(row["display_name"].startswith("Barrage: Duan Gong") for row in actions)
    # A stale/manual response cannot omit a weapon decision and acquire item 0.
    intent["acquisition_intent"]["starting_kit"]["picks"].pop("path:1")
    with pytest.raises(FoundryError):
        CharacterCreationExecutionService._starting_kit_construction(intent, "missing-weapon", 1)






def test_creation_weapon_query_does_not_load_combat_runtime() -> None:
    import subprocess
    import sys

    subprocess.run([sys.executable, "-c",
        "import sys; from weapon_requirements import owned_weapon_requirements; "
        "assert owned_weapon_requirements(spheres=['tianxia.sphere.barrage']); "
        "assert not any(name.split('.')[0] in {'combat', 'factory_authoring'} for name in sys.modules)"],
        check=True)
    # Combat's parent already imports authoring through typed_amounts on
    # main. The docket must add no authoring dependency of its own.
    subprocess.run([sys.executable, "-c",
        "import sys; import combat.ext; "
        "assert 'combat.ext.docket_maneuvers' not in sys.modules; "
        "before = {name for name in sys.modules if name.split('.')[0] == 'factory_authoring'}; "
        "from combat.ext.docket_maneuvers import MANEUVERS; "
        "assert MANEUVERS; "
        "assert {name for name in sys.modules if name.split('.')[0] == 'factory_authoring'} == before"],
        check=True)


