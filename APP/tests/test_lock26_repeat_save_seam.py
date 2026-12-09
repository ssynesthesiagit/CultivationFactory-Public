"""Lock round 26 item 3: the general native repeat-save resolution seam (Dreams finding 2), through
CombatService, persisted execute_intent, cold reload and mechanical replay.

Minimal test hooks stand in for a plug-in such as Lucid Escape (auto/dreams); no ability ID enters core.
"""
from contextlib import contextmanager

import pytest

from types import SimpleNamespace

from combat.ext import repeat_saves
from combat.gate2_runtime_models import ActionDefinition
from combat.typed_executor import Context
from tests.test_auto_docket import ME
from tests.test_lock26_movement_concentration_seams import _execute, _match
from tests import athletics_sweep_support as sweep
from tests.test_lock_choices import install

CONDITION = "condition:typed.frightened"


def _actions(info):
    return [ActionDefinition(source_definition_id="action:test.lock26.dread", display_name="Lock26 Dread",
        owner_id=info["actor_id"], economy="NONE", resolution_kind="TYPED", target_kind="SELF",
        parameters={"typed": {"source": "test:lock26.dread", "numbers": {**info["numbers"], "save_dc": 30},
            "duration": {"kind": "rounds", "amount": 10},
            "effects": [{"type": "condition", "condition": "frightened", "applies_to": "self",
                         "repeat_save": {"ability": "WIS", "when": "end"}}]}})]


def _setup(tmp_path, monkeypatch, failed, scope=None):
    install(monkeypatch, "compile_actions", _actions)
    install(monkeypatch, "repeat_save_failed", failed)
    if scope is not None:
        install(monkeypatch, "repeat_save_scope", scope)
    mid, session = _match(tmp_path, "LOCK26-REPEAT")
    session = _execute(tmp_path, mid, lambda c: c.source_definition_id == "action:test.lock26.dread")
    me = session.engine.state.actors[ME]
    [row] = [c for c in me.conditions.values() if c.condition_id == CONDITION]
    assert row.data["repeat_save"]["dc"] == 30  # WIS +2 cannot reach DC 30: the native save fails
    return mid, row.instance_id


def test_failed_repeat_save_can_be_settled_as_success_with_deferred_results_after_removal(tmp_path, monkeypatch):
    seen, order = [], []

    def failed(engine, resolution):
        seen.append({k: resolution[k] for k in ("holder_id", "instance_id", "condition_id", "source_definition_id",
                                                 "source_actor_id", "ability", "dc", "named", "checkpoint", "success")})
        seen[-1]["failed_total"] = resolution["roll"].total
        return {"result": "SUCCESS", "settled_by": "test:lock26.rescue"}

    def scope(engine, resolution):
        @contextmanager
        def bounded():
            order.append("enter")
            yield
            # Deferred result: runs after the native exact-instance removal (Lucid's move_after).
            order.append(("exit", resolution["success"], resolution["instance_id"] in engine.state.actors[ME].conditions))
            engine._append_event("PASSIVE_TRIGGERED", "test:lock26.rescue", actor_id=ME, payload={"log": "deferred"})
        return bounded()

    mid, iid = _setup(tmp_path, monkeypatch, failed, scope)
    session = _execute(tmp_path, mid)  # END_TURN: the native end-of-turn repeat save
    assert len(seen) == 1
    assert seen[0] == {"holder_id": ME, "instance_id": iid, "condition_id": CONDITION,
                       "source_definition_id": "action:test.lock26.dread", "source_actor_id": ME, "ability": "WIS",
                       "dc": 30, "named": ("frightened",), "checkpoint": "END_OF_TURN", "success": False,
                       "failed_total": seen[0]["failed_total"]}
    assert seen[0]["failed_total"] < 30
    assert order == ["enter", ("exit", True, False)]
    me = session.engine.state.actors[ME]
    assert iid not in me.conditions
    events = session.engine.events
    removed = next(i for i, e in enumerate(events) if e.event_type == "CONDITION_REMOVED" and e.payload.get("instance_id") == iid)
    applied = next(e.payload["gate3_condition_after"] for e in events
                   if e.event_type == "CONDITION_APPLIED" and e.payload.get("instance_id") == iid)
    assert events[removed].payload == {"instance_id": iid, "condition_id": CONDITION, "checkpoint": "END_OF_TURN",
                                       "repeat_save": True, "settled_by": "test:lock26.rescue",
                                       "gate3_condition_before": applied}
    deferred = next(i for i, e in enumerate(events) if e.source_definition_id == "test:lock26.rescue" and e.event_type == "PASSIVE_TRIGGERED")
    assert deferred > removed
    # The native failed die is preserved, not rewritten.
    assert any(r.actor_id == ME and r.total == seen[0]["failed_total"] for r in session.engine.rolls)


