"""SETUPA3: a new fight builds only the arena it uses, and each map conversion finds its roofs once."""
from pathlib import Path

import combat.roof_coverage as roof_coverage
import combat.roof_geometry as roof_geometry
import combat.tabletop as tabletop
from combat.gate5_service import DEFAULT_FACTORY_ARENA, FACTORY_ACTOR_PREFIX, CombatService
from tests.test_factory_live_match import _install

ROOT = Path(__file__).resolve().parents[1]


def test_single_lookup_matches_the_catalog_for_every_arena(tmp_path):
    service = CombatService(ROOT, tmp_path)
    for include_retired in (False, True):
        catalog = service.factory_arenas(include_retired=include_retired)
        assert DEFAULT_FACTORY_ARENA in catalog
        for arena_id, arena in catalog.items():
            assert service.factory_arena(arena_id, include_retired=include_retired) == arena, arena_id
    retired = set(service.factory_arenas(include_retired=True)) - set(service.factory_arenas())
    assert retired, "the shipped retired rule arenas exercise the include_retired switch"
    assert all(service.factory_arena(arena_id) is None for arena_id in retired)
    assert service.factory_arena("battlefield:map.no-such-map") is None


def test_create_factory_match_converts_only_the_chosen_map(tmp_path, monkeypatch):
    """Fails on main 355fea8c84: setup converted every listed map (21+) to use one."""
    for pid in ("left", "right"):
        _install(tmp_path, pid)
    converted = []
    original = tabletop.to_battlefield

    def counted(document):
        converted.append(document["map_id"])
        return original(document)

    monkeypatch.setattr(tabletop, "to_battlefield", counted)
    view = CombatService(ROOT, tmp_path).create_factory_match(
        project_ids=["left"], opponent_actor_ids=[FACTORY_ACTOR_PREFIX + "right"], match_seed="SETUPA3-ONE-ARENA")
    assert converted == [DEFAULT_FACTORY_ARENA.removeprefix(tabletop.MAP_PREFIX)]
    assert view["match_id"]


def test_each_map_conversion_finds_its_roof_regions_once(tmp_path, monkeypatch):
    """Fails on main 355fea8c84: roof_cells and surfaces_for_map each walked the map's rooms."""
    calls = []
    original = roof_coverage.roof_regions

    def counted(document, rasterizer):
        calls.append(document["map_id"])
        return original(document, rasterizer)

    monkeypatch.setattr(roof_coverage, "roof_regions", counted)
    monkeypatch.setattr(roof_geometry, "roof_regions", counted)
    store = CombatService(ROOT, tmp_path).tabletop_maps
    roofed = 0
    for row in store.list():
        calls.clear()
        document = store.get(row["map_id"])
        arena = tabletop.to_battlefield(document)
        open_air = (document.get("roofs") or {}).get("enabled") is False
        assert len(calls) == (0 if open_air else 1), (row["map_id"], calls)
        roofed += bool(arena["roof_cells"])
    assert roofed, "at least one shipped map has roofs to find"
