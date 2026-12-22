"""Owner-visible grant rows, causal choices, and read-only sheet QA."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from character_sheet.build_provenance import component_purpose, present_build_provenance
from character_sheet.current_rules import overlay_owner_current_rules
from combat.tabletop import sheet_library
from factory_authoring.record_display import OLDER_VERSION_LINE
from tools.sheet_qa import library_entries


def fixture_sheet():
    rules = json.loads((Path(__file__).resolve().parents[1] / "authority/typed_mechanics/rules_text.json").read_text())
    rid = "EQUIPMENT_BASE_ARMAMENTS_TRAINING"
    components = [{"component_id": rid, "display_name": "Armaments Training", "player_rules_text": rules[rid]}]
    return {"identity": {"display_name": "Armor student"},
        "aspects_and_talents": {"automatic_aspect_components": components,
            "learned_talent_record_ids": ["chosen-talent"]},
        "selected_record_sections": {
            "aspects": [{"record_id": "aspect", "display_name": "Equipment"}],
            "aspect_automatic_components": [{"record_id": c["component_id"], "display_name": c["display_name"],
                "full_description": c["player_rules_text"],
                "parent_aspect_id": "aspect"} for c in components],
            "talents": [{"record_id": "chosen-talent", "display_name": "Reinforced Robes", "full_description": "Your robes protect you.", "parent_aspect_id": "aspect"}]}}


def test_owner_sheet_library_excludes_grant_keeps_concrete_choice_and_fitting_rule():
    sheet = fixture_sheet(); sealed = deepcopy(sheet)
    library = sheet_library(sheet, [], set())
    entries = {r.get("id"): r for _, r in library_entries(library)}
    assert "chosen-talent" in entries
    training = entries["EQUIPMENT_BASE_ARMAMENTS_TRAINING"]
    assert training["status"] == "gm" and training["kind"] == "Base ability"
    assert "Fitted Armor" in training["text"] and "Mortal Way of Armaments talent" in training["text"]
    assert sheet == sealed


def test_overlay_gives_todays_text_by_record_id_and_is_idempotent():
    """A saved character reads today's rules; a record the game no longer has keeps its name and says so."""
    sheet = fixture_sheet()
    rows = sheet["selected_record_sections"]
    rows["aspects"].append({"record_id": "tianxia.aspect.air", "display_name": "Way of Air", "full_description": "Way of Air"})
    rows["background_origin"] = [
        {"record_id": "tianxia.background.abandoned_orphan", "display_name": "Abandoned Orphan", "full_description": "old"},
        {"record_id": "tianxia.origin_insight.street_hardened", "display_name": "Street-Hardened", "full_description": "old"}]
    sealed = deepcopy(sheet)
    display = overlay_owner_current_rules(sheet)
    shown = {row["record_id"]: row for kind in display["selected_record_sections"].values() for row in kind}
    assert "Fitted Armor" in shown["EQUIPMENT_BASE_ARMAMENTS_TRAINING"]["full_description"]
    assert "Dao Profile" in shown["tianxia.aspect.air"]["full_description"]
    assert shown["tianxia.aspect.air"]["one_line_description"][:1] not in ("", "#", "|")
    assert "Sleight of Hand" in shown["tianxia.background.abandoned_orphan"]["full_description"]
    assert "Initiative" in shown["tianxia.origin_insight.street_hardened"]["full_description"]
    assert shown["chosen-talent"]["display_name"] == "Reinforced Robes"
    assert shown["chosen-talent"]["full_description"] == OLDER_VERSION_LINE
    assert sheet == sealed and overlay_owner_current_rules(display) == display
    assert present_build_provenance(json.loads(json.dumps(display))) == display


