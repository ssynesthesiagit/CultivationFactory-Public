"""Real Grow/creation producers must obey the Aspect-effect request contract.

Use only public authority and synthetic characters; no owner data or services.
"""
from copy import deepcopy
import json

import pytest

from app.core import FoundryError
from combat.forged import mechanic_for
from combat.table_advance import forge_request
from character_creation.constructed_arts.forged_technique import normalize_forged_technique_request
from character_creation.constructed_arts.records import build_forged_technique_record, validate_forged_technique_record
from tests.test_forge_secondary_fit import MECHANICS
from tests.test_grow1_abilities import PID, ROOT, growth_service
from types import SimpleNamespace
from character_creation.service import CharacterCreationExecutionService
from tests.test_grow1_abilities import installed_sheet
from tests.test_grow1_respec_review import seal

DISEASE_ASPECT = "tianxia.aspect.disease"
VARIANTS = [
    ("tianxia.aspect.yin", "YIN_BASE_WITHDRAWING_THREAD#withdrawing_thread"),
    ("tianxia.aspect.yang", "YANG_BASE_RISING_THREAD#rising_thread"),
]
from combat.status_text import printed_rules as _printed_rules

PRINTED = _printed_rules()


def _assert_binding(row):
    binding = MECHANICS[row["talent_id"]]["source"]
    assert row["source"]["source_hash"] == binding["text_sha256"]
    assert row["source"]["path"] == binding["path"]
    assert row["record_hash"] == binding["text_sha256"]


@pytest.mark.parametrize("aspect", ["yin", "yang", "wax"])
def test_table_unrelated_design_checks_saves_and_reloads_with_all_known_sources(tmp_path, aspect):
    service = _service(tmp_path, [DISEASE_ASPECT, "tianxia.aspect." + aspect])
    offered = {row["id"] for row in service.advancement(PID)["forge"]["sources"]}
    design = _design(DISEASE, None)
    checked = service.forge(PID, design)
    saved = service.forge(PID, design, save=True)
    assert saved["technique"] == checked["technique"]
    cold = growth_service(tmp_path)
    sheet = cold.combat._factory_owner_sheet(PID)
    [technique] = sheet["forged_techniques"]
    assert technique == saved["technique"]
    known = {row["talent_id"]: row for row in technique["construction"]["request"]["known_talents"]}
    assert offered == known.keys()  # no silent dropping/renaming of difficult rows
    for row in known.values():
        _assert_binding(row)
    # Full source blocks, including Yang (6330) and Wax (4291), survive storage.
    for effect_id, row in known.items():
        assert row["published_text"] == PRINTED.get(effect_id, "").strip()
    assert mechanic_for(technique, MECHANICS)


@pytest.mark.parametrize("aspect", ["yin", "yang", "wax"])
def test_creation_unrelated_design_retains_known_sources_and_long_printed_text(tmp_path, aspect):
    # Version 3 keeps this explicit design unrelated: version 2 fills empty
    # selections with random secondaries/Augments, which may not fit Disease.
    concept = {**_design(DISEASE, None), "generator_version": 3}
    [(technique, record)] = _creation(
        [DISEASE_ASPECT, "tianxia.aspect." + aspect], concept, tmp_path)
    assert technique["secondary_aspect_effects"] == []
    assert technique["augments"] == []
    assert record["record_id"]
    known = technique["construction"]["request"]["known_talents"]
    assert any(row["aspect_id"] == "tianxia.aspect." + aspect for row in known)
    for row in known:
        _assert_binding(row)
        assert row["published_text"] == PRINTED.get(row["talent_id"], "").strip()
    if aspect in {"yang", "wax"}:
        [long_row] = [row for row in known if row["talent_id"] == "TAL_" + aspect.upper() + "_BASE_ASPECT_ABILITIES"]
        assert len(long_row["published_text"]) > 4000
    assert validate_forged_technique_record(build_forged_technique_record(technique), root_dir=ROOT) == technique


@pytest.mark.parametrize("aspect,effect_id", VARIANTS)
@pytest.mark.parametrize("slot", ["primary", "secondary"])
def test_table_selected_variant_keeps_exact_identity_through_save_reload_and_compile(tmp_path, aspect, effect_id, slot):
    service = _service(tmp_path, [DISEASE_ASPECT, aspect])
    offered = {row["id"] for row in service.advancement(PID)["forge"]["sources"]}
    assert effect_id in offered
    design = _design(effect_id, DISEASE) if slot == "primary" else _design(DISEASE, effect_id)
    checked = service.forge(PID, design)
    saved = service.forge(PID, design, save=True)
    assert checked["technique"] == saved["technique"]
    [technique] = growth_service(tmp_path).combat._factory_owner_sheet(PID)["forged_techniques"]
    selected = technique["primary_aspect_effect"] if slot == "primary" else technique["secondary_aspect_effects"][0]
    assert selected["talent_id"] == effect_id
    assert selected["source"]["source_hash"] == MECHANICS[effect_id]["source"]["text_sha256"]
    assert mechanic_for(technique, MECHANICS)


@pytest.mark.parametrize("aspect,effect_id", VARIANTS)
@pytest.mark.parametrize("slot", ["primary", "secondary"])
def test_creation_selected_variant_compiles_with_original_binding(tmp_path, aspect, effect_id, slot):
    design = _design(effect_id, DISEASE) if slot == "primary" else _design(DISEASE, effect_id)
    [(technique, _)] = _creation([DISEASE_ASPECT, aspect], design, tmp_path)
    selected = technique["primary_aspect_effect"] if slot == "primary" else technique["secondary_aspect_effects"][0]
    assert selected["talent_id"] == effect_id
    assert selected["source"]["source_hash"] == MECHANICS[effect_id]["source"]["text_sha256"]
    assert validate_forged_technique_record(build_forged_technique_record(technique), root_dir=ROOT) == technique
    assert mechanic_for(technique, MECHANICS)


