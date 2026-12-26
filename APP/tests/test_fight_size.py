from __future__ import annotations

import json
import types
from pathlib import Path

import pytest
from pydantic import ValidationError
from fastapi.testclient import TestClient

from app.api import create_app
from app.models import CombatFactoryMatchRequest
from app.core import Settings
from combat.gate2_grid import SquareGrid
from combat.gate2_runtime_models import Position
from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.limits import MAX_FIGHTERS_PER_SIDE

ROOT = Path(__file__).resolve().parents[1]


def _install(userdata, project_id):
    from tests.factory_character_support import SHEET
    sheet_file = userdata / "character_sheets" / f"{project_id}.json"
    sheet_file.parent.mkdir(parents=True, exist_ok=True)
    sheet_file.write_text(json.dumps(SHEET))


def _geometry_copies(data):
    """New HTTP fights use owner copies, never reserved retired arena ids."""
    store = CombatService(ROOT, data).tabletop_maps
    for source, name in (("builtin-mist-courtyard", "Fixture courtyard"),
                         ("builtin-pillar-arena", "Fixture ring")):
        document = json.loads((FIXTURES / f"{source}.json").read_text())
        store.save({**document, "map_id": name.lower().replace(" ", "-"), "display_name": name})


def test_a_fight_takes_full_sides_and_not_one_more(tmp_path: Path):
    data = tmp_path / "UserData"
    left = [f"side1-{i}" for i in range(MAX_FIGHTERS_PER_SIDE)]
    right = [f"side2-{i}" for i in range(MAX_FIGHTERS_PER_SIDE)]
    for project_id in left + right:
        _install(data, project_id)
    _geometry_copies(data)

    payload = {
        "project_ids": left,
        "opponent_actor_ids": [FACTORY_ACTOR_PREFIX + project_id for project_id in right],
        "control_modes": {FACTORY_ACTOR_PREFIX + pid: "LOCAL_AUTO" for pid in left + right},
        "arena_id": "battlefield:map.fixture-courtyard",
        "match_seed": "FULL-SIDES",
    }
    CombatFactoryMatchRequest.model_validate(payload)
    for field, values in (("project_ids", left + ["extra"]),
                          ("opponent_actor_ids", payload["opponent_actor_ids"] + [FACTORY_ACTOR_PREFIX + "extra"])):
        with pytest.raises(ValidationError) as rejected:
            CombatFactoryMatchRequest.model_validate({**payload, field: values})
        assert any(issue["loc"] == (field,) and issue["type"] == "too_long"
                   for issue in rejected.value.errors())

    app = create_app(Settings.from_env(ROOT, data))
    with TestClient(app) as client:
        headers = {"x-foundry-token": client.get("/api/session").json()["token"]}
        for field, values in (("project_ids", left + ["extra"]),
                              ("opponent_actor_ids", payload["opponent_actor_ids"] + [FACTORY_ACTOR_PREFIX + "extra"])):
            response = client.post("/api/combat/factory-matches", json={**payload, field: values}, headers=headers)
            assert response.status_code == 422
        response = client.post("/api/combat/factory-matches", json=payload, headers=headers)
        assert response.status_code == 200, response.text
        created = response.json()
    service = CombatService(ROOT, data)
    match_id = created["match_id"]
    view = service.get_match(match_id)
    actors = view["state"]["actors"]
    assert len(actors) == 2 * MAX_FIGHTERS_PER_SIDE
    grid = SquareGrid(service.factory_arenas()[payload["arena_id"]])
    seen = set()
    engine = service._load_session(match_id).engine
    for actor in actors:
        pos = Position.model_validate(actor["position"])
        footprint = engine._footprint(actor["entity_id"])
        assert grid.placement_legal(pos, footprint=footprint, occupied_cells=seen)
        cells = set(grid.footprint_cells(pos, footprint))
        assert not cells & grid.qi_hazard
        seen.update(cells)

    service.local_step(match_id)
    assert CombatService(ROOT, data).get_match(match_id)["state"] == service.get_match(match_id)["state"]


def test_overflow_placement_respects_large_footprint_hazards_and_front_line(tmp_path: Path):
    service = CombatService(ROOT, tmp_path)
    arena = service.factory_arena("battlefield:factory_mist_courtyard", include_retired=True)
    grid = SquareGrid(arena)
    spots = [(1, 8), (1, 10), (2, 6), (2, 12)]
    taken = {(x + dx, y + dy) for x, y in spots for dx in range(1) for dy in range(1)}
    spot = service._free_spot(grid, None, taken, footprint=2, team_spots=spots, side="west", front_x=2)
    assert spot is not None
    x, y = spot
    cells = {(x + dx, y + dy) for dx in range(2) for dy in range(2)}
    assert all(0 <= cx < grid.width and 0 <= cy < grid.height for cx, cy in cells)
    assert not cells & grid.blocked and not cells & grid.qi_hazard and not cells & taken
    assert x + 1 <= 2
    grid.terrain_spans["WATER"] = {(x, y): [(0, 0)] for x in range(12, 15) for y in range(5, 8)}
    assert service._free_spot(grid, (1, 6), taken, footprint=2, swims=True) == (12, 6), "a shark cannot move on dry land"


