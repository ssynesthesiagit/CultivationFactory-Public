"""Owner-visible grant rows, causal choices, and read-only sheet QA."""
from copy import deepcopy
import json
import os
from pathlib import Path

import pytest

from character_sheet.build_provenance import component_purpose, present_build_provenance
from character_sheet.current_rules import overlay_owner_current_rules
from combat.tabletop import sheet_library
from factory_authoring.record_display import OLDER_VERSION_LINE
from tools.sheet_qa import audit_character, browser_capture, library_entries, main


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


def test_table_service_sheet_retains_fight_compilation_and_reload(tmp_path, monkeypatch):
    from combat.factory_compiler import compile_character
    from combat.gate5_service import CombatService
    from combat.tabletop_service import TabletopService
    from tests.ac_sheet_support import ROOT, AXE, HEAVY, SHIELD, _kit, _sheet
    sheet = _sheet(_kit(AXE, HEAVY, SHIELD), strength=16, dex=12)
    grant = fixture_sheet()
    sheet.setdefault("selected_record_sections", {})["aspect_automatic_components"] = grant["selected_record_sections"]["aspect_automatic_components"]
    sheet.setdefault("aspects_and_talents", {})["automatic_aspect_components"] = grant["aspects_and_talents"]["automatic_aspect_components"]
    sheet["aspects_and_talents"]["automatic_aspect_component_record_ids"] = [r["component_id"] for r in grant["aspects_and_talents"]["automatic_aspect_components"]]
    sheet["aspects_and_talents"]["aspect_record_ids"] = ["tianxia.aspect.equipment"]
    sealed = deepcopy(sheet)
    before = compile_character(sheet, actor_id="sheetqa:regression")
    display = present_build_provenance(sheet)
    assert compile_character(display, actor_id="sheetqa:regression") == before
    path = tmp_path / "sheet.json"; path.write_text(json.dumps(sheet))
    combat = CombatService(ROOT, tmp_path)
    monkeypatch.setattr(combat, "_factory_owner_sheet", lambda _pid: json.loads(path.read_text()))
    table = TabletopService(combat, tmp_path)
    project_id = "0badc0de-0000-4000-8000-000000000189"
    result = table.sheet(project_id)
    rows = {r.get("id"): r for _, r in library_entries(result["library"])}
    assert rows["EQUIPMENT_BASE_ARMAMENTS_TRAINING"]["status"] == "gm"
    assert rows["EQUIPMENT_BASE_ARMAMENTS_TRAINING"]["kind"] == "Base ability"
    assert path.read_text() == json.dumps(sealed)
    assert TabletopService(combat, tmp_path).sheet(project_id)["library"] == result["library"]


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


def ledger():
    return {"aspects": [{"aspect_id": "aspect", "name": "Equipment", "gained_at_cl": 1}],
        "talents": [{"talent_id": "chosen-talent", "aspect": "Equipment", "gained_at_cl": 1, "acquisition_type": "new_aspect_bonus"}]}


def test_qa_requires_actual_owned_recorded_grant_not_any_same_aspect_talent():
    sheet = fixture_sheet(); library = sheet_library(sheet, [], set())
    assert not audit_character(sheet, ledger(), library)
    sheet["aspects_and_talents"]["learned_talent_record_ids"] = ["some-other-talent"]
    findings = audit_character(sheet, ledger(), library)
    assert [f["code"] for f in findings] == ["granted_talent_missing"]
    assert findings[0]["record_id"] == "chosen-talent"
    assert "proposal" in findings[0]
    missing = ledger(); missing["talents"] = []
    assert audit_character(sheet, missing, library)[0]["code"] == "unresolved_free_talent"
    wrong_route = ledger(); wrong_route["talents"][0]["acquisition_type"] = "background_talent"
    assert audit_character(sheet, wrong_route, library)[0]["code"] == "unresolved_free_talent"
    wrong_route["aspects"][0]["acquisition_type"] = "background_aspect"
    sheet["aspects_and_talents"]["learned_talent_record_ids"] = ["chosen-talent"]
    assert not audit_character(sheet, wrong_route, library)


