"""Play the crossings through the ordinary action, reaction and movement offers."""
from pathlib import Path

import pytest

from combat import stealth, typed_executor, zones
from combat.gate2_grid import SquareGrid
from combat.gate2_runtime_models import RuntimeObjectState, ZoneState
from combat.tabletop import TabletopMapStore, to_battlefield
from tests.test_powers_vessels import ALLY, FOE, ME, Position, duel, h, picking


def at(x, y=6):
    return Position(x=x, y=y)


@pytest.mark.parametrize("material,end", [("door", 5), ("stone", 3), ("ice", 5), ("iron", 3)])
def test_only_the_named_matter_opens(monkeypatch, material, end):
    door = material == "door"
    ordinary = door or material == "stone"
    f = duel(monkeypatch, 5, "phasing.wall_shadow_passage")
    f.foe.position = at(6)
    grid = f.e.grid
    grid.blocked = {*grid.blocked, (4, 6)}
    if door:
        f.e.state.objects["door"] = RuntimeObjectState(
            object_id="door", object_kind="door", position=at(4), unattended=True, flammable=True,
            component=dict(kind="door", material="wood", blocks=True, interaction="simple_door",
                           door_open=0, door_locked=1, door_jammed=0))
    else:
        grid.material_regions[4, 6] = [dict(material=material, sealed=False, bottom=0, top=None, terrain_type="BLOCKED")]
    f.me_uses("Slip the Body")
    with picking("to 5,6", "Recenter"):
        f.me_uses("Drive the Phase: Pierce" if ordinary else "Wall-Shadow Passage")
    assert f.me.position == at(end) and (4, 6) in grid.blocked
    assert bool(f.me.temporary_hp) == (end == 5)
    if door:
        assert not f.e.state.objects["door"].component["door_open"]


@pytest.mark.parametrize("die,passed", [(12, True), (11, False)])
def test_barrier_tie_and_near_side_follower(monkeypatch, die, passed):
    f = duel(monkeypatch, 15, "phasing.walk_the_unheld_boundary")
    f.foe.position = at(6)
    f.e.state.zones["z"] = ZoneState(
        zone_id="z", source_definition_id="test:wall", owner_id=FOE, center=at(4), radius_cells=0,
        affected_cells=(at(4),), concentration_link=False, created_round=1,
        trigger_profile={"kind": zones.KIND, "name": "Wall", "numbers": {"cl": 10},
                         "wall": dict(material="force", blocks_movement=True, thick_ft=5, height_ft=20)})
    zones.sync_walls(f.e)
    f.ally.reaction_available = True
    f.me_uses("Slip the Body")
    h.script(f.e, [1, die])  # CL 15 against a CL 10 wall
    with picking("to 5,6", "Follow through", "to 5,7"):
        f.me_uses("Walk the Unheld Boundary")
    check = h.last(f.e, "CHECK_ROLLED").payload
    assert check["actor"]["mode"] == "ADVANTAGE"
    assert (check["actor"]["total"], check["dc"], check["success"]) == (die + 5, 17, passed)
    assert (f.me.position.x, f.ally.position.x) == ((5, 5) if passed else (3, 3))
    assert f.ally.reaction_available != passed and f.pool("chakra") == 23
    assert (f.me.current_hp == 60) == passed and f.e.state.zones["z"].active


def test_companion_returns_only_through_a_shared_enemy(monkeypatch):
    f = duel(monkeypatch, 5, "phasing.companion_slip")
    f.ally.position, f.ally.reaction_available = at(4, 7), True
    with picking("to 5,6", "Join", "to 4,5", "Dao"):
        f.me_uses("Companion Slip", ALLY)
    roll = h.last(f.e, "ATTACK_ROLLED")
    assert (roll.actor_id, roll.target_ids, roll.payload["mode"]) == (ALLY, (FOE,), "ADVANTAGE")
    assert f.me.reaction_available and not f.ally.reaction_available
    assert typed_executor.active(f.e, f.me, "half_there") and not typed_executor.active(f.e, f.ally, "half_there")


def test_let_go_then_pull_after_the_step(monkeypatch):
    f = duel(monkeypatch, 1, "phasing.skin_under_the_net")
    f.e._apply_condition(f.me, "condition:typed.grappled", "test:grip", FOE, expires_on="UNTIL_REMOVED", data={})
    h.script(f.e, [18])
    with picking("to 1,6", "Pull"):
        f.me_uses("Slip the Body")
    assert (f.me.position, f.foe.position, f.pool("chakra")) == (at(1), at(3), 28)


