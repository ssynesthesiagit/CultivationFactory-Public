"""Sanctuary's start trigger uses the real three-dimensional Ward volume."""
import pytest

from combat.spatial_areas import zone_contains
from tests.r1i_service_support import FOE, OWNER, SECOND, candidate, fixture, reload
from tests.test_auto2_protection import LABEL, TALENTS, active_ward, add_setup, conditions, seal, to_actor


def _flight(bundles):
    ally = next(bundle for bundle in bundles if bundle["actor_id"] == SECOND)
    add_setup(ally, "Setup flight", [
        {"type": "general_flight", "speed_ft": 30, "hover": True, "applies_to": "self", "duration": {"kind": "minutes", "amount": 1}},
    ])
    add_setup(ally, "Setup fear", [
        {"type": "condition", "condition": "frightened", "applies_to": "self", "duration": "one_minute"},
    ])
    seal(ally)


@pytest.mark.parametrize("z, inside", [(1, True), (5, False)])
def test_sanctuary_start_uses_ward_volume(tmp_path, z, inside):
    # Keep the foe distant so flight provokes nothing and measures only the Ward.
    combat, table, mid, _, commit = fixture(tmp_path, TALENTS, allies=[SECOND], wide=True,
                                            positions={OWNER: {"x": 3, "y": 6}, FOE: {"x": 12, "y": 6}, SECOND: {"x": 5, "y": 6}},
                                            bundle_transform=_flight, seed="SANCTUARY-VOLUME")
    commit(candidate(table, mid, LABEL))
    to_actor(table, mid, commit, SECOND)
    # The ally started on the ground inside the Ward. Leaving does not
    # take away temporary hit points already granted (Protection Bible, line 95).
    engine = reload(tmp_path, mid)
    ward = active_ward(engine)
    assert engine.state.actors[SECOND].temporary_hp == 4
    commit(candidate(table, mid, "Setup flight"))
    commit(next(row["candidate_id"] for row in table.state(mid)["menu"]["moves"]
                if row["destination"] == {"x": 5, "y": 6, "z": z}))
    assert reload(tmp_path, mid).state.actors[SECOND].temporary_hp == 4
    commit(candidate(table, mid, "Setup fear"))

    engine = reload(tmp_path, mid)
    ally = engine.state.actors[SECOND]
    assert ally.position.z == z and "frightened" in conditions(engine, SECOND)
    assert zone_contains(engine, ally, ward) == inside
    # A flat footprint check would miss the ally at both heights.
    assert not engine._footprint_intersects(ally, ward.affected_cells)
    sequence = engine.state.event_sequence
    commit(table.state(mid)["menu"]["end_turn"])
    to_actor(table, mid, commit, SECOND)
    engine = reload(tmp_path, mid)
    assert ("frightened" not in conditions(engine, SECOND)) == inside
    assert engine.state.actors[SECOND].temporary_hp == 4
    starts = [e for e in engine.events if e.sequence > sequence and e.event_type == "PASSIVE_TRIGGERED"
              and e.payload.get("zone_id") == ward.zone_id and e.payload.get("moment") == "start"
              and SECOND in e.target_ids]
    assert len(starts) == int(inside)