def test_qa_detects_original_screenshot_and_player_text_errors():
    sheet = fixture_sheet()
    stale = {"aspects_and_talents": {"automatic_aspect_components": [
        {"component_id": "legacy-free-talent", "display_name": "One free Equipment talent",
         "player_rules_text": "When you learn this aspect, choose one talent and gain it for free."},
        {"component_id": "legacy-fitted-armor", "display_name": "Fitted Armor designation",
         "player_rules_text": "Spend 10 minutes or a Long Rest fitting one suit of armor at a time."}]}}
    legacy = {"groups": [{"key": "aspects", "entries": [
        {"id": c["component_id"], "name": c["display_name"], "text": c["player_rules_text"], "status": "gm"}
        for c in stale["aspects_and_talents"]["automatic_aspect_components"]]}]}
    codes = [r["code"] for r in audit_character(stale, ledger(), legacy)]
    assert "build_instruction_as_ability" in codes
    assert codes.count("misleading_not_automated_badge") == 2
    library = {"groups": [{"key": "test", "entries": [
        {"id": "a", "name": "**Factory Routing: TAL_EXAMPLE**", "text": "Same rules. " * 20},
        {"id": "b", "name": "Other", "text": "Same rules. " * 20}]}]}
    codes = {r["code"] for r in audit_character({}, {}, library)}
    assert {"raw_id_or_authoring_text", "raw_markdown", "duplicate_rules_text"} <= codes


def test_extra_grants_are_review_proposals_without_inventing_missing_choices():
    from tools.sheet_qa import additional_grant_findings
    sheet = {"aspects_and_talents": {"automatic_aspect_components": [{"component_id": "example",
        "player_rules_text": "When you learn this aspect, gain proficiency in one skill. You also gain a basic kit."}]}}
    [finding] = additional_grant_findings(sheet)
    assert finding["code"] == "additional_build_grant_review"
    assert "pre-acquisition" in finding["proposal"]
    assert sheet["aspects_and_talents"]["automatic_aspect_components"][0]["component_id"] == "example"


def test_cli_produces_per_character_reports_without_touching_inputs(tmp_path, monkeypatch):
    source = tmp_path / "inputs" / "character"; source.mkdir(parents=True)
    for name, value in [("Tianxia_Owner_Character_Sheet_v1.json", fixture_sheet()), ("Character_Master_Ledger.json", ledger())]:
        (source / name).write_text(json.dumps(value))
    before = {p.name: p.read_bytes() for p in source.iterdir()}
    monkeypatch.setattr("tools.sheet_qa.table_library", lambda s: (s, sheet_library(s, [], set())))
    monkeypatch.delenv("SHEETQA_BROWSER", raising=False)
    assert main([str(source.parent), "--output", str(tmp_path / "report")]) == 0
    result = json.loads((tmp_path / "report/sheet-qa.json").read_text())
    assert result["characters"] == 1 and result["counts"] == {}
    assert result["reports"][0]["character_id"] == "character"
    assert (tmp_path / "report/sheet-qa.md").is_file()
    assert before == {p.name: p.read_bytes() for p in source.iterdir()}


def test_browser_mode_does_not_import_or_launch_by_default(monkeypatch, tmp_path):
    monkeypatch.delenv("SHEETQA_BROWSER", raising=False)
    assert browser_capture(None, [], tmp_path).startswith("SKIPPED")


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


@pytest.mark.skipif(os.environ.get("SHEETQA_BROWSER") != "1", reason="Lead runs Chromium outside sandbox")
def test_browser_sections_opt_in(tmp_path):
    url = os.environ.get("SHEETQA_BROWSER_URL")
    cid = os.environ.get("SHEETQA_CHARACTER_ID")
    if not url or not cid:
        pytest.skip("Set SHEETQA_BROWSER_URL template and SHEETQA_CHARACTER_ID")
    assert browser_capture(url, [{"character_id": cid}], tmp_path) == "CAPTURED"
    assert list(tmp_path.rglob("section-*.png"))


