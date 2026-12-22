"""LIGHTS2 root fix: the table owner's mid-fight light is one recorded fight event, not a side file.

The lead's four required tests come first (a replay/verify parity test, the indoor_level test, the GM-only test, and the
no-file-changed test). The remaining tests pin each F7 defect that the side file caused, so none can return.
"""


from combat.lighting import ambient
from combat.match_ambient import AMBIENT_EVENT
from tests.auto11_service_support import play
from tests.lighting_support import ALLY, FOE, OWNER, ambient_light, fight, light, map_document

DAY = ambient_light("day")
DARKVISION = [{"sense": "darkvision", "range_ft": 60}]
POSITIONS = {OWNER: {"x": 2, "y": 2}, ALLY: {"x": 3, "y": 2}, FOE: {"x": 9, "y": 2}}


def _event_types(engine):
    return [getattr(event, "event_type", None) or event.get("event_type") for event in engine.events]


# Lead test 1: set night mid-fight, save, reload, and replay/verify give the identical state hash.
def test_a_mid_fight_night_is_one_recorded_event_that_replays_to_the_same_state(tmp_path):
    document = map_document(20, 12, ambient=DAY, lights=[light(8, 6)])
    combat, table, mid = fight(tmp_path, document, senses=[], ally_senses=DARKVISION, positions=POSITIONS)
    play(table, mid, table.state(mid)["menu"]["end_turn"], answer=None)
    before = combat._load_session(mid).engine.events[:]
    table.set_match_ambient(mid, {"time_of_day": "night"})

    engine = combat._load_session(mid).engine
    assert _event_types(engine)[len(before):] == [AMBIENT_EVENT], "the change must be the one new recorded event"
    assert engine.state.ambient_override == {"time_of_day": "night"}
    assert ambient(engine)["time_of_day"] == "night"

    live = engine.state.model_dump(mode="json")
    reloaded = type(combat)(combat.source_root, combat.userdata_root)._load_session(mid)
    assert reloaded.engine.state.model_dump(mode="json") == live, "a cold reload must rebuild the same state"
    assert reloaded.verify()["status"] == "PASS"
    assert reloaded.mechanical.replay()["status"] == "PASS"
    assert combat.verify(mid)["status"] == combat.replay(mid)["status"] == "PASS"


# Lead test 2: an arena with indoor_level keeps roofed squares at that level after a GM sets only time_of_day.
def test_setting_only_the_time_keeps_the_arena_indoor_level(tmp_path):
    document = map_document(20, 12, ambient=ambient_light("day", indoor_level="dark"), lights=[light(8, 6)])
    combat, table, mid = fight(tmp_path, document)
    assert ambient(combat._load_session(mid).engine)["indoor_level"] == 0

    table.set_match_ambient(mid, {"time_of_day": "night"})

    engine = combat._load_session(mid).engine
    assert ambient(engine)["indoor_level"] == 0, "the authored indoor level must survive a time-only change"
    assert ambient(engine)["time_of_day"] == "night"
