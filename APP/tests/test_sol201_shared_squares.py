"""SOL201 (owner 2026-10-08): "I want you to be able to place objects to share space and organize its positions
dynamically to look natural if they fit in the 5ft square."

Through the real path the table uses (tests/test_son198_object_catalog_engine.py explains it; corkboard #1545):
editor-format map -> TabletopMapStore.save -> CombatService.create_factory_match -> the session's
mechanical.execute_intent -> a cold reload. Each object in a shared square keeps its own rules: the square blocks
while any blocking object in it stands, and attacking one object touches only that one."""
from __future__ import annotations

import json

import pytest

from combat import object_rules
from combat.gate2_runtime_models import Position
from combat.gate5_service import CombatService
from combat.tabletop import TabletopError
from combat.tabletop_service import TabletopService
from tests.test_son198_object_catalog_engine import (LEFT, RIGHT, ROOT, _install, advance_to_human, end_turn,
                                                     move_adjacent_to, run_candidate)
from tests.test_sysv2_objects import force_d20

SHARED = (8, 5)
SOFT = (8, 8)
OBJECTS = [
    # Stacked crate and barrel, each marked as filling the square (the placement's own "blocks", an existing rule key).
    {"id": 1, "kind": "crate", "x": SHARED[0], "y": SHARED[1], "blocks": True, "nudge": [6, -4]},
    {"id": 2, "kind": "barrel", "x": SHARED[0], "y": SHARED[1], "blocks": True},
    # Two tiny cushions and a look-only decor piece: nothing here blocks.
    {"id": 3, "kind": "meditation_cushion", "x": SOFT[0], "y": SOFT[1]},
    {"id": 4, "kind": "meditation_cushion", "x": SOFT[0], "y": SOFT[1]},
]


def _map(**extra):
    return {"display_name": "SOL201 Storeroom", "width_squares": 18, "height_squares": 12,
            "starts": {"team1": [[3, 5]], "team2": [[15, 10]]},
            "decor": [{"kind": "prayer_mat", "x": SOFT[0], "y": SOFT[1], "seed": 7}],
            "objects": OBJECTS, **extra}


def _start(tmp_path):
    _install(tmp_path, "left")
    _install(tmp_path, "right")
    combat = CombatService(ROOT, tmp_path)
    saved = combat.tabletop_maps.save(_map())
    view = combat.create_factory_match(project_ids=["left"], opponent_actor_ids=[RIGHT], control_modes={LEFT: "MANUAL"},
                                       arena_id=f"battlefield:map.{saved['map_id']}", match_seed="SOL201-SHARED")
    return combat, saved, view["match_id"]


def _attack_candidate(engine, object_id):
    return next(c for c in engine.legal_candidates()
                if c.actor_id == LEFT and tuple(c.target_ids or ()) == (object_id,)
                and "Attack an object" in c.display_name and "+" not in c.display_name)


def _blocked(engine, cell):
    return tuple(cell) in engine.grid.blocked


def _sight_through(engine, cell):
    return engine.grid.line_of_sight(Position(x=cell[0] - 2, y=cell[1]), Position(x=cell[0] + 2, y=cell[1]))



def test_a_packed_square_refuses_another_object_in_plain_words(tmp_path):
    combat = CombatService(ROOT, tmp_path)
    packed = [*OBJECTS[:2], {"id": 9, "kind": "meditation_cushion", "x": SHARED[0], "y": SHARED[1]}]
    with pytest.raises(TabletopError) as refused:
        combat.tabletop_maps.save(_map(objects=packed))
    assert refused.value.code == "MAP_SQUARE_FULL"
    assert "crate, barrel and meditation cushion" in str(refused.value)
    assert "2 small ones" in str(refused.value)
    # A medium object stands alone; four tiny ones fit.
    with pytest.raises(TabletopError):
        combat.tabletop_maps.save(_map(objects=[{"id": 1, "kind": "statue", "x": 2, "y": 2}, {"id": 2, "kind": "meditation_cushion", "x": 2, "y": 2}]))
    four = [{"id": n, "kind": "meditation_cushion", "x": 2, "y": 2} for n in range(1, 5)]
    assert len(combat.tabletop_maps.save(_map(objects=four))["objects"]) == 4



def test_shared_square_rules_targeting_and_destruction_through_the_real_fight_and_a_cold_reload(tmp_path):
    combat, saved, mid = _start(tmp_path)
    session = combat._load_session(mid)
    engine = session.engine
    advance_to_human(engine, session)
    crate, barrel = "object:map.1", "object:map.2"
    assert {crate, barrel, "object:map.3", "object:map.4"} <= set(engine.state.objects)

    # The square blocks (any blocking object), the cushions-and-decor square does not.
    assert _blocked(engine, SHARED) and not _sight_through(engine, SHARED)
    assert not _blocked(engine, SOFT) and _sight_through(engine, SOFT)

    # The table sees each object with its footprint (and the crate's nudge), in the same square.
    view = {row["id"]: row for row in TabletopService._objects(engine)}
    assert (view[crate]["x"], view[crate]["y"]) == (view[barrel]["x"], view[barrel]["y"]) == SHARED
    assert view[crate]["footprint"] == view[barrel]["footprint"] == "small"
    assert view["object:map.3"]["footprint"] == "tiny"
    assert view[crate]["nudge"] == [6, -4] and "nudge" not in view[barrel]

    # Targeting: each object in the shared square is its own candidate; aiming at the barrel touches only the barrel.
    move_adjacent_to(engine, session, barrel)
    advance_to_human(engine, session)
    force_d20(engine, 13, 19)
    crate_hp = engine.state.objects[crate].current_hp
    assert _attack_candidate(engine, crate).candidate_id != _attack_candidate(engine, barrel).candidate_id
    events = run_candidate(engine, session, LEFT, _attack_candidate(engine, barrel))
    hits = [e for e in events if e.event_type == "OBJECT_UPDATED"]
    assert hits and all(tuple(e.target_ids) == (barrel,) for e in hits)
    assert engine.state.objects[crate].current_hp == crate_hp
    end_turn(engine, session)

    # Destroy the barrel: the crate still stands and still blocks the square.
    for _ in range(10):
        if engine.state.objects[barrel].destroyed:
            break
        advance_to_human(engine, session)
        force_d20(engine, 13, 19)
        run_candidate(engine, session, LEFT, _attack_candidate(engine, barrel))
        end_turn(engine, session)
    assert engine.state.objects[barrel].destroyed

    def check(engine):
        assert engine.state.objects[barrel].destroyed and not engine.state.objects[crate].destroyed
        assert engine.state.objects[crate].current_hp == crate_hp
        assert _blocked(engine, SHARED) and not _sight_through(engine, SHARED), "the crate still fills the square"
        assert not _blocked(engine, SOFT)
        rows = {row["id"]: row for row in TabletopService._objects(engine)}
        assert barrel not in rows and rows[crate]["nudge"] == [6, -4]

    check(engine)
    check(CombatService(ROOT, tmp_path)._load_session(mid).engine)


