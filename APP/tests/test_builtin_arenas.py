"""ARENA1: shipped editor maps, team starts, sealed scenery and classic replays."""
from pathlib import Path

import pytest

from combat import lighting, zones
from combat.canonical import canonical_sha256
from combat.gate5_service import CombatService, DEFAULT_FACTORY_ARENA, FACTORY_ACTOR_PREFIX
from combat.tabletop import TabletopError, TabletopMapStore, map_warnings, normalize_map, rasterize, to_battlefield
from combat.tabletop_service import TabletopService
from tests.test_factory_live_match import _install
from tests.retired_arena_support import HistoricalArenaWriter
from tests.persistence_support import replays

ROOT = Path(__file__).resolve().parents[1]
SHIPPED = sorted(path.stem for path in (ROOT / "combat/maps").glob("*.json"))
CLASSIC = ["battlefield:factory_pillar_arena", "battlefield:factory_mist_courtyard"]


def _fight(tmp_path, arena_id, size=2, rounds=3, **chosen):
    left = [f"west-{i}" for i in range(size)]
    right = [f"east-{i}" for i in range(size)]
    for pid in left + right:
        _install(tmp_path, pid)
    service = (HistoricalArenaWriter if arena_id in CLASSIC else CombatService)(ROOT, tmp_path)
    view = service.create_factory_match(
        project_ids=left, opponent_actor_ids=[FACTORY_ACTOR_PREFIX + pid for pid in right],
        arena_id=arena_id, maximum_rounds=rounds, match_seed=f"ARENA1-{arena_id}-{size}", **chosen,
    )
    return service, view["match_id"]


@pytest.mark.parametrize("map_id", SHIPPED)
def test_shipped_maps_are_fit_to_fight_on(map_id):
    doc = TabletopMapStore(ROOT / "nowhere", ROOT / "combat/maps").get(map_id)
    assert {k: v for k, v in doc.items() if k != "cells"} == normalize_map(doc)
    assert map_warnings(doc) == [] and doc["description"]
    blocked, _ = rasterize(doc)
    sides = [[tuple(cell) for cell in side] for side in doc["starts"].values()]
    starts = {*sides[0], *sides[1]}
    assert min(map(len, sides)) >= 6 and len(starts) == len(sides[0]) + len(sides[1]) and not blocked & starts
    # A flood fill catches an accidentally sealed start or a divided arena (doors can be opened).
    doors = {(o["x"], o["y"]) for o in doc["objects"] if o["kind"] in ("door", "gate")}
    reached, pending = {sides[0][0]}, [sides[0][0]]
    while pending:
        x, y = pending.pop()
        for point in [(x-1, y), (x+1, y), (x, y-1), (x, y+1)]:
            if (0 <= point[0] < doc["width_squares"] and 0 <= point[1] < doc["height_squares"]
                    and (point not in blocked or point in doors) and point not in reached):
                reached.add(point)
                pending.append(point)
    assert starts <= reached
    canonical_sha256(to_battlefield(doc))  # no floats in the sealed battlefield


def test_painted_fire_burns_by_the_printed_rule(tmp_path):
    CombatService(ROOT, tmp_path).tabletop_maps.save({
        "map_id": "braziers", "display_name": "Braziers", "width_squares": 20, "height_squares": 14,
        "materials": [{"material": "terrain:fire terrain", "cells": [[9, 4], [9, 9], [10, 4], [10, 9]]}]})
    service, mid = _fight(tmp_path, "battlefield:map.braziers")
    fire = next(zone for zone in zones.map_zones(service._load_session(mid).engine)
                if zone.trigger_profile["terrain"] == ["fire terrain"])
    assert len(fire.affected_cells) == 4
    assert fire.trigger_profile["obscured"] == "light"
    assert fire.trigger_profile["visual"]["material"] == "fire"
    assert fire.duration_rounds is None
    # H51's shared painted-terrain adapter applies the printed fire rule, not a new ability effect.
    rule = zones.terrain_rules()["terrains"]["fire terrain"]["enter_start"]
    trigger, = fire.trigger_profile["triggers"]
    assert trigger["on"] == ["enter", "start"]
    assert trigger["effects"] == [{"type": "save", "ability": rule["ability"],
                                   "on_fail": rule["on_fail"], "on_success": rule["on_success"]}]
    assert replays(service._load_session(mid))


def test_a_fight_can_be_set_at_another_hour(tmp_path):
    service, mid = _fight(tmp_path, "battlefield:map.builtin-mountain-pass", light="moonlight")  # a misty dawn, as the map is
    engine = service._load_session(mid).engine
    assert lighting.ambient(engine) == {"time_of_day": "night", "level": lighting.DIM, "indoor_level": lighting.DARK}
    assert engine.battlefield_document["tabletop"]["ambient"]["weather"] == "mist"


