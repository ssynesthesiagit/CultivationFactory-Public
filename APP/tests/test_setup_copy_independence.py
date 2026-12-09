"""Fight setup copies only what it changes (SETUPA1 review findings 3, 4 and 5).

Each check calls a surviving engine function directly. The owner sheet is the synthetic
test_zones character. Nothing here loads the moved add-ons or the removed hook framework.

(a) The skill-bonus seam hands its provider the caller's own owner sheet, and the provider cannot
    write to it. Only the containers the seam writes are copied.
(b) The surviving compile_action providers never write the parameters they share with the rest of
    the action catalog, and give the same action whether the input is shared or copied.
(c) source_acquisition.load_into merges a stored admission receipt without duplicating it, and
    changes neither the caller's sheet nor the receipt file on disk.
"""
from __future__ import annotations

import copy

import pytest

from combat import factory_compiler, table_advance
from combat.ext import damage_labels, escape_checks, general_flight_skills, item_cultivation, option_payments
from combat.gate2_runtime_models import ActionDefinition
from combat.gate5_service import FACTORY_ACTOR_PREFIX
from combat.source_acquisition import FIELD, SourceAcquisitionStore
from tests.setup_copy_support import SHEET, InputChanged, _read_only
OWNED = "synthetic:owned-feature"
PROJECT = "0adc0de0-0000-4000-8000-000000000014"
A = FACTORY_ACTOR_PREFIX + PROJECT
PALM = "tianxia.tradition.spirit.last_inch_palm.feature.palm_across_emptiness"
ACCESS = {"kind": "restricted_spirit_tradition", "basis": "contact_boundary_teacher",
          "record_id": "synthetic:contact-teacher"}


def test_compiled_skill_seam_hands_the_live_sheet_and_copies_only_what_it_writes(monkeypatch):
    """Finding 3: the seam passes the caller's own owner_sheet to the provider, with no copy."""
    sheet = {"identity": {"display_name": "Test Cultivator"},
             "spheres_and_talents": {"learned_talent_record_ids": [OWNED]},
             "ability_scores_and_statistics": {
                 "abilities": [{"ability": "WIS", "modifier": 1, "score": 12}],
                 "skills": [{"skill": "Insight", "bonus": 5, "proficiency": "proficient", "proficiency_multiplier": 1}]}}
    wrapped = _read_only(sheet)
    seen, refused = {}, []

    def provider(info):
        seen["owner_sheet"] = info["owner_sheet"]
        try:
            info["owner_sheet"]["identity"]["display_name"] = "Changed"
        except InputChanged:
            refused.append("identity")
        return {"skills": [{"skill": "Insight", "bonus": 9, "proficiency": "expertise", "proficiency_multiplier": 2}],
                "handled_features": [OWNED], "notes": ["Insight is Expertise."]}

    monkeypatch.setattr(general_flight_skills, "compile_expertise", provider)
    notes = []
    projected, handled = factory_compiler.compiled_skill_sheet(wrapped, [OWNED], {}, {"WIS": 1}, 2, notes)
    assert seen["owner_sheet"] is wrapped and refused == ["identity"]
    assert wrapped["identity"]["display_name"] == "Test Cultivator"
    # Only the containers the seam writes are copied; everything else stays shared.
    assert projected is not wrapped
    assert projected["identity"] is wrapped["identity"]
    assert projected["ability_scores_and_statistics"] is not wrapped["ability_scores_and_statistics"]
    assert projected["ability_scores_and_statistics"]["skills"] == [
        {"skill": "Insight", "bonus": 9, "proficiency": "expertise", "proficiency_multiplier": 2}]
    assert handled == [OWNED] and notes == ["Insight is Expertise."]
    assert wrapped["ability_scores_and_statistics"]["skills"][0]["bonus"] == 5

    # No reply keeps the historical result and object identity.
    monkeypatch.setattr(general_flight_skills, "compile_expertise", lambda info: None)
    quiet, none_handled = factory_compiler.compiled_skill_sheet(wrapped, [OWNED], {}, {"WIS": 1}, 2, [])
    assert quiet is wrapped and none_handled == []

    # The reply contract the live sheet is exposed to is still enforced.
    monkeypatch.setattr(general_flight_skills, "compile_expertise",
                        lambda info: {"handled_features": ["not.owned"]})
    with pytest.raises(ValueError, match="owned feature"):
        factory_compiler.compiled_skill_sheet(wrapped, [OWNED], {}, {"WIS": 1}, 2, [])