def test_destroying_the_last_blocking_object_opens_the_square(tmp_path):
    """Crate (blocking) + cushion: once the crate is gone, the cushion alone does not block."""
    _install(tmp_path, "left")
    _install(tmp_path, "right")
    combat = CombatService(ROOT, tmp_path)
    saved = combat.tabletop_maps.save(_map(objects=[
        {"id": 1, "kind": "crate", "x": SHARED[0], "y": SHARED[1], "blocks": True},
        {"id": 2, "kind": "meditation_cushion", "x": SHARED[0], "y": SHARED[1]}]))
    mid = combat.create_factory_match(project_ids=["left"], opponent_actor_ids=[RIGHT], control_modes={LEFT: "MANUAL"},
                                      arena_id=f"battlefield:map.{saved['map_id']}", match_seed="SOL201-OPEN")["match_id"]
    session = combat._load_session(mid)
    engine = session.engine
    advance_to_human(engine, session)
    assert _blocked(engine, SHARED)
    move_adjacent_to(engine, session, "object:map.1")
    for _ in range(10):
        if engine.state.objects["object:map.1"].destroyed:
            break
        advance_to_human(engine, session)
        force_d20(engine, 13, 19)
        run_candidate(engine, session, LEFT, _attack_candidate(engine, "object:map.1"))
        end_turn(engine, session)
    for live in (engine, CombatService(ROOT, tmp_path)._load_session(mid).engine):
        assert live.state.objects["object:map.1"].destroyed and not live.state.objects["object:map.2"].destroyed
        assert not _blocked(live, SHARED) and _sight_through(live, SHARED)



# ------------------------------------------------------------------------------------------------ one budget (review finding 2)
_PARITY_JS = """
import {footprintOf, squareRoom} from './static/tabletop/object-arrange.js';
const {defaults, rows, squares} = JSON.parse(process.argv[1]);
console.log(JSON.stringify({
  footprints: rows.map(row => footprintOf(row, defaults)),
  fits: squares.map(([others, object]) => squareRoom(others, object, defaults).ok),
}));
"""


def test_editor_and_server_agree_on_footprints_and_what_fits_including_resized_placements():
    """The editor (object-arrange.js fed editor_defaults) and the save check (object_rules) give the same answers, so a
    resized crate is never let in by one and refused by the other."""
    import itertools
    import subprocess

    defaults = object_rules.editor_defaults()
    kinds = ["crate", "barrel", "grain_sack", "meditation_cushion", "statue", "blacksmith_anvil", "custom"]
    rows = [{"kind": kind, **({"size": size} if size else {})}
            for kind in kinds for size in (None, "tiny", "small", "medium", "large")]
    rows.append({"kind": "door", "mount_axis": "h"})
    squares = [([a], b) for a, b in itertools.product(rows[:20], rows[:20])]
    squares += [([{"kind": "crate", "size": "large"}], {"kind": "barrel"}),
                ([{"kind": "crate", "size": "tiny"}, {"kind": "barrel"}], {"kind": "meditation_cushion"})]
    out = subprocess.run(["node", "--input-type=module", "-e", _PARITY_JS, json.dumps({"defaults": defaults, "rows": rows, "squares": squares})],
                         cwd=ROOT, capture_output=True, text=True, timeout=60, check=True)
    client = json.loads(out.stdout)
    assert client["footprints"] == [object_rules.footprint(row) for row in rows]
    assert client["fits"] == [object_rules.square_problem([*others, obj]) is None for others, obj in squares]
    assert client["fits"][-2:] == [False, True], "a large crate leaves no room; a tiny one leaves room for a cushion"


def test_the_save_refuses_exactly_what_the_editor_refuses_for_a_resized_crate(tmp_path):
    combat = CombatService(ROOT, tmp_path)
    with pytest.raises(TabletopError):
        combat.tabletop_maps.save(_map(objects=[{"id": 1, "kind": "crate", "x": 2, "y": 2, "size": "large"},
                                                {"id": 2, "kind": "barrel", "x": 2, "y": 2}]))
    saved = combat.tabletop_maps.save(_map(objects=[{"id": 1, "kind": "crate", "x": 2, "y": 2, "size": "tiny"},
                                                    {"id": 2, "kind": "barrel", "x": 2, "y": 2},
                                                    {"id": 3, "kind": "meditation_cushion", "x": 2, "y": 2}]))
    assert len(saved["objects"]) == 3
