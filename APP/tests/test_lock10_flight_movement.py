"""Flight uses ordinary move intents, reach, shared payment and persistence."""
from tests.table_act_support import row_aim
from combat import flight, motion
from combat.gate2_runtime_models import ActionIntent
from combat.gate5_service import CombatService
from tests.h1_support import ROOT, ME, FOE, duel
from tests.tabletop_support import table_fight, on_hold, HOLD, LEFT
from tests.lock2_support import act
from tests.persistence_support import replays


def grant(engine, actor, speed=30, **data):
    engine._apply_condition(actor, "condition:typed.test_flight", "test:flight", actor.entity_id,
                            expires_on="END_OF_CURRENT_TURN", data={"fly_speed_ft": speed, **data})


def request(candidate):
    return ActionIntent(intent_id="test:flight", decision_id=candidate.decision_id, candidate_id=candidate.candidate_id,
        state_version=candidate.state_version, actor_id=candidate.actor_id, destination=candidate.destination)


def test_fly_up_spends_movement_and_leaving_reach_upward_opens_opportunity():
    e = duel([])
    actor = e.state.actors[ME]
    grant(e, actor)
    before = actor.movement_remaining_ft
    destination = actor.position.model_copy(update={"z": 2})
    candidate = next(c for c in e.legal_candidates() if c.kind == "MOVE" and c.destination == destination)
    e.execute_intent(request(candidate))
    actor = e.state.actors[ME]
    assert actor.position == destination and actor.movement_remaining_ft == before - 10
    # The shared foe is an Auto reactor: its Opportunity Attack resolves from the engine's own
    # reaction plan, so the proof is the LEAVE_REACH window it opens and the attack it rolls.
    assert any(ev.event_type == "REACTION_WINDOW_OPENED" and ev.payload.get("checkpoint") == "LEAVE_REACH"
               and FOE in ev.target_ids for ev in e.events)
    assert any(ev.event_type == "ATTACK_ROLLED" and ev.actor_id == FOE for ev in e.events)
    assert e._distance_actor_to_actor(actor, e.state.actors[FOE]) == 10


def test_a_charge_ends_above_its_start_and_only_a_dive_has_to_come_down():
    e = duel([])
    actor, foe = e.state.actors[ME], e.state.actors[FOE]
    grant(e, actor)
    strike = next(a for a in e.action_catalog.values() if a.owner_id == ME and a.display_name == "Unarmed Strike")
    charge = {"type": "move_then_attack", "distance_ft": 30}
    for height, down, reached in ((4, 0, True), (4, 15, False), (0, 15, False)):
        foe.position = foe.position.model_copy(update={"z": height})
        assert bool(motion.attack_routes(e, actor, foe, strike, {**charge, "descent_ft": down})) is reached
    actor.position = actor.position.model_copy(update={"z": 3})
    assert motion.attack_routes(e, actor, foe, strike, {**charge, "descent_ft": 15})


def test_zero_speed_and_grounding_prohibit_vertical_candidates():
    e = duel([])
    actor = e.state.actors[ME]
    grant(e, actor, cannot_gain_altitude=1)
    assert all(c.destination.z == 0 for c in e.legal_candidates() if c.kind == "MOVE")
    e._apply_condition(actor, "condition:typed.grappled", "test:pin", FOE, expires_on=None)
    assert not any(c.kind == "MOVE" for c in e.legal_candidates())


def test_fly_speed_and_walking_share_spent_distance_without_extra_walk_speed():
    e = duel([])
    actor = e.state.actors[ME]
    grant(e, actor, 60)
    walking = actor.movement_remaining_ft
    assert flight.remaining(e, actor, "fly") == 60
    flight.spend(actor, 40)
    assert flight.remaining(e, actor, "fly") == 20
    assert flight.remaining(e, actor, "walk") == max(0, walking - 40)
    actor.movement_remaining_ft += e._effective_speed(actor)
    flight.dash(e, actor)
    assert flight.remaining(e, actor, "fly") == 80
    assert flight.remaining(e, actor, "walk") == max(0, 2 * walking - 40)


def test_slow_flight_uses_only_its_own_speed():
    e = duel([])
    actor = e.state.actors[ME]
    grant(e, actor, 10)
    assert flight.remaining(e, actor, "fly") == 10
    routes = flight.reachable(e, actor)
    assert any(mode == "walk" and cost > 10 for _, cost, mode in routes.values())
    assert all(cost <= 10 for _, cost, mode in routes.values() if mode == "fly")
    flight.spend(actor, 10)
    assert flight.remaining(e, actor, "fly") == 0
    assert flight.remaining(e, actor, "walk") == e._effective_speed(actor) - 10
    assert flight.reachable(e, actor)  # exhausting Fly Speed does not erase unused walking movement


