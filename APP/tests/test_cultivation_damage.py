"""The same blow can finish a weaker creature even through resistance."""
import pytest

from combat import damage_context
from combat.history_feed import _damage_gap
from combat.tabletop_service import TabletopService
from tests.test_typed_executor import _engine_with

SOURCE = "action:typed.test"


def duel(level):
    engine, key = _engine_with({"numbers": {"cl": level, "save_dc": 12}, "effects": []}, "level-gap")
    dealer = engine.state.actors[key]
    target = next(a for a in engine.state.actors.values() if a is not dealer)
    dealer.action_ids = (SOURCE,)
    target.action_ids = ()
    for actor in (dealer, target):
        actor.temporary_hp = 0
    return engine, dealer, target


@pytest.mark.parametrize("level, direction, expected", [(4, "down", 5), (5, "down", 10), (10, "down", 15), (40, "down", 50), (5, "up", 5), (5, "none", 5)])
def test_each_realm_down_adds_the_damage_once_more(level, direction, expected):
    engine, dealer, target = duel(level)
    if direction == "up":
        dealer, target = target, dealer
    source = "" if direction == "none" else dealer.entity_id
    assert engine._commit_damage(target, 5, "FIRE", SOURCE, source, None, reaction_depth=0) == expected


def test_lasting_blow_doubles_each_kind_before_resistance_and_temporary_hp():
    engine, dealer, target = duel(5)
    engine._add_modifier(target, SOURCE, "damage_resistance", "set", "FIRE", "damage_types", expires_on="UNTIL_REMOVED")
    target.temporary_hp = 2
    with damage_context.lasting(engine, SOURCE):
        taken = engine._commit_damage(target, 8, "MIXED", SOURCE, dealer.entity_id, None, reaction_depth=0,
                                      components=((5, "FIRE"), (3, "COLD")))
    assert taken == 5 + 6 - 2
    event = next(e for e in reversed(engine.events) if e.event_type == "DAMAGE_COMMITTED")
    assert "2 times the damage, because the dealer is a realm higher" in _damage_gap(event.payload)
    with damage_context.delivering(engine, SOURCE, hazard=damage_context.AREA):
        assert engine._commit_damage(target, 3, "COLD", SOURCE, dealer.entity_id, None, reaction_depth=0) == 3


def test_target_preview_prices_the_blow():
    engine, dealer, target = duel(5)
    move = dict(kind="ACTION", source_definition_id=SOURCE, target_ids=[target.entity_id],
                candidate_id="strike", metadata={"expected_damage": 5})
    context = dict(active_actor_id=dealer.entity_id, legal_candidates=[move], state_version=1, decision_id="pick")
    menu = TabletopService._menu(dict(context=context, control_mode="MANUAL"), {}, engine=engine)
    assert menu["actions"][0]["options"][0]["expected_damage"] == 10


def test_held_damage_is_not_doubled_again_when_it_lands():
    from combat.deferred_damage import defer, land

    engine, dealer, target = duel(5)
    defer(engine, target, 10, SOURCE, dealer.entity_id, "Held blow")
    before = target.current_hp
    land(engine, target, next(c for c in target.conditions.values() if c.source_definition_id == SOURCE))
    assert before - target.current_hp == 10


def test_computer_prices_the_same_gap_in_both_directions():
    from combat.tactics.exchange import estimate
    from tests.test_tactics import FOE, OWNER, Turn, situation, strike

    def forecast(high):
        ctx = situation({"strike": strike(5)})
        ctx.tactics["levels"] = {high: 5}
        turn = Turn(ctx, 5)
        return estimate(turn, "strike", turn.actions["strike"], FOE, 5).amount, turn.danger.at(FOE, 20, turn.me)[0]

    dealt, feared = forecast(OWNER)
    ordinary, danger = forecast(FOE)
    assert dealt == 2 * ordinary
    assert danger > feared


def test_a_beast_counts_as_the_level_it_is_a_match_for():
    from combat import creatures

    for kind in ("wolf", "river_dragon"):
        card = next(c for c in creatures.kinds() if c["animal"] == kind and not c["adult"])
        numbers = creatures.sheet({"animal": kind, "core": "base"})["own_numbers"].values()
        assert {row["cl"] for row in numbers} == {card["cultivation_level"]}
    assert card["cultivation_level"] > 4


def test_declared_protection_reduces_the_doubled_hit_once():
    from combat.typed_executor import Context, _deal

    engine, dealer, target = duel(5)
    target.maximum_hp = max(100, target.maximum_hp)
    target.current_hp = 100
    action = engine.action_catalog[SOURCE]
    ctx = Context(engine, dealer, action, None, action.parameters["typed"], [target], target)
    response = {"feature_id": SOURCE, "effects": [{"type": "damage_modifier", "flat": 10}]}
    ctx.damage_cache["covered", target.entity_id, "FIRE"] = (target, response)
    _deal(ctx, target, 30, "FIRE")
    assert target.current_hp == 50, target.current_hp
    _deal(ctx, target, 5, "FIRE")
    assert target.current_hp == 40
