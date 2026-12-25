"""Real Grow/creation producers must obey the Aspect-effect request contract.

Use only public authority and synthetic characters; no owner data or services.
"""
from copy import deepcopy
import json

import pytest

from combat.forged import mechanic_for
from combat.table_advance import forge_request
from character_creation.constructed_arts.forged_technique import normalize_forged_technique_request
from tests.test_forge_secondary_fit import MECHANICS
from tests.test_grow1_abilities import PID, growth_service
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
    offered = _offered(service)
    design = _picked(DISEASE)
    service.forge(PID, design, save=True)
    cold = growth_service(tmp_path)
    sheet = cold.combat._factory_owner_sheet(PID)
    [technique] = sheet["forged_techniques"]
    known = {row["talent_id"]: row for row in technique["construction"]["request"]["known_talents"]}
    assert {DISEASE} < offered <= known.keys()  # an art that brings a technique nothing a player can be told about is not offered
    for row in known.values():
        _assert_binding(row)
    # Full source blocks, including Yang (6330) and Wax (4291), survive storage.
    for effect_id, row in known.items():
        assert row["published_text"] == PRINTED.get(effect_id, "").strip()
    assert mechanic_for(technique, MECHANICS)


@pytest.mark.parametrize("aspect,effect_id", VARIANTS)
@pytest.mark.parametrize("slot", ["primary", "secondary"])
def test_table_selected_variant_keeps_exact_identity_through_save_reload_and_compile(tmp_path, aspect, effect_id, slot):
    service = _service(tmp_path, [DISEASE_ASPECT, aspect])
    offered = _offered(service)
    assert effect_id in offered
    design = _picked(effect_id, DISEASE) if slot == "primary" else _picked(DISEASE, effect_id)
    service.forge(PID, design, save=True)
    [technique] = growth_service(tmp_path).combat._factory_owner_sheet(PID)["forged_techniques"]
    selected = technique["primary_aspect_effect"] if slot == "primary" else technique["secondary_aspect_effects"][0]
    assert selected["talent_id"] == effect_id
    assert selected["source"]["source_hash"] == MECHANICS[effect_id]["source"]["text_sha256"]
    assert mechanic_for(technique, MECHANICS)


def test_every_offered_yin_yang_variant_is_accepted_in_both_concept_slots(tmp_path):
    service = _service(tmp_path, [DISEASE_ASPECT, *[aspect for aspect, _ in VARIANTS]])
    sheet = service.combat._factory_owner_sheet(PID)
    request = forge_request(sheet, _design(DISEASE, None), [], project_id=PID)
    normalized = normalize_forged_technique_request(request)
    variants = [row for row in normalized["known_talents"] if "#" in row["talent_id"]]
    assert len(variants) >= 13
    for row in variants:
        _assert_binding(row)
        for slot in ("primary", "secondary"):
            selected = deepcopy(request)
            selected["concept"] = (_design(row["talent_id"], DISEASE) if slot == "primary"
                                   else _design(DISEASE, row["talent_id"]))
            assert normalize_forged_technique_request(selected)["concept"] == {
                **selected["concept"], "intent": None, "augment_ids": [], "drawback_ids": []}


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


def _picked(primary, *second):
    """The same as the page's own record."""
    return {"name": "Fever Dose", "idea": "", "job": "finish", "picture": "", "form": "strike", "primary": primary, "secondaries": list(second), "augments": [], "drawbacks": [], "choices": {}}


def _offered(service):
    """The arts the builder shows to make a technique of."""
    [group] = [group for group in service.forge(PID, _picked(DISEASE))["groups"] if group["key"] == "primary"]
    return {row["id"] for row in group["rows"]}
