from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core import FoundryError
from character_builder.service import CharacterBuilderService

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "catalog/aspect_talent_authority_v1.json"

TARGET_ASPECTS = {
    "Way of Air", "Way of Athletics", "Way of the Brute", "Way of Earth",
    "Way of the Piercing Needle", "Way of Glass", "Way of Metal", "Way of Sand",
    "Way of the Spear", "Way of the Sword", "Universal Martial", "Way of Water",
    "Way of Weather", "Way of Wrestling",
}
SUSPICIOUS = {
    "Body Refining", "Qi Cultivation", "Spirit Awakening", "Benefit", "Allies", "Enemies",
    "You", "Focus Talents", "Domain Talents", "Base Abilities", "Special Attacks", "LIMITS",
}


def _options(catalog_environment):
    options = CharacterBuilderService(catalog_environment["db"]).options()
    categories = {category["slot_id"]: category for category in options["categories"]}
    aspects = {choice["name"]: choice for choice in categories["aspect_priorities"]["choices"]}
    talents = {choice["choice_id"]: choice for choice in categories["advancement_skeleton"]["choices"]}
    return options, categories, aspects, talents


def test_manifest_is_bound_to_pinned_bible_and_classifies_retained_candidates():
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    assert manifest["bible_pin"].startswith("0e4ddc4a15d7 ")
    for old_key in (
        "authority_archive", "authority_archive_sha256", "catalog_path",
        "catalog_sha256", "compendium_path", "compendium_sha256",
    ):
        assert old_key not in manifest
    records = manifest["records"]
    synthesized = manifest["synthesized_talents"]
    canonical = sum(1 for row in records.values() if row["selectable_talent"])
    summary = manifest["summary"]
    assert summary["source_talent_candidates_examined"] == len(records)
    assert summary["canonical_genuine_selectable_talents"] == canonical
    assert summary["source_projected_selectable_talents"] == len(synthesized)
    assert summary["genuine_selectable_talents"] == canonical + len(synthesized)
    assert records and synthesized
    pin = {}
    for line in (ROOT / "authority/bible/PIN.txt").read_text(encoding="utf-8").splitlines()[1:]:
        digest, relative = line.split("  ", 1)
        pin[relative] = digest
    for row in records.values():
        citation = row["source_citation"]
        assert pin[citation["path"].removeprefix("authority/bible/")] == citation["file_sha256"]
    for row in synthesized:
        assert pin[row["source_path"].removeprefix("authority/bible/")] == row["source_hash"]


def test_record_whose_name_differs_from_heading_only_by_case_or_punctuation_resolves():
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    records = manifest["records"]
    # Case only: the record name is upper-case, the Bible heading is title case.
    shield_cover = records["TAL_SHIELD_COVER"]
    assert shield_cover["display_name"] == "COVER"
    assert shield_cover["source_citation"]["heading"] == "Cover"
    # Punctuation only: curly apostrophe in the record name, straight in the Bible.
    heavens_notice = records["TAL_FATE_HEAVEN_S_NOTICE"]
    assert heavens_notice["display_name"] == "Heaven\u2019s Notice"
    assert heavens_notice["source_citation"]["heading"] == "Heaven's Notice"


def test_spear_and_all_fourteen_reported_aspects_have_honest_source_dispositions(catalog_environment):
    options, _categories, aspects, talents = _options(catalog_environment)
    index = options["aspect_talent_index"]
    assert TARGET_ASPECTS - {"Universal Martial"} <= set(aspects)
    assert "Universal Martial" not in aspects
    assert "Fencing" not in aspects
    for name in sorted(TARGET_ASPECTS - {"Universal Martial"}):
        aspect = aspects[name]
        coverage = index["per_aspect_coverage"][aspect["choice_id"]]
        assert coverage["talent_count"] > 0, name
    assert index["audit"]["owner_hidden_source_authority_gap_ids"] == []

    spear_ids = index["by_aspect"][aspects["Way of the Spear"]["choice_id"]]
    spear_names = {talents[record_id].get("canonical_name") or talents[record_id]["name"] for record_id in spear_ids}
    assert {"Intercepting Thrust", "Spear Guard", "Pinning Strike"} <= spear_names
    assert not {"TAL_SPEAR_KEEP_AWAY", "TAL_SPEAR_SET_CHARGE", "TAL_SPEAR_SWEEP_TRIP"} & set(talents)


