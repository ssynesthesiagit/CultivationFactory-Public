"""Named on-hit effects retain their source across table commit and disk reload."""
from combat.history_feed import format_history_feed
from combat.gate4_engine import Gate4ControllerEngine
from tests.test_p4_void_needle import cast


def test_hit_riders_have_named_sources_after_table_reload(tmp_path, monkeypatch):
    # Reproduce the playtest's Advantage qualification; resolve the actual Exploit/save normally.
    monkeypatch.setattr(Gate4ControllerEngine, "_attack_mode", lambda *args, **kwargs: "ADVANTAGE")
    events, _, after = cast(tmp_path, monkeypatch, "Empty Vitality", hidden=True, ruin=True)
    rolls = [e["payload"].get("display_source_id", e["source_definition_id"]) for e in events if e["event_type"] == "DAMAGE_ROLLED"]
    assert any("second_ruin_form_black_palm_vessel" in source for source in rolls)
    assert "passive:tianxia.talent.void.nullifying_strikes_barrier_erasure_spell_consumption#nullifying_strike" in rolls
    saves = [e for e in events if e["event_type"] == "SAVE_ROLLED"]
    assert [e["source_definition_id"] for e in saves] == [
        "passive:tianxia.talent.void.nullifying_strikes_barrier_erasure_spell_consumption#nullifying_strike"]
    feed = format_history_feed(events, [], post_state=after, definition_names={},
                               actor_names={key: actor["display_name"] for key, actor in after["actors"].items()})
    assert any("save against Nullifying Strike" in e["summary"] for e in feed)
    assert any("Second Ruin Form" in e["summary"] and "damage against" in e["summary"] for e in feed)
    assert not any("Not automated" in e["summary"] and "Second Ruin Form" in e["summary"] for e in feed)
    assert not any("Not automated" in e["summary"] and "Open the Gate" in e["summary"] for e in feed)
    assert any("Centerline Impact dealt 4 bludgeoning" in e["summary"] for e in feed)
    centerline = next(e for e in events if e["event_type"] == "DAMAGE_COMMITTED"
                      and e["payload"].get("damage_label") == "Centerline Impact")
    assert centerline["source_definition_id"] == next(e["source_definition_id"] for e in events if e["event_type"] == "ATTACK_ROLLED")  # part of the strike
    assert any("Breaking Knuckle dealt 4 bludgeoning" in e["summary"] for e in feed)
    assert not any("triggered Factory" in e["summary"] and "applies Exploit" in e["summary"] for e in feed)


def test_legacy_complete_prose_marks_and_zone_names():
    events = [
        {"event_type": "PASSIVE_TRIGGERED", "payload": {"trigger": "Tabik applies Exploit: Chest Strike to Spirit."}},
        {"event_type": "CONDITION_APPLIED", "payload": {"condition_id": "condition:typed.mark.opened.actor:factory.tabik",
                                                        "expires_on": "END_OF_MARKER_NEXT_TURN"}},
        {"event_type": "ZONE_CREATED", "payload": {"zone": {"trigger_profile": {"name": "Elbow in the Door: difficult terrain for Spirit"}}}},
    ]
    for seq, event in enumerate(events, 1):
        event.update(sequence=seq, actor_id="tabik", target_ids=["spirit"], source_definition_id="attack")
    feed = format_history_feed(events, [], post_state={"actors": {}},
                               actor_names={"tabik": "Tabik", "spirit": "Spirit"}, definition_names={})
    assert feed[0]["summary"] == "Tabik applies Exploit: Chest Strike to Spirit."
    assert "placed the Opened mark on Spirit" in feed[1]["summary"]
    assert "Actor:Factory" not in feed[1]["summary"]
    assert "Elbow in the Door: difficult terrain for Spirit" in feed[2]["summary"]
