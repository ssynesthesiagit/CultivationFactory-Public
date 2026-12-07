"""BODYKEY2: one recorded Path key pick, read by one function.

Body Refining's key ability is Strength, Dexterity or Constitution and Qi
Cultivation's Intelligence or Charisma, each chosen once; Spirit Awakening's is
Wisdom (Cultivator's Handbook 03_paths_and_multipathing.md:7-9,
04_body_refining.md:7-9, 05_qi_cultivation.md:7, 02_character_creation.md:46).
Hit points and Constitution saves stay Constitution. Synthetic sheets and public
authority only: creator walk, Stage 2 contracts and formulas, Grow, and a cold
table compile.
"""
from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

import path_keys
from app.core import FoundryError
from character_creation.creative_controller import linear_walk
from character_creation.creative_controller.linear_menus import CommittedState, build_step_menu
from combat import table_advance, table_levelup
from combat.ext import integrated_weapons
from combat.factory_compiler import compile_character
from non_sphere_authority.service import NonSphereAuthorityService
from projector.path_feature_statistics import load_path_feature_statistic_formulas, resolve_armor_class
from stage2.formulas import FormulaError, evaluate_formula
from stage2.service import KIND_PARAMETER_KEYS

ROOT = Path(__file__).resolve().parents[1]
BODY = "tianxia.path.body_refining"
QI = "tianxia.path.qi_cultivation"
SPIRIT = "tianxia.path.spirit_awakening"
AUTHORITY = ROOT / "non_sphere_authority" / "authority"
BIBLE_PATHS = ROOT / "authority" / "bible" / "01_cultivators_handbook" / "03_paths_and_multipathing.md"
UNARMORED = "tianxia.path.body_refining.feature.unarmored_defense"


