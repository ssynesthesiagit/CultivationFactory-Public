"""Native decision/intent regressions for the review findings; all models fake."""
from combat.work_budget import WorkBudget
from combat import ai_lookahead, ai_mastermind, ai_plays, menu_rank
from combat.ai_tactics import make_plan
from combat.gate4_controller import LocalDeterministicController
from tests.ai_tiers_native_support import OWNER, context_for, fight
from tests.test_ai_mastermind import Offline


def offline(monkeypatch):
    client = Offline()
    monkeypatch.setattr(menu_rank, "default_client", lambda: client)
    monkeypatch.setattr(menu_rank, "_CLIENT", client)


def test_expired_optional_snapshot_still_uses_mastermind_and_every_native_option(tmp_path, monkeypatch):
    offline(monkeypatch)
    monkeypatch.setattr(ai_lookahead, "own_snapshot", lambda *a, **kw: None)
    combat, _, session = fight(tmp_path, ["AIR_BASE_WIND_LASH"], band="rival/boss",
                               foe_at={"x": 3, "y": 7})
    context = context_for(combat, session)
    assert "simulation" not in context.tactics
    assert isinstance(make_plan(context), ai_mastermind.MastermindPlan)
    choice = LocalDeterministicController().choose_primary_action(context)
    assert "Play: " in choice.record.explanation
    native_moves = {c.candidate_id for c in context.legal_candidates if c.kind == "MOVE"}
    assert native_moves <= {s.candidate_id for s in choice.record.scored_alternatives}
    session.engine.execute_intent(choice.intent)


def test_exhausted_flight_budget_keeps_complete_native_menu(tmp_path, monkeypatch):
    from combat import flight_decision
    from combat.target_knowledge import actors_for
    offline(monkeypatch)
    combat, _, session = fight(tmp_path, ["AIR_BASE_WIND_LASH"], band="rival/boss",
                               flight=True, foe_at={"x": 3, "y": 7})
    context = context_for(combat, session)
    engine = session.engine
    actor = engine.state.actors[OWNER]
    def forbidden(*args):
        raise AssertionError("No expensive geometry after the shared work budget")
    monkeypatch.setattr(flight_decision, "_geometric", forbidden)
    rows = flight_decision.annotate(engine, context.legal_candidates, OWNER,
                                   actors_for(engine, actor), budget=WorkBudget(0))
    assert [c.candidate_id for c in rows] == [c.candidate_id for c in context.legal_candidates]
    assert all(not c.metadata["flight_tactics"]["destination"]["evaluated"] for c in rows if c.kind == "MOVE")


def test_observation_squares_share_only_one_immutable_sense_frame(tmp_path, monkeypatch):
    from combat import senses, read_queries
    from combat.target_knowledge import observation_frame
    offline(monkeypatch)
    combat, _, session = fight(tmp_path, ["AIR_BASE_WIND_LASH"], band="rival/boss",
                               flight=True, foe_at={"x": 3, "y": 7})
    context = context_for(combat, session)
    engine = session.engine
    actor = engine.state.actors[OWNER]
    before = engine.state.model_dump(mode="json")
    original = senses.perceives_cell
    computations = []
    def counted(engine, actor, position):
        read_queries.memo(engine, ("test:observation-sense", actor.entity_id),
                          lambda: computations.append(actor.position))
        return original(engine, actor, position)
    monkeypatch.setattr(senses, "perceives_cell", counted)
    first = observation_frame(engine, actor, context.legal_candidates, context.policy)
    assert len(first.squares) > 10
    assert len(computations) == 1
    assert observation_frame(engine, actor, context.legal_candidates, context.policy) == first
    assert len(computations) == 2
    assert engine.state.model_dump(mode="json") == before


