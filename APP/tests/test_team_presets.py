"""Saved team setups for the new-fight screen."""

import json

import pytest

from combat.tabletop import TabletopError, TeamPresetStore, SingleTeamPresetStore

SETUP = {"name": "  Tabik  vs Corpse Sect ", "arena_id": "battlefield:map.bamboo-road", "fight_name": "Bamboo ambush", "light": "dusk",
         "teams": [[{"pid": "fec9fac0-efb5-4dbb-9819-fe5a1d185cbf", "mode": "MANUAL", "prefight": ["action:typed.x.a", "action:typed.x.b"]}],
                   [{"pid": "14d8bdcd-ddf8-49ec-9937-b015be8eef4b", "mode": "LOCAL_AUTO", "prefight": None},
                    {"pid": "29218ee0-ee23-44b2-8390-3653ec8aa7da", "mode": "SUGGESTED", "prefight": []}],
                   [{"pid": "5c4f3097-4923-4cde-b515-6d4925c67b6c", "mode": "LOCAL_AUTO", "prefight": None}]]}  # the third list: neutral people


def test_a_setup_saves_lists_and_deletes(tmp_path):
    store = TeamPresetStore(tmp_path / "team_presets")
    assert store.list() == []
    saved = store.save(SETUP)
    assert saved["name"] == "Tabik vs Corpse Sect"  # whitespace tidied
    assert saved["teams"][0][0] == {"pid": "fec9fac0-efb5-4dbb-9819-fe5a1d185cbf", "mode": "MANUAL", "prefight": ["action:typed.x.a", "action:typed.x.b"]}
    assert saved["teams"][1][0]["prefight"] is None  # "the AI's picks" is kept apart from "none"
    assert saved["teams"][1][1]["mode"] == "SUGGESTED"  # "You, with suggestions" comes back as chosen
    assert saved["teams"][2][0]["pid"] == "5c4f3097-4923-4cde-b515-6d4925c67b6c"
    assert saved["light"] == "dusk"
    assert store.list() == [saved]
    assert json.loads((tmp_path / "team_presets" / "presets.json").read_text(encoding="utf-8"))["Tabik vs Corpse Sect"] == saved
    store.delete("Tabik vs Corpse Sect")
    assert store.list() == []


def test_saving_under_the_same_name_replaces_it(tmp_path):
    store = TeamPresetStore(tmp_path)
    store.save(SETUP)
    store.save({**SETUP, "fight_name": "Rematch"})
    assert [row["fight_name"] for row in store.list()] == ["Rematch"]


def test_single_team_roundtrip_collision_and_legacy_bytes(tmp_path):
    setups = TeamPresetStore(tmp_path)
    old = setups.save(SETUP)
    original = setups.path.read_bytes()
    store = SingleTeamPresetStore(tmp_path)
    team = {"name": "  Tabik   team ", "members": SETUP["teams"][0]}
    saved = store.save(team)
    assert saved == {**team, "name": "Tabik team"}
    assert SingleTeamPresetStore(tmp_path).list() == [saved]
    with pytest.raises(TabletopError) as error:
        store.save({**team, "members": SETUP["teams"][1]})
    assert error.value.status_code == 409
    assert store.list() == [saved]
    replacement = store.save({**team, "members": SETUP["teams"][1], "replace": True})
    assert replacement["members"][0]["prefight"] is None
    assert replacement["members"][1]["prefight"] == []
    assert replacement["members"][1]["mode"] == "SUGGESTED"
    store.delete(saved["name"])
    assert store.list() == []
    assert setups.path.read_bytes() == original
    assert setups.list() == [old]
    with pytest.raises(TabletopError) as error:
        store.delete(saved["name"])
    assert error.value.status_code == 404


def test_single_team_api_and_old_setup_roundtrip(tmp_path, monkeypatch):
    from pathlib import Path
    from fastapi.testclient import TestClient
    from app.api import create_app
    from app.core import Settings

    settings = Settings.from_env(Path(__file__).resolve().parents[1], tmp_path / "UserData")
    # Sandboxes that refuse socket send() are handled for every TestClient by tests/conftest.py.
    with TestClient(create_app(settings)) as client:
        headers = {"x-foundry-token": client.get("/api/session").json()["token"]}
        old = client.post("/api/tabletop/team-presets", headers=headers, json={"preset": SETUP})
        assert old.status_code == 200, old.text
        legacy_path = settings.data_dir / "team_presets" / "presets.json"
        original = legacy_path.read_bytes()
        endpoint = "/api/tabletop/saved-teams"
        team = {"name": "Team / one", "members": SETUP["teams"][0]}
        response = client.post(endpoint, headers=headers, json={"preset": team})
        assert response.status_code == 200, response.text
        assert response.json() == team
        assert client.get(endpoint).json() == {"teams": [team]}
        changed = {**team, "members": SETUP["teams"][1][:1]}
        assert client.post(endpoint, headers=headers, json={"preset": changed}).status_code == 409
        assert client.get(endpoint).json() == {"teams": [team]}
        response = client.post(endpoint, headers=headers, json={"preset": {**changed, "replace": True}})
        assert response.status_code == 200
        assert response.json() == changed
        assert client.delete(endpoint + "/Team%20%2F%20one", headers=headers).status_code == 200
        assert client.get(endpoint).json() == {"teams": []}
        assert client.delete(endpoint + "/Team%20%2F%20one", headers=headers).status_code == 404
        assert client.get("/api/tabletop/team-presets").json() == {"presets": [old.json()]}
        assert legacy_path.read_bytes() == original


@pytest.mark.parametrize("mode", ["LOCAL_TACTICS", "LOCAL_DAOHEART", "LOCAL_AUTO", "SUGGESTED"])
def test_individual_computer_choice_round_trips_in_both_kinds_of_preset(tmp_path, mode):
    members = [{**SETUP["teams"][0][0], "mode": mode}]
    team = SingleTeamPresetStore(tmp_path)
    team.save({"name": "Computer", "members": members})
    assert team.list()[0]["members"] == members
    group = TeamPresetStore(tmp_path / "groups")
    group.save({**SETUP, "computer_skill": "personal", "teams": [members, SETUP["teams"][1]]})
    assert group.list()[0]["teams"][0] == members
    assert group.list()[0]["computer_skill"] == "personal"