def _scores(**scores):
    values = {a: scores.get(a, 10) for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")}
    return values, {a: (v - 10) // 2 for a, v in values.items()}


def _sheet(paths, key, rows=(), **scores):
    values, mods = _scores(**scores)
    return {
        "identity": {"display_name": "Key Student", "cultivation_level": 4, "proficiency_bonus": 2,
                     "path_ids": list(paths), "key_ability": key, "paths": [dict(row) for row in rows]},
        "path_and_subpath": {"path_record_ids": list(paths), "path_feature_record_ids": []},
        "ability_scores_and_statistics": {
            "abilities": [{"ability": a, "score": v, "modifier": mods[a]} for a, v in values.items()],
            "armor_class": {"base_value": 12}, "hit_points": {"maximum": 40}, "speed": {"walking_ft": 30},
            "primary_resource": {"name": "Stamina", "maximum": 12}},
        "spheres_and_talents": {"sphere_record_ids": [], "learned_talent_record_ids": []},
        "selected_record_sections": {},
    }


def _record(path_id):
    return NonSphereAuthorityService(root_dir=ROOT).project_locked_path_catalog_record(path_id)["compatibility"]["factory"]["stage2_authority"]


# ------------------------------------------------------------------ data check
def test_every_path_index_and_master_row_lists_exactly_the_bible_key_abilities():
    names = set(path_keys.ABILITY_NAMES.values())
    printed = {}
    for line in BIBLE_PATHS.read_text(encoding="utf-8").splitlines()[6:9]:
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        printed[cells[0].strip("*")] = [word for word in re.findall(r"[A-Z][a-z]+", cells[1]) if word in names]
    assert printed == {"Body Refining": ["Strength", "Dexterity", "Constitution"],
                       "Qi Cultivation": ["Intelligence", "Charisma"], "Spirit Awakening": ["Wisdom"]}
    master = json.loads((AUTHORITY / "Tianxia_Path_Index_Master_P2A.json").read_text(encoding="utf-8"))
    indexes = sorted(AUTHORITY.glob("*.path_index.p2a.json"))
    assert len(indexes) == len(master["paths"]) == 3
    for row in master["paths"]:
        index = json.loads((AUTHORITY / row["index_file"]).read_text(encoding="utf-8"))
        assert index["path_profile"]["key_ability"] == row["key_ability"]
        assert row["key_ability"]["options"] == printed[row["display_name"]]
        codes = tuple(code for code, name in path_keys.ABILITY_NAMES.items() if name in printed[row["display_name"]])
        assert set(path_keys.key_options(row["canonical_id"])) == set(codes)
    body = json.loads((AUTHORITY / "body_refining.path_index.p2a.json").read_text(encoding="utf-8"))
    assert body["resource_rules"]["minimum_formula"] == "0"  # 04_body_refining.md:9 "minimum 0"


def test_final_compiler_accepts_exactly_each_paths_recorded_key_options():
    # The final compiler is a second reader of the recorded pick: it must accept
    # every key the Path index offers (STR/DEX Body, CHA Qi) and no other, or a
    # legal STR/DEX Body character is refused at materialization.
    from factory_authoring.final_compiler.compile_character_v2 import PATH_RULES

    for path_id, display in ((BODY, "Body Refining"), (QI, "Qi Cultivation"), (SPIRIT, "Spirit Awakening")):
        options = path_keys.key_options(path_id)
        expected = set(options) | {path_keys.ABILITY_NAMES[code] for code in options}
        assert set(PATH_RULES[display]["key_abilities"]) == expected


# ------------------------------------------------------------------ creator
def test_body_walk_asks_strength_dexterity_or_constitution_once_and_spirit_asks_nothing():
    state = CommittedState.empty().with_identity("Key Student", "Student", "A wrestler").with_slot("path_choice", [BODY])
    step = linear_walk.next_step({}, {}, state, [])
    assert step.step_id == f"path_key_ability:{BODY}" and step.action == linear_walk.ACTION_MENU
    assert sorted(option.choice_ids[0] for option in step.menu.options) == ["CON", "DEX", "STR"]
    dex = next(option for option in step.menu.options if option.choice_ids == ("DEX",))
    assert "Dexterity" in dex.cue and "Body Refining" in dex.cue
    state = linear_walk.commit_option(step.menu, dex.option_id, state)
    assert state.bounded[path_keys.CHOICE_FIELD] == {BODY: "DEX"}
    assert build_step_menu({}, {}, state, step_id=f"path_key_ability:{BODY}") is None
    assert not any(step_id.startswith("path_key_ability:") for step_id, _, _ in linear_walk._step_descriptors({}, {}, state))
    spirit = CommittedState.empty().with_identity("Key Student", "Student", "A seer").with_slot("path_choice", [SPIRIT])
    assert build_step_menu({}, {}, spirit, step_id=f"path_key_ability:{SPIRIT}") is None
    assert not any(step_id.startswith("path_key_ability:") for step_id, _, _ in linear_walk._step_descriptors({}, {}, spirit))
    # The pick becomes the creator's path_acquisition row parameter; a missing pick is refused, never guessed.
    rows = [{"kind": "path_acquisition", "record_id": BODY, "parameters": {"key_ability": "DEX"}},
            {"kind": "path_acquisition", "record_id": SPIRIT}]
    assert path_keys.proposal_key(rows, BODY) == "DEX" and path_keys.proposal_key(rows, SPIRIT) == "WIS"
    with pytest.raises(FoundryError) as missing:
        path_keys.proposal_key([{"kind": "path_acquisition", "record_id": QI}], QI)
    assert missing.value.code == "PATH_KEY_ABILITY_MISSING" and "Intelligence or Charisma" in missing.value.message


# ------------------------------------------------------------------ Stage 2 contracts
def test_proposal_parameters_match_the_kind_parameter_keys():
    schema = json.loads((ROOT / "schemas" / "Stage2_Advancement_Proposal_v2.schema.json").read_text(encoding="utf-8"))
    names = set(schema["properties"]["choices"]["items"]["properties"]["parameters"]["properties"])
    assert names == set().union(*KIND_PARAMETER_KEYS.values())
    assert KIND_PARAMETER_KEYS["path_acquisition"] == {"key_ability"}


def _advancement(details):
    binding = {"role": "path_authority", "record_id": BODY, "record_hash": "a" * 64, "pack_id": "p", "pack_version": "1",
               "pack_hash": "b" * 64, "source_id": "s", "source_hash": "c" * 64, "source_anchor": "x", "source_path": "",
               "causal_event_id": None}
    return {"kind": "path_acquisition", "target_cl": 1, "details": details, "authority_bindings": [binding],
            "calculation": {"rule_id": "r", "formula": None, "inputs": {}, "outputs": {}, "trace": {}}}


@pytest.mark.parametrize("details,valid", [
    ({"key_ability": "DEX"}, True), ({"key_ability": "WIS"}, True), ({}, False),
    ({"key_ability": "DEX", "ability": "DEX"}, False), ({"key_ability": "Dexterity"}, False),
])
def test_every_path_acquisition_event_records_exactly_its_key(details, valid):
    schema = json.loads((ROOT / "schemas" / "Advancement_Event_v3.schema.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema["properties"]["advancement"])
    assert validator.is_valid(_advancement(details)) is valid
    other = dict(_advancement({"key_ability": "DEX"}), kind="subpath_acquisition")
    assert not validator.is_valid(other)


def test_stage2_writer_check_refuses_a_missing_or_illegal_pick():
    assert path_keys.checked(BODY, "dex") == "DEX" and path_keys.checked(SPIRIT) == "WIS"
    with pytest.raises(FoundryError) as missing:
        path_keys.checked(BODY)
    assert missing.value.code == "PATH_KEY_ABILITY_MISSING"
    assert "Strength, Dexterity or Constitution" in missing.value.message
    with pytest.raises(FoundryError) as illegal:
        path_keys.checked(QI, "CON")
    assert illegal.value.code == "PATH_KEY_ABILITY_ILLEGAL" and "Qi Cultivation" in illegal.value.message


def test_dex_body_stamina_and_cha_qi_pool_use_the_recorded_key_and_hit_points_stay_con():
    _, mods = _scores(DEX=16, CON=12, CHA=18, INT=8)
    body, qi = _record(BODY), _record(QI)
    assert "key_ability" not in body and "key_ability" not in qi
    context = {"cl": 4, "pb": 2, "ability_modifiers": mods, "path_key_abilities": {BODY: "DEX", QI: "CHA"}}
    assert evaluate_formula(body["resources"][0]["base_formula"]["root"], context).value == 4 * 3
    assert evaluate_formula(qi["resources"][0]["base_formula"]["root"], context).value == 4 * 4
    low = dict(context, ability_modifiers=dict(mods, DEX=-1))
    assert evaluate_formula(body["resources"][0]["base_formula"]["root"], low).value == 0  # minimum 0
    # Hit points add CON whatever the key is (04_body_refining.md:8).
    assert evaluate_formula(body["hp_level1_formula"]["root"], context).value == 12 + mods["CON"]
    with pytest.raises(FormulaError):
        evaluate_formula(body["resources"][0]["base_formula"]["root"], dict(context, path_key_abilities={}))


# ------------------------------------------------------------------ Grow
def test_grow_added_body_records_its_pick_and_is_refused_without_one():
    sheet = _sheet([QI], "INT")
    add = {"path_id": BODY, "access": "gm", "source_id": "GM ruling", "confirmed": True, "key_ability": ""}
    problem = table_levelup._add_problem(sheet, add, 3)
    assert "Strength, Dexterity or Constitution" in problem
    add["key_ability"] = "STR"
    assert table_levelup._add_problem(sheet, add, 3) == ""
    assert table_levelup._add_record(add)["key_ability"] == "STR"
    table_levelup._grant_path(sheet, BODY, 3, table_levelup._add_key(add))
    assert {"path_id": BODY, "effective_cl": 3, "key_ability": "STR"} in sheet["identity"]["paths"]
    assert path_keys.sheet_key(sheet, BODY) == "STR" and path_keys.sheet_key(sheet) == "INT"


def test_a_held_body_path_with_no_recorded_key_is_named_not_defaulted():
    sheet = _sheet([QI, BODY], "INT")
    with pytest.raises(FoundryError) as missing:
        path_keys.sheet_key(sheet, BODY)
    assert missing.value.code == "PATH_KEY_ABILITY_MISSING" and "Body Refining" in missing.value.message


# ------------------------------------------------------------------ cold table
def _install(root, sheet, pid):
    path = root / "portable_characters" / pid / "current.zip"
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("Tianxia_Owner_Character_Sheet_v1.json", json.dumps(sheet))


def _cold_sheet(tmp_path, sheet, pid):
    from combat.gate5_service import CombatService
    from combat.tabletop_service import TabletopService

    _install(tmp_path, sheet, pid)
    return TabletopService(CombatService(ROOT, tmp_path), tmp_path).combat._factory_owner_sheet(pid)


def test_cold_table_dex_body_uses_dex_for_numbers_ac_and_integrated_weapons(tmp_path):
    pid = "0badc0de-0000-4000-8000-0000000000b2"
    source = _sheet([BODY], "DEX", DEX=16, CON=12, STR=8)
    source["ability_scores_and_statistics"]["saving_throws"] = {"CON": 1}
    sheet = _cold_sheet(tmp_path, source, pid)
    bundle = compile_character(sheet, actor_id="actor:dex_body")
    numbers = bundle["actor_numbers"]
    assert path_keys.sheet_key(sheet) == "DEX"
    assert numbers["key_mod"] == 3 and numbers["attack_bonus"] == 2 + 3 and numbers["save_dc"] == 8 + 2 + 3
    assert numbers["con_mod"] == 1  # CON saves and hit points stay Constitution
    # Unarmored Defense: 10 + Body Refining key ability modifier + PB (04_body_refining.md:54).
    scores = table_advance.current_scores(sheet)
    context = table_advance._formula_context(sheet, scores)
    assert context["path_key_abilities"] == {BODY: "DEX"}
    ac = resolve_armor_class(load_path_feature_statistic_formulas(ROOT), [UNARMORED],
                             baseline_rule={"rule_id": "baseline", "formula": {"formula_id": "baseline"}},
                             baseline_value=13, baseline_trace={}, context=context)
    assert ac["ac_base"] == 10 + 3 + 2
    # "Use your Body Refining key ability for attack and damage rolls" (01_body_refining_subpaths.md:597).
    info = {"owner_sheet": sheet, "mods": {"DEX": 3, "CON": 1, "STR": -1}, "numbers": {"attack_bonus": 5}}
    typed = {"numbers": {"attack_bonus": 1}, "weapon": {"damage": {"modifier": -1}}, "magic_bonus": 1}
    variant = integrated_weapons.constitution_typed(info, typed)
    assert variant["weapon"]["damage"]["modifier"] == 3 + 1 and variant["numbers"]["attack_bonus"] == 5
    assert integrated_weapons.body_key_name(info) == "Dexterity"


def test_dex_keyed_body_offers_one_dexterity_integrated_weapon_option():
    # The "(Dexterity)" option comes once: when the recorded Body key is DEX, the key variant
    # already is the Dexterity choice, so the #integrated_dex swap must not repeat it.
    from combat.gate2_runtime_models import ActionDefinition, EconomyKind

    sheet = _sheet([BODY], "DEX", DEX=16, CON=12, STR=8)
    row = "tianxia.path.body_refining.feature.chain_body_integration"
    typed = {"source": "weapon.jian", "proficient": True, "effects": [{"type": "attack"}],
             "numbers": {"attack_bonus": 4}, "weapon": {"ability_modifier": 2, "damage": {"modifier": 2}}, "magic_bonus": 0}
    base = ActionDefinition(source_definition_id="action:weapon.jian", display_name="Jian", owner_id="actor:dex_body",
                            economy=EconomyKind.ACTION, resolution_kind="ATTACK", target_kind="CREATURE",
                            parameters={"typed": typed})
    info = {"owner_sheet": sheet, "owned_ids": [row],
            "mechanics": {row: {"effects": [{"type": "path_passive", "kind": "integrated_weapon", "group": "blade", "dex": True}]}},
            "actions": [base], "mods": {"DEX": 3, "CON": 1, "STR": -1}, "numbers": {"attack_bonus": 5}}
    variants = integrated_weapons.constitution_variants(info)
    assert [v.display_name for v in variants] == ["Jian (Dexterity)"]
    assert [c.label for v in variants for c in v.variant.choices] == ["Dexterity"]


def test_cold_table_cha_qi_pool_and_attack_use_cha(tmp_path):
    pid = "0badc0de-0000-4000-8000-0000000000c3"
    sheet = _cold_sheet(tmp_path, _sheet([QI], "CHA", CHA=18, INT=8), pid)
    numbers = compile_character(sheet, actor_id="actor:cha_qi")["actor_numbers"]
    assert path_keys.sheet_key(sheet) == "CHA" and numbers["key_mod"] == 4 and numbers["attack_bonus"] == 2 + 4
    context = table_advance._formula_context(sheet, table_advance.current_scores(sheet))
    assert context["path_key_abilities"] == {QI: "CHA"}
    assert evaluate_formula(_record(QI)["resources"][0]["base_formula"]["root"], context).value == 4 * 4


# ------------------------------------------------------------------ shared synthetic builder
def test_h1_sheet_granting_unarmored_defense_records_the_body_path_and_compiles():
    # tests/h1_support.sheet is the shared synthetic builder (tests/auto8f1_table_support.fixture
    # delegates to it). A Body Refining feature is granted by the Body Refining Path at its own
    # attained level (03_paths_and_multipathing.md, Independent Multi-Path Cultivation point 4;
    # Unarmored Defense is the Body Refining CL 1 feature, 04_body_refining.md:22,53-54), so a
    # sheet given one holds that Path: the builder records its Path row and key as the creator's
    # projector writes them. Without the row the sheet had no Body key, and compiling it crashed
    # in the legacy AC matcher with "missing path_key_abilities.tianxia.path.body_refining".
    from tests.h1_support import sheet as h1_sheet

    # The Body key is the fixture's recorded pick (CON, 04_body_refining.md:7-9) unless the
    # caller names one; an explicit None, or a key Body Refining does not allow, raises.
    with pytest.raises(FoundryError) as missing:
        h1_sheet([UNARMORED], body_key=None)
    assert missing.value.code == "PATH_KEY_ABILITY_MISSING" and "Body Refining" in missing.value.message
    with pytest.raises(FoundryError) as illegal_body:
        h1_sheet([UNARMORED], body_key="INT")
    assert illegal_body.value.code == "PATH_KEY_ABILITY_ILLEGAL"
    # key is the Qi primary Path's pick (Intelligence or Charisma, 05_qi_cultivation.md:7).
    with pytest.raises(FoundryError) as illegal_qi:
        h1_sheet([], key="CON")
    assert illegal_qi.value.code == "PATH_KEY_ABILITY_ILLEGAL"
    sheet = h1_sheet([UNARMORED])
    assert sheet["identity"]["key_ability"] == "INT"
    assert {"path_id": BODY, "display_name": "Body Refining", "key_ability": "CON"} in sheet["identity"]["paths"]
    assert path_keys.recorded_keys(sheet)[BODY] == "CON"
    assert path_keys.sheet_key(sheet, BODY) == "CON"
    bundle = compile_character(sheet, actor_id="actor:h1_unarmored")
    assert path_keys.feature_key(sheet, BODY) == "CON"