def test_table_sheet_opens_a_character_with_an_art_saved_under_older_names(tmp_path, monkeypatch):
    """Characters made before the Aspect rename have such a Forged Technique; their sheet answered with an error."""
    import zipfile

    from character_creation.constructed_arts.records import FORGED_TECHNIQUE_PACK_ID
    from combat.gate5_service import CombatService
    from combat.tabletop_service import TabletopService
    from contracts.canonical import canonical_record_hash
    from portable_character.service import PROJECT_MEMBER
    from tests.ac_sheet_support import ROOT, AXE, _kit, _sheet

    technique = {"schema": "TianxiaFoundry.ForgedTechnique.v1", "name": "Old Needle", "action_type": "action",
                 "primary_sphere_effect": {"talent_id": "TAL_GONE"}}
    record = {"record_id": "tianxia.constructed.forged_technique.old",
              "content_binding": {"pack_id": FORGED_TECHNIQUE_PACK_ID},
              "compatibility": {"factory": {"constructed_art": {"kind": "forged_technique", "technique": technique}}}}
    record["record_hash"] = canonical_record_hash(record)
    sheet = _sheet(_kit(AXE), strength=16, dex=12)
    sheet.setdefault("selected_record_sections", {})["talents"] = []
    sheet["forged_techniques"] = [{**technique, "record_id": record["record_id"], "record_hash": record["record_hash"]}]
    project = tmp_path / "project.zip"
    with zipfile.ZipFile(project, "w") as archive:
        archive.writestr("locked-records.json", json.dumps([record]))
    package = tmp_path / "current.zip"
    with zipfile.ZipFile(package, "w") as archive:
        archive.write(project, PROJECT_MEMBER)
    combat = CombatService(ROOT, tmp_path)
    monkeypatch.setattr(combat, "_factory_owner_sheet", lambda _pid: deepcopy(sheet))
    monkeypatch.setattr(combat, "require_factory_character", lambda _pid: package)
    result = TabletopService(combat, tmp_path).sheet("0badc0de-0000-4000-8000-000000000190")
    rows = {r.get("name"): r for _, r in library_entries(result["library"])}
    assert rows["Old Needle"]["text"] == OLDER_VERSION_LINE


@pytest.mark.parametrize("text,expected", [
    ("When you first gain the Example aspect, choose one Example talent and gain it for free.", "build"),
    ("When you learn Example, gain proficiency in one skill.", "build"),
    ("When you learn Example, gain Balanced Defense. While wielding two weapons, gain +1 AC.", "ability"),
    ("Action Type: Action\nChoose one creature. Gain one charge on a hit.", "ability"),
    ("Action Type: Bonus Action\nChoose one talent you know and apply it.", "ability"),
    ("While wearing armor, you gain resistance.", "ability"),
    ("When you learn this aspect, you learn this Meld automatically. Grant the target Darkvision. Augment - 2 CP: Increase its range.", "ability"),
    ("When you learn this aspect, you gain Bloodsense. You sense exposed blood within 60 feet.", "ability"),
    ("When you learn Sword, gain proficiency. If already proficient, gain +2 to attack rolls.", "ability"),
    ("Action Type: Passive\nTarget: Self\nWhen you gain this aspect, choose one talent and gain it for free.", "build"),
])
def test_generic_classifier_never_hides_runtime_or_mixed_rules(text, expected):
    assert component_purpose({"full_description": text}) == expected


def test_generic_player_text_removes_build_identity_and_keeps_real_rules():
    from combat.display_text import clean
    text = "Record identity:\n  art id: tianxia.constructed.immortal_art.example\n  record source hash: abcdef\n\nAction Type: Action\nCanonical Action Type: Action\nFactory Combat Bucket: action\nSplit Candidate Buckets: action\nRange: 60 feet\nCost: 2 CP\nDeal 1d6 Fire damage."
    out = clean(text)
    assert "Record identity" not in out and "record source hash" not in out
    assert "tianxia.constructed" not in out and "Factory Combat Bucket" not in out
    assert "Split Candidate Buckets" not in out and "Canonical Action Type" not in out
    assert "60 feet" in out and "1d6 Fire damage" in out and "2 CP" in out
    named = clean("Source rule: tianxia.path.qi_cultivation.feature.qi_armor. Cost: 2 CP.")
    assert "tianxia." not in named and "Qi Armor" in named and "2 CP" in named


def test_actual_card_renderer_formats_rules_and_cleans_metadata_without_browser():
    import subprocess
    script = Path(__file__).resolve().parents[1] / "tools/sheet_qa_render.mjs"
    source = {"groups": [{"key": "test", "entries": [{"id": "x", "name": "Training", "status": "info",
        "text": "### Training\nFactory Routing: internal\nCost: None\nGain **proficiency**."}]}]}
    result = subprocess.run(["node", str(script)], input=json.dumps(source), text=True, capture_output=True, check=True)
    row = json.loads(result.stdout)["groups"][0]["entries"][0]
    assert "Factory Routing" not in row["text"] and "**" not in row["text"] and "###" not in row["text"]
    assert row["summary"] == "Gain proficiency."
