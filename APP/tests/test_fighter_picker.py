"""The fighter picker in Fights > New fight (OPUSUI2): the character selection with add fighter is listed by recency, with better ways to choose, larger and more visual, with searches and the tokens to select.

- the character list carries the read-only card fields (subpath, aspects, edited_at; token_url when a token exists) and
  the saved-fight list carries each fight's dates, which give "played" recency; creating a fight is unchanged;
- the picker's search, filters, sorting and the add-to-team result (identical to the old dropdown) run under node
  (tests/fighter_picker.test.mjs), with the builder's own node tests;
- a rendered check of the panel is opt-in (CF_UI_BROWSER=1, /usr/bin/chromium) for the lead.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from combat.gate5_service import FACTORY_ACTOR_PREFIX, CombatService
from combat.tabletop import ButtonStore

from tests.factory_character_support import SHEET

ROOT = Path(__file__).resolve().parents[1]
PID = "5f1c2d3e-0000-4000-8000-00000000c0de"
SUBPATH_SHEET = {**SHEET, "path_and_subpath": {**(SHEET.get("path_and_subpath") or {}),
                                               "subpath": {"name": "Iron Body Disciple", "subpath_id": "tianxia.subpath.test"}}}


def _install(userdata: Path, project_id: str, sheet: dict) -> Path:
    sheet_file = userdata / "character_sheets" / f"{project_id}.json"
    sheet_file.parent.mkdir(parents=True, exist_ok=True)
    sheet_file.write_text(json.dumps(sheet))
    return sheet_file


def test_character_rows_carry_the_card_fields_and_fights_their_dates(tmp_path):
    _install(tmp_path, PID, {**SUBPATH_SHEET, "changed_at": "2026-10-01T10:00:00Z"})
    service = CombatService(ROOT, tmp_path)
    [row] = service.factory_characters()
    assert row["subpath"] == "Iron Body Disciple"
    assert row["aspects"] == ["Way of the Brute", "Way of the Saber"]  # the rules' names, not record ids
    first = row["edited_at"]
    assert first == "2026-10-01T10:00:00Z"  # the character's own date, not the file's
    # A change made at the table (here a rename) counts as an edit, and the cached row follows it.
    ButtonStore(tmp_path / "tabletop_buttons").save_display_name(PID, "Renamed Hero")
    [row] = service.factory_characters()
    assert row["display_name"] == "Renamed Hero" and row["edited_at"] > first
    # A character without a Subpath or Aspects still lists, with empty card fields.
    _install(tmp_path, "plain-project", {"identity": {"display_name": "Plain"}})
    plain = next(row for row in service.factory_characters() if row["project_id"] == "plain-project")
    assert plain["subpath"] is None and plain["aspects"] == []
    # Fights keep being created exactly as before, and the saved-fight list now says when each was made.
    _install(tmp_path, "rival", SHEET)
    view = service.create_factory_match(project_ids=[PID], opponent_actor_ids=[FACTORY_ACTOR_PREFIX + "rival"],
                                        match_seed="PICKER-RECENCY")
    [listed] = [entry for entry in service.list_matches() if entry["match_id"] == view["match_id"]]
    assert listed["created_at"].endswith("Z") and listed["updated_at"].endswith("Z")
    assert FACTORY_ACTOR_PREFIX + PID in listed["participant_control_modes"]
    # Strings only: what the picker reads survives JSON as it is.
    assert json.loads(json.dumps(row)) == row


def test_the_list_route_adds_the_table_token_only_for_characters_that_have_one(tmp_path):
    from app.api import create_app
    from app.core import Settings
    from combat.portraits import TokenStore

    data = tmp_path / "app-data"
    app = create_app(settings=Settings.from_env(ROOT, data))
    _install(data, PID, SUBPATH_SHEET)
    _install(data, "abcdef01-2222-4333-8444-555566667777", {"identity": {"display_name": "No Token"}})
    tokens = data / "tabletop_tokens"
    tokens.mkdir(parents=True)
    (tokens / f"{PID}.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    route = next(route for route in app.routes if route.path == "/api/combat/factory-characters" and "GET" in route.methods)
    rows = {row["project_id"]: row for row in route.endpoint()}
    # The same picture the table's token shows (the token store the board reads).
    assert rows[PID]["token_url"] == TokenStore(tokens).url(PID)
    assert rows[PID]["token_url"].startswith(f"/api/tabletop/characters/{PID}/token.png?v=")
    assert "token_url" not in rows["abcdef01-2222-4333-8444-555566667777"]
    assert rows[PID]["subpath"] == "Iron Body Disciple"


def test_who_plays_is_saved_before_a_fight_and_offered_by_both_setups(tmp_path):
    from app.api import create_app
    from app.core import Settings
    from app.models import CombatFactoryLineupRequest
    from dungeons.run import lobby

    app = create_app(settings=Settings.from_env(ROOT, tmp_path))
    _install(tmp_path, PID, SUBPATH_SHEET)
    prepare = next(r.endpoint for r in app.routes if r.path == "/api/combat/factory-matches/prepare")
    prepare(CombatFactoryLineupRequest(project_ids=[PID], who_plays="LOCAL_TACTICS"))
    assert app.state.factory_characters()[0]["who_plays"] == "LOCAL_TACTICS"
    assert lobby(app.state)["fighters"][0]["who_plays"] == "LOCAL_TACTICS"


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_picker_and_fight_builder_node_checks():
    for script in ("tests/fighter_picker.test.mjs", "tests/fight_setup.test.mjs"):
        result = subprocess.run(["node", "--test", str(ROOT / script)], capture_output=True, text=True, cwd=ROOT, timeout=60)
        assert result.returncode == 0, result.stdout[-4000:] + result.stderr[-2000:]
    subprocess.run(["node", str(ROOT / "tests/team_saves.cjs")], check=True, timeout=30)
