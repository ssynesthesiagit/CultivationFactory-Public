import json
import shutil
import subprocess
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]


def _condition_keys_from_typed_authority() -> set[str]:
    """Every condition key the typed authority can hand the table, from the zone payloads and the
    ordinary ability effect lists alike."""
    keys: set[str] = set()

    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "condition" and node.get("condition"):
                keys.add(str(node["condition"]).split(".")[-1])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    sources = list((APP / "authority" / "typed_mechanics" / "reviewed_final.d").rglob("*.json"))
    sources += list((APP / "combat" / "rules").rglob("*.json"))
    for path in sources:
        walk(json.loads(path.read_text(encoding="utf-8")))
    return keys


def _keys_in_zone_text_conditions() -> set[str]:
    """The keys the area reader actually shows, read from the generated presentation module rather
    than a copy (static/tabletop/zone-text-data.js CONDITION_READINGS, which zone-text.js re-exports)."""
    script = (
        "import('./static/tabletop/zone-text-data.js')"
        ".then(m => console.log(JSON.stringify(Object.keys(m.CONDITION_READINGS))))"
    )
    done = subprocess.run(["node", "--input-type=module", "-e", script], cwd=APP,
                          capture_output=True, text=True, check=True)
    return set(json.loads(done.stdout.strip().splitlines()[-1]))






def test_zone_readings_match_the_sheet_authority():
    """The area reader and the sheet's condition hover are one authority (MMX9r finding 3): a second
    hand-written dictionary is what let the two disagree about Stunned and Muffle. Regenerate with
    `python -m tools.newcomer_text_data` after changing a reading in combat/condition_text.py."""
    from tools.newcomer_text_data import build_condition_readings

    script = (
        "import {CONDITION_READINGS} from './static/tabletop/zone-text-data.js';"
        "console.log(JSON.stringify(CONDITION_READINGS));"
    )
    shown = subprocess.run(["node", "--input-type=module", "-e", script], cwd=APP,
                           capture_output=True, text=True, check=True)
    assert json.loads(shown.stdout) == build_condition_readings()






# The three ways a Stone Womb shell ends early, which the engine enforces in
# combat/ext/stone_womb.py stone_shell_end and a player has to be able to plan around.
# The owner's plainer projection (authority/typed_mechanics/player_text.json, rebuilt by a60b6dbc5e
# "Restore plain-language GM reminders through owner-text data") rewrote the same three endings as
# "on healing, dismissal, or damage equal to 10 + the Source key ability modifier + Proficiency Bonus".
# The three rules are unchanged; only the sentence's grammar moved off "a dismissal", so the phrase
# matched here is the source of truth's own wording rather than the pre-a60b6dbc5e one.
SHELL_ENDING_RULES = ("on healing", "dismissal", "damage equal to 10 + the Source key ability modifier + Proficiency Bonus")