def _set_owner_size(data, pid, size):
    from tests.factory_character_support import SHEET
    sheet = {**SHEET, "identity": {**SHEET["identity"], "size": size}}
    (data / "character_sheets" / f"{pid}.json").write_text(json.dumps(sheet))


def test_gargantuan_overflow_refuses_mist_courtyard_without_engine_fallback(tmp_path, monkeypatch):
    service = CombatService(ROOT, tmp_path)
    arena = json.loads(json.dumps(service.factory_arena("battlefield:factory_pillar_arena", include_retired=True)))
    arena["display_name"] = "Narrow Court"
    arena["width_squares"], arena["height_squares"] = 14, 14
    arena["starting_positions"] = {"west": {"x": 1, "y": 5}, "east": {"x": 12, "y": 5}}
    # Walls every fourth column leave three-wide lanes: no 4x4 body fits anywhere.
    arena["terrain_regions"] = [{"region_id": "lanes", "terrain_type": "BLOCKED", "movement_cost": 0,
                                 "description": "Walls", "cells": [{"x": x, "y": y} for x in (3, 7, 10) for y in range(14)]}]
    monkeypatch.setattr(CombatService, "factory_arena", lambda self, arena_id: {arena["stable_id"]: arena}.get(arena_id))
    payload = {**_roster(tmp_path, 2), "arena_id": arena["stable_id"]}
    _set_owner_size(tmp_path, "west-1", "Gargantuan")
    with TestClient(create_app(Settings.from_env(ROOT, tmp_path))) as client:
        response = _post(client, payload)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["message"] == "Not enough room on Narrow Court for 2 fighters on Team 1"
    assert not list(CombatService(ROOT, tmp_path).matches_root.iterdir())


def test_real_large_sheet_reserves_space_and_records_inherited_runtime_footprint(tmp_path):
    payload = {**_roster(tmp_path, 2), "arena_id": "battlefield:map.fixture-ring"}
    _set_owner_size(tmp_path, "west-0", "Large")
    with TestClient(create_app(Settings.from_env(ROOT, tmp_path))) as client:
        response = _post(client, payload)
        assert response.status_code == 200, response.text
    service = CombatService(ROOT, tmp_path)
    aid = FACTORY_ACTOR_PREFIX + "west-0"
    assert service._actor_footprint_size(aid) == 2
    engine = service._load_session(response.json()["match_id"]).engine
    anchor = engine.state.actors[aid].position
    reserved = {(anchor.x + dx, anchor.y + dy) for dx in range(2) for dy in range(2)}
    assert not reserved & engine.grid.blocked and not reserved & engine.grid.qi_hazard
    assert all((actor.position.x, actor.position.y) not in reserved for actor in engine.state.actors.values() if actor.entity_id != aid)
    # Main's saved runtime authority preserves this Large creature's full 2x2
    # footprint through commit and reload.
    assert engine._footprint(aid).width_cells == 2
    assert engine._footprint(aid).height_cells == 2
    service.local_step(response.json()["match_id"])
    restored = CombatService(ROOT, tmp_path)
    assert restored.get_match(response.json()["match_id"])["state"] == service.get_match(response.json()["match_id"])["state"]
    _legal_runtime(restored, response.json()["match_id"], 4)


FIXTURES = Path(__file__).parent / "fixtures" / "fight_size"


def _roster(data, count=10):
    _geometry_copies(data)
    left = [f"west-{i}" for i in range(count)]
    right = [f"east-{i}" for i in range(count)]
    for pid in left + right:
        _install(data, pid)
    return {"project_ids": left, "opponent_actor_ids": [FACTORY_ACTOR_PREFIX + pid for pid in right],
            "match_seed": "FIGHT-SIZE-REGRESSION"}


def _post(client, payload):
    headers = {"x-foundry-token": client.get("/api/session").json()["token"]}
    return client.post("/api/combat/factory-matches", json=payload, headers=headers)


def _legal_runtime(service, match_id, expected):
    engine = service._load_session(match_id).engine
    assert len(engine.state.actors) == expected
    occupied = set()
    for actor in engine.state.actors.values():
        footprint = engine._footprint(actor)
        assert engine.grid.placement_legal(actor.position, footprint=footprint, occupied_cells=occupied)
        cells = set(engine.grid.footprint_cells(actor.position, footprint))
        assert not cells & engine.grid.qi_hazard
        occupied.update(cells)
    return engine.state.model_dump(mode="json")