def test_failed_repeat_save_without_an_owner_keeps_the_condition(tmp_path, monkeypatch):
    calls = []
    mid, iid = _setup(tmp_path, monkeypatch, lambda engine, resolution: calls.append(resolution["instance_id"]))
    session = _execute(tmp_path, mid)
    assert calls == [iid]
    # Its 10-round duration outlasts this checkpoint, so only the failed repeat save could have ended it.
    assert not any(e.event_type == "CONDITION_REMOVED" and e.payload.get("instance_id") == iid for e in session.engine.events)
    from combat.gate5_service import CombatService
    from tests.test_auto_docket import ROOT
    cold = CombatService(ROOT, tmp_path)._load_session(mid)  # _execute already cold-loaded and replayed; check again here
    assert cold.engine.state.actors[ME].conditions[iid].condition_id == CONDITION
    assert cold.mechanical.replay()["status"] == "PASS"
    assert cold.engine.state.actors[ME].conditions[iid].condition_id == CONDITION


def test_repeat_save_scope_unwinds_on_errors_and_commits_nothing(tmp_path, monkeypatch):
    order = []

    def scope(engine, resolution):
        @contextmanager
        def bounded():
            order.append("enter")
            try:
                yield
            finally:
                order.append("exit")
        return bounded()

    mid, iid = _setup(tmp_path, monkeypatch, lambda engine, resolution: {"result": "MAYBE"}, scope)
    from combat.gate5_service import CombatService
    from tests.test_auto_docket import ROOT
    before = CombatService(ROOT, tmp_path)._load_session(mid).engine.state.state_version
    with pytest.raises(Exception):
        _execute(tmp_path, mid)
    assert order == ["enter", "exit"]
    cold = CombatService(ROOT, tmp_path)._load_session(mid)
    assert cold.engine.state.state_version == before and iid in cold.engine.state.actors[ME].conditions
    assert cold.mechanical.replay()["status"] == "PASS"


# Repeat-save rows by ability id (typed through the general executor; SECONDPASS1F4).
EFFECT_FRIGHTENED = {"type": "repeat_save", "conditions": ["frightened"], "count": "pb"}
ADVANTAGE_ON_POISON = {"type": "advantage", "roll_target": {"kind": "save", "next": True, "against": ["poisoned"]}}
REPEAT_POISON = {"type": "repeat_save", "applies_to": "self", "conditions": ["poisoned"], "count": "1"}


def _rows(node, kind):
    if isinstance(node, dict):
        if node.get("type") == kind:
            yield node
        for value in node.values():
            yield from _rows(value, kind)
    elif isinstance(node, list):
        for value in node:
            yield from _rows(value, kind)


def _row(mechanic_id):
    return next(_rows(sweep._mechanics()[mechanic_id], "repeat_save"))


def _poisoned(engine, dc):
    """A Poisoned condition on the caster that remembers the save it came from (as a real effect does)."""
    me = engine.state.actors[sweep.ME]
    engine._apply_condition(me, "condition:typed.poisoned", "test:poison", sweep.AN, expires_on="UNTIL_REMOVED",
                            data={"origin_save": {"ability": "CON", "dc": dc}})
    return me, next(i for i, c in me.conditions.items() if c.condition_id == "condition:typed.poisoned")