def test_rollout_continues_our_play_policy_without_nested_search(tmp_path, monkeypatch):
    from combat.gate4_context import build_decision_context
    offline(monkeypatch)
    combat, _, session = fight(tmp_path, ["FIRE_TAL_FLAME_LASH"], band="rival/boss",
                               foe_at={"x": 3, "y": 7})
    context = context_for(combat, session)
    belief = ai_lookahead.projected_engine(context)
    assert belief is not None
    projected = build_decision_context(belief, context.policy, for_ai=True)
    assert isinstance(make_plan(projected), ai_mastermind.MastermindPlan)
    assert "simulation" not in projected.tactics
    def forbidden(*args, **kwargs):
        raise AssertionError("A speculative continuation may not recurse or call transports")
    monkeypatch.setattr(ai_lookahead, "verify", forbidden)
    monkeypatch.setattr(ai_plays.embedding_rank, "rank_options", forbidden)
    choice = LocalDeterministicController().choose_primary_action(projected)
    assert "Play: " in choice.record.explanation
    belief.execute_intent(choice.intent)
    # The other creature still uses its generic Tricky reply, never our Dao.
    belief.end_turn()
    reply = build_decision_context(belief, context.policy, for_ai=True)
    assert reply.tactics["tier"] == "TRICKY"
    assert not isinstance(make_plan(reply), ai_mastermind.MastermindPlan)


def test_spent_action_cannot_keep_a_burst_play_alive(tmp_path, monkeypatch):
    offline(monkeypatch)
    combat, _, session = fight(tmp_path, ["AIR_BASE_WIND_LASH"], band="rival/boss",
                               foe_at={"x": 3, "y": 7})
    engine = session.engine
    context = context_for(combat, session)
    strike = next(c for c in context.legal_candidates if c.kind == "ACTION"
                  and context.tactics["actions"].get(c.source_definition_id, {}).get("damage"))
    from combat.gate2_runtime_models import ActionIntent
    engine.execute_intent(ActionIntent(intent_id="review:spend-attack", actor_id=OWNER,
        decision_id=strike.decision_id, candidate_id=strike.candidate_id,
        state_version=strike.state_version, target_ids=strike.target_ids))
    assert not engine.state.actors[OWNER].action_available
    context = context_for(combat, session)
    plan = ai_mastermind.MastermindPlan(context)
    assert not plan.has_strike, [(c.display_name, c.metadata.get("expected_damage"),
        plan.actions.get(c.source_definition_id)) for c in context.legal_candidates
        if c.kind in {"ACTION", "BONUS_ACTION"}]
    assert all(p["id"] != "control_burst" for p in plan.plays)
    choice = LocalDeterministicController().choose_primary_action(context)
    assert "Bind, then burst" not in choice.record.explanation
    engine.execute_intent(choice.intent)


def _score(candidate):
    from combat.gate4_models import CandidateScore
    return CandidateScore(candidate_id=candidate.candidate_id, option_ids=(), total=0, components=())


def test_unseen_foe_cell_is_open_in_the_belief_world(tmp_path, monkeypatch):
    """On 2026-11-14 the lead's private duels found 5 of 12 look-aheads empty for this reason."""
    from combat import senses
    from tests.ai_tiers_native_support import FOE
    offline(monkeypatch)
    combat, _, session = fight(tmp_path, ["FIRE_TAL_FLAME_LASH"], band="rival/boss", foe_at={"x": 3, "y": 7})
    context = context_for(combat, session)
    engine = session.engine
    foe = engine.state.actors[FOE]
    original = senses.perceives_cell
    monkeypatch.setattr(senses, "perceives_cell", lambda eng, actor, pos: False if (pos.x, pos.y) == (foe.position.x, foe.position.y) else original(eng, actor, pos))
    snapshot = ai_lookahead.own_snapshot(engine, engine.state.actors[OWNER], context.legal_candidates)
    from combat.gate2_runtime_models import Position
    assert all(senses.perceives_cell(engine, engine.state.actors[OWNER], Position(x=cell["x"], y=cell["y"]))
               for row in snapshot["battlefield"]["terrain_regions"] if row["terrain_type"] == "BLOCKED" for cell in row["cells"])
    context = context.model_copy(update={"tactics": {**context.tactics, "simulation": snapshot}})
    belief = ai_lookahead.projected_engine(context)
    assert belief.state.actors[FOE].position == foe.position
    end = next(c for c in context.legal_candidates if c.kind == "END_TURN")
    assert ai_lookahead.verify(context, [_score(end)], {end.candidate_id: end})