def test_builtins_are_read_only_and_owner_maps_still_work(tmp_path):
    store = CombatService(ROOT, tmp_path).tabletop_maps
    shipped = SHIPPED[0]
    doc = store.get(shipped)
    before = (ROOT / "combat/maps" / f"{shipped}.json").read_bytes()
    for edit in (lambda: store.save(doc), lambda: store.delete(shipped)):
        with pytest.raises(TabletopError, match="Copy this built-in"):
            edit()
    store.save({**doc, "map_id": "my-ring", "display_name": "My ring"})
    assert store.get("my-ring")["walls"] == doc["walls"]
    assert len(store.list()) == len(SHIPPED) + 1
    store.delete("my-ring")
    assert (ROOT / "combat/maps" / f"{shipped}.json").read_bytes() == before
    assert TabletopMapStore(tmp_path / "empty").list() == []


@pytest.mark.parametrize("map_id", ["builtin-sect-trial-platform", "builtin-frontier-frozen-fishing-lake"])
def test_new_team_fights_start_and_reload_with_painted_scenery(tmp_path, map_id):
    size = 3
    service, mid = _fight(tmp_path, "battlefield:map." + map_id, size)
    saved = service._load_session(mid).engine.battlefield_document
    table = TabletopService(service, tmp_path)
    state = table.state(mid)
    assert state["map"]["map_id"] == map_id and state["map"]["walls"] and state["map"]["floors"]
    actors = {a["entity_id"]: a for a in state["presentation"]["actors"]}
    for side, prefix in (("team1", "west"), ("team2", "east")):
        for i in range(size):
            assert actors[FACTORY_ACTOR_PREFIX + f"{prefix}-{i}"]["position"] == saved["team_starts"][side][i]
    # Commit a real table-driven AI turn, then reopen through a new service.
    table.auto_step(mid, state["last_sequence"])
    reloaded = CombatService(ROOT, tmp_path)._load_session(mid).engine
    assert reloaded.battlefield_document == saved
    positions = [tuple((p["x"], p["y"])) for side in saved["team_starts"].values() for p in side[:size]]
    assert len(set(positions)) == 2 * size
    if map_id == "builtin-frontier-frozen-fishing-lake":
        assert any(z.trigger_profile["terrain"] == ["mundane ice"] for z in zones.map_zones(reloaded))
    assert replays(service._load_session(mid))


@pytest.mark.parametrize("arena_id", ["battlefield:map.builtin-mountain-pass", CLASSIC[0]])
def test_ai_short_fights_complete_and_classic_saves_replay(tmp_path, arena_id):
    service, mid = _fight(tmp_path, arena_id)
    saved = service._load_session(mid).engine.battlefield_document
    for _ in range(350):
        service.local_step(mid)
        if service._load_session(mid).engine.state.terminal_result:
            break
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    engine = loaded.engine
    assert engine.state.terminal_result is not None
    # A fight can be won with save techniques alone, so damage is the sign the sides met.
    assert any(e.event_type == "DAMAGE_COMMITTED" for e in engine.events)
    assert engine.battlefield_document == saved
    assert replays(loaded)
    if arena_id in CLASSIC:
        assert not saved["display_name"].endswith(" (classic)")


def test_map_api_exposes_builtins_defaults_and_lossless_editor_copies(tmp_path):
    import asyncio
    from fastapi.testclient import TestClient
    from app.api import create_app
    from app.core import Settings

    def polling_loop():
        loop = asyncio.new_event_loop()
        def tick():
            loop.call_later(0.01, tick)
        loop.call_soon(tick)
        return loop

    settings = Settings.from_env(ROOT, tmp_path / "UserData")
    with TestClient(create_app(settings), backend_options={"loop_factory": polling_loop}) as client:
        headers = {"x-foundry-token": client.get("/api/session").json()["token"]}
        catalog = client.get("/api/tabletop/maps").json()
        assert catalog["default_arena_id"] == DEFAULT_FACTORY_ARENA
        assert catalog["maps"] == []
        assert len(catalog["builtin"]) == len(SHIPPED)
        expected = CombatService(ROOT, settings.data_dir).tabletop_maps.list()
        assert {r["map_id"] for r in catalog["builtin"]} == set(SHIPPED)
        assert [r["map_id"] for r in catalog["builtin"]] == [r["map_id"] for r in expected]
        factory = client.get("/api/combat/factory-arenas").json()
        assert not set(CLASSIC).intersection(r["arena_id"] for r in factory)
        assert [r["arena_id"] for r in factory[:len(SHIPPED)]] == [r["arena_id"] for r in catalog["builtin"]]
        for row in catalog["builtin"]:
            assert next(r for r in factory if r["arena_id"] == row["arena_id"])["description"] == row["description"]
        assert not any(r["display_name"].endswith(" (classic)") for r in catalog["builtin"])
        for map_id in SHIPPED[:1]:
            original = CombatService(ROOT, settings.data_dir).tabletop_maps.get(map_id)
            copy = client.get("/api/tabletop/builtin-maps/battlefield:map." + map_id).json()
            assert copy == original  # keeps vectors, scenery and painted terrain
            assert client.get("/api/tabletop/maps/" + map_id).json() == original
            assert client.delete("/api/tabletop/maps/" + map_id, headers=headers).status_code == 409
            copy.update(map_id="copy-" + map_id, display_name="My " + copy["display_name"])
            assert client.post("/api/tabletop/maps", headers=headers, json={"map": copy}).status_code == 200
        catalog = client.get("/api/tabletop/maps").json()
        assert len(catalog["maps"]) == 1
        assert client.get("/api/combat/factory-arenas").json()[0]["arena_id"] == DEFAULT_FACTORY_ARENA


