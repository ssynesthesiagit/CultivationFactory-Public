"""The compiled character keeps its stable tab ID while using the new label."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace


APP = Path(__file__).resolve().parents[1]


def test_compiled_tab_uses_aspect_wording_without_changing_its_id(monkeypatch):
    source = APP / "factory_authoring/final_compiler/compile_character_v2.py"
    spec = importlib.util.spec_from_file_location("aspect_compiler", source)
    compiler = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(compiler)
    monkeypatch.setattr(compiler, "level_row", lambda row, insights: row)
    monkeypatch.setattr(compiler, "universal_coverage_module", lambda: SimpleNamespace(
        project_legacy=lambda ledger, kind: []))
    abilities = {name: 10 for name in compiler.ABILITIES}
    zeroes = {name: 0 for name in compiler.ABILITIES}
    none = {"status": "none_acquired", "reason": "Not selected."}
    ledger = {
        "character": {"character_id": "synthetic", "name": "Test", "title": "",
                      "concept": "", "path": "Body", "realm": "Mortal", "cl": 1,
                      "pb": 2, "key_ability": "STR"},
        "core_stats": {"ability_scores": abilities, "ability_modifiers": zeroes,
                       "saving_throws": zeroes, "ac_active": 10, "hp_current": 10,
                       "hp_max": 10, "speed_ft": 30, "technique_attack_bonus": 2,
                       "save_dc": 10, "primary_resource_name": "Stamina",
                       "primary_resource_current": 1, "primary_resource_max": 1},
        "advancement": {"levels": [{"cl": 1, "allocations": []}]},
        "actions": [], "background_origin": {"background": {}, "origin_insight": {}},
        "method": none, "foundation": none, "dao_i_ching": {"dao": {}},
        "spheres": [], "talents": [], "ai_behavior": {},
    }
    surfaces = compiler.compile_surfaces(ledger, {"packets": []}, {})
    tabs = surfaces["GM_Screen_Tab_Expectation_Manifest.json"]["required_tabs"]
    tab = next(row for row in tabs if row["tab_id"] == "spheres-talents")
    assert tab == {"tab_id": "spheres-talents", "label": "Aspects & Talents", "always_visible": True}
    assert len({row["tab_id"] for row in tabs}) == len(tabs)
