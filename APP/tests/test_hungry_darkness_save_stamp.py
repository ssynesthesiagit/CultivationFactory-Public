"""Hungry Darkness: \"A yfmirssw ylhb ftraeh the fobu for the bvman twpr on a turn or ugfsfu its turn vfnvdv upnmd a
Cpcaevdkrkcn hydhoi lfrda ... A creature may take this damage only once per round.\"

A save that succeeds deals no damage, so it must not spend the round's damage limit (a later turn this round may still
hurt the creature). The save itself is once per turn, so a second entry the same turn gets no second save. A damage-free
per-round row keeps its once-per-round limit. Each save is driven through ``zones._run`` with ``typed_executor.run_effects``
replaced by a scripted result, so no dice decide the outcome.

Self-contained and keyed only on record ids (the public copy scrambles printed names, so nothing here matches one):
the sheet owns the family ids below, the two-talent shape is found in the compiled catalog by its ``shape_talents``,
and the base activation by its parent id.
"""

from pathlib import Path

from combat import typed_executor, zones
from combat.factory_compiler import compile_character
from combat.gate2_runtime_content import AN
from combat.gate2_runtime_models import ActionIntent
from combat.gate4_engine import Gate4ControllerEngine

ROOT = Path(__file__).resolve().parents[1]
ME = "actor:factory.nightshade"
BASE = "DARK_BASE_DARKNESS"
PURE = "TAL_DARK_PURE_DARKNESS"
PITCH = "TAL_DARK_PITCH_BLACK"
HUNGRY = "TAL_DARK_HUNGRY_DARKNESS"

SHEET = {
    "identity": {"proficiency_bonus": 4, "cultivation_level": 10, "path": "Qi Cultivation", "key_ability": "CON"},
    "ability_scores_and_statistics": {
        "abilities": [{"ability": a, "score": 14, "modifier": 2} for a in ("STR", "DEX", "CON", "INT", "WIS", "CHA")],
        "primary_resource": {"name": "Qi", "maximum": 30}, "armor_class": {"base_value": 14}, "hit_points": {"maximum": 60},
        "speed": {"walking_ft": 30}, "technique_save_dc": 30, "technique_attack_bonus": 8,
    },
    "spheres_and_talents": {"sphere_record_ids": ["tianxia.sphere.dark"],
                            "learned_talent_record_ids": [BASE, PURE, PITCH, HUNGRY]},
}


def _fight() -> Gate4ControllerEngine:
    engine = Gate4ControllerEngine(ROOT, match_seed="DARK", typed_bundles=(compile_character(SHEET, actor_id=ME),),
                                   roster_setup={"primary_actor_ids": [ME, AN], "team_by_actor": {ME: "team:a", AN: "team:b"},
                                                 "starting_positions": {ME: {"x": 3, "y": 6}, AN: {"x": 10, "y": 6}}})
    engine.state.current_slot_index = engine.state.initiative_order.index(ME)
    engine.state.current_actor_id = ME
    engine._system_start_turn()
    return engine


def _do(engine, source_definition_id, at=None):
    candidate = next(c for c in engine.legal_candidates() if c.source_definition_id == source_definition_id
                     and (at is None or (c.destination is not None and (c.destination.x, c.destination.y) == at)))
    engine.execute_intent(ActionIntent(intent_id=source_definition_id, decision_id=candidate.decision_id,
                                       candidate_id=candidate.candidate_id, state_version=candidate.state_version,
                                       actor_id=ME, target_ids=candidate.target_ids, destination=candidate.destination,
                                       option_ids=candidate.option_ids))


def _shape(engine, talents):
    """Run the catalog's shape choice carrying exactly ``talents`` (its shape_talents), never its printed label."""
    row = next(action for action in engine.action_catalog.values()
               if list((action.parameters or {}).get("shape_talents") or []) == talents)
    _do(engine, row.source_definition_id)


def _darkness_action_id(engine):
    """The Darkness activation itself: the plain base action, not a toggle or an augmented variant of it."""
    return next(action.source_definition_id for action in engine.action_catalog.values()
                if (action.parameters.get("typed") or {}).get("source") == BASE
                and not action.source_definition_id.split(".")[-1].startswith("toggle")
                and "#" not in action.source_definition_id.split(".")[-1])


def _setup(engine):
    """Choose the PURE + HUNGRY shape, then place the base area on AN; return its zone and the foe."""
    _shape(engine, [PURE, HUNGRY])
    _do(engine, _darkness_action_id(engine), at=(10, 6))  # the shaped area itself: shaping alone creates no zone
    zone = next(zone for zone in zones.typed_zones(engine) if zone.source_definition_id != "system:battlefield.terrain")
    return zone, engine.state.actors[AN]


def _hungry_trigger(zone):
    return next(trigger for trigger in zone.trigger_profile.get("triggers") or []
                if trigger.get("damage_once") and trigger.get("id") == HUNGRY)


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
    zone, foe = _setup(engine)
    trigger = _hungry_trigger(zone)
    calls = _scripted_saves(monkeypatch, engine, [False, True])

    zones._run(engine, zone, foe, trigger, "enter")  # the first save succeeds: no damage
    assert calls == [False]
    _next_turn(engine)
    zones._run(engine, zone, foe, trigger, "start")  # the foe starts its own turn inside: a second save, which fails
    assert calls == [False, True]


def test_a_second_entry_the_same_turn_after_a_successful_save_gets_no_second_save(monkeypatch):
    engine = _fight()
    zone, foe = _setup(engine)
    trigger = _hungry_trigger(zone)
    calls = _scripted_saves(monkeypatch, engine, [False, True])

    zones._run(engine, zone, foe, trigger, "enter")  # saves, then leaves and re-enters within the same turn
    zones._run(engine, zone, foe, trigger, "enter")
    assert calls == [False]


def test_damage_taken_this_round_keeps_the_limit_for_later_turns(monkeypatch):
    engine = _fight()
    zone, foe = _setup(engine)
    trigger = _hungry_trigger(zone)
    calls = _scripted_saves(monkeypatch, engine, [True, True])

    zones._run(engine, zone, foe, trigger, "enter")  # the save fails: damage is committed
    assert calls == [True]
    _next_turn(engine)
    zones._run(engine, zone, foe, trigger, "start")  # negative control: the round's damage limit holds, no second save
    assert calls == [True]


def test_a_damage_free_per_round_row_keeps_its_once_per_round_limit(monkeypatch):
    engine = _fight()
    zone, foe = _setup(engine)
    plain = {key: value for key, value in _hungry_trigger(zone).items() if key != "damage_once"}
    calls = _scripted_saves(monkeypatch, engine, [False, False])

    zones._run(engine, zone, foe, plain, "enter")  # a successful save is still a use of a per-round row
    assert calls == [False]
    _next_turn(engine)
    zones._run(engine, zone, foe, plain, "start")  # the row stays spent for the round
    assert calls == [False]