def _summoner_context(tmp_path, monkeypatch):
    offline(monkeypatch)
    combat, _, session = fight(tmp_path, ["TAL_DEATH_CORPSE_SERVANT"], band="rival/boss", foe_at={"x": 8, "y": 5})
    context = context_for(combat, session)
    from combat import summons
    servants = summons.owned_by(session.engine, OWNER)
    assert len(servants) >= 4
    # The lead's scenario has the enemy after the servants in the belief order.
    ids = {a.entity_id for a in servants}
    actors = tuple(sorted(context.actors, key=lambda a: 0 if a.entity_id in ids else 1))
    return session, context.model_copy(update={"actors": actors}), servants


def test_own_servants_offer_command_and_verify(tmp_path, monkeypatch):
    """On 2026-11-14 the lead's private duels found 5 of 12 look-aheads empty for this reason."""
    from combat.gate4_context import build_decision_context
    session, context, servants = _summoner_context(tmp_path, monkeypatch)
    command = next(c for c in context.legal_candidates if c.source_definition_id.endswith(".command.death"))
    belief = ai_lookahead.projected_engine(context)
    assert all(belief.state.actors[a.entity_id].summon == a.summon for a in servants)
    root = build_decision_context(belief, context.policy, for_ai=True, placement_previews=False)
    assert any(c.source_definition_id == command.source_definition_id for c in root.legal_candidates)
    assert ai_lookahead.verify(context, [_score(command)], {command.candidate_id: command})


def test_ally_passes_do_not_spend_reply_decisions(tmp_path, monkeypatch):
    """On 2026-11-14 the lead's private duels found 5 of 12 look-aheads empty for this reason."""
    session, context, servants = _summoner_context(tmp_path, monkeypatch)
    # Commanded servants require explicit passes rather than the engine's auto-Dodge.
    for servant in servants:
        servant.summon["commanded"] = True
    snapshot = ai_lookahead.own_snapshot(session.engine, session.engine.state.actors[OWNER], context.legal_candidates)
    # Additional allied combatants are legal alongside the four servants. They
    # make the old per-pass loop run out of its eight continuation steps.
    ally = next(a for a in context.actors if a.entity_id == servants[0].entity_id)
    occupied = {(a.position.x, a.position.y) for a in context.actors}
    blocked = {(c["x"], c["y"]) for r in snapshot["battlefield"]["terrain_regions"]
               if r["terrain_type"] == "BLOCKED" for c in r["cells"]}
    cells = [(x, y) for y in range(snapshot["battlefield"]["height_squares"])
             for x in range(snapshot["battlefield"]["width_squares"])
             if (x, y) not in occupied | blocked][:4]
    assert len(cells) == 4
    extras = tuple(ally.model_copy(update={"entity_id": f"actor:extra-ally-{i}",
        "position": ally.position.model_copy(update={"x": x, "y": y})})
        for i, (x, y) in enumerate(cells))
    context = context.model_copy(update={"actors": extras + context.actors,
        "tactics": {**context.tactics, "simulation": snapshot}})
    end = next(c for c in context.legal_candidates if c.kind == "END_TURN")
    assert ai_lookahead.verify(context, [_score(end)], {end.candidate_id: end}, budget=9)


def test_rollout_builds_continuation_contexts_without_placement_previews(tmp_path, monkeypatch):
    """PERFAILOOK1: the rollout loop is a lookahead, so it must not pay for placement previews."""
    from combat import gate4_context
    offline(monkeypatch)
    combat, _, session = fight(tmp_path, ["FIRE_TAL_FLAME_LASH"], band="rival/boss", foe_at={"x": 3, "y": 7})
    context = context_for(combat, session)
    end = next(c for c in context.legal_candidates if c.kind == "END_TURN")
    previews = []
    original = gate4_context.build_decision_context

    def counted(*args, **kwargs):
        previews.append(kwargs.get("placement_previews"))
        return original(*args, **kwargs)

    monkeypatch.setattr(gate4_context, "build_decision_context", counted)
    assert ai_lookahead.verify(context, [_score(end)], {end.candidate_id: end})
    assert len(previews) >= 2, previews
    assert all(flag is False for flag in previews), previews