def test_every_offered_yin_yang_variant_is_accepted_in_both_concept_slots(tmp_path):
    service = _service(tmp_path, [DISEASE_ASPECT, *[aspect for aspect, _ in VARIANTS]])
    sheet = service.combat._factory_owner_sheet(PID)
    request = forge_request(sheet, _design(DISEASE, None), [], project_id=PID)
    normalized = normalize_forged_technique_request(request)
    offered = {row["id"] for row in service.advancement(PID)["forge"]["sources"]}
    variants = [row for row in normalized["known_talents"] if "#" in row["talent_id"]]
    assert len(variants) >= 15
    for row in variants:
        _assert_binding(row)
        assert row["talent_id"] in offered
        for slot in ("primary", "secondary"):
            selected = deepcopy(request)
            selected["concept"] = (_design(row["talent_id"], DISEASE) if slot == "primary"
                                   else _design(DISEASE, row["talent_id"]))
            assert normalize_forged_technique_request(selected)["concept"] == {
                **selected["concept"], "intent": None, "augment_ids": [], "drawback_ids": []}


def test_effect_contract_does_not_relax_other_ids_or_free_text_limits(tmp_path):
    service = _service(tmp_path, [DISEASE_ASPECT])
    request = forge_request(service.combat._factory_owner_sheet(PID), _design(DISEASE, None), [], project_id=PID)
    for mutation in ("path", "form", "intent", "malformed_variant", "oversized_source", "control_character"):
        invalid = deepcopy(request)
        if mutation == "path":
            invalid["path_id"] += "#variant"
        elif mutation == "form":
            invalid["concept"]["base_form"] += "#variant"
        elif mutation == "intent":
            invalid["concept"]["intent"] = "x" * 4001
        elif mutation == "malformed_variant":
            invalid["known_talents"][0]["talent_id"] += "#bad#variant"
        elif mutation == "oversized_source":
            invalid["known_talents"][0]["published_text"] = "x" * 16_001
        else:
            invalid["known_talents"][0]["published_text"] = "source\x00text"
        with pytest.raises(FoundryError) as rejected:
            normalize_forged_technique_request(invalid)
        assert rejected.value.code == "FORGED_TECHNIQUE_REQUEST_INVALID"


DISEASE = "DISEASE_BASE_SOW_THE_FEVER_SEED"


POISON = "POISON_BASE_DELIVER_THE_DOSE"


ASPECTS = ["tianxia.aspect.disease", "tianxia.aspect.poison"]


def _service(root, aspects=ASPECTS):
    sheet = installed_sheet()
    sheet["identity"].update(cultivation_level=6, proficiency_bonus=3)
    sheet["aspects_and_talents"] = {"aspect_record_ids": list(aspects)}
    seal(root, sheet)
    service = growth_service(root)
    service._aspects_cache = dict(zip(ASPECTS, ["Disease", "Poison"]))
    return service


def _design(primary=DISEASE, secondary=POISON):
    return {"name": "Fever Dose", "base_form": "strike", "primary_talent_id": primary,
            "secondary_talent_ids": [secondary] if secondary else []}


def _creation(aspects, concept, tmp_path):
    service = object.__new__(CharacterCreationExecutionService)
    service.db = SimpleNamespace(settings=SimpleNamespace(root_dir=ROOT, vendor_dir=tmp_path))
    path = "tianxia.path.qi_cultivation"
    records = {path: {"content_type": "path"}}
    records.update({sid: {"content_type": "aspect", "display_name": sid.split(".")[-1].title()} for sid in aspects})
    rows = [{"kind": "path_acquisition", "record_id": path, "parameters": {"key_ability": "INT"}}]
    rows += [{"kind": "background_aspect_acquisition", "record_id": sid} for sid in aspects]
    return service._forged_technique_constructions(
        {"project_id": "synthetic-forger"}, {}, {"acquisition_intent": {"forged_technique_concepts": [concept]}},
        rows, records, 6, intent_hash="a" * 64)


def test_exhausted_forging_attempts_leave_technique_unknown_not_block_creation():
    # Published outcome of a failed Forging check: the technique cannot
    # become known. The server-owned creator history must drop it, not
    # abort the whole character (the MAINREDMUSE380 acceptance failure).
    # DC 40 is unreachable (best die 20 + PB 6 + modifier 5 = 31), so every
    # bounded attempt fails for any seed; DC 10 always succeeds at once
    # (worst die 1 + 6 + 5 = 12).
    def technique(dc):
        return {"cl_created": 20, "pb_at_creation": 6, "technique_forging_dc": dc,
                "research_days": 3, "material_cost_gp": 0, "key_ability": "STR",
                "powering_path_id": "tianxia.path.body_refining",
                "construction": {"seed": "synthetic"}}

    def record(name):
        return {"record_id": f"tianxia.constructed.forged_technique.{name}", "record_hash": "a" * 64}

    run = {"project_id": "synthetic-forger",
           "request": {"server_owned_authority": {"manual_collection": {
               "authority_version": "server_owned_pre_provider.v2", "nonce": "n" * 40}}}}
    service = object.__new__(CharacterCreationExecutionService)
    kept = service._stabilized_forged_technique_constructions(
        run,
        [(technique(40), record("impossible")), (technique(10), record("easy"))],
        intent_hash="b" * 64,
        target_cl=20,
        ability_scores={"STR": 20},
        require_ability_modifier=True,
    )
    assert [
        (kept_record["record_id"], proof["dc"]) for _technique, kept_record, proof in kept
    ] == [("tianxia.constructed.forged_technique.easy", 10)]
    assert len(kept[0][2]["attempts"]) == 1