def test_one_page_sheet_smoke_main_passes_on_a_good_sheet(tmp_path, monkeypatch):
    """Drive the shipped smoke tool's CLI entry against a fake browser sheet.

    The fake page answers like a healthy 17-tab owner sheet, so the tool's
    own contract must report PASS: exit 0, a receipt with no failures, one
    result row and screenshot per expected tab.  No live server or browser.
    """
    import sys
    import types

    from tools import one_page_sheet_smoke as smoke

    sheet_tabs = [
        "overview_core_stats", "leveling", "background", "paths_subpaths", "aspects_talents",
        "insights", "actions", "forged_techniques", "manuals_recorded_arts",
        "immortal_arts", "foundation", "method", "companions", "equipment",
        "resources_states_suppression", "dao_i_ching", "diagnostics",
    ]
    assert list(smoke.EXPECTED_TABS) == sheet_tabs

    class FakePage:
        async def goto(self, url, wait_until=None):
            pass

        def on(self, event, handler):
            pass

        async def wait_for_function(self, expr, timeout=None):
            pass

        async def wait_for_timeout(self, ms):
            pass

        async def screenshot(self, path):
            Path(path).write_bytes(b"fake-png")

        async def evaluate(self, expr, arg=None):
            if ".click()" in expr:
                return None
            if "dataset.gmTab" in expr:
                return list(sheet_tabs)
            if "hasSealed" in expr:
                return {"stable": True, "hasSealed": True, "hasDisplayOverlay": True}
            if "gmPanel-" in expr:
                return {"present": True, "active": True, "visible": True, "technicals": 1,
                        "cards": 2, "hashes": 0, "objects": 0, "markdownHeadings": 0,
                        "emptyState": False, "chars": 120}
            return {"owner_character_sheet": {"identity": {"display_name": "Smoke student"}}}

    class FakeBrowser:
        def __init__(self, page):
            self._page = page

        async def new_page(self, viewport=None):
            return self._page

        async def close(self):
            pass

    class FakeChromium:
        async def launch(self, executable_path=None, args=None):
            assert Path(executable_path).is_file()
            return FakeBrowser(FakePage())

    class FakePlaywright:
        chromium = FakeChromium()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    fake_api = types.ModuleType("playwright.async_api")
    fake_api.async_playwright = lambda: FakePlaywright()
    fake_pkg = types.ModuleType("playwright")
    fake_pkg.async_api = fake_api
    monkeypatch.setitem(sys.modules, "playwright", fake_pkg)
    monkeypatch.setitem(sys.modules, "playwright.async_api", fake_api)

    fake_chrome = tmp_path / "chrome"
    fake_chrome.write_bytes(b"")
    monkeypatch.setattr(smoke, "CHROMIUM_CANDIDATES", (str(fake_chrome),))

    out_dir = tmp_path / "smoke"
    monkeypatch.setattr(sys, "argv", [
        "one_page_sheet_smoke.py", "--url", "http://127.0.0.1:8766",
        "--project", "smoke-project", "--out", str(out_dir)])
    assert smoke.main() == 0

    receipt = json.loads((out_dir / "receipt.json").read_text())
    assert receipt["verdict"] == "PASS"
    assert receipt["failures"] == []
    assert receipt["notes"] == []
    assert receipt["target"]["project_id"] == "smoke-project"
    assert receipt["target"]["source"] == "argument"
    assert receipt["url"] == "http://127.0.0.1:8766"
    assert len(list(out_dir.glob("tab_*.png"))) == len(sheet_tabs)
    assert receipt["tabs"] == len(sheet_tabs)
    assert {row["tab"] for row in receipt["results"]} == set(sheet_tabs)
    for tab in smoke.MUST_HAVE_CONTENT:
        row = next(r for r in receipt["results"] if r["tab"] == tab)
        assert row["cards"] > 0
    for tab in sheet_tabs:
        assert (out_dir / f"tab_{tab}.png").is_file()
