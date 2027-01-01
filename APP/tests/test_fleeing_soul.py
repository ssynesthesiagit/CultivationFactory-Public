"""A body's fate is decided on the ordinary turn clock."""
from combat import souls
from combat.gate2_runtime_models import ActionIntent
from tests.h1_support import ME, FOE, duel, script, use


def fallen(*talents, level=25, hurt=False):
    engine = duel(list(talents), cl=level, foe_cl=max(21, level))
    foe = engine.state.actors[FOE]
    if hurt:
        engine._commit_damage(engine.state.actors[ME], 1, "FORCE", "test:blow", FOE, None, reaction_depth=0)
    engine._commit_damage(foe, foe.current_hp, "FORCE", "test:blow", ME, None, reaction_depth=0)
    return engine, foe


def test_a_soul_crosses_its_killer_and_escapes_on_its_second_turn():
    engine, foe = fallen()
    script(engine, [10, 14])  # Both total 16.
    use(engine, "Seize soul", FOE)
    assert not souls.view(foe)["holder"]
    engine.end_turn()
    menu = engine.legal_candidates()
    assert {c.kind for c in menu} == {"MOVE", "END_TURN"}
    assert max(c.movement_cost_ft for c in menu) == 20
    move = next(c for c in menu if c.destination and engine.state.actors[ME].position in c.canonical_path)
    engine.execute_intent(ActionIntent(intent_id="fly", decision_id=move.decision_id, candidate_id=move.candidate_id,
                           state_version=move.state_version, actor_id=FOE, destination=move.destination))
    assert foe.position == move.destination
    engine.end_turn()
    assert souls.view(foe)["turns_left"] == 1 and not engine.state.terminal_result
    engine.end_turn()
    engine.end_turn()
    assert souls.view(foe)["outcome"] == "escaped" and engine.state.terminal_result.winning_team_id == "team:a"


def test_hurt_breaks_the_grip_before_the_next_decision():
    engine, foe = fallen(level=20)
    hunter = engine.state.actors[ME]
    assert souls.allowed(engine, hunter, foe, "seize")
    foe.position = foe.position.model_copy(update={"x": 5})
    assert not souls.allowed(engine, hunter, foe, "seize")
    engine, foe = fallen(level=21)
    hunter = engine.state.actors[ME]
    foe.position = foe.position.model_copy(update={"x": 10})
    assert not souls.allowed(engine, hunter, foe, "seize")
    engine.grid.opaque.add((6, 4))
    foe.position = foe.position.model_copy(update={"x": 9, "y": 2})
    assert not souls.allowed(engine, hunter, foe, "seize")
    foe.position = foe.position.model_copy(update={"y": 6})
    script(engine, [20, 1])
    use(engine, "Seize soul", FOE)
    assert souls.view(foe)["holder"] == ME and engine._distance_actor_to_actor(hunter, foe) == 5
    engine._commit_damage(engine.state.actors[ME], 1, "FORCE", "test:blow", FOE, None, reaction_depth=0)
    assert not souls.view(foe)["holder"]
    assert engine._commit_damage(foe, 100, "FORCE", "test:blow", ME, None, reaction_depth=0) == 0
    assert souls.view(foe)["turns_left"] == 2


def test_only_the_holder_can_decide_next_turn_and_a_prison_needs_a_vessel():
    from combat.gate4_context import build_decision_context
    from combat.gate4_models import LocalControllerPolicy
    from combat.tactics import TacticsController
    from factory_authoring.aspect_dao import character_dao, controller_policy

    for vessel, aspect, hurt, outcome in ((False, "ice", False, "destroyed"), (True, "ice", False, "imprisoned"),
                                          (True, "fire", False, "destroyed"), (True, "fire", True, "imprisoned")):
        engine, foe = fallen(*(["tianxia.path.spirit_awakening.feature.soul_vessel"] if vessel else []), hurt=hurt)
        script(engine, [20, 1])
        use(engine, "Seize soul", FOE)
        engine.end_turn()
        assert {c.kind for c in engine.legal_candidates()} == {"END_TURN"}
        engine.end_turn()
        assert any(c.display_name == "Imprison soul" for c in engine.legal_candidates()) == vessel
        policy = controller_policy(character_dao({"tianxia.aspect." + aspect: 8}), ME)
        ctx = build_decision_context(engine, LocalControllerPolicy.model_validate(policy), for_ai=True)
        decision = TacticsController().choose_primary_action(ctx, skill=3)
        engine.execute_intent(decision.intent)
        assert souls.view(foe)["outcome"] == outcome


def test_lower_level_hunter_cannot_keep_an_immortal_spirit_on_the_board():
    engine = duel(["tianxia.path.spirit_awakening.feature.immortal_spirit"], cl=21, foe_cl=20)
    me = engine.state.actors[ME]
    engine._commit_damage(me, me.current_hp * 2, "FORCE", "test:blow", FOE, None, reaction_depth=0)
    assert souls.view(me)["outcome"] == "escaped" and not me.active


def test_soul_release_ends_the_body_aura_and_territory_but_keeps_independent_ground():
    from combat import zones
    from tests.test_mythic_realms import _talents

    engine = duel(_talents("fire", 8), cl=26)
    me = engine.state.actors[ME]
    attached = [z for z in engine.state.zones.values() if z.active and z.owner_id == ME]
    assert len(attached) == 2
    field = zones.place(engine, me, source="test:field", tag="field", cells=me.position, name="Bonfire")
    engine._commit_damage(me, 2 * me.maximum_hp, "FORCE", "test:blow", FOE, None, reaction_depth=0)
    assert souls.view(me) and me.active
    assert field.active and not any(z.active for z in attached)