def test_a_whole_character_compiles_the_same_from_a_shared_or_a_copied_sheet():
    """Finding 3: the real compile reads the shared sheet and writes nothing back into it."""
    before = copy.deepcopy(SHEET)
    shared = factory_compiler.compile_character(_read_only(SHEET), actor_id=A)
    copied = factory_compiler.compile_character(copy.deepcopy(SHEET), actor_id=A)
    assert shared["bundle_sha256"] == copied["bundle_sha256"]
    # The sheet has a real skill row: both maps are present and non-empty, so comparing them means something.
    assert shared["skills"] and shared["skill_proficiency"]
    assert copied["skills"] and copied["skill_proficiency"]
    assert shared["skills"] == copied["skills"]
    assert shared["skill_proficiency"] == copied["skill_proficiency"]
    assert shared["diagnostics"] == copied["diagnostics"]
    assert SHEET == before


def test_surviving_compile_action_providers_never_write_the_rows_they_share():
    """Findings 4 and 5: option_payments keeps unchanged effect rows, and escape_checks writes one new
    key. Each provider is run over every action of a real compiled character with the parameters
    wrapped read-only. A write into a shared row raises; the shared and copied results must agree."""
    bundle = factory_compiler.compile_character(_read_only(SHEET), actor_id=A)
    actions = [ActionDefinition.model_validate(row) for row in bundle["action_catalog"]]
    assert len(actions) > 20  # a real menu, not an empty fixture
    info = {"owner_sheet": SHEET, "mods": {"STR": 1, "DEX": 2}}
    providers = (damage_labels.label_riders, option_payments.option_payment, escape_checks.seal_escape_choices)
    for action in actions:
        for provider in providers:
            shared = action.model_copy(update={"parameters": _read_only(copy.deepcopy(action.parameters))})
            result = provider(shared, info)
            twin = provider(copy.deepcopy(action), info)
            assert (None if result is None else result.model_dump()) == \
                   (None if twin is None else twin.model_dump())
            assert shared.parameters == action.parameters


def test_item_and_table_helpers_return_new_containers_and_keep_shared_rows():
    """Findings 3 and 4: the surviving sites return copies of what they change and share the rest."""
    bundle = _read_only({"carrying": {"items": [{"key": "treasure_weapon", "name": "Jade Sword"}, {"key": "dao"}]},
                         "action_catalog": [{"action_id": "a"}]})
    sealed = item_cultivation.seal_properties(bundle, {"owner_items": [], "kit": {"resolved_treasure_weapon": {
        "refinement_bonus": 1}}})
    assert sealed["carrying"]["items"][1] is bundle["carrying"]["items"][1]
    assert sealed["action_catalog"] is bundle["action_catalog"]
    sheet = _read_only({"identity": {"cultivation_level": 3},
                        "spheres_and_talents": {"learned_talent_record_ids": ["t.a"]},
                        "training_sources": [{"contents": {
                            "manual_collection": {"content_record_bindings": [
                                {"record_id": "t.a"}, {"record_id": "t.b"}]},
                            "recorded_art_details": [{"minimum_cl": 1}, {"minimum_cl": 2}]}}]})
    known = table_advance.memorized(sheet)
    assert known["memorized_from_manuals"] == ["t.b"]
    assert known["training_sources"] is sheet["training_sources"]
    # The same answer from a private copy: sharing changes nothing the player sees.
    assert table_advance.memorized(copy.deepcopy(sheet)) == known


def test_load_into_merges_a_stored_receipt_once_and_changes_no_input(tmp_path):
    """Finding 4: the receipt branch of load_into, which the other setup tests never reach.

    A receipt stored for the creature is merged into the sheet once. The caller's admission list is
    read, never appended to, and the stored receipt file on disk is not rewritten."""
    store = SourceAcquisitionStore(tmp_path)
    granted = store.acquire({"identity": {"cultivation_level": 10}}, PALM, actor_id=A,
                            occurrence_id="synthetic:training", access_record=ACCESS)
    receipt = granted[FIELD][0]
    stored = store._path(A).read_bytes()

    again = _read_only({"identity": {"cultivation_level": 10}, FIELD: [copy.deepcopy(receipt)]})
    assert store.load_into(again, actor_id=A)[FIELD] == [receipt]  # already carried: not appended twice
    assert list(again[FIELD]) == [receipt]

    empty = _read_only({"identity": {"cultivation_level": 10}, FIELD: []})
    assert store.load_into(empty, actor_id=A)[FIELD] == [receipt]  # stored receipt arrives once
    assert list(empty[FIELD]) == []
    assert store._path(A).read_bytes() == stored