def test_default_map_places_catalog_opponents_at_east_team_starts(tmp_path):
    _install(tmp_path, "west")
    _install(tmp_path, "east")
    foe = FACTORY_ACTOR_PREFIX + "east"
    service = CombatService(ROOT, tmp_path)
    view = service.create_factory_match(project_ids=["west"], opponent_actor_ids=[foe],
                                       match_seed="ARENA1-CATALOG")
    assert view["metadata"]["battlefield_id"] == DEFAULT_FACTORY_ARENA
    actors = {a["entity_id"]: a for a in view["state"]["actors"]}
    starts = service.factory_arena(DEFAULT_FACTORY_ARENA)["team_starts"]
    assert actors[FACTORY_ACTOR_PREFIX + "west"]["position"] == starts["team1"][0]
    assert actors[foe]["position"] == starts["team2"][0]


def test_a_big_arena_runs_a_short_ai_fight_and_replays(tmp_path):
    map_id = "builtin-river-delta-isles"
    service, mid = _fight(tmp_path, "battlefield:map." + map_id, size=2, rounds=3)
    saved = service._load_session(mid).engine.battlefield_document
    table = TabletopService(service, tmp_path)
    state = table.state(mid)
    assert state["map"]["map_id"] == map_id and state["map"]["walls"] is not None
    table.auto_step(mid, state["last_sequence"])
    for _ in range(100):
        service.local_step(mid)
        if service._load_session(mid).engine.state.terminal_result:
            break
    engine = CombatService(ROOT, tmp_path)._load_session(mid).engine
    assert engine.battlefield_document == saved
    assert replays(service._load_session(mid))


def test_map_scenery_tooltips_explain_effect_duration_and_cost():
    import subprocess

    subprocess.run(["node", "--input-type=module", "-e", """
      import assert from 'node:assert/strict';
      const {zoneLook, zoneTooltip} = await import(process.argv[1]);
      for (const [name, property] of [['Loose rubble', {difficult:'all'}],
                                       ['Courtyard mist', {obscured:'light'}]]) {
        const zone = {zone_id:'zone:map:1', duration_rounds:null, trigger_profile:{
          name, map:true, ...property}};
        const tip = zoneTooltip(zone, zoneLook(zone));
        assert.equal(tip.title, name);
        assert(tip.lines.some(line => line.includes('everyone') && line.includes('whole fight') && line.includes('No action or resource cost')));
        assert(tip.lines.some(line => line.includes(name === 'Loose rubble' ? 'twice as much movement' : 'not automatically Hidden')));
      }
    """, (ROOT / "static/tabletop/zones.js").as_uri()], check=True, timeout=30)


def test_editor_preview_zones_include_map_scenery_explanations():
    import subprocess

    subprocess.run(["node", "--input-type=module", "-e", """
      import assert from 'node:assert/strict';
      const {previewTerrainZones} = await import(process.argv[1]);
      const {zoneLook, zoneTooltip} = await import(process.argv[2]);
      const zones = previewTerrainZones([{material:'terrain:Courtyard mist', cells:[[2,3]]}],
        [{name:'Courtyard mist', label:'Courtyard mist', obscured:'light', material:'smoke'}], true);
      assert.equal(zones.length, 1);
      const zone = zones[0];
      assert.equal(zone.trigger_profile.map, true);
      assert.equal(zone.trigger_profile.natural_haze, true);
      const tip = zoneTooltip(zone, zoneLook(zone));
      assert(tip.lines.some(line => line.includes('everyone') && line.includes('whole fight') && line.includes('No action or resource cost')));
      assert(tip.lines.some(line => line.includes('not automatically Hidden')));
    """, (ROOT / "static/tabletop/mapeditor-zones.js").as_uri(),
          (ROOT / "static/tabletop/zones.js").as_uri()], check=True, timeout=30)
