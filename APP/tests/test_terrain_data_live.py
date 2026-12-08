"""Live-table guards for typed terrain (TERRAINDATA1).

On 2026-12-08 the Ignite Fire Terrain square reached the table bare: its
created zone carried no terrain and no hostile Fire Terrain trigger, because
the terrain now lives on the nested zone effect's own area and that read was
lost. A row that only moves an existing area (a Bonus Action move) must never
lay a second area of its own. Both behaviours are exercised here on real
tables and after a save/reload, with synthetic fixtures only.
"""
from copy import deepcopy

import pytest

from combat import placement_menu
from combat.factory_compiler import _zone_spec
from combat.gate2_runtime_models import ActionDefinition, Position
from tests.auto_worker1_support import RIGHT, act, fight, reload, settle
from tests.worker2_support import ALLY, FOE, OWNER
from tests.worker2_support import fixture as worker2_fight
from tests.worker2_support import reload as worker2_reload
from tests.worker2_support import settle as worker2_settle

MECHANIC = {"name": "Example zone", "mechanic_id": "test:terrain-live"}


def _synthetic_row(effects, *, area=None):
    return ActionDefinition.model_validate({
        "source_definition_id": "action:test.terrain-live",
        "display_name": "Test technique",
        "owner_id": "actor:test.terrain-live",
        "economy": "ACTION",
        "resolution_kind": "TYPED",
        "target_kind": "ANY_CREATURE",
        "parameters": {"typed": {
            "effects": effects,
            "area": area,
            "duration": {"kind": "minutes", "amount": 1},
            "numbers": {"cl": 5, "pb": 2},
        }},
    })


def test_nested_zone_effect_keeps_its_own_area_and_terrain():
    """A zone nested under an attack keeps its own footprint, not the outer one."""
    zone_effect = {"type": "zone", "duration": "one_minute",
                   "area": {"shape": "sphere", "size_ft": 20, "terrain": ["fire terrain"]}}
    row = _synthetic_row([{"type": "attack", "on_hit": [zone_effect]}],
                         area={"shape": "sphere", "size_ft": 60})
    before = deepcopy(row.model_dump())
    spec = _zone_spec(row, MECHANIC, {})
    assert spec["size_ft"] == 20
    assert spec["terrain"] == ["fire terrain"]
    assert row.model_dump() == before


@pytest.mark.parametrize("effect", [
    {"type": "move_zone", "zone_name": "Example zone", "max_ft": 10},
    {"type": "save", "zone_of": "test:terrain-live.source", "ability": "dex"},
])
def test_row_that_only_operates_on_an_existing_zone_compiles_no_zone(effect):
    """Moving or repeating saves inside a made area does not create another one."""
    row = _synthetic_row([effect],
                         area={"shape": "sphere", "size_ft": 10, "terrain": ["fire terrain"]})
    assert _zone_spec(row, MECHANIC, {}) is None


def _burning(actor):
    return [c for c in actor.conditions.values() if c.condition_id == "condition:typed.burning"]


def test_ignite_fire_terrain_square_on_the_table_and_after_reload(tmp_path):
    """Ignite's Fire Terrain Square option: the created square is Fire Terrain."""
    combat, table, mid = fight(tmp_path, ["FIRE_BASE_IGNITE"], spheres=["tianxia.sphere.fire"],
                               left_attack_bonus=100)
    settle(lambda answers: act(table, mid, "FIRE_BASE_IGNITE#opt1", answers, target_id=RIGHT))
    engine = reload(combat, mid)
    assert _burning(engine.state.actors[RIGHT])
    (zone,) = engine.state.zones.values()
    assert zone.trigger_profile["terrain"] == ["fire terrain"]
    assert any(t["name"] == "Fire Terrain" and t["who"] == "hostile"
               for t in zone.trigger_profile["triggers"])
    (attack,) = [e for e in engine.events if e.event_type == "ATTACK_ROLLED"]
    (placed,) = [e for e in engine.events if e.event_type == "ZONE_CREATED"]
    assert placed.sequence > attack.sequence


def test_smoke_veil_move_leaves_exactly_the_one_zone_it_moves(tmp_path):
    """Smoke Veil's Bonus Action move moves the veil; it lays no second area."""
    combat, table, mid = worker2_fight(
        tmp_path, ["SMOKE_BASE_SMOKE_VEIL"], cl=15, primary="Stamina",
        seed="TERRAINDATA1LIVE-SMOKE",
        positions={OWNER: {"x": 3, "y": 6}, ALLY: {"x": 2, "y": 6}, FOE: {"x": 10, "y": 6}})
    engine = combat._load_session(mid).engine
    move_rows = [a for a in engine.action_catalog.values()
                 if a.display_name.startswith("Smoke Veil: move it")]
    assert move_rows and all(not a.parameters.get("typed", {}).get("zone_spec") for a in move_rows)

    with placement_menu.query():
        cast = next(c for c in engine.legal_candidates()
                    if c.display_name.startswith("Smoke Veil") and c.destination is not None
                    and (c.destination.x, c.destination.y) == (5, 6))
    worker2_settle(table, mid, cast.candidate_id)
    engine = worker2_reload(tmp_path, mid)
    (before,) = [z for z in engine.state.zones.values() if z.owner_id == OWNER]

    moves = [c for c in engine.legal_candidates()
             if c.display_name.startswith("Smoke Veil: move it") and c.destination is not None]
    move = min(moves, key=lambda c: abs(c.destination.x - 6) + abs(c.destination.y - 6))
    worker2_settle(table, mid, move.candidate_id)
    engine = worker2_reload(tmp_path, mid)
    after = [z for z in engine.state.zones.values() if z.owner_id == OWNER]
    assert [z.zone_id for z in after] == [before.zone_id]
    assert Position(x=move.destination.x, y=move.destination.y) in after[0].affected_cells