def _ally_frightened(engine, dc):
    """AN joins ME's team and bears a Frightened that remembers its save (as a real effect does)."""
    ally = engine.state.actors[sweep.AN]
    ally.team_id = engine.state.actors[sweep.ME].team_id
    engine._apply_condition(ally, "condition:typed.frightened", "test:fright", sweep.ME, expires_on="UNTIL_REMOVED",
                            data={"origin_save": {"ability": "WIS", "dc": dc}})
    return ally


def _repeat_from(engine, effect, *, target, zone):
    """Run one repeat_save as an ability aimed at target, or as a zone trigger on target when zone is True."""
    me = engine.state.actors[sweep.ME]
    action = next(iter(engine.action_catalog.values()))
    cache = {"_delayed_zone": object()} if zone else {}
    ctx = Context(engine, me, action, None, {"numbers": {"pb": 4, "save_dc": 10}, "effects": [effect]}, [target], target, cache)
    before = len(engine.events)
    repeat_saves.repeat_save(ctx, effect)
    return [e for e in engine.events[before:] if e.event_type == "SAVE_ROLLED"]


def _action(*effects):
    return SimpleNamespace(display_name="Test ability", range_ft=30, parameters={"typed": {"effects": list(effects)}})


def test_antidote_pill_repeats_one_poisoned_save_and_ends_it_on_success():
    effect = _row("TAL_ALCHEMY_ANTIDOTE_PILL")
    assert effect["conditions"] == ["poisoned"]
    engine = sweep._engine(sweep._bundle("", [], sweep.BOW_KIT))
    me, iid = _poisoned(engine, -100)  # a DC no die can miss
    assert len(_repeat_from(engine, effect, target=me, zone=False)) == 1  # repeated exactly once
    assert iid not in me.conditions


def test_antidote_pill_failed_repeat_keeps_the_condition():
    effect = _row("TAL_ALCHEMY_ANTIDOTE_PILL")
    engine = sweep._engine(sweep._bundle("", [], sweep.BOW_KIT))
    me, iid = _poisoned(engine, 1000)  # a DC no die can reach
    assert len(_repeat_from(engine, effect, target=me, zone=False)) == 1
    assert iid in me.conditions


def test_field_formula_repeat_save_is_rolled_with_advantage():
    effect = _row("ALCHEMY_BASE_FIELD_FORMULA")
    assert effect["advantage"] is True and "poisoned" in effect["conditions"]
    engine = sweep._engine(sweep._bundle("", [], sweep.BOW_KIT))
    me, _ = _poisoned(engine, -100)
    rolls = _repeat_from(engine, effect, target=me, zone=False)
    assert len(rolls) == 1 and rolls[0].payload.get("mode") == "ADVANTAGE"


def test_control_an_ordinary_ability_repeats_for_an_ally_in_range():
    engine = sweep._engine(sweep._bundle("", [], sweep.BOW_KIT))  # AN starts close to ME
    _ally_frightened(engine, -100)
    assert len(_repeat_from(engine, EFFECT_FRIGHTENED, target=engine.state.actors[sweep.ME], zone=False)) == 1


def test_zone_repeat_never_reaches_an_ally_the_area_did_not_choose():
    engine = sweep._engine(sweep._bundle("", [], sweep.BOW_KIT), foe_at=(40, 40))  # AN far outside the area
    ally = _ally_frightened(engine, -100)
    assert _repeat_from(engine, EFFECT_FRIGHTENED, target=engine.state.actors[sweep.ME], zone=True) == []
    assert any(c.condition_id.endswith("frightened") for c in ally.conditions.values())  # untouched
    assert len(_repeat_from(engine, EFFECT_FRIGHTENED, target=ally, zone=True)) == 1  # the creature the area chose


def test_an_action_with_other_effects_stays_offered_when_nothing_can_repeat():
    engine = sweep._engine(sweep._bundle("", [], sweep.BOW_KIT))
    me = engine.state.actors[sweep.ME]
    candidate = SimpleNamespace(target_ids=(sweep.ME,))  # nothing poisoned
    assert repeat_saves.bell_candidate(engine, me, candidate, _action(ADVANTAGE_ON_POISON, REPEAT_POISON)) is None
    assert repeat_saves.bell_candidate(engine, me, candidate, _action(REPEAT_POISON)) is False
