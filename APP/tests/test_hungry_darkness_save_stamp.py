"""Hungry Darkness: \"A yfmirssw ylhb ftraeh the fobu for the bvman twpr on a turn or ugfsfu its turn vfnvdv upnmd a
Cpcaevdkrkcn hydhoi lfrda ... A creature may take this damage only once per round.\"

A save that succeeds deals no damage, so it must not spend the round's damage limit (a later turn this round may still
hurt the creature). The save itself is once per turn, so a second entry the same turn gets no second save. A damage-free
per-round row keeps its once-per-round limit. Each save is driven through ``zones._run`` with ``typed_executor.run_effects``
replaced by a scripted result, so no dice decide the outcome.
"""
from combat import typed_executor, zones
from combat.gate2_runtime_content import AN
from tests.test_darkness_and_stealth import ME, _do, _fight

HUNGRY = "Shape Darkness: Pure Darkness + Hungry Darkness"


def _darkness(engine):
    return next(zone for zone in zones.typed_zones(engine) if zone.source_definition_id != "system:battlefield.terrain")


def _hungry_trigger(zone):
    return next(trigger for trigger in zone.trigger_profile.get("triggers") or [] if trigger.get("damage_once"))


def _scripted_saves(monkeypatch, engine, results):
    """One entry per save: True when the save fails and the damage is committed, False when it succeeds."""
    calls = []

    def run_effects(ctx, effects):
        failed = results[len(calls)]
        calls.append(failed)
        if failed:
            engine._append_event("DAMAGE_COMMITTED", "test:hungry_darkness", actor_id=ME, target_ids=(AN,), payload={})

    monkeypatch.setattr(typed_executor, "run_effects", run_effects)
    return calls


def _next_turn(engine):
    engine.state.current_slot_index += 1  # a different turn's key within the same round


def test_a_successful_save_leaves_the_round_damage_for_a_later_turn(monkeypatch):
    engine = _fight()
    _do(engine, HUNGRY)
    _do(engine, "Darkness", at=(10, 6))  # the shaped area itself: shaping alone creates no zone
    zone, foe = _darkness(engine), engine.state.actors[AN]
    trigger = _hungry_trigger(zone)
    calls = _scripted_saves(monkeypatch, engine, [False, True])

    zones._run(engine, zone, foe, trigger, "enter")  # the first save succeeds: no damage
    assert calls == [False]
    _next_turn(engine)
    zones._run(engine, zone, foe, trigger, "start")  # the foe starts its own turn inside: a second save, which fails
    assert calls == [False, True]


def test_a_second_entry_the_same_turn_after_a_successful_save_gets_no_second_save(monkeypatch):
    engine = _fight()
    _do(engine, HUNGRY)
    _do(engine, "Darkness", at=(10, 6))  # the shaped area itself: shaping alone creates no zone
    zone, foe = _darkness(engine), engine.state.actors[AN]
    trigger = _hungry_trigger(zone)
    calls = _scripted_saves(monkeypatch, engine, [False, True])

    zones._run(engine, zone, foe, trigger, "enter")  # saves, then leaves and re-enters within the same turn
    zones._run(engine, zone, foe, trigger, "enter")
    assert calls == [False]


def test_damage_taken_this_round_keeps_the_limit_for_later_turns(monkeypatch):
    engine = _fight()
    _do(engine, HUNGRY)
    _do(engine, "Darkness", at=(10, 6))  # the shaped area itself: shaping alone creates no zone
    zone, foe = _darkness(engine), engine.state.actors[AN]
    trigger = _hungry_trigger(zone)
    calls = _scripted_saves(monkeypatch, engine, [True, True])

    zones._run(engine, zone, foe, trigger, "enter")  # the save fails: damage is committed
    assert calls == [True]
    _next_turn(engine)
    zones._run(engine, zone, foe, trigger, "start")  # negative control: the round's damage limit holds, no second save
    assert calls == [True]


def test_a_damage_free_per_round_row_keeps_its_once_per_round_limit(monkeypatch):
    engine = _fight()
    _do(engine, HUNGRY)
    _do(engine, "Darkness", at=(10, 6))  # the shaped area itself: shaping alone creates no zone
    zone, foe = _darkness(engine), engine.state.actors[AN]
    plain = {key: value for key, value in _hungry_trigger(zone).items() if key != "damage_once"}
    calls = _scripted_saves(monkeypatch, engine, [False, False])

    zones._run(engine, zone, foe, plain, "enter")  # a successful save is still a use of a per-round row
    assert calls == [False]
    _next_turn(engine)
    zones._run(engine, zone, foe, plain, "start")  # the row stays spent for the round
    assert calls == [False]