@pytest.mark.parametrize("cover", [2, 5])
def test_emerging_checks_cover_before_hiding(monkeypatch, cover):
    f = duel(monkeypatch, 1, "phasing.blind_spot_step")
    f.e._apply_condition(f.me, "condition:typed.state.cover", "test:cover", ME,
                         expires_on="UNTIL_REMOVED", data={"rule": {"cover": cover}})
    f.me_uses("Slip the Body")
    h.script(f.e, [18, 19])
    with picking("Ally moves", "to 2,7", "Hide"):
        h.use(f.e, "Move to 5,6")
    assert bool(stealth.hidden(f.me)) == (cover == 5)
    assert f.ally.position == at(3 if cover == 5 else 2, 7)


def test_guard_redirects_one_real_weapon_roll(monkeypatch):
    f = duel(monkeypatch, 10, "phasing.pass_the_killing_edge")
    f.ally.team_id = f.foe.team_id
    f.e.state.current_actor_id, f.ally.action_available = ALLY, True
    h.script(f.e, [18, 1, 1, 1, 1, 1, 4, 4])
    h.use(f.e, "Dao (Saber / Broadsword) attack", ME, actor_id=ALLY)
    attacks = h.events(f.e, "ATTACK_ROLLED")
    assert [a.target_ids for a in attacks] == [(ME,), (FOE,)]
    assert attacks[0].payload["total"] == attacks[1].payload["total"]
    assert f.me.current_hp == 60 and f.foe.current_hp < 2000 and f.pool("chakra") == 27


def test_root_guards_a_damaging_save_and_its_push(monkeypatch):
    f = duel(monkeypatch, 5, "phasing.root_side_fall")
    f.e.state.current_actor_id = FOE
    f.e._active_intent = f._intent(FOE, ME)
    ctx = typed_executor.Context(f.e, f.foe, next(iter(f.e.action_catalog.values())), f.e._active_intent,
                                 {"numbers": {"pb": 4, "save_dc": 15}}, [f.me], f.me, {})
    h.script(f.e, [1, 5, 5, 5, 5])
    with picking("Root-Side Fall"):
        typed_executor.block_save(ctx, dict(type="save", ability="dex", on_success=[], on_fail=[
            dict(type="damage", applies_to="target", flat=45, damage_types=["fire"]),
            dict(type="forced_movement", applies_to="target", direction="away", distance_ft=10)]))
    assert (f.me.current_hp, f.me.position, f.pool("chakra")) == (45, at(3), 28)
    assert h.held(f.me, "condition:typed.prone")


def test_guard_uses_the_replacement_die_for_critical_damage(monkeypatch):
    f = duel(monkeypatch, 15, "phasing.vanish_from_the_certain_blow")
    f.player_uses("vanish_from_the_certain_blow")
    f.foe_hits(die=20)
    reroll = h.last(f.e, "REACTION_RESOLVED").payload["reroll"]
    assert reroll["mode"] == "DISADVANTAGE" and reroll["natural_result"] == 4
    assert not h.last(f.e, "DAMAGE_ROLLED").payload["critical"]


def test_companion_can_return_without_ending_the_givers_passage(monkeypatch):
    f = duel(monkeypatch, 5, "phasing.companion_slip")
    f.ally.reaction_available = False
    f.me_uses("Companion Slip", ALLY)
    f.e.state.current_actor_id = ALLY
    h.use(f.e, "Come back", actor_id=ALLY)
    assert typed_executor.active(f.e, f.me, "half_there") and not typed_executor.active(f.e, f.ally, "half_there")


def test_a_house_wall_of_a_shipped_map_opens(monkeypatch):
    f = duel(monkeypatch, 5, "phasing.wall_shadow_passage")
    maps = TabletopMapStore(Path("nowhere"), Path(zones.__file__).parent / "maps")
    grid = f.e.grid = SquareGrid(to_battlefield(maps.get("builtin-willow-village-compound")))
    x, y = next((x, y) for x, y in sorted(grid.blocked) if x > 1 and grid.material_regions[x, y][0]["material"] in ("wood", "stone", "earth")
                and not any(cell in grid.blocked for cell in [(x - 2, y), (x - 1, y), (x + 1, y)]))
    f.me.position, f.foe.position, f.ally.position = at(x - 1, y), at(x - 2, y), at(0, 0)
    f.me_uses("Slip the Body")
    with picking(f"to {x + 1},{y}", "Recenter"):
        f.me_uses("Wall-Shadow Passage")
    assert f.me.position == at(x + 1, y)


def test_every_wall_of_the_shipped_maps_is_made_of_something():
    maps = TabletopMapStore(Path("nowhere"), Path(zones.__file__).parent / "maps")
    walls = [row for path in maps.builtin_root.glob("*.json") for row in to_battlefield(maps.get(path.stem))["terrain_regions"] if "wall." in row["region_id"]]
    assert len(walls) > 500 and all(row["material"] for row in walls)
