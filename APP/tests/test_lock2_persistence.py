"""New hooks across the real table preview/commit/reload boundary, using synthetic characters."""
from combat.gate5_service import CombatService, FACTORY_ACTOR_PREFIX
from combat.tabletop_service import TabletopService
from tests.test_factory_live_match import _install, ROOT
from combat.ext import d20_rewrite, redirection
from tests.hold_position_support import on_hold
from combat.prepared_actions import SOURCE, CONDITION
from tests.legacy_fight_support import legacy_zero_hp
from tests.menu_identity import action_group


def table_match(tmp_path):
    for side in ("left", "right"):
        _install(tmp_path, side)
    combat = CombatService(ROOT, tmp_path)
    combat.tabletop_maps.save({"display_name": "Lock2 yard", "width_squares": 12, "height_squares": 8,
        "walls": [], "starts": {"team1": [[3, 4]], "team2": [[4, 4]]}})
    modes = {FACTORY_ACTOR_PREFIX + side: "MANUAL" for side in ("left", "right")}
    view = combat.create_factory_match(project_ids=["left"], opponent_actor_ids=[FACTORY_ACTOR_PREFIX + "right"],
        control_modes=modes, arena_id="battlefield:map.lock2-yard", match_seed="LOCK2-TABLE-READY")
    return combat, TabletopService(combat, tmp_path), view["match_id"]


def act(table, mid, source):
    state = table.state(mid)
    menu = state["menu"]
    if source == "end":
        cid = menu["end_turn"]
    else:
        group = action_group(menu, source)
        cid = group["options"][0]["candidate_id"]
    from tests.iron_fist_support import answering_iron_fist  # an Iron Fist strike's damage-type question (L45)
    return answering_iron_fist(lambda answers: table.act(mid, cid, menu["decision_id"], menu["state_version"],
                                                         state["last_sequence"], answers))()


def next_own_turn(table, mid):
    """End this turn and pass the others until the same fighter acts again.

    Hold Position is once per turn (f985d6783, hunt170), so a test that already arranged the board on this turn's
    Hold takes its next Hold on the fighter's next turn. A fight that ends first says so instead of failing far away
    with a TypeError on a missing menu."""
    menu = table.state(mid)["menu"]
    assert menu, "the fight ended before this fighter could take its next turn"
    actor = menu["actor_id"]
    assert act(table, mid, "end")["status"] == "COMMITTED"
    for _ in range(64):  # bounded: a fight needs a couple of turn ends, never dozens
        menu = table.state(mid)["menu"]
        if menu is None:
            raise AssertionError(f"the fight ended before {actor} acted again")
        if menu["actor_id"] == actor:
            return
        assert act(table, mid, "end")["status"] == "COMMITTED"
    raise AssertionError(f"{actor} never acted again after ending the turn")


def test_prepared_condition_expires_at_own_turn_start_and_replays(monkeypatch, tmp_path):
    # Ready declarations are no longer generated (STRIPALL); the surviving
    # contract is that a held prepared condition expires on its holder's turn.
    combat, table, mid = table_match(tmp_path)
    actor_id = table.state(mid)["menu"]["actor_id"]
    engine = combat._load_session(mid).engine
    engine._apply_condition(engine.state.actors[actor_id], CONDITION, SOURCE, actor_id,
                            expires_on="START_OF_SELF_NEXT_TURN",
                            data={"option_id": "counter", "source_id": "test:counter",
                                  "label": "Counterstrike", "trigger": "HOLD_POSITION_COMMITTED"})
    assert act(table, mid, "end")["status"] == "COMMITTED"
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    assert not any(c.condition_id == CONDITION for c in loaded.engine.state.actors[actor_id].conditions.values())
    assert loaded.mechanical.replay()["status"] == "PASS"


def test_d20_rewrite_through_service_clone_commit_reload(monkeypatch, tmp_path):
    monkeypatch.setattr(d20_rewrite, "rewrite", lambda *a: {"source_id": "test:fate", "operation": "reroll"})
    def roll_on_hold(e):
        roll = e.roller.d20(modifier=3, actor_id=e.state.current_actor_id, reason="CHECK:ready")
        e._record_roll(roll)
        e._append_event("CHECK_ROLLED", "test:check", actor_id=e.state.current_actor_id, payload=roll.model_dump(mode="json"))
    on_hold(monkeypatch, roll_on_hold)
    combat, table, mid = table_match(tmp_path)
    assert act(table, mid, "system:combat.hold_position")["status"] == "COMMITTED"
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    assert any(e.event_type == "D20_REWRITTEN" for e in loaded.engine.events)
    assert loaded.mechanical.replay()["status"] == "PASS"


def test_dying_and_retarget_events_survive_persistent_replay(monkeypatch, tmp_path, legacy_zero_hp):
    struck = {}
    def strike(e):
        # Strike the other fighter, with a retarget provider covering the blow
        # back onto that same struck target (the old retarget_attack hook).
        victim_id = next(a.entity_id for a in e.state.actors.values()
                         if a.entity_id != e.state.current_actor_id)
        struck['victim_id'] = victim_id
        a = e.state.actors[e.state.current_actor_id]
        t = e.state.actors[victim_id]
        e._resolve_attack_spec(a, t, {"range_ft": 500, "attack_bonus": -100}, e._active_intent,
                               source_definition_id="test:strike")
        e.state.rules = {**e.state.rules, "zero_hp": "dying_2024"}
        e._commit_damage(t, 10000, "UNTYPED", "test:strike", a.entity_id, None, reaction_depth=0)
    monkeypatch.setattr(redirection, "_PROVIDERS", [(0, "test:cover", lambda e, a, t, *rest: {"source_id": "test:cover", "target_id": t.entity_id, "cover_bonus": 5})])
    on_hold(monkeypatch, strike)
    combat, table, mid = table_match(tmp_path)
    assert act(table, mid, "system:combat.hold_position")["status"] == "COMMITTED"
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    victim = loaded.engine.state.actors[struck['victim_id']]
    assert victim.life_state == "DYING"
    shown = next(a for a in table.state(mid)["presentation"]["actors"] if a["entity_id"] == struck['victim_id'])
    assert shown["life_state"] == "DYING" and shown["active"]
    assert any(e.event_type == "ATTACK_RETARGETED" for e in loaded.engine.events)
    assert loaded.mechanical.replay()["status"] == "PASS"
