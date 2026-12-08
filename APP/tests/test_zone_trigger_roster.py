"""Zone trigger recipient rosters: reviewed authority data vs compiler policy.

A compiled zone trigger always carries a ``who`` policy. When reviewed authority
states a roster, the compiler also keeps it in the separate ``roster`` key. The
delayed-area recipient seam must honour only that reviewed roster: a compiler's
enemies-only fallback is eligibility policy, not a declaration that a printed
"each creature" packet is hostile-only. The tests build a synthetic compiled
zone (through ``_zone_spec``) so both paths are exercised at the engine/table
level, including a real table commit and reload.
"""

import copy
import json

import pytest

from combat import area_recipient_rules, typed_executor, zones
from combat.factory_compiler import _zone_spec
from combat.gate2_runtime_models import ActionDefinition, EconomyKind, Position
from combat.gate5_service import CombatService
from tests.h1_support import ALLY, FOE, ME, ROOT, duel
from tests.h48_table_support import OWNER as TABLE_OWNER, fixture
from tests.menu_identity import action_group

HOLD = "system:combat.hold_position"


def on_hold(monkeypatch, callback):
    from combat.gate4_engine import Gate4ControllerEngine

    original = Gate4ControllerEngine._append_event

    def run(engine, event_type, *args, **kwargs):
        result = original(engine, event_type, *args, **kwargs)
        if event_type == "HOLD_POSITION_COMMITTED":
            callback(engine)
        return result

    monkeypatch.setattr(Gate4ControllerEngine, "_append_event", run)

SOURCE_PRINTED = "system:test.zone_printed_each_creature"
SOURCE_REVIEWED = "system:test.zone_reviewed_any"
SAVE = {"type": "save", "ability": "con", "applies_to": "target",
        "on_fail": [{"type": "condition", "condition": "prone", "applies_to": "target"}], "on_success": []}


def _compiled(owner_id, source, *, reviewed_roster=None):
    """One compiled zone whose action prints "each creature" in its area."""
    trigger = {"on": ["enter"], "effects": [copy.deepcopy(SAVE)]}
    if reviewed_roster:
        trigger["who"] = reviewed_roster  # authority data declares a roster
    typed = {"source": source, "sphere": "test",
             "area": {"shape": "emanation", "size_ft": 10, "explicit_harmful_recipients": "every_creature"},
             "duration": {"kind": "minutes", "amount": 1},
             "numbers": {"pb": 4, "cl": 10, "save_dc": 16},
             "effects": [{"type": "zone", "duration": {"kind": "minutes", "amount": 1}, "triggers": [trigger]}]}
    action = ActionDefinition(source_definition_id=source, display_name="Synthetic Field", owner_id=owner_id,
                              economy=EconomyKind.NONE, resolution_kind="TYPED", target_kind="SELF",
                              parameters={"typed": typed})
    mechanic = {"name": "Synthetic Field", "mechanic_id": source,
                "description": ["A creature that enters the area or starts its turn there makes a Constitution saving throw."],
                "effects": typed["effects"]}
    return action, mechanic, typed["numbers"]


def _place(engine, owner_id, source, zone_id, *, reviewed_roster=None):
    """Compile the synthetic zone and put it on the engine's table."""
    action, mechanic, numbers = _compiled(owner_id, source, reviewed_roster=reviewed_roster)
    spec = _zone_spec(action, mechanic, {})
    owner = engine.state.actors[owner_id]
    ctx = typed_executor.Context(engine, owner, action, None, {"numbers": numbers}, [owner], owner, {})
    zone = zones.prospective_zone(ctx, spec, Position(x=owner.position.x, y=owner.position.y), zone_id=zone_id)
    engine.action_catalog[source] = action
    engine.state.zones[zone.zone_id] = zone
    return zone


def _saves(events, source):
    return [event for event in events if event.event_type == "SAVE_ROLLED" and event.source_definition_id == source]


@pytest.mark.parametrize("roster,ruling,ally_takes_it", [
    ("any", "enemies", False),      # an owner ruling narrows a roster-declared zone
    ("hostile", "everyone", True),  # ... or widens it
])
def test_an_owner_ruling_outranks_a_reviewed_roster(tmp_path, monkeypatch, roster, ruling, ally_takes_it):
    """Owner rulings are applied before the reviewed roster, for eligibility and the packet."""
    path = tmp_path / "owner-area-rulings.json"
    path.write_text(json.dumps({"abilities": {SOURCE_REVIEWED: {
        "recipients": ruling, "reason": "Owner test ruling"}}}))
    monkeypatch.setattr(area_recipient_rules, "OVERRIDES", path)
    engine = duel("TAL_ALCHEMY_CALMING_HEART_PILL", ally_mids=[])
    zone = _place(engine, ME, SOURCE_REVIEWED, f"zone:test:ruling-{roster}-{ruling}", reviewed_roster=roster)
    (trigger,) = zone.trigger_profile["triggers"]
    assert trigger["roster"] == roster
    ally = engine.state.actors[ALLY]
    assert zones._applies(engine, zone, ally, trigger) == ally_takes_it
    before = len(engine.events)
    zones.fire_trigger(engine, zone, ally, "enter")
    assert bool(_saves(engine.events[before:], SOURCE_REVIEWED)) is ally_takes_it
    from combat.area_recipients import scoped_area
    packet = scoped_area({"size_ft": 10, "trigger_roster": roster}, [copy.deepcopy(SAVE)],
                         typed={"source": SOURCE_REVIEWED})
    assert packet["harmful_recipient_override"] == ("all" if ally_takes_it else "hostile")


