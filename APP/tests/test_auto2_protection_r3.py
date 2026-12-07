"""Deferred mounted entry uses where the rider landed, not where they fell."""
from combat.ext import mounts
from combat.gate2_runtime_models import Position
from combat.spatial_areas import zone_contains
from tests.placement_support import square_candidate
from tests.r10_fixup_support import fixed_dice
from tests.r1i_service_support import FOE, OWNER, SECOND, candidate, fixture, reload
from tests.test_auto2_protection import LABEL, TALENTS, active_ward, add_setup, conditions, seal, to_actor


def _ongoing_push(bundles):
    rider = next(bundle for bundle in bundles if bundle["actor_id"] == OWNER)
    add_setup(rider, "Setup ongoing pull", [
        {"type": "ongoing", "condition": "setup_current", "applies_to": "self", "duration": "one_minute",
         "turn_start_effects": [{"type": "forced_movement", "direction": "toward", "distance_ft": 5, "applies_to": "target"}]},
    ])
    seal(rider)


def test_sanctuary_cleanses_at_deferred_overrun_entry(tmp_path, monkeypatch):
    combat, table, mid, _, commit = fixture(tmp_path,
        ["BEASTMASTERY_BASE_RIDER_PACKAGE", "TAL_BEASTMASTERY_RUN_DOWN"],
        foe_talents=["TAL_GRAVITY_CRUSHING_FIELD"], second_talents=TALENTS, allies=[SECOND], wide=True,
        bundle_transform=_ongoing_push, positions={OWNER: {"x": 2, "y": 11}, FOE: {"x": 4, "y": 11}, SECOND: {"x": 7, "y": 7}},
        seed="A2PROTECTIr3-deferred")
    to_actor(table, mid, commit, SECOND)
    commit(candidate(table, mid, LABEL))
    to_actor(table, mid, commit, FOE)
    commit(square_candidate(table, mid, "Crushing Field", (6, 10)))
    to_actor(table, mid, commit, OWNER)
    commit(candidate(table, mid, "Setup ongoing pull"))
    engine = reload(tmp_path, mid)
    zone = active_ward(engine, SECOND)
    mount_id = mounts.mount_of(engine, engine.state.actors[OWNER]).entity_id
    assert not zone_contains(engine, engine.state.actors[OWNER], zone)
    assert "setup_current" in conditions(engine, OWNER)

    fixed_dice(monkeypatch, [19, 1] + [1] * 100)
    commit(candidate(table, mid, "Mount: Overrun (Action)", FOE))
    engine = reload(tmp_path, mid)
    rider = engine.state.actors[OWNER]
    charge = next(e for e in engine.events if e.event_type == "MOVEMENT_COMMITTED" and e.actor_id == OWNER and e.payload.get("overrun"))
    fall = next(e for e in engine.events if e.event_type == "MOVEMENT_COMMITTED" and e.actor_id == OWNER and e.payload.get("thrown_from") == mount_id)
    assert zone_contains(engine, rider, zone, at=Position(**charge.payload["destination"]))
    assert not zone_contains(engine, rider, zone)
    assert rider.position.model_dump(mode="json") == fall.payload["destination"]
    assert fall.payload["forced"] is True and fall.payload["path"][0] == charge.payload["destination"]
    assert mounts.mount_of(engine, rider) is None
    assert "setup_current" not in conditions(engine, OWNER)
    assert any(e.event_type == "PASSIVE_TRIGGERED" and e.payload.get("zone_id") == zone.zone_id
               and e.payload.get("moment") == "enter" and OWNER in e.target_ids for e in engine.events)