def test_non_talent_headings_are_rejected_at_catalog_boundary(catalog_environment):
    options, categories, _aspects, _talents = _options(catalog_environment)
    selectable_names = {
        choice.get("canonical_name") or choice["name"]
        for choice in categories["advancement_skeleton"]["choices"]
    }
    assert not (SUSPICIOUS & selectable_names)
    findings = options["legacy_talent_findings"]
    assert findings["TAL_BERSERKER_ADRENALINE"]["source_role"] == "unresolved_candidate"
    assert findings["TAL_FLOWERS_ALLIES"]["source_role"] == "structural_label"
    assert findings["TAL_ALCHEMY_REALM_ASCENSION_PILL"]["source_role"] == "variant_expression"


def test_every_emitted_talent_id_is_unique_and_exactly_mapped(catalog_environment):
    options, categories, aspects, talents = _options(catalog_environment)
    index = options["aspect_talent_index"]
    choice_ids = [choice["choice_id"] for choice in categories["advancement_skeleton"]["choices"]]
    assert len(choice_ids) == len(set(choice_ids))
    assert index["audit"]["mapped_talent_count"] == len(choice_ids)
    assert index["audit"]["ambiguous_talent_count"] == 0
    assert index["audit"]["unassigned_talent_count"] == 0
    for talent_id, aspect_ids in index["by_talent"].items():
        assert talent_id in talents
        assert len(aspect_ids) == 1
        aspect_id = aspect_ids[0]
        assert aspect_id in {row["choice_id"] for row in aspects.values()}
        assert talent_id in index["by_aspect"][aspect_id]


def test_legacy_misclassified_selection_is_preserved_for_review_and_not_substituted(catalog_environment):
    service = CharacterBuilderService(catalog_environment["db"])
    options = service.options()
    finding = options["legacy_talent_findings"]["TAL_FLOWERS_ALLIES"]
    assert finding["source_role"] == "structural_label"
    with pytest.raises(FoundryError) as exc:
        service._validated_selections({"advancement_skeleton": ["TAL_FLOWERS_ALLIES"]})
    assert exc.value.code == "CHARACTER_SHEET_LEGACY_NON_TALENT_SELECTION"
    assert exc.value.details["choice_ids"] == ["TAL_FLOWERS_ALLIES"]


def test_genuine_existing_id_and_background_talent_surface_remain_compatible(catalog_environment):
    service = CharacterBuilderService(catalog_environment["db"])
    options, categories, _aspects, talents = _options(catalog_environment)
    assert "tianxia.talent.void.hollow_touch_action_60_ft_2_cp_stamina" in talents
    normalized, _ = service._validated_selections({"advancement_skeleton": ["tianxia.talent.void.hollow_touch_action_60_ft_2_cp_stamina"]})
    assert normalized["advancement_skeleton"] == ["tianxia.talent.void.hollow_touch_action_60_ft_2_cp_stamina"]
    background_talents = categories["background_talent_choice"]["choices"]
    assert background_talents
    assert all(choice["content_type"] == "background_talent" for choice in background_talents)
    assert not ({choice["choice_id"] for choice in background_talents} & set(talents))


def test_owner_facing_copy_reports_two_direction_coverage_without_false_all_mapped_claim():
    javascript = (ROOT / "static/app.js").read_text(encoding="utf-8")
    assert "mapped Talents" not in javascript
    assert "verified Aspects" not in javascript
    assert "source-authorized Talent" in javascript
    assert "Canonical catalog authority" in javascript
    assert 'choice.unavailable_reason || "not creator-ready"' in javascript
    assert "No source-authorized Talent is available for this Aspect." in javascript
    assert "Granted automatically; cannot be removed" in javascript
    # f06a667f (REC1-P1CR3 owner cycle) replaced the two old candidate lines:
    # free Talent grants are counted on their own line of the review card,
    # and a chosen-but-not-acquired Aspect reads as a planning preference.
    assert 'free Talent${(previewSheet.free_talents || []).length === 1 ? "" : "s"}' in javascript
    assert 'selected ? "planning preference only" : "not selected"' in javascript
