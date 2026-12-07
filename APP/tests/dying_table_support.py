"""Dying-rules table harness copied from the moved test_sol113_dying_table donor.

Only the spine test_down1_downed_fight uses: deterministic death-save dice,
the turn-2 blow, the defeated-side ally defeat and the follow-up hit. The
donor's spirit/harvest/terminal-zone branches stay retired.
Also provides ROOT (the donor re-exported tests.test_factory_live_match.ROOT,
which lives in APP).
"""
from combat.ext import d20_rewrite, life_state
from combat.gate4_engine import Gate4ControllerEngine
from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.tabletop_service import TabletopService
from tests.test_factory_live_match import ROOT, _install


def fight(tmp_path, monkeypatch, *, rolls=(12, 12, 12), followup=None, excess=1,
          defeated_side=False, recovery=False):
    for name in ("sol113-left", "sol113-right", "sol113-ally"):
        _install(tmp_path, name)
    target_id = FACTORY_ACTOR_PREFIX + "sol113-left"
    foe_id = FACTORY_ACTOR_PREFIX + "sol113-right"
    service = CombatService(ROOT, tmp_path)

    def blow(engine, actor):
        if recovery and actor.entity_id == target_id and actor.turns_started == 1:
            engine._apply_condition(engine.state.actors[target_id], life_state.RECOVERY, "test:recovery", target_id,
                                    expires_on="UNTIL_REMOVED",
                                    data={"round": 10, "slot": 0, "label": "Scheduled recovery"})
        if actor.entity_id == target_id and actor.turns_started == 2:
            engine._commit_damage(actor, actor.current_hp + excess, "FIRE", "test:eruption", foe_id, None, reaction_depth=0)
            if defeated_side:
                engine._defeat(engine.state.actors[FACTORY_ACTOR_PREFIX + "sol113-ally"], "test:ally_defeat", final=True)
        target = engine.state.actors.get(target_id)
        if (followup and actor.entity_id != target_id and target is not None and target.life_state == "DYING"
                and not any(e.source_definition_id == "test:followup" for e in engine.events)):
            engine._commit_damage(target, 4, "FIRE", "test:followup", foe_id, None, reaction_depth=0)

    real_append = Gate4ControllerEngine._append_event
    def appended(engine, event_type, *args, **kwargs):
        result = real_append(engine, event_type, *args, **kwargs)
        if event_type == "TURN_STARTED":
            blow(engine, engine.state.actors[kwargs.get("actor_id") or engine.state.current_actor_id])
        return result
    monkeypatch.setattr(Gate4ControllerEngine, "_append_event", appended)

    def death_die(engine, roll, intent):
        if roll.reason == "SAVE:death" and roll.actor_id == target_id:
            turn = engine.state.actors[target_id].turns_started
            return {"source_id": "test:death_die", "operation": "replace", "natural_result": rolls[min(max(0, turn - 3), len(rolls)-1)]}
        return None
    monkeypatch.setattr(d20_rewrite, "rewrite", death_die)
    service.tabletop_maps.save({"map_id": "sol113", "display_name": "Dying rules test", "width_squares": 8, "height_squares": 8,
        "scale": 100, "walls": [], "starts": {"team1": [[1, 1], [1, 2]], "team2": [[2, 1]]}})
    view = service.create_factory_match(project_ids=["sol113-left", "sol113-ally"], opponent_actor_ids=[foe_id],
        control_modes={target_id: "MANUAL", foe_id: "MANUAL", FACTORY_ACTOR_PREFIX + "sol113-ally": "MANUAL"},
        arena_id="battlefield:map.sol113", match_seed="SOL113-TABLE", maximum_rounds=15)
    return service, TabletopService(service, tmp_path), view["match_id"], target_id


def advance(table, mid):
    state = table.state(mid)
    menu = state["menu"]
    if menu["manual"]:
        return table.act(mid, menu["end_turn"], menu["decision_id"], menu["state_version"], state["last_sequence"])["state"]
    return table.auto_step(mid, state["last_sequence"])["state"]


def until_turn(service, table, mid, target_id, turn):
    for _ in range(20):
        actor = service._load_session(mid).engine.state.actors[target_id]
        if actor.turns_started >= turn:
            return table.state(mid)
        advance(table, mid)
    raise AssertionError("target turn never reached")