DAMAGING_SAVE = {"type": "save", "ability": "con", "applies_to": "target",
                 "on_fail": [{"type": "damage", "flat": 5, "damage_types": ["force"], "applies_to": "target"}],
                 "on_success": []}
HEALING = {"type": "healing", "flat": 3, "applies_to": "target"}


def test_a_hostile_roster_bounds_the_harm_but_not_a_sibling_benefit():
    """A mixed packet under a reviewed hostile roster harms enemies; its benefit reaches everyone inside.

    ``recipients`` is the roster a packet's non-harmful rows may reach
    (``typed_executor._area_recipient_matches``), while ``harmful_recipients`` is
    the harm. The no-ruling roster branch used to narrow both to "hostile",
    unlike the owner-ruling and unscoped mixed branches, so a healing/buff row in
    the same packet could not reach an ally inside the area.
    """
    from combat.area_recipients import harmful_area_subject_allowed, scoped_area
    from combat.typed_executor import _area_targets

    effects = [copy.deepcopy(DAMAGING_SAVE), copy.deepcopy(HEALING)]
    packet = scoped_area({"size_ft": 10, "trigger_roster": "hostile"}, effects, typed={"source": SOURCE_REVIEWED})
    assert packet["harmful_recipients"] == "hostile"
    assert packet["harmful_recipient_override"] == "hostile"
    assert packet["recipients"] == "all"  # the sibling benefit is not narrowed to enemies
    assert packet["include_self"] is True and packet["exclude_self"] is False

    engine = duel("TAL_ALCHEMY_CALMING_HEART_PILL", ally_mids=[])
    me, ally, foe = (engine.state.actors[ME], engine.state.actors[ALLY], engine.state.actors[FOE])
    members = _area_targets(engine, me, me.position, packet, typed={"effects": effects})
    assert {actor.entity_id for actor in members} >= {ally.entity_id, foe.entity_id}
    # The harm stays enemies-only for the same packet.
    assert harmful_area_subject_allowed(me, ally, packet, DAMAGING_SAVE) is False
    assert harmful_area_subject_allowed(me, foe, packet, DAMAGING_SAVE) is True


def test_a_reviewed_roster_and_a_printed_each_creature_zone_survive_a_table_commit_and_reload(monkeypatch, tmp_path):
    """Both compiled triggers retain their recipient meaning through a journaled table action."""
    combat, table, mid, _send, commit = fixture(tmp_path, ["TAL_ALCHEMY_CALMING_HEART_PILL"], seed="ZONE-ROSTER")

    def create_zones(engine):
        for source, zone_id, roster in ((SOURCE_PRINTED, "zone:test:printed", None),
                                        (SOURCE_REVIEWED, "zone:test:reviewed", "any")):
            zone = _place(engine, TABLE_OWNER, source, zone_id, reviewed_roster=roster)
            engine._append_event("ZONE_CREATED", source, actor_id=TABLE_OWNER,
                                 payload={"zone": zone.model_dump(mode="json")})

    on_hold(monkeypatch, create_zones)
    hold = action_group(table.state(mid)["menu"], HOLD)["options"][0]["candidate_id"]
    assert commit(hold)["status"] == "COMMITTED"
    session = combat._load_session(mid)
    assert session.mechanical.replay()["status"] == "PASS"
    session.mechanical.explicit_snapshot()

    engine = CombatService(ROOT, tmp_path)._load_session(mid).engine
    printed = engine.state.zones["zone:test:printed"]
    reviewed = engine.state.zones["zone:test:reviewed"]
    assert printed.trigger_profile["triggers"][0]["who"] == "hostile"
    assert "roster" not in printed.trigger_profile["triggers"][0]
    assert reviewed.trigger_profile["triggers"][0]["roster"] == "any"
    assert type(reviewed.trigger_profile["triggers"][0]["roster"]) is str  # integers and strings only on the wire

    # A reload rebuilds the action catalog from authority; re-attach the two
    # synthetic rows this test compiled (the zones themselves came back from disk).
    for zone, roster in ((printed, None), (reviewed, "any")):
        action, _mechanic, _numbers = _compiled(zone.owner_id, zone.source_definition_id, reviewed_roster=roster)
        engine.action_catalog[zone.source_definition_id] = action
    ally, owner = engine.state.actors[FOE], engine.state.actors[TABLE_OWNER]
    for zone, target in ((printed, ally), (reviewed, owner)):
        before = len(engine.events)
        trigger = zone.trigger_profile["triggers"][0]
        assert zones._applies(engine, zone, target, trigger)
        zones.fire_trigger(engine, zone, target, "enter")
        assert _saves(engine.events[before:], zone.source_definition_id)