def test_ten_per_side_table_http_step_commits_and_reloads(tmp_path):
    from combat.tabletop_service import TabletopService
    payload = {**_roster(tmp_path), "arena_id": "battlefield:map.fixture-courtyard"}
    with TestClient(create_app(Settings.from_env(ROOT, tmp_path))) as client:
        response = _post(client, payload)
        assert response.status_code == 200, response.text
        match_id = response.json()["match_id"]
        state = client.get(f"/api/tabletop/matches/{match_id}/state")
        assert state.status_code == 200, state.text
        assert len(state.json()["presentation"]["actors"]) == 20
        headers = {"x-foundry-token": client.get("/api/session").json()["token"]}
        step = client.post(f"/api/tabletop/matches/{match_id}/auto-step", json={"after": state.json()["last_sequence"]}, headers=headers)
        assert step.status_code == 200, step.text
        expected = step.json()["state"]
    service = CombatService(ROOT, tmp_path)
    restored = TabletopService(service, tmp_path).state(match_id, include_menu=False)
    assert restored["presentation"]["actors"] == expected["presentation"]["actors"]
    assert restored["last_sequence"] == expected["last_sequence"]
    _legal_runtime(service, match_id, 20)


def test_ten_per_side_on_shipped_editor_maps_http_commit_reload(tmp_path):
    map_path = FIXTURES / "builtin-bamboo-forest-ravine.json"
    # Exact JSON from feat/arenas-more; exercise the real map conversion/store,
    # not an AST placement helper or copied production checkout.
    maps = tmp_path / "combat_maps"
    maps.mkdir()
    # Historical map fixtures still test their original geometry as owner copies;
    # a reserved retired built-in id must no longer start a new fight.
    document = json.loads(map_path.read_text())
    document["map_id"] = "fixture-" + map_path.stem
    (maps / (document["map_id"] + ".json")).write_text(json.dumps(document))
    payload = {**_roster(tmp_path), "arena_id": "battlefield:map." + document["map_id"]}
    with TestClient(create_app(Settings.from_env(ROOT, tmp_path))) as client:
        response = _post(client, payload)
        assert response.status_code == 200, response.text
    match_id = response.json()["match_id"]
    service = CombatService(ROOT, tmp_path)
    _legal_runtime(service, match_id, 20)
    service.local_step(match_id)  # a real decision and persistence COMMIT
    expected = service.get_match(match_id)["state"]
    restored = CombatService(ROOT, tmp_path)
    assert restored.get_match(match_id)["state"] == expected
    _legal_runtime(restored, match_id, 20)


@pytest.mark.parametrize("team,editor", [(1, False), (2, True)], ids=["classic", "editor"])
def test_no_room_refuses_http_before_match_persistence(tmp_path, monkeypatch, team, editor):
    service = CombatService(ROOT, tmp_path)
    arena = json.loads(json.dumps(service.factory_arena("battlefield:factory_pillar_arena", include_retired=True)))
    arena["display_name"] = "Crowded Court"
    # One legal printed spot on the crowded side; the second fighter must fail.
    arena["width_squares"], arena["height_squares"] = 14, 14
    crowded_x = 1 if team == 1 else 12
    arena["starting_positions"] = {"west": {"x": 1, "y": 5}, "east": {"x": 12, "y": 5}}
    arena["terrain_regions"] = [{"region_id": "crowded", "terrain_type": "BLOCKED", "movement_cost": 0,
                                 "description": "Wall", "cells": [{"x": crowded_x, "y": y} for y in range(14) if y != 5]
                                 + [{"x": x, "y": y} for x in ([0] if team == 1 else [13]) for y in range(14)]}]
    if editor:
        arena["team_starts"] = {"team1": [{"x": 1, "y": 5}], "team2": [{"x": 12, "y": 5}]}
    monkeypatch.setattr(CombatService, "factory_arena", lambda self, arena_id: {arena["stable_id"]: arena}.get(arena_id))
    payload = {**_roster(tmp_path, 2), "arena_id": arena["stable_id"]}
    with TestClient(create_app(Settings.from_env(ROOT, tmp_path))) as client:
        response = _post(client, payload)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["message"] == f"Not enough room on Crowded Court for 2 fighters on Team {team}"
    assert not list(service.matches_root.iterdir()), "Rejected setup must not create a partial saved fight"


def test_unequal_start_counts_keep_overflow_behind_own_front(tmp_path, monkeypatch):
    service = CombatService(ROOT, tmp_path)
    arena = json.loads(json.dumps(service.factory_arena("battlefield:factory_pillar_arena", include_retired=True)))
    arena["width_squares"], arena["height_squares"] = 16, 16
    arena["terrain_regions"] = []
    x1, x2 = 10, 4  # team 1 starts on the east
    arena["team_starts"] = {"team1": [{"x": x1, "y": y} for y in (5, 7, 9)],
                            "team2": [{"x": x2, "y": 5}]}
    monkeypatch.setattr(CombatService, "factory_arena", lambda self, arena_id: {arena["stable_id"]: arena}.get(arena_id))
    payload = {**_roster(tmp_path, 4), "arena_id": arena["stable_id"]}
    with TestClient(create_app(Settings.from_env(ROOT, tmp_path))) as client:
        response = _post(client, payload)
        assert response.status_code == 200, response.text
    actors = response.json()["state"]["actors"]
    for actor in actors:
        is_left = actor["entity_id"].startswith(FACTORY_ACTOR_PREFIX + "west")
        front = x1 if is_left else x2
        west = not is_left
        assert actor["position"]["x"] <= front if west else actor["position"]["x"] >= front
    _legal_runtime(CombatService(ROOT, tmp_path), response.json()["match_id"], 8)