def test_reachable_keeps_volumes_separate_above_another_creature():
    e = duel([])
    actor, target = e.state.actors[ME], e.state.actors[FOE]
    grant(e, actor)
    route = flight.reachable(e, actor)
    above = target.position.model_copy(update={"z": 2})
    assert above in route and target.position not in route
    path, _, mode = route[above]
    assert mode == "fly"
    assert all(e.grid.volume_step_legal(a, b, footprint=e._footprint(actor),
        occupied_cells=e._occupied_volumes_except(ME)) for a, b in zip(path, path[1:]))


def test_spatial_routes_quote_drag_cost_for_both_walk_and_fly(monkeypatch):
    e = duel([])
    actor = e.state.actors[ME]
    grant(e, actor)
    monkeypatch.setattr(e, '_drag_multiplier', lambda subject: 2)
    for path, cost, mode in flight.reachable(e, actor).values():
        assert cost == sum(flight.step_cost(e, actor, a, b, mode, e._hostile_difficult_cells(actor))
                           for a,b in zip(path,path[1:]))
        assert cost <= flight.remaining(e, actor, mode)


def test_a_granted_step_over_rough_ground_stays_a_flight(monkeypatch):
    """A flier's step along the ground was charged as a walk, and the whole action was refused."""
    from combat import needle
    from combat.granted_movement import moving_intent
    from combat.typed_executor import Context, run_effects

    e = duel([])
    actor = e.state.actors[ME]
    grant(e, actor)
    start, source = actor.position, next(a for a in e.action_catalog.values() if a.owner_id == ME)
    monkeypatch.setattr(e, "_hostile_difficult_cells", lambda subject: {(x, y) for x in range(40) for y in range(40)})
    monkeypatch.setattr(needle, "ask_movement", lambda *a, option_ids, **k: [option_ids[max(
        (cell for cell in option_ids if cell.z == 0), key=lambda cell: e.grid.distance_ft(start, cell))]])
    run_effects(Context(e, actor, source, moving_intent(e, actor, "test:step"), {"numbers": {}}, [], None, {}),
                [{"type": "move_without_provoking", "distance_ft": 10, "exempt_from": "nobody"}])
    assert e.grid.distance_ft(start, actor.position) == 10


def test_table_flight_altitude_and_allowance_survive_reload(monkeypatch, tmp_path):
    combat, table, mid = table_fight(tmp_path, [])
    def prepare(engine):
        grant(engine, engine.state.actors[LEFT], flight_hover=1)
        for actor in engine.state.actors.values():
            if actor.entity_id != LEFT:
                actor.reaction_available = False
                engine._append_event("REACTION_RESOLVED", "test:no_reaction", actor_id=actor.entity_id)
    on_hold(monkeypatch, prepare)
    assert act(table, mid, HOLD)["status"] == "COMMITTED"
    e = combat._load_session(mid).engine
    actor = e.state.actors[LEFT]
    before = actor.movement_remaining_ft
    destination = actor.position.model_copy(update={"z": 2})
    c = next(c for c in e.legal_candidates() if c.kind == "MOVE" and c.destination == destination)
    assert table.act(mid, c.candidate_id, c.decision_id, c.state_version, table.state(mid)["last_sequence"], **row_aim(c))["status"] == "COMMITTED"
    loaded = CombatService(ROOT, tmp_path)._load_session(mid)
    actor = loaded.engine.state.actors[LEFT]
    assert actor.position == destination and actor.movement_remaining_ft == before - 10
    token = next(row for row in table.state(mid)["presentation"]["actors"] if row["entity_id"] == LEFT)
    assert token["altitude_ft"] == 10 and token["fly_speed_ft"] == 30
    assert token["hover"] is True
    assert token["flying_movement_remaining_ft"] == 20
    assert replays(loaded)


def test_lazy_flight_prices_match_all_native_destinations_and_modes():
    from combat import lazy_menu, movement_menu
    from tests.foundation_fight import Fight

    f = Fight([], cl=15)
    grant(f.e, f.me, speed=60)
    with lazy_menu.query(), movement_menu.capture() as rows:
        f.e.legal_candidates()
    native = [c for c in f.e.legal_candidates() if c.kind == 'MOVE']
    assert any(c.destination.z for c in native)
    assert {(x, y, z, cost, mode) for x, y, z, cost, mode, *_ in rows} == {
        (c.destination.x, c.destination.y, c.destination.z, c.movement_cost_ft,
         c.metadata.get('movement_mode', 'walk')) for c in native}


def test_slowing_beyond_walking_speed(monkeypatch):
    e = duel([])
    actor = e.state.actors[ME]
    actor.speed_ft = 5
    monkeypatch.setattr(motion, "speed_bonus", lambda engine, who: -10)
    assert e._effective_speed(actor) == 0
