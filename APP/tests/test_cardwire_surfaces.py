"""Relevant-only: one record projection across the shipped display boundaries."""
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

from factory_authoring import record_display as display_module
from factory_authoring.player_rules import card_sha

APP = Path(__file__).resolve().parents[1]
KEY = "synthetic.card"
PRINTED = "### Sample\nAction Type: Reaction\nCost: 2 Qi\nGain 5 Temporary Hit Points."
TEXT = "Sample\nAction: Reaction\nCost: 2 Qi\nGain 5 Temporary Hit Points."


@pytest.fixture
def authority(tmp_path, monkeypatch):
    data = tmp_path / "display"
    data.mkdir()
    card = {"source_sha256": card_sha(TEXT), "rules_sha256": card_sha(PRINTED),
            "summary": "Gain 5 Temporary Hit Points.", "facts": [["Action", "Reaction"], ["Cost", "2 Qi"]],
            "groups": {"Limits": ["Only when the triggering attack hits.",
                                 "Spend 1 CP (your Path resource) to add your PB to the roll."]}}
    for name, value in {
        "rules_text.json": {KEY: PRINTED, "synthetic.fallback": "### Fallback\nPrinted words."},
        "player_text.json": {"records": {KEY: TEXT, "synthetic.fallback": "Fallback\nClarified words."}},
        "owner_text_edits.json": {"records": {KEY: {"player_card": card}}},
        "record_sections.json": {},
    }.items():
        (data / name).write_text(json.dumps(value))
    monkeypatch.setattr(display_module, "DATA", data)
    monkeypatch.setattr(display_module, "SECTIONS", data / "record_sections.json")
    from combat import status_text
    monkeypatch.setattr(status_text, "RULES_TEXT_PATH", data / "rules_text.json")
    return display_module.record_display(KEY)




@pytest.mark.parametrize("variant,costs,total,own", [
    (False, [("resource:path.qi", 3)], "3 Qi", ""),
    (True, [("resource:path.qi", 3)], "3 Qi", ""),
    (True, [("resource:path.qi", 2), ("resource:path.qi", 1)], "2 Qi, 1 Qi", ""),
    (True, [("resource:path.qi", 3)], "3 Qi", "replacement"),
    (True, [("resource:path.qi", 3)], "3 Qi", "explicit"),
])
def test_carded_button_keeps_live_charge_and_usage(authority, variant, costs, total, own):
    from combat.tabletop import engine_button_description, engine_button_layout, auto_buttons
    row = {"source_definition_id": "action:typed.sample", "display_name": "Sample + Extra" if variant else "Sample",
           "economy": "REACTION", "target_kind": "SELF", "costs": costs,
           "parameters": {"typed": {"source": KEY, "once": "round",
               **({"variant_of": "base", "modifier": {"name": "Extra"}} if variant else {})}}}
    if own:
        # Real hook metadata, not a stub: a card must not swallow the removed save.
        row["parameters"]["typed"]["replacement"] = {
            "base_name": "Sample", "removed": [{"type": "save", "ability": "CON"}],
            "reliable": [{"type": "mark", "mark": "Dose Mark"}]}
    if own == "explicit":
        row["parameters"]["description"] = "Use the saved instructions instead.\nCost: 2 Qi"
    hover = engine_button_layout(row)
    button = next(b for b in auto_buttons({"action_catalog": [row]}, {}) if b["id"] == "act:action:typed.sample")
    assert hover["player_card"] == authority  # the cached reference card is not mutated
    assert hover["text"] == engine_button_description(row) == button["description"]
    assert "Once per round: available again at the start of the next round." in hover["text"]
    assert "Once per round" in hover["context"]
    if len(costs) == 1:
        assert "Cost: 3 Qi" in hover["text"] and "Cost: 2 Qi" not in hover["text"]
    if variant:
        assert f"This version costs {total} in total." in hover["text"]
        slot_note = "Extra rides on Sample: together they spend your Reaction."
        assert slot_note in hover["text"] and slot_note in hover["context"]
    if own == "explicit":
        assert hover["text"].startswith("Use the saved instructions instead.")
        assert "Use the saved instructions instead." in hover["context"]
        assert "Source ability:" in hover["text"]
        assert "Gain 5 Temporary Hit Points." not in hover["text"]
        assert "The target is never asked to make that save." not in hover["text"]
    elif own == "replacement":
        explanation = "The target is never asked to make that save."
        assert explanation in hover["context"] and explanation in hover["text"]
        assert "a hit always gives the target 1 Dose Mark." in hover["text"]
    result = subprocess.run(["node", str(APP / "tests/cardwire_surfaces.mjs"), "live"],
                            input=json.dumps(hover), text=True, capture_output=True, cwd=APP)
    assert result.returncode == 0, result.stdout + result.stderr


def test_offline_rule_presentations():
    # Keep the existing plain-text/disclosure assertions runnable without the
    # private roster wrapper; only the shipped public Node fixtures are used.
    result = subprocess.run(["node", "--test", "tests/n2_rules.test.mjs",
                             "static/tabletop/presentation.test.mjs",
                             "tests/tabletop_action_availability_and_condition_visibility.test.mjs"],
                            text=True, capture_output=True, cwd=APP, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr


def test_uncarded_record_keeps_clarified_text_and_collapsed_printed_rules(authority):
    display = display_module.record_display("synthetic.fallback")
    assert display["text"] == "Clarified words."
    assert "Printed words." in display["html"]
    assert "<details><summary>Rules</summary>" in display["html"]
